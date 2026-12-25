# Publication notes — LinkedIn

**Status: not published; owner review required.** Drafts for PrivateVault CFO v1.0.0.

## Formats and recommended order

**Option A — video-first (recommended).** Use `docs/promotion/linkedin/linkedin-post-video.md` as the post copy, with the **updated 60-second video with real n8n scene** (`docs/video/privatevault-cfo-60s-v2.mp4`) uploaded natively. v2 is final in this PR: 60.000 s, 1920×1080, H.264/AAC, 30 fps, embedded English captions, SRT/VTT and a poster. The repository links resolve after this PR is merged to `main`; verify HTTP 200 before publishing. The accepted v1.0.0 visual-baseline video (`docs/video/privatevault-cfo-60s.mp4`) remains the durable fallback if v2 is not approved.

**Option B — architecture-first.** Use `docs/promotion/linkedin/linkedin-post-architecture.md` as the post copy and attach `docs/promotion/linkedin/linkedin-architecture.png` (1600×900, editable `linkedin-architecture.svg`), which is final in this PR. The fuller `docs/architecture/system-architecture.png` (3000×1600) is an alternative for a link or carousel; all files are committed on the docs/promotion branch and resolve on `main` after merge.

**Suggested order:** publish Option A first, then Option B **4–7 days later**, once comments and feedback have been reviewed. Do not publish both on the same day.

**Suggested time:** a mid-morning window, Tuesday–Thursday, in the intended audience's timezone, while the owner can monitor comments for the first hour. This is a scheduling suggestion, not a claim about best-performing times.

## Video labeling and the updated asset

- **Required final label for v2:** **"updated 60-second video with real n8n scene"**. Use it only with v2 (or a later approved version), never with the current v1.0.0 video.
- The accepted v1.0.0 baseline has not been re-recorded with that scene.
- `docs/video/privatevault-cfo-60s-v2.mp4` is final in this PR (playable, verified; 60.000 s). Owner must review and approve it before publication; the n8n scene shows only the generic "Personal" workspace breadcrumb and avatar initials (no account identifiers, keys or PII; reviewed).
- The v2 path is `https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4`. Verify it returns HTTP 200 from `main` and is the reviewed file before publication; the post draft currently links this path.
- If v2 is not approved or committed, use the accepted v1.0.0 baseline with the neutral label "60-second project video." Do not describe v1 as updated or as having the real n8n scene.
- No YouTube upload, paid promotion, ephemeral tunnel or review-page URL is proposed.

## Captions, alt text and accessibility

### Option A — video-first

- **Post copy / caption:** `linkedin-post-video.md`. The first line is the owner's supplied hook: **"What if an AI-powered personal CFO could analyse your financial data without exposing raw bank statements to a cloud LLM?"** Owner to approve before publishing.
- **Video captions:** v2 has embedded English `mov_text`, plus matching `.srt` and `.vtt` files, and a poster; the v1.0.0 baseline also has embedded captions. Verify after any export; do not rely on auto-captions alone.
- **Muted playback:** check that the hook, labels and key results are legible without audio.
- **V2 video description / alt text:** "Updated 60-second walkthrough for PrivateVault CFO, including a real local n8n scene. Synthetic-data reference implementation; mock/replay labels are shown and no live provider traffic is depicted."
- **V1.0.0 baseline video description / alt text (fallback only):** "60-second walkthrough of PrivateVault CFO's synthetic-data demo and evidence, including local finance views, privacy controls and benchmark and security reports. Mock/replay labels are shown; no live provider traffic is depicted."

### Option B — architecture-first

- **Post copy / caption:** `linkedin-post-architecture.md`. The first line is the hook: "Privacy in financial AI is an architecture problem, not a prompt instruction."
- **Primary visual and alt text:** `docs/promotion/linkedin/linkedin-architecture.png` — "Architecture-at-a-glance graphic for PrivateVault CFO's privacy-controlled hybrid AI: local-first React UI and n8n; local engine with OCR, ledger, RAG and CPU-only Ollama; a Financial Privacy Gateway accepting typed DTOs only; and an OpenRouter/Azure cloud proposal path with local validation. The graphic states no account-wide ZDR claim."
- **Detailed-diagram alternative:** `docs/architecture/system-architecture.png`. Alt text: "System architecture and trust-boundary diagram for PrivateVault CFO v1.0.0: user interface, API, OCR and masking, PostgreSQL ledger, local RAG, local LLM and n8n workflows in the private environment; a separate Financial Privacy Gateway; egress allowlist; provider cloud. The diagram includes data-crossing rules and states that ZDR is key-scoped, partly owner-attested, and not an account-wide claim."
- Use the high-resolution PNG, not a screenshot of the file preview. If the platform allows a first comment, add a durable link to the architecture notes.
- Review the diagram at mobile size; the fine print must remain legible or be summarized in the post copy.

**For both formats:** keep hashtags at 5–7 (each draft has six), avoid relying on the image for essential text, and do not add contrast-reducing overlays.

## Link list

| Purpose | Link | Status / instruction |
|---|---|---|
| Repository (durable) | <https://github.com/SergeyGer/PrivateVault-CFO> | Stable, use in both formats |
| v1.0.0 release (durable) | <https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0> | Stable, use in both formats |
| Accepted 60-second baseline video (fallback) | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s.mp4> | Exists; accepted v1.0.0 visual baseline; use only if v2 is not approved/committed |
| Updated 60-second video with real n8n scene (v2 candidate) | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4> | Final in this docs/promotion PR; owner review required; verify HTTP 200 after merge before publication; the post draft links this path |
| Architecture-at-a-glance visual (Option B primary) | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/promotion/linkedin/linkedin-architecture.png> | Final in this docs/promotion PR; verify HTTP 200 after merge; attach this in Option B |
| Detailed architecture diagram (alternative) | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture/system-architecture.png> | Final in this docs/promotion PR; optional substitute for the primary visual |
| Architecture notes | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/architecture.md> | Stable; use for Option B context |
| Release notes | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.0.md> | Stable; optional supporting link |

Do not use ephemeral Cloudflare Quick Tunnel URLs, review-page links, raw host/IP addresses, keys, workspace/account identifiers or raw PII. Use only durable repository or release links.

## Review checklist

- [ ] Owner approves the supplied hook and both post texts.
- [ ] Verify the video asset: approved v2 preferred, v1 fallback only if v2 is not approved/committed; confirm v2 plays end to end, the final label is accurate, and its link returns HTTP 200.
- [ ] Confirm owner approval of the generic n8n workspace label and avatar initials visible in the v2 overview scene; if the owner prefers, replace with the detail-crop scene before publication.
- [ ] Verify captions, muted playback, poster/thumbnail and mobile readability.
- [ ] Confirm the Option B architecture image is committed and current, its raw URL returns HTTP 200, and its alt text is applied.
- [ ] Confirm each post has 5–7 hashtags: video draft has 6; architecture draft has 6.
- [ ] Confirm word counts: video draft 237 words; architecture draft 333 words (both include hashtags and links).
- [ ] Recheck every factual claim against the draft DEV notes and repository evidence.
- [ ] Confirm no certification, regulatory approval, independent audit, account-wide ZDR, absolute anonymity/security, or live-call claim for mock/replay/local results.
- [ ] Confirm no invented owner title, credentials, experience or achievements.
- [ ] Review every frame of the video and the architecture diagram for workspace labels, account identifiers, keys, tokens, private host data or raw PII.
- [ ] Confirm no paid promotion, paid inference or procurement is proposed.
- [ ] Publish only after owner review; save the live URLs and owner approval date.

**Not published; owner review required.**
