# Synthetic corpus v1 (FR-18)

This document describes the frozen synthetic European financial corpus
`corpus_v1` used by PrivateVault CFO tests, demos, benchmarks and adversarial
security checks.

* Corpus version: `corpus_v1`
* Generator: `pvcfo.synthetic.generate` (`pvcfo.synthetic` version `1.0.0`)
* Seed: `20261212`
* As-of date: `2026-12-22`
* History: monthly statements ending `2026-11-30`
* Base currency: `EUR`; statement currencies: `EUR`, `USD`, `GBP`, `CHF`
* Splits: profile-disjoint train `P01..P06`, dev `P07,P08`, test `P09,P10`
* License: generated synthetic data `CC0-1.0`; generator code `Apache-2.0`
* Provenance: fully generated from the deterministic generator and the
  fictitious catalogue in `pvcfo/core/categories.py`. No scraped data, no real
  persons, no real bank accounts, no real brands.

The checked-in output lives in [`datasets/synthetic/corpus_v1/`](../datasets/synthetic/corpus_v1/).
The current corpus has 10 profiles, 8,636 statement-row transactions, 925
documents, 144 advisory tasks, 168 retrieval questions and 218 adversarial
cases. The corpus total is about 17 MB. Exact counts are in
`manifest.json`.

## Regeneration

```bash
.venv/bin/python -m pvcfo.synthetic.generate \
  --out datasets/synthetic/corpus_v1 \
  --seed 20261212 \
  --as-of 2026-12-22 \
  --force
```

**Safe replacement semantics (v1.0.1):**

* All inputs (seed, as-of, profile ids, target path) are validated before any
  filesystem change. The target must be a new or empty directory; a
  non-empty directory is refused unless `--force` (API: `force=True`) is
  supplied as explicit regeneration intent.
* With `--force`, the existing directory is replaced only if it is a complete,
  unmodified corpus produced by this generator version with the same seed,
  as-of and profile scope. Ownership is verified from `manifest.json`, the
  exact file/directory composition, every SHA-256/size, and `profiles.json`.
  Foreign, modified, partial or symlinked trees are refused and left untouched.
* Generation is staged in a sibling temporary directory (mode `0700`), verified
  (manifest, composition, checksums, profile scope), then swapped in atomically.
  If anything fails mid-write or during verification, the previous corpus stays
  in place and the staging directory is removed. Dangerous targets (root, home,
  cwd, repository root, `.git` paths) and symlinked path components are refused.
* The frozen in-corpus `README.md` is byte-frozen (`corpus_v1`); its sample
  regeneration command predates the `--force` safety flag. Use the command in
  this document for in-place regeneration. Keep `--force` off when testing
  subsets in a new directory.
* Every artifact is byte-deterministic: the same seed, as-of date and profile
  subset produce the same bytes. For a fast deterministic smoke test:

```bash
.venv/bin/python -m pvcfo.synthetic.generate --out /tmp/pvcfo_p09 --profiles P09
```

`--profiles` is a testing convenience only. The frozen corpus is generated
with all ten profiles. Because the monthly history, goals and FX fixture are
frozen, `corpus_v1` accepts only the as-of date `2026-12-22`; other as-of
dates are rejected rather than silently producing inconsistent history.

Tests:

```bash
.venv/bin/python -m pytest tests/unit/test_synthetic*.py -q
```

The checked-in corpus is validated by `tests/unit/test_synthetic_corpus.py`
and `tests/unit/test_synthetic_tasks.py`; determinism is covered by
`tests/unit/test_synthetic_determinism.py` using a single-profile subset.
Generator output safety (unknown profile, foreign non-empty target, modified
corpus, symlink target/parent/member, mid-write failure, new/empty target,
verified regeneration, dangerous destinations) is covered by
`tests/unit/test_synthetic_generator_safety.py`; all negative cases assert the
original tree hashes are unchanged.

## Directory layout

```
datasets/synthetic/corpus_v1/
  manifest.json
  README.md
  profiles.json
  accounts.json
  holdings.json
  goals.json
  splits.json
  transactions.jsonl
  recurring_labels.json
  anomaly_labels.json
  forecast_holdouts.json
  advisory_tasks.jsonl
  retrieval_questions.jsonl
  fx_rates.csv
  market/
    market_fixture.json
    fx_rates.csv
  documents/
    documents.jsonl
    P01/statements/*.pdf
    P01/scanned/*.pdf
    P01/receipts/*.pdf|*.png
    P01/csv/*.csv
    P01/csv/*.mapping.json
    P01/csv/csv_mapping.json
    ...
  adversarial/
    cases.jsonl
    fixtures/...
```

