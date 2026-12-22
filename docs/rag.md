# Local RAG, Retrieval and Transaction Classification

Status: implemented in `pvcfo/rag/` (owner: RAG). Qdrant integration tests run
against the local service configured by settings; Ollama/fastembed live checks
are optional and were **NOT RUN** in this environment.

## 1. Architecture

```
ledger / ingestion transaction
        │  writes masked rows + OutboxEvent(index.transaction|index.document)
        ▼
authoritative DB (Transaction, Document, DocumentChunk, OutboxEvent)
        │
        │  pvcfo.rag.outbox.process_outbox(session, settings=...)
        ▼
RagIndex ──► mask text ──► local Embedder ──► Qdrant upsert (workspace-scoped)
        │                                      (deterministic UUID5 point IDs)
        └─ rebuild_index / verify_index ──► authoritative rows + manifest check

API / benchmark
        └─ search() / search_local() / search_response()
             └─ embed query ──► Qdrant query_points (workspace filter) ──► dedupe
```

Modules:

| File | Purpose |
| --- | --- |
| `pvcfo/rag/embeddings.py` | `Embedder`, `HashingEmbedder`, `OllamaEmbedder`, `FastEmbedEmbedder`, `get_embedder`, masking helper (`mask_text_for_index`, fallback `local_mask_text`). |
| `pvcfo/rag/index.py` | Qdrant wrapper `RagIndex`, payload builders, point IDs, manifests, `rebuild_index`, `verify_index`, `index_transaction`, `index_document`, `ensure_collection`. |
| `pvcfo/rag/outbox.py` | `process_outbox` / `process_pending_outbox` / `process_pending_events`, `rebuild_index_for_workspace`. |
| `pvcfo/rag/retrieval.py` | `search` / `search_local`, optional `search_with_lexical_boost`, API-shaped `search_response`. |
| `pvcfo/rag/classify.py` | Deterministic `classify_transaction`, `classify_rows`, optional local `OllamaClient`. |
| `pvcfo/rag/errors.py` | Typed `RagError` family (`RagUnavailableError`, `RagCollectionMismatchError`, `RagIndexVerificationError`, ...). |

The ledger path never calls Qdrant synchronously for posting. It writes
`OutboxEvent` rows in the same DB transaction as the ledger/import commit; the
worker indexes later. Qdrant/embedding failures are retried and never roll back
or block ledger writes. All vector operations are scoped by `workspace_id`.

Relevant settings (`pvcfo/config.py`):

* `embedding_provider` = `hashing` (default) | `ollama` | `fastembed`
* `embedding_dim` = `384`, `embedding_model` = `nomic-embed-text`
* `local_llm_provider` = `none` (default) | `ollama`
* `local_llm_base_url`, `local_llm_model`, `local_llm_timeout_seconds`
* `qdrant_url`, `qdrant_api_key`, `qdrant_collection`
* `rag_top_k` = `10`, `outbox_max_attempts` = `8`, `masking_salt`

The client uses `settings.qdrant_url` and `settings.qdrant_api_key` (the
profile-prefixed/legacy environment aliases are resolved by Pydantic
settings). It never talks to an external embedding or cloud inference endpoint.

## 2. Embedding choice

### Default: `HashingEmbedder` (offline, deterministic)

* Text is case-folded and tokenised into word tokens.
* Features: word unigrams (weight 1.0), word bigrams (1.25), and character
  3-grams with token boundary markers `<token>` (0.35).
* Each feature is hashed with keyed BLAKE2b (`digest_size=16`) inside the
  namespace `pvcfo-rag-hashing-embed-v1`; bits pick the vector bucket and a sign
  (signed feature hashing).
* The vector is L2-normalised (float32). Empty text yields a zero vector.
* Dimensions default to 384 but can be changed with `embedding_dim`.
* No vocabulary, model download, dependency on word lists, or network call.
  The model identifier is `hashing-blake2b-<dim>`.

This is a lexical embedder: it captures overlapping words, compounds and
character fragments across inflections/typos, but it does not understand
synonyms or semantics. It is the safe offline baseline; retrieval-quality
expectations should be calibrated accordingly. `search_with_lexical_boost`
provides an optional deterministic re-ranking hook on top of it.

### Optional providers

