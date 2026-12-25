> Evidence-bundle copy. Canonical documentation version: `docs/screenshots/rc4/README.md`.

# v1.0.0-rc.4 real-demo screenshots (AC-11)

**Status: produced and verified on 2026-12-25 UTC.** This screenshot set was
captured from the **real isolated synthetic demo stack** (`pvcfo-demo` Compose
project, API/UI served at `http://127.0.0.1:28000`) rebuilt from the rc.4
release-candidate worktree. It is not the `apps/web/mock` dev mock. The earlier
`docs/screenshots/rc3/` set remains intact as historical evidence.

This `rc4/` directory contains 22 PNGs at exact viewport sizes:

* **Desktop:** 1440 x 900 (10 screens + one extra allowed-payload body view).
* **Mobile:** 390 x 844 (10 screens + one extra allowed-payload body view).

The built UI now shows a small release label in the top bar (`v1.0.0-rc.4`,
hidden on mobile) alongside the synthetic/demo/mock-replay labels.

## Provenance

| Item | Value |
| --- | --- |
| Target release | `v1.0.0-rc.4` |
| Running API/package version | `1.0.0rc4` (health `/health/ready`) |
| Frontend package / index meta | `1.0.0-rc.4` |
| Git baseline | `3501e4aac911c8338d37d2146372ad36ee5e5627` on `main` plus uncommitted rc.4 worktree changes (`dirty=true`, `122` changed/untracked paths at capture) |
| Worktree diff digest (local capture) | `a17062065416b8e3b50925669a7ea1d65b134e9576e82d9357b468b5baa665f4` |
| Demo project | Compose project `pvcfo-demo`, separate named volumes, ports 28000-28002 |
| API image | `pvcfo-api:local` `sha256:aa2d4385b6a2629c5b1f797acbe1199ed85a49eba81701e72b8784247e5a3646` (built 2026-12-25T06:35:46Z; label `org.opencontainers.image.version=1.0.0-rc.4`, revision `3501e4aac911...+rc4-worktree`) |
| Sidecar images | masking-api `sha256:d26de6d74c2a714b120dad1b19c62c2ac26cc36eb7a1d7006f43e4f3d664a2c6`; privacy-gateway `sha256:32241cd8abe5a572cb70510a2d53f37531e90bff99050bdc77c32d135db6b77e` |
| Dataset | Synthetic corpus v1, profile **P10**, `as_of=2026-12-22` |
| Provider | `mock/replay`; live cloud disabled; demo mode enabled |
| Auth | Dedicated public demo credential (`demo`), not the private `.env` login. The password is not shown or pre-filled in any screenshot. |
| Capture harness | `tests/e2e/rc4-demo.mjs` (sha256 `724b2644951d1476f5f05390cd51d40d1a3edceb88e031b03e1a8ec6c51837c7`) |
| Local acceptance | 15/15 checks true, zero console/page errors (2026-12-25T06:59:13Z-07:00:23Z UTC) |
| Public acceptance | 15/15 checks true at `https://contests-namespace-indoor-timely.trycloudflare.com` (2026-12-25T07:08:22Z-07:10:37Z UTC) |

Core files in the running API image (`pvcfo/api/routes/privacy.py`,
`pvcfo/demo/seed.py`) hashed equal to the host source at capture time. The
isolated demo database was reset and seeded from the synthetic P10 corpus after
the rc.4 rebuild; the dedicated demo masking salt and public demo credential
from `docker-compose.demo.yml` were preserved.

## What is in the demo

* Reconciled P10 synthetic finances: 28 accounts, 955 transactions, 100
  documents/imports, 5 holdings and 3 goals.
* A seeded **allowed** mock/replay hybrid decision: `3e0ebc56f5f04adbacb127ca842c6999`
  (`RESPONSE_VALIDATED`, provider `mock`, intent `spending_summary`). Its capture
  is the typed DTO only; headers and `body_raw` are not exposed by the demo API.
* Two seeded **blocked** mock/replay decisions: `demo-replay-blocked-forbidden-field`
  (`FORBIDDEN_FIELD`) and `demo-replay-blocked-missing-consent`
  (`CONSENT_MISSING`). They were refused before any provider call and have no
  capture.
