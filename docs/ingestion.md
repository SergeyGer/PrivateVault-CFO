# Document ingestion (FR-01..FR-04)

Owner: `pvcfo/ingestion/**`, worker entrypoint `services/ingestion/main.py`.

The ingestion pipeline is deliberately split into pure parsers and
transactional orchestration:

| Module | Responsibility |
|---|---|
| `pvcfo/ingestion/service.py` | submit/validate, worker processing, review actions, detail/list/retry, page/file access |
| `pvcfo/ingestion/parsers.py` | pure statement/receipt/CSV parsers and template grammars |
| `pvcfo/ingestion/pipeline.py` | reconciliation evaluation, ledger commit, receipt linking, outbox/audit |
| `pvcfo/ingestion/adapters.py` | lazy adapters around masking, RAG classification and engine recurring modules |
| `pvcfo/ingestion/common.py` | statuses, MIME/filename/storage helpers, review reasons, masking safety helpers |
| `pvcfo/ingestion/worker.py` | stable worker exports (`process_pending_imports`, `process_import_job`) |
| `pvcfo/ingestion/errors.py` | `IMPORT_MALICIOUS_PDF` (shared core errors have no class with that code) |

`submit_import`, `review_import`, `retry_import`, `get_import_detail` and
`list_imports` participate in the caller's SQLAlchemy session and **never
commit**. The API route owns the commit. `process_import_job` and
`process_pending_imports` open their own sessions.

## Pipeline stages and statuses

```
RECEIVED ──claim──> PROCESSING ──> REVIEW_REQUIRED ──approve──> INDEX_PENDING
                          │                │  └─correct──────> RECONCILED ──approve──> INDEX_PENDING
                          ├─clean, auto_commit=false──> RECONCILED
                          ├─clean, auto_commit=true───> INDEX_PENDING
                          ├─unsupported template───────> REVIEW_REQUIRED (reject only)
                          ├─invalid/encrypted/malicious PDF -> REJECTED (error_code)
                          └─unexpected failure─────────> FAILED (error_code)
REVIEW_REQUIRED/RECONCILED ──reject──> REJECTED
FAILED/REJECTED ──retry──> RECEIVED
INDEX_PENDING ──RAG outbox──> INDEXED (document and job; handled by pvcfo.rag.outbox)
```

* `PROCESSING` is the atomic claim state (an `UPDATE ... WHERE status='RECEIVED'`
  that increments `attempts`). Concurrent workers cannot process the same job.
* `COMMITTED` is not persisted; it is the conceptual narrative state. The final
  commit state for both document and job is `INDEX_PENDING`.
* A malformed, encrypted, oversized, too-many-pages or malicious file ends
  `REJECTED` with a stable `error_code`; no ledger effects and no staging rows
  are kept.
* Unsupported templates and extraction/review findings end `REVIEW_REQUIRED`.
* Unexpected infrastructure errors end `FAILED` (retryable via `/retry`).
* Detailed status for `get_import_detail` follows `docs/api-contract.md`.
  Extra keys may be present (`revision`, `template`, `confidence`, etc.).

Worker entry points:

```python
process_pending_imports(settings=None, *, limit=5) -> int   # number of jobs claimed+processed
process_import_job(settings, job_id) -> str                 # final status
```

The API lifespan loop calls `process_pending_imports(settings)`.
`services/ingestion/main.py` is an optional CLI worker:

```bash
.venv/bin/python services/ingestion/main.py --once --limit 5
.venv/bin/python services/ingestion/main.py   # poll until SIGTERM
```

## Submission and file validation (FR-02)

`submit_import(session, settings, *, workspace_id, filename, data,
declared_mime=None, kind=None, account_id=None, mapping=None,
auto_commit=None, idempotency_key=None, actor="local-user", source="upload")`

* MIME is detected **only from magic bytes**: `%PDF-` → `application/pdf`,
  PNG signature, JPEG signature, otherwise strict UTF-8 text → `text/csv`
  (HTML/XML and binary content are rejected). Filenames and the declared
  Content-Type are never trusted. `declared_mime` is accepted for API symmetry
  and ignored.
