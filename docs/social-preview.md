# Social preview artwork

**Status (`v1.0.0-rc.4`, 2026-12-25 UTC): REFRESHED for rc.4 and submitted for
owner approval; GitHub upload still pending.** No GitHub settings, repository social-preview image or
GitHub API were changed by the agent. The artwork carries no release-version label, so the rc.4 refresh re-rendered the
same design from the editable SVG; the editable source, final alt text and owner upload
instructions are in
[`docs/social-preview/`](social-preview/README.md).

## Deliverables

| Item | Location |
| --- | --- |
| 1280 × 640 GitHub social preview PNG | [`social-preview/privatevault-cfo-social-preview-1280x640.png`](social-preview/privatevault-cfo-social-preview-1280x640.png) |
| 2560 × 1280 2× export | [`social-preview/privatevault-cfo-social-preview-2560x1280.png`](social-preview/privatevault-cfo-social-preview-2560x1280.png) |
| 640 × 320 feed check | [`social-preview/privatevault-cfo-social-preview-640x320.png`](social-preview/privatevault-cfo-social-preview-640x320.png) |
| Editable SVG source | [`social-preview/privatevault-cfo-social-preview.svg`](social-preview/privatevault-cfo-social-preview.svg) |
| Final alt text, instructions, provenance | [`social-preview/README.md`](social-preview/README.md) |
| Manifest, checksums | [`evidence/v1.0.0-rc.4/social-preview/`](../evidence/v1.0.0-rc.4/social-preview/) |

### Final message used

* **Title:** PrivateVault CFO
* **Tagline:** Local-first financial intelligence with a consent-gated privacy
  gateway.
* **Proof points:** Deterministic ledger & forecasts; Typed features, never raw
  statements.
* **Key visual:** a vector controlled-boundary diagram: local ledger →
  Privacy gateway (fail-closed, typed features only) → mock/replay cloud
  reasoning, with raw text, identifiers and exact money blocked at the gate.
* **Synthetic/demo note:** gold "SYNTHETIC DEMO" badge; footer "Synthetic demo ·
  mock/replay evidence · Apache-2.0"; "No live provider is enabled by default.
  Screenshots and video are labelled replay/demo artifacts."
* **Verified URL in footer:** `github.com/SergeyGer/PrivateVault-CFO`. The URL
  is public and was verified on 2026-12-25; pushing the rc.4 repository content
  is still a Lead action.

### Alt text (final)

> PrivateVault CFO social preview: a dark green and gold card with the
> gold-bordered vault mark, the title "PrivateVault CFO", and the tagline
> "Local-first financial intelligence with a consent-gated privacy gateway".
> A controlled-boundary diagram on the right shows local statements in the
> local ledger flowing through a policy gateway as typed features to
> mock/replay cloud reasoning, while raw text, identifiers and exact money are
> blocked at the gate. A gold "SYNTHETIC DEMO" badge and footer identify it as
> synthetic demo, mock/replay evidence and Apache-2.0; the footer also shows
> github.com/SergeyGer/PrivateVault-CFO.

## Owner upload instructions

1. Review the claims and approve the artwork; confirm the repository URL and
   that rc.4 content will be pushed.
2. GitHub repository → **Settings → General → Social preview → Edit → Upload an
   image** → choose the **1280 × 640 PNG** (or the 2560 × 1280 export if
   GitHub requests larger).
3. Save and test the GitHub card and feed thumbnail. Record owner approval in
   the release notes.
4. No API upload or GitHub token was used. The agent did not touch repository
   settings. The 1280 × 640 artwork can optionally be reused as a README header
   image; no separate README-header file is required.

## Claim/safety review

* No "zero leakage", "anonymous", "air-gapped", "GDPR certified", "bank-grade",
  "live AI", accuracy percentage, benchmark score or provider endorsement.
* The visual labels the boundary as fail-closed, typed features only and
  mock/replay. It says the demo has no live provider by default and does not
  imply live network blocking or live-provider quality.
* No real banks/people/account numbers/amounts, real provider logos, API keys or
  secrets are depicted.
* The card is a product-boundary illustration, not benchmark/security evidence;
  executed evidence is under `evidence/`.
* Brand mark geometry reuses `apps/web/src/components/icons.tsx`; the SVG uses
  no external assets. Repository content is Apache-2.0.

## Original brief (retained for review)

Target: a 1280 × 640 px GitHub-style social preview image for PrivateVault CFO,
with the BrandMark, a concise message and a controlled-boundary visual. Avoid
invented charts or unverified claims. The original options were (A) a dark copy
block with a real UI panel and (B) a typographic composition with the BrandMark
and a ledger-like line motif. This delivery uses a vector controlled-boundary
composition (a variant of option B) so it stays legible at feed size and does
not depend on a screenshot crop or fixture values.

Approval checklist as of this snapshot:

- [x] 1280 × 640 and 2× exports exist; 640 × 320 check exists.
- [x] Editable SVG source exists; no external fonts/icons/assets.
- [x] Synthetic/demo and mock/replay labels are present.
- [x] No unsupported security/performance/provider claims.
- [x] Repository URL verified public and present in the footer; content push
      pending Lead.
- [ ] Owner approval recorded.
- [ ] Uploaded to GitHub repository settings by the owner.
- [ ] README links the final image after the Lead merges the README draft
      (`docs/public-artifacts.md`).

The full brief's palette (`#060c0a`, `#0d1a15`, `#f0f5f0`, emerald `#3fdd9a`,
gold `#e6c05c`), safe-margin and legibility constraints were followed.
