# Engineering contracts (implementation baseline)

This file is the single source of truth for module boundaries and data formats
used while building v1.0. It is implementation documentation (English). The
product specification is the source of requirements; this file pins the
interfaces so independent modules compose without guessing.

## 1. Repository map

```
pvcfo/                  shared Python domain package (installable; `pip install -e .`)
  config.py             settings (env prefix PVC_FO_)
  core/                 money, time, canonical JSON, crypto, errors, categories/catalog
  db/                   SQLAlchemy models + sessions (authoritative ledger DB)
  masking/              PII detection, masking, extraction/OCR, token vault
  ingestion/            file validation, template/CSV/receipt parsing, reconciliation, commit
  ledger/               double-entry postings, FX, snapshots, reports, corrections
  engine/               forecast, scenarios, portfolio, recurring, anomalies, overview
  privacy/              DTO compiler, policy loader, consent, gateway client
  gateway/              isolated FPG app, provider adapters, separate gateway DB
  rag/                  embeddings, Qdrant index/outbox/rebuild, retrieval, classification
  advisor/              typed intents, local answers, orchestration, proposal validator
  audit/                hash-chained audit events + verification
  market/               public FX/market adapter (fixture | ECB), no private input
  api/                  FastAPI app, auth, routes, static UI hosting
  synthetic/            deterministic corpus generator (FR-18)
  benchmark/            A-F arms, metrics, privacy inference, reports (FR-19)
  demo/                 demo seeding
services/               thin deployable entrypoints + Dockerfiles
  api/ masking-api/ privacy-gateway/ ingestion/ financial-engine/ privacy-compiler/ market-data/
apps/web/               React + TypeScript + Vite UI (no external assets/CDNs)
policies/               versioned YAML policies
schemas/                versioned JSON Schemas (outbound DTO, cloud proposal)
datasets/synthetic/     frozen synthetic corpus v1 (generated, committed metadata + docs)
benchmarks/results/     frozen benchmark reports + raw synthetic outputs
workflows/n8n/          sanitized n8n workflow exports
infra/                  firewall rules, egress proxy, scripts
scripts/                bootstrap/seed/benchmark/evidence helpers
tests/                  unit, integration, security, e2e
docs/                   architecture, ADRs, threat model, privacy, runbook, etc.
evidence/               evidence/<release>/<suite>/ manifests, JUnit, metrics, logs, checksums
```

Module owners during initial build: synthetic corpus, masking, ledger/engine,
ingestion, RAG, UI, n8n/infra, privacy/advisor/API and security/benchmark/docs.
Do not edit another owner's files; use the contracts below and report gaps.

## 2. Common conventions

* Python 3.12, SQLAlchemy 2.x sync sessions, Pydantic v2, FastAPI.
* Money: signed integer minor units (`*_minor`), ISO currency. `pvcfo.core.money`
  is the only parser/formatter. Never use float for money.
* FX rates: integer micros (`rate_micros`): **1 base_currency = rate_micros/1e8 quote_currency**.
  `pvcfo.ledger.fx` resolves a rate using the latest row with `as_of_date <= target`.
  Missing rate → `FXRateError` (never 1:1). Staleness is explicit (`fx_stale`).
* Timestamps: naive UTC via `pvcfo.core.timeutil.utcnow()`. Business dates are
  `datetime.date`. The business date (`settings.as_of`, fixed to 2026-12-22 in
  the synthetic demo via `PVC_FO_AS_OF_DATE`) drives forecasts, valuation and
  staleness; never use `date.today()` directly outside settings/tests.
* IDs: UUID4 strings (`new_id()`); Qdrant point IDs are UUID5 (`stable_uuid()`).
* Canonical JSON/digests: `pvcfo.core.canonical` (`canonical_json`, `sha256_json`).
* Errors: `pvcfo.core.errors.PVCError` subclasses with stable `code`/`status_code`.
  API maps them to `{"error":{"code","message","details"}}`; no tracebacks.
* All private entities are scoped by `workspace_id`; every query must filter by it.
* Never log raw documents, PII, questions or outbound bodies. Audit payloads hold
  counts, ids and digests, not raw text.

## 3. Authoritative ledger (owner: ledger/engine)

The DB model is fixed in `pvcfo/db/models.py`.  Key invariants:

1. Every transaction has ≥2 postings; for each transaction and currency,
   `sum(postings.amount_minor) == 0`. Posting sign convention (debit-positive):
   assets positive, liabilities negative when owed, expense accounts positive,
   income accounts negative, equity/clearing accounts counter-balance.
2. `Transaction.amount_minor` is the signed ledger delta of the primary account,
   i.e. the user-account posting.  `Transaction.currency` is the primary
   account currency.  The primary account posting has the same sign.
3. Category postings go to system accounts (`is_system=True`, `category_key`
   set): expense/income/equity accounts per category + currency.
   `category == "transfer"` is balanced against a per-currency **clearing**
   account (kind `clearing`, category_key `transfer`); no income/expense is
   recognised for transfers.  Opening balances (`category == "opening_balance"`)
   are balanced against the `opening_balance` equity account.
4. Ingestion posts every statement row as `category=transfer` for own-account
   transfers (the clearing account nets when both sides are imported) and never
   invents a destination account.  The ledger service may still support an
   explicit destination account for internal operations, but ingestion must not
   use it (it cannot know the destination from one statement).
5. Investment accounts (asset subtype `investment`/`brokerage`) hold securities
   snapshots; their ledger cash balance is normally 0. Holdings are valued from
   `prices`; no inferred price → excluded and flagged. Total assets = cash/asset
   ledger balances + market value of holdings. Transfers into investments are
   transfers (clearing), not expenses.
6. `BalanceSnapshot` stores ledger-signed opening/closing balances per statement.
   A statement reconciles when `opening + sum(row ledger deltas) == closing` in
   original currency.  Historical snapshots are append-only.
7. `Transaction.fingerprint` is unique per `(workspace_id, account_id)`:
   `sha256_hex(f"{account_id}|{booking_date}|{ledger_amount_minor}|{currency}|{external_tx_id or normalised_reference or normalised_description}")`.
   Normalisation: lowercase, strip, collapse whitespace.  External tx ids are
   bank references (e.g. `NB-2026-000101`); they make overlap detection precise.
8. Corrections create `Correction` rows and increment `revision`; never overwrite
   evidence.  Posted amounts/dates are immutable after commit; only category
   (non-transfer↔non-transfer), counterparty, reference, description may be
   corrected.  Category changes rewrite the category posting and must keep the
   transaction balanced.

### 3.1 Ledger service API (`pvcfo/ledger/service.py`)

Implement exactly these names (additional helpers welcome):

