# Promotion & media materials (post-v1.0.0, documentation/media PR)

**Nothing in this folder has been published externally.** These are English
drafts and assets for the owner's review and publication. The stable `v1.0.0`
tag/release and all historical evidence are unchanged by this documentation
PR.

| Area | Materials |
| --- | --- |
| Architecture | `docs/architecture/system-architecture.{svg,png}`, `hybrid-ai-data-flow.{svg,png}`, `end-to-end-architecture.*`, notes in `docs/architecture/README.md` |
| n8n screenshots | `docs/screenshots/n8n/` (Workflow A/C overview + detail; real local n8n) |
| Updated video | `docs/video/privatevault-cfo-60s-v2.mp4` + SRT/VTT/poster + storyboard/script/verification in `docs/promotion/video/` |
| DEV article | `docs/promotion/dev/privatevault-cfo-article.md`, `article-cover.png`, `publication-notes.md` |
| LinkedIn | `docs/promotion/linkedin/linkedin-post-video.md` (primary), `linkedin-post-architecture.md`, `linkedin-architecture.png`, `publication-notes.md` |
| Verification | `evidence/post-v1.0.0/promotion/` (video playback/captions/hashes, public-material security scan) |

**Security/public-material constraints:** synthetic data only; no secrets,
tokens, credentials, private addresses, account/workspace identifiers or real
financial data; no ephemeral Quick Tunnel URLs as permanent links; no
account-wide ZDR, independent-audit, absolute-confidentiality or certification
claims; mock/replay results not presented as live inference; no external
publication or new paid calls/GPU/procurement. Budget **$0**.

**Owner actions before publication:** review/approve the updated video, article,
cover, diagrams/screenshots and LinkedIn posts; upload the updated video to the
chosen platform; publish the DEV article and LinkedIn posts; verify all raw
GitHub links return HTTP 200 from `main` after merge. Do not publish the
ephemeral review page or old quick-tunnel URLs as permanent links.