* Size limit: `import_max_mb` (default 20 MB) at submission. PDF page limit:
  `import_max_pages` (default 100), checked with PyMuPDF **before** extraction.
* Safe filename: path components, control characters and non-printable
  characters are removed; length is bounded (200 characters, extension
  preserved).
* Storage is content-addressed at
  `settings.upload_path/<safe-workspace>/<sha256>` = `data/uploads/...`.
  `documents.storage_path` stores the data-relative path
  `uploads/<workspace>/<sha256>`; file access resolves it against
  `settings.data_path` and rejects traversal. Files are written atomically with
  `0600` permissions in a `0700` workspace directory.
* SHA-256 dedupe: the same `(workspace, sha256)` always returns the existing
  job with `created=false`, including under concurrent submissions (the insert
  runs in a SAVEPOINT and the unique-constraint loser returns the winning job).
* `Idempotency-Key` (≤120 chars): the same key with the same file replays the
  existing job; the same key with a different file raises
  `IDEMPOTENCY_CONFLICT` (409). Records are stored in `idempotency_keys` with
  endpoint `imports.submit` and also on `import_jobs.idempotency_key`.
* Allowed kinds: `statement`, `csv`, `receipt` (or omitted).
  * CSV requires a valid `mapping`; missing/invalid mapping → 422.
  * Statement requires PDF; receipt allows PDF/PNG/JPEG; CSV requires text.
    A declared kind that conflicts with magic bytes → `IMPORT_INVALID_FILE`.
  * Omitted kind: PDF → statement (receipt PDFs are re-detected during
    processing from their labels), images → receipt, text → CSV.
* Account validation: an explicit `account_id` (or `mapping.account_id`) must be
  a non-system user asset/liability account in the workspace; otherwise 422.
  Currency compatibility is checked during processing and becomes a review
  reason, because PDF statement currency is not known at upload time.
* The declared mapping and request metadata are persisted with the document
  (`extraction_meta.kind_explicit`, `requested_account_id`, `csv_mapping`,
  `source`); no parsing happens in `submit_import`.
* Initial state: document and job `RECEIVED`, correlation id = job id,
  `auto_commit` defaults to `settings.import_auto_commit`.
* Audit: `import.received` with safe metadata only
  (`job_id, document_id, sha256, bytes, kind, mime_type, auto_commit, source`).

## Extraction and safety

`pvcfo.masking.extract.extract_document` is the only extraction path (text PDFs
via PyMuPDF, image/scanned OCR via Tesseract; no PDF links/scripts are ever
executed). The pipeline maps typed failures:

| Failure | Result | `error_code` |
|---|---|---|
| Encrypted PDF | REJECTED | `IMPORT_ENCRYPTED` |
| Malformed PDF/file | REJECTED | `IMPORT_MALFORMED` |
| PDF active content (`/JavaScript`, `/JS`, `/OpenAction`, `/Launch`, `/EmbeddedFile`, `/RichMedia`, `/AA`) | REJECTED | `IMPORT_MALICIOUS_PDF` |
| More than `import_max_pages` | REJECTED | `IMPORT_TOO_MANY_PAGES` |
| File larger than `import_max_mb` | REJECTED | `IMPORT_TOO_LARGE` |
| Unsupported magic bytes / kind mismatch | REJECTED/422 | `IMPORT_INVALID_FILE` |

The extraction module performs its own safety scan. Its `safe=false` result is
mapped to `REJECTED`/`IMPORT_MALICIOUS_PDF`. (Some generated scanned PDFs can
contain an `/AA` byte sequence inside a compressed image stream; the safety
scanner treats that as active content. This is the authoritative module's
behaviour and the ingestion pipeline follows it.)

`extraction_meta` stores safe metadata: extraction method, OCR flag, per-page
method/confidence, warnings, template, header evidence, chunk count and receipt
fields. Raw holder/IBAN values are never placed there.

## Template grammars (exact formats)

All statement templates are line-oriented; rows use `" | "` separators. The
parser tolerates blank lines, extra spaces around pipes/dates and common OCR
umlaut loss (`Wahrung`, `Eroffnungssaldo`). A line containing `|` that does not
parse into six fields becomes a staging row with `status="needs_review"` and
null fields; the reviewer can correct it.

