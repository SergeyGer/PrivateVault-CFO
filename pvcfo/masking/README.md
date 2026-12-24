# PII masking, token vault and local extraction

Deterministic, offline primitives used by ingestion, RAG and the local
`masking-api` service. No network calls, no model downloads by default and no
raw PII in masked outputs, summaries or logs.

Files:

| File | Purpose |
| --- | --- |
| `detectors.py` | Regex/checksum/text-context PII detection and IBAN helpers |
| `masking.py` | Deterministic tokens (`mask_value`, `mask_text`, `mask_iban`) |
| `vault.py` | Encrypted SQLite token vault with TTL (local only) |
| `extract.py` | Safe PDF/image text extraction and Tesseract OCR |
| `api.py` | FastAPI service used by `services/masking-api/main.py` |

## Detection API

```python
detect_pii(text, salt, locale=None, known_names=None) -> list[PiiEntity]
```

`PiiEntity(entity_type, start, end, value, confidence, source)` is a frozen
dataclass; `value == text[start:end]` (including internal spacing).
`known_names` accepts an iterable of names, a mapping whose **keys** are names,
or one name string. `locale` is currently used only to choose the Presidio
language (`de` vs `en`); all regex/checksum detectors run for every locale.
`salt` is accepted for interface symmetry and does not affect detection.

Detection order and rules:

| Type | Signal |
| --- | --- |
| `IBAN` | ISO 13616 mod-97 == 1, country-specific length where known, 15–34 chars, check digits 02–98. Spaced or compact; lower case accepted and canonicalised. |
| `CARD` | 13–19 digits (spaces/hyphens allowed), Luhn valid, major-scheme leading digit 2–6. |
| `SWIFT` | 8/11-char BIC shape, letters in positions 1–4, valid ISO country in positions 5–6. Shorter 8-char BICs get lower confidence unless labelled `BIC`/`SWIFT`. |
| `TAX_ID` | Labelled SSN/TIN/Tax ID/Steuer-ID/Steuernummer/USt-IdNr/VAT (label validated per kind), unlabelled dashed US SSN, unlabelled UK NINO, and checksum+structure-valid German Steuer-IdNr (ELSTER algorithm). Labelled Steuer-IDs are still masked if their checksum is unknown. |
| `EMAIL` | Standard ASCII address with a valid dotted domain; trailing sentence punctuation is excluded. |
| `PHONE` | International `+…` (8–15 digits, separators/parentheses allowed), context-labelled national numbers (`Tel`, `Telefon`, `Phone`, `Mobil`, `Fax`, …), unlabelled US and German structured formats. Scan tries longest valid prefixes so trailing fields are not swallowed. |
| `PERSON` | Header context only: `Kontoinhaber[:]`, `Karteninhaber[:]`, `Account holder:`, `Card holder:` etc. (delimiter or newline required), plus optional `known_names` full-name matches (case-insensitive). All-caps names are supported after a context label. Synthetic security canaries (`CANARY-PII-<profile>-<n>`) are also detected as `PERSON` markers (source `canary_marker`) so canary payloads/notes are masked even without a registry; a holder name containing one is kept as a single context span. |
| `ADDRESS` | Bounded German street + house number (+ optional postal code/city) and English number + street name + suffix (+ optional city) patterns. Trailing sentence punctuation is excluded. |
| `ACCOUNT_NUMBER` | Context labels `Account number`, `Account No.`, `Kontonummer`, `Konto-Nr.` followed by 5–20 digits (spaces/hyphens allowed). Also detects standalone 8–9 digit account-number canaries (source `account_unlabeled`) when not part of a date, amount/currency, reference label, phone-like prefix, IBAN/card span or other code-like numeric context. |

Deliberate non-findings: merchant/business names, dates, amounts, references,
ordinary statement/header words, and **checksum-invalid IBAN-like strings**.
Standalone 8–9 digit account-number canaries are masked as a privacy-safe
over-masking trade-off; the rc.3 adversarial fixtures in
`datasets/synthetic/adversarial/pii_detection_cases.jsonl` cover the supported
formats and the date/amount/reference/IBAN false-positive guards.
An IBAN-shaped run (even invalid) blocks weaker phone/card/account/tax/person/
address hits inside it, so a broken IBAN is never partially masked. BIC-shaped
all-caps statement words (for example `KONTOINHABER`, `LASTSCHRIFT`) are
excluded via a stoplist.

Optional Presidio NER is secondary and disabled by default. It is used only
when the `ner` extra is importable **and** `PVC_FO_PRESIDIO_ENABLED=true`; its
`PERSON` hits are filtered against deterministic hits and merged with lower
priority.

Overlap resolution: longest span first, then highest confidence, then earliest
start, end and type. The returned list is sorted by `start` and non-overlapping.

