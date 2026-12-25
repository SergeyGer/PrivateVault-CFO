# Building a Privacy-First Personal CFO with n8n, Local RAG and a Financial Privacy Gateway

**Tags:** ai, privacy, fintech, n8n

*Editor's note: This is a synthetic-data, open-source reference implementation and control demonstrator — not a certified financial product or independently audited service. OpenRouter controls are scoped to a dedicated project key; no account-wide ZDR claim is made. RAG-HARD-01 and Arm E figures are the accepted rc.4 local baseline, not new v1.0.0 live calls. No absolute anonymity or security claim is made.*

## Why Financial AI Needs Privacy by Design

Personal-finance AI often starts by sending a statement and question to a model, leaving the hardest decisions—what leaves the local environment, for how long and for what purpose—behind an opaque path. Masking raw text still sends more than the task requires.

PrivateVault CFO v1.0.0 is an open-source, synthetic-data reference implementation built on a different rule: AI proposes, code verifies, privacy policy enforces. Deterministic code owns ledger facts and arithmetic. Models may suggest typed proposals; they cannot write entries, execute payments or choose their destination.

## Architecture

The stack separates trust domains: a React 19/TypeScript/Vite UI served by FastAPI; local OCR/PII masking, PostgreSQL, Qdrant, local RAG and deterministic ledger/forecasting/scenario code; self-hosted n8n; a separate Financial Privacy Gateway; and an egress allowlist proxy. n8n calls only the local API. The gateway alone uses the provider key and revalidates every request independently of n8n. A signed consent token is required for hybrid requests, whether they arrive through n8n or directly.

![PrivateVault CFO system architecture and trust boundaries](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/system-architecture.png)

*Figure 1. System architecture and trust boundaries. Raw statements, identifiers and exact balances stay in the private environment; only typed coarse features cross the privacy boundary. Source: docs/architecture/system-architecture.png.*

## Document Ingestion & Reconciliation

Statements, receipts and CSV exports enter through the local API. OCR extracts text and monetary fields; low-confidence rows go to review; identifiers become deterministic tokens, with mappings in an encrypted vault. The ledger is authoritative, and Qdrant stores masked chunks rebuilt from relational data.

Workflow A treats import as a job: normalise, validate, submit, poll and return a terminal result through clean error branches. In the synthetic acceptance suite, accepted statements reconciled in original currency with no duplicate postings; that is corpus evidence, not a claim about real statements.

## Orchestrating with n8n

The workflows are generated from repository source and exported to `workflows/n8n/`. They use only Webhook, Set, If, HTTP Request, Wait and Respond nodes; no Code, SSH or external hosts. The only outbound target is the local API, and n8n holds no cloud provider credential.

Workflow A validates and normalises input, submits the import, polls every two seconds up to 30 attempts and returns a terminal status; invalid-input, submit-error and poll-error branches are explicit.

Workflow C validates input and checks `Hybrid Consent Present?`. Without a token, `Respond Consent Required` runs and hybrid processing is skipped. With one, the workflow previews, creates the advice run, summarises it and responds; it never mints consent. That gate is orchestration, not the only control: for any hybrid request, n8n or direct, the gateway independently requires and validates a consent token. Payload persistence is off, so statement content is not retained in n8n history.

![n8n PVC_Workflow_A_Ingestion overview](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-a-ingestion-overview-compact.png)

*Figure 2. PVC_Workflow_A_Ingestion in the local n8n editor (compact presentation crop; full-size original in `docs/screenshots/n8n/`). Source: docs/screenshots/n8n/workflow-a-ingestion-overview-compact.png.*

![n8n PVC_Workflow_C_Advice overview](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/screenshots/n8n/workflow-c-advice-overview-compact.png)

*Figure 3. PVC_Workflow_C_Advice, including the `Hybrid Consent Present?` gate and `Respond Consent Required` branch. Compact presentation crop; full-size original in `docs/screenshots/n8n/`. Source: docs/screenshots/n8n/workflow-c-advice-overview-compact.png.*

## Financial Privacy Gateway

The gateway is a separate service with its own database and no ledger, upload or token-vault access. Its pre-egress pipeline checks JSON, DTO schema, forbidden fields, signed consent, purpose, expiry, allowlisted provider/model and destination, payload limits, disclosure-budget reservation and pre-budget risk. **A policy, consent, schema or risk denial before egress returns without a provider call; no DTO is sent and no disclosure budget is reserved.**

Once approved, the gateway reserves disclosure budget atomically before calling the provider, and the approved DTO may then already have left the private environment. A provider timeout, transport error or rate limit produces `DEGRADED_LOCAL`; a malformed, schema-invalid or semantically invalid proposal produces `REJECTED_RESPONSE`. In those **post-egress** cases the API falls back to local reasoning or rejects/recalculates locally, but disclosure may already have occurred and remains reserved and audited. Local fallback is not a claim that nothing was disclosed. A hash-chained audit records decisions and provider metadata; capture stores the outbound body and redacted headers.

