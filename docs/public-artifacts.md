# Public materials index

PrivateVault CFO is a local-first synthetic demonstrator. Everything here is
synthetic data or mock/replay evidence; no real banking data, live provider
traffic or production certification is claimed. This page indexes durable
public materials; it replaces the earlier rc.4 working draft and its ephemeral
review-tunnel links.

## Video and thumbnails

* **Published video:** [PrivateVault CFO — Privacy-First Financial AI with n8n,
  Local RAG & Ollama](https://youtu.be/G3Ae4k0_Zo0) (YouTube; 60-second demo).
  Link/title/author verified via YouTube oEmbed on 2026-12-28. YouTube's bot
  check prevented independent playback/caption inspection from this
  environment; the owner confirmed publication and retains the YouTube Studio
caption check (not a release blocker; no caption PASS claimed).
* **Thumbnail:** [`docs/video/privatevault-cfo-youtube-thumbnail.png`](video/privatevault-cfo-youtube-thumbnail.png)
  (1280×720) + SVG source; used for the YouTube link preview and available for
  other uploads.
* **Archive:** [`docs/video/README.md`](video/README.md) lists the updated v2
  MP4 (real n8n scene), the v1.0.0 baseline MP4, SRT/WebVTT captions, posters,
  no-subtitle variant, storyboard/narration/verification and technical details.
  Direct download links and build details live there, not in the root README.

## Demo and screenshots

* **Run locally:** `make demo-up` → `make demo-seed` → <http://127.0.0.1:28000>
  with the intentionally public demo login documented in
  [`docs/demo.md`](demo.md#demo-login). Stop with `make demo-down`.
* **Demo limits:** synthetic P10 only, mock/replay, local-only, demo-mode
  guards, shared workspace without per-visitor reset; no durable public demo is
  claimed. Earlier public-demo acceptance used ephemeral Cloudflare Quick
  Tunnels; those links are retired and are not durable. Do not treat any old
  tunnel URL as live.
* **Screenshots:** 22 real rc.4 desktop/mobile screenshots under
  [`docs/screenshots/rc4/`](screenshots/rc4/README.md); four real n8n editor
  captures plus compact presentation crops under
  [`docs/screenshots/n8n/`](screenshots/n8n/README.md). Full-size originals are
  preserved.
* **Screenshots/video evidence:** `evidence/v1.0.0-rc.4/{screenshots,video,public-demo}/`
  and `evidence/v1.0.0-rc.4/` are historical rc.4 acceptance records; current
  v1.0.1 evidence is under `evidence/v1.0.1/` when published (see release notes).

## Architecture, code and results

* [README](../README.md) — entry point and clean-checkout demo.
* [System architecture](architecture/system-architecture.png) ·
  [Hybrid AI data flow](architecture/hybrid-ai-data-flow.png) ·
  [Architecture notes](architecture.md) · [Architecture visuals](architecture/README.md)
* [n8n workflows](n8n-workflows.md) · [Privacy gateway](privacy-gateway.md) ·
  [RAG-HARD](rag-hard-gate.md) · [Arm E](arm-e.md) ·
  [Known limitations](known-limitations.md) · [Security triage v1.0.1](security-triage-v1.0.1.md)
* [Acceptance matrix](acceptance-matrix.md) · [release notes v1.0.1](release-notes-v1.0.1.md) ·
  [release notes v1.0.0](release-notes-v1.0.0.md) · [CHANGELOG](../CHANGELOG.md)
* [Wiki](https://github.com/SergeyGer/PrivateVault-CFO/wiki) including
  [Roadmap](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Roadmap)

## Release assets and source

* [GitHub Releases](https://github.com/SergeyGer/PrivateVault-CFO/releases) —
  latest stable release: [`v1.0.1`](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.1)
  (2026-12-28; 14 checksum-verified assets); `v1.0.0` remains available.
  Project is in maintenance mode (public, not archived).
* [Source repository](https://github.com/SergeyGer/PrivateVault-CFO) ·
  [Issues](https://github.com/SergeyGer/PrivateVault-CFO/issues) ·
  [Security policy](../SECURITY.md) · [vulnerability reporting](https://github.com/SergeyGer/PrivateVault-CFO/security/advisories/new)

## Social Preview

Artwork exists under [`docs/social-preview/`](social-preview/README.md)
(1280×640, 2× export, 640×320 feed check, SVG, alt text and owner instructions).
Owner approval is recorded; GitHub REST has no social-preview upload endpoint,
so manual upload via Settings → Social preview remains optional.

## Publication notes

* Use only durable repository/release/YouTube links. Retired Quick Tunnel URLs
  are historical evidence only and must not be reused or presented as live.
* Keep synthetic/demo/mock labels and limitations alongside any announcement.
* Do not describe mock/replay/local results as live-provider measurements, and
  do not claim account-wide ZDR, independent audit, certification or absolute
  confidentiality.
* No paid promotion, paid inference or procurement is proposed.
