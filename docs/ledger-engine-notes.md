# Ledger and deterministic engine notes

Implementation notes for `pvcfo/ledger/**` and `pvcfo/engine/**`. The frozen
dataclass shapes are in `pvcfo/ledger/types.py`; this file records formulas,
choices and additive extensions.

## 1. Ledger service (`pvcfo/ledger/service.py`)

Functions (all operate in the caller's session, never commit):

```python
get_or_create_system_account(session, workspace_id, kind, category_key, currency) -> Account
create_user_account(session, workspace_id, *, name, kind, subtype, currency,
                    institution=None, asset_class=None, identifier_hash=None,
                    identifier_masked=None, identifier_encrypted=None) -> Account
get_account_by_identifier(session, workspace_id, identifier_hash) -> Account | None
post_transaction(session, workspace_id, *, account, booking_date, amount_minor,
                 currency, category, description, counterparty_name=None,
                 reference=None, document_id=None, value_date=None,
                 external_tx_id=None, source_kind="statement",
                 category_source="rule", category_confidence=None,
                 fingerprint=None, transfer_group_id=None,
                 destination_account=None) -> Transaction
transaction_fingerprint(account_id, booking_date, ledger_amount_minor, currency,
                        reference=None, description=None, external_tx_id=None) -> str
find_existing_fingerprints(session, workspace_id, account_id, fingerprints) -> set[str]
post_opening_balance(session, workspace_id, *, account, amount_minor, as_of_date,
                     document_id=None) -> Transaction
account_balance_minor(session, workspace_id, account_id, *, as_of=None) -> int
balance_before(session, workspace_id, account_id, on_date) -> int
correct_transaction(session, workspace_id, transaction_id, *, category=None,
                    counterparty_name=None, reference=None, description=None,
                    actor="local-user", reason=None) -> Transaction
```

Posting rules (debit-positive):

| category | counter account | counter amount |
|---|---|---|
| expense category, `uncategorized` | expense system account | `-amount_minor` |
| income category | income system account | `-amount_minor` |
| `transfer` | clearing system account (`kind=clearing`, `category_key=transfer`) | `-amount_minor` |
| `opening_balance` | equity system account (`category_key=opening_balance`) | `-amount_minor` |

The primary user account always receives `+amount_minor`; postings in the
transaction currency sum to zero. An additive `destination_account` argument
supports explicit same-currency internal transfers (primary `+amount`, destination
`-amount`, no clearing posting; a `transfer_group_id` is generated if absent).
Ingestion never uses the destination form for one-sided statement rows.

* System accounts are unique by `(workspace_id, kind, category_key, currency)`;
  creation uses a savepoint and re-reads on `IntegrityError` to tolerate races.
* `uncategorized` is mapped to an expense system account. Its posting signs
  therefore still contribute to expense totals until the category is corrected.
* Fingerprint:
  `sha256_hex(f"{account_id}|{ISO booking_date}|{amount_minor}|{CCY}|{identity}")`
  where `identity = external_tx_id or reference or description`, each normalised
  (lowercase, strip, collapse whitespace), and `external_tx_id` wins. Duplicate
  `(workspace, account, fingerprint)` raises `DuplicateTransactionError` (409).
  Uniqueness is also enforced by the DB constraint; a savepoint converts a race
  into the same error.
* `post_transaction` writes both postings plus an `index.transaction` outbox
  event at revision 1. Its payload contains ids, currency, category, booking
  date, fingerprint and document id (no free-text PII). `correct_transaction`
  increments `revision`, appends a `Correction` (target `transaction`) and
  queues `index.transaction` at the new revision. A call with no requested
  mutable field changes returns unchanged.
* Category corrections are only allowed between non-transfer/non-opening
  categories; the single non-primary posting is re-pointed to the new category
  system account, so the entry stays balanced. Transfer and opening-balance
  categories cannot be changed to or from.
* `account_balance_minor` sums committed postings with
  `booking_date <= as_of`; `balance_before` uses strict `<`.
* All ids are UUID4 (`new_id()`).

## 2. FX (`pvcfo/ledger/fx.py`)

`FxQuote(rate, rate_micros, as_of_date, source, stale, direct)`. Rates are
integer micros; `1 base = rate_micros/1e8 quote`.

* `get_fx_quote` selects the latest row with `as_of_date <= target` for the
  direct pair and the inverse pair, preferring the newest date (direct wins a
  tie). Missing both raises `FXRateError`; there is no 1:1 fallback. Same
  currency returns rate 1, source `identity`, `direct=True`, never stale.
* Inverse quote: `rate = 1 / (rate_micros/1e8)` at 38-digit Decimal precision;
  `rate_micros = round_half_up(rate * 1e8)`; `direct=False`.
* Staleness: `target - quote_date > ceil(market_stale_hours / 24)` days. Conversion
  succeeds for stale quotes; the caller must surface `stale`.
* `convert_minor` returns `(converted_minor, quote)` via `apply_rate_minor`.
* `upsert_fx_rate` updates the `(base, quote, date, source)` row or inserts one.
* `latest_rate_date(session, base_currency="EUR", *, as_of=None)` considers rows
  where the currency is either base or quote; the optional `as_of` cap ignores
  future rows (used by snapshot/API staleness).
* Helper `format_rate(rate)` is display-only and trims to at most 12 decimals.

## 3. Snapshot (`pvcfo/ledger/snapshot.py`)

```python
build_financial_snapshot(session, workspace, *, as_of=None, settings=None) -> FinancialSnapshot
```

* `as_of` defaults to `settings.as_of`. Complete months are months ending
  before `as_of`'s month. `monthly` is always the last 12 complete months
  (oldest→newest), zero-filled. `historical_months_available` is the count of
  distinct complete months containing at least one committed transaction of any
  kind.
* Income/expense come from committed postings to system accounts with kind
  `income`/`expense`, converted at booking-date FX. Expenses are positive,
  income accounts are negated. Opening balances, transfers and clearing are
  excluded. Trailing statistics are integer medians of the last 3 complete
  months; `spending_by_category` aggregates positive trailing-3 expense system
  posting amounts by category and includes a percentage share of the positive
  total.
* Account balances are ledger-signed and converted at the as-of FX rate.
  `total_assets = Σ asset account base balances + total_holdings`;
  `total_liabilities = -Σ liability base balances`; net worth is the difference;
  liquid funds are asset accounts with subtype `checking|savings|cash`.
* Holdings use the latest `Holding` row per `(account, instrument)` with
  `as_of_date <= as_of` and the latest `Price` per instrument up to the same
  date. Value = `round_half_up(quantity_scaled * price_minor / 1e6)` in the price
  currency, then converted to base. Missing price excludes the position and
  adds `holding_price_missing:<SYMBOL>`. `price_stale` is true when the price's
  own flag is set or its date exceeds the market-staleness threshold. The
  additive `HoldingValuation.currency` field is populated from the instrument.
* Goals are sorted by `target_date, id`. `share = current_saved / target`
  (0 when target ≤ 0), `months_remaining = max(0, month difference)`,
  `required_monthly_minor = ceil(max(0, target_base - saved_base) / max(1, months))`.
* Recurring: if `RecurringItem` rows exist, `refresh_recurring_items` runs so
  statuses/detections are current; if none exist, candidates are computed
  read-only (no writes). Stable UUID5 item ids are derived even before
  persistence. `average_amount_base_minor` and `monthly_equivalent_base_minor`
  are additive fields populated by converting the item amount to base at as-of.
* Market: latest `MarketSnapshot` with `effective_date <= as_of`. `market_stale`
  is true when there is no snapshot or either `fetched_at.date()` or
  `effective_date` is older than the round-up threshold. `rate_regime` uses
  `<1.0 low`, `<3.0 moderate`, else high. `fx_latest_date`/`fx_stale` use
  `latest_rate_date(..., as_of=as_of)`. Missing market data or rates therefore
  surfaces as stale plus warnings (`no_market_snapshot`, `fx_rates_missing`).
* Missing FX for a conversion is never replaced by 1:1. The affected base value
  is 0 and a sorted `fx_missing:FROM->TO:YYYY-MM-DD` warning plus staleness
  flag is emitted.
* `digest` is `FinancialSnapshot.digest` (canonical JSON of all fields except
  `warnings`); empty snapshots and repeated builds are stable.

## 4. Views (`pvcfo/ledger/reports.py`, `pvcfo/engine/overview.py`)

```python
get_accounts_view(session, workspace, *, as_of=None, settings=None)
list_transactions_view(session, workspace, *, account_id=None, category=None,
                       date_from=None, date_to=None, q=None, limit=50, offset=0,
                       as_of=None)  # limit clamped 1..500; q escapes LIKE wildcards
get_ledger_snapshot_view(session, workspace, *, as_of=None, settings=None)
get_fx_view(session, workspace, *, as_of=None, settings=None)
get_goals_view(session, workspace, *, as_of=None, settings=None)
build_overview(session, workspace, *, as_of=None, settings=None)
list_accounts_view = get_accounts_view
```

* Shapes follow `docs/api-contract.md`; formatted money uses `format_minor`.
  Extra keys are additive. `get_ledger_snapshot_view` contains all snapshot
  fields plus `digest`, `snapshot_digest`, nested `snapshot` and a `balances`
  alias of `accounts`.
* Transactions default to newest booking date first; evidence counts come from
  `Evidence` rows. Filters are workspace-scoped and include an optional
  `as_of` cap.
* `/v1/fx` returns the latest stored row per pair with `as_of_date <= as_of`,
  micros plus float rate, per-row and overall staleness.
* Overview mirrors the snapshot: monthly `cashflow` is 12 rows; trailing
  medians feed income/expenses/savings; `liquidity_runway_band` is
  `non_positive` when liquid ≤ 0, `unknown` when there is no history or no
  median expenses, otherwise the §6.2 bands. `liquidity_runway_months` is
  `None` for `unknown` (0.0 for `non_positive`). Dismissed recurring items are
  omitted; goals use the contract's overview keys. `last_import_at` is the latest
  `ImportJob.updated_at`; `recurring_last_seen` is the latest snapshot recurrence
  date.
* `synthetic_data`: `Workspace` has no column for this flag and the API session
  and demo routes report `true`; overview mirrors `true` unless an explicit
  attribute is present on the workspace object.
* Overview totals exclude FX staleness only if no included account/holding is
  stale; holdings make a stale market snapshot affect `net_worth.stale`.

## 5. Portfolio (`pvcfo/engine/portfolio.py`)

`value_position(quantity_scaled, price_minor)`, `allocation_breakdown`,
`allocation_by_asset_class`, `fx_exposure`, `concentration`,
`target_allocation_amounts(total_value_minor, targets)` (weights normalised to
sum 1; rounding remainder goes to the largest-weight bucket), and
`build_portfolio_view(session, workspace, *, as_of=None, settings=None, targets=None)`.

Allocation buckets: `cash` = liquid funds; `equity`/`bonds` from holding
`asset_class`; `other` = total assets minus those (captures non-liquid asset
accounts and real-estate/crypto/fund holdings). Buckets sum to total assets.
FX exposure = non-base asset-account base balances + non-base holdings over
total assets, with a per-currency breakdown. Concentration = largest holding
value / total holdings.

## 6. Scenarios (`pvcfo/engine/scenarios.py`)

```python
ALLOWED_SCENARIO_IDS = ("BASE","INCOME_SHOCK","EXPENSE_SHOCK","PLANNED_PURCHASE",
                        "FX_SHOCK","ASSET_DRAWDOWN","RATE_CHANGE","STRESS")
BaselineInputs(initial_cash_minor, monthly_income_minor, monthly_expenses_minor,
               currency="EUR", investments_minor=0, foreign_assets_minor=0,
               interest_bearing_cash_minor=0, variable_rate_debt_minor=0,
               income_minor=None, expenses_minor=None, derived=False, warnings=[])
run_cashflow(initial_cash_minor, monthly_income_minor, monthly_expenses_minor,
             horizon_months, *, adjustments=None, baseline=None, as_of=None,
             session=None, settings=None) -> dict
run_scenario_set(baseline, horizon_months, scenarios, *, as_of=None, monte_carlo=False,
                 seed=42, paths=5000, session=None, settings=None) -> dict
derive_baseline_from_snapshot(snapshot, *, warnings=None) -> BaselineInputs
```

* If `baseline` is passed to `run_cashflow`, it supplies all baseline fields;
  the three positional money arguments are ignored. `income_minor` and
  `expenses_minor` are aliases that override the monthly fields when not `None`.
* First forecast month = month after `as_of` (default `settings.as_of`).
  `net_cash_flow = income - expenses - one_off + interest_delta`; ending cash
  accumulates from month 0. Metrics follow §3.4: `end_cash_minor`,
  `min_cash_minor` (includes month 0), `min_cash_month` (0 for initial),
  `first_shortfall_month` (first ending < 0), `runway_months` (0 if initial < 0,
  first shortfall index, else null), totals, `net_change_minor`,
  `net_worth_impact_minor`.
* Adjustments:
  * `INCOME_SHOCK`: income × `(1 - reduction/100)` for `start..start+duration-1`
    (rounded half-up); default 100%/3 months.
  * `EXPENSE_SHOCK`: expenses × `(1 + increase/100)`; default 10%/3 months.
  * `PLANNED_PURCHASE`: one-off outflow in `month`; non-base currency converts
    via the session FX rates, else the fixture CSV/JSON (`fx_fixture_csv` /
    market fixture), else `FXRateError` (never 1:1). Normalised params include
    `amount_base_minor`.
  * `FX_SHOCK`: multiplies `foreign_assets_minor` by `(1 + change_pct/100)` at
    end of horizon (if start ≤ horizon); no cash-flow effect.
  * `ASSET_DRAWDOWN`: multiplies `investments_minor` by `(1 - drawdown/100)`.
  * `RATE_CHANGE`: each active month gets
    `round((interest_bearing_cash*bps/10000 - variable_rate_debt*bps/10000)/12)`.
    Optional `start_month`, `duration_months` (default through horizon).
* `net_worth_impact_minor` = scenario end cash − no-adjustment end cash +
  scenario investments − baseline investments + scenario foreign assets −
  baseline foreign assets. Cash-flow stresses, purchases, FX/asset and rate
  impacts all flow through this definition. For `STRESS` with the golden
  adjustments it is −2,850,000.
* Golden oracle (minor units): baseline 3,000,000 / 450,000 / 280,000 → end
  5,040,000; income loss months 1–3 + purchase 1,500,000 in month 6 → month 3
  2,160,000, month 6 1,170,000, month 12 2,190,000, no negative month. Tests and
  `pvcfo/engine/oracle.py` pin these.
* `run_scenario_set` validates ids/types (ids must match non-baseline types),
  returns `baseline`, per-scenario `params`, `metrics`, `monthly`,
  `monte_carlo`, `assumptions`, `calculated_locally`, `inputs_digest`. `BASE`
  takes no params. Simple scenarios use defaults when params are omitted and
  accept params nested under `params` or at top level.
* Monte Carlo: independent normal multipliers (mean 1, CV 10%, clipped at 0)
  for monthly income and expenses, the same multipliers reused across scenarios
  for comparability; fixed seed; default 5,000 paths. Reports
  `probability_shortfall` (any ending cash < 0; initial cash < 0 counts),
  p10/p50/p90 end cash, and a deterministic 10-bucket distribution. It is
  documented normal approximations, not a calibrated market model.
* `derive_baseline_from_snapshot` defaults: initial cash = liquid funds;
  monthly income/expenses = trailing medians; investments = holdings value;
  foreign assets = non-base liquid accounts + non-base holdings; interest-bearing
  cash = savings assets; variable-rate debt = loan/credit-card amounts owed.
  Warnings include snapshot warnings and limited-history notice.

## 7. Forecast (`pvcfo/engine/forecast.py`)

```python
forecast_cashflow(monthly, initial_cash_minor, horizon_months, *, model="baseline",
                  as_of=None, settings=None) -> dict
rolling_origin_evaluate(monthly, *, horizon=3, model="baseline", settings=None) -> dict
```

* Baseline: seasonal-naive (same calendar month one year earlier) when at least
  12 complete months with activity (income or expenses non-zero) exist,
  otherwise trailing median of the last 3 months; income and expenses are
  forecast separately. Explicit `seasonal_naive`/`trailing_median` are accepted;
  `model` values are `baseline|ets|seasonal_naive|trailing_median`.
* ETS uses statsmodels `ExponentialSmoothing` (additive trend/seasonality,
  period 12) only when importable, at least 24 active months exist, and fitting
  succeeds; otherwise it falls back to the baseline and reports
  `statsmodels_unavailable`, `insufficient_history_for_ets`, or `ets_fit_failed`
  plus `ets_fallback_baseline`. ETS is not installed in the current environment.
* Rolling-origin evaluation: origins start at the third training month; each
  origin trains only on months before the forecast origin (no leakage), and
  evaluates net cash flow. MAE, WAPE (`Σ|err| / Σ|actual|`, 0 if denominator 0),
  coverage and `n_origins` are returned. Residual uncertainty is a symmetric
  80%-level interval built from the 80th percentile of absolute residuals;
  `q10_residual_minor`/`q90_residual_minor` are the negative/positive half-width
  bounds. Coverage is the in-backtest proportion inside those bounds.
* Final forecast rows include `interval_low_minor`/`interval_high_minor` around
  **net** cash flow (`net ± half-width`) and extra ending-cash interval keys.
  When there are no residuals the intervals are `null`.
* Output: `model` (actual method), `requested_model`, `as_of`, `months`,
  `initial_cash_minor`, `monthly`, `backtest`, `warnings`, `assumptions`.
  Zero/empty history is handled with `no_historical_data` and zero flows.

## 8. Recurring and anomalies

`pvcfo/engine/recurring.py`:

* A candidate groups committed negative-amount expense-category transactions
  (negative primary ledger delta) by `(merchant_key_for(counterparty or
  description or reference), currency)` up to `as_of`. Known catalogue merchants
  whose `MerchantProfile.recurring` is false are skipped; unknown merchants are
  still evaluated on cadence/amount evidence. (This catalogue guard was added in
  the shared workspace during integration.)
* Median day intervals map to cadences: weekly 5–9, monthly 26–35, quarterly
  80–100, annual 340–390. Minimum occurrences: weekly ≥4, monthly/quarterly/
  annual ≥3.
* Amount tolerance: include occurrences within
  `max(3.5 * MAD / 0.6745, 10% of median, 100 minor)` of the median; recompute
  stats on the consistent subset, which must still meet the occurrence minimum.
* Confidence = 0.40·count score + 0.30·interval regularity + 0.20·amount
  regularity + 0.10·consistency ratio, clamped to [0,1], rounded to 4 decimals.
  Next expected date = last seen + 7 days/1/3/12 months for weekly/monthly/
  quarterly/annual.
* `refresh_recurring_items(session, workspace_id, as_of)` upserts using stable
  UUID5 `("recurring", workspace_id, merchant_key, currency)` and preserves
  confirmed/dismissed status; stale items are retained. `confirm_recurring` and
  `dismiss_recurring` update status (accept an id or a `RecurringItem`).
* `monthly_equivalent_minor(item_or_cadence, amount_minor=None)`:
  weekly×52/12, monthly×1, quarterly/3, annual/12 (half-up). Dismissed items
  are excluded by `total_monthly_equivalent_minor` unless requested.
* `evaluate_recurring(predicted, labels, *, negative_keys=None, include_dismissed=False)`
  treats labels as merchant-key positives/negatives (mapping bool, list of ids,
  or structured dicts/objects). Returns precision, recall, FPR, F1 and counts;
  no negatives ⇒ FPR uses observed false positives with TN=0.

`pvcfo/engine/anomalies.py`:

* For each committed negative expense transaction, baseline = same expense
  category and currency over the six calendar months strictly before the
  transaction's month (rolling, no future leakage). Minimum baseline size 3.
  `z = 0.6745*(x - median)/MAD`; if MAD is zero the scale falls back to
  `max(0.10*|median|, 1)`. Flag when `|z| ≥ threshold` (default 3.5) and
  `|x - median| ≥ absolute_floor_minor` (default 500). Default target window is
  all history up to `as_of`; `since`/`until` narrow it. Results are dicts with
  tx id, category, amounts, median/MAD, deviation, z-score, threshold, reason(s).
* `evaluate_anomalies(predicted, labels, *, negative_keys=None)` evaluates
  transaction-id labels with the same precision/recall/FPR helper.

## 9. Oracle and tests

`pvcfo/engine/oracle.py` independently stores golden values and checks cash-flow
identities, snapshot totals, runway and golden scenario results; it is used by
tests and local verification, not by production calculations. Unit tests live
under `tests/unit/test_{ledger,engine,fx,forecast,scenario,recurring,snapshot,portfolio}*.py`
with shared temporary-database helpers in `tests/fixtures/ledger/helpers.py`.

## 10. Deviations / integration notes

* The contract's `pvcfo/core/catalog` path does not exist; the taxonomy is
  `pvcfo/core/categories.py` and is used there.
* `pvcfo/db/models.py` has no `synthetic_data` column on `Workspace`; the API
  session/demo routes hardcode `true`, and overview mirrors that.
* `HoldingValuation.currency` and `RecurringView.average_amount_base_minor` /
  `monthly_equivalent_base_minor` were added to `types.py` during integration
  and are populated by the snapshot. Base recurring amounts use as-of FX
  conversion of the item average (the synthetic label oracle uses booking-date
  FX per transaction; identical for base-currency items).
* Snapshot/portfolio degrade gracefully on missing FX/prices (zero base value,
  warnings, stale flags) rather than raising; FX lookups themselves still raise
  `FXRateError`.
* The privacy compiler's runway band treats `<3` history months as `unknown`;
  overview uses the contract's "no history" test (`historical_months_available
  == 0`) for its display band. The compiler remains authoritative for outbound
  DTO bands.
* The API PATCH route pre-validates transfer/opening category changes and raises
  a 422 `ValidationError`; the ledger service raises a 409
  `CategoryChangeNotAllowedError`. Aligning the route to 409 would match
  `docs/api-contract.md`.
