# Building a Privacy-First Personal CFO with n8n, Local RAG and a Financial Privacy Gateway

**Tags:** ai, privacy, fintech, n8n

*Editor's note / disclosure: This is a synthetic-data, open-source reference implementation and control demonstrator, not a certified financial product. It has not been independently audited. Its OpenRouter controls are scoped to a dedicated project key; no account-wide zero-data-retention (ZDR) claim is made. The RAG-HARD-01 and Arm E figures below come from the accepted rc.4 evidence baseline; they were not recomputed for v1.0.0 and come from local runs, not live-provider calls. The project claims neither absolute anonymity nor absolute security.*

## Why Financial AI Needs Privacy by Design

Personal-finance AI often starts by sending a statement and a question to a model. That is convenient, but it puts the hardest decisions—what leaves the local environment, for how long and for which purpose—behind an opaque path. Masking raw text still lets a provider receive more than the task requires.

PrivateVault CFO v1.0.0 is an open-source, synthetic-data reference implementation built on a different rule: AI proposes, code verifies, privacy policy enforces. Deterministic code owns ledger facts and arithmetic. Models may suggest typed proposals; they cannot write entries, execute payments or choose their destination.

## Architecture

The stack separates trust domains: a React 19/TypeScript/Vite UI served by FastAPI; local OCR/PII masking, PostgreSQL, Qdrant, local RAG and deterministic ledger/forecasting/scenario code; optional CPU-only Ollama; self-hosted n8n; a separate Financial Privacy Gateway; and an egress proxy with a hostname allowlist. n8n calls only the local API. The gateway alone uses the provider key and revalidates every request rather than trusting n8n.

![PrivateVault CFO system architecture and trust boundaries](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/system-architecture.png)

*Figure 1. System architecture and trust boundaries. Raw statements, identifiers and exact balances stay in the private environment; only typed coarse features cross the privacy boundary. Source: docs/architecture/system-architecture.png.*

## Document Ingestion & Reconciliation

Statements, receipts and CSV exports enter through the local API. OCR extracts text and monetary fields; low-confidence rows go to review; identifiers become deterministic tokens, with mappings in a separate encrypted vault. The ledger is authoritative, and Qdrant stores masked chunks that can be rebuilt from relational data.

Workflow A treats import as a job: normalise, validate, submit, poll and return a terminal result through clean error branches. In the synthetic acceptance suite, all accepted statements reconciled in original currency with zero duplicate postings. That is corpus evidence, not a claim about real statements.

## Orchestrating with n8n

The two workflows are generated from repository source and exported to `workflows/n8n/`. They use only Webhook, Set, If, HTTP Request, Wait and Respond to Webhook nodes. No Code, Execute Command, SSH or arbitrary external HTTP nodes are present. The only outbound target is the local API, and n8n holds no cloud provider credential.

Workflow A: `Import Webhook → Normalize Input → Input Valid? → Submit Import → Submit OK? → Init Poll State → Poll Wait → Poll Import → Poll OK? → Update Poll State → Terminal Or Exhausted? → Finalize Response → Respond Result`, with invalid, submit-error and poll-error branches. Polling stops on terminal status or after 30 attempts.

Workflow C: `Advice Webhook → Normalize Input → Input Valid? → Hybrid Consent Present?`. Without a consent token, `Respond Consent Required` runs and hybrid processing is skipped. With one, the workflow previews, validates the preview, builds and creates the advice run, summarises it and responds. It never mints consent. Payload persistence is disabled, so statement content is not retained in n8n execution history.

![n8n PVC_Workflow_A_Ingestion detail](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-a-ingestion-detail.png)

*Figure 2. PVC_Workflow_A_Ingestion in the local n8n editor. Source: docs/screenshots/n8n/workflow-a-ingestion-detail.png.*

![n8n PVC_Workflow_C_Advice detail](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-c-advice-detail.png)

*Figure 3. PVC_Workflow_C_Advice. The consent branch returns before preview when no token is present. Source: docs/screenshots/n8n/workflow-c-advice-detail.png.*

## Financial Privacy Gateway

The gateway is a separate service with its own database and no ledger, upload or token-vault access. Its fail-closed pre-send pipeline checks JSON, DTO schema, forbidden fields, signed consent, the gateway consent record, purpose, expiry, allowlisted provider/model and destination, payload limits, disclosure-budget reservation and pre-budget disclosure risk. Denials return before egress. By default, a 24-hour capture stores the exact outbound body and redacted headers; a hash-chained audit records decisions and provider metadata. OpenRouter egress goes through the allowlist proxy; the two-model allowlist resolves to approved Azure routes with fallback disabled.

## Hybrid AI Without Unrestricted Data Exposure

Hybrid is opt-in. Local-only is the default, and explicit preview plus short-lived consent are bound to the DTO, snapshot and policy digests. The API's Privacy Compiler builds a versioned allowlist of coarse features—liquidity-runway bands, goal-share bands, risk profile, bounded scenario IDs—without free text, names, account numbers, merchants, token maps, embeddings or exact balances.

