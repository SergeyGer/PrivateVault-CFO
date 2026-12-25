# n8n workflow screenshots — real local editor captures

**Source:** the real self-hosted n8n editor (`127.0.0.1:5678`, n8n `3.7.4`,
loopback only) running the published workflows in the local `pvcfo` stack.
Captured 2026-12-25 from the actual workflows — no workflow logic, node names or
connections were changed for the screenshots. The n8n editor was **not**
published or exposed externally.

**Project version:** v1.0.0 (`pvcfo` runtime 1.0.0; workflow exports at
`v1.0.0`). The workflows shown are the sanitized exports in:

* [`workflows/n8n/pvcfo_workflow_a_ingestion.json`](../../../workflows/n8n/pvcfo_workflow_a_ingestion.json) — `PVC_Workflow_A_Ingestion`
* [`workflows/n8n/pvcfo_workflow_c_advice.json`](../../../workflows/n8n/pvcfo_workflow_c_advice.json) — `PVC_Workflow_C_Advice`

| Image | Resolution | Purpose |
| --- | --- | --- |
| [`workflow-a-ingestion-overview.png`](workflow-a-ingestion-overview.png) | 3840×2160 | Workflow A overview: Import Webhook → Normalize Input → Input Valid? → Submit Import → Init Poll State → Poll Wait → Poll Import → Poll OK? → Update Poll State → Terminal Or Exhausted? → Finalize Response → Respond Result, plus Respond Invalid / Submit Error / Poll Error branches and the bounded polling loop. |
| [`workflow-a-ingestion-detail.png`](workflow-a-ingestion-detail.png) | 2560×1440 | Workflow A detail crop: submit → bounded polling/terminal → response, plus error branches; full-resolution crop from the same overview capture. |
| [`workflow-c-advice-overview.png`](workflow-c-advice-overview.png) | 3840×2160 | Workflow C overview: Advice Webhook → Normalize Input → Input Valid? → Hybrid Consent Present? → (false) Respond Consent Required; (true) Preview Advice → Preview OK? → Build Run Request → Create Advice Run → Run OK? → Summarize Run → Respond Run Result, plus Preview/Run error branches. |
| [`workflow-c-advice-detail.png`](workflow-c-advice-detail.png) | 2560×1440 | Workflow C detail crop: consent gate, rejection/consent-required branch and preview/run error branches; full-resolution crop from the same overview capture. |

## Notes and constraints

* **Theme:** same n8n default theme for all four images; the Production
  Checklist/onboarding panels, dialogs, tooltips and notifications were closed
  before capture.
* **PII/secrets:** no API keys, tokens, passwords, personal data, private URLs
  or host addresses are visible. Only the workflow names, node names, generic
  n8n chrome, the generic "Personal" workspace breadcrumb and avatar initials
  (no account identifier) appear. The workflows use typed placeholders and
  service-side credentials; no execution payloads are shown.
* **Synthetic data:** the workflows operate on the synthetic corpus / synthetic
  demo only; no live-provider call or real bank statement is shown.
* **Actual architecture:** n8n calls only the local PrivateVault CFO API. The
  **Financial Privacy Gateway is a separate service, not an n8n node**; the
  consent gate in Workflow C prevents hybrid preview/run without consent, while
  the gateway independently enforces consent/policy before cloud egress.
* **Do not edit workflow logic for screenshots.** Overview images are
  viewport captures at 1920×1080 CSS with device scale factor 2 (3840×2160 PNG);
  detail images are lossless PNG crops of the same overview captures at
  2560×1440. No artificial upscaling or image-generation was used.
* **Editable source:** workflow JSON exports (links above) are the source of
  truth; screenshots are UI evidence. Workflow-by-workflow docs:
  [docs/n8n-workflows.md](../../n8n-workflows.md) and the Wiki pages
  [n8n Workflows](https://github.com/SergeyGer/PrivateVault-CFO/wiki/n8n-Workflows),
  [Ingestion Workflow](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Ingestion-Workflow),
  [Advisory Workflow](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Advisory-Workflow).
* **Video use:** Workflow C overview/detail are used in the updated 60-second
  video's 17–23 s scene (`docs/video/privatevault-cfo-60s-v2.mp4`), with the
  title overlay “Consent-Gated Workflow Orchestration” and
  “Local API · Explicit Consent · Auditable Decisions”.