* A local audit trace for the allowed run with the hash chain valid (309 chain
  events, `RESPONSE_VALIDATED`) at capture.
* Stored benchmark report: label `mock/replay`, live status `BLOCKED`
  (generated 2026-12-25T06:28:06Z). This is replay evidence, not a
  live-provider or live-network-blocking claim.
* Stored ST-01–ST-16 security-control evidence read from the repository
  evidence directory; the shown evidence release is **v1.0.0-rc.4**
  (generated 2026-12-24T17:46:24Z), 16 pass / 0 fail. The demo disables new
  benchmark/security runs.

## Acceptance results

All checks in `evidence/v1.0.0-rc.4/screenshots/local-acceptance.json` passed
for both desktop and mobile:

- `demo_mode`: **true**
- `synthetic_data`: **true**
- `anonymous_denied`: **true**
- `anonymous_no_data_leak`: **true**
- `session_cookie_isolation`: **true**
- `csrf_enforced`: **true**
- `demo_guards_enforced`: **true**
- `replay_labels_visible`: **true**
- `allowed_payload_inspected`: **true**
- `blocked_payload_inspected`: **true**
- `decision_trace_verified`: **true**
- `benchmark_evidence_verified`: **true**
- `security_controls_verified`: **true**
- `scenario_changed_and_recomputed`: **true**
- `no_browser_errors`: **true**

The same run recorded zero browser console errors and zero page errors. The
local acceptance JSON, per-image SHA-256 values and the evidence-level manifest
are in `evidence/v1.0.0-rc.4/screenshots/`. Public-tunnel acceptance is in
`evidence/v1.0.0-rc.4/public-demo/` (15/15 checks, 22 public-URL screenshots,
16 independent HTTP checks, zero browser errors).

## Build and version verification

The rebuilt local and isolated demo images carry
`org.opencontainers.image.version=1.0.0-rc.4` and the rc.4 worktree revision;
`/health/ready` reports `1.0.0rc4`, the frontend meta/package is `1.0.0-rc.4`,
the runtime topbar shows `v1.0.0-rc.4`, and the demo authenticated session
reports `demo_mode=true`, `provider=mock/replay`, `live_cloud_enabled=false`.
Details (no cookies recorded):
[`version-and-build-verification.json`](../../evidence/v1.0.0-rc.4/screenshots/version-and-build-verification.json).

## Desktop captions (1440 x 900)

| File | Caption |
| --- | --- |
| [`01-login-desktop.png`](01-login-desktop.png) | Desktop sign-in screen at 1440×900: local-vault framing, synthetic-demo notice and demo-mode / synthetic-data / mock-replay badges. No credentials are shown or pre-filled. |
| [`02-overview-desktop.png`](02-overview-desktop.png) | Overview of the seeded P10 synthetic workspace: net worth, cash flow, liquidity runway, accounts and freshness strip, with synthetic-data, demo-mode and mock/replay badges. |
| [`04-reconciliation-desktop.png`](04-reconciliation-desktop.png) | Reconciliation panel for the same synthetic statement: balanced opening/closing arithmetic, 15 rows reconciled and committed. |
| [`03-statement-desktop.png`](03-statement-desktop.png) | Synthetic checking statement (doc-P10-eur-checking-2026-11.pdf) in Documents: extracted statement rows with masked identifiers and page-evidence actions. |
| [`05-scenario-desktop.png`](05-scenario-desktop.png) | Scenario Lab after loading the golden preset and running the stress test: baseline vs income-shock comparison, locally calculated metrics and cash path. |
| [`06-privacy-allowed-desktop.png`](06-privacy-allowed-desktop.png) | Privacy Inspector allowed mock/replay decision: decision metadata, provider/destination and the masked-replay capture panel with its demo/replay labels. |
| [`06b-privacy-allowed-body-desktop.png`](06b-privacy-allowed-body-desktop.png) | Allowed outbound body of the seeded mock/replay decision: fixed request template with typed DTO bands only; no raw identifiers, names, exact balances or free text, and no headers exposed. |
| [`07-privacy-blocked-desktop.png`](07-privacy-blocked-desktop.png) | Privacy Inspector blocked mock/replay decision: FORBIDDEN_FIELD denial recorded before any provider call; no capture exists. |
| [`08-audit-trace-desktop.png`](08-audit-trace-desktop.png) | Audit Trail correlation trace for the allowed replay run: chain-valid evidence, advice run and gateway decision sections. |
| [`09-benchmark-evidence-desktop.png`](09-benchmark-evidence-desktop.png) | Benchmark & Security Lab: stored frozen arms A–F report, labelled mock/replay with live: BLOCKED. This is stored replay evidence, not a live-provider or network-blocking test. |
| [`10-security-controls-desktop.png`](10-security-controls-desktop.png) | Benchmark & Security Lab negative controls: stored ST-01–ST-16 matrix and summary; demo mode disables new runs. |

