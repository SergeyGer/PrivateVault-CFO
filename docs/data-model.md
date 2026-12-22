# Data model and persistence invariants

Implementation snapshot for `v1.0.0-rc.1` (2026-12-22). The authoritative
schema for the ledger database is `pvcfo/db/models.py`; the gateway has a
separate metadata object in `pvcfo/gateway/store.py`. This document summarises
the entities, the money and FX conventions, the double-entry rules, identity
and snapshot digests, and the gateway's consent/decision/disclosure tables.
Where behaviour lives in a service rather than a column, the implementing
module is named.

Requirements: `FR-04`–`FR-07`, `FR-18`, `SEC-05`–`SEC-09`.

## 1. Conventions

| Concern | Convention | Enforcement |
| --- | --- | --- |
| Money | Signed integer minor units in `*_minor` fields; ISO-4217 currency code. Supported currencies EUR, USD, GBP, CHF (2 decimals). Binary floating point is never used for posted money. | `pvcfo/core/money.py`; `pvcfo/db/models.py` docstring; money tests. |
| Parsing/rounding | Locale-aware parsing via `Decimal`; output quantised with `ROUND_HALF_UP`. Unknown currencies are rejected. | `pvcfo/core/money.py`. |
| FX | `rate_micros`: **1 unit of base = rate_micros / 1e8 units of quote**. Numeric rate stored alongside date, source and rounding rule. | `pvcfo/ledger/fx.py`, `FxRate`. |
| Security quantities | Holding quantities in micro-units (`quantity_scaled = quantity × 1e6`); prices in minor units. | `Holding`, `Price`. |
| Time | Naive UTC timestamps via `pvcfo.core.timeutil.utcnow()`; business dates are `date`. The configured `as_of` (`PVC_FO_AS_OF_DATE`, fixed to 2026-12-22 in the synthetic demo) drives forecasting, valuation and staleness. | `pvcfo/config.py`, `pvcfo/core/timeutil.py`. |
| Identity | UUID4 string IDs for records; deterministic UUID5 for Qdrant points; SHA-256 for fingerprints/digests; keyed HMAC for account identifier matching. | `pvcfo/core/canonical.py`, `pvcfo/core/crypto.py`, `pvcfo/masking/detectors.py`. |
| Scope | Every private ledger table carries `workspace_id`; queries must filter by it. The current product has a single default workspace. | Schema plus service-level filters; `test_ledger_service.py` rejects wrong-workspace balance queries. |
| Canonical hashing | Canonical JSON (`sort_keys`, compact separators, UTF-8) then SHA-256. | `pvcfo/core/canonical.py`. |

## 2. Entity-relationship overview (ledger database)

```mermaid
erDiagram
    WORKSPACES ||--o{ ACCOUNTS : owns
    WORKSPACES ||--o{ INSTRUMENTS : owns
    WORKSPACES ||--o{ HOLDINGS : owns
    WORKSPACES ||--o{ PRICES : owns
    WORKSPACES ||--o{ GOALS : has
    WORKSPACES ||--o{ RECURRING_ITEMS : has
    WORKSPACES ||--o{ ADVICE_RUNS : runs
    WORKSPACES ||--o{ CONSENTS : grants
    WORKSPACES ||--o{ AUDIT_EVENTS : records
    WORKSPACES ||--|| AUDIT_HEADS : chains
    WORKSPACES ||--o{ DOCUMENTS : stores
    WORKSPACES ||--o{ MARKET_SNAPSHOTS : snapshots
    WORKSPACES ||--o{ FX_RATES : rates
    WORKSPACES ||--o{ IDEMPOTENCY_KEYS : keys

    ACCOUNTS ||--o{ TRANSACTIONS : primary_account
    ACCOUNTS ||--o{ POSTINGS : posts_to
    ACCOUNTS |o--o{ HOLDINGS : holds
    ACCOUNTS |o--o{ BALANCE_SNAPSHOTS : checkpoints
    INSTRUMENTS ||--o{ HOLDINGS : held_as
    INSTRUMENTS ||--o{ PRICES : priced_by
    DOCUMENTS ||--o| IMPORT_JOBS : produces
    DOCUMENTS ||--o| STATEMENT_EXTRACTS : extracts
    DOCUMENTS ||--o{ STAGING_TRANSACTIONS : stages
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : chunks
    DOCUMENTS ||--o{ EVIDENCE : evidence
    TRANSACTIONS ||--|{ POSTINGS : balances
    TRANSACTIONS ||--o{ EVIDENCE : supported_by
    TRANSACTIONS ||--o{ CORRECTIONS : corrected_by
    DOCUMENTS ||--o{ CORRECTIONS : documents
    TRANSACTIONS |o--o{ BALANCE_SNAPSHOTS : reconciles
    OUTBOX_EVENTS }o--|| WORKSPACES : scoped_to
```

