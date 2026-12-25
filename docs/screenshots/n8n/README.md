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

### Compact presentation versions (recommended for docs/presentations)

These are **presentation crops of the same real captures** — no node, label or
content was altered or generated. Overview compacts keep the real editor top bar
(workflow title, tabs, `Published` badge) and a tight crop of the workflow graph;
empty canvas below/beside the graph is removed by composition. Detail compacts
are tight crops of the existing 2560×1440 detail images. Full-size originals are
preserved unchanged.

| Compact image | Size | Built from | Use |
| --- | --- | --- | --- |
| [`workflow-a-ingestion-overview-compact.png`](workflow-a-ingestion-overview-compact.png) | 1920×541 | A overview | README, Wiki, DEV article, slides |
| [`workflow-a-ingestion-detail-compact.png`](workflow-a-ingestion-detail-compact.png) | 1920×375 | A detail | Slides/detail views |
| [`workflow-c-advice-overview-compact.png`](workflow-c-advice-overview-compact.png) | 1920×573 | C overview | README, Wiki, DEV article, slides |
| [`workflow-c-advice-detail-compact.png`](workflow-c-advice-detail-compact.png) | 1920×630 | C detail | Slides/detail views |

### Full-size originals (preserved)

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
* **Do not edit workflow logic for screenshots.** Overview originals are
  viewport captures at 1920×1080 CSS with device scale factor 2 (3840×2160 PNG);
  detail originals are lossless PNG crops of the same overview captures at
  2560×1440. Compact versions are presentation crops composed from those
  originals (top-bar strip + graph crop; empty canvas removed) and are labeled
  as compact in docs. No artificial upscaling, image-generation or UI edits were
  used; originals remain the source evidence.
* **Editable source:** workflow JSON exports (links above) are the source of
  truth; screenshots are UI evidence. Workflow-by-workflow docs:
  [docs/n8n-workflows.md](../../n8n-workflows.md) and the Wiki pages
  [n8n Workflows](https://github.com/SergeyGer/PrivateVault-CFO/wiki/n8n-Workflows),
  [Ingestion Workflow](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Ingestion-Workflow),
  [Advisory Workflow](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Advisory-Workflow).
* **Video use:** Workflow C overview/detail originals are used in the updated
  60-second video's 17–23 s scene (`docs/video/privatevault-cfo-60s-v2.mp4`),
  with the title overlay “Consent-Gated Workflow Orchestration” and
  “Local API · Explicit Consent · Auditable Decisions”.
* **Accuracy note:** Workflow C's consent gate is an orchestration control; a
  consent token is required for every hybrid request, whether via n8n or direct,
  and the gateway validates independently of n8n. Pre-egress denial makes no
  provider call and reserves no disclosure; a post-egress provider failure or
  invalid proposal can occur after the approved DTO was sent and budget
  reserved, with local fallback/rejection not undoing disclosure.
