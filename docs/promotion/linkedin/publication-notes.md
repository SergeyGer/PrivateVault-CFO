# Publication notes — LinkedIn

**Status: not published; owner review required.** Drafts for PrivateVault CFO v1.0.0. No external publication, scheduling or paid promotion was performed.

## Formats and recommended order

**Option A — video-first (recommended).** Upload the **updated 60-second video with real n8n scene** (`docs/video/privatevault-cfo-60s-v2.mp4`) natively. Two copy options:

* **A-compact (new, recommended first post for mobile/recruiter feed):** `docs/promotion/linkedin/linkedin-post-video-short.md` — **176 words**, first person, written for Technical Product Managers, AI Platform Product Owners, AI Architects and technical recruiters; uses the owner's exact hook and keeps one concise pre/post-egress accuracy line.
* **A-long:** `docs/promotion/linkedin/linkedin-post-video.md` — **324 words**, fuller architecture/evidence framing. Use one version per post; do not post both on the same day.

v2 is 60.000 s, 1920×1080, H.264/AAC, 30 fps, with embedded English captions, SRT/VTT, poster and a separate **1280×720 YouTube thumbnail** (`docs/video/privatevault-cfo-youtube-thumbnail.png`; prepared, not uploaded). The accepted v1.0.0 visual-baseline video (`docs/video/privatevault-cfo-60s.mp4`) remains the durable fallback if v2 is not approved. Repository links resolve from `main`; verify HTTP 200 before publishing.

**Option B — architecture-first.** Use `docs/promotion/linkedin/linkedin-post-architecture.md` (**421 words**) with `docs/promotion/linkedin/linkedin-architecture.png` — now **1080×1350 (4:5), mobile-first**, editable `linkedin-architecture.svg`. The earlier landscape version is preserved as `linkedin-architecture-wide.png` (1600×900) / `linkedin-architecture-wide.svg` for desktop or carousel use. `docs/architecture/system-architecture.png` (3000×1600) remains the detailed alternative.

**Suggested order:** A first, then B **4–7 days later** after comments. Do not publish both on the same day.

**Suggested time:** mid-morning, Tuesday–Thursday, in the audience's timezone, while the owner can monitor comments for the first hour. This is a suggestion, not a performance claim.

## Mobile readability check (Option B visual)

* The earlier 1600×900 landscape graphic was tested at **390 px** display width: four-column body text and footnotes were **not reliably legible** (readability failure). It is retained only as the desktop/wide alternative.
* The new primary `linkedin-architecture.png` is **1080×1350 (4:5)** with three stacked layers, 30 px body type, 40 px layer titles, a dedicated pre/post-egress band and short lines. It was downscaled to **390 px** and **360 px** and reviewed: the layer titles, body lines and pre/post-egress labels remain legible; the fine-print footer is supplementary and its substance is summarized in the post copy. Test renders: `evidence/post-v1.0.0/promotion/refinement/linkedin-architecture-mobile-{390,360}px.png` (plus `...-wide-390px-before.png` for the before state).
* Do not rely on the image for essential claims; keep the accuracy lines in the post text as written.

## Video labeling and assets

* **Required label for v2:** **"updated 60-second video with real n8n scene"**. Use only with v2; never describe the v1.0.0 baseline as updated or as containing the real n8n scene.
* The accepted v1.0.0 baseline was not re-recorded with that scene.
* v2 is final and playable (60.000 s); owner must review/approve before publication. The n8n scene shows only the generic "Personal" workspace breadcrumb and avatar initials (no account identifiers, keys or PII; reviewed).
* The video's gateway scene depicts a **pre-egress denial** (forbidden field blocked before any provider call). It does **not** claim all fallbacks avoid disclosure; post-egress fallback is covered in the architecture graphic, the DEV article and the post copy.
* **YouTube thumbnail:** `docs/video/privatevault-cfo-youtube-thumbnail.png` (1280×720; editable SVG alongside), with the app view, "PrivateVault CFO", "Privacy-first financial AI", and a pre/post-egress accuracy strip. Owner may use it if uploading to YouTube; no YouTube upload, paid promotion, ephemeral tunnel or review-page URL is proposed.
* **Optional first comment:** link the compact 60-second video/blob, repo and architecture notes. Do not use ephemeral Cloudflare Quick Tunnel URLs or review-page links.

## Captions, alt text and accessibility

### Option A — video-first

* **Hooks:** A-compact and A-long both open with the owner's supplied hook: **"What if an AI-powered personal CFO could analyse your financial data without exposing raw bank statements to a cloud LLM?"** Owner to approve before publishing.
* **A-compact copy:** `linkedin-post-video-short.md` — **176 words**, first person ("I built…"), six hashtags, one repo link. Check that the first-person framing and "I built" wording match the owner's voice before posting.
* **A-long copy:** `linkedin-post-video.md` — **324 words**, six hashtags. It includes the pre/post-egress distinction and the RAG false-citation scope.
* **Video captions:** embedded English `mov_text` plus matching `.srt` and `.vtt`, and a poster; confirm after any export. Do not rely on auto-captions alone.
* **Muted playback:** check that the hook, labels and key results are legible without audio.
* **V2 description / alt text:** "Updated 60-second walkthrough for PrivateVault CFO, including a real local n8n consent-gated workflow scene. Synthetic-data reference implementation; mock/replay labels are shown and no live provider traffic is depicted."
* **V1.0.0 baseline description / alt text (fallback only):** "60-second walkthrough of PrivateVault CFO's synthetic-data demo and evidence, including local finance views, privacy controls and benchmark and security reports. Mock/replay labels are shown; no live provider traffic is depicted."

