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
* The tunnel URL is recorded in
  `evidence/v1.0.0-rc.4/public-demo/README.md`; it is ephemeral and must not be
  treated as a permanent deployment.
* **No per-visitor workspace isolation or per-session reset.** All authenticated
  visitors share the single seeded synthetic workspace. Cookies are stateless
  HMAC tokens; logout clears browser cookies only.
* The demo does not claim live network blocking or live provider quality.

## Video and social preview

The 60-second video (AC-12) is **produced and verified**: 60.000 s, 1920×1080,
H.264/AAC, English voiceover and captions, and the repository URL in the final
5 s. It was recorded from this isolated synthetic demo. The durable artifacts
are `docs/video/privatevault-cfo-60s.mp4` (with poster, SRT/WebVTT and review
page) and `evidence/v1.0.0-rc.4/video/`. A temporary public review page is served
through an ephemeral Cloudflare Quick Tunnel; mobile playback was verified. No
YouTube or other durable video-platform upload has been made. Social-preview
artwork is produced under `docs/social-preview/` with a 1280×640 PNG, 2× export,
640×320 feed check, SVG source and evidence manifest/checksums; owner approval
and GitHub upload are pending.

## References

* [docs/demo.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/demo.md)
* [docs/screenshots/rc4/README.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/screenshots/rc4/README.md)
* [docs/social-preview.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/social-preview.md)
* [docs/video-script.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video-script.md)
* [Public acceptance evidence](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0-rc.4/public-demo/README.md)