This is an ER-style overview: `OutboxEvent.entity_id` is polymorphic (a
transaction or document id), `Correction.target_id` is polymorphic
(`staging_row`, `statement_extract`, `transaction`), and `Evidence` references
both a document and, optionally, a transaction. The gateway tables are a
separate database and are shown in section 10.

## 3. Core table inventory

The listing below follows `pvcfo/db/models.py`. Key unique constraints are
called out because they enforce idempotency and provenance.

### 3.1 Scope and reference data

| Table | Key fields | Purpose/invariants |
| --- | --- | --- |
| `workspaces` | `id`, `name`, `base_currency` (default EUR), `risk_profile` (conservative by default), `is_demo` | Default workspace bootstrapped by `ensure_default_workspace`; the first row is the single-user scope. |
| `accounts` | `id`, `workspace_id`, `name`, `kind` (`asset`/`liability`/`income`/`expense`/`equity`/`clearing`), `subtype`, `currency`, `institution`, `is_system`, `asset_class`, `category_key`, `identifier_hash`, `identifier_masked`, `identifier_encrypted` | Unique `(workspace_id, kind, category_key, currency)` for system accounts. User accounts have `kind in {asset, liability}` and `is_system=false`. `identifier_hash` is the keyed HMAC lookup value; the reversible value is optional and stored in `identifier_encrypted`. Masked IBANs are display-only. |
| `instruments` | `id`, `workspace_id`, `symbol`, `name`, `asset_class`, `currency` | Unique `(workspace_id, symbol)`. Asset-class enum drives allocation bands. |
| `holdings` | `id`, `workspace_id`, `account_id`, `instrument_id`, `quantity_scaled`, `as_of_date`, `source` | Point-in-time quantities; no market value is stored. |
| `prices` | `id`, `workspace_id`, `instrument_id`, `as_of_date`, `price_minor`, `quote_currency`, `source`, `is_stale` | Unique `(instrument_id, as_of_date, source)`. Latest price at/before valuation date is used; missing price → excluded and flagged. |
| `fx_rates` | `id`, `base_currency`, `quote_currency`, `rate_micros`, `as_of_date`, `source`, `fetched_at`, `rounding_rule` | Unique `(base, quote, as_of_date, source)`. Direction: 1 base = rate_micros/1e8 quote. |
| `market_snapshots` | `id`, `provider`, `base_currency`, `effective_date`, `fetched_at`, `payload`, `digest`, `source_url`, `notes` | Public rate snapshot metadata; valid for a policy rate and staleness context. Not private data. |
| `goals` | `id`, `workspace_id`, `name`, `target_amount_minor`, `currency`, `target_date`, `current_saved_minor`, `monthly_contribution_minor` | Goal progress; the earliest target date is the "primary goal" used for the goal-share band. |
| `recurring_items` | `id`, `workspace_id`, `merchant_key`, `display_name`, `category`, `cadence`, `average_amount_minor`, `currency`, `occurrence_count`, `confidence`, `status`, `last_seen_date`, `next_expected_date`, `evidence` | Unique `(workspace_id, merchant_key, currency)`. Status `suspected` by default; user confirm/dismiss is preserved on refresh. |

### 3.2 Documents, extraction and evidence

