# Updated 60-second demo video (v2, with real n8n scene)

**Status:** final candidate for owner review; not externally published. The
existing `docs/video/privatevault-cfo-60s.mp4` (v1.0.0 accepted visual baseline)
is **unchanged**; v2 is a separate file.

| Deliverable | Path |
| --- | --- |
| Updated MP4 | [`docs/video/privatevault-cfo-60s-v2.mp4`](../../video/privatevault-cfo-60s-v2.mp4) |
| English narration script | [`narration-script.md`](narration-script.md) |
| Subtitles | [`../../video/privatevault-cfo-60s-v2.srt`](../../video/privatevault-cfo-60s-v2.srt) · [`../../video/privatevault-cfo-60s-v2.vtt`](../../video/privatevault-cfo-60s-v2.vtt) (embedded `mov_text` also present) |
| Poster | [`../../video/privatevault-cfo-60s-v2-poster.png`](../../video/privatevault-cfo-60s-v2-poster.png) |
| YouTube thumbnail (1280×720, optional owner upload) | [`../../video/privatevault-cfo-youtube-thumbnail.png`](../../video/privatevault-cfo-youtube-thumbnail.png) · [SVG](../../video/privatevault-cfo-youtube-thumbnail.svg) |
| Storyboard | [`storyboard.md`](storyboard.md) |
| Verification report | [`verification.md`](verification.md) |
| Review page | [`../../video/index-v2.html`](../../video/index-v2.html) |
| Evidence | [`evidence/post-v1.0.0/promotion/video/`](../../../evidence/post-v1.0.0/promotion/video/) |

**Permanent GitHub link (after merge to `main`):**
<https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4>
— use the repository blob/raw link; do not use any ephemeral review tunnel as a
permanent link. The v1.0.0 release assets remain unchanged (v1 MP4 remains the
release baseline).

## What changed vs the v1.0.0 baseline

* New **6.2-second n8n scene** at 17.0–23.2 s: real local n8n editor capture of
  `PVC_Workflow_C_Advice` (overview → consent-branch detail), with the title
  **Consent-Gated Workflow Orchestration** and subtitle **Local API · Explicit
  Consent · Auditable Decisions**. No Financial Privacy Gateway is depicted as
  an n8n node — the gateway is a separate service.
* Narration and captions updated: new Dashboard/OCR, n8n and Predictive
  Analytics lines; existing gateway, replay-evidence, benchmark and closing
  lines retained. 17 caption cues; max reading rate 20.0 cps; no burned-in
  subtitles.
* All other visual scenes reuse the owner-accepted v1.0.0 baseline recording
  (rc.4 UI, synthetic demo, mock/replay labels) unchanged; the stable demo was
  separately rebuilt at 1.0.0.
* The old v1.0.0 video and all historical release evidence/tags are untouched.
* **No new video render is required for this refinement:** v2 remains the
  reviewed file; the YouTube thumbnail is a separate 1280×720 deliverable.

## Build inputs and reproducibility

* Visual: `docs/video/privatevault-cfo-60s.mp4` (v1.0.0 baseline) cut at
  0–17.0 s and 23.2–60.0 s; new n8n scene 17.0–23.2 s built from
  `docs/screenshots/n8n/workflow-c-advice-overview.png` and
  `...-detail.png` with slow zoom/pan, a crossfade, and title overlay.
* Audio: existing `/tmp/video-audio/seg1,4,5,7,8.mp3` (original narration) plus
  new free Edge TTS segments (`en-US-AndrewNeural`, rate −4%/+5%/−5%) generated
  for this update. No paid LLM/OpenRouter calls; no API keys.
* Script/timeline: [`evidence/post-v1.0.0/promotion/video/audio-timeline.json`](../../../evidence/post-v1.0.0/promotion/video/audio-timeline.json).
* Verification details: [`verification.md`](verification.md).

## Claim and safety notes

Synthetic data only; mock/replay labels; no live provider call is depicted;
OpenRouter ZDR is key-scoped (request configuration API/gateway-verified;
guardrail scope partly owner-attested; no account-wide ZDR, independent-audit or
absolute-confidentiality claim). The video is a product/architecture explainer,
not a certification. n8n editor was captured locally (loopback) and was not
exposed externally; only the generic "Personal" workspace label and avatar
initials appear.