### `nordbank_giro`

German, asset/checking, locale `de`, default currency EUR, `balance_sign=+1`.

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
05.01.2026 | 05.01.2026 | Rheinmarkt | Lastschrift | Ref: NB-2026-000101 | -245,80
Ende des Auszugs
```

### `atlas_current`

English, asset/checking, locale `en`, default currency GBP, `balance_sign=+1`.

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
12 Jan 2026 | 12 Jan 2026 | Nordwerk GmbH | Salary | Ref: ATL-2026-000101 | 3,450.00
End of statement
```

### `atlas_credit`

English, liability/credit_card, locale `en`, default currency GBP,
`balance_sign=-1`. `Previous balance:` is the opening label. Rows are
statement-signed (charges positive, payments/credits negative); ledger amounts
multiply by `balance_sign`.

Template detection: `NORD BANK AG` + `Kontoauszug` → `nordbank_giro`;
`ATLAS BANK PLC` + `CURRENT ACCOUNT STATEMENT` → `atlas_current`;
`ATLAS BANK PLC` + `CREDIT CARD STATEMENT` → `atlas_credit`. Anything else is
`REVIEW_REQUIRED` with `UNSUPPORTED_TEMPLATE`, no rows and no statement extract;
only `reject` is allowed (the file is stored and downloadable).

Row fields: booking date, value date, counterparty, description, reference
(`Ref: ` prefix stripped), amount. Dates: `%d.%m.%Y` (de) and
`%d %b %Y` (en). Amounts use `pvcfo.core.money.parse_amount` with the template
locale. `external_tx_id` = the bank reference. Row confidence = page
confidence (1.0 for text PDFs); OCR pages carry `method="ocr"` and confidence.

### Receipts

PDF text or PNG/JPEG via OCR. German labels (`Datum:`, `Beleg-Nr:`, `SUMME:`)
and English labels (`Date:`, `Receipt:`, `TOTAL:`). Merchant = first non-empty
line; date, total/currency and reference are parsed. Optional time suffix is
ignored. Receipt parse failures produce `RECEIPT_INCOMPLETE` review reasons.
Receipts never post ledger transactions.

### Generic CSV

`mapping` is a JSON object (or JSON string) with at least:

```json
{"delimiter": ";", "locale": "de", "date_format": "%d.%m.%Y",
 "columns": {"booking_date": "booking_date", "value_date": "value_date",
   "counterparty": "counterparty", "description": "description",
   "reference": "reference", "amount": "amount", "currency": "currency",
   "opening_balance": "opening_balance", "closing_balance": "closing_balance",
   "account_ref": "account_ref"},
 "account_id": "<optional>", "account_kind": "asset", "currency": "<optional default>"}
```

* Required mapping keys: `delimiter` (single character), `locale` (`de`/`en`),
  `date_format`, `columns` with at least `booking_date` and `amount`.
* Columns map logical names to header names or zero-based indices. Missing
  `value_date` defaults to the booking date. Optional `account_ref`/`iban`/
  `account_identifier`/`account_number`/`account` columns provide an account
  reference (use the IBAN for matching/creation).
* Rows are statement-signed. `account_kind` (mapping, default `asset`) and,
  once resolved, the account kind determine `balance_sign` (`asset:+1`,
  `liability:-1`). If no explicit currency is mapped, currency is taken from
  the rows; a row can override the currency cell and mismatches become review
  reasons.
* Opening/closing are read from the first non-empty mapped cell. Missing/
  unparseable values → `MISSING_BALANCES`. Period = explicit period columns if
  mapped, otherwise min/max booking date.
* If no account is resolved and no account reference exists →
  `ACCOUNT_UNRESOLVED`; rows are still extracted. The reviewer can supply
  `account_id` and balances.
* A mapped column missing from the header produces `CSV_MAPPING_ERROR`.
* No mapping → 422 at submission (`CSV imports require a mapping`). Only the
  documented mapping keys are persisted; unknown client keys (for example a
  raw `account_iban` helper field) are ignored and not stored in metadata.

## Account resolution