### Option B — architecture-first

* **Post copy / caption:** `linkedin-post-architecture.md` — **421 words**, six hashtags, includes pre/post-egress and consent/gateway-independence wording plus RAG limits.
* **Primary visual (mobile-first, 4:5):** `docs/promotion/linkedin/linkedin-architecture.png` — alt text: "Architecture-at-a-glance graphic for PrivateVault CFO's privacy-controlled hybrid AI. Local-first data plane with React UI, n8n, OCR, ledger, local RAG and deterministic engine; separate privacy gateway requiring a consent token for every hybrid request and validating independently of n8n; OpenRouter/Azure proposal path with local validation. Pre-egress denial: no provider call, no DTO sent, no disclosure reserved. Post-egress failure: approved DTO may already be sent and budget reserved; fallback/rejection does not undo disclosure. No account-wide ZDR claim."
* **Wide alternative (desktop/carousel):** `docs/promotion/linkedin/linkedin-architecture-wide.png` (1600×900), same content in four columns; not recommended as the primary mobile attachment.
* **Detailed diagram alternative:** `docs/architecture/system-architecture.png` — alt text: "System architecture and trust-boundary diagram for PrivateVault CFO v1.0.0: user interface, API, OCR and masking, PostgreSQL ledger, local RAG, local LLM and n8n workflows in the private environment; a separate Financial Privacy Gateway; egress allowlist; provider cloud. The diagram includes data-crossing rules and states that ZDR is key-scoped, partly owner-attested, and not an account-wide claim."
* Use the high-resolution PNG, not a screenshot of a file preview. Keep essential claims in the post copy.

**For both formats:** keep hashtags at 5–7 (each draft has six); do not add contrast-reducing overlays; keep accuracy wording intact.

## Link list

| Purpose | Link | Status / instruction |
|---|---|---|
| Repository (durable) | <https://github.com/SergeyGer/PrivateVault-CFO> | Stable; use in both formats |
| v1.0.0 release (durable) | <https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0> | Stable |
| Updated 60-second video (v2) | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4> | In this refinement PR; verify HTTP 200 on `main` before publication |
| Accepted baseline video (fallback) | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s.mp4> | Accepted v1.0.0 visual baseline |
| YouTube thumbnail (owner upload, optional) | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-youtube-thumbnail.png> | Prepared; not uploaded |
| Architecture-at-a-glance (mobile-first primary) | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/promotion/linkedin/linkedin-architecture.png> | 1080×1350; verify HTTP 200 on `main`; attach in Option B |
| Wide architecture alternative | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/promotion/linkedin/linkedin-architecture-wide.png> | 1600×900; desktop/carousel only |
| Detailed architecture diagram | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/system-architecture.png> | Optional substitute |
| Architecture notes | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md> | Context for Option B |
| Release notes | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.0.md> | Optional |

Do not use ephemeral Cloudflare Quick Tunnel URLs, review-page links, raw host/IP addresses, keys, workspace/account identifiers or raw PII. Use only durable repository or release links.

## Review checklist

- [ ] Owner approves the supplied hook and the chosen post text (A-compact, A-long or B).
- [ ] Confirm first-person voice in A-compact ("I built…") is acceptable.
- [ ] Verify v2 plays end to end, the final label is accurate, and its link returns HTTP 200 on `main`.
- [ ] Confirm owner approval of the generic n8n workspace label/avatar initials in the n8n scene; replace with detail-crop scene if preferred.
- [ ] Verify captions, muted playback, poster and thumbnail; check the thumbnail is used only if uploading to YouTube.
- [ ] Confirm Option B uses the 4:5 `linkedin-architecture.png`, its link returns HTTP 200, alt text is applied, and the 390/360 px test renders remain representative.
- [ ] Confirm each post has 5–7 hashtags: A-compact 6, A-long 6, architecture 6.
- [ ] Confirm word counts: A-compact 176; A-long 324; architecture 421 (all include hashtags and links).
- [ ] Recheck factual claims: pre-egress denial vs post-egress fallback; consent token required for every hybrid request; gateway validation independent of n8n; RAG false citations 0 applies to unanswerable sets, with three answerable extra-citation queries and one document miss.
- [ ] Confirm no certification, regulatory approval, independent audit, account-wide ZDR, absolute anonymity/security, or live-call claim for mock/replay/local results.
- [ ] Confirm no invented owner title, credentials, experience or achievements.
- [ ] Review every frame and the architecture graphic for workspace labels, account identifiers, keys, tokens, private host data or raw PII.
- [ ] Confirm no paid promotion, paid inference or procurement is proposed.
- [ ] Publish only after owner review; save live URLs and approval date.

**Not published; owner review required.**
