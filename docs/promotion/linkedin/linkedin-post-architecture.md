Privacy in financial AI is an architecture problem, not a prompt instruction.

Most assistants treat data minimisation as a filter in front of a model. PrivateVault CFO v1.0.0 separates the system that computes from the system that may disclose. It is an open-source, synthetic-data reference implementation—not a certified product or an independently audited service.

The local data plane holds the React 19/TypeScript UI, FastAPI, OCR and masking, PostgreSQL, Qdrant, local RAG, and deterministic forecasting/scenario logic. An optional local Ollama model runs on CPU. The vector index is disposable; the ledger is authoritative.

Two self-hosted n8n workflows orchestrate without cloud credentials. Workflow A validates and submits a statement, polls the local API and returns a terminal status. Workflow C enforces a consent gate: a hybrid request without a consent token gets CONSENT_REQUIRED, with no hybrid processing. With a token, it previews, builds a run request, creates the advice run, summarises it and responds. n8n calls only the local API. The consent token is required for every hybrid request, n8n or direct; the gateway's validation runs independently of n8n, so the workflow gate is an additional control, not the only one.

Hybrid AI crosses two more boundaries. The API's Privacy Compiler emits allowlisted coarse bands and enums. A separate Financial Privacy Gateway, with its own database and no ledger or token-vault access, rechecks schema, policy, signed consent, destination, disclosure budget and risk before egress, and keeps hash-chained audit records. The gateway is the only process with the provider key. Pre-egress denials make no provider call and reserve no disclosure. Once approved, budget is reserved before the call and the approved DTO may already have been sent; a provider failure or invalid proposal therefore falls back or rejects locally, with disclosure already counted and not undone. Returned proposals are validated and recalculated locally.

Evidence from the accepted rc.4 local baseline (not new v1.0.0 live calls):
- RAG-HARD-01: unanswerable detection 1.000 in the 235-query frozen set; false citations 0 on the unanswerable sets, with three answerable `FX Transfer` extra-citation queries and one document miss documented.
- Local 3B model: 3/3 repeats; 191/360 proposals invalid, all rejected, none accepted.
- 12/12 acceptance checks and 5/5 mandatory gates passed.

OpenRouter is disabled by default. When enabled, it uses a dedicated project key and approved Azure routes. Request-level ZDR settings are API/gateway-verified; guardrail scope, logging, retention and key exclusivity are owner-attested. No Management Key was used, and there is no account-wide ZDR claim.

Code and release: https://github.com/SergeyGer/PrivateVault-CFO https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0
Architecture and evidence: https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md

#AI #PrivacyByDesign #Fintech #n8n #LocalRAG #OpenSource
