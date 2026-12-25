# PrivateVault CFO — Social Preview artwork

**Status: refreshed for `v1.0.0-rc.4` on 2026-12-25 UTC and submitted for
owner approval; upload still required.** The artwork has no release-version label;
the rc.4 refresh re-rendered the same design from the SVG source. No GitHub settings, repository social-preview image, or API
were changed by this work.

## Files

| File | Dimensions | Purpose |
| --- | --- | --- |
| [`privatevault-cfo-social-preview-1280x640.png`](privatevault-cfo-social-preview-1280x640.png) | 1280 × 640 | GitHub-recommended social preview upload |
| [`privatevault-cfo-social-preview-2560x1280.png`](privatevault-cfo-social-preview-2560x1280.png) | 2560 × 1280 | 2× high-resolution export |
| [`privatevault-cfo-social-preview-640x320.png`](privatevault-cfo-social-preview-640x320.png) | 640 × 320 | Feed/thumbnail-size check |
| [`privatevault-cfo-social-preview.svg`](privatevault-cfo-social-preview.svg) | 1280 × 640 viewBox | Editable source |

PNG files are sRGB RGB; the 1280 × 640 file is about 456 KB. The source is a
self-contained SVG with no external fonts, images, CDN assets or third-party
marks. The vault mark reuses the local `BrandMark` geometry from
`apps/web/src/components/icons.tsx`; the visual is a vector controlled-boundary
diagram (Layout B in the brief), not a fabricated UI screenshot or invented
chart. The system font stack is rendered by Chromium (Inter/Segoe UI/DejaVu
Sans fallback).

## Alt text (final)

> PrivateVault CFO social preview: a dark green and gold card with the
> gold-bordered vault mark, the title "PrivateVault CFO", and the tagline
> "Local-first financial intelligence with a consent-gated privacy gateway".
> A controlled-boundary diagram on the right shows local statements in the
> local ledger flowing through a policy gateway as typed features to
> mock/replay cloud reasoning, while raw text, identifiers and exact money are
> blocked at the gate. A gold "SYNTHETIC DEMO" badge and footer identify it as
> synthetic demo, mock/replay evidence and Apache-2.0; the footer also shows
> github.com/SergeyGer/PrivateVault-CFO.

## Owner upload instructions (no API upload was performed)

1. Confirm the final repository URL and that you approve the claims/artwork;
   the repository `https://github.com/SergeyGer/PrivateVault-CFO` is public and
   was verified on 2026-12-25, but the rc.4 content push is still a Lead action.
2. Open the repository on GitHub, then **Settings → General → Social preview →
   Edit → Upload an image**.
3. Upload
   [`privatevault-cfo-social-preview-1280x640.png`](privatevault-cfo-social-preview-1280x640.png)
   (GitHub's recommended size). If GitHub requests a different crop/size, use
   the 2560 × 1280 export and keep the supplied 2:1 composition.
4. Save and check the preview at both full card and feed-thumbnail sizes.
5. If desired, use the same 1280 × 640 image (or a crop) as a README header
   image. A separate README-header asset was not required for this delivery.
6. Record owner approval in the release notes/CHANGELOG; no agent uploaded the
   image or changed GitHub settings.

## Claim/safety review

* No "zero leakage", "anonymous", "air-gapped", "GDPR certified", "bank-grade",
  "live AI", accuracy percentage or benchmark score claims.
* The visual labels the boundary as fail-closed, typed features only, and
  mock/replay. It says "No live provider is enabled by default" and "This demo"
  for replay evidence; it does not imply live provider traffic or live network
  blocking.
* No real banks, real people, account numbers, amounts, provider logos or
  endorsements are depicted. No API keys/secrets are present.
* The artwork describes the product boundary; it is not release/benchmark
  evidence. Executed evidence is under `evidence/`.
* License: original project artwork; repository content is Apache-2.0. The SVG
  has no third-party assets.

## Provenance

* Rendered from the SVG with Chromium/Playwright at a 1280 × 640 viewport
  (device scale 1 for 1280 × 640 and 2 for 2560 × 1280); the 640 × 320 variant is
  a Lanczos downscale.
* Artifact manifest/checksums:
  `evidence/v1.0.0-rc.4/social-preview/`.
* Documentation status: [`../social-preview.md`](../social-preview.md).
