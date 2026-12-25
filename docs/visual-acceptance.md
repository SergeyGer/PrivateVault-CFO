# Visual acceptance — v1.0.0 (accepted rc.4 visual baseline)

**Owner visual acceptance recorded 2026-12-25.** The owner accepted the rc.4
demo, 60-second video and screenshots as the **v1.0.0 visual baseline** as part
of the GO for stable v1.0.0; the video was **not re-recorded** for v1.0.0 (the
recorded UI shows the `v1.0.0-rc.4` topbar label), and the isolated demo
instance was rebuilt/recreated at `1.0.0` for the release. The Social Preview
1280×640 was **approved**; GitHub's REST API exposes no social-preview upload
endpoint (`/social_preview` → 404), so manual upload via Settings → Social
preview remains optional. The agent did not promote the demo externally.

**Promotion refinement (post-v1.0.0, separate docs/media PR):** public accuracy
and presentation refinement — hybrid diagram/Wiki/README/DEV distinguish
pre-egress denial (no provider call, no DTO, no budget reserved) from post-egress
provider failure/invalid proposal (approved DTO may already be sent; budget
reserved; local fallback/rejection does not undo disclosure); consent tokens are
required for every hybrid request and gateway validation is independent of n8n;
RAG false citations 0 is qualified to unanswerable sets with answerable extra
citations preserved. Presentation: compact n8n presentation crops (full-size
originals unchanged), a mobile-first 4:5 LinkedIn architecture graphic (wide
version retained), a 1280×720 YouTube thumbnail, and a 176-word first-person
LinkedIn compact post. DEV article editorially revised (1,450 words; detailed metadata replaced with accuracy notes and evidence links). No
video re-render, runtime change, tag/release change, historical-evidence change
or external publication. No new paid calls; budget $0.

**Promotion update (post-v1.0.0, separate docs/media PR):** an updated 60-second
video **v2** adds a real n8n consent-gated workflow scene at 17–23.2 s, new
narration/captions and a poster — [`docs/video/privatevault-cfo-60s-v2.mp4`](video/privatevault-cfo-60s-v2.mp4);
storyboard/verification: [docs/promotion/video/README.md](promotion/video/README.md).
The accepted baseline `privatevault-cfo-60s.mp4` and v1.0.0 release assets are
unchanged. The v2 video is a new file for owner review; no external publication
was performed.

Final video re-muxed with improved caption timing; public review re-checked
2026-12-25T12:02:13Z (`public-acceptance.json` PASS); hardened review server
(allowlisted assets only) is running on 127.0.0.1:28100 behind the same
ephemeral tunnel. Release:
<https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0>.

**Demo isolation:** public demo has **no OpenRouter key** (blank), provider
`mock`, `demo_mode=true`, `live_cloud_enabled=false`, synthetic P10 data only;
anonymous API calls return 401; demo guards restrict writes/hybrid/benchmark.
No paid OpenRouter access or real financial data is exposed. Local non-demo
stack is loopback-only and not reachable through the demo tunnel.

## Ephemeral review links (not durable; URLs not retained)

The rc.4 acceptance used ephemeral Cloudflare Quick Tunnels for the synthetic
demo and the 60-second video review page. Those URLs are **not permanent** and
are deliberately not repeated here as links; they may stop without notice. Use
the local fallback or the durable GitHub artifacts instead. The accepted v1.0.0
visual baseline is unchanged; the updated **v2** video with a real n8n scene is
in [`docs/video/privatevault-cfo-60s-v2.mp4`](video/privatevault-cfo-60s-v2.mp4)
(see [docs/promotion/video/README.md](promotion/video/README.md)).

| Item | Durable/local fallback | Notes |
| --- | --- | --- |
| Demo | `make demo-up` → <http://127.0.0.1:28000> | Isolated synthetic `pvcfo-demo` stack, API 1.0.0, P10, mock/replay, demo mode; see `docs/demo.md` |
| rc.4 video baseline | [`docs/video/privatevault-cfo-60s.mp4`](video/privatevault-cfo-60s.mp4) | 60.000 s, 1920×1080, 30 fps, H.264/AAC, SRT/VTT + embedded `mov_text`; owner-accepted baseline |
| Updated v2 video | [`docs/video/privatevault-cfo-60s-v2.mp4`](video/privatevault-cfo-60s-v2.mp4) | 60.000 s; real n8n scene 17–23.2 s; owner review pending; SRT/VTT/poster/storyboard in `docs/promotion/video/` |
| Local review page | `docs/video/index-v2.html` via local HTTP | For verification only; not a public deployment |

## Durable links

| Artifact | Link |
| --- | --- |
| 60-second MP4 (v1.0.0 tag / release asset) | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/v1.0.0/docs/video/privatevault-cfo-60s.mp4> (also attached to the GitHub Release; formerly rc.4 tag) |
| Video review page source | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/index.html> |
| Poster | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/video/privatevault-cfo-60s-poster.png> |
| SRT / VTT captions | <https://github.com/SergeyGer/PrivateVault-CFO/tree/main/docs/video> |
| Screenshots (22 rc.4 PNGs, 1440×900 / 390×844) | <https://github.com/SergeyGer/PrivateVault-CFO/tree/main/docs/screenshots/rc4> |
| Screenshot index + manifest | <https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/rc4/README.md> |
| Social Preview 2560×1280 | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/social-preview/privatevault-cfo-social-preview-2560x1280.png> |
| Social Preview 1280×640 (primary upload size) | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/social-preview/privatevault-cfo-social-preview-1280x640.png> |
| Social Preview 640×320 | <https://raw.githubusercontent.com/SergeyGer/PrivateVault-CFO/main/docs/social-preview/privatevault-cfo-social-preview-640x320.png> |
| Social Preview SVG / notes | <https://github.com/SergeyGer/PrivateVault-CFO/tree/main/docs/social-preview> |
| Public repo | <https://github.com/SergeyGer/PrivateVault-CFO> |
| Wiki | <https://github.com/SergeyGer/PrivateVault-CFO/wiki> |

The Social Preview artwork is in `docs/social-preview/` (and attached to the
v1.0.0 release) for manual upload in GitHub **Settings → Social preview**; the
owner approved it on 2026-12-25, but GitHub REST has no upload endpoint
(verified `/social_preview` → 404), so the agent could not upload it. Artwork
contains no version label and is reused for v1.0.0. Manual upload remains a
non-blocking owner action.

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
   burned-in subtitles; captions 9 (`never raw statements, IDs, or exact
   balances.`, 30.05–32.10 s) and 14 (`show what was measured, and what was
   not.`, 52.17–54.50 s) were extended for reading time; no credentials/real
   data appear.
3. **Screenshots:** review the 22 rc.4 screenshots vs the rc.3 historical set;
   check privacy redaction, synthetic-data labels, and that no old demo URLs or
   rc.3 version labels appear.
4. **Social Preview:** review the 2560×1280 / 1280×640 / 640×320 images for
   brand, legibility and cropping; approve or request changes; after approval
   upload in GitHub Settings → Social preview and verify the repository card.
5. **Durable links (optional future work):** if a permanent demo/video URL is
   desired, choose a custom domain/named tunnel or video platform; it is not
   implemented in rc.4.

**Acceptance record:** owner accepted the rc.4 demo/video/screenshots as the
v1.0.0 visual baseline on 2026-12-25 (GO for v1.0.0; see
`evidence/v1.0.0/owner-approval.json`). rc.4 media must not be presented as
rc.3. Social Preview upload is the only remaining visual action and is
non-blocking.