| Table | Key fields | Purpose/invariants |
| --- | --- | --- |
| `documents` | `id`, `workspace_id`, `kind`, `filename`, `mime_type`, `size_bytes`, `sha256`, `storage_path`, `status`, `template`, `parser_version`, `page_count`, `revision`, `confidence`, `error_code`, `review_reasons`, `extraction_meta`, `extracted_text`, `extracted_text_masked` | Unique `(workspace_id, sha256)` gives same-file idempotency. `storage_path` is content-addressed under `data/uploads/<workspace>/<sha256>`. Raw `extracted_text` exists locally; the vector index uses only masked text. |
| `import_jobs` | `id`, `workspace_id`, `document_id`, `kind`, `status`, `auto_commit`, `idempotency_key`, `correlation_id`, `attempts`, `error_code`, `error_message`, `result`, `review_reasons` | Unique `document_id` (one job per document). Implemented status flow: `RECEIVED → PROCESSING → REVIEW_REQUIRED → RECONCILED → INDEX_PENDING → INDEXED`, terminal `REJECTED`/`FAILED`. `COMMITTED`, `QUARANTINED` and `EXTRACTED` constants exist but are not persisted in the current pipeline (`docs/ingestion.md`). |
| `statement_extracts` | `id`, `workspace_id`, `document_id`, `template`, `account_kind`, `account_subtype`, `account_ref_masked`, `account_ref_hash`, `account_id`, `currency`, `period_start`, `period_end`, `opening_balance_minor`, `closing_balance_minor`, `balance_sign`, `rows_count`, `reconciliation_status`, `notes`, `confidence` | Unique `document_id`. Stores statement-signed opening/closing and `balance_sign` (+1 asset, −1 liability); `balance_snapshots` stores ledger-signed values. |
| `staging_transactions` | `id`, `workspace_id`, `document_id`, `row_index`, `booking_date`, `value_date`, `amount_minor`, `currency`, `counterparty`, `reference`, `description`, `category`, `category_confidence`, `confidence`, `external_tx_id`, `fingerprint`, `evidence`, `raw`, `status`, `revision` | Unique `(document_id, row_index)`. Rows are candidates before commit; unparseable rows retain nulls and are marked for review. Evidence holds page/span/snippet/bbox data. |
| `evidence` | `id`, `workspace_id`, `document_id`, `transaction_id`, `kind`, `page`, `bbox`, `text_span_start`, `text_span_end`, `snippet`, `masked_snippet`, `confidence` | Provenance link from transaction to source text. Evidence rows are appended, not overwritten. |
| `corrections` | `id`, `workspace_id`, `document_id`, `target_type`, `target_id`, `actor`, `reason`, `previous`, `corrected` | Immutable audit of user corrections to staging rows, statement extracts and transactions. |
| `document_chunks` | `id`, `workspace_id`, `document_id`, `chunk_index`, `page`, `text_masked`, `content_hash` | Unique `(document_id, chunk_index)`. Only masked text is persisted for RAG. Chunks are derived from documents and can be regenerated. |

### 3.3 Ledger

| Table | Key fields | Purpose/invariants |
| --- | --- | --- |
| `transactions` | `id`, `workspace_id`, `account_id`, `document_id`, `booking_date`, `value_date`, `amount_minor`, `currency`, `category`, `counterparty_name`, `reference`, `description`, `status`, `fingerprint`, `external_tx_id`, `transfer_group_id`, `fx_rate_micros`, `source_kind`, `category_source`, `category_confidence`, `revision` | Unique `(workspace_id, account_id, fingerprint)`. `amount_minor` is the signed ledger delta of the primary account. `revision` increments on corrections. |
| `postings` | `id`, `workspace_id`, `transaction_id`, `account_id`, `amount_minor`, `currency`, `memo` | Double-entry lines. For each transaction and currency the postings sum to zero. |
| `balance_snapshots` | `id`, `workspace_id`, `account_id`, `document_id`, `period_start`, `period_end`, `as_of_date`, `opening_balance_minor`, `closing_balance_minor`, `currency`, `reconciled` | Ledger-signed statement checkpoints. Historic rows are append-only; no overwrite of earlier checkpoints. |
| `outbox_events` | `id`, `workspace_id`, `event_type`, `entity_id`, `revision`, `payload`, `status`, `attempts`, `last_error`, `available_at`, `created_at`, `processed_at` | Unique `(event_type, entity_id, revision)`. Written in the same DB transaction as the ledger commit. Event types `index.transaction` and `index.document`. |
| `audit_events` | `id`, `workspace_id`, `seq`, `event_type`, `correlation_id`, `actor`, `payload`, `prev_hash`, `event_hash`, `created_at` | Unique `(workspace_id, seq)`. Hash chain over the previous hash and every business field; payloads are sanitized metadata only. |
| `audit_heads` | `workspace_id`, `seq`, `hash`, `updated_at` | Chain head used to detect truncation. Optional signed checkpoint files live under `data/audit_checkpoints/`. |