During processing (never at upload time):

1. Explicit `account_id` (request or mapping): must still be a user account in
   the workspace. If it has been deleted it becomes `ACCOUNT_UNRESOLVED`; no
   silent fallback to another account.
2. Else raw statement/CSV IBAN/reference:
   `identifier_hash = iban_fingerprint(reference, settings.masking_salt)` →
   `get_account_by_identifier`. Found account is used even if currency/kind
   differ (those become review reasons).
3. Else create a user account via `create_user_account` when the currency is
   known: template kind/subtype/currency, institution, identifier hash,
   `identifier_masked` (`mask_iban`, e.g. `DE89 •••• •••• 7890`),
   `asset_class="cash"` for assets. Names:
   * `nordbank_giro` → `Nordbank Giro ••••<last4>`
   * `atlas_current` → `Atlas Current ••••<last4>`
   * `atlas_credit` → `Atlas Credit Card ••••<last4>`
   * CSV → `CSV Current ••••<last4>` (or `CSV Credit Card`, etc.)
   The institution is `NORD BANK AG` / `ATLAS BANK PLC`; CSV uses
   `mapping.institution` or `CSV import`.

`StatementExtract` stores the statement-signed printed opening/closing,
`balance_sign`, account kind/subtype, masked/hashed reference (never the raw
IBAN), currency, period, rows count, reconciliation status, confidence and
JSON notes (`has_opening`, `has_closing`, `has_period`, `has_currency`,
`header_errors`, `computed_closing_minor`, source). For CSV the account kind
and sign are synchronized once an account resolves. Receipts store parsed
fields and linking results in `documents.extraction_meta["receipt"]`.

## Masking, chunks and RAG

* After extraction, page text and row/opening/receipt evidence snippets are
  masked through `pvcfo.masking.masking.mask_text` with
  `settings.masking_salt` and `known_names=[holder]` for statements.
* Defence in depth: parsed header identifiers (IBAN, compact IBAN, BIC, account
  number) are additionally replaced by deterministic masking tokens. This
  covers generated/test IBANs that fail the strict mod-97 check used by the
  detector. Header identifiers found by regex are similarly treated for
  unsupported templates.
* Stored locally: `documents.extracted_text` (raw), `documents.extracted_text_masked`,
  `DocumentChunk.text_masked` (~700-character chunks per page, deterministic,
  `chunk_index` unique per document, `content_hash` = SHA-256 of the masked
  chunk). Raw snippets remain local in staging evidence; masked snippets are
  stored alongside for display/search.
* On commit, an `index.document` outbox event is written; the RAG outbox worker
  indexes `DocumentChunk` rows and later moves document/job to `INDEXED`.
  Ledger transactions get `index.transaction` events from the ledger service.
* Never logged: raw text, holder names, IBANs, questions, row snippets, audit
  exceptions. Audit payloads contain ids, counts, codes and digests only.
  Reviewer reasons are stored as reviewer metadata (truncated in audit events).

## Reconciliation and commit (FR-03/04)

`evaluate_statement` computes review reasons; `commit_statement` posts in the
caller's transaction and raises `ReconciliationError` (409) on any mismatch.
Auto-commit requires **all** of: supported template, account resolved, every
row parsed with required fields, no duplicate rows within the statement, no
overlap with committed transactions, confidence ≥
`review_confidence_threshold`, currency/kind consistent, opening matches the
ledger, `printed opening + Σ rows == printed closing`, and no other review
reason. `auto_commit=false` stops at `RECONCILED` for manual approval.

Arithmetic/reasons (objects `{code, message, field?}`):

