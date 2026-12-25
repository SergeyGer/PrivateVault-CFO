# Visual acceptance — final rc.4 demo, video and Social Preview

**Prepared for the owner's visual review (2026-12-25).** The owner's visual /
real-device approval and Social Preview upload are still **pending**; the agent
did not upload the Social Preview or promote the demo externally.

## Ephemeral live links (Cloudflare Quick Tunnels; may stop without notice)

| Item | Link | Notes |
| --- | --- | --- |
| rc.4 demo | <https://contests-namespace-indoor-timely.trycloudflare.com> | Isolated synthetic `pvcfo-demo` stack, API `1.0.0rc4`, P10, mock/replay, demo mode; authenticated demo session; login `demo` / demo password from local runbook (not committed) |
| 60-second video review page | <https://taken-root-teenage-schools.trycloudflare.com/> | Byte-range server for `docs/video/privatevault-cfo-60s.mp4`; mobile playback verified; no YouTube upload |
| Video MP4 via review page | <https://taken-root-teenage-schools.trycloudflare.com/privatevault-cfo-60s.mp4> | 60.000 s, 1920×1080, 30 fps, H.264/AAC, SRT/VTT + embedded `mov_text` |
| Local fallback demo | `make demo-up` → <http://127.0.0.1:28000> | Requires local stack; see `docs/demo.md` |
| Local review page | `docs/video/index.html` with a local byte-range server on port 28100 | See `evidence/v1.0.0-rc.4/video/README.md` |

Quick tunnels are ephemeral and are **not** durable demo/video URLs. The durable
artifacts are the GitHub-hosted MP4/poster/captions and the evidence tree.

## Durable links

| Artifact | Link |
| --- | --- |
| 60-second MP4 (tag) | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/v1.0.0-rc.4/docs/video/privatevault-cfo-60s.mp4> |
| Video review page source | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/index.html> |
| Poster | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/video/privatevault-cfo-60s-poster.png> |
| SRT / VTT captions | <https://github.com/SergeyGer/PrivateVault-CFO/tree/main/docs/video> |
| Screenshots (22 rc.4 PNGs, 1440×900 / 390×844) | <https://github.com/SergeyGer/PrivateVault-CFO/tree/main/docs/screenshots/rc4> |
| Screenshot index + manifest | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/rc4/README.md> |
| Social Preview 2560×1280 | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/social-preview/privatevault-cfo-social-preview-2560x1280.png> |
| Social Preview 1280×640 | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/social-preview/privatevault-cfo-social-preview-1280x640.png> |
| Social Preview 640×320 | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/social-preview/privatevault-cfo-social-preview-640x320.png> |
| Social Preview SVG / notes | <https://github.com/SergeyGer/PrivateVault-CFO/tree/main/docs/social-preview> |
| Public repo | <https://github.com/SergeyGer/PrivateVault-CFO> |
| Wiki | <https://github.com/SergeyGer/PrivateVault-CFO/wiki> |

The Social Preview artwork is staged in `docs/social-preview/` and
`evidence/v1.0.0-rc.4/social-preview/` to be uploaded manually in GitHub
**Settings → Social preview** after the owner's approval (the API/agent did not
upload it). Artwork contains no version label and is reused for rc.4.

## Owner visual checklist

1. **Demo:** open the demo link (or local fallback), sign in, check Overview,
   Documents, Scenario Lab, Privacy Inspector (allowed + blocked), Benchmark &
   Security Lab and Audit Trail on desktop and mobile; confirm `SYNTHETIC DATA`,
   `DEMO MODE`, `MOCK/REPLAY` labels and topbar `v1.0.0-rc.4`; confirm that
   benchmark/import/security-controls/hybrid actions are restricted in demo
   mode and that the Privacy Inspector shows the allowed/blocked payload and
   decision trace as in the screenshots.
2. **Video:** play the review page on desktop and a real mobile device; confirm
   the first 5 s problem statement, final 5 s repository URL
   `https://github.com/SergeyGer/PrivateVault-CFO`, English narration, and that
   captions are available (SRT/VTT and embedded `mov_text`) without intrusive
   burned-in subtitles; no credentials/real data appear.
3. **Screenshots:** review the 22 rc.4 screenshots vs the rc.3 historical set;
   check privacy redaction, synthetic-data labels, and that no old demo URLs or
   rc.3 version labels appear.
4. **Social Preview:** review the 2560×1280 / 1280×640 / 640×320 images for
   brand, legibility and cropping; approve or request changes; after approval
   upload in GitHub Settings → Social preview and verify the repository card.
5. **Durable links (optional future work):** if a permanent demo/video URL is
   desired, choose a custom domain/named tunnel or video platform; it is not
   implemented in rc.4.

Acceptance is recorded by the owner; rc.4 media must not be presented as rc.3.
