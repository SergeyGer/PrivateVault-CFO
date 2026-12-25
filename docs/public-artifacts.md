# Public artifacts — draft for README / release notes

**Merged draft.** The section below has been integrated into the root
`README.md` (`## Public artifacts`); this file remains as a working draft and
link checklist for the final push. Links use repository-root paths (`/docs/...`, `/evidence/...`) so they work
both in the root README and when this draft is viewed in `docs/`. All paths
resolve after the rc.4 tree is pushed; the public demo and review URLs are
**ephemeral Cloudflare Quick Tunnels** and must be re-checked before any external
announcement.

## Suggested README section

### Public artifacts

PrivateVault CFO is a local-first synthetic demonstrator. Everything below is
synthetic data or mock/replay evidence; no real banking data, live provider
traffic or production certification is claimed.

* **Public synthetic demo (AC-11, ephemeral):**
  <https://contests-namespace-indoor-timely.trycloudflare.com> — isolated
  `pvcfo-demo` Compose project, local-only, mock/replay, demo-mode guarded. The
  public synthetic-demo login is documented in
  [`docs/demo.md`](/docs/demo.md). Do not reuse that credential for real data.
* **Screenshots (AC-11):** 22 real-application images at 1440×900 desktop and
  390×844 mobile, captured from the isolated demo. Start at
  [`docs/screenshots/rc4/README.md`](/docs/screenshots/rc4/README.md); manifest
  and checksums are under
  [`evidence/v1.0.0-rc.4/screenshots/`](/evidence/v1.0.0-rc.4/screenshots/).
* **60-second video (AC-12):**
  [`docs/video/privatevault-cfo-60s.mp4`](/docs/video/privatevault-cfo-60s.mp4)
  — 60.000 s, 1920×1080, H.264/AAC, English voiceover and SRT/WebVTT captions.
  Poster, review page and source script:
  [`docs/video/`](/docs/video/), [`docs/video-script.md`](/docs/video-script.md).
  Temporary public review page (ephemeral):
  <https://taken-root-teenage-schools.trycloudflare.com/>. Evidence, manifest and
  checksums: [`evidence/v1.0.0-rc.4/video/`](/evidence/v1.0.0-rc.4/video/).
* **Social Preview artwork:** [`docs/social-preview/`](/docs/social-preview/)
  contains the 1280×640 PNG, 2× export, 640×320 feed check, SVG source, final
  alt text and owner upload instructions. GitHub upload is pending and is an
  owner action; no API upload was performed.
* **Acceptance evidence:** start at
  [`evidence/v1.0.0-rc.4/`](/evidence/v1.0.0-rc.4/), with the generated
  [`docs/acceptance-matrix.md`](/docs/acceptance-matrix.md). Regenerate the matrix after integrating the rc.4 AC-11/AC-12 evidence with
  `python3 scripts/acceptance_matrix.py`; the matrix is not hand-edited.
* **Known limitations:** [`docs/known-limitations.md`](/docs/known-limitations.md).
  In particular: the demo/public-video links are ephemeral, the demo shares one
  synthetic workspace, there is no per-visitor isolation or session reset, and
  no live-provider/real-data claim is made.

## Artifact index

| Artifact | Durable path | Public/temporary URL |
| --- | --- | --- |
| Screenshots (22) | `docs/screenshots/rc4/`; `evidence/v1.0.0-rc.4/screenshots/` | Demo tunnel (above) |
| Local + public demo acceptance | `evidence/v1.0.0-rc.4/public-demo/` | Demo tunnel (above) |
| Video MP4 | `docs/video/privatevault-cfo-60s.mp4` | `https://taken-root-teenage-schools.trycloudflare.com/` |
| Video poster / captions | `docs/video/privatevault-cfo-60s-poster.png`, `.srt`, `.vtt` | Same review page |
| Video evidence + manifest | `evidence/v1.0.0-rc.4/video/` | — |
| Social Preview assets | `docs/social-preview/`; `evidence/v1.0.0-rc.4/social-preview/` | Owner upload pending |
| Source video script | `docs/video-script.md` | — |

## Publication notes for the Lead

1. Re-check the two Quick Tunnel URLs and the demo login before publishing; both
   tunnels are process-lifetime only.
2. Verify the generated `docs/acceptance-matrix.md` (regenerated after integrating the rc.4 AC-11/AC-12 evidence); regenerate with the script
   if evidence changes and do not hand-edit the generated statuses.
3. Decide whether to upload the MP4 to a durable video platform (for example
   YouTube) and replace the temporary review link in public artifacts with that
   URL. The MP4/SRT/VTT are already in the repository.
4. Upload the Social Preview image through the GitHub owner UI using
   [`docs/social-preview/README.md`](/docs/social-preview/README.md) if it has not
   already been done. No token/API upload was performed.
5. Keep the synthetic/demo labels and the limitations statement alongside any
   public announcement. Do not describe the demo as a durable public deployment
   or the mock/replay results as live-provider measurements.