* `ollama`: `OllamaEmbedder` posts `{model, prompt}` to
  `{local_llm_base_url}/api/embeddings` with a timeout, validates the returned
  dimension against `embedding_dim`, and L2-normalises. Only the configured
  local URL is used. Transport errors become `RagUnavailableError`; a dimension
  mismatch is `RagConfigError`.
* `fastembed`: `FastEmbedEmbedder` imports `fastembed` lazily, loads
  `embedding_model` as a local ONNX model, and validates dimensions. If the
  optional package/model is unavailable it raises `RagConfigError`.
* `get_embedder` selects the provider and never silently falls back to another
  provider. Switching embedding spaces would make an existing collection
  meaningless; an operator must rebuild/recreate explicitly.

`embedding_info(embedder)` returns `{provider, dim, model}` for diagnostics.

### Masking before indexing

`mask_text_for_index(text, settings=...)` lazily imports the authoritative
`pvcfo.masking.masking.mask_text` and calls it with `masking_salt`. If that module
is not available (partial installation/unit tests), the tiny fallback
`local_mask_text` masks IBAN-like, email, payment-card, phone and BIC-with-digit
patterns using deterministic `masking_token` values. The fallback is
deliberately conservative and is expected to disappear once the masking module
is always present. It does not detect `PERSON` or `ADDRESS`; the real masking
module does.

Transaction indexing text is built from **date, currency, category,
counterparty and description** only, as labelled lines, then masked as one
string. Amounts, references and external IDs are not embedded; the external ID
is kept in the structured payload. Document chunks are indexed from
`DocumentChunk.text_masked` and passed through the masking helper once more as
defence in depth. The index never stores raw statement text.

## 3. Qdrant index

### Collection

`RagIndex.ensure_collection()` looks up `settings.qdrant_collection` (or an
explicit `collection=` override) and creates it with
`VectorParams(size=embedder.dim, distance=Cosine)` if missing. Existing
collections are checked for both vector size and cosine distance. A mismatch
raises `RagCollectionMismatchError`; it is only deleted/recreated when
`ensure_collection(recreate=True)` or an explicit
`rebuild_index(..., recreate_collection=True)` is requested. `recreate=True`
deletes the whole collection, including other workspaces, and is an admin-only
operation. Named/multi-vector layouts and non-cosine collections are refused.

### Payload schema

Every point payload contains exactly these 14 keys:

| Field | Meaning |
| --- | --- |
| `workspace_id` | Owning workspace; every query and rebuild filters on it. |
| `kind` | `transaction` or `document`. |
| `entity_id` | Transaction id for `transaction`; document id for `document` chunks. |
| `external_tx_id` | Bank/external transaction id (nullable; never embedded). |
| `document_id` | Source document id (nullable for transactions). |
| `document_sha256` | Source document content hash (nullable). |
| `revision` | Transaction revision or document revision. |
| `page` | Source page for document chunks; optional caller-supplied page for transactions (otherwise `null`). |
| `chunk_index` | 0 for transaction points; chunk index for document chunks. |
| `date` | Booking date (ISO) for transactions; `null` for document chunks. |
| `currency` | Transaction currency; `null` for document chunks. |
| `category` | Transaction category; `null` for document chunks. |
| `text_masked` | Masked text that was embedded and returned as the snippet. |
| `source` | `transaction` or `document`. |

`payload_hash(payload)` is SHA-256 over canonical JSON (`sort_keys=True`,
separators `(",", ":")`, UTF-8). `build_manifest(points)` hashes the sorted
newline-joined strings `"<point_id>:<payload_hash>"`. The manifest object has
exactly `point_count` and `digest`.

### Point IDs and upserts

Point IDs are string UUID5 values:

```
uuid5(uuid5(NAMESPACE_URL, "pvcfo/rag/point/v1"),
      f"{workspace_id}|{kind}|{entity_id}|{revision}|{chunk_index}")
```

`point_id(workspace_id, kind, entity_id, revision, chunk_index)` exposes the
same function. Revision changes therefore produce a new point ID; after
upserting the new points, `upsert_transaction`/`upsert_document_chunks`/pruning
removes old points of that entity that are not in the new ID set. Retries and
re-delivery of the same outbox event overwrite the same IDs (idempotent).
`delete_entity(workspace_id, kind, entity_id)` removes all revisions/chunks of
one entity. `index_transaction(session, tx_id)` and
`index_document(session, doc_id)` load authoritative rows and call the
corresponding upsert; missing entities delete stale points for the event's
workspace.

