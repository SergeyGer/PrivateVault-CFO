# Architecture visualization

This folder contains the final v1.0.0 and post-release promotion architecture
materials:

| Asset | Description |
| --- | --- |
| [`system-architecture.svg`](system-architecture.svg) / [`system-architecture.png`](system-architecture.png) | **Full system architecture** (3000×1600): React UI pages, n8n workflows A/C, local API, OCR/ingestion/reconciliation, ledger/PostgreSQL, deterministic forecasting/scenario engine, local RAG/Qdrant, Ollama, Privacy Compiler/typed contracts/risk, local validator/audit, Financial Privacy Gateway (consent, disclosure budget, policy/schema, gateway DB, egress proxy, response validation), OpenRouter/Azure key-scoped ZDR; trust boundaries and data-crossing rules, including pre-egress denial vs post-egress fallback and consent-token/gateway-independence wording. |
| [`hybrid-ai-data-flow.svg`](hybrid-ai-data-flow.svg) / [`hybrid-ai-data-flow.png`](hybrid-ai-data-flow.png) | **Hybrid AI data flow** (2600×1800): numbered steps 1–10 from user question to audit, with the typed-DTO trust boundary, **separate pre-egress refusal (no provider call/no DTO/no budget reserved) and post-egress failure/invalid-proposal branch (approved DTO may already be sent; budget reserved; local fallback/rejection)**, untrusted-response validation and implementation notes (consent token for every hybrid request; gateway independent of n8n). |
| [`../screenshots/n8n/`](../screenshots/n8n/) | Four real n8n editor captures (Workflow A/C overview + detail), compact presentation crops, and source/caveats. |

Earlier end-to-end overview (kept for continuity):

| Asset | Description |
| --- | --- |
| [`end-to-end-architecture.svg`](end-to-end-architecture.svg) / [`end-to-end-architecture.png`](end-to-end-architecture.png) | Earlier end-to-end overview (2500×1460): local data plane, typed-DTO external reasoning, egress boundary, provider cloud, local orchestration/local LLM, isolated public demo. Superseded for promotion by `system-architecture` and `hybrid-ai-data-flow`; retained for continuity. |
| [`n8n-workflow-a-ingestion.png`](n8n-workflow-a-ingestion.png), [`n8n-workflow-c-advice.png`](n8n-workflow-c-advice.png) | Earlier 1600×1000 local n8n editor views; superseded for promotion by the 4K captures under `docs/screenshots/n8n/` (same real workflows). |

## Capture / provenance notes

* **n8n screenshots (2026-12-25):** the 4K/detail captures and compact presentation
  crops are described in [`../screenshots/n8n/README.md`](../screenshots/n8n/README.md);
  the earlier 1600×1000 views were captured from the real local n8n
  instance (`127.0.0.1:5678`, n8n `3.7.4`, loopback only) using the owner login
  and the actual published workflows `PVC_Workflow_A_Ingestion` and
  `PVC_Workflow_C_Advice`. No n8n editor port was exposed externally; no
  credential, execution payload or secret is visible in the screenshots. The
  workflow exports remain the source of truth in `workflows/n8n/`; these images
  are UI evidence, not workflow artifacts.
* **Architecture diagram:** authored for v1.0.0 from `docs/architecture.md`,
  the Compose topology, trust boundaries and the actual gateway/egress
  configuration. Source is the SVG (editable; text vector); PNG is a 1× render
  of the SVG. It contains no secrets, host names or account identifiers.
* **Trust boundaries:** B1 local loopback data plane; B2 typed-DTO-only external
  reasoning plane; B2b egress allowlist; B3 provider cloud (untrusted response);
  B4 isolated synthetic public demo; B5 local orchestration/local LLM.
* **OpenRouter note:** request configuration is API/gateway-verified; guardrail
  scope, Safety Retention/logging, inheritance and key exclusivity are
  owner-attested (no Management Key); no account-wide ZDR or absolute-
  confidentiality claim. See `docs/openrouter-zdr-owner-actions.md` and
  `docs/security-final-review.md`.

These images are also linked from the README, `docs/architecture.md` and the
Wiki.
