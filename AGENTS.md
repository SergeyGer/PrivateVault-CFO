# Project Rules: PrivateVault-CFO

## Architecture Overview
- **Goal:** Personal banking CFO with deterministic PII Data Masking, RAG over bank statements, and hybrid Cloud-to-Edge LLM routing.
- **Stack:**
  - `n8n` (orchestration, bound to `127.0.0.1:5678`, workflows exported to `./workflows/`).
  - `qdrant` (vector storage for masked financial chunks, bound to `127.0.0.1:6333`).
  - `services/masking-api` (Python 3.12 + FastAPI service for PDF extraction, regex/NER PII masking, and deterministic token replacement).

## Development & Safety Guardrails
1. **Zero Raw PII Leakage:** Never send unmasked IBANs, account numbers, full names, or card numbers to external cloud LLMs. All documents must pass through `masking-api` before embedding or cloud inference.
2. **Git Hygiene:** Never commit `.env`, raw PDFs in `data/raw_statements/`, or real API keys. Always keep `.env.example` updated when adding variables.
3. **Container Limits:** Every new service added to `docker-compose.yml` must bind only to `127.0.0.1` and define `deploy.resources.limits.memory`.
4. **Testing:** Write `pytest` unit tests in `tests/` covering PII masking edge cases (IBAN, SWIFT, multi-currency amounts, dates) before marking tasks complete.
