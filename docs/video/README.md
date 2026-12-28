# Video and demo materials

**Published video:** [PrivateVault CFO — Privacy-First Financial AI with n8n,
Local RAG & Ollama](https://youtu.be/G3Ae4k0_Zo0) on YouTube
(channel: Sergey Gerasimov; 60-second demo). Link and title/author were
verified 2026-12-28 via YouTube oEmbed; the public watch page was reachable,
but YouTube's bot check prevented independent playback/caption inspection from
this environment; the owner confirmed publication and retains the YouTube Studio
caption check (not a release blocker; no caption PASS claimed).
No YouTube upload was performed by the agent. The same English cues are archived
here as SRT/WebVTT and are embedded in the MP4.

[![Watch the 60-second PrivateVault CFO demo](privatevault-cfo-youtube-thumbnail.png)](https://youtu.be/G3Ae4k0_Zo0)

## Archive (durable repository files)

| Asset | Link | Notes |
| --- | --- | --- |
| YouTube thumbnail | [PNG 1280×720](privatevault-cfo-youtube-thumbnail.png) · [SVG](privatevault-cfo-youtube-thumbnail.svg) | App view + "PrivateVault CFO" + privacy-first emphasis + pre/post-egress strip; owner may use it if uploading elsewhere. |
| Updated 60 s v2 MP4 (real n8n scene) | [privatevault-cfo-60s-v2.mp4](privatevault-cfo-60s-v2.mp4) | 60.000 s, 1920×1080, H.264/AAC, 30 fps, embedded English `mov_text`; n8n scene 17.0–23.2 s. |
| v2 captions | [SRT](privatevault-cfo-60s-v2.srt) · [VTT](privatevault-cfo-60s-v2.vtt) · [poster](privatevault-cfo-60s-v2-poster.png) | 17 cues; no burned-in subtitles. |
| v1.0.0 baseline MP4 | [privatevault-cfo-60s.mp4](privatevault-cfo-60s.mp4) | Accepted rc.4 visual baseline (no new n8n scene); release asset of v1.0.0. |
| v1 baseline captions/poster | [SRT](privatevault-cfo-60s.srt) · [VTT](privatevault-cfo-60s.vtt) · [poster](privatevault-cfo-60s-poster.png) | Preserved historical baseline. |
| No-subtitle variant | [privatevault-cfo-60s-nosubs.mp4](privatevault-cfo-60s-nosubs.mp4) | Baseline visual variant. |
| Build inputs / storyboard / narration / verification | [promotion/video/README.md](../promotion/video/README.md) | Detailed timeline, TTS/narration notes, desktop/mobile playback checks, hashes and captions review. |

**What the video shows:** synthetic-data demo, local finance views, real local
n8n `PVC_Workflow_C_Advice` consent-gated scene, pre-egress gateway denial,
deterministic scenarios, benchmark/security stills and a closing GitHub link.
No live provider traffic is depicted. The gateway scene is a **pre-egress
denial**; it does not claim all fallback paths avoid disclosure. Post-egress
failure/invalid-proposal fallback can follow an approved DTO and reserved
budget; local fallback does not undo disclosure. A consent token is required for
every hybrid request and gateway validation is independent of n8n.

**Technical details:** v2 = owner-accepted v1.0.0 baseline scenes (0–17.0 s,
23.2–60.0 s) + new real n8n scene (17.0–23.2 s) + new narration/captions. It is
not a full v1.0.0 re-recording. The historical v1 baseline and all rc.3/rc.4
evidence remain unchanged. No paid LLM, OpenRouter, GPU or paid TTS calls were
used (free Edge TTS; existing narration segments reused).

**Build/reproduction:** inputs are archived in
[`docs/promotion/video/`](../promotion/video/) and local temporary build inputs
are preserved privately; the video is a media artifact, not a runtime feature.
No public review tunnel is a durable link; use YouTube or the repository files.

**Limitations:** the video uses synthetic data and mock/replay evidence; it is
not a certification, independent audit, live benchmark, or account-wide ZDR
claim. See [known limitations](../known-limitations.md) and
[security triage](../security-triage-v1.0.1.md).
