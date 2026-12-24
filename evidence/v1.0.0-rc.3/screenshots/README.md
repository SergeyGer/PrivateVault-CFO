> Evidence-bundle copy. Canonical documentation version: `docs/screenshots/rc3/README.md`.

# v1.0.0-rc.3 real-demo screenshots (AC-11)

**Status: produced and verified on 2026-12-24 UTC.** This is the first screenshot
set captured from the **real isolated synthetic demo stack** (`pvcfo-demo`
Compose project, API/UI served at `http://127.0.0.1:28000`). It is not the
`apps/web/mock` dev mock.

The earlier 19 PNGs in the parent directory remain the historical rc.1
dev-mock reference set and are not release evidence. This `rc3/` directory
contains 22 PNGs at exact viewport sizes:

* **Desktop:** 1440 x 900 (10 screens + one extra allowed-payload body view).
* **Mobile:** 390 x 844 (10 screens + one extra allowed-payload body view).

## Provenance

| Item | Value |
| --- | --- |
| Target release | `v1.0.0-rc.3` |
| Running API/package version | `1.0.0rc2` (version-label bump is a Lead/rc.3 task) |
| Git baseline | `86a74f7e24218f10043d794e78651232190a018e` on `main` plus uncommitted rc.3 worktree changes (`dirty=true`, `102` changed/untracked paths) |
| Worktree diff digest (at capture) | `1bac5677bcedbc663dd2a5238d26b4b5c1bffca0737a59c8e874e3a5d991d8a5` |
| Demo project | Compose project `pvcfo-demo`, separate named volumes, ports 28000-28002 |
| API image | `pvcfo-api:local` `sha256:c755feaddf697e12df018510cf78e2f3a80dbd44f82848b95f816498650a3277` (built 2026-12-24T14:22:20.245949551+01:00) |
| Dataset | Synthetic corpus v1, profile **P10**, `as_of=2026-12-22` |
| Provider | `mock/replay`; live cloud disabled; demo mode enabled |
| Auth | Dedicated public demo credential (`demo`), not the private `.env` login. The password is not shown or pre-filled in any screenshot. |
| Capture harness | `tests/e2e/rc3-demo.mjs` (sha256 `94b0e03ea623b31fe6b4fd1670a368215c2947794da76ccd3ff5c645c6b8952a`) |

Core files in the running API image (`pvcfo/api/routes/privacy.py`,
`pvcfo/demo/seed.py`, `pvcfo/privacy/risk_thresholds.json`) hashed equal to the
host source at capture time. The image was built from the current rc.3
worktree; any later material UI/security code change should trigger a recapture
and re-record (AC-12).

## What is in the demo

* Reconciled P10 synthetic finances: 28 accounts, 955 transactions, 100
  documents/imports, 5 holdings and 3 goals; 100 statement/receipt imports
  completed and 470 outbox items processed in the seed run.
* A seeded **allowed** mock/replay hybrid decision: `8406b4d603a8481681bc15acd2c4e509`
  (`RESPONSE_VALIDATED`, provider `mock`, intent
  `spending_summary`). Its capture is the typed DTO only; headers and
  `body_raw` are not exposed by the demo API.
* Two seeded **blocked** mock/replay decisions: `demo-replay-blocked-forbidden-field`
  (`FORBIDDEN_FIELD`) and `demo-replay-blocked-missing-consent`
  (`CONSENT_MISSING`). They were refused before any provider call and have no
  capture.
* A local audit trace for the allowed run with the hash chain valid at capture.
* Stored benchmark report: label `mock/replay`, live status `BLOCKED`
  (generated 2026-12-24T13:06:13Z). This is replay evidence, not a
  live-provider or live-network-blocking claim.
* Stored ST-01–ST-16 security-control evidence read from the repository
  evidence directory; the shown evidence release is **v1.0.0-rc.2**
  (2026-12-23T09:43:20Z).
  The demo disables new benchmark/security runs. A later rc.3 release-label bump
  should refresh this view if rc.3 controls are produced.

## Acceptance results

All checks in `evidence/v1.0.0-rc.3/screenshots/local-acceptance.json` passed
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
are in `evidence/v1.0.0-rc.3/screenshots/`. Public-tunnel acceptance is in
`evidence/v1.0.0-rc.3/public-demo/`.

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
make seed-demo        # imports P10 and seeds mock/replay privacy evidence
node tests/e2e/rc3-demo.mjs
```

The script logs in with the documented public demo credential, reads only
stored evidence, runs the deterministic local Scenario Lab calculation, and
never uploads a file, starts a live provider or runs benchmark/security
writes. To target the public tunnel, set `RC3_BASE_URL=... RC3_MODE=public`.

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