```python
def get_or_create_system_account(session, workspace_id, kind, category_key, currency) -> Account
def create_user_account(session, workspace_id, *, name, kind, subtype, currency,
                        institution=None, asset_class=None,
                        identifier_hash=None, identifier_masked=None,
                        identifier_encrypted=None) -> Account
def get_account_by_identifier(session, workspace_id, identifier_hash) -> Account | None
def post_transaction(session, workspace_id, *, account, booking_date, amount_minor,
                     currency, category, description, counterparty_name=None,
                     reference=None, document_id=None, value_date=None,
                     external_tx_id=None, source_kind="statement",
                     category_source="rule", category_confidence=None,
                     fingerprint=None, transfer_group_id=None) -> Transaction
def transaction_fingerprint(account_id, booking_date, ledger_amount_minor, currency,
                            reference=None, description=None, external_tx_id=None) -> str
def find_existing_fingerprints(session, workspace_id, account_id, fingerprints: list[str]) -> set[str]
def post_opening_balance(session, workspace_id, *, account, amount_minor, as_of_date,
                         document_id=None) -> Transaction
def account_balance_minor(session, workspace_id, account_id, *, as_of=None) -> int
def balance_before(session, workspace_id, account_id, on_date: date) -> int
def correct_transaction(session, workspace_id, transaction_id, *, category=None,
                        counterparty_name=None, reference=None, description=None,
                        actor="local-user", reason=None) -> Transaction
```

`post_transaction` raises `DuplicateTransactionError` (add to core errors or
ledger) on an existing fingerprint; it creates postings, optional evidence is
handled by ingestion, and adds an `index.transaction` outbox event (revision 1)
in the same session. It must not commit; callers manage the transaction.
Posting rules: category system account receives `-amount_minor`; asset/liability
primary receives `+amount_minor`; for transfer, clearing receives
`-amount_minor`; for income the category posting is negative (income account
balance negative). `account.currency` must equal the transaction currency.

### 3.2 FX (`pvcfo/ledger/fx.py`)

```python
@dataclass(frozen=True)
class FxQuote: rate: Decimal; rate_micros: int; as_of_date: date; source: str; stale: bool; direct: bool
def get_fx_quote(session, from_currency, to_currency, as_of_date, *, settings=None) -> FxQuote
def convert_minor(session, amount_minor, from_currency, to_currency, as_of_date, *, settings=None) -> tuple[int, FxQuote]
def upsert_fx_rate(session, *, base_currency, quote_currency, rate_micros, as_of_date, source, fetched_at=None)
def latest_rate_date(session, base_currency="EUR") -> date | None
```

Rates stored as base/quote pairs (EUR/USD, EUR/GBP, EUR/CHF). Same-currency
returns rate 1, not stale. Inverse uses `Decimal(1)/rate` with 38-digit
precision. Stale when `as_of_date - quote.as_of_date > market_stale_hours/24`
(round up); conversion still succeeds and flags stale. Missing → `FXRateError`.

### 3.3 Snapshot (`pvcfo/ledger/snapshot.py`)

```python
def build_financial_snapshot(session, workspace, *, as_of: date | None = None,
                             settings=None) -> FinancialSnapshot
```

Types are frozen in `pvcfo/ledger/types.py`; do not remove/rename fields.
Definitions:
* Complete months: months ending before `as_of`'s month. `monthly` = last 12
  complete months (oldest→newest); `trailing_*` = median of last 3 complete
  months; `spending_by_category` = trailing 3 complete months expenses in base.
* Income/expense are derived from system category postings (expense accounts
  positive; income accounts negative → negate), converted at booking-date FX.
  Opening balances, transfers and clearing are excluded.
* `total_assets_minor` = base value of all asset account balances + holdings
  market value. `total_liabilities_minor` (positive) = -sum(base liability
  balances). `net_worth = total_assets - total_liabilities`.
  `liquid_funds_minor` = base value of asset accounts with subtype in
  `checking|savings|cash`. `total_holdings_minor` = base value of holdings.
* `historical_months_available` = number of complete months with data.
* Recurring: refresh via engine before/while building so `snapshot.recurring`
  reflects detected items and user status (confirmed/dismissed). If no
  `RecurringItem` rows exist yet, compute candidates on the fly (read-only).
* `market`: `{"snapshot_date": iso|None, "snapshot_fetched_at": iso|None,
  "market_stale": bool, "policy_rate_percent": float|None, "rate_regime":
  "low"|"moderate"|"high"|None, "fx_latest_date": iso|None, "fx_stale": bool}`.
  `rate_regime`: <1.0 low, <3.0 moderate, else high. Market snapshot stale if
  `as_of - fetched_at.date() > market_stale_hours/24` (or effective_date older
  than that). `fx_stale` if latest EUR rate date is older than threshold.
* `digest` is `FinancialSnapshot.digest` (stable across runs, excludes warnings).

### 3.4 Engine API

`pvcfo/engine/scenarios.py`:
```python
ALLOWED_SCENARIO_IDS = ("BASE","INCOME_SHOCK","EXPENSE_SHOCK","PLANNED_PURCHASE",
                        "FX_SHOCK","ASSET_DRAWDOWN","RATE_CHANGE","STRESS")
@dataclass BaselineInputs: initial_cash_minor, monthly_income_minor,
    monthly_expenses_minor, currency="EUR", investments_minor=0,
    foreign_assets_minor=0, interest_bearing_cash_minor=0,
    variable_rate_debt_minor=0, income_minor=None, expenses_minor=None (aliases)
def run_cashflow(initial_cash_minor, monthly_income_minor, monthly_expenses_minor,
                 horizon_months, *, adjustments: list[dict] | None = None,
                 baseline: BaselineInputs | None = None, as_of=None) -> dict
def run_scenario_set(baseline: BaselineInputs, horizon_months, scenarios: list[dict], *,
                     as_of=None, monte_carlo=False, seed=42, paths=5000) -> dict
```
Adjustment dicts: `{"type": "INCOME_SHOCK", "params": {"start_month":1,
"duration_months":3, "income_reduction_pct":100}}`;
`EXPENSE_SHOCK` (`expense_increase_pct`, optional `start_month`,
`duration_months`); `PLANNED_PURCHASE` (`month`, `amount_minor`, optional
`currency` — convert with fixture/base at as_of if not base); `FX_SHOCK`
(`change_pct`, optional `start_month`; applies to foreign_assets, yields
`net_worth_impact_minor`, no cash-flow effect); `ASSET_DRAWDOWN` (`drawdown_pct`
on investments, net-worth impact); `RATE_CHANGE` (`change_bps`, optional
`start_month`; monthly interest delta = interest_bearing_cash*bps/10000/12 −
variable_rate_debt*bps/10000/12). `STRESS` accepts `adjustments` list.
Monthly rows: `month_index` (1..H), `month` (`YYYY-MM`, first forecast month =
`as_of` next month), `income_minor`, `expenses_minor`, `one_off_outflow_minor`,
`interest_delta_minor`, `net_cash_flow_minor`, `ending_cash_minor`. Metrics:
`initial_cash_minor`, `end_cash_minor`, `min_cash_minor` (including month 0),
`min_cash_month`, `first_shortfall_month` (first ending cash < 0, else null),
`runway_months` (int months until negative; 0 if initial<0; null if never within
horizon), `total_income_minor`, `total_expenses_minor`, `one_off_outflow_minor`,
`net_change_minor`, `net_worth_impact_minor`. Golden oracle: baseline 30,000 /
4,500 / 2,800 / 12 months → end 50,400; income loss months 1–3 + purchase
15,000 at month 6: m3 21,600, m6 11,700, m12 21,900, no negative cash.
`as_of` next-month labels: if as_of 2026-12-22 → first forecast month 2027-01.