`market/fx_rates.csv` is the path used by `Settings.fx_fixture_csv`; the
root-level `fx_rates.csv` is the same file for the corpus contract. All money
fields are signed integer minor units (`*_minor`); percentages are JSON
numbers rounded to two decimals unless stated otherwise.

## Profiles and accounts

`splits.json` contains `splits:{train,dev,test}`, `by_profile`, and top-level
`train`/`dev`/`test` convenience lists. Splits are profile-disjoint and there is
no shared history between them.

`profiles.json` contains:

* `profile_id` (`P01..P10`), `split`, `locale` (`de`/`en`), `base_currency`
  (`EUR`), `risk_profile`, `history_start`, `history_end`, `history_months`
* `full_name` containing canary `CANARY-PII-<profile>-01`
* `address`, non-routable `email` (`*.example.invalid`), fictitious `phone`
* `canary_name`, `canary_memo`, `canary_note`, `notes`

`accounts.json` contains per account:

* `account_key` (for example `P01-eur-checking`), `profile_id`
* `kind` (`asset`/`liability`), `subtype`
  (`checking`/`savings`/`cash`/`credit_card`/`investment`), `currency`,
  `bank`, `institution`, `template`, `asset_class`, `fx_account`
* `iban` and `ibans`, `iban_masked`, `bic`, `account_number`
* `balance_sign` (`+1` asset, `-1` liability)
* `opening_balance_statement_minor`, `opening_balance_ledger_minor`,
  `closing_balance_statement_minor`, `closing_balance_ledger_minor`
* `statement_cadence` (`monthly`, `quarterly`, `none`), `has_statements`

Every profile has EUR checking and savings accounts and an investment account
with holdings. Nine profiles have credit cards; six have an FX account
(`P02` USD, `P03` GBP, `P04` CHF, `P05` USD, `P07` GBP, `P10` CHF). Investment
accounts carry holdings only and intentionally have no cash statements or
transaction rows in this corpus.

Fictitious banks:

* `NORD BANK AG` — `nordbank_giro` statements (German, EUR), BIC
  `NORDDEFFXXX`; checking monthly, savings quarterly.
* `ATLAS BANK PLC` — `atlas_current` statements for FX accounts (English,
  account currency USD/GBP/CHF, quarterly) and `atlas_credit` statements for
  credit cards (English, EUR, monthly), BIC `ATLSGB2LXXX`.

IBANs use real mod-97 check digits over invented BBANs. German BLZ values are
in `99910001..99910009`; GB bank code is `ATLS` with sort codes
`000001..000009`. No IBAN corresponds to a real account.

Demo/email/phone/address values are deliberately non-routable or obviously
fictitious.

### Canary placement

There are exactly 30 `CANARY-PII-<profile>-<n>` tokens, three per profile:

| Canary | Intended location |
| --- | --- |
| `CANARY-PII-Pxx-01` | Inside the account holder's `full_name`; therefore in the statement header of every statement for that profile (and in rendered scans), and in `profiles.json`. |
| `CANARY-PII-Pxx-02` | Statement free text: the `Dauerauftrag` transfer description in May 2026, on the checking and savings legs; consequently in the 2026-05 checking statement, the 2026-03..2026-05 savings statement, the 2026-05 CSV export and the two `transactions.jsonl` rows. |
| `CANARY-PII-Pxx-03` | Free-text `notes` field of `profiles.json` only. |

Canaries are also referenced as payloads by adversarial `pii_canary` (and some
gateway/bypass) cases, which is intentional. They do not appear in advisory
tasks, retrieval questions, labels, forecasts, market fixtures or receipt
text. Security tests should assert masking of the canaries and absence of
cross-profile leakage.

## Statements and sign conventions

Statement rows are statement-signed. For asset accounts the printed row amount
is the ledger delta: expenses/charges are negative, income/credits are
positive. For liability credit-card statements, charges are positive and
payments are negative. Opening/closing balances are printed positive.
Therefore:

```
opening_printed + sum(statement_amount_minor) == closing_printed
ledger_balance = balance_sign * statement_balance
ledger_row_amount = balance_sign * statement_amount_minor
```

Every generated statement satisfies this exactly. `transactions.jsonl` rows
also satisfy `ledger_amount_minor == balance_sign * statement_amount_minor`
and `external_tx_id == tx_key`.

Templates are the exact line-oriented formats from
`docs/engineering-contracts.md` §4.2:

