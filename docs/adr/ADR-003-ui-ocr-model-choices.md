# ADR-003: UI, OCR and model choices

- **Status:** Accepted for `v1.0.0-rc.1` (implementation baseline; date 2026-12-22)
- **Decision owner:** Project maintainer
- **Related requirements:** `FR-02`, `FR-08`, `FR-09`, `FR-12`, `FR-20`,
  `NFR-01`, `SEC-02`, `SEC-09`, `T05`, `T12`

## Context

The specification asks for a local React/TypeScript UI with no third-party
assets, local OCR/vision for scanning, local embeddings and optional local
models, with a mock provider for deterministic tests and a live cloud provider
only for separate hybrid evidence. Hardware assumptions include a CPU-only
local host; the reference deployment must remain usable offline. The
environment in which this implementation was assembled had no GPU, no running
Ollama model and no live provider credentials.

## Decision

1. **UI: React 19 + TypeScript + Vite.** The SPA lives in `apps/web`, is built
   to static assets and served by FastAPI. It uses system/local fonts and no
   external analytics, CDNs or images. The UI has seven screens (Overview,
   Documents, Advisor, Scenario Lab, Privacy Inspector, Benchmark & Security,
   Audit Trail) plus login, renders server content as text, and uses a
   persistent synthetic-data/provider badge. Streamlit is not used.
2. **Extraction and OCR: PyMuPDF text plus Tesseract OCR.** MIME is detected
   from magic bytes. Text PDF pages are read with PyMuPDF; pages with fewer
   than 30 characters are rasterized at ~220 dpi and OCR'd with
   `pytesseract` (`eng+deu`). Image receipts are OCR'd. Tesseract is installed
   in the API and masking images. No local vision model is wired in; the
   specification's "local vision only for uncertain fields" remains open.
3. **Embeddings: deterministic hashing by default, optional local providers.**
   `HashingEmbedder` uses signed feature hashing of word unigrams/bigrams and
   character trigrams with keyed BLAKE2b (384 dims, L2-normalized, no network,
   no model download). `ollama` and `fastembed` are selectable through
   settings and fail rather than silently switching spaces; indexes must be
   rebuilt when the embedding space changes. No external embedding endpoint is
   accepted.
4. **Local LLM: optional and off by default.** `local_llm_provider=none` by
   default. If set to `ollama`, it may propose a category enum/confidence for
   otherwise unmatched transactions; invalid/low-confidence output becomes
   `uncategorized`. Local answers are deterministic code plus rule-based
   narrative; the product does not depend on an LLM to calculate or explain a
   number.
5. **Provider default: deterministic mock; DeepSeek is opt-in.** Tests and
   default deployments use `MockProvider` (fixed template, deterministic
   proposal from DTO bands, no network). `DeepSeekProvider` is an
   OpenAI-compatible adapter for the allowlisted host/path with a fixed system
   template and no tools. Live use requires three settings: provider
   `deepseek`, live enabled, and a non-empty key; otherwise the effective
   provider is the labelled mock. Local-only mode never calls either.
6. **Financial calculations are deterministic Python.** Integer minor units,
   `Decimal` FX conversion, versioned rules and local validation are used
   instead of model arithmetic. `statsmodels` ETS is optional and falls back
   to the transparent seasonal-naive/trailing-median baseline.

## Consequences

Positive:

* The default deployment has no model download, no embedding API key and no
  network dependency; tests are deterministic.
* Tesseract/PyMuPDF and the React build are self-contained in images.
* Model choice is operationally swappable without changing the ledger or
  validator; the provider label makes mock/replay status explicit.

Negative / accepted:

* Hashing embeddings are lexical: they do not capture synonyms/semantics, so
  retrieval quality is lower than a trained embedding model. The latest recorded
  mock/replay benchmark ran transaction retrieval; document retrieval was
  NOT_RUN. Recall/citation figures vary across runs; see `docs/benchmark.md`
  and `benchmarks/results/latest.json` — quality at the initial target is not
  established.
* Real local-model behaviour (Ollama embeddings/Qwen classification) and
  fastembed are **unverified** in this snapshot. Tesseract OCR quality and
  per-field accuracy (AC-02) are also not evaluated.
* PyMuPDF is AGPL-3.0 or commercial; this is a distribution consideration for
  the Apache-2.0 project and requires legal review before redistribution
  (see [../licensing.md](../licensing.md)).
* No local vision model and no live-provider evidence exist yet, so the
  corresponding parts of the specification remain partial.

## Alternatives considered

| Alternative | Why not chosen |
| --- | --- |
| Streamlit for the product UI | Spec allows it for prototypes; React gives control over the seven-screen workflow, CSP and local assets. |
| Cloud OCR/vision | Contradicts local-first; would create a new egress path for raw documents. |
| Cloud embeddings | Explicitly excluded; embeddings can reveal content and introduce a provider dependency. |
| Trained local embedding model as default | Download/runtime cost and hardware uncertainty; hashing works offline everywhere. Ollama/fastembed remain options. |
| Live provider by default | Cannot be tested in CI and would violate local-first/consent defaults. |
| LLM-computed financial answers | Contradicts "AI proposes, code verifies"; numeric correctness would be unverifiable. |
| Presidio NER as primary PII detector | Optional secondary layer only; regex+checksum deterministic detection is the baseline (`pvcfo/masking/detectors.py`). |

## Implementation files

- `apps/web/` (`src/screens/`, `src/api.ts`, `src/styles.css`, build config),
  `services/api/Dockerfile` (Node build stage)
- `pvcfo/api/app.py` (static UI hosting), `pvcfo/masking/extract.py`,
  `pvcfo/masking/detectors.py`, `pvcfo/masking/api.py`
- `pvcfo/rag/embeddings.py`, `pvcfo/rag/classify.py`
- `pvcfo/gateway/provider.py`, `pvcfo/config.py`
- `pvcfo/advisor/validator.py`, `pvcfo/engine/forecast.py`
- `tests/unit/test_rag_embeddings.py`, `test_classify_rules.py`,
  `test_extraction_pdf.py`, `test_extraction_ocr.py`,
  `test_gateway_provider.py`

## Verification

Default hashing behaviour, optional-provider failure modes, deterministic
classification rules, PDF/image extraction, mock provider schema validity and
live-provider fail-closed gating are unit-tested. Real Ollama, fastembed and
live DeepSeek runs are **NOT RUN**. Playwright specs now exist, but browser
E2E acceptance is NOT RUN (latest attempt failed) and no passing E2E evidence
exists.
Screenshots in `docs/screenshots/` were produced from the dev mock and are not
evidence.
