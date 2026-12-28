# Demo

> Updated 60-second video with real n8n scene (v2), local run and deployment notes:
> [Demo & Deployment](Demo-and-Deployment) ·
> [video with n8n](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s-v2.mp4).

The demo is a synthetic-only, mock/replay-only, demo-mode-guarded deployment.
It uses a separate Compose project (`pvcfo-demo`), volumes, container prefix and
localhost ports (UI/API on `127.0.0.1:28000`). No live cloud is enabled.

## Run locally

```bash
make demo-up
make seed-demo
# http://127.0.0.1:28000
```

The seeded P10 workspace uses synthetic data and shows Overview, Documents,
Advisor (local only), Scenario Lab, Privacy Inspector, Benchmark & Security Lab
and Audit Trail. Uploads, hybrid advice, market refresh and benchmark/security
run writes are blocked by API guards.

The public synthetic demo login is intentionally public and documented in
[docs/demo.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/demo.md).
It is not a private vault credential and must never be reused for real data.

## Acceptance (AC-11)

* **Local:** desktop 1440×900 and mobile 390×844 acceptance passed; 15/15 checks,
  22 screenshots under `docs/screenshots/rc4/`.
* **Public:** the isolated demo was exposed through an **ephemeral Cloudflare
  Quick Tunnel** and accepted from the public HTTPS URL: 15/15 checks, 22
  public screenshots, 16 independent HTTP checks. Anonymous requests were
  denied without data; CSRF, demo guards and session-cookie isolation were
  exercised; replay labels were visible.
* The rc.4 tunnel URL is recorded only in historical
  `evidence/v1.0.0-rc.4/public-demo/`; it is retired and must not be treated as
  a permanent deployment. Current demo: local `make demo-up`/`make demo-seed`
  and the YouTube video; no durable public demo is claimed.
* **No per-visitor workspace isolation or per-session reset.** All authenticated
  visitors share the single seeded synthetic workspace. Cookies are stateless
  HMAC tokens; logout clears browser cookies only.
* The demo does not claim live network blocking or live provider quality.

## Video and social preview

**Current video:** [PrivateVault CFO — Privacy-First Financial AI with n8n,
Local RAG & Ollama](https://youtu.be/G3Ae4k0_Zo0) (published on YouTube;
60-second v2 with a real n8n consent-gated scene). Link/title/author verified
via YouTube oEmbed 2026-12-28; YouTube's bot check blocked independent
caption/playback inspection from this environment; the owner confirmed
publication and retains the YouTube Studio caption check (not a blocker; no
PASS claim). Durable MP4/SRT/VTT/poster archive:
[video materials](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/README.md)
and `evidence/v1.0.0-rc.4/video/`. The rc.4 60-second baseline and its ephemeral
review-tunnel page are historical; the tunnel is retired and not a durable link.

Social-preview artwork is produced under `docs/social-preview/` (1280×640 PNG,
2× export, 640×320 feed check, SVG, alt text and evidence manifest/checksums);
owner approval is recorded. GitHub REST exposes no upload endpoint, so manual
upload via Settings → Social preview remains optional.

## References

* [docs/demo.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/demo.md)
* [docs/screenshots/rc4/README.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/rc4/README.md)
* [docs/social-preview.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/social-preview.md)
* [docs/video-script.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video-script.md)
* [Public acceptance evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.4/public-demo/README.md)
