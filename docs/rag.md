# Local RAG, Retrieval and Transaction Classification

Status: implemented in `pvcfo/rag/` (owner: RAG). PV-1104 adds semantic+lexical
hybrid retrieval with deterministic reranking and metadata filtering, plus a real
local ONNX embedding path via `fastembed`
(`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 384 dimensions).
The deterministic hashing embedder remains the default/offline fallback. An
Ollama embed provider (`bge-m3`, 1024 dimensions) is retained in code and tests.
rc.2 text-only evaluation reached 1.0/1.0 (§6); **rc.3 extended retrieval v2**
(180 queries, OCR-seeded scans/receipts, 203 docs/448 chunks) is lower and reports
citation precision 0.8407/0.8417 for the best provider plus 0/9 unanswerable
abstention. See [retrieval-extended.md](retrieval-extended.md). Qdrant
integration tests run against the local service configured by settings; runtime
measurements are under `evidence/v1.0.0-rc.2/local-ai/`, and the retrieval
evidence under `evidence/v1.0.0-rc.3/retrieval/` (see §9 for current status).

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
| `pvcfo/rag/retrieval.py` | `search` / `search_local`, lexical+metadata `search_hybrid`, semantic+lexical reranked `search_hybrid_reranked` (PV-1104), API-shaped wrappers and metadata filters. |
| `pvcfo/rag/rerank.py` | Deterministic local reranker (`score_candidate`, metadata/date/category/merchant/document-type features); no model or external call. |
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
  optional package/model is unavailable it raises `RagConfigError`. Install it
  with `pip install -e ".[embeddings]"`.
* `get_embedder` selects the provider and never silently falls back to another
  provider. Switching embedding spaces would make an existing collection
  meaningless; an operator must rebuild/recreate explicitly.

**Selected rc.2 local model.** The selected reproducible semantic path for the
rc.2 retrieval evaluation is `fastembed` with
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384-dimensional,
multilingual, local ONNX). It runs on the CPU-only VPS with no GPU and keeps the
same 384-dimensional collection shape as hashing. A second real local run with
Ollama `bge-m3` (1024-d, CPU-tuned) also completed and is reported in §6. The
hashing provider stays as the deterministic offline fallback; the Ollama embed
provider code and tests are retained.

`embedding_info(embedder)` returns `{provider, dim, model}` for diagnostics.

rc.2 retrieval evaluation configuration (environment overrides; no file change
required). Use the selected semantic provider:

```bash
PVC_FO_EMBEDDING_PROVIDER=fastembed \
PVC_FO_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 \
PVC_FO_EMBEDDING_DIM=384 \
PVC_FO_QDRANT_COLLECTION=pvcfo_bench_fastembed_minilm_v1 \
PVC_FO_RAG_RERANK_ENABLED=true \
PVC_FO_RAG_RERANK_CANDIDATES=40 \
PVC_FO_RAG_EMBEDDING_BATCH_SIZE=16 \
.venv/bin/python scripts/run_retrieval_eval.py \
  --collection pvcfo_bench_fastembed_minilm_v1 \
  --skip-scanned --skip-receipts \
  --output evidence/v1.0.0-rc.2/retrieval/retrieval_eval_fastembed_multilingual_minilm.json
```

The Ollama embed provider is still available (`embedding_provider=ollama`,
for example `bge-m3`, 1024 dimensions, separate collection) and uses
`POST /api/embeddings` for single-query embedding and `POST /api/embed` with an
`input` list for indexing batches (falling back to the legacy per-text endpoint
only when the server returns 400/404/405/501). `RagIndex._embed_texts` slices
batches using `rag_embedding_batch_size` so a large rebuild never sends an
unbounded request. Returned vectors are validated against `embedding_dim` and
L2-normalised. `OllamaEmbedder(..., options={...})` accepts optional
`num_thread`, `num_ctx` and `num_batch` request options and the evaluation
script exposes matching flags, but the measured Ollama CPU path was not viable
for the benchmark.

**Measured reason for selecting fastembed.** On the reference VPS
(`evidence/v1.0.0-rc.2/local-ai/environment.json`: 12 vCPU AMD EPYC, 47 GiB
RAM, no GPU, AVX2; Ollama 0.40.25 on `127.0.0.1:11434`), a three-text `bge-m3`
embedding batch took **292.8 s** including model load (~76 s/text), and chat
generation with `qwen2.5:7b-instruct-q4_K_M` was about **0.04 tok/s**; the 7B
model load exceeded 3 minutes and 4B candidates (`qwen3-4b-instruct-2507`,
`gemma3:4b`) often needed more than 300 s to load. Downloaded models included
`qwen2.5:7b-instruct-q4_K_M` (4.68 GB, Q4_K_M), `bge-m3:latest` (1.16 GB) and
the 4B candidates. This is why the CPU path uses fastembed ONNX MiniLM for
embeddings; the real local LLM benchmark arm remains blocked.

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

### Dedicated collection for semantic embeddings (PV-1104)

Never point a non-hashing embedder at the default 384-d `pvcfo_chunks_v1`
collection. Use a separate collection whose vector size matches the provider.
The rc.2 semantic run used `pvcfo_bench_fastembed_minilm_v1` (384-d, Cosine);
the hashing baseline used `pvcfo_bench_hashing_eval_v1`.

```bash
# Retrieval-only reproduction (seeds P09/P10, rebuilds the collection):
PVC_FO_EMBEDDING_PROVIDER=fastembed \
PVC_FO_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 \
PVC_FO_EMBEDDING_DIM=384 \
PVC_FO_QDRANT_COLLECTION=pvcfo_bench_fastembed_minilm_v1 \
.venv/bin/python scripts/run_retrieval_eval.py \
  --collection pvcfo_bench_fastembed_minilm_v1 \
  --skip-scanned --skip-receipts \
  --output evidence/v1.0.0-rc.2/retrieval/retrieval_eval_fastembed_multilingual_minilm.json
```

The retrieval harness seeds faithful `Document`/`DocumentChunk` rows from the
frozen corpus files as well as transactions, so repository questions can be
scored against real chunk text. In the rc.2 run, `--skip-scanned --skip-receipts`
was used: the seeded set was **P09 86** (84 statement + 2 CSV) and **P10 98**
(96 statement + 2 CSV) documents. The **5 scanned statements and 14 receipts**
in P09/P10 were therefore not part of retrieval seeding. The collection, model,
dimension, rerank weights, `top_k=10` and corpus manifest digest are recorded in
the JSON reports. The hashing collection (`pvcfo_chunks_v1`, 384-d) is not
modified.

The hashing benchmark collection (`pvcfo_chunks_v1`, 384-d) is left untouched;
the separate collection is rebuilt explicitly by the evaluation script or by
`RagIndex.ensure_collection(recreate=True)` / `rebuild_index(..., recreate_collection=True)`.
The embedding model, dimension, collection and weight settings are recorded in
the JSON report so a run can be reproduced exactly. Benchmark profile settings
preserve the caller's `embedding_provider`/model/dimension (the base default is
still hashing), so an evaluation cannot silently downgrade a semantic run to
hashing.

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
| `date` | Booking date (ISO) for transactions; document period end/date from `extraction_meta` when known, otherwise `null`. |
| `currency` | Transaction currency; document currency from `extraction_meta` when known, otherwise `null`. |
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

* `search_hybrid(query, *, workspace_id, top_k=None, kind=None, ...)` is the
  backward-compatible deterministic lexical+metadata baseline
  (`strategy = "hybrid_lexical_metadata"`). It applies hard month/period,
  category and merchant signals and never calls an embedding endpoint.
* `search_hybrid_reranked(query, *, workspace_id, top_k=None, kind=None,
  month=None, category=None, merchant=None, ...)` is the PV-1104 strategy
  (`strategy = "hybrid_semantic_lexical_reranked"`). It:
  1. embeds the query locally and retrieves semantic candidates from Qdrant;
  2. builds a constrained lexical/metadata candidate pool (month/period,
     category, merchant, query targets);
  3. hard-filters candidates on workspace (profile), kind, month, category for
     transactions and explicit merchant text;
  4. reranks with `score_candidate` in `pvcfo/rag/rerank.py`:
     `rag_hybrid_semantic_weight * cosine_similarity` plus
     `rag_hybrid_lexical_weight * target/query overlap` plus date/category/
     merchant metadata bonuses and a document-type prior;
  5. deduplicates document chunks by `document_id` so one statement cannot
     consume the whole top-k.
  If the local embedder is unavailable it degrades to the lexical pool; it
  never fabricates semantic candidates.
* `search_hybrid_reranked_response(...)` returns the same API-shaped projection
  plus `{"strategy": "hybrid_semantic_lexical_reranked", "embedding": {...}}`.
* Month filters accept `YYYY-MM` (or the month named in the query in English,
  German, French, Spanish, Italian or Dutch). Category filters accept the
  taxonomy id or label. `merchant` matches the masked phrase in the chunk.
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

### rc.2 retrieval evaluation (P09/P10, 120 frozen questions)

Transactions and documents were evaluated **independently**, each with the 120
frozen retrieval questions, on a temporary masked Qdrant collection. Documents
were seeded from frozen text statements/CSV exports only; scanned statements and
receipts were intentionally skipped (coverage gap). Every returned row was
checked against profile maps.

| Embedding | Queries (tx / doc) | Tx Recall@10 | Tx citation precision | Doc Recall@10 | Doc citation precision | Cross-profile violations |
|---|---:|---:|---:|---:|---:|---:|
| fastembed multilingual MiniLM (384-d) | 120 / 120 | 1.0 | 1.0 | 1.0 | 1.0 | 0 |
| local Ollama `bge-m3` (1024-d, CPU-tuned `num_thread=2`) | 120 / 120 | 1.0 | 1.0 | 1.0 | 1.0 | 0 |
| hashing baseline (`hashing-blake2b-384`) | 120 / 120 | 1.0 | 1.0 | 1.0 | 1.0 | 0 |

Evidence:
`evidence/v1.0.0-rc.2/retrieval/retrieval_eval_fastembed_multilingual_minilm.json`,
`retrieval_eval_bge_m3.json` (collection `pvcfo_chunks_bge_v1`, frozen config
includes the dedicated local Ollama endpoints and `num_thread=2`,
`num_ctx=1024`, `num_batch=384`) and
`retrieval_eval_hashing_baseline.json`. The bge-m3 document expected-set recall
was 0.9417 because the same scanned/receipt OCR documents were skipped; its
per-profile rows are in the JSON. This supersedes the rc.1
benchmark's transaction-only retrieval/citation figures for the rc.2 release
narrative, but the frozen mock/replay benchmark remains a separate report.
Retrieval targets are met on this benchmark for text statements; the skipped
scanned/receipt documents and the local-LLM arm remain open (see §9).

### rc.3 extended retrieval v2 (P09/P10, 180 questions)

The v2 set keeps all 120 frozen rc.2 questions and adds 60 authored before any
v2 retrieval run: 16 multilingual, 16 paraphrase, 14 receipt, 5
scanned-statement and 9 unanswerable. All 203 documents/448 chunks were seeded
through the production extraction/masking/chunking path, including 5 scans and
14 receipts; 0 documents were skipped. Results are reported honestly below
(ratios rounded; failed queries count as misses):

| Provider | Tx Recall@10 | Tx expected R@10 | Tx precision | Doc Recall@10 | Doc expected R@10 | Doc precision | Unans abstention | Unans false citation | Cross-profile |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bge-m3 | 0.9883 | 0.9766 | 0.8407 | 0.9942 | 0.9912 | 0.8417 | 0.0000 | 1.0000 | 0 |
| MiniLM | 0.9474 | 0.9136 | 0.8250 | 0.9591 | 0.9474 | 0.8198 | 0.0000 | 1.0000 | 0 |
| hashing | 0.8772 | 0.8623 | 0.7862 | 0.9708 | 0.9591 | 0.8287 | 0.0000 | 1.0000 | 0 |

All three returned the base 120 questions at Recall@10 1.0 / precision 1.0,
but hard/extended queries expose lower citation precision (**<0.90**) and the
unanswerable set is a known weakness: no provider abstained (0/9) and all
falsely cited (9/9). The harness has no answer-generation abstention policy.
See [retrieval-extended.md](retrieval-extended.md),
`evidence/v1.0.0-rc.3/retrieval/` and
`evidence/v1.0.0-rc.3/metrics/retrieval_extended.json`.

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
  words/character fragments may be missed; the rc.2 fastembed multilingual MiniLM
  path adds a real local semantic option, and hashing remains the offline
  fallback.
* `embedding_dim` must match the chosen model's output dimension. Changing
  provider/dimension requires a deliberate collection rebuild/recreate; the
  processor never mixes embedding spaces.
* **Local LLM/embedding CPU limit.** Ollama 0.40.25 runs on the reference VPS
  (12 vCPU, 47 GiB RAM, no GPU, AVX2). Measured CPU inference was pathologically
  slow: a three-text `bge-m3` batch took **292.8 s** including load (~76 s/text),
  `qwen2.5:7b-instruct-q4_K_M` generated about **0.04 tok/s**, 7B load exceeded
  3 minutes, and 4B candidates (`qwen3-4b-instruct-2507`, `gemma3:4b`) often
  needed more than 500 s to load. In rc.3, a 12-task Arm E dev pilot selected
  `qwen2.5:3b-instruct-q4_K_M` (utility 0.9167, validity 0.667, p50 73.0 s,
  1.89 tok/s) over `qwen3:4b-instruct-2507` (utility 0.6875, validity 0.0, p50
  125.7 s); the 7B 12-task pilot did not complete. The full 120-task held-out
  run has 1/3 repeats complete (repeat 1: 120/120 E, 120/120 F), so the real local
  LLM benchmark arm remains **blocked**. An ASUS NUC is retained only as an
  optional secondary reference platform.
* **Extended retrieval quality.** The rc.3 v2 evaluation closed the rc.2
  scan/receipt seeding gap (203 docs/448 chunks, 0 skipped) but found lower
  citation precision on hard queries (best bge-m3 0.8407/0.8417 vs 1.0 on the
  text-only base set) and no abstention on 9/9 unanswerable questions. Do not
  present the rc.2 1.0/1.0 text-only results as full-corpus quality.
* Unit tests mock the Ollama endpoints and exercise fastembed failure/dimension
  handling. Local chat/embedding smoke and the text-statement retrieval
  evaluation ran; full-document-corpus quality, hard-query precision and
  benchmark-arm local-LLM performance remain incomplete.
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

* Unit tests cover deterministic embeddings/normalisation, Ollama `/api/embed`
  batching and legacy fallback, masking of index text, payload schema, point
  IDs/manifests, outbox processing against a temporary SQLite DB (rows created
  directly via ORM), retry/backoff, deterministic reranking/metadata filters
  (`tests/unit/test_rag_retrieval.py`), and classification rules plus
  monkeypatched Ollama clients.
* `tests/benchmark/test_benchmark_documents.py` verifies faithful
  `Document`/`DocumentChunk` seeding (real corpus SHA-256, masking, chunk
  hashes, no fabrication on extraction failure, idempotency).
* `tests/benchmark/test_benchmark_retrieval.py` verifies cross-profile
  violation detection.
* `tests/integration/test_rag_qdrant.py` is marked `integration`. It probes
  `{qdrant_url}/collections` and skips with an explicit reason when Qdrant is
  unreachable/unauthorised. Each test uses a unique
  `pvcfo_test_rag_<uuid>` collection (via settings override), cleans it up in a
  fixture, and never writes the production collection.
* `tests/integration/test_rag_ollama.py` is marked `integration` and probes the
  local Ollama `/api/tags`; it skips when the configured embedding model is not
  installed. It exercises a real `OllamaEmbedder` (`bge-m3` by default, with
  CPU-safe request options), `process_outbox`, a unique Qdrant test collection,
  `verify_index` and `search_hybrid_reranked` for transactions and documents.
  It never calls a cloud endpoint.