## Hybrid AI Without Unrestricted Data Exposure

Hybrid is opt-in. Local-only is the default, and explicit preview plus short-lived consent are bound to the DTO, snapshot and policy digests. A consent token is required for every hybrid request, and the gateway validates consent and policy regardless of whether n8n invoked the API. The API's Privacy Compiler builds a versioned allowlist of coarse features—liquidity-runway bands, goal-share bands, risk profile, bounded scenario IDs—without free text, names, account numbers, merchants, token maps, embeddings or exact balances.

Responses are untrusted proposals: the gateway checks schema, then the API checks IDs and constraints and recalculates target amounts locally. Invalid proposals never become truth. OpenRouter uses a dedicated project key injected only into the gateway. ZDR request settings, data-collection, allowlists and key match are API/gateway-verified; guardrail scope, Safety Retention, logging, inheritance and key exclusivity are owner-attested. No Management Key was used and no account-wide ZDR claim is made.

![Hybrid AI data flow with consent-gated Financial Privacy Gateway](https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/architecture/hybrid-ai-data-flow.png)

*Figure 4. Consent-gated hybrid data flow. Pre-egress denial makes no provider call and reserves no disclosure; post-egress provider failure or invalid proposal falls back or rejects locally, with the approved DTO possibly already sent and budget already reserved. Source: docs/architecture/hybrid-ai-data-flow.png.*

## Measuring Privacy & Utility

RAG-HARD-01 evaluated a frozen 235-query set (177 answerable, 58 unanswerable) plus a separate 58-question unanswerable set. On the BGE-M3 local path: transaction Recall@10 1.000000, document Recall@10 0.994350, transaction precision 0.988701, document precision 0.985876, unanswerable detection 1.000000 (both sets), false abstention 0, cross-profile violations 0, financial oracle 1.000000 (120/120). **False citations were 0 on the unanswerable sets**: none of those queries received an unsupported citation. Three answerable `FX Transfer` queries returned extra citations (per-query precision 0.333), and one document miss remains.

Arm E ran a local 3B model on CPU only, with no GPU or external calls. Three full repeats produced pooled utility 0.867361 (95% CI 0.854167–0.879861) and raw validity 0.469444. All 191 invalid proposals were rejected and none accepted. The 7B post-selection pilot completed fewer tasks at lower utility than the selected 3B. Release evidence records 12/12 acceptance criteria and 5/5 mandatory gates; details and limits are linked below.

## What the Experiments Revealed

First, the deterministic citation gate dominated the final citation set: three embedding providers made the same decisions. That supports the gate's grounding and abstention behavior on this corpus, not a claim that retrieval is solved. Documented limits remain: authoring bias, one document miss and three `FX Transfer` queries with extra citations; the `false citations = 0` result applies to unanswerable queries, not a claim of zero extra citations across all answerable queries.

Second, the local LLM needed containment: all 191 invalid proposals were rejected and none accepted, and the local model did not beat deterministic Arm F (utility 1.0; paired incremental value −0.132639). That is a validation success and a model-quality warning.

Third, 7B was not better: fewer completed dev tasks and lower utility than the selected 3B, with CPU-only held-out end-to-end p95 above 100 seconds.

## Limitations & Future Work

Not certified, regulator-approved or independently audited. It is a single-user, externally read-only demonstrator claiming neither formal anonymity/differential privacy nor absolute confidentiality; hosts, Docker daemon and local administrators are trusted. Raw records, logs and audit metadata use manual retention; token and capture TTLs reduce, but do not eliminate, local retention obligations.

OpenRouter's guarantee is key-scoped and partly owner-attested; no account-wide ZDR or independent audit, and the key-scoped API cannot prove absence of external use. Historical rc.2/rc.3 work stayed within its budget cap; a small usage residual is documented as unresolved. v1.0.0 added no live calls, paid inference, GPU rental or procurement; RAG and Arm E are accepted rc.4 local baselines.

Security evidence — controls, egress/redirect/netns tests, secret scan and CodeQL triage (8 open, synthetic/test or rc.3 historical, none runtime) — is recorded with the known limitations. No host firewall change was made (nftables template not applied; UFW allowed SSH 22 only), and app, demo, LLM, n8n and UI were loopback.

## Explore the Project

Stable v1.0.0 is public. Start with the code and evidence:

* [Updated 60-second demo video with real n8n scene](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4)
* [GitHub repository](https://github.com/SergeyGer/PrivateVault-CFO)
* [v1.0.0 release](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0)
* [Project wiki](https://github.com/SergeyGer/PrivateVault-CFO/wiki)
* [Architecture](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md)
* [RAG-HARD-01 evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.4/rag-hard/report.md)
* [Arm E evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.4/arm-e/README.md)
* [OpenRouter usage/residual evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.4/security/openrouter_usage_residual.json)
* [Acceptance matrix](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
* [Security triage](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.0.md)
* [Known limitations](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/known-limitations.md)