| Code | Trigger |
|---|---|
| `UNSUPPORTED_TEMPLATE` | no supported bank template; no rows/statement extract |
| `LOW_CONFIDENCE` | extraction confidence below threshold |
| `ROW_PARSE_ERROR` | any row `needs_review` or missing required booking date/amount |
| `DUPLICATE_ROWS` | identical fingerprint/business identity within the statement |
| `OVERLAPPING_STATEMENT` | any row fingerprint already posted, or committed transactions in the statement period |
| `OPENING_BALANCE_MISMATCH` | account has history and ledger balance at period start differs from printed opening |
| `CLOSING_BALANCE_MISMATCH` | statement arithmetic fails, or ledger final balance would not match closing |
| `ACCOUNT_UNRESOLVED` | no explicit/matched/created account (CSV without reference/account) |
| `ACCOUNT_CURRENCY_MISMATCH` | statement/row currency differs from the resolved account currency |
| `ACCOUNT_KIND_MISMATCH` | template kind (asset/liability) differs from account kind |
| `MISSING_BALANCES` | opening or closing absent/unparseable (CSV needs both for approval) |
| `MISSING_PERIOD` | period absent and not derivable |
| `MISSING_CURRENCY` | CSV has no currency and no account/mapping currency |
| `MIXED_CURRENCY` | rows use multiple currencies/differ from statement currency |
| `CSV_MAPPING_ERROR` | mapped column missing from the CSV header or missing required mapping |
| `HEADER_PARSE_ERROR` | statement header line present but unparseable |
| `OUT_OF_ORDER_STATEMENT` | committed transactions exist after the statement period end |
| `RECEIPT_INCOMPLETE` / `RECEIPT_NO_MATCH` / `RECEIPT_AMBIGUOUS_MATCH` | receipt fields/candidate outcomes |

Opening balance rules:

* `prior = balance_before(period_start) + Σ opening-balance transactions dated
  exactly on period_start` (ledger `balance_before` excludes on-date rows).
* `has_history` = any committed transaction dated on or before `period_start`.
* No history: the ledger has no opening; `post_opening_balance` is inserted
  dated `period_start` with ledger amount = `balance_sign * printed opening`
  when nonzero, linked to the document with `opening_balance` evidence. No
  synthetic adjustment entry is ever invented.
* History: the printed opening (ledger signed) must equal `prior`; otherwise
  `OPENING_BALANCE_MISMATCH` (no auto-correction).
* Predicted closing includes existing in-period moves and skips existing
  fingerprints; `OUT_OF_ORDER_STATEMENT` blocks retroactive posting.

Commit transaction (one session/transaction):

1. Post opening balance when required (`post_opening_balance`, evidence,
   outbox `index.transaction` from the ledger).
2. Post each non-skipped row via `post_transaction`:
   ledger amount = `balance_sign * row amount`; currency = account currency;
   `source_kind="statement"` or `"csv"`; `document_id`; value date; bank
   reference as `external_tx_id`; fingerprint via `transaction_fingerprint`;
   category from `classify_transaction` (fallback merchant catalogue), stored
   `category_source` (`rule`/`llm`/`user`), confidence. Existing fingerprints
   are skipped **only** for approved overlap. Staging rows are never posted as
   adjusted amounts.
3. Create `Evidence` per posted row (`statement_row`: page, span, snippet,
   masked snippet, confidence) and for the opening balance.
4. Verify `account_balance_minor(as_of=period_end) == balance_sign * closing`;
   otherwise raise and roll back the commit savepoint/transaction.
5. Insert `BalanceSnapshot` (ledger-signed opening/closing, period, document,
   `reconciled=true`).
6. Ensure the `index.document` outbox event (idempotent by document revision).
7. Set document and job to `INDEX_PENDING`, clear review/error fields, write
   `job.result` (`rows_total`, `rows_posted`, `rows_skipped`,
   `transactions_committed` including any opening transaction,
   `opening_balance_transaction_id`, `rows_digest`, review override metadata).
8. Audit `import.committed` with counts, ids and digest (no raw values).
9. Call `pvcfo.engine.recurring.refresh_recurring_items` best-effort after a
   successful statement commit (failures never affect the import).

During automatic processing the ledger commit runs inside a SAVEPOINT: a
failure rolls back only ledger evidence/status changes and leaves staging rows
for review (`CLOSING_BALANCE_MISMATCH`, etc.). The same session transaction
still persists the review state and audit event.

`transactions_committed` in `job.result` lists all ledger transactions created
by the import (including the opening-balance transaction when one was posted).

## Review actions

`review_import(session, settings, workspace_id, job_id, *, action,
corrections=None, account_id=None, opening_balance=None, closing_balance=None,
reason=None, link_transaction_id=None, actor="local-user")`.

