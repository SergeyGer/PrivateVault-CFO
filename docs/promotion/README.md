# Promotion & media materials (post-v1.0.0, documentation/media PR)

**Nothing in this folder has been published externally.** These are English
drafts and assets for the owner's review and publication. The stable `v1.0.0`
tag/release and all historical evidence are unchanged by this documentation
PR.

| Area | Materials |
| --- | --- |
| Architecture | `docs/architecture/system-architecture.{svg,png}`, `hybrid-ai-data-flow.{svg,png}` (pre-egress denial vs post-egress fallback), `end-to-end-architecture.*`, notes in `docs/architecture/README.md` |
| n8n screenshots | `docs/screenshots/n8n/` — full-size originals + compact presentation crops (A/C overview + detail; real local n8n) |
| Updated video | `docs/video/privatevault-cfo-60s-v2.mp4` + SRT/VTT/poster + optional 1280×720 YouTube thumbnail + storyboard/script/verification in `docs/promotion/video/` |
| DEV article | `docs/promotion/dev/privatevault-cfo-article.md`, `article-cover.png`, `publication-notes.md` |
| LinkedIn | `linkedin-post-video-short.md` (new compact first-person, 176 words), `linkedin-post-video.md` (long), `linkedin-post-architecture.md`, `linkedin-architecture.png` (mobile-first 4:5) + `linkedin-architecture-wide.png`, `publication-notes.md` |
| Verification | `evidence/post-v1.0.0/promotion/` (video playback/captions/hashes, public-material security scan) + `.../promotion/refinement/` (mobile-readability renders, thumbnail previews, refinement PR checks) |

**Accuracy refinements (post-v1.0.0, refinement PR):** public materials distinguish pre-egress denial (no provider call, no DTO, no budget reserved) from post-egress provider failure/invalid proposal (approved DTO may already be sent; budget reserved; local fallback/rejection does not undo disclosure). A consent token is required for every hybrid request and gateway validation is independent of n8n. RAG `false citations = 0` is qualified to the unanswerable sets, with answerable extra citations and one document miss preserved. The DEV article was editorially revised (1,450 words; detailed operational/financial metadata replaced with accuracy notes and evidence links). Compact n8n crops, the mobile-first LinkedIn graphic and the YouTube thumbnail are presentation assets; original screenshots and videos are unchanged. Nothing was published externally.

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