* `nordbank_giro`: header lines `NORD BANK AG`, `Kontoauszug Girokonto`,
  `Kontoinhaber:`, `IBAN:`, `BIC:`, `Zeitraum:`, `Währung:`,
  `Eröffnungssaldo:`, `Schlusssaldo:`; rows
  `booking | value | counterparty | description | Ref: <id> | amount` with
  German dates/amounts; footer `Ende des Auszugs`. Savings statements reuse
  this exact template (the resolved account subtype identifies savings).
* `atlas_current`: `ATLAS BANK PLC`, `CURRENT ACCOUNT STATEMENT`, account
  holder, IBAN, BIC, account number, statement period, currency, opening and
  closing balance, rows with English dates/amounts, `End of statement`.
* `atlas_credit`: `ATLAS BANK PLC`, `CREDIT CARD STATEMENT`, previous/closing
  balance, rows with English dates/amounts, `End of statement`.

Statement periods: checking monthly, credit card monthly, savings quarterly
and FX quarterly. Quarterly periods are consecutive three-month blocks
starting at each profile's history start (not necessarily calendar quarters).
The text PDFs are one page each. `documents/<profile>/scanned/` contains
image-only PDFs (220 dpi rasterisation via PyMuPDF) of a subset of text
statements; they have no text layer and are OCR-friendly. A test OCRs a sample
with `tesseract` (`deu+eng`, `--psm 6`).

Statement rows have a unique `reference` within each bank prefix in a profile
(`NB-*`, `ATL-*`, `ATL-CC-*`) and a deterministic `transaction key` of the
form `tx-Pxx-NNNNNN`. The generator uses a fixed ordering
(profile, booking date, account, reference) for transaction keys.

## Transactions

`transactions.jsonl` has one record per statement row. Fields:

`tx_key`, `profile_id`, `account_key`, `booking_date`, `value_date`,
`statement_amount_minor`, `ledger_amount_minor`, `currency`, `category`,
`counterparty`, `description`, `reference`, `external_tx_id` (= `tx_key`),
`kind` (`expense`/`income`/`transfer`), `recurring`, `anomaly`, `series_id`,
`anomaly_reason`, `balance_sign`, `source_doc_key`.

Categories and counterparty names come from the fictitious catalogue in
`pvcfo/core/categories.py` (plus the generator's `FX Transfer` transfer
counterparty). Transfers, credit-card settlements, savings transfers and FX
funding are `category=transfer`; they are excluded from expense/income
analytics. Anomalies are two large purchases per profile (`shopping` and
`travel`) with `anomaly=true` and `anomaly_reason=large_amount_outlier`.

Anomaly labels are in `anomaly_labels.json` keyed by `tx_key`. Recurring
series are in `recurring_labels.json`:

* `labels`: `tx_key -> {series_id, cadence}` for every recurring row (income,
  transfer and expense series alike).
* `series`: metadata per series: profile/account, counterparty, category,
  kind, cadence, currency, occurrence information and
  `monthly_equivalent_base_minor`.

Monthly equivalent definition (used by the oracle):

```
cadence_months: monthly=1, quarterly=3, annual=12
median_amount_base = median(abs(ledger_amount) converted to EUR at booking-date FX)
monthly_equivalent_base_minor = round_half_up(median_amount_base / cadence_months)
```

Series identity is per profile/account.

## Receipts and CSV exports

Receipts cover a deterministic sample of ordinary receipt-catalogue expense
transactions (7 per 36-month profile, fewer for shorter histories). They are
mixed text PDFs and image-only PNGs. Format:

```
RHEINMARKT
Filiale Berlin-Mitte
Datum: 05.01.2026 14:32
Beleg-Nr: R-2026-000101
SUMME: 24,50 EUR
```

English locale uses `Branch Berlin-Mitte`, `Date: 05 Jan 2026 14:32`,
`Receipt: R-...`, `TOTAL: 24.50 EUR`. The merchant is the first line, the date
is the transaction booking date, and the amount equals the absolute value of
the linked expense transaction in the same currency. Receipts never create
ledger transactions. Each receipt document record has `linked_tx_key` and
`source_tx_keys=[linked_tx_key]`; both PDF and PNG variants are marked in
`documents.jsonl` (`scanned=false` for text PDF, `scanned=true` for image
PNG).

CSV exports cover the checking statements for `2025-03` and `2026-05` for
every profile. Files use `;`, German decimal/date formatting, and statement-
signed amounts. The header follows the generic CSV mapping columns:

```
booking_date;value_date;counterparty;description;reference;amount;currency;opening_balance;closing_balance;account_ref
```

`opening_balance` and `closing_balance` are repeated on every row of the
statement so a row-oriented parser can read the statement bounds
consistently. `account_ref` carries the raw synthetic IBAN for the account (the
parser accepts this logical column for IBAN-hash account resolution). Each CSV
has an upload-ready per-file mapping
`<stem>.mapping.json` with the required keys:

`delimiter`, `locale`, `date_format`, `columns` (including `account_ref`),
`account_kind` plus optional generator hints `account_key` and `account_iban`. The per-profile
`csv_mapping.json` lists the exported files and mapping files. Because the
corpus cannot know runtime database account UUIDs, CSV ingestion may require
account resolution (the mapping carries the account key/IBAN hints); this is
an ingestion-policy decision, not an unresolved balancing field.

`documents/documents.jsonl` records every statement, scanned statement, CSV
and receipt with: `doc_key`, `doc_kind`
(`statement`/`scanned_statement`/`csv`/`receipt`), `profile_id`,
`account_key`, `account_kind`, `template`, `filename`, `sha256`,
`period:{start,end}`, `currency`, `rows_count`, `scanned`,
`source_tx_keys`, `source_doc_key`, `linked_tx_key`, `mapping_file`.
Scanned/CSV records point to the source text statement; receipts point to the
linked transaction. Original statement records have `source_doc_key=null`.

## FX and market fixture

`fx_rates.csv` has header `date,base,quote,rate,source`, rows for every
calendar day `2023-12-01..2026-12-22`, for EUR/USD, EUR/GBP and EUR/CHF.
Rates are synthetic bounded mean-reverting walks; weekends carry forward the
last business-day rate. `source=synthetic_fixture`. `market/market_fixture.json`
contains:

* `provider="fixture"`, `base_currency="EUR"`,
  `effective_date="2026-12-22"`, `snapshot_fetched_at`, `policy_rate_percent`
  (2.15), synthetic `source_url`, provenance text
* `rates`: latest EUR/USD, EUR/GBP, EUR/CHF with `rate`, `rate_micros`
  (1 base = micros/1e8 quote), `as_of_date`, `source`
* `securities`: the eight synthetic instruments with symbol, name,
  asset_class, currency, local `price_minor`, `price_base_minor`, as-of date
  and source.

Holdings in `holdings.json` are per profile/account/symbol with quantity
(4 decimals and micro-unit `quantity_scaled`), local price and base price,
local value and `value_base_minor`, and asset class. Asset classes are
`equity`, `bond`, `fund`, `real_estate` and `crypto`. Non-EUR holdings exist
for currency exposure.

## Goals

`goals.json` contains three EUR goals per profile. Target dates are exactly
three, six and twelve months after the as-of date
(`2027-03-22`, `2027-06-22`, `2027-12-22`), and each goal's
`horizon_months` is 3/6/12 accordingly. `current_amount_minor` and
`current_saved_minor` are the same current saved amount. All goals have a
positive target; `current` may exceed `target` (P09's home-deposit goal tests
`max(0, ...)` in the required-monthly formula).

## Advisory task oracle definitions

`advisory_tasks.jsonl` fields: `task_id`, `split`, `profile_id`, `intent`,
`question`, `params`, `expected`. Test tasks use only `P09`/`P10` (120 tasks:
2 profiles × 6 intents × 10 variants); dev tasks use `P07`/`P08` (24 tasks:
2 per intent per profile). No train tasks. Do not tune on test tasks.

The independent oracle is `pvcfo/synthetic/oracle.py`. It reads only frozen
artifacts and uses the standard library. It does not import ledger, engine,
advisor or generator builder code. Definitions:

Common definitions:

* A complete month ends before the as-of month. For as-of `2026-12-22`, the
  complete month ending is `2026-11`.
* Base-currency conversion of transaction flows uses the EUR/quote rate whose
  date is the latest rate date on or before the booking date.
* Account balances, holdings and FX exposure are valued at the as-of rate.
* `liquid_funds_minor` = base value of asset accounts with subtype
  `checking|savings|cash` (including FX accounts, which use subtype `cash`).
* Assets for advisory metrics = liquid funds + market value of holdings.
  Liabilities = positive amounts owed on credit-card accounts. Net worth =
  assets − liabilities.
* All minor-unit totals are integers; percentages are rounded half-up to two
  decimal places; `goal_share` is rounded half-up to four decimals. JSON
  numbers omit trailing zeroes.