Review is allowed only from `REVIEW_REQUIRED` or `RECONCILED`; other states raise
`IMPORT_NOT_REVIEWABLE` (409). Actions:

* **`correct`** — requires non-empty `reason` (≤500 chars). Applies row
  corrections and statement overrides, writes `Correction` rows
  (`target_type=staging_row|statement_extract`, previous/corrected JSON, actor,
  reason), increments row revision for changed rows and document revision for
  statement-level changes, recomputes fingerprints, fills missing currencies and
  re-evaluates. **Never posts.** Clean result → `RECONCILED`; otherwise
  `REVIEW_REQUIRED`. Audit `import.corrected`.
  * Row fields: `row_id`, optional `booking_date`, `value_date`, `amount`
    (decimal string) or `amount_minor` (integer), `currency`, `counterparty`,
    `reference`, `description`, `category`, `external_tx_id`. Unknown fields or
    unknown rows → 422. A category change sets `category_source="user"`;
    re-submitting the same category does not change provenance. Corrections to
    amount/date/currency recompute the fingerprint. Each `Correction` stores
    full previous/corrected row or statement snapshots.
  * Statement overrides: `account_id` (must be a user account in this
    workspace), `opening_balance`/`closing_balance` (decimal strings, minor-unit
    rounding via `pvcfo.core.money`; canonical dot decimals are accepted in
    addition to the document locale). Missing balances become present.
  * Review amounts accept the canonical English decimal string and the document
    locale (strict parser; ambiguous malformed groupings are rejected).
* **`approve`** — allowed from `REVIEW_REQUIRED`/`RECONCILED`. Optional
  corrections/overrides in the same request are applied and recorded. Blocking
  reasons other than `LOW_CONFIDENCE` and `OVERLAPPING_STATEMENT` raise
  `RECONCILIATION_MISMATCH` (409) with `details.reasons` and include no ledger
  effects. Low-confidence and overlap overrides are recorded in
  `job.result.review` and the audit payload. Exact statement and ledger
  reconciliation is still required. Overlap approval skips existing
  fingerprints; within-statement duplicate rows cannot be approved. Commits in a
  SAVEPOINT, then refreshes recurring items best-effort.
* **`reject`** — sets document/job `REJECTED`, stores the reason in
  `error_message`/`job.result.rejection_reason`, writes no postings, audit
  `import.rejected`. Unsupported templates can only be rejected.
* **`link`** — receipts only. Requires `link_transaction_id`; validates the
  transaction is committed, belongs to the workspace, has the receipt currency,
  equal absolute amount, date within ±3 days, is an expense-like category
  (not transfer/opening/income/equity/fx-clearing), and is not already linked to
  another receipt. Links evidence, records receipt metadata, sets
  `INDEX_PENDING`, and never creates a transaction. Audit `import.linked` then
  `import.committed`.

Reviewer authentication/authorization is enforced by the API layer
(`auth_with_csrf`); the service validates actor/action/state and treats
out-of-state reviews as permission errors (`IMPORT_NOT_REVIEWABLE`).

`retry_import(session, settings, workspace_id, job_id, actor=...)`:

* Only `FAILED` or `REJECTED` jobs. Resets document/job to `RECEIVED`, clears
  errors/review reasons/result, resets template/confidence/page count/extracted
  text, deletes chunks/staging/statement extract, preserves the request metadata
  needed to reprocess (requested account, kind_explicit, source, CSV mapping),
  and resets document revision to 1. Audit `import.retried`.
* Attempts are cumulative and incremented on each claim.

## Receipt linking

Receipt processing never posts ledger transactions.

Candidate query: committed transactions in the workspace with the receipt
currency, `abs(tx.amount_minor) == abs(total_minor)`, `|tx.booking_date -
receipt.date| <= 3 days`, an expense-like category (expense or
`uncategorized`; transfer/opening/income/equity/fx-clearing excluded), a
normalised merchant match (normalised counterparty contains merchant or vice
versa), not already linked to a receipt document. Zero candidates →
`RECEIPT_NO_MATCH`; multiple → `RECEIPT_AMBIGUOUS_MATCH`; exactly one and
auto-commit/confidence ok → link automatically (`import.linked`). If
`auto_commit=false`, a unique clean match stops at `RECONCILED` awaiting
`link`. Low confidence and ambiguity require review.

