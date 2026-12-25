# AC-12 — 60-second product video evidence

**Status: PRODUCED and VERIFIED on 2026-12-25 UTC.** The finished MP4, poster,
English captions and source script are in the repository. A temporary public
review page was live at report time.

| Item | Value |
| --- | --- |
| Deliverable | [`docs/video/privatevault-cfo-60s.mp4`](../../../docs/video/privatevault-cfo-60s.mp4) |
| Poster | [`docs/video/privatevault-cfo-60s-poster.png`](../../../docs/video/privatevault-cfo-60s-poster.png) |
| Captions | [`privatevault-cfo-60s.srt`](privatevault-cfo-60s.srt), [`privatevault-cfo-60s.vtt`](privatevault-cfo-60s.vtt), embedded `mov_text` (English) |
| Public review page | [https://taken-root-teenage-schools.trycloudflare.com/](https://taken-root-teenage-schools.trycloudflare.com/) |
| Public-review type | Cloudflare Quick Tunnel → local byte-range review server; **ephemeral, no uptime guarantee** |
| Tunnel / server at report time | cloudflared PID 2695395; hardened byte-range server PID 3204146 on `127.0.0.1:28100` (allowlisted public assets only) |
| Source script | [`docs/video-script.md`](../../../docs/video-script.md) |
| Target release | `v1.0.0-rc.4` |
| Recorded build | Rebuilt isolated `pvcfo-demo` API image, API/package `1.0.0rc4`; frontend meta `1.0.0-rc.4`; git baseline `3501e4aac911c8338d37d2146372ad36ee5e5627` plus uncommitted rc.4 worktree changes |
| Demo data | Synthetic corpus v1, profile P10, `as_of=2026-12-22`, `mock/replay`, demo mode, local only |
| Verification | [`ffprobe.json`](ffprobe.json), [`public-acceptance.json`](public-acceptance.json), [`final-timeline.json`](final-timeline.json), manifest/checksums in this folder; captions reviewed for reading time (longest caption ~21 cps; brief captions 9/14 extended; no burned-in text) |

No credentials, real data, `.env` content or live-provider traffic appear in the
video. The recorded UI carries `SYNTHETIC DATA`, `DEMO MODE`, `MOCK/REPLAY` and
the `v1.0.0-rc.4` topbar release label. The benchmark report still shows
`LIVE: BLOCKED`, and the negative-controls still shows `PASS 16`.

## Video specification

`ffprobe` reports:

* **60.000 s**, 1920 × 1080, 30 fps, H.264 video (1800 frames), AAC audio
  (48 kHz stereo).
* English `mov_text` subtitle stream plus separate **SRT** and **WebVTT** files;
  no burned-in subtitles.
* MP4 `faststart` (moov atom at the start), title and rc.4 metadata comment.
* Poster: 1920 × 1080 PNG.
* The first 5 s state the problem; the final 5 s show the verified repository
  URL `https://github.com/SergeyGer/PrivateVault-CFO`.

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
| 0:54.5–1:00 | End card: "Local by default. Hybrid by consent." plus repository URL | "Local by default. Hybrid by consent. Explore PrivateVault CFO on GitHub." |

The final five seconds are the end card with the verified public repository URL.
The end card also carries "Synthetic demo · mock/replay evidence · Apache-2.0".

## Recording and edit

* **Source:** the real isolated synthetic demo at `http://127.0.0.1:28000`, not
  the UI dev mock. The seeded workspace is corpus v1, profile P10,
  `as_of=2026-12-22`, `mock/replay`, `demo_mode=true`, `local_only`, with no live
  cloud configured.
* **Recorded UI:** 1920 × 1080 Playwright WebM, 25 fps raw, re-timed to 30 fps
  in the final edit. The raw boot/marker pre-roll is trimmed at the first
  non-marker frame after the magenta marker.
* **Edit:** the rc.3 timeline/edit approach is preserved. Route-loading gaps are
  bridged with freeze-frame inserts of the already-loaded rc.4 UI; the
  benchmark and negative-controls shots are real-UI stills with slow zoom; the
  rest is continuous recorded UI. Exact segment map: [`final-timeline.json`](final-timeline.json).
* **Narration:** the documented English narration text and timing are unchanged
  from rc.3; the existing synthetic TTS segments (`en-US-AndrewNeural`, rate
  `-4%`, loudness target −16 LUFS) were reused. The UI footage was re-recorded
  from the rc.4 demo build. No live provider was used.
* **Recorded build:** API `1.0.0rc4`, demo mode, provider `mock`; image labels
  `org.opencontainers.image.version=1.0.0-rc.4` with rc.4 worktree revision.
  Recording metadata: [`recording-timeline.json`](recording-timeline.json).

## Public review verification

The review page was served from `docs/video/` by a localhost byte-range server
and exposed through a Cloudflare Quick Tunnel. The tunnel was still running at
report time (PID 2695395).

* Page `/` and `/index.html`: **HTTP 200**, `text/html`; release label
  `PRIVATEVAULT CFO · V1.0.0-RC.4`.
* MP4 HEAD: **HTTP 200**, `video/mp4`, `Content-Length: 6792161`,
  `Accept-Ranges: bytes`.
* MP4 range `bytes=1000-1999`: **HTTP 206**, `Content-Range: bytes 1000-1999/6792161`.
* Poster, SRT and WebVTT: **HTTP 200** with correct content types.
* Mobile Playwright check at **390 × 844 @2×** against the public page:
  `canPlayType` = `probably`, `readyState` = 4, `duration` = 60 s,
  `videoWidth/Height` = 1920/1080, playback advanced to ~2.06 s with no page or
  console errors. The mobile screenshot is [`public-mobile.png`](public-mobile.png).
* Full records: [`public-acceptance.json`](public-acceptance.json),
  [`public-http-checks.txt`](public-http-checks.txt),
  [`public-video-mobile.json`](public-video-mobile.json).

No YouTube/video-platform upload was performed; the durable deliverable is the
MP4/SRT/VTT in `docs/video/` and this evidence folder. The Quick Tunnel URL is a
temporary review convenience, not a publication guarantee.

## Limitations

* The public review URL is **ephemeral**. It has no uptime guarantee, no durable
  CDN or signed release publication, and may be unavailable after this session.
* The public review page is unauthenticated (it is a synthetic artifact page).
* The benchmark and negative-controls shots are stills, not continuous motion.
* Voiceover is synthetic TTS, not a human narrator; narration text/timing is
  unchanged from rc.3 while the UI was re-recorded from rc.4.
* All figures are synthetic P10 mock/replay evidence. The video does not claim
  live-provider egress, live blocking, real-data processing, or production
  certification.
* Durable public availability requires a domain/named tunnel or a platform
  upload; do not promote the quick-tunnel URL as permanent. Local fallback:
  `make demo-up && make seed-demo`, then open `http://127.0.0.1:28000`.

## Reproduction outline

```bash
# 1. Isolated synthetic demo (from repository root)
make demo-up
make seed-demo

# 2. Record raw rc.4 UI and capture rc.4 stills
node tests/e2e/rc4-video.mjs
node tests/e2e/rc4-video-stills.mjs

# 3. Assemble the 60 s master (audio/captions prepared from the documented script)
python3 tests/e2e/rc4_video_edit.py

# 4. Review page (the public tunnel is optional and ephemeral)
python3 evidence/v1.0.0-rc.4/video/range-server.py

# 5. Media and public checks
ffprobe -v error -show_format -show_streams -of json \
  docs/video/privatevault-cfo-60s.mp4
RC4_VIDEO_URL=<review-url> node tests/e2e/rc4-public-video-check.mjs
```

The exact final edit is mapped in [`final-timeline.json`](final-timeline.json).
The public review URL and the demo URL are ephemeral and must be re-checked
before any external announcement.

## Related acceptance evidence

* AC-11 public demo: [`../public-demo/README.md`](../public-demo/README.md)
* AC-11 screenshots: [`docs/screenshots/rc4/README.md`](../../../docs/screenshots/rc4/README.md)
* Social preview: [`docs/social-preview/README.md`](../../../docs/social-preview/README.md)
* Source script and claim checklist: [`docs/video-script.md`](../../../docs/video-script.md)