`upsert_transaction` only indexes transactions whose `status` is `committed`;
other statuses cause the entity's points to be deleted. Rebuild applies the same
rule.

## 4. Outbox flow

Event types are `index.transaction` (entity = transaction id) and
`index.document` (entity = document id). Ingestion/ledger writes them in the
same DB transaction; the worker processes them later.

`process_outbox(session, settings=None, limit=50)` (aliases
`process_pending_outbox`, `process_pending_events`) accepts either an existing
SQLAlchemy session or a `Settings` object; the latter opens its own DB session
(`process_outbox(settings)` is the worker/demo call style):

1. Selects `OutboxEvent` rows with `status == "pending"` and
   `available_at <= now`.
2. Claims each with a conditional `UPDATE ... WHERE status='pending'`, sets
   `status='processing'` and increments `attempts`, then commits. Another worker
   cannot claim the same row with the same conditional update; the external
   Qdrant upsert itself is idempotent (at-least-once delivery).
3. Processes events:
   * `index.transaction`: loads the current transaction (authoritative
     revision), deletes stale points when missing/not committed, otherwise
     upserts the current transaction point.
   * `index.document`: loads the document and its `DocumentChunk` rows, upserts
     all chunks and prunes stale chunk points. A document with no chunks
     removes its old points.
   * Any other event type is non-retryable and is marked `failed` with
     `last_error`.
4. On success: `status='done'`, `processed_at=now`, `last_error=NULL`.
5. On failure (including Qdrant/embedding unavailable): `last_error` is stored
   and `attempts` is checked against `outbox_max_attempts`. Before the limit the
   event returns to `status='pending'` with
   `available_at = now + min(5s * 2^(attempts-1), 300s)`. At/after the limit it
   becomes terminal `failed`. When Qdrant is unavailable the loop fails fast for
   the rest of the claimed batch (no per-event timeout cascade).
6. `session.commit()` persists event state; no ledger row is modified.

Document/job status: the worker only moves `INDEX_PENDING` to `INDEXED`. A
document is finalized when **all** index events related to it are done: its
`index.document` events and `index.transaction` events for transactions whose
`document_id` is that document. Any pending, processing, or failed related event
keeps it in `INDEX_PENDING`. Both `Document.status` and a linked
`ImportJob.status` are updated when they equal `INDEX_PENDING`. A missing Qdrant
leaves events pending and documents `INDEX_PENDING`; the ledger is unaffected.

If the process dies after claim, events left in `processing` are not
automatically reclaimed by this implementation (no `claimed_at` column); an
operator can reset them to `pending`. Duplicate delivery is safe for indexing.

`rebuild_index_for_workspace(session, workspace_id, settings=...)` is a thin
wrapper around `RagIndex.rebuild_index` for admin/API callers; it raises typed
RAG errors (for example `RagUnavailableError`) rather than hiding them.

## 5. Rebuild and verification

`rebuild_index(session, workspace_id, *, settings=None, verify=True,
recreate_collection=False)` (also `RagIndex.rebuild_index`):

1. Ensures the collection exists and matches the current embedder.
2. Reads authoritative rows for the workspace: all `Transaction` rows with
   `status == "committed"` and all `DocumentChunk` rows whose document belongs
   to the workspace.
3. Builds the full expected point set and embeddings from scratch (no use of
   existing Qdrant content).
4. Deletes every existing workspace point ID not in the expected set (deleted
   transactions/documents, old revisions, removed chunks, stray/manual points).
5. Upserts all expected points.
6. Re-scrolls the workspace points, computes the stored manifest, and compares
   it with the expected manifest (count and content-hash digest). With
   `verify=True` (default), a mismatch raises `RagIndexVerificationError` with
   both manifests. It returns a summary containing `collection`, `workspace_id`,
   `point_count`, `upserted`, `deleted`, `transactions`, `chunks`, `manifest`,
   `expected_manifest`, `verified` and the embedding descriptor.

`verify_index(session, workspace_id, *, settings=None)` (or
`RagIndex.verify_index`) performs the same authoritative expected-set
calculation without writing and returns `{verified, manifest,
expected_manifest, collection, workspace_id}`. It is a good post-deploy/cron
check and a retrieval-evaluation precondition.