Linking does not create a cash movement. Evidence `kind="receipt"` is attached
to the existing transaction; `documents.extraction_meta["receipt"]` stores
merchant, date, total, currency, reference, matched ids, linked id, status and
confidence. `job.result.linked_transaction_id` is set.

## Evidence and document access

* Staging `evidence` JSON: `{page, text_span_start, text_span_end, snippet,
  bbox?, confidence, method, masked_snippet}`; offsets are absolute character
  offsets into `documents.extracted_text`. The final `Evidence` rows contain
  page, span, snippet, masked snippet and confidence (statement_row,
  opening_balance, receipt).
* `get_document_page(session, settings, workspace_id, document_id, page)` →
  `(bytes, "image/png")`. PDFs are rendered 1-based at 150 dpi; PNG/JPEG
  receipts return the original bytes for page 1. CSV/text → `NotFoundError`,
  out-of-range/missing → `NotFoundError`.
* `get_document_file(session, settings, workspace_id, document_id)` →
  `(bytes, mime_type, safe_filename)`; the API sets
  `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.
* `get_import_detail(session, settings, workspace_id, job_id)` and
  `list_imports(session, workspace_id, limit=50, offset=0)` match the shapes in
  `docs/api-contract.md` (extra keys allowed).

## Audit events

All events use `append_audit_event` in the same transaction as the state change,
with `correlation_id = job_id`:

`import.received`, `import.extracted`, `import.review_required`,
`import.corrected`, `import.committed`, `import.rejected`, `import.failed`,
`import.retried`, `import.linked`.

Automatic worker events use actor `system:ingestion`; submission/review/retry use
the supplied actor. Payloads are safe metadata: ids, counts, reason codes,
hashes/digests, template/kind, confidence, retry attempt, reviewer reason
(metadata entered by the reviewer). The hash chain (`verify_audit_chain`) stays
valid across auto-commit, review and failure paths.

## Dependency adapters / assumptions

* Masking: `pvcfo.masking.extract.extract_document`, `mask_text`, `mask_iban`,
  `iban_fingerprint`, `normalise_iban`, `mask_value` are called from
  `pvcfo/ingestion/adapters.py`. The fallback masking path is only used if the
  authoritative module cannot be imported; it never stores raw PII in masked
  fields.
* Ledger: `create_user_account`, `get_account_by_identifier`,
  `post_opening_balance`, `post_transaction`, `transaction_fingerprint`,
  `find_existing_fingerprints`, `balance_before`, `account_balance_minor`.
* Classifier: `pvcfo.rag.classify.classify_transaction(counterparty,
  description, amount_minor=..., currency=..., settings=...)` returning an
  object/dict with `category`, `confidence`, `source`; fallback is the
  deterministic merchant catalogue (confidence 0.6) then `uncategorized`.
* Recurring: `pvcfo.engine.recurring.refresh_recurring_items(session,
  workspace_id, as_of)` after successful statement commits, best effort.
* The service layer owns all transaction boundaries; `session.commit()` is the
  API's job for submit/review/retry. No commits are performed inside those
  functions.

## Tests

```bash
.venv/bin/python -m pytest tests/unit/test_ingestion*.py
```

The suite (54 unit tests plus one API integration test) covers
MIME/oversize/malformed/encrypted/malicious/page-limit
handling, template and locale parsing, sign conventions, corrupt closing and
opening mismatches, duplicates, overlap approval skipping, concurrent
submission/processing with a SQLite file DB, corrections/revisions, CSV mapping
and account resolution, receipt linking/no-match/ambiguity/duplicate guards,
OCR (generated scanned statement and receipt image, with clear skips when
Tesseract is unavailable), page rendering/file access, audit-chain validity,
and an optional generated-corpus end-to-end test that skips cleanly when
`datasets/synthetic/corpus_v1` is not generated or has no scanner-safe scanned
statement.