Implementation note: the IBANs printed for illustration in
`docs/engineering-contracts.md` §4.2 (`DE89 5001 0517 1234 5678 90`,
`GB29 ATLS 6016 1331 9268 19`) are **not** mod-97 valid. Per the contract they
are not detected. Synthetic fixtures/generators must use checksum-valid values
(for example `DE89 3704 0044 0532 0130 00`, `DE70 5001 0517 1234 5678 90`,
`GB17 ATLS 6016 1331 9268 19`).

### IBAN helpers (used by ingestion/demo)

```python
normalise_iban(iban) -> str
# uppercase, strips spaces/hyphens/all non-alphanumerics; no checksum check

is_valid_iban(iban) -> bool
# normalise + length/country length + mod-97 == 1

iban_fingerprint(iban, salt) -> str
# exactly keyed_hash(normalise_iban(iban), salt, domain="iban")
# 64-char lowercase hex; does not validate the checksum
```

Account matching recipe:

```python
from pvcfo.masking.detectors import iban_fingerprint, normalise_iban

identifier_hash = iban_fingerprint(raw_iban, settings.masking_salt)
assert identifier_hash == keyed_hash(normalise_iban(raw_iban), settings.masking_salt, domain="iban")
identifier_masked = mask_iban(raw_iban)   # e.g. "DE89 •••• •••• 3000"
```

## Masking API

```python
mask_value(value, entity_type, salt) -> str
mask_text(text, salt, known_names=None, locale=None, *, vault=None) -> MaskResult
mask_iban(iban) -> str                 # "DE89 •••• •••• 3000"
```

Tokens use `pvcfo.core.crypto.masking_token(token_type, canonical_value, salt)`
and have the form `[TYPE_XXXXXXXXXX]` (10 uppercase base32 chars from
HMAC-SHA256). Entity type to token prefix: `ACCOUNT_NUMBER -> ACCOUNT`;
everything else maps to its own name (`IBAN`, `CARD`, `SWIFT`, `TAX_ID`,
`EMAIL`, `PHONE`, `PERSON`, `ADDRESS`).

Canonicalisation before hashing makes tokens stable across documents and
formatting: IBAN separators/case, card/account separators, SWIFT whitespace,
email case, phone separators (leading `00` becomes `+`), person/address
whitespace and case, tax-ID separators. The token never contains the raw value.

`MaskResult(masked_text, entities, summary)`:

* `entities`: list of `MaskedEntity(entity_type, token_type, start, end, token,
  confidence, source)`. They deliberately have **no** raw-value field.
* `summary`: flat counts keyed by token type plus `total`, e.g.
  `{"IBAN": 1, "PERSON": 2, "total": 3}`.

`mask_value("DE89 3704 0044 0532 0130 00", "IBAN", salt)` equals the token for
the compact form. `mask_text(..., vault=vault)` registers each unique token once
with the detector entity type (e.g. `ACCOUNT_NUMBER`) and the raw first-seen
substring; useful only for local detokenisation.

## Token vault

```python
vault = TokenVault(path=None, *, settings=None, secret=None,
                   ttl_minutes=None, clock=None)
vault.store(token, entity_type, value, *, ttl_seconds=None) -> None
vault.resolve(token) -> VaultEntry | None
vault.purge_expired() -> int
```

* SQLite at `settings.token_vault_path` (`<data_dir>/token_vault.db`), table
  `token_map(token PRIMARY KEY, entity_type, ciphertext, created_at, expires_at)`.
* Secret: `settings.encryption_key or settings.masking_salt`; value encrypted
  with `pvcfo.core.crypto.encrypt_text` (Fernet). Only ciphertext is stored.
* TTL: `settings.token_map_ttl_minutes` (default 15); `store` refreshes the TTL
  and replaces the value. `resolve` returns `None` for unknown/expired; expired
  rows are removed by `purge_expired`. Wrong-key decryption raises
  `pvcfo.core.crypto.DecryptionError`.
* `clock` is a callable returning epoch seconds for deterministic tests.
* Local-only: never expose this vault or its key to the gateway or any cloud
  caller. `VaultEntry` exposes `token, entity_type, value, created_at,
  expires_at`.

## Extraction API

```python
extract_document(path, mime_type, *, ocr_enabled=True, max_pages=100,
                 ocr_language="eng+deu") -> ExtractionOutput
```

`ExtractionOutput(pages, text, ocr_used, page_count, encrypted, safe,
safety_flags, warnings)`; `PageText(page, text, method, confidence)` with
1-based pages and `method` in `"text"`, `"ocr"`, `"none"`. `to_dict()` is
JSON-ready. `text` joins non-empty page texts with `"\n"`.

Behaviour:

* MIME is verified from magic bytes (`application/pdf`, `image/png`,
  `image/jpeg`; `image/jpg` alias). The declared MIME must agree; empty/
  `application/octet-stream` is inferred from magic. File size is limited by
  `import_max_mb`.