`Consent`, `AdviceRun` and `IdempotencyKey` complete the operational tables:

| Table | Key fields | Purpose/invariants |
| --- | --- | --- |
| `advice_runs` | `id`, `workspace_id`, `intent`, `mode`, `status`, `question`, `params`, policy/snapshot/feature digests, gateway decision fields, consent id, provider/model ids, `validation`, `answer`, `evidence_refs`, `narrative`, `fallback_reason`, `degraded`, timestamps | Durable run record for local and hybrid answers. Decision metadata and proposal validation are recorded without raw provider payloads (captures are separate). |
| `consents` | `id`, `workspace_id`, `preview_id`, policy fields and digest, mode, purpose, destination, intent, `dto_digest`, `snapshot_digest`, `preview`, `status`, `created_by`, timestamps, `revoked_at` | Local consent record bound to the previewed DTO and snapshot. The token is HMAC-signed and also registered with the gateway. |
| `idempotency_keys` | `id`, `workspace_id`, `endpoint`, `key`, `request_hash`, `status_code`, `response` | Unique `(workspace_id, endpoint, key)`; replays return the stored response for the same request hash. |

## 4. Money, FX and snapshot rules

### 4.1 Minor units and currency

`CURRENCY_SCALE` currently supports EUR, USD, GBP and CHF at two decimals.
`pvcfo.core.money.parse_decimal` knowingly handles German and English formats,
currency symbols/codes, leading/trailing signs, parentheses, Unicode minus,
NBSP/apostrophe grouping and rejects structurally ambiguous strings. Posting
functions accept `amount_minor` only as an `int`; floats are rejected for
posted money. This is the implementation of `FR-05`'s precision rule.

### 4.2 FX direction, rounding and staleness

* Stored pair: `base_currency`/`quote_currency`; `rate_micros` is
  `rate × 1e8`; **1 base = rate_micros/1e8 quote**.
* `get_fx_quote(session, from_currency, to_currency, as_of_date)` returns the
  latest row with `as_of_date <= target`. A direct pair is preferred when both
  directions are equally fresh; otherwise the inverse is derived with 38-digit
  `Decimal` precision and the quote is flagged `direct=False`.
* Same-currency quotes return rate 1, not stale.
* No pair on or before the target date raises `FXRateError`; the code never
  silently uses 1:1. Missing rates in reporting leave affected sums at zero and
  add warnings.
* Staleness is `target_date - quote_date > ceil(market_stale_hours / 24)` days
  (default 72 h → 3 days), with a strict `>` comparison. Stale quotes are still
  returned and explicitly flagged.
* Conversion uses `ROUND_HALF_UP` to integer minor units. Flow reporting uses
  the booking-date rate; valuations and snapshot aggregates use the as-of date
  rate (`FR-06`).
* `FxRate.rounding_rule` stores the rule name (`HALF_UP` default).
* `transactions.fx_rate_micros` exists as an optional booked-rate field, but
  the current ingestion/ledger code does not populate it; reporting resolves
  the FX quote at read time (booking date for flows, as-of date for
  valuations).
  The ledger currently converts values for reporting rather than posting
  explicit cross-currency FX conversion transactions; the `fx_clearing` system
  account exists and is reserved for such legs, but ingestion does not create
  them. This is a partial implementation of the "explicit FX legs/clearing"
  wording in `FR-05` (see [known-limitations.md](known-limitations.md)).

### 4.3 Financial snapshot and digest

`build_financial_snapshot(session, workspace, as_of=...)` in
`pvcfo/ledger/snapshot.py` returns a `FinancialSnapshot` defined in
`pvcfo/ledger/types.py`. It is the shared input for overview, advice, compiler
bands, scenarios and forecasts.

Digest coverage:

* the serialised dataclass (`asdict`) with `as_of` converted to ISO text;
* **excludes `warnings`**;
* includes workspace, as_of, base currency, risk profile, accounts, totals
  (assets, liabilities, holdings, liquid funds, net worth), monthly flows,
  trailing medians, spending by category, holdings, goals, recurring items,
  historical month count, market context and ledger transaction count;