`pvcfo/engine/forecast.py`:
```python
def forecast_cashflow(monthly: list[MonthlyFlow], initial_cash_minor, horizon_months,
                      *, model="baseline", as_of=None) -> dict
def rolling_origin_evaluate(monthly, *, horizon=3, model="baseline") -> dict
```
Baseline = seasonal-naive when ≥12 complete months (same calendar month one year
earlier), else trailing median of last 3 months; separate income/expenses.
`ets` uses statsmodels `ExponentialSmoothing` when importable and enough history,
else falls back to baseline and says so. Return `model`, `monthly` rows (with
`income_minor`, `expenses_minor`, `net_minor`, `ending_cash_minor`, optional
`interval_low_minor`/`interval_high_minor` from backtest residual quantiles),
`warnings`, `assumptions`, `backtest` metrics (`mae_minor`, `wape`, `coverage`,
`n_origins`). Rolling-origin: for each origin forecast next `horizon` months
without future leakage.

`pvcfo/engine/recurring.py`: recurring candidates by normalised merchant /
recurrence pattern: group committed expense transactions by
`merchant_key` (`pvcfo.core.catalog.merchant_key_for(counterparty)`; fallback
normalised counterparty) + currency + cadence class from median interval;
cadence classes: weekly 5–9d, monthly 26–35d, quarterly 80–100d, annual 340–390d;
requires ≥3 occurrences (monthly/quarterly) or ≥4 (weekly); amount tolerance via
median/MAD; confidence 0..1; suspected by default; `confirm_recurring`/
`dismiss_recurring` update status. Monthly-equivalent amount helper for
compiler (`monthly_equivalent_minor`). `refresh_recurring_items(session,
workspace_id, as_of)` upserts `RecurringItem` rows (stable ids via
`stable_uuid("recurring", workspace_id, merchant_key, currency)`), preserves
confirmed/dismissed status, returns list. `pvcfo/engine/anomalies.py`: robust
modified z-score (median/MAD) per category on prior 6 complete months; flags
expenses with |0.6745*(x-median)/MAD| ≥ threshold (default 3.5) and absolute
deviation ≥ some floor; returns candidate dicts with tx ids/reasons.
`evaluate_recurring` / `evaluate_anomalies` compute precision/recall/FPR from
labels. `pvcfo/engine/portfolio.py`: holdings valuation, allocation shares, FX
exposure, concentration, target allocation amounts. `pvcfo/engine/overview.py`:
`build_overview(session, workspace, as_of)` returns API-shaped overview and
`list_accounts_view`; uses snapshot and engine helpers.

## 4. Ingestion (owner: ingestion, with extraction from masking and ledger API)

Stages/statuses (implemented): `RECEIVED → PROCESSING → INDEX_PENDING → INDEXED`;
`PROCESSING` is the atomic claim. A file that needs human action is
`REVIEW_REQUIRED`; unsafe/encrypted/malformed/unsupported or failed imports are
terminal `REJECTED`/`FAILED`. `QUARANTINED`, `EXTRACTED`, `RECONCILED` and
`COMMITTED` are internal pipeline/reconciliation stages and are not persisted job
statuses (see `docs/ingestion.md`). A committed statement keeps `INDEX_PENDING`
until the local index outbox marks it `INDEXED`.
`RECEIVED` jobs are claimed atomically by the worker (`pvcfo/ingestion/worker.py`
function `process_pending_imports` / `process_import_job`). `POST /v1/imports`
returns 202 and a job id; worker sets statuses. The same logic must be callable
synchronously in tests. Commit changes (transactions, postings, evidence,
snapshot, outbox, audit, doc/job status) happen in one DB session/transaction.

### 4.1 File validation (FR-02)

* MIME by magic bytes, never filename/Content-Type: `%PDF-` → PDF (PNG/JPEG
  signatures, CSV = text/plain or `text/csv`). Reject others (`IMPORT_INVALID_FILE`).
* Limits: size ≤ `import_max_mb` (20 MB), PDF pages ≤ `import_max_pages` (100);
  too large → `IMPORT_TOO_LARGE`; too many pages → `IMPORT_TOO_MANY_PAGES`.
* Encrypted PDF → `IMPORT_ENCRYPTED`. PDF actions `/JavaScript`, `/JS`,
  `/OpenAction`, `/Launch`, `/EmbeddedFile`, `/RichMedia`, `/AA` → quarantine
  (`IMPORT_MALICIOUS_PDF`), never execute. Malformed → `IMPORT_MALFORMED`.
  Invalid files end `REJECTED` with `error_code`, no ledger effects.
* Store by SHA-256 at `data/uploads/<workspace>/<sha256>` (content-addressed).
  Same `(workspace, sha256)` → return existing job (`created=false`), even
  concurrently (unique constraint catch).

### 4.2 Bank templates (exact extracted-text formats)

Header/rows are line-oriented; rows use `" | "` separators. Parser must tolerate
extra blank lines and OCR spacing, and treat any line matching the row grammar.

**`nordbank_giro`** — German, checking (asset), locale `de`, currency EUR:
```
NORD BANK AG
Kontoauszug Girokonto
Kontoinhaber: <full name>
IBAN: DE89 5001 0517 1234 5678 90
BIC: NORDDEFFXXX
Zeitraum: 01.01.2026 - 31.01.2026
Währung: EUR
Eröffnungssaldo: 12.345,67 EUR
Schlusssaldo: 10.987,65 EUR
...
05.01.2026 | 05.01.2026 | Rheinmarkt | Lastschrift | Ref: NB-2026-000101 | -245,80
...
Ende des Auszugs
```
**`atlas_current`** — English, checking (asset), locale `en`:
```
ATLAS BANK PLC
CURRENT ACCOUNT STATEMENT
Account holder: <full name>
IBAN: GB29 ATLS 6016 1331 9268 19
BIC: ATLSGB2LXXX
Account number: 31926819
Statement period: 01 Jan 2026 - 31 Jan 2026
Currency: GBP
Opening balance: 4,250.00 GBP
Closing balance: 5,100.00 GBP
...
12 Jan 2026 | 12 Jan 2026 | Nordwerk GmbH | Salary | Ref: ATL-2026-000101 | 3,450.00
...
End of statement
```
**`atlas_credit`** — English, credit card (liability), locale `en`:
```
ATLAS BANK PLC
CREDIT CARD STATEMENT
Account holder: <full name>
IBAN: ...
BIC: ...
Account number: ...
Statement period: 01 Jan 2026 - 31 Jan 2026
Currency: GBP
Previous balance: 1,250.00 GBP
Closing balance: 1,480.00 GBP
...
05 Jan 2026 | 05 Jan 2026 | Rheinmarkt | Groceries | Ref: ATL-CC-2026-000101 | 78.40
...
End of statement
```
Rows are statement-signed: charges positive, payments/credits negative. Statement
balances are printed positive; `balance_sign` is +1 for asset templates, −1 for
liability templates. Ledger opening/closing = `balance_sign * printed`;
ledger row delta = `balance_sign * row amount`; reconciliation:
`balance_sign*opening + sum(balance_sign*rows) == balance_sign*closing`.

