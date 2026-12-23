# Social preview artwork brief

**Status (`v1.0.0-rc.2`): NOT PRODUCED. Pending owner approval and repository
URL verification.** No image is attached to this document and no social-preview
file is in the repository. Do not publish the repository with invented artwork
or unverified claims.

Target: a 1280 × 640 px GitHub-style social preview image for
`PrivateVault CFO` (export at 2× = 2560 × 1280 for sharpness). Final file
suggested: `docs/assets/social-preview-1280x640.png` (not yet created).

## 1. Message

**Headline:** PrivateVault CFO
**Subheadline:** Local-first financial intelligence with a consent-gated
privacy gateway.
**Proof points (choose at most two):**
* Deterministic ledger and forecasts
* Typed features, never raw statements
* Auditable decisions with fail-closed egress

**Footer:** Synthetic demo · Apache-2.0 (and the verified repository URL only
once it exists).

Avoid "zero leakage", "anonymous", "air-gapped", "GDPR certified",
"bank-grade", “live AI”, "beats GPT", benchmark scores, or any claim not
backed by release evidence. Do not depict real banks, real people, real
account numbers or live provider logos as endorsements.

## 2. Visual direction

* **Palette** (from `apps/web/src/styles.css`): background `#060c0a` with
  subtle `#0d1a15`/`#14261f` panels; text `#f0f5f0`; emerald `#3fdd9a`;
  gold `#e6c05c`. Use one accent emphasis, not a rainbow.
* **Brand mark:** reuse the existing local SVG geometry of `BrandMark`
  (`apps/web/src/components/icons.tsx`): gold-bordered rounded square,
  emerald inner rings, gold centre. Do not redraw with external assets.
* **Layout option A (recommended):** left 60% dark copy block with headline,
  subheadline and proof points; right 40% a cropped, real UI panel from the
  **Overview** or **Privacy Inspector** screenshot (using the synthetic dev-mock
  captures in `docs/screenshots/`) with the "SYNTHETIC DATA" and "MOCK/REPLAY"
  badges visible. Slight tilt/shadow is fine; do not obscure labels or imply
  live traffic.
* **Layout option B:** typographic-only composition with the BrandMark, a
  thin ledger-like line motif and the headline. Avoid fake charts or invented
  numeric results.
* Keep a safe margin of at least 64 px. The visual must still read at
  640 × 320 (GitHub feed thumbnail): headline primary, subheadline secondary,
  proof points optional.
* Typography: use the project's system font stack in the UI, or a clearly
  licensed open font embedded in the source file. Keep type large and crisp;
  do not use tiny code blocks or dense screenshot text as the message.
* Include the synthetic/mock nature if any UI screenshot is used. The repo is
  a demonstrator, not a live production service.

## 3. Deliverable specs

| Item | Requirement |
| --- | --- |
| Dimensions | 1280 × 640 px; optional 2× export 2560 × 1280 |
| Formats | PNG (sRGB); keep editable source (e.g. SVG or Figma/affinity file) |
| Color | sRGB; check contrast for essential text |
| Safe area | ≥64 px from edges; avoid a bottom-right overlay zone |
| Text | Headline ≤ 22 characters, subheadline ≤ 80 characters; proof points ≤ 6 words each |
| Assets | Existing BrandMark geometry and, if used, only `docs/screenshots/` synthetic captures; no external stock photos, CDN icons or third-party marks |
| Accessibility | Sufficient contrast; no text baked into a busy screenshot; meaningful alt text for README use |
| File size | Keep the PNG reasonably optimized (target under 1 MB if practical) |
| Provenance | Record source file, fonts, screenshot manifest reference and approver |

Alt text suggestion (update if the final image changes):

> PrivateVault CFO social preview: dark green and gold card with the project
> mark, the text "PrivateVault CFO: Local-first financial intelligence with a
> consent-gated privacy gateway", and a synthetic-data UI panel.

## 4. Approval checklist

- [ ] Repository URL exists and matches the footer; the specification's
      proposed `github.com/SergeyGer/privatevault-cfo` is verified or replaced.
- [ ] Headline/subheadline/proof points make no unverified security, privacy,
      performance or provider claims.
- [ ] Synthetic and mock/replay labels remain visible where a UI capture is used.
- [ ] BrandMark and UI captures are original project assets; fonts/icons have
      compatible licences.
- [ ] 1280×640 crop tested in the GitHub social-preview preview and at feed size.
- [ ] Final file, source and this brief approved by the project owner before
      publication.
- [ ] README references the final image path only after it exists.

No artwork, approval, or repository URL verification has been completed at
this snapshot.