## Mobile captions (390 x 844)

| File | Caption |
| --- | --- |
| [`11-login-mobile.png`](11-login-mobile.png) | Mobile sign-in screen at 390×844: synthetic-demo notice, demo/synthetic/mock-replay badges and the login form. |
| [`12-overview-mobile.png`](12-overview-mobile.png) | Mobile Overview at 390×844: reconciled synthetic position, cash flow and persistent demo/replay badges. |
| [`14-reconciliation-mobile.png`](14-reconciliation-mobile.png) | Mobile reconciliation card: synthetic statement balances, stated vs computed closing and zero difference. |
| [`13-statement-mobile.png`](13-statement-mobile.png) | Mobile Documents: extracted rows for the synthetic checking statement. |
| [`15-scenario-mobile.png`](15-scenario-mobile.png) | Mobile Scenario Lab result after the golden-preset stress run. |
| [`16-privacy-allowed-mobile.png`](16-privacy-allowed-mobile.png) | Mobile Privacy Inspector allowed decision: mock/replay badges, decision metadata and capture availability. |
| [`16b-privacy-allowed-body-mobile.png`](16b-privacy-allowed-body-mobile.png) | Mobile allowed outbound body: typed DTO only, with no headers or raw body exposed. |
| [`17-privacy-blocked-mobile.png`](17-privacy-blocked-mobile.png) | Mobile Privacy Inspector blocked decision: FORBIDDEN_FIELD reason and no capture. |
| [`18-audit-trace-mobile.png`](18-audit-trace-mobile.png) | Mobile Audit Trail correlation trace for the allowed replay run. |
| [`19-benchmark-evidence-mobile.png`](19-benchmark-evidence-mobile.png) | Mobile Benchmark & Security Lab: stored mock/replay arms evidence with live: BLOCKED labels. |
| [`20-security-controls-mobile.png`](20-security-controls-mobile.png) | Mobile stored ST-01–ST-16 negative-control matrix; demo mode disables new runs. |

## Reproduce

```bash
make demo-up          # isolated pvcfo-demo project, 127.0.0.1:28000
make demo-seed        # imports P10 and seeds mock/replay privacy evidence
node tests/e2e/rc4-demo.mjs
```

The script logs in with the documented public demo credential, reads only
stored evidence, runs the deterministic local Scenario Lab calculation, and
never uploads a file, starts a live provider or runs benchmark/security
writes. To target the public tunnel, set `RC4_BASE_URL=... RC4_MODE=public`.
The legacy `RC3_*` environment names are also accepted.

## Caveats

* These are viewport captures, not full-page scrolls; long pages are shown by
  scrolling to the relevant section. Every image is exactly 1440 x 900 or
  390 x 844.
* The demo is a single shared synthetic workspace. Browser session cookies and
  CSRF are isolated per context, but there is no per-visitor workspace
  isolation or per-session reset.
* The demo login is public by design. Do not put real financial data in it.
* The allowed replay capture is the already-masked typed DTO. It is labelled
  `mock/replay`, `AUTHORIZED LOCAL VIEW` and `DEMO · MASKED ONLY`; no headers
  or raw request body are returned.
* The benchmark and ST control screens show **stored** evidence. They do not
  demonstrate live network blocking or live provider quality.
* The public demo URL is an ephemeral Cloudflare Quick Tunnel and must not be
  promoted as a durable deployment. Use `make demo-up` for the local fallback.
