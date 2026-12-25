# ADR-007: CPU-only local runtime — fastembed for embeddings, Ollama measured

- **Status:** Accepted for `v1.0.0-rc.2` (remediation baseline; date 2026-12-23).
  rc.3's 12-task dev pilot selected a 3B model, but repeats and the 7B row were
  incomplete. **rc.4 update:** Arm E is complete at 3/3 held-out repeats
  (120/120 E and F each; combined utility 0.867361, validity 0.469444, failures
  0, outbound leakage 0, response leakage 192); the 7B dev row is a
  post-selection reference (12 attempted, 9 complete, 3 parse errors). The
  selected model remains 3B and local LLM default remains `none`.
- **Decision owner:** Project maintainer
- **Related requirements:** `FR-08`, `FR-09`, `FR-12`, `FR-19`, `NFR-01`,
  `SEC-02`, `AC-09`, `AC-10`

## Context

The reference VPS is CPU-only: 12 vCPU AMD EPYC, 47 GiB RAM, no GPU, AVX2. PV-1104
provisioned Ollama 0.40.25 (`127.0.0.1:11434`) with `qwen2.5:7b-instruct-q4_K_M`,
`bge-m3:latest` and 4B candidates (`qwen3-4b-instruct-2507`, `gemma3:4b`).
Measured CPU inference was pathologically slow: a three-text `bge-m3` embedding
batch took 292.8 s including load (~76 s/text); qwen7B generated about 0.04
tok/s; 7B load exceeded 3 minutes and 4B loads often exceeded 300 s. A real
local-LLM benchmark arm could not complete, while the product still needs a
local, privacy-preserving embedding path and an honest fallback.

## Decision

1. **Hashing remains the default.** The deterministic offline hashing embedder
   (384-d) stays the default and fallback; it is tested and works without model
   downloads or network access.
2. **fastembed ONNX is the supported semantic path.** Use
   `fastembed` with
   `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384-d,
   multilingual) for real local semantic retrieval. The optional package is
   installed through the `embeddings` extra; a separate Qdrant collection is
   required and the embedder fails rather than silently switching vector spaces.
3. **Ollama provider code/tests are retained, not selected for benchmarking.**
   `OllamaEmbedder` (bge-m3, 1024-d) and the Ollama chat/classification provider
   remain available for operators with stronger hardware. The rc.2 retrieval
   benchmark uses fastembed; the real local-LLM benchmark arm E remains blocked,
   not converted to a mock result.
4. **Retrieval evaluation coverage is explicit.** Seed faithful
   transaction/document rows from text statements and CSV exports; document
   recall is evaluated independently of transaction recall. Scanned statements
   and receipts are skipped with documented flags and are not counted as
   covered. Cross-profile violations are checked on every returned row.
5. **Hardware optionality.** An ASUS NUC is retained only as an optional
   secondary reference platform for future local-model testing; it is not part
   of the rc.2 evidence and no result is claimed from it.
6. **No cloud embeddings.** All embedding paths are local; the OpenRouter path
   is only for approved hybrid proposals and never receives embedding text.

## Consequences

Positive:

* A real local semantic embedding path works on the CPU-only reference host and
  meets the retrieval targets on the text-statement benchmark.
* Hashing remains a deterministic offline fallback; there is no silent provider
  mixing.
* CPU limits and skipped document classes are recorded instead of hidden.

Negative / accepted:

* The real local-LLM arm cannot run on this host in session time; AC-10 is
  blocked and the mandatory local-LLM benchmark remains a release blocker.
* Fastembed adds an optional dependency/model download; model weights are not
  vendored. The default installation remains hashing-only.
* Scanned/receipt retrieval and OCR-derived chunks are not covered by the rc.2
  retrieval result; receipt OCR accuracy is also not measured.
* Ollama support is opportunistic and may require a GPU or a stronger host
  (for example the optional NUC) before it is practical.

## Alternatives considered

| Alternative | Why not chosen |
| --- | --- |
| Make Ollama `bge-m3` the primary embedding path | Measured CPU latency (~76 s/text) makes corpus indexing and evaluation impractical in session time. |
| Remove Ollama code | The provider is useful on stronger hardware and already has tests; removing it would lose an operator option. |
| Use a cloud embedding API | Contradicts local-only indexing and would create a new egress path for private-derived text. |
| Wait for a GPU host | Blocks local semantic retrieval now; fastembed provides a usable CPU path with an explicit coverage boundary. |
| Treat arm E's blocked status as a completed zero-utility result | The report records E as blocked/incomplete (0/120), not as a completed local-LLM result; AC-10 stays OPEN. |

## Implementation files

- `pvcfo/rag/embeddings.py`, `pvcfo/rag/index.py`, `pvcfo/rag/retrieval.py`,
  `pvcfo/config.py`, `pyproject.toml` (`embeddings` extra)
- `scripts/run_retrieval_eval.py`, `pvcfo/benchmark/retrieval.py`
- `tests/unit/test_rag_embeddings.py`, `tests/unit/test_rag_retrieval.py`
- `docs/rag.md`, `docs/benchmark-live.md`

## Verification

- `evidence/v1.0.0-rc.2/retrieval/retrieval_eval_fastembed_multilingual_minilm.json`
  and `retrieval_eval_hashing_baseline.json`: both models achieved transactions
  and documents Recall@10 1.0 / citation precision 1.0 over 120 questions each,
  with 0 cross-profile violations; text statements/CSV only.
- `evidence/v1.0.0-rc.2/local-ai/environment.json`: host/Ollama environment;
  measured latency notes are in [../rag.md](../rag.md).
- Live benchmark arm E: 0/120, blocked by a local-model availability timeout
  (a prior E attempt is preserved), AC-10 BLOCKED.
- See [../rag.md](../rag.md), [../benchmark-live.md](../benchmark-live.md) and
  [../known-limitations.md](../known-limitations.md).