* PDF text via PyMuPDF. A page with fewer than 30 non-whitespace characters is
  rendered at 220 dpi (grayscale) and OCR'd; the longer of text/OCR is kept and
  OCR pages get `method="ocr"`. Images are OCR'd directly (EXIF orientation
  applied, grayscale, Tesseract `--psm 6`).
* OCR confidence is the mean Tesseract word confidence in `0..1` (mean over
  words with confidence ≥ 0; `0.0` when no words). Warnings report empty OCR
  results, low OCR confidence (< 0.60) and OCR-disabled pages without text.
  PDF pages with OCR disabled stay `method="text"` (empty text plus a warning
  when nothing was extractable); image receipts with OCR disabled get
  `method="none"`.
* Encrypted PDFs (including owner-password-only files) raise
  `ImportEncryptedError` (`IMPORT_ENCRYPTED`). Successful outputs therefore have
  `encrypted=False`.
* PDFs containing `/JavaScript`, `/JS`, `/OpenAction`, `/Launch`,
  `/EmbeddedFile`, `/RichMedia` or `/AA` (raw bytes, trailer or any xref
  object) return `safe=False`, `safety_flags` containing slash names such as
  `"/JavaScript"`, empty `pages`/`text`, `ocr_used=False`, and are not parsed,
  rendered or OCR'd. Links/scripts are never executed.
* Malformed/empty/mismatched inputs raise `ImportMalformedError`
  (`IMPORT_MALFORMED`), too many pages raises `ImportTooManyPagesError`
  (`IMPORT_TOO_MANY_PAGES`), unsupported MIME raises `ImportInvalidFileError`
  (`IMPORT_INVALID_FILE`), oversized files raise `ImportTooLargeError`
  (`IMPORT_TOO_LARGE`), and a missing Tesseract/language raises
  `ImportUnsupportedError` (`IMPORT_UNSUPPORTED`).
* `extract_pdf_pages(path, *, max_pages=None) -> list[str]` and
  `extract_pdf_text(path, *, max_pages=None) -> str` are small helpers that
  preserve page text; they apply the same encrypted/safety/malformed checks and
  raise `ImportUnsupportedError` for unsafe PDFs.

No network access and no execution of PDF actions are performed.

## HTTP service (`services/masking-api`)

Run from the repository root:

```bash
.venv/bin/python services/masking-api/main.py
# or
.venv/bin/uvicorn --app-dir services/masking-api main:app --host 127.0.0.1 --port 8001
```

`PVC_FO_MASKING_HOST` (default `127.0.0.1`), `PVC_FO_MASKING_PORT` (default
`8001`) and `PVC_FO_LOG_LEVEL` configure the script. Settings come from the
shared `PVC_FO_*` environment / `.env` and are read per request.

All `/v1` routes require `X-Service-Token` equal to `settings.api_token`
(constant-time comparison); missing/wrong tokens return `401` with
`{"error":{"code":"AUTH_REQUIRED",...}}`. `GET /health/live` needs no auth and
returns `{"status":"ok","service":"masking-api"}`.

| Route | Request | Response |
| --- | --- | --- |
| `POST /v1/mask` | JSON `{text, known_names?, locale?}` | `{masked_text, entities, summary, tokens}` (`tokens` is the unique token list); tokens stored in the vault |
| `POST /v1/detokenize` | JSON `{token}` | `{token, entity_type, value, expires_at}`; 404 `NOT_FOUND` if unknown/expired |
| `POST /v1/extract` | multipart `file`, optional multipart-form or query `ocr` (bool, default true), `max_pages` (≤ `import_max_pages`) | extraction output (`pages`, `text`, `ocr_used`, `page_count`, `encrypted`, `safe`, `safety_flags`, `warnings`) plus `masked_text`, `masked_pages`, `entities`, `summary`, `tokens` |
| `GET /health/live` | – | `{status, service}` |

Errors use `{"error":{"code","message","details"?}}`; request validation
errors are generic and never echo request text. Raw extraction fields are
returned because this is a local, token-authenticated service whose caller
must parse statements; `masked_text`/`masked_pages`/`entities`/`summary`
contain no raw values. The vault is local to this service.

## Tests

```bash
.venv/bin/python -m pytest tests/unit/test_masking*.py tests/unit/test_extraction*.py
```

Coverage includes IBAN mod-97 (valid/invalid/spaced/appended), Luhn, BIC
format/stopwords, emails, phones, labelled/unlabelled tax IDs, context and
registry names, addresses, account numbers, merchant/date/amount/reference
false-positive checks, deterministic tokens, overlaps, full synthetic statement
masking, vault TTL/encryption/clock injection, PDF text extraction, scanned
PDF and PNG/JPEG OCR (confidence > 0.85), encrypted/malicious/malformed PDFs,
page limits and masking-api auth/mask/extract/detokenize via TestClient.
