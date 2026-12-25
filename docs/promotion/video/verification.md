# Verification report — updated 60-second video v2

**Date:** 2026-12-25 · **Candidate:** `docs/video/privatevault-cfo-60s-v2.mp4`
· **Status:** PASS for owner review; not externally published.

## Media checks

* **Duration:** 60.000 s (target ~60 s).
* **Video:** H.264, 1920×1080, 30 fps, 16:9, 1800 frames.
* **Audio:** AAC stereo, 48 kHz; integrated loudness −16.2 LUFS (≈ −16 LUFS target), true peak −4.4 dBFS (measured with ffmpeg ebur128).
* **Subtitles:** separate SRT + WebVTT (17 cues) and embedded English
  `mov_text`; **no burned-in subtitles**.
* **Poster:** `docs/video/privatevault-cfo-60s-v2-poster.png` (1920×1080 frame
  from the n8n scene with title overlay).
* **File hash:** see `evidence/post-v1.0.0/promotion/video/hashes.json`;
  baseline v1.0.0 hash unchanged (verified).

## Playback checks (Playwright Chromium, local HTTP, 2026-12-25)

| Viewport | Result |
| --- | --- |
| Desktop 1440×900 | `readyState=4`, duration 60 s, playback advances, no page errors; captions track loaded with 17 cues, mode `showing`. |
| Mobile 390×844 @2x (touch) | `readyState=4`, duration 60 s, currentTime advances, `paused=false`, no page errors; video 1920×1080; captions track 17 cues `showing`. |

Evidence: [`playback.json`](../../../evidence/post-v1.0.0/promotion/video/playback.json),
screenshots `desktop-playback.png` / `mobile-playback.png`, `ffprobe.json`.

## Content checks

* **No video re-render for the accuracy refinement:** the v2 file, SRT/VTT,
  poster, embedded caption track and hashes are unchanged; the resulting
  YouTube thumbnail is a separate static image (`docs/video/privatevault-cfo-youtube-thumbnail.png`).
* **Gateway scene (accuracy):** the clip shows a **pre-egress denial** (forbidden
  field blocked before any provider call). It does not claim that fallback paths
  avoid disclosure. Post-egress provider failure/invalid proposal can happen
  after the approved DTO was sent and budget reserved; local fallback/rejection
  does not undo disclosure. A consent token is required for every hybrid request
  and gateway validation is independent of n8n; these points are stated in the
  DEV article, architecture diagrams and Wiki.
* **n8n scene:** 17.0–23.2 s; real local n8n `PVC_Workflow_C_Advice` overview →
  consent-branch detail; title “Consent-Gated Workflow Orchestration” and
  subtitle “Local API · Explicit Consent · Auditable Decisions”. Gateway is not
  shown as an n8n node.
* **Storyboard:** opener 0–5 s; dashboard/OCR 5–17 s; n8n 17–23.2 s; gateway
  23.2–40 s; predictive 40–48 s; security/audit 48–54.6 s; closing 54.6–60 s
  with GitHub URL; see [`storyboard.md`](storyboard.md).
* **Synthetic-only:** every financial figure shown is synthetic (P10 mock/replay
  baseline); labels `SYNTHETIC DEMO`, `MOCK/REPLAY`, `DEMO MODE` are visible in
  the reused scenes; no real customer data, keys, tokens, passwords or private
  addresses appear. No live provider traffic is depicted.
* **Captions:** 17 cues; maximum reading rate **20.0 characters/second**;
  shortest cue 1.2 s; captions 9/14-style brief cues were lengthened in the
  rewritten map. Detailed cue table:
  [`captions-review.json`](../../../evidence/post-v1.0.0/promotion/video/captions-review.json).
* **Claims:** n8n/narration says “privacy policies govern every cloud AI
  request”; shown gateway/replay evidence is mock/replay; no account-wide ZDR,
  independent audit, absolute anonymity or certification claim is made.
* **Baseline integrity:** `docs/video/privatevault-cfo-60s.mp4` and all rc.3/rc.4
  evidence files were not modified by this update; v2 is a new file. The
  v1.0.0 tag/release are unchanged.

## Notes / limitations

* The non-n8n UI footage is the owner-accepted rc.4 baseline recording (shows
  the rc.4 topbar label); the stable demo was separately rebuilt at 1.0.0. v2
  was not a full UI re-recording; only the n8n scene and narration/captions are
  new.
* Synthetic TTS voice, not a human narrator.
* Local review page `docs/video/index-v2.html` is for verification; no durable
  public deployment is claimed. Permanent link after merge:
  <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4>.
