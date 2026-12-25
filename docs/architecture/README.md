# Architecture visualization

This folder contains the final v1.0.0 architecture materials:

| Asset | Description |
| --- | --- |
| [`end-to-end-architecture.svg`](end-to-end-architecture.svg) / [`end-to-end-architecture.png`](end-to-end-architecture.png) | End-to-end architecture and trust-boundary diagram (2500×1460): local data plane, typed-DTO external reasoning plane, egress boundary, provider cloud, local orchestration/local LLM, isolated public demo; source SVG + PNG. |
| [`n8n-workflow-a-ingestion.png`](n8n-workflow-a-ingestion.png) | Real n8n editor screenshot of **PVC_Workflow_A_Ingestion** (published workflow; webhook → normalize → submit/poll → respond). |
| [`n8n-workflow-c-advice.png`](n8n-workflow-c-advice.png) | Real n8n editor screenshot of **PVC_Workflow_C_Advice** (published workflow; hybrid consent gate → preview/run → summarize → respond). |

## Capture / provenance notes

* **n8n screenshots (2026-12-25, 1600×1000):** captured from the real local n8n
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
