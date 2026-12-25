# 60-second product video (AC-12)

**Status (`v1.0.0-rc.4`, 2026-12-25): PRODUCED and VERIFIED.** The finished
video, poster, English captions, source script and evidence are in the
repository. This file now documents the delivered cut, not a future storyboard.

| Artifact | Path |
| --- | --- |
| Final MP4 (H.264/AAC, English captions embedded) | [`docs/video/privatevault-cfo-60s.mp4`](video/privatevault-cfo-60s.mp4) |
| Poster | [`docs/video/privatevault-cfo-60s-poster.png`](video/privatevault-cfo-60s-poster.png) |
| SRT / WebVTT captions | [`docs/video/privatevault-cfo-60s.srt`](video/privatevault-cfo-60s.srt), [`docs/video/privatevault-cfo-60s.vtt`](video/privatevault-cfo-60s.vtt) |
| Review page | [`docs/video/index.html`](video/index.html) |
| Evidence, manifest, checksums | [`evidence/v1.0.0-rc.4/video/`](../evidence/v1.0.0-rc.4/video/README.md) |
| Temporary public review page | [taken-root-teenage-schools.trycloudflare.com](https://taken-root-teenage-schools.trycloudflare.com/) (ephemeral Quick Tunnel) |

Acceptance target (`AC-12`): 60 ± 2 s, the first 5 s describe the problem, the
final 5 s show the verified repository URL, English voiceover, optional separate
captions, no intrusive burned-in subtitles, clear cursor/focus, consistent
labels, and no secrets or real data. The delivered cut is **60.000 s**; the
repository URL is <https://github.com/SergeyGer/PrivateVault-CFO>.

## 1. Recording setup

* **Source:** the real isolated synthetic demo at `http://127.0.0.1:28000`, not
  the UI dev mock. The seeded workspace is corpus v1, profile P10,
  `as_of=2026-12-22`, `mock/replay`, `demo_mode=true`, `local_only`, with no live
  cloud configured. The demo stack is the same isolated `pvcfo-demo` project
  used for AC-11.
* **Build:** the isolated demo API image was rebuilt from the rc.4 worktree and
  reports package version `1.0.0rc4` (`3501e4a` plus uncommitted rc.4 work);
  the frontend meta/package is `1.0.0-rc.4` and the image label is
  `org.opencontainers.image.version=1.0.0-rc.4`. The UI and evidence target
  rc.4; the topbar shows `v1.0.0-rc.4`.
* **Labels:** `SYNTHETIC DATA`, `DEMO MODE` and `MOCK/REPLAY` remain visible;
  nothing is cropped out. The benchmark report still shows `LIVE: BLOCKED`.
* **Narration:** the documented narration text and timing are unchanged from
  rc.3; the existing synthetic TTS segments were reused, and only the UI
  footage/stills were re-recorded from the rc.4 demo build.
* **Capture:** 1920 × 1080, 30 fps, real UI with a synthetic cursor overlay.
  Raw recording is a Playwright WebM; the raw pre-roll is trimmed at a magenta
  marker placed over the loaded overview. No credentials, `.env`, real names,
  real account numbers or terminal history appear.
* **Stills:** route-loading gaps are bridged with real-UI freeze-frame inserts.
  The benchmark report and negative-controls shots are real-UI stills with slow
  zoom. The rest is continuous recorded UI. See
  [`final-timeline.json`](../evidence/v1.0.0-rc.4/video/final-timeline.json).

## 2. Delivered timed script

| Time | Picture / action | Voiceover (English) |
| --- | --- | --- |
| 0:00–0:05 | Problem opener: "Financial AI is powerful. Your raw banking data should never be its input." | "Financial AI is powerful. But your raw banking data should never be its input." |
| 0:05–0:14.5 | Overview: synthetic labels, net worth EUR 159,467.38, cash flow, allocation, liquidity runway. | "PrivateVault CFO runs on your machine. It turns synthetic statements into a reconciled, double-entry ledger, and labels every mock or replay result." |
| 0:14.5–0:22 | Documents: statement detail, balanced reconciliation, source preview and extracted rows. | "Open a statement, inspect the extracted rows and page evidence, and watch the balance reconcile before anything is committed." |
| 0:22–0:31.5 | Privacy Inspector: allowed mock/replay decision, then the typed outbound capture body. | "Before any cloud reasoning, a dedicated privacy gateway permits only typed features: never raw statements, identifiers, or exact balances." |
| 0:31.5–0:40 | Blocked `FORBIDDEN_FIELD` decision, then Audit Trail correlation trace with chain-valid status. | "The replay evidence shows a forbidden field blocked before any provider call, with a reason code and an audit trail." |
| 0:40–0:45.5 | Scenario Lab: load golden preset, run local stress test, compare results. | "The local engine stress-tests the plan and recalculates every number in code." |
| 0:45.5–0:54.5 | Benchmark report (`MOCK/REPLAY`, `LIVE: BLOCKED`) and ST-01–ST-16 negative-controls matrix (PASS 16). | "Reproducible benchmarks and negative controls show what was measured, and what was not." |
| 0:54.5–1:00 | End card: "Local by default. Hybrid by consent." plus `github.com/SergeyGer/PrivateVault-CFO`. | "Local by default. Hybrid by consent. Explore PrivateVault CFO on GitHub." |

The final five seconds are the end card with the verified public repository URL.
The end card also carries "Synthetic demo · mock/replay evidence · Apache-2.0".

## 3. Voiceover and captions

* Eight English synthetic voiceover segments, `en-US-AndrewNeural`, rate `-4%`,
  built with `edge-tts`. The master is 60.0 s at 48 kHz stereo AAC; integrated
  loudness was targeted at approximately −16 LUFS with a −1.5 dBTP ceiling.
* Segment starts (seconds): `0.0, 5.3, 14.65, 22.1, 31.7, 40.2, 48.0, 54.55`.
  Durations: `5.0, 9.1, 7.35, 9.35, 6.7, 4.75, 5.05, 5.45`. The segment map and
  timings are in
  [`audio-timeline.json`](../evidence/v1.0.0-rc.4/video/audio-timeline.json).
* Captions are supplied as a sidecar **SRT** (17 cues, split at audible pauses)
  and **WebVTT**, and as an embedded English `mov_text` track. There are no
  burned-in subtitles.
* The voice is synthetic, not a human narrator; the narration text/timing is
  unchanged from rc.3 while the UI was re-recorded from rc.4. No transcript or
  narration contains credentials or live-provider claims.

## 4. Verification

* `ffprobe`: duration `60.000000` s, 1920 × 1080, 30/1 fps, H.264 video, AAC
  audio 48 kHz stereo, English `mov_text` subtitle stream. Full output:
  [`ffprobe.json`](../evidence/v1.0.0-rc.4/video/ffprobe.json).
* Public review page over HTTPS: page and index return 200; MP4 HEAD returns
  200 with `Accept-Ranges: bytes`; a byte-range request returns 206; poster,
  SRT and WebVTT return 200. See
  [`public-acceptance.json`](../evidence/v1.0.0-rc.4/video/public-acceptance.json).
* Mobile playback check: Playwright Chromium at 390 × 844 @2× reports
  `canPlayType` = `probably`, `readyState` = 4, `duration` = 60 s, video
  1920 × 1080, playback advancing with no page or console errors; screenshot in
  [`public-mobile.png`](../evidence/v1.0.0-rc.4/video/public-mobile.png).
* The repository URL `https://github.com/SergeyGer/PrivateVault-CFO` was
  checked as reachable/public (HTTP 200) on 2026-12-25 before publication. The
  rc.4 documentation/evidence push is handled separately by the Lead; the URL
  is the same repository.
* The public review link is a **temporary Cloudflare Quick Tunnel**, not a
  durable video platform or CDN. No YouTube/video-platform upload was performed.
  The durable artifacts are the MP4, poster, captions, source script and
  evidence in the repository.

## 5. Claim checklist

- [x] 60 ± 2 seconds (actual 60.000 s); first 5 s state the problem; final 5 s
      show the verified repository URL.
- [x] Every hybrid/mock shot shows the `MOCK/REPLAY` label; no live-provider
      implication is made. The benchmark still is labelled `LIVE: BLOCKED`.
- [x] `SYNTHETIC DATA` and demo labels remain visible; no real data, names,
      account numbers, tokens or `.env` content.
- [x] Reconciled ledger, local calculation, typed preview, blocked replay
      outcome, audit trail, benchmark and negative-controls claims match visible
      UI or repository evidence.
- [x] No "anonymous", "zero leakage", "air-gapped", "GDPR certified",
      "bank-grade" or unverified accuracy claims.
- [x] English voiceover is clear; separate SRT/WebVTT captions are supplied; no
      intrusive burned-in subtitles.
- [x] MP4 is H.264/AAC; the public review link supports byte ranges and was
      played at a mobile viewport.
- [x] Repository URL is verified and the public demo/video labels are accurate.
- [ ] Owner/Lead review and a durable video-platform upload (for example
      YouTube) remain owner actions. The Quick Tunnel is not a durable
      publication.

## 6. Known gaps at this snapshot

* The public review URL is ephemeral and kept running only for this review
  window; it will stop when the session/tunnel ends.
* The recording used the rebuilt rc.4 isolated demo images (API `1.0.0rc4`,
  image label `1.0.0-rc.4`); exact deployed-image parity is now established.
  The narration audio/timing is unchanged from rc.3 and was reused.
* The security-controls view shows stored repository evidence generated under
  `v1.0.0-rc.4` (2026-12-24T17:46:24Z); demo mode blocks new security-lab runs.
* Benchmark and negative-controls shots are real-UI stills, not continuous
  motion; route-loading frames in the other scenes are freeze-frame inserts.
* The social-preview artwork is produced separately under `docs/social-preview/`;
  owner approval and GitHub upload are still pending.

## 7. Publication steps for the owner

1. Review the claim checklist and the final 60 s cut, including mobile playback.
2. Upload `docs/video/privatevault-cfo-60s.mp4` and the poster to the chosen
   durable video platform (for example YouTube), then replace the temporary
   Quick Tunnel link in public artifacts with that durable URL.
3. Use the owner upload instructions in
   [`docs/social-preview/README.md`](social-preview/README.md) for the GitHub
   Social Preview image; no token/API upload is performed by the assistant.
4. Regenerate the acceptance matrix after integrating the video evidence.
5. Keep the synthetic/demo labels and the limitations in
   [`docs/known-limitations.md`](known-limitations.md) with any publication.

## References

* [Public demo acceptance (AC-11)](../evidence/v1.0.0-rc.4/public-demo/README.md)
* [Screenshots (AC-11)](screenshots/rc4/README.md)
* [Social preview](social-preview.md)
* [Video evidence (AC-12)](../evidence/v1.0.0-rc.4/video/README.md)
* [Known limitations](known-limitations.md)