* hashed as SHA-256 over canonical JSON (`sha256_hex(canonical_json(...))`).

Consequences of this definition:

* Changes to warnings alone do not change the digest; a data or configuration
  change that alters any included field does.
* The digest is used by consent/advice binding: a hybrid run rechecks the
  snapshot digest before calling the gateway and refuses with
  `SNAPSHOT_CHANGED` if it differs from the preview. It also appears in audit
  and gateway decision records.
* The snapshot digest is not a Merkle commitment to every row; it is a digest
  of the derived snapshot exported to the protocol. Row-level audit remains
  the append-only event chain and authoritative database records.

Balance and flow definitions are documented in
`docs/engineering-contracts.md` §3.3 and `docs/ledger-engine-notes.md`. In
particular, income/expense derive from category system postings (income
accounts are negative and negated for reporting), while transfers, opening
balances and clearing accounts are excluded.

## 5. Double-entry sign rules

Posting signs follow a debit-positive convention, from the account holder's
point of view:

| Account/system posting | Sign rule |
| --- | --- |
| Asset account (checking, savings, cash) | Increases are positive, decreases negative. |
| Liability account (credit card, loan) | Borrowing/charges are positive ledger deltas; repayments are negative. The amount owed is shown as a positive figure by negating the ledger balance (`balance_display_minor`). |
| Expense category system account | Positive expense amount. |
| Income category system account | Negative income amount; reports negate it. |
| Transfer | Primary account `+amount_minor`; per-currency `clearing` system account (`category_key=transfer`) `−amount_minor`. Transfers are not income/expense. |
| Opening balance | Primary account `+amount`; `opening_balance` equity system account `−amount`. Historical opening balances are excluded from income/expense reporting. |
| Corrections | Posted amounts/dates are immutable. Category may change only between non-transfer categories; counterparty, reference and description may be corrected. A category change rewrites the category posting and must keep the transaction balanced; `revision` increments and an `index.transaction` event is emitted. |

`Transaction.amount_minor` is the signed ledger delta of the **primary**
account, and that primary posting has the same sign. Every transaction must
have at least two postings and sum to zero per currency (enforced in
`post_transaction` and exercised by `tests/unit/test_ledger_service.py`).
Ingestion posts statement rows to their account and a category/clearing
system account; it never invents the other side of an own-account transfer
from a one-sided statement. Receipts never post a transaction.

`balance_snapshots` is the reconciliation checkpoint: a statement reconciles
when `opening + Σ(rows) == closing` in the original currency after applying
the template's `balance_sign`. Mismatch goes to review and never creates a
balancing adjustment. The exact commit semantics (opening-balance posting,
row posting, evidence, snapshot, outbox, audit in one transaction) are in
`docs/engineering-contracts.md` §4.3.

## 6. Fingerprints, idempotency and deduplication

The transaction fingerprint is:

```
sha256_hex(
  f"{account_id}|{booking_date_iso}|{ledger_amount_minor}|{currency}|"
  f"{external_tx_id or normalised_reference or normalised_description}"
)
```

All text parts are lowercased, stripped and whitespace-collapsed. The
functional identity lives in `pvcfo/ledger/service.py`
(`transaction_fingerprint`); the date is normalised and the amount is an
integer. It intentionally does not include the workspace because the account id
already scopes uniqueness.

Enforcement layers:

1. **File identity**: `documents.sha256` unique per workspace; same content
   returns the prior job. A content-addressed upload path avoids duplicate
   storage.
2. **Transaction identity**: unique `(workspace_id, account_id, fingerprint)`.
   `post_transaction` raises `DuplicateTransactionError` before writing a
   duplicate. The import commit path detects duplicates and overlapping
   statement periods and routes ambiguity to review.
3. **Review semantics**: overlapping or duplicate statements require review.
   An explicit reviewer approval may skip already-posted fingerprints but must
   still reconcile opening/closing balances; the skip is recorded.
4. **Request replay**: `idempotency_keys` stores endpoint requests by
   `(workspace, endpoint, key)` and request hash; replay returns the stored
   response. The advice-run route uses it for mutating advisory requests.
5. **Index replay**: Qdrant point IDs are deterministic UUID5 values of
   `(workspace, kind, entity, revision, chunk)`; at-least-once outbox
   redelivery upserts the same point. Duplicate delivery cannot duplicate
   rows.