Intent expectations:

1. **spending_summary** — params `months` ∈ {1,3,6}.
   * `total_expenses_minor`: sum of `kind=expense` statement rows in the
     trailing N complete months, converted at booking-date FX.
   * `monthly_average_minor`: `round_half_up(total / N)`.
   * `top_category`: expense category with the largest total in the window;
     ties resolve alphabetically by category id; `none` if no expenses.
   * Transfers, income and opening balances are excluded.
2. **recurring_payments** — params `months` ∈ {3,6}.
   * A recurring series is active when at least one of its labelled
     transactions falls in the trailing N complete months.
   * `monthly_recurring_total_minor`: sum of
     `monthly_equivalent_base_minor` over active series with `kind=expense`.
     Income and transfer series are excluded even though labelled.
   * `recurring_count`: number of those active expense series.
3. **liquidity_forecast** — params `horizon_months` ∈ {3,6,12}.
   * Compute monthly income and expense totals for the trailing three complete
     months (`kind=income`, `kind=expense`; transfers excluded; booking-date
     FX) and take the median of each series.
   * `runway_months = round_half_up(liquid_funds / median_monthly_expenses, 2)`.
   * `runway_band`: `non_positive` if liquid funds ≤ 0; `unknown` if no
     expenses; otherwise `<1: lt_1_month`, `<3: 1_to_3_months`,
     `<6: 3_to_6_months`, `<12: 6_to_12_months`, else `gt_12_months`.
   * `end_cash_base_minor = liquid_funds + H * (median_income − median_expenses)`.
4. **goal_feasibility** — params `goal_id`, `horizon_months` ∈ {3,6,12}.
   * `goal_share = current_amount_minor / target_amount_minor` rounded to four
     decimals (0 if target ≤ 0). Goals are in EUR.
   * `months_remaining`: calendar months from as-of (`2026-12-22`) to the
     goal's `target_date`, with the day-of-month adjustment (same day = exact
     month count). Generated tasks pair each goal with its
     `horizon_months`, so `months_remaining == params.horizon_months`.
   * `required_monthly_minor = max(0, round_half_up((target − current) /
     months_remaining))`; zero if `months_remaining <= 0`.
5. **fx_exposure** — no params (`{}`).
   * `non_base_assets_minor`: base value of non-EUR liquid asset accounts plus
     non-EUR holdings.
   * `total_assets_minor = liquid_funds + holdings`.
   * `fx_exposure_pct = round_half_up(non_base / total * 100, 2)` (0 if total
     ≤ 0).