Responses are untrusted proposals: the gateway checks schema, then the API checks IDs and constraints and recalculates target amounts locally. Invalid proposals are rejected. OpenRouter uses a dedicated project key injected only into the gateway. Request-level ZDR, data-collection settings, allowlists and key match are API/gateway-verified; guardrail scope, Safety Retention, logging, inheritance and key exclusivity are owner-attested. There is no Management Key and no account-wide ZDR claim.

![Hybrid AI data flow with consent-gated Financial Privacy Gateway](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/hybrid-ai-data-flow.png)

*Figure 4. Consent-gated hybrid data flow. The Privacy Compiler builds a typed DTO; the gateway checks consent, policy, budget and risk before provider egress; the local validator recalculates results. Source: docs/architecture/hybrid-ai-data-flow.png.*

## Measuring Privacy & Utility

RAG-HARD-01 evaluated a frozen 235-query set (177 answerable, 58 unanswerable) plus a separate 58-question unanswerable set. On the BGE-M3 local path: transaction Recall@10 1.000000, document Recall@10 0.994350, transaction precision 0.988701, document precision 0.985876, unanswerable detection 1.000000 (both sets), false abstention 0, false citations 0, cross-profile violations 0, financial oracle 1.000000 (120/120). MiniLM and hashing made identical final decisions.

Arm E ran a local 3B model on CPU only, with no GPU, cloud fallback or external calls. Three full repeats, each with 120 E and 120 F tasks, produced pooled utility 0.867361 (95% CI 0.854167–0.879861) and raw validity 0.469444. 191 of 360 proposals were invalid; all were rejected and none accepted. End-to-end p50/p95 was 50.99/109.38 s at 2.4332 pooled tokens/s. The selected model is 3B; the 7B post-selection pilot attempted 12 dev tasks, completed 9, had 3 parse errors, 0 timeouts, utility 0.666667 and validity 0.416667.

Acceptance: 12/12 criteria and 5/5 mandatory gates passed.

## What the Experiments Revealed

First, the deterministic citation gate dominated the final citation set: three embedding providers made the same decisions. That supports the gate's grounding and abstention behavior on this corpus, not a claim that retrieval is solved. Documented limits remain: authoring bias, one German document miss and three `FX Transfer` queries with extra citations.

Second, the local LLM needed containment. A 3B model produced invalid proposals more than half the time, but all 191 were rejected. Utility stayed at 0.867 while validity was 0.469 because proposal feasibility is one of four equal-weight components; deterministic intent, numeric and evidence components scored 1.0. On this synthetic rubric, the local model did not beat the deterministic Arm F baseline (utility 1.0; paired incremental value −0.132639). That is a validation success and a model-quality warning.

Third, 7B was not better. The reference pilot completed fewer tasks and scored lower utility than the selected 3B on dev. CPU-only inference was slow, with held-out e2e p95 above 100 seconds.

## Limitations & Future Work

This is not certified, regulator-approved or independently audited. It is a single-user, externally read-only demonstrator claiming neither formal anonymity/differential privacy nor absolute confidentiality. Host, Docker daemon and local administrators are trusted. Raw records, logs and audit metadata have manual rather than automated retention; token and capture TTLs reduce, but do not eliminate, local retention obligations.

The OpenRouter guarantee is key-scoped and partly owner-attested; no account-wide ZDR or independent audit. The key-scoped API cannot prove absence of external use. Historical live-provider work in rc.2/rc.3 recorded USD 4.15282928 of a USD 5.00 cap and left a USD 0.01252510 residual unresolved. v1.0.0 added no live-provider calls and no paid inference, GPU rental or procurement; RAG and Arm E are accepted rc.4 local baselines.

Security evidence includes ST-01–ST-16 16/16, egress 107/107, redirect 16/16, netns 8/8, and a secret scan with 190 findings and 0 real/suspected secrets. Final CodeQL had 8 open alerts, all synthetic/test or an immutable rc.3 historical video helper, none on release runtime code. The project's nftables template was not applied, no host firewall change was made, and pre-existing UFW allowed SSH 22 only; app, demo, LLM, n8n and UI were loopback. Future work tracks alert cleanup, retention and network hardening. The default stays local-only.

## Explore the Project

Stable v1.0.0 is public. Start with the code and evidence:

* [Updated 60-second demo video with real n8n scene](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4)
* [GitHub repository](https://github.com/SergeyGer/PrivateVault-CFO)
* [v1.0.0 release](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0)
* [Project wiki](https://github.com/SergeyGer/PrivateVault-CFO/wiki)
* [Architecture](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md)
* [RAG-HARD-01 evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.4/rag-hard/report.md)
* [Arm E evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.4/arm-e/README.md)
* [Acceptance matrix](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
* [Security triage](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.0.md)
* [Known limitations](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md)
