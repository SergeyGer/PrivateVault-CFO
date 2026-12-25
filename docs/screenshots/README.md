# Screenshots

## v1.0.0-rc.4 real-demo set (current evidence)

Status (`v1.0.0-rc.4`): **produced and verified on 2026-12-25 UTC.** The 22
PNGs in [`rc4/`](rc4/README.md) were captured from the **real isolated
`pvcfo-demo` Compose stack** rebuilt from the rc.4 worktree at
`http://127.0.0.1:28000`, not from the dev mock. They use the seeded synthetic
corpus v1 profile **P10** (`as_of=2026-12-22`) with `mock/replay`, demo-mode and
`v1.0.0-rc.4` release labels. Desktop images are exactly 1440 × 900; mobile
images are exactly 390 × 844. The set covers login, overview, synthetic
statement/transactions, reconciliation, Scenario Lab, allowed and blocked
privacy payloads, decision trace, benchmark evidence and security controls, plus
extra allowed-payload body views.

* Captions, provenance, build/image state and limitations:
  [rc4/README.md](rc4/README.md).
* Per-image manifest and SHA-256 checksums:
  [`evidence/v1.0.0-rc.4/screenshots/manifest.json`](../../evidence/v1.0.0-rc.4/screenshots/manifest.json)
  and
  [`checksums.sha256`](../../evidence/v1.0.0-rc.4/screenshots/checksums.sha256).
* Local acceptance JSON (all checks passed for desktop and mobile):
  [`evidence/v1.0.0-rc.4/screenshots/local-acceptance.json`](../../evidence/v1.0.0-rc.4/screenshots/local-acceptance.json).
* Public-tunnel acceptance evidence:
  [`evidence/v1.0.0-rc.4/public-demo/`](../../evidence/v1.0.0-rc.4/public-demo/).

The login uses the dedicated public synthetic-demo credential documented in
[demo.md](../demo.md), not the private `.env` login. The allowed replay capture
is the typed/masked DTO only; headers and raw request bodies are not exposed.
The security-controls view shows stored repository evidence (release
`v1.0.0-rc.4` at capture time); the demo disables new benchmark/security runs.
The public demo uses replay evidence and does not claim live network blocking.

## v1.0.0-rc.3 real-demo set (historical evidence)

The 22 PNGs in [`rc3/`](rc3/README.md) remain intact as historical evidence
from the rc.3 candidate (captured 2026-12-24 UTC, API `1.0.0rc2` at capture and
the dedicated demo login). Its evidence bundle remains under
`evidence/v1.0.0-rc.3/`. The rc.4 set supersedes it for current release review.

## Historical rc.1 dev-mock set (not evidence)

Status (`v1.0.0-rc.2`): the 19 PNG screenshots in this directory are the
**rc.1** set (desktop and mobile views of the React UI); no rc.2 real-stack
screenshot set exists. They were captured against the **dev mock**
(`apps/web/mock/mock-api.mjs`, base URL `http://127.0.0.1:8010`) using
`tests/e2e/screenshots.mjs`. The mock serves synthetic fixture data and
fabricated benchmark/security values. **These images are UI reference, not
repository evidence**, not benchmark results, not a security test and not
proof of a running backend.

The accompanying `manifest.json` records:

* `generated_from`: dev mock (synthetic fixtures, not evidence)
* `base_url`: `http://127.0.0.1:8010`
* the 19 file names

Every image shows the synthetic-data and `mock/replay` badges; no real data,
credentials or live-provider traffic is depicted. Desktop captures use a
1440 × 1000 viewport; mobile captures use a 390 × 844 viewport. Captures are
full-page, so image heights vary.

## Captions

### Desktop

| File | Caption |
| --- | --- |
| `01-login-desktop.png` | Login screen for the local vault with the project mark and the note that the UI runs locally (no external fonts, analytics or telemetry). |
| `02-overview-desktop.png` | Overview: net worth, assets/liabilities/liquid funds, cash-flow chart, accounts, liabilities, goals and recurring items, with synthetic and mock/replay badges and freshness indicators. |
| `03-documents-desktop.png` | Documents workspace with a synthetic statement open, extracted rows, reconciliation/review status and source-image/evidence controls. |
| `04-advisor-preview-desktop.png` | Advisor Strict Hybrid disclosure preview for a goal-feasibility question: typed feature allowlist, destination and policy digest, disclosure budget, consent status and mock/replay warning. |
| `05-advisor-result-desktop.png` | Advisor result after the mock run: local answer, key figures, validator/proposal status and evidence links. |
| `06-scenario-desktop.png` | Scenario Lab after the golden preset and stress run: baseline/stress metrics, cash-flow chart and locally-calculated indicator. |
| `07-privacy-decision-desktop.png` | Privacy Inspector decision detail: gateway state, policy and DTO digests, capture viewer with authorization redacted, consents and policy metadata. |
| `08-privacy-expired-desktop.png` | Privacy Inspector filtered to a rejected/expired-capture example, illustrating an unavailable capture after its TTL. |
| `09-benchmark-security-desktop.png` | Benchmark & Security Lab showing **mock fixture** A–F arms and an ST-01–ST-16 status matrix. Values and statuses here come from the dev mock, not from this repository's executed evidence; the mock labels live provider as blocked. |
| `10-audit-trace-desktop.png` | Audit Trail: chain-validity banner, event list and correlation trace for an advisory run, with gateway/validator metadata. |