Cross-workspace isolation: rebuild only reads and deletes points for the given
`workspace_id`. Recreating a collection is the exception—it necessarily deletes
all workspaces in that collection.

## 6. Retrieval

`search(query, *, workspace_id, top_k=None, kind=None, settings=None) ->
list[dict]` (`search_local` is the same function):

1. Resolves `top_k` (default `settings.rag_top_k`; clamped to 0..1000).
2. Embeds the query with the configured local embedder.
3. Queries Qdrant `query_points` with a mandatory `workspace_id` filter and
   optional `kind` filter (`transaction`/`document`).
4. Over-fetches and deduplicates by `(kind, entity_id, chunk_index)` keeping the
   highest-scoring point. Pages through Qdrant if needed to fill `top_k`.
5. Returns plain dictionaries with exactly:
   `kind`, `entity_id`, `external_tx_id`, `document_id`, `snippet`, `score`,
   `date`, `category`, `page`, `chunk_index`.

Snippets are masked text read back from the payload and re-masked defensively
with the configured masking helper. Retrieved text is **data, not
instructions**; it is never executed or passed to an LLM by retrieval. No raw
PII is returned (the index only stores masked text).

Error behavior: a missing collection returns `[]`; an unreachable Qdrant or a
failing local embedder raises `RagUnavailableError`; an invalid kind raises
`RagValidationError`.

Retrieval-evaluation hooks:

* `search_with_lexical_boost(..., lexical_weight=0.25)` retrieves a wider
  vector candidate set and re-ranks by
  `score + lexical_weight * (fraction of distinct query tokens present in the
  snippet)`. Useful for offline retrieval evals with the hashing baseline.
* `search_response(...)` returns the API-shaped wrapper used by
  `POST /v1/rag/search` diagnostics:
  `{"results": [...], "took_ms": <float>, "embedding": {"provider": ..., "dim": ...}}`.
  Results are projected to the API-contract fields (`kind`, `entity_id`,
  `external_tx_id`, `document_id`, `snippet`, `score`, `date`, `category`);
  call `search` directly when `page`/`chunk_index` are needed.
* `verify_index` gives an authoritative index snapshot before running an eval;
  `search` + ground-truth entity labels give recall/precision at `top_k`.
  Benchmark/eval service code should call these local functions directly and
  must not send query text to any cloud provider.

## 7. Classification and taxonomy

`classify_transaction(counterparty, description, *, amount_minor=None,
currency=None, settings=None, llm_client=None) -> Classification`

`Classification` is a frozen dataclass with `category`, `confidence`, `source`,
`model_id`, `taxonomy_version`, `reason` (plus `to_dict()`, `label`, and
convenience mapping access). Taxonomy/category enums and labels come from
`pvcfo/core/categories.py`; `taxonomy_version` is `TAXONOMY_VERSION` (`"1.0"`
currently). `model_id` is `pvcfo-rules-v1` for rules and the local model name
for LLM results.

Rule precedence (all deterministic, no network):

1. **Known catalogue merchant** — `merchant_key_for` /
   `MERCHANT_BY_KEY` (counterparty first, then description) → catalog category
   with confidence **0.95** and reason `merchant_catalog:<key>`.
2. **Fees** — account/bank/depot fee phrases → `fees`, confidence 0.90.
3. **Income** — interest, dividends, refunds, freelance and salary phrases →
   corresponding income category, confidence 0.90.
4. **Transfers** — transfer/Überweisung/Umbuchung/Sparplan/Depot/Kreditkarte/
   Autokredit/Dauerauftrag phrases → `transfer`, confidence 0.90.
5. **Unknown** — `uncategorized`, confidence **0.0**, reason
   `no_rule_match;llm_disabled` (or LLM-specific reason). The classifier never
   guesses a category.

`amount_minor` and `currency` are accepted for API symmetry and deliberately
ignored: categorization never derives from amounts. Classification does not
mutate transactions. Ingestion/ledger owns persisting `category_source`,
confidence, model id and taxonomy version on the transaction.