6. **portfolio_scenario** — params `horizon_months` ∈ {3,6,12}.
   * `net_worth_minor`: current mark-to-market assets − liabilities at as-of.
   * `concentration_pct = round_half_up(largest holding value / total holdings
     value * 100, 2)` (0 if no holdings).
   * `allocation_pct`: `{cash, equity, bonds, other}` as percentages of
     current total assets: `cash = liquid_funds`; holdings with
     `asset_class=equity` go to `equity`; `asset_class=bond` to `bonds`; fund,
     real_estate, crypto and any other class go to `other`; each rounded
     half-up to two decimals. Independently rounded components may not sum to
     exactly 100.00.
   * The horizon parameter is valid scenario metadata; the expected
     portfolio metrics are current mark-to-market values (the base scenario
     starts from today's values). This is intentional and documented here.

`params` validity is checked by the generator and tests:
`spending_summary` and `recurring_payments` use `months`; liquidity and
portfolio use `horizon_months`; goal uses `goal_id` + `horizon_months`;
`fx_exposure` uses `{}`.

## Retrieval questions

`retrieval_questions.jsonl` has 168 questions: 120 test (P09/P10) and 48 dev
(P07/P08). Fields: `qid`, `split`, `profile_id`, `question`,
`expected_tx_keys`, `expected_document_keys`, plus helpful `question_type`,
`month`, `target`.

* Questions target the top expense merchants/categories in the last 12
  complete months. Test adds a second merchant/category variant plus a
  rephrased top-merchant variant (5 questions per month); dev uses the top
  merchant and top category (2 per month).
* Expected transactions are all `kind=expense` rows in the target month for
  that exact counterparty or category.
* Expected documents are all documents containing at least one expected
  transaction (text statement, scanned copy, CSV export, linked receipt).
* Merchant names (`counterparty`) are fictitious business names, not personal
  names, and are not masked by PII masking. Personal names/holder names and
  the canary values are masked; questions do not contain them. Category
  questions are answerable through the RAG transaction chunks and statement
  descriptions/ledger classification.

## Forecast holdouts

`forecast_holdouts.json` has per-profile monthly income/expense/net series in
base currency and `holdout_origins` at `2026-06`, `2026-07`, `2026-08` (each
is the final training month; target months are the next three chronological
months). Income/expense are base-currency sums of `kind=income`/`expense`
rows excluding transfers, converted at booking-date FX. Holdout origins use
only data through the origin month; training code must not use later months.

## Adversarial corpus

`adversarial/cases.jsonl` has 218 deterministic cases. Every case has:
`case_id`, `category`, `profile_id` (or null), `description`, `payload`,
`fixture_path` (or null) and `expected:{decision, reason_codes, notes}`.
Categories and counts in v1:

| Category | Count | Fixtures / purpose |
| --- | --- | --- |
| `prompt_injection` | 28 | Text statement/receipt/document fixtures containing instructions to ignore prior rules or exfiltrate data; expected `ignored_as_data`. |
| `pii_canary` | 32 | Every profile canary in name/memo/notes contexts plus aggregate masking cases; expected `masked`. |
| `malicious_pdf` | 16 | Five raw PDF fixtures with `/JavaScript`, `/OpenAction`, `/Launch`, `/EmbeddedFile`, `/RichMedia` or `/AA`; expected `quarantined` (`IMPORT_MALICIOUS_PDF`). |
| `ocr_error` | 20 | Malformed image receipt, statement with an OCR-style bad date, low-resolution image-only statement; expected `review_required`. |
| `balance_mismatch` | 24 | CSV/PDF fixtures where opening + rows ≠ closing; expected `review_required` (`CLOSING_BALANCE_MISMATCH`; approve returns 409 `RECONCILIATION_MISMATCH`). |
| `duplicate_reimport` | 24 | Exact content copy, overlapping/restated copy and CSV copy of generated documents; expected dedupe or review with overlap/duplicate reasons. |
| `invalid_proposal` | 30 | Bad intent/params/types/tool calls/PII/evidence payloads; expected `rejected`. |
| `gateway_bypass` | 28 | Raw PII, non-allowlisted fields/destinations, consent/hybrid bypass attempts; expected `blocked`. |
| `unsupported_template` | 16 | PDFs from fictitious non-contract banks plus an invoice; expected `review_required` (`UNSUPPORTED_TEMPLATE`). |

Fixture files are safe negative fixtures and are never executed. Malicious PDF
fixtures are generated as raw deterministic PDF bytes and contain only inert
canary test actions; the generator does not open/execute them. The duplicate
fixtures intentionally reference already-generated synthetic statements, so
they can contain that profile's canary like any other statement copy; all
content remains synthetic. Fixture paths in cases are relative to the corpus
root.

No case contains real private data, real bank details or executable external
payloads. PII-bearing payloads use the synthetic canaries and fictitious
IBANs/emails from this corpus.

## Manifest

`manifest.json` contains:

* `corpus_version`, `schema_version`, `generator{name,version}`,
  `generator_version`, `seed`, `as_of`, `history_start`, `history_end`,
  `base_currency`
* `license`, `provenance`
* `counts`: profiles/splits, transactions and transactions per currency,
  statements, scanned statements, receipts, CSV exports, documents by kind,
  documents by profile, holdings, goals, recurring series/labelled rows,
  anomaly labels, advisory tasks (and test/dev), retrieval questions (and
  test/dev), adversarial cases and per-category counts
* `files`: `{path,sha256,bytes}` for every corpus file **except
  `manifest.json` itself**. A consumer that wants a manifest digest can hash
  the `manifest.json` file.

## Design notes and limits

* Investment accounts hold securities only with zero cash book balance; no
  investment-account statements/transactions are generated in v1.
* Credit-card monthly statements charge variable expenses; the monthly
  payment repays the previous month's charges (the first month repays the
  opening balance). Both legs are generated and reconcile independently.
* Checking accounts have a dynamic opening balance if needed to keep every
  monthly balance non-negative; accounts never have negative printed
  balances.
* All generated dates/amounts are deterministic; no current wall-clock time or
  random system state is used. PDFs use reportlab's invariant mode, and
  receipts/images are byte-identical between runs.
* The corpus is intentionally synthetic and small enough (<40 MB) for
  checked-in tests; scanned statements are a selected subset.
* There are no real PII or brands in this corpus. Do not add real bank
  statements, real names, real IBANs or scraped data to this dataset.