The synthetic corpus uses deterministic `external_tx_id`/`tx_key` values;
re-import of the same statement file therefore returns the prior job, and
overlap tests cover the duplicate path.

## 7. Gateway database (separate schema)

The gateway has its own SQLAlchemy `DeclarativeBase` and engine, configured by
`PVC_FO_GATEWAY_DATABASE_URL`. It imports no ledger model. In Compose it uses
the `pvcfo_gateway` database created by
`infra/postgres/init-databases.sh`. SQLite is the local default outside
Compose.

```mermaid
erDiagram
    GW_CONSENTS {
        string id PK
        string jti UK
        string workspace_id
        string policy_id
        string policy_version
        string policy_digest
        string mode
        string purpose
        string destination_id
        string intent
        string dto_digest
        string snapshot_digest
        datetime expires_at
        string status
    }
    GW_DECISIONS {
        string id PK
        string run_id UK
        string workspace_id
        string policy_id
        string policy_digest
        string dto_digest
        string snapshot_digest
        string state
        string reasons
        string destination_id
        string provider
        string model_id
        string consent_jti
        string capture_digest
        datetime capture_expires_at
    }
    GW_DISCLOSURE_RECORDS {
        string id PK
        string workspace_id
        string purpose
        string dto_digest
        datetime first_used_at
        datetime last_used_at
        int request_count
    }
    GW_DISCLOSURE_USES {
        int id PK
        string record_id
        string workspace_id
        string purpose
        string dto_digest
        datetime used_at
        string run_id
    }
    GW_POLICY_EVENTS {
        int seq PK
        string event_id
        string event_type
        string decision_id
        string run_id
        string prev_hash
        string event_hash
    }
    GW_AUDIT_HEAD {
        int id PK
        int seq
        string event_hash
    }
    GW_AUDIT_CHECKPOINTS {
        string id PK
        int seq
        string event_hash
    }
    GW_CONSENTS ||--o{ GW_DECISIONS : referenced_by
    GW_DISCLOSURE_RECORDS ||--o{ GW_DISCLOSURE_USES : expands
    GW_DECISIONS ||--o{ GW_POLICY_EVENTS : produces
```

| Table | Role |
| --- | --- |
| `gw_consents` | Registered consent per `jti` with workspace, policy identity/digest, mode, purpose, destination, intent, DTO/snapshot digests, expiry, scope, status and revocation timestamp. Re-registering a revoked `jti` does not reactivate it. |
| `gw_decisions` | One decision per `run_id` (unique). Stores state (`RECEIVED`, `VALIDATED`, `ALLOWED`, `SENT`, `RESPONSE_VALIDATED`, `DENIED`, `DEGRADED_LOCAL`, `REJECTED_RESPONSE`), reason codes, policy/consent IDs, provider/model, digests, retries/attempts, circuit state, latency, disclosure summary and optional sanitized detail. |
| `gw_disclosure_records` | Distinct `(workspace, purpose, dto_digest)` disclosures within the rolling budget window; tracks first/last use and request count. Identical approved DTOs reuse the record. |
| `gw_disclosure_uses` | Append-style use rows with timestamp and run id, used to count requests in the rolling window. |
| `gw_disclosure_budgets` | Per `(workspace, purpose)` lock row for serialising budget reservation. |
| `gw_policy_events` | Hash-chained gateway audit events (`seq`, `prev_hash`, `event_hash`) for consent and decision lifecycle; writer role restriction is not provisioned (see limitations). |
| `gw_audit_head` | Current chain head. |
| `gw_audit_checkpoints` | Optional named checkpoints recording seq/hash for truncation detection. |

Budget semantics implemented in `pvcfo/gateway/store.py` and
`pvcfo/gateway/service.py`:

* policy limits are authoritative; settings can only tighten them;
* distinct DTO digests per `(workspace, purpose)` in the rolling window
  (`max_distinct_per_window`, default 5, window 24 h) and request count
  (`max_requests_per_window`, default 30);
* an identical DTO digest reuses its disclosure record instead of consuming a
  new distinct slot; every request still consumes a request-use slot;
* reservations are made atomically before the provider call. A denial leaves
  no provider call. Concurrent reservation tests exist in
  `tests/unit/test_gateway.py`.