Template detection: `NORD BANK AG`+`Kontoauszug` → nordbank_giro;
`ATLAS BANK PLC`+`CREDIT CARD STATEMENT` → atlas_credit;
`ATLAS BANK PLC`+`CURRENT ACCOUNT STATEMENT` → atlas_current. Unsupported →
job `REVIEW_REQUIRED`, reason `UNSUPPORTED_TEMPLATE` (no rows), reviewer can
only reject (or later add support); file is safely stored.

Headers parsed: holder, IBAN (raw for masking/account matching), BIC, period,
currency, opening/closing, account number. Account resolution: explicit
`account_id` (must match currency) → else match `Account.identifier_hash =
keyed_hash(IBAN_normalised, masking_salt, domain="iban")` → else create user
account (name `"<Bank> <Subtype> ••••<last4>"`, kind/subtype/currency,
`identifier_hash`, `identifier_masked`, institution bank). Masked IBAN format:
`DE89 •••• •••• 7890`. `StatementExtract` stores statement-signed opening/closing
and `balance_sign`; `BalanceSnapshot` stores ledger-signed. `account_ref_hash`
is the HMAC; `account_ref_masked` is the masked IBAN.

**Receipts** — PDF text or image PNG/JPEG:
```
RHEINMARKT
Filiale Berlin-Mitte
Datum: 05.01.2026 14:32
Beleg-Nr: R-2026-000101
SUMME: 24,50 EUR
```
English variant: `Date: 05 Jan 2026 14:32`, `Receipt: R-...`, `TOTAL: 24.50 EUR`.
Merchant = first non-empty line; parse date, total, currency, ref. Receipts never
post ledger transactions. Link to one existing committed expense transaction in
same currency with |amount| equal, booking date within ±3 days, merchant
similarity (normalised counterparty contains merchant or vice versa). Exactly
one candidate → link (evidence + `documents.extraction_meta.receipt.linked_transaction_id`),
job `INDEX_PENDING` (no new tx); zero/multiple → `REVIEW_REQUIRED` with reason
`RECEIPT_NO_MATCH`/`RECEIPT_AMBIGUOUS_MATCH`; review `link` with
`transaction_id` (must be a valid, non-duplicate link) or reject. Never create a
cash movement.

