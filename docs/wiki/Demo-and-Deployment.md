# Demo & Deployment

PrivateVault CFO is a local-first, synthetic-data reference implementation. The
public demo was an isolated `pvcfo-demo` Compose project using the synthetic P10
corpus, `mock/replay`, demo-mode guards and **no OpenRouter key**; its acceptance
ran through an ephemeral Cloudflare Quick Tunnel. Quick-tunnel URLs are **not**
permanent links; do not reuse dead URLs.

## Updated 60-second demo (v2, with real n8n scene)

- **Video:** [privatevault-cfo-60s-v2.mp4](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4)
  — 60.000 s, 1920×1080, H.264/AAC, 30 fps, SRT/VTT + embedded English captions,
  poster; 17–23.2 s real n8n consent-gated workflow scene. A separate optional
  [YouTube thumbnail](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-youtube-thumbnail.png)
  (1280×720) is prepared for owner upload; no upload was made.
- **Subtitles/poster:** [SRT](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.srt)
  · [VTT](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.vtt)
  · [poster](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2-poster.png).
- **Storyboard, narration, verification:**
  [docs/promotion/video/README.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/promotion/video/README.md).
- **v1.0.0 accepted visual baseline:** [privatevault-cfo-60s.mp4](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s.mp4)
  and the release assets remain unchanged; v2 is a separate post-release update.
  Synthetic data and mock/replay labels only; no live provider traffic depicted.

## Run the demo locally

```bash
git clone https://github.com/SergeyGer/PrivateVault-CFO.git
cd PrivateVault-CFO
cp .env.example .env        # local-only defaults; never commit .env
make demo-up                # isolated synthetic demo → http://127.0.0.1:28000
make demo-seed              # seed synthetic P10 data through the real pipeline
# login: demo / synthetic-demo-2026 (intentionally public demo credentials)
make demo-down              # stop the demo (volumes preserved)
```

* Demo login is documented in [docs/demo.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/demo.md);
  demo mode restricts uploads/imports/live cloud/benchmark/security-lab writes
  and hybrid actions.
* Default runtime provider is mock/replay; live cloud is disabled by default and
  requires explicit configuration/authorization. Never use real bank credentials
  in the demo.
* Public ports: UI/API, masking, gateway, n8n, Qdrant and Ollama are bound to
  loopback via compose; the n8n editor is never exposed. UFW is pre-existing
  (only SSH 22 allowed); no host firewall change was made for v1.0.0.

## Deployment notes

* Docker Compose profiles: `local` (default), `hybrid` (egress proxy + explicit
  live opt-in), `test` (capture/egress lab), `demo` (separate project/volumes;
  local-only). See [docs/deployment.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/deployment.md).
* v1.0.0 release images/demo were rebuilt at `1.0.0`; the v1.0.1 candidate is
  rebuilt for the new patch version when tested. Demo health reports
  `demo_mode: true`, provider `mock`, no provider key.
* Persistent state: PostgreSQL + n8n/Qdrant volumes; Qdrant is a rebuildable
  masked index; backups/rollback/secret-rotation are in
  [docs/runbook.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/runbook.md).
* **Releases:** latest published stable [v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.1)
  (2026-12-28; tag `v1.0.1` → `3fbb526`; 14 checksum-verified assets; demo from
  tag verified and stopped); v1.0.0 remains available. Project is in maintenance
  mode (public, not archived). See
  [release notes v1.0.1](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.1.md),
  [v1.0.0 release notes](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/release-notes-v1.0.0.md)
  and [Roadmap](Roadmap).
* **Architecture:** [System Architecture](System-Architecture) ·
  [Hybrid AI Data Flow](Hybrid-AI-Data-Flow) ·
  [n8n Workflows](n8n-Workflows).
* **Screenshots:** 22 desktop/mobile rc.4 screenshots and four high-resolution
  n8n captures, plus compact presentation crops (full-size originals preserved):
  [docs/screenshots/n8n/README.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/n8n/README.md).
* **Accuracy refinements (docs/media update):** the video's gateway scene shows a
  pre-egress denial; it does not claim all fallbacks avoid disclosure. The
  diagrams/Wiki distinguish pre-egress denial (no provider call, no DTO, no
  budget reserved) from post-egress provider failure/invalid proposal (approved
  DTO may already be sent; budget reserved; local fallback/rejection does not
  undo disclosure). Consent is required for every hybrid request; gateway
  validation is independent of n8n. RAG false citations 0 applies to unanswerable
  sets, with answerable extra citations and one document miss preserved. No
  runtime/tag/release change; external publication remains owner's action.
* **Social Preview:** 1280×640 artwork approved; GitHub REST has no social-preview
  upload endpoint; manual upload via Settings → Social preview is optional.
* **Known limitations:** [Limitations](Limitations).