The consent token is signed with `PVC_FO_CONSENT_SECRET` (HMAC) and carries
`typ`, `jti`, workspace, preview, policy id/version/digest, mode, purpose,
destination id, intent, DTO digest and snapshot digest. The gateway validates
it independently against its stored consent record. Capture files are outside
the database under `PVC_FO_CAPTURE_DIR` (default `data/captures`), with a TTL
(default 24 h); the database stores only capture metadata and digests.

## 8. Masking, identifiers and auxiliary stores

* PII identifiers are **not** stored raw where matching is needed:
  `identifier_hash` is a keyed HMAC, `identifier_masked` is for display, and
  the optional `identifier_encrypted` holds a reversible value encrypted with
  the configured key. Account statements are matched by
  `account_ref_hash` derived with the masking salt.
* The token vault is a **separate SQLite database** (`data/token_vault.db`)
  with table `token_map(token, entity_type, ciphertext, created_at,
  expires_at)`. Entries are Fernet-encrypted with
  `encryption_key` or `masking_salt`; resolved tokens expire after
  `token_map_ttl_minutes` (default 15). It is local-only and is never mounted
  into or reachable by the privacy gateway.
* Raw source files, extracted text, evidence snippets and uploads live in the
  local data directory/database. The application does not encrypt these at
  rest; OS/volume encryption and encrypted backups are operator
  responsibilities (`SEC-07`). Captures are files with mode `0600`.
* Market data is public and has no workspace-private inputs. In the synthetic
  stack it comes from `datasets/synthetic/corpus_v1/market/fixture`.

## 9. Invariants summary

| # | Invariant | Where enforced / tested |
| --- | --- | --- |
| I1 | Integer minor units for posted money; no float. | `pvcfo/core/money.py`, `pvcfo/ledger/service.py`; money/ledger tests. |
| I2 | Transaction postings sum to zero per currency; at least two postings. | `post_transaction`; `test_ledger_service.py`. |
| I3 | Assets positive; liabilities negative when owed; income negative; expense positive. | Posting rules and snapshot/report tests. |
| I4 | Transfers do not create income/expense; opening balances are equity. | `test_ledger_service.py`, `test_snapshot.py`. |
| I5 | Statement acceptance requires exact opening + rows = closing, original currency; mismatches go to review. | Ingestion service; pipeline/parsing tests. |
| I6 | Fingerprint uniqueness per workspace/account; same file reimport returns prior job. | Unique constraints; ledger/ingestion tests. |
| I7 | Corrections append evidence and revision; posted amount/date never overwritten; transaction remains balanced. | `correct_transaction`; `test_ledger_service.py`. |
| I8 | Outbox event created in the ledger transaction; Qdrant failure cannot roll back ledger. | `post_transaction`, RAG outbox; unit/integration tests. |
| I9 | Qdrant is masked, workspace-scoped and rebuildable; point IDs deterministic. | RAG index/outbox; RAG tests (Qdrant test conditional). |
| I10 | FX missing/stale is never silently 1:1; direction/date/source persisted. | FX lookup; FX/snapshot tests. |
| I11 | Gateway tables are separate from ledger tables; decisions are idempotent per run and budget reservations are atomic. | Gateway store/service; gateway tests. |
| I12 | Snapshot digest changes when included data changes and excludes warnings. | Snapshot digest tests. |
| I13 | Audit events are hash-chained; deletion/tampering is detectable at the application level. | Audit service; audit chain tests. |
| I14 | Token-vault and capture entries expire; token maps never enter the DTO or gateway. | Vault/capture tests; gateway allowlist tests. |

## 10. Lifecycle and retention notes

* Source documents and ledger rows are retained until deleted by an operator.
  The current API has no workspace delete/export endpoint; retention-driven
  purge jobs for source data, audit metadata, logs and backups are not
  implemented (see [privacy.md](privacy.md) and
  [operations.md](operations.md)).
* `TokenVault.purge_expired` and capture cleanup-on-access remove expired
  material; captures have a 24 h default TTL. Indexed chunks/vectors are
  derived data and can be rebuilt, but an entity deletion must remove both
  relational chunks and Qdrant points; deletion tooling is an operator
  procedure.
* Schema creation uses SQLAlchemy `create_all`; there is no migration history.
  A schema upgrade of an existing database volume is not automated.
