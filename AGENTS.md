# Project Rules: PrivateVault-CFO

## What this repository is
Local-first, privacy-preserving personal CFO reference implementation:
FastAPI + React 19/TypeScript, deterministic multi-currency ledger, OCR/masking,
local RAG (Qdrant + optional CPU Ollama), self-hosted n8n orchestration, a
separate Financial Privacy Gateway, and auditable consent-gated hybrid AI.
Synthetic-data, single-operator demonstrator — not a certified financial product,
not independently audited, no account-wide ZDR claim.

## Stack and paths
- **n8n:** orchestration only, loopback `127.0.0.1:5678`; exports under
  `workflows/n8n/` (`pvcfo_workflow_a_ingestion.json`,
  `pvcfo_workflow_c_advice.json`); calls only the local API; no cloud creds.
- **API/web:** `pvcfo/` (FastAPI, ledger/engine, privacy compiler, RAG, benchmark
  lab) and `apps/web/` (React + Vite).
- **Services:** `services/{api,masking-api,privacy-gateway,...}`; the Financial
  Privacy Gateway is a separate service/DB, **not** an n8n node.
- **Stores:** PostgreSQL ledger (`pvcfo`) + gateway DB (`pvcfo_gateway`);
  Qdrant masked chunks; `datasets/synthetic/corpus_v1` frozen synthetic corpus;
  `evidence/` immutable release evidence; `docs/` + `docs/wiki/` documentation.
- **n8n/Qdrant/Ollama:** loopback only; never expose the editor or internal
  services. Published external ports must go through a reviewed proxy/TLS/auth
  design; the default is loopback.

## Safety and hygiene
1. **Zero raw PII to cloud:** never send raw statements, IBANs/account numbers,
   names, merchants, token maps, embeddings or exact balances to a cloud model.
   Only the Privacy Compiler's allowlisted coarse DTO may cross the gateway.
   Consent token required for every hybrid request; pre-egress denial vs
   post-egress fallback semantics are documented in `docs/privacy-gateway.md`.
   Local-only is the default; hybrid requires explicit consent and configuration.
2. **Synthetic data only:** never commit real financial records, `.env`, raw
   statements, real API keys or private infrastructure values. Keep secrets in
   the private store; `.env` and `.git-token` are ignored. Report vulnerabilities
   privately via GitHub security advisories (see `SECURITY.md`).
3. **Generator safety:** `pvcfo.synthetic.generate` validates inputs/target
   safety and stages in a temp dir; existing corpora require explicit `--force`
   and verified manifest/composition/checksums before atomic replacement. Never
   bypass with direct deletion; do not change the frozen `corpus_v1` bytes or
   generator version without updating the contract. See `docs/synthetic-corpus.md`.
4. **Frozen contracts:** do not bump policy/DTO/schema/parser/taxonomy/corpus
   versions without updating their contracts and tests. App version lives in
   `pyproject.toml`, `pvcfo/__init__.py`, API/masking/gateway app metadata,
   `apps/web/package*.json`, `apps/web/index.html` and Docker `APP_VERSION`.
5. **Container limits:** new Compose services bind loopback (via port-relay) and
   define memory limits; never introduce a direct public bind or cloud key in
   the API/n8n.
6. **Tests:** privacy/masking changes need edge cases; monetary changes need
   integer-minor-unit tests; gateway/policy changes need negative controls
   (consent, schema, budget, destination, tamper); generator changes need
   failure/data-loss tests. Run `make test-unit`, `make test-security`,
   `make test-integration` and the relevant CI checks before a PR.
7. **Release discipline:** PR-only protected `main`; never move/rewrite tags,
   releases or historical evidence; tag/release only on explicit owner GO for a
   verified commit. No paid LLM/GPU/procurement without explicit approval.
