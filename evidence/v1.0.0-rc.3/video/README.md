# AC-12 — 60-second product video evidence

**Status: PRODUCED and VERIFIED on 2026-12-24 UTC.** The finished MP4, poster,
English captions and source script are in the repository. A temporary public
review page was live at report time.

| Item | Value |
| --- | --- |
| Deliverable | [`docs/video/privatevault-cfo-60s.mp4`](../../../docs/video/privatevault-cfo-60s.mp4) |
| Poster | [`docs/video/privatevault-cfo-60s-poster.png`](../../../docs/video/privatevault-cfo-60s-poster.png) |
| Captions | [`privatevault-cfo-60s.srt`](privatevault-cfo-60s.srt), [`privatevault-cfo-60s.vtt`](privatevault-cfo-60s.vtt), embedded `mov_text` (English) |
| Public review page | [https://answering-metallica-toronto-dust.trycloudflare.com/](https://answering-metallica-toronto-dust.trycloudflare.com/) |
| Public-review type | Cloudflare Quick Tunnel → local byte-range review server; **ephemeral, no uptime guarantee** |
| Source script | [`docs/video-script.md`](../../../docs/video-script.md) |
| Target release | `v1.0.0-rc.3` |
| Recorded build | Isolated `pvcfo-demo` API image, package label `1.0.0rc2`; git baseline `86a74f7e24218f10043d794e78651232190a018e` plus uncommitted rc.3 worktree changes |
| Demo data | Synthetic corpus v1, profile P10, `as_of=2026-12-22`, `mock/replay`, demo mode, local only |
| Verification | [`ffprobe.json`](ffprobe.json), [`public-acceptance.json`](public-acceptance.json), [`final-timeline.json`](final-timeline.json), manifest/checksums in this folder |

No credentials, real data, `.env` content or live-provider traffic appear in the
video. The public review page shows only the synthetic signed-off demo and its
labels.

## Video specification

`ffprobe` reports:

* **60.000 s**, 1920 × 1080, 30 fps, H.264 video, AAC audio (48 kHz stereo).
* English `mov_text` subtitle stream plus separate **SRT** and **WebVTT** files;
  no burned-in subtitles.
* Poster: 1920 × 1080 PNG.
* The first 5 s state the problem; the final 5 s show the verified repository
  URL `https://github.com/SergeyGer/PrivateVault-CFO`.

The recorded UI carries `SYNTHETIC DATA`, `DEMO MODE` and `MOCK/REPLAY`; the
benchmark report still shows `LIVE: BLOCKED`, and the negative-controls still
shows `PASS 16`. No live-provider claim is made. The public repository was
independently checked as reachable before the final card was built.

## Scene timeline and voiceover

| Time | Picture | Voiceover segment |
| --- | --- | --- |
| 0:00–0:05 | Problem opener card | "Financial AI is powerful. But your raw banking data should never be its input." |
| 0:05–0:14.5 | Overview with synthetic/mock labels, net worth, cash flow, allocation | "PrivateVault CFO runs on your machine. It turns synthetic statements into a reconciled, double-entry ledger, and labels every mock or replay result." |
| 0:14.5–0:22 | Documents: statement detail, reconciliation, source preview and extracted rows | "Open a statement, inspect the extracted rows and page evidence, and watch the balance reconcile before anything is committed." |
| 0:22–0:31.5 | Privacy Inspector: allowed mock/replay decision, then typed outbound capture | "Before any cloud reasoning, a dedicated privacy gateway permits only typed features: never raw statements, identifiers, or exact balances." |
| 0:31.5–0:40 | Blocked `FORBIDDEN_FIELD` decision and Audit Trail correlation trace | "The replay evidence shows a forbidden field blocked before any provider call, with a reason code and an audit trail." |
| 0:40–0:45.5 | Scenario Lab golden preset, local stress result | "The local engine stress-tests the plan and recalculates every number in code." |
| 0:45.5–0:54.5 | Benchmark report (`MOCK/REPLAY`, `LIVE: BLOCKED`) and negative-controls matrix (PASS 16) | "Reproducible benchmarks and negative controls show what was measured, and what was not." |
| 0:54.5–1:00 | End card: "Local by default. Hybrid by consent." and repository URL | "Local by default. Hybrid by consent. Explore PrivateVault CFO on GitHub." |

Voiceover segment starts (seconds in the 60 s master) are `0.0, 5.3, 14.65,
22.1, 31.7, 40.2, 48.0, 54.55`; durations are `5.0, 9.1, 7.35, 9.35, 6.7,
4.75, 5.05, 5.45`. The voice is synthetic `en-US-AndrewNeural` at rate `-4%`,
built with `edge-tts`, mixed to 48 kHz stereo AAC and levelled to an integrated
target of approximately −16 LUFS. The audio master and segment map are in
[`audio-timeline.json`](audio-timeline.json).

## Recording and edit provenance

* Real UI was recorded at 1920 × 1080 from the **isolated synthetic demo** at
  localhost `127.0.0.1:28000` with the seeded P10 workspace; no dev-mock UI is
  used. The recording harness is
  [`tests/e2e/rc3-video.mjs`](../../../tests/e2e/rc3-video.mjs).
* The raw Playwright WebM starts at the app boot screen. A magenta pre-roll
  marker is placed over the loaded overview and removed; the edit trims at the
  first non-marker frame (raw 6.48 s). The marker and event timeline are recorded
  in [`recording-timeline.json`](recording-timeline.json).
* Route-loading gaps are replaced with real-UI freeze-frame inserts (documents,
  privacy allowed, blocked, audit). The benchmark report and negative-controls
  shots are real-UI stills with slow zoom. Other scenes are continuous recorded
  UI. The stills and the edit map are in [`final-timeline.json`](final-timeline.json).
* The opener/end cards were generated as SVG and rasterized to 1920 × 1080.
  Captions were generated from the TTS sentence timings and manually split at
  audible pauses. The finished video was encoded H.264 CRF 20 with AAC 192 kbps
  and a default English `mov_text` subtitle track.
* The raw WebM and intermediate TTS segments are session build inputs and are not
  retained in this folder; the delivered MP4, captions, stills, timing metadata,
  source script and recording harness are retained.

## Public review verification

The review page was served from `docs/video/` by a localhost byte-range server
and exposed through a Cloudflare Quick Tunnel. The tunnel was kept running at
report time (PID 1654753; see [`public-acceptance.json`](public-acceptance.json)).

* Page `/` and `/index.html`: **HTTP 200**, `text/html`.
* MP4 HEAD: **HTTP 200**, `video/mp4`, `Content-Length: 10688432`,
  `Accept-Ranges: bytes`.
* MP4 range `bytes=1000-1999`: **HTTP 206**, correct `Content-Range`.
* Poster, SRT and WebVTT: **HTTP 200** with correct content types.
* Mobile Playwright check at **390 × 844 @2×** against the public page:
  `canPlayType` = `probably`, `readyState` = 4, `duration` = 60 s,
  `videoWidth/Height` = 1920/1080, playback advanced to ~1.59 s with no page or
  console errors. The mobile screenshot is [`public-mobile.png`](public-mobile.png).
* No YouTube/video-platform upload was performed; the durable deliverable is the
  MP4/SRT/VTT in `docs/video/` and this evidence folder. The Quick Tunnel URL is
  a temporary review convenience, not a publication guarantee.

## Limitations

* The public review URL is **ephemeral**. It has no uptime guarantee, no durable
  CDN or signed release publication, and may be unavailable after this session.
* The public review page is unauthenticated (it is a synthetic artifact page).
* The recording was made from the isolated demo image that reports package
  version `1.0.0rc2`; current source metadata is `1.0.0rc3`. The UI labels and
  release evidence target rc.3, but exact deployed-image parity should be
  re-established by a rebuild and, if required, a re-recording.
* The stored ST-01–ST-16 security-controls view was generated under
  `v1.0.0-rc.2`; demo mode disables new security-lab runs. The video does not
  imply a fresh rc.3 security run.
* Voiceover is synthetic TTS, not a human narrator. The benchmark and
  negative-controls shots are stills, not continuous motion.
* All figures are synthetic P10 mock/replay evidence. The video does not claim
  live-provider egress, live blocking, real-data processing, or production
  certification.

## Reproduction outline

```bash
# 1. Isolated synthetic demo (from repository root)
make demo-up
make seed-demo

# 2. Record raw UI (writes /tmp/pvcfo-video/ui.webm and timeline)
node tests/e2e/rc3-video.mjs

# 3. Review page: the old range-server.py helper is RETIRED from the current branch.
#    Original (do not run): https://github.com/SergeyGer/PrivateVault-CFO/blob/v1.0.0-rc.3/evidence/v1.0.0-rc.3/video/range-server.py
#    See RETIRED.md; use the fixed rc.4 allowlisted helper or static video artifacts.

# 4. Media checks
ffprobe -v error -show_format -show_streams -of json \
  docs/video/privatevault-cfo-60s.mp4
```

The exact final edit is mapped in [`final-timeline.json`](final-timeline.json).
The published review URL and the demo URL are ephemeral and must be re-checked
before any external announcement.

## Retired review helper (v1.0.1)

`range-server.py` was removed from the current branch in v1.0.1. The immutable
original remains in the `v1.0.0-rc.3` tag; do not run the historical helper.
See [`RETIRED.md`](RETIRED.md) for the original hash and current-branch delta.
The rc.4 allowlisted server and its tests remain the supported implementation
for historical rc.4 review work; no durable public review server is required.

## Related acceptance evidence

* AC-11 public demo: [`../public-demo/README.md`](../public-demo/README.md)
* AC-11 screenshots: [`docs/screenshots/rc3/README.md`](../../../docs/screenshots/rc3/README.md)
* Social preview: [`docs/social-preview/README.md`](../../../docs/social-preview/README.md)
* Source script and claim checklist: [`docs/video-script.md`](../../../docs/video-script.md)
