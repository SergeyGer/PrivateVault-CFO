What if an AI-powered personal CFO could analyse your financial data without exposing raw bank statements to a cloud LLM?

Most financial AI demos start with an upload. PrivateVault CFO v1.0.0 reverses that: an open-source, synthetic-data reference implementation for local-first personal finance.

The local data plane holds the React/FastAPI app, OCR and masking, PostgreSQL, Qdrant, local RAG, deterministic ledger, forecasting and scenario logic, plus optional CPU-only Ollama. Self-hosted n8n runs two workflows—statement ingestion with bounded polling, and advisory runs behind a consent gate—and calls only the local API. The consent token is required for every hybrid request, whether it comes via n8n or a direct caller; gateway validation runs independently of n8n.

For hybrid AI, the API's Privacy Compiler emits coarse typed features; a separate Financial Privacy Gateway requires explicit short-lived consent and enforces policy, disclosure budgets and risk before egress, with a hash-chained audit trail. Pre-egress denials make no provider call and reserve no disclosure. Once approved, budget is reserved before the call and the approved DTO may already have been sent, so a provider failure or invalid proposal falls back or rejects locally with disclosure already counted. OpenRouter uses a dedicated project key with request-level zero-data-retention (ZDR) settings; guardrail scope is owner-attested. There is no account-wide ZDR claim.

From the accepted rc.4 local baseline (not new v1.0.0 live calls):
• RAG-HARD-01: transaction Recall@10 1.000 and unanswerable detection 1.000 in the 235-query frozen set; false citations 0 on the unanswerable sets, with documented limits including three answerable `FX Transfer` extra-citation queries and one document miss. The gateway scene in the video shows a pre-egress denial, not a post-egress fallback.
• Local 3B model: 3/3 repeats; 191/360 proposals invalid, all rejected, none accepted.
• 12/12 acceptance checks and 5/5 mandatory gates passed.

It is a privacy/control demonstrator, not a certified product or an independently audited service.

Repo: https://github.com/SergeyGer/PrivateVault-CFO
Release: https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0
Updated 60-second video with real n8n scene: https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4

#AI #Privacy #Fintech #n8n #LocalFirst #OpenSource