### Mobile

| File | Caption |
| --- | --- |
| `11-login-mobile.png` | Mobile login screen and local-vault note. |
| `12-overview-mobile.png` | Mobile overview: net worth, cash flow, accounts, recurring items and freshness labels. |
| `13-documents-mobile.png` | Mobile Documents workspace with synthetic statement rows and review/evidence controls. |
| `14-advisor-preview-mobile.png` | Mobile Advisor disclosure preview with typed features, policy/budget details and mock/replay label. |
| `15-advisor-result-mobile.png` | Mobile Advisor result with local answer, figures and evidence. |
| `16-scenario-mobile.png` | Mobile Scenario Lab with the golden preset run. |
| `17-privacy-decision-mobile.png` | Mobile Privacy Inspector decision detail, including capture and consent views. |
| `18-benchmark-security-mobile.png` | Mobile Benchmark & Security Lab showing **mock fixture** benchmark/control values. |
| `19-audit-trace-mobile.png` | Mobile Audit Trail with chain-valid indicator and event trace. |

The mock's numbers, dates, decision states, "benchmark" metrics and control
statuses are fixture content. Do not cite them as findings. The executed
control matrix lives under `evidence/` (see
[../testing.md](../testing.md) and [../traceability.md](../traceability.md)).

## How these were captured

The capture helper and Playwright setup live in `tests/e2e/`:

```bash
# 1. Build the local UI bundle (served by the dev mock and by the API).
make web-build

# 2. Start the dev-only mock API/UI server (binds 127.0.0.1:8010).
npm --prefix apps/web run mock

# 3. In a second terminal, with Playwright installed:
cd tests/e2e
npm ci
npm run screenshots
```

The script defaults to `SHOT_BASE_URL=http://127.0.0.1:8010`,
username `demo`, password `vault-demo` (the mock defaults). It writes PNGs and
`manifest.json` into `docs/screenshots/` unless `SHOT_OUT` is set. Its
`generated_from` line in the manifest is what makes clear these are mock
stills.

To capture against a seeded **real** local API instead, set
`SHOT_BASE_URL`/`SHOT_USERNAME`/`SHOT_PASSWORD` and adapt selector waits if
needed. The current helper is written around the dev-mock fixtures (it expects
for example a `nordbank-giro-2026-11.pdf` document and populated benchmark/
control tables). A real-backend capture has not been made; benchmark/security
views can legitimately be empty/unavailable. If you capture from a real stack,
record the release, commit, synthetic dataset hash and mock/replay status in
the manifest and do not imply that screenshots verify correctness.

## Regeneration and maintenance

* Do not fabricate new screenshots or edit values in existing images to make a
  result look better. Recapture from the actual UI state.
* Keep the synthetic/mock labels visible. Do not crop out badges or warnings.
* Do not delete existing images when updating this README; replace them only
  by a documented recapture and update `manifest.json` (ideally adding image
  SHA-256 values and dimensions).
* Keep captions and file names aligned with what is actually shown. If the UI
  labels change, recapture and update the captions.
* The 60-second video (AC-12) is produced and verified: see
  [`../video-script.md`](../video-script.md) and
  [`evidence/v1.0.0-rc.4/video/README.md`](../../evidence/v1.0.0-rc.4/video/README.md).
  The public review link is an ephemeral Cloudflare Quick Tunnel; no durable
  video-platform upload has been performed. Social-preview artwork is produced
  under [`../social-preview/`](../social-preview/); owner upload is pending. See
  [../social-preview.md](../social-preview.md).

## Known gaps

The rc.4 manifest/checksums cover the 22 real-stack images, and local/public
acceptance evidence exists, but the public URL is an ephemeral quick tunnel and
the demo shares one synthetic workspace. Screenshots cannot establish
cross-browser behaviour or any backend/security property beyond the recorded
acceptance checks.