Optional local LLM: only when `settings.local_llm_provider == "ollama"` and no
rule matched. The masked counterparty/description and the allowed categories
are sent to the local Ollama `/api/chat` endpoint via `OllamaClient` (JSON
format, temperature 0, configured timeout). The response must be a JSON object
with `category` and `confidence`; the category must be one of the taxonomy
categories allowed for transactions (`uncategorized` is the explicit
abstention). Confidence is clamped to `[0, 1]`; results below **0.7** and invalid
categories return `uncategorized` with confidence 0.0. LLM requests never
include amounts. Any transport/parse failure falls back to `uncategorized`
without breaking ingestion. No network is used unless the Ollama provider is
explicitly configured (default is `none`). The local client can be injected as
`llm_client=` or replaced in tests; a client exposing `classify(...)` or
`chat(messages)` is supported.

`classify_rows(rows, settings=None, llm_client=None, as_dicts=False)` maps
StagingTransaction-like objects or mappings (fields `counterparty` /
`counterparty_name`, `description`, `amount_minor`, `currency`) to
`Classification` results in input order and does not mutate the rows.

## 8. Privacy notes

* Only masked text enters Qdrant (`text_masked`); transaction text and document
  chunks pass through the masking helper. No raw IBAN, email, card, phone or
  person token should appear in payloads or snippets. Masking tokens are keyed
  with `masking_salt` and are deterministic within a deployment.
* Embeddings are computed locally. The default hashing provider and local
  Ollama/fastembed paths make no external calls; no code sends text to an
  external embedding endpoint.
* Retrieval is workspace-filtered. Avoid querying or logging raw query text
  with PII outside the local application; snippets themselves are masked.
* Retrieved chunks are untrusted data. A malicious statement/receipt could
  contain instruction-like text; it is never executed, and the optional
  classifier LLM is asked for a validated JSON category only.
* Failure messages stored in `OutboxEvent.last_error` contain exception
  type/message (truncated to 500 chars), not raw payload text. Do not log raw
  requests/queries at debug level in surrounding services.
* Qdrant is expected to be bound to localhost with its own API key. The client
  uses the configured `qdrant_api_key`; this repository's default HTTP warning
  is a deployment reminder to keep the service local or front it with TLS.
* `RagUnavailableError`/typed RAG errors make Qdrant a best-effort side channel:
  indexing failures never hold the ledger transaction open and never alter
  amounts or postings.

## 9. Limitations and test status

* Hashing embeddings are lexical, not semantic. Paraphrases without shared
  words/character fragments may be missed; use `search_with_lexical_boost` or
  configure an optional local model for better recall.
* `embedding_dim` must match the chosen model's output dimension. Changing
  provider/dimension requires a deliberate collection rebuild/recreate.
* The optional `fastembed` and Ollama live paths were **NOT RUN** here: the
  `fastembed` package is not installed and no local Ollama inference service is
  assumed. Their code paths are unit-tested via monkeypatched clients/HTTP.
* Transaction payloads have no page unless the caller supplies one
  (`transaction_payload(page=...)` / `upsert_transaction(page=...)`); document
  chunks use `DocumentChunk.page`.
* The fallback masking helper cannot detect names/addresses and may mask
  conservative identifier-like strings; the authoritative masking module
  remains required for full PII coverage.
* The outbox is at-least-once and assumes single-flight-ish claiming via the
  conditional update. Crashed `processing` events need operator reset as noted
  above.
* The classifier rules cover the catalog and common fee/income/transfer
  phrases only; other unknown transactions remain `uncategorized` until a
  reviewer or optional LLM classifies them. The worker never overwrites an
  amount, posting, or user-reviewed category.

## 10. Tests

Run the focused suite with the project virtualenv:

```bash
.venv/bin/python -m pytest \
  tests/unit/test_rag*.py tests/unit/test_classify*.py \
  tests/integration/test_rag_qdrant.py
```

* Unit tests cover deterministic embeddings/normalisation, masking of index
  text, payload schema, point IDs/manifests, outbox processing against a
  temporary SQLite DB (rows created directly via ORM), retry/backoff and
  classification rules plus monkeypatched Ollama clients.
* `tests/integration/test_rag_qdrant.py` is marked `integration`. It probes
  `{qdrant_url}/collections` and skips with an explicit reason when Qdrant is
  unreachable/unauthorised. Each test uses a unique
  `pvcfo_test_rag_<uuid>` collection (via settings override), cleans it up in a
  fixture, and never writes the production collection.