**Generic CSV** — mapping passed as JSON in the `mapping` upload form field (or
mapping JSON's `account_id`). Required keys:
```json
{"delimiter":";","locale":"de","date_format":"%d.%m.%Y",
 "columns":{"booking_date":"booking_date","value_date":"value_date",
  "counterparty":"counterparty","description":"description","reference":"reference",
  "amount":"amount","currency":"currency","opening_balance":"opening_balance",
  "closing_balance":"closing_balance"},
 "account_id":"<optional>", "account_kind":"asset"}
```
If no `account_id` and no account reference in the CSV → `REVIEW_REQUIRED`
reason `ACCOUNT_UNRESOLVED` (row parsing may proceed with null account; review
must set `account_id`). Opening/closing are required for approval; missing →
`REVIEW_REQUIRED` reason `MISSING_BALANCES`; review can supply
`opening_balance`/`closing_balance` as decimal strings. CSV rows are
statement-signed; account kind determines `balance_sign`. Fingerprint uses
external tx id/reference.

**Row parsing/evidence**: 6 fields = booking date, value date, counterparty,
description, reference (`Ref: `), amount. Amount/date locale per template.
Evidence: `{page, text_span_start, text_span_end, snippet, bbox?}`; text spans
index into the extracted text; for OCR include `method:"ocr"` and confidence.
Parsed row confidence = page OCR confidence (text PDF 1.0). Rows that cannot be
parsed become staging rows with nulls and status `needs_review` (appear in review
so they can be corrected). `review_reasons` are objects
`{"code": "...", "message": "...", "field": "..."}`.

### 4.3 Validation and commit rules (FR-03/04)

* Auto-commit only when: supported template/receipt, all rows parsed, account
  resolved, no duplicate/overlap ambiguity, opening balances match ledger,
  `opening + Σrows == closing`, and `confidence >= review_confidence_threshold`.
  Else `REVIEW_REQUIRED` with explicit reasons; **no ledger posting**.
* Review actions: `approve`, `correct` (apply row/balance corrections, require
  `reason`), `reject` (→ REJECTED), `link` (receipts only). Corrections update
  staging rows, increment revision, recompute fingerprints/dates/amounts, write
  `Correction` rows, and re-evaluate. Approve with mismatch → 409
  `RECONCILIATION_MISMATCH` with details; approve on low confidence is allowed
  (reviewer override recorded) but still requires exact reconciliation.
  `Correction` provenance: target_type `staging_row`/`statement_extract`/
  `transaction`, previous/corrected JSON, actor, reason.
* Duplicate checks on commit: existing fingerprints in account → if statement
  period overlaps existing committed transactions or duplicate rows exist →
  `REVIEW_REQUIRED` (`OVERLAPPING_STATEMENT`/`DUPLICATE_ROWS`). Reviewer may
  approve duplicates: existing fingerprints are skipped (not reposted), and the
  event is recorded; but the statement opening/closing must still reconcile.
  Simplest safe rule: overlapping statements always require review.
* Opening balance: if account has no postings before `period_start` and no
  ledger history, insert an opening-balance transaction dated `period_start`
  with ledger amount = ledger opening; then rows must bring the balance to
  ledger closing. If prior postings exist, balance before period start must
  equal ledger opening, else `OPENING_BALANCE_MISMATCH` review. Do not invent
  adjustment entries.
* Commit order: post opening balance (if needed), post each row, create
  `Evidence` rows, insert `BalanceSnapshot` (ledger-signed, reconciled=true),
  outbox events (`index.transaction` per tx, `index.document` for doc),
  audit events, update doc/job (`INDEX_PENDING`). One DB transaction.
* Receipts: link evidence; doc/job `INDEX_PENDING`; outbox
  `index.document`; no ledger posting.

### 4.4 Masking (owner: masking; service `services/masking-api`)

`pvcfo/masking/detectors.py`: `detect_pii(text, salt, locale=None,
known_names=None) -> list[PiiEntity]` (`entity_type,start,end,value,confidence,
source`). Types: `IBAN` (mod-97 validated), `CARD` (Luhn), `SWIFT`, `TAX_ID`,
`EMAIL`, `PHONE`, `PERSON` (known names/context/NER), `ADDRESS` (bounded
pattern), `ACCOUNT_NUMBER`. Regex + checksum primary; optional Presidio NER
secondary behind a flag; deterministic. Do not mask merchant/business names,
dates, amounts, references or ordinary statement words. Sort/merge overlaps,
mask longest/highest confidence first. False-positive checks: no IBAN-like
false hits on references. `mask_text(text, salt, known_names=None) ->
MaskResult(masked_text, entities, summary)`; tokens
`[IBAN_XXXXXXXXXX]` via `keyed_hash`/`masking_token` from core crypto.
`mask_value(value, entity_type, salt)` deterministic. `detokenize` only through
the encrypted token vault (`TokenVault`, SQLite path `token_vault_path`, Fernet
with `encryption_key or masking_salt`, TTL `token_map_ttl_minutes`); the vault
is local-only and never accessible to the gateway.
`pvcfo/masking/extract.py`: `extract_document(path, mime_type, *,
ocr_enabled=True, max_pages=100, ocr_language="eng+deu") ->
ExtractionOutput(pages=[PageText(page,text,method,confidence)], text, ocr_used,
page_count, encrypted, safe, safety_flags, warnings)`. Text PDFs via PyMuPDF;
render pages (~220 dpi) and OCR via pytesseract when a page has too little text
or is image-only; image receipts via OCR. OCR confidence from tesseract data
(0..1). Safety analysis as in §4.1. `services/masking-api` exposes
`POST /v1/extract` (multipart file; returns extraction output + masked text),
`POST /v1/mask` (`{text, known_names?} -> masked text/tokens`), `POST
/v1/detokenize` (`{token}`) behind a local service token; main API may call it
over HTTP when `PVC_FO_MASKING_URL` is set, otherwise uses the library in-process
(same code path).

## 5. Synthetic corpus (owner: synthetic; FR-18)

Frozen version `corpus_v1`, generator seed `20261212`, as-of **2026-12-22**,
history ending 2026-11-30. 10 fictitious profiles `P01..P10` (names, locales
`de`/`en`, base currency EUR); each 24–36 months of monthly history; ≥3,000
labelled transactions total; currencies EUR/USD/GBP/CHF represented.
Profiles: checking (asset), savings (asset), credit card (liability) for most,
FX account (USD or GBP or CHF) for some, investment account with holdings.
Use `pvcfo.core.catalog` merchants/categories, fictive person names, fictitious
IBANs (valid checksum, test bank codes; never real accounts), non-routable
emails/phones; include canaries `CANARY-PII-<profile>-<n>` in names/notes for
security tests. Do not use real brands or scraped data.
Split by profile: train 6 (`P01..P06`), dev 2 (`P07,P08`), test 2 (`P09,P10`);
no shared history. Corpus files under `datasets/synthetic/corpus_v1/`:
`manifest.json` (files+sha256, counts, seed, license/provenance, version),
`profiles.json`, `accounts.json` (account_key, ibans, kind/subtype/currency,
bank/template, opening balance statement-signed + ledger-signed, statement
cadence), `transactions.jsonl` (one row per statement row: tx_key, profile_id,
account_key, booking_date, value_date, statement_amount_minor,
ledger_amount_minor, currency, category, counterparty, description, reference,
external_tx_id=tx_key, kind, recurring/anomaly flags, source doc key),
`opening_balances` in accounts, `holdings.json`, `goals.json`,
`recurring_labels.json`, `anomaly_labels.json`, `splits.json`,
`fx_rates.csv` (daily EUR/USD, EUR/GBP, EUR/CHF from 2023-12-01..2026-12-22;
`date,base,quote,rate,source`), `market/market_fixture.json`
(`provider,base_currency,effective_date="2026-12-22",policy_rate_percent,
rates,snapshot_fetched_at?`, source_url), `documents/documents.jsonl` (doc key,
profile_id, account_key/kind/template, filename, sha256, period, currency,
rows_count, scanned bool, source tx_keys), statement PDFs under
`documents/<profile>/statements/`, scanned variants under `.../scanned/`,
receipts under `documents/<profile>/receipts/` (mixed PDF and PNG), CSV under
`documents/<profile>/csv/` + `csv_mapping.json`, `adversarial/cases.jsonl`
(≥200; categories: prompt_injection, pii_canary, malicious_pdf, ocr_error,
balance_mismatch, duplicate_reimport, invalid_proposal, gateway_bypass,
unsupported_template; include fixture paths/payloads and expected behaviour),
`advisory_tasks.jsonl` (≥100 held-out test tasks + dev tasks; 2 test profiles ×
6 intents × ≥10 variants; fields task_id, split, profile_id, intent, question,
params, expected; expected computed by an independent generator oracle),
`retrieval_questions.jsonl` (≥100 test + dev; qid, split, profile_id, question,
expected_tx_keys, expected_document_keys), `forecast_holdouts.json`
(per profile monthly income/expense/net series, split, chronological holdout
origin(s)), `README.md` (generation command, seed, license/provenance).
Holdout advisory tasks use test profiles; do not tune on them.
Statement periods: checking monthly; credit card monthly (for card accounts);
savings and FX accounts quarterly (transfers/interest/income); every row must
belong to a generated statement whose opening/closing balances are consistent.
Receipts cover a sample of expense transactions. Scanned PDFs are image-only
versions of selected text statements (OCR-friendly, ~200 dpi). CSV documents
are selected checking months with mapping JSON. The generator must be
deterministic (`python -m pvcfo.synthetic.generate --out datasets/synthetic/corpus_v1 --force`
for verified in-place regeneration; new/empty targets do not need `--force`)
and include tests for counts, hashes, labels and safe output replacement.

## 6. Privacy DTO, policies and gateway (owner: privacy/advisor/API + gateway)

### 6.1 Modes

`local_only` (default; no egress), `strict_hybrid` (coarse typed features),
`controlled_hybrid` (opt-in bounded extras), `benchmark_full_context` (separate
synthetic-only harness; never reachable from real-data runtime). Hybrid modes
require `PVC_FO_HYBRID_ENABLED=true`; when live cloud is not enabled the mock
provider is used and labelled `mock/replay` in UI/audit.

### 6.2 DTO schema 1.0 (fields, enums)

Base fields (all intents): `schema_version` const `"1.0"`, `intent`, `horizon_months`.
Intents: `spending_summary`, `recurring_payments`, `liquidity_forecast`,
`goal_feasibility`, `fx_exposure`, `portfolio_scenario`.
`horizon_months` ∈ {3,6,12,24}.
Bands/enums:
* `liquidity_runway_band`: `lt_1_month`, `1_to_3_months`, `3_to_6_months`,
  `6_to_12_months`, `gt_12_months`, `non_positive`, `unknown`.
* `goal_share_band`: `lt_10_pct`, `10_to_25_pct`, `25_to_40_pct`,
  `40_to_50_pct`, `50_to_75_pct`, `75_to_100_pct`, `gte_100_pct`, `unknown`,
  `not_applicable`.
* `net_savings_band`: `negative`, `near_zero`, `positive_low`,
  `positive_medium`, `positive_high`, `unknown`.
* `risk_profile`: `conservative`, `balanced`, `growth`.
* `scenario_ids`: array (max 4, unique) of `BASE`, `INCOME_SHOCK`,
  `EXPENSE_SHOCK`, `PLANNED_PURCHASE`, `FX_SHOCK`, `ASSET_DRAWDOWN`,
  `RATE_CHANGE`, `STRESS`.
* `market_context`: `{rate_regime: low|moderate|high}` (additionalProperties false).
* `dominant_category`: expense categories + `none`.
* `spending_pace_band`: `well_below`, `below`, `in_line`, `above`, `well_above`, `unknown`.
* `recurring_share_band`: `lt_10_pct`, `10_to_25_pct`, `25_to_40_pct`,
  `40_to_60_pct`, `60_plus_pct`, `unknown`.
* `fx_exposure_band`: `none`, `lt_10_pct`, `10_to_25_pct`, `25_to_50_pct`,
  `50_to_75_pct`, `gte_75_pct`, `unknown`.
* `concentration_band`: `lt_20_pct`, `20_to_40_pct`, `40_to_60_pct`,
  `60_to_80_pct`, `gte_80_pct`, `unknown`.
* `allocation_bands`: object with optional `cash`, `equity`, `bonds`, `other`,
  each ∈ `none`, `lt_10_pct`, `10_to_25_pct`, `25_to_40_pct`, `40_to_60_pct`,
  `60_to_80_pct`, `gte_80_pct`; additionalProperties false.
* `debt_service_band`: `none`, `lt_10_pct`, `10_to_20_pct`, `20_to_35_pct`,
  `35_to_50_pct`, `gte_50_pct`, `unknown`.

Strict per-intent fields (required marked *; optional otherwise):
* `spending_summary`: schema_version*, intent*, horizon_months*,
  net_savings_band*, dominant_category*, spending_pace_band*.
* `recurring_payments`: schema_version*, intent*, horizon_months*,
  net_savings_band*, recurring_share_band*, spending_pace_band*.
* `liquidity_forecast`: schema_version*, intent*, horizon_months*,
  liquidity_runway_band*, net_savings_band*, scenario_ids*, market_context.
* `goal_feasibility`: schema_version*, intent*, horizon_months*,
  liquidity_runway_band*, goal_share_band*, net_savings_band*, risk_profile*,
  scenario_ids*, market_context.
* `fx_exposure`: schema_version*, intent*, horizon_months*, fx_exposure_band*,
  market_context.
* `portfolio_scenario`: schema_version*, intent*, horizon_months*,
  risk_profile*, concentration_band*, liquidity_runway_band*, scenario_ids*,
  market_context.
Controlled adds: spending_summary/recurring_payments/goal_feasibility +
`debt_service_band`; liquidity_forecast + `debt_service_band`, `goal_share_band`;
fx_exposure + `allocation_bands`; portfolio_scenario + `allocation_bands`,
`fx_exposure_band`, `debt_service_band`. Same required sets.

Band definitions (trailing = last 3 complete months ending before as_of; base
currency; medians of monthly values):
* `liquid_funds` / median monthly expenses → runway; `non_positive` when
  liquid ≤ 0 (→ local-only required); `unknown` when no expenses or no history.
  Bands: <1, <3, <6, <12, ≥12.
* savings rate = (income − expenses)/income; income ≤0 → unknown; <0 negative;
  <0.05 near_zero; <0.15 positive_low; <0.35 positive_medium; ≥0.35 positive_high.
* goal share = primary goal (earliest target_date) saved/target; no goal →
  not_applicable (goal_feasibility → local-only); target ≤0 → unknown.
  Bands: <0.10, <0.25, <0.40, <0.50, <0.75, <1.0, ≥1.0.
* spending pace = last complete month expenses / median prior 6 complete months;
  <0.80 well_below; <0.95 below; ≤1.05 in_line; ≤1.20 above; else well_above;
  <3 months history → unknown.
* recurring share = monthly-equivalent of recurring items (status != dismissed)
  / median monthly expenses; <0.10, <0.25, <0.40, <0.60, ≥0.60; no items →
  unknown? (if there are transactions and no recurring items, 0 → lt_10_pct);
  use unknown only when expenses/history missing.
* fx exposure = non-base assets / total assets; total ≤0 → unknown; zero →
  none; <0.10, <0.25, <0.50, <0.75, ≥0.75.
* concentration = largest holding value / total holdings; no holdings → unknown;
  <0.20, <0.40, <0.60, <0.80, ≥0.80.
* allocation bands: share of class (cash = liquid funds; equity/bonds/other from
  holdings by asset_class; real_estate/crypto/fund mapped to other) / total
  assets; classes with share <5% are merged into `other` (suppress rare
  buckets); each class value `none` if 0, else coarse band; if missing data →
  omit.
* debt service = monthly-equivalent recurring debt payments (merchant keys
  `autokredit`, or category transfer with names matching loan/credit/rate) /
  median monthly income; no debt → none; income ≤0 → unknown; <0.10, <0.20,
  <0.35, <0.50, ≥0.50.
* Compiler fail-closed: if a required field is `unknown`/missing (or liquidity
  non-positive, no goal for goal_feasibility, no holdings for portfolio_scenario)
  → `local_only_required=true` with reason codes; no consent/DTO. `market_context`
  is omitted if snapshot missing/stale. `scenario_ids` default: BASE + INCOME_SHOCK
  for liquidity_forecast/goal_feasibility/portfolio_scenario; caller may supply.
* Compiler never accepts arbitrary free text, names, identifiers, amounts,
  URLs, embeddings, raw questions or dynamic fields. It constructs a fresh dict
  from the allowlist. DTO digest = `sha256_json(dto)`; max canonical bytes 4096.
* Band computations must be deterministic. Policy files in `policies/`:
  `strict_hybrid.yaml`, `controlled_hybrid.yaml` (+ `registry.yaml`), with
  `policy_id`, `policy_version`, `mode`, `purpose: financial_advisory`,
  `schema_version`, `schema_file`, `destinations` (`mock` and `deepseek` with
  host/path/models; host mock=`mock-provider.local`, path
  `/v1/chat/completions`, model `mock-advisor-v1`; deepseek host
  `api.deepseek.com`, path `/chat/completions`, model `deepseek-chat`),
  per-intent allowed/required fields, limits (`max_dto_bytes`, `max_array_items`,
  `disclosure_budget:{max_distinct_per_window:5, window_hours:24,
  max_requests_per_window:30}`, `consent_ttl_seconds:600`,
  `request_ttl_seconds:300`), and forbidden classes. Policy digest =
  `sha256_json({"policy": policy_dict, "schema": schema_dict})`.
* JSON Schemas under `schemas/` (`outbound_strict_hybrid.schema.json`,
  `outbound_controlled_hybrid.schema.json`) enforce `additionalProperties:false`
  recursively and per-intent allowed fields/required sets. `cloud_proposal.schema.json`
  enforces the proposal contract in §7. Compiler and gateway both validate.

### 6.3 Gateway (owner: gateway subagent; separate FastAPI service + DB)

Isolated service, no ledger DB or token vault access. Separate SQLite/Postgres
DB (`gateway_sqlalchemy_url`) with its own tables (consents registry, decisions,
disclosures, hash-chained policy events). Auth: `X-Service-Token` ==
`gateway_service_token` for all `/v1` endpoints (constant-time). State machine:
`RECEIVED → VALIDATED → ALLOWED → SENT → RESPONSE_VALIDATED`; pre-send failure
→ `DENIED` (no provider call); provider unavailable/timeout/429/5xx → after
bounded retry `DEGRADED_LOCAL`; invalid provider response schema →
`REJECTED_RESPONSE`. Persist decision by run id; idempotent (same run + same
DTO digest returns prior decision; conflicting digest → DENIED `RUN_ID_CONFLICT`).
Endpoints:
* `POST /v1/consents` — register `{jti, workspace_id, policy_id, policy_version,
  policy_digest, mode, purpose, destination_id, intent, dto_digest,
  snapshot_digest, expires_at, scope?}`; upsert; returns `{consent_id,status}`.
* `POST /v1/consents/{jti}/revoke` — mark revoked.
* `POST /v1/gateway/execute` — request `{run_id, workspace_id, profile_key?,
  purpose, policy_id, policy_version, policy_digest, consent_token,
  destination_id, dto, dto_digest, snapshot_digest, requested_at}`.
  Validate: JSON raw-body duplicate keys/NaN/Infinity/encoding (parse manually),
  body ≤ max request size, schema version, DTO digest, policy exists/version/
  digest current (fail closed on unknown/changed), purpose, consent token
  signature/expiry/claims, gateway consent record active/not expired/not revoked
  and scope match, destination in policy + matches gateway's configured active
  provider, requested_at within TTL, DTO schema validation, per-intent policy
  allowed/required fields, DTO size/cardinality, forbidden/PII checks (defense
  in depth via masking detectors; any PII-like value/free text → DENY), no
  unknown fields. Disclosure budget: distinct DTO digests per (workspace,purpose)
  in rolling window ≤ 5; identical digest reuses the same disclosure record;
  max requests per window; reserve atomically before provider call. Then build
  fixed provider body (`model`, fixed system template, user = canonical DTO JSON,
  `temperature:0`, JSON response format, max tokens); validate final serialized
  body; send through provider adapter; capture exact serialized body + fixed
  headers (auth redacted) to `capture_path/<run_id>.json` (TTL 24h; cleanup on
  access) and record capture digest. Provider allowlist/no redirects/no
  user-controlled URL/headers; `egress_proxy_url` if set. Response validated
  against `cloud_proposal.schema.json`; invalid → `REJECTED_RESPONSE`. Response
  body to API: `{decision_id, run_id, state, reasons:[codes], policy_id,
  policy_version, policy_digest, dto_digest, destination_id, provider, model_id,
  proposal?, response_digest?, capture_digest?, capture_expires_at?,
  disclosure:{record_id, reused, distinct_used, limit, window_hours},
  provider_attempts, latency_ms, retries, circuit_open, decision_at}`.
  Policy denials return HTTP 200 with `state:DENIED` and reason codes (so the
  API can record); auth/format errors return 4xx with safe error bodies.
* `GET /v1/gateway/decisions` (list summaries), `GET /v1/gateway/decisions/{run_id}`
  (full decision; capture body/headers if TTL not expired, else
  `capture_expired:true`), `GET /v1/audit/verify` (chain verification),
  `GET /health/live`, `GET /health/ready`.
Reason codes: `POLICY_UNAVAILABLE`, `POLICY_DIGEST_MISMATCH`, `SCHEMA_INVALID`,
`DTO_DIGEST_MISMATCH`, `UNKNOWN_FIELD`, `FIELD_NOT_ALLOWED_FOR_INTENT`,
`MISSING_REQUIRED_FIELD`, `INVALID_ENUM`, `PAYLOAD_TOO_LARGE`,
`CARDINALITY_EXCEEDED`, `PII_DETECTED`, `FORBIDDEN_FIELD`, `CONSENT_MISSING`,
`CONSENT_INVALID`, `CONSENT_EXPIRED`, `CONSENT_REVOKED`, `CONSENT_SCOPE_MISMATCH`,
`REQUEST_EXPIRED`, `DESTINATION_DENIED`, `DESTINATION_NOT_CONFIGURED`,
`DISCLOSURE_BUDGET_EXCEEDED`, `REQUEST_BUDGET_EXCEEDED`,
`PROVIDER_UNAVAILABLE`, `PROVIDER_TIMEOUT`, `PROVIDER_RATE_LIMITED`,
`PROVIDER_5XX`, `PROVIDER_ERROR`, `CIRCUIT_OPEN`, `INVALID_RESPONSE`,
`INVALID_JSON`, `DUPLICATE_KEY`, `NON_FINITE_NUMBER`, `RUN_ID_CONFLICT`.
Provider adapters: `mock` (deterministic proposal from fixed template + DTO
bands; capture sink; no network) and `deepseek` (OpenAI-compatible chat
completion, allowlisted fixed URL, bearer key, timeout 30s, at most 1 retry for
transient 429/5xx/timeout with bounded backoff 0.5s, circuit opens after 3
consecutive failures for 60s; no retry on schema/policy/consent errors). Only
enable live when `cloud_provider=deepseek` and `live_cloud_enabled=true` and
`deepseek_api_key` set; otherwise fail closed/use mock. `mock_provider_mode`
values: `valid`, `invalid_allocation`, `invalid_schema`, `invalid_ids`,
`invalid_response`, `timeout`, `unavailable`, `rate_limit`, `bad_json` (tests).
System prompt fixed; no tools; no user-controlled headers/URL. Capture headers:
fixed only (Content-Type, Accept, User-Agent, Authorization redacted on capture;
model is in body). Never send run id/workspace id/user alias to provider.

### 6.4 Consent and API orchestration

Preview: API computes snapshot + local answer + compiler result. Local-only →
no consent. Hybrid: require enabled; if compiler says local-only required →
return that (no consent). Else create `consents` row + `preview_id`, register
with gateway, issue signed `consent_token` (HMAC `consent_secret`, TTL 600s;
claims: `typ:"consent"`, `jti`, `workspace_id`, `preview_id`, `policy_id`,
`policy_version`, `policy_digest`, `mode`, `purpose`, `destination_id`,
`intent`, `dto_digest`, `snapshot_digest`). Response includes features, digest,
destination, purpose, policy, disclosure estimate, token, expiry, and a
masked-safe preview. Run: validate token and consent row; recompute snapshot;
if snapshot digest differs → 409 `SNAPSHOT_CHANGED`; recompile DTO; if digest/
policy differ → 409; for local-only compute local answer. For hybrid call
gateway with a fresh `requested_at`; on DENIED/DEGRADED/REJECTED handle:
DENIED → local deterministic answer + decision recorded (no cloud content);
DEGRADED_LOCAL → local answer + degraded flag + fallback reason; invalid
proposal (gateway schema pass, validator reject) → run status
`rejected_proposal`, local answer shown, rejection reasons recorded; valid →
validate locally, render accepted comparison with local recalculated values and
evidence; any cloud-supplied numbers are never trusted/displayed as local truth.
Consent revocation: API revokes locally + calls gateway; expired/revoked → 403.
Preview/consent TTL 10 min; one consent may be used for multiple runs? Bind to
snapshot/DTO; allow until expiry, revocable; audit each use.

### 6.5 Local answers and proposal validator (owner: advisor)

Typed intents only; parameterized SQL/ledger snapshot; RAG evidence only. Local
answer for each intent (metrics + evidence refs + assumptions). Implement
`pvcfo/advisor/intents.py` (intent registry: id, label, params schema,
required params, supported modes), `pvcfo/advisor/local.py` (deterministic
computation), `pvcfo/advisor/validator.py`, `pvcfo/advisor/service.py`
(orchestration), `pvcfo/advisor/narrative.py` (rule-based English narrative;
optional local LLM later, default deterministic). Local answers must include
`headline`, `metric_cards` or `metrics` with exact minor values, `assumptions`,
`limitations`, `evidence` list of `{kind,id,label,external_tx_id?,snippet?}`,
`assumptions` must note "Taxes and fees are not modelled; figures exclude them."
(scenario/goal/forecast). Evidence: RAG top-k for the question + deterministic
ledger refs; no raw PII in narrative (use merchant/category; counterparty
person names masked). Unsafe/untrusted retrieved text is never treated as
instructions. Proposal validator accepts only known scenario/action IDs,
`proposal_type` appropriate to intent (allocation_plan only for
portfolio_scenario), allocations class enum/non-negative/sum 100 ±0.1%, max
concentration (conservative 50, balanced 60, growth 70), min cash reserve based
on liquidity band (lt_1_month 50%, 1–3 35%, 3–6 25%, 6–12 15%, >12 10%),
recalculates target amounts from local investable assets, rejects NaN/unknown/
negative, records `valid`, `rejection_reasons`, `recalculated` values.
Actions/reason codes enums: candidate_actions `INCREASE_RESERVE`,
`REDUCE_DISCRETIONARY`, `REVIEW_SUBSCRIPTIONS`, `REBALANCE_PORTFOLIO`,
`DELAY_PURCHASE`, `HEDGE_FX`, `MAINTAIN_PLAN`, `SET_GOAL_CONTRIBUTION`;
reason_codes `LIQUIDITY_RISK`, `GOAL_OFF_TRACK`, `SPENDING_DRIFT`,
`SUBSCRIPTION_DRIFT`, `FX_CONCENTRATION`, `PORTFOLIO_CONCENTRATION`,
`RATE_SENSITIVITY`, `NO_ACTION_NEEDED`, `DATA_INSUFFICIENT`; uncertainty
low|medium|high. Mock provider returns valid proposals for the mode; test
modes force invalid ones.

## 7. RAG / local AI (owner: RAG)

* Embeddings: pluggable; default `hashing` deterministic feature-hash
  (dim 384, pure Python/numpy, L2-normalised) works offline; `ollama`
  (`/api/embeddings`) and `fastembed` optional. Collection name from settings;
  ensure vector size matches; no external embedding endpoints.
* Index masked text only: transaction chunks (`description` + counterparty +
  category; raw PII replaced by masking tokens) and document chunks (from
  `DocumentChunk.text_masked`). Qdrant payload: workspace_id, kind
  (`transaction`|`document`), entity_id, external_tx_id, document_id,
  document_sha256, revision, page, chunk_index, date, currency, category,
  text_masked, source. Point ID = UUID5 of `(workspace, kind, entity, revision,
  chunk)`; upserts idempotent. Outbox worker processes `index.transaction` /
  `index.document` events; sets document `INDEXED` when its events are done;
  failures retry with attempts/backoff and never block ledger. `rebuild_index`
  from authoritative rows and verify count/hash manifest.
* Retrieval: `search(session? / qdrant, workspace_id, query, top_k=10, filters?)`
  metadata-filtered, evidence-dedup; return `{kind, entity_id, external_tx_id,
  document_id, snippet_masked, score, date, category}`. Treat retrieved text as
  data. Local-only (no cloud). Endpoint `POST /v1/rag/search` for diagnostics/
  benchmark.
* Classification: deterministic merchant/category rules from
  `pvcfo.core.catalog` + optional local LLM via Ollama (validated category enum
  + confidence); low confidence/unknown → `uncategorized` until reviewed; never
  overwrite amounts; store category_source (`rule`|`llm`|`user`), confidence,
  taxonomy version, model id. `classify_transaction(...)`.

## 8. Market adapter (owner: market; can be built with RAG/infra)

`pvcfo.market.service`: `refresh_public_market_data(session, *, provider=None,
as_of=None, settings=None) -> dict`; `fixture` reads `market_fixture.json` and
`fx_rates.csv` (validated: positive rates, ISO dates, no future rates beyond
as_of, expected pairs; invalid rows rejected + report), writes `FxRate` rows and
a `MarketSnapshot` (digest, fetched_at now, effective date). `ecb` fetches the
ECB daily reference XML (fixed public URL, TLS verification, timeout, no
redirects to non-allowlisted hosts) and upserts EUR pairs; policy rate absent →
market_context omitted; stale/offline → cached snapshot with explicit stale
flag. No private inputs; never use 1:1 for missing rates. `GET /v1/market/status`,
`POST /v1/market/refresh` (local admin; demo/offline restrictions).

## 9. API, UI, n8n, tests, evidence

See `docs/api-contract.md` for endpoints and response shapes. UI must use only
local assets, no external analytics/fonts/CDNs, CSP-compatible; synthetic badge;
all 7 screens. n8n workflows call local API only (Workflow A ingestion via
`/v1/automation/imports` + polling; Workflow C typed local advisory), no raw
payload persistence, bounded retries, correlation ids; exported under
`workflows/n8n/`. Tests/evidence follow the specification (pytest/Hypothesis,
ST-01..16, Playwright, benchmark A–F, evidence/<release>/<suite>/).
