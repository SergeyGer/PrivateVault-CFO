# Public synthetic demo acceptance (AC-11)

**Status: completed on 2026-12-24 UTC.** The isolated `pvcfo-demo` synthetic
demo was exposed through a **Cloudflare Quick Tunnel** and exercised from the
public HTTPS URL with Playwright on desktop (1440 x 900) and mobile (390 x 844).

| Item | Value |
| --- | --- |
| Public URL | [https://soonest-locale-path-robertson.trycloudflare.com](https://soonest-locale-path-robertson.trycloudflare.com) |
| URL type | Cloudflare Quick Tunnel (`trycloudflare.com`), ephemeral, no uptime guarantee |
| Tunnel kept running at report time | yes (process 1564326) |
| Tunnel command | `cloudflared tunnel --url http://127.0.0.1:28000 --no-autoupdate --edge-ip-version 4 --protocol http2` |
| VPS / firewall changes | none |
| Acceptance window | 2026-12-24T15:17:29.236Z to 2026-12-24T15:19:42.351Z (UTC) |
| Target release | `v1.0.0-rc.3` |
| API/package version | `1.0.0rc2` |
| Git baseline | `86a74f7e24218f10043d794e78651232190a018e` plus uncommitted rc.3 worktree changes |
| Demo project | Compose project `pvcfo-demo`, synthetic corpus v1 profile P10 |
| Provider / mode | `mock/replay`; `local_only`; `demo_mode=true`; live cloud disabled |
| Login | Documented public synthetic demo credential, not the private `.env` login; no credentials in evidence |

## Acceptance result

The same acceptance harness used for the local isolated demo passed for both
desktop and mobile. It recorded **22 screenshots**, **zero browser console
errors** and **zero page errors**.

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

Independent curl checks are in [`http-checks.json`](http-checks.json) (14
checks; 401 for anonymous data routes, 403 `DEMO_RESTRICTED` for demo-guarded
writes, 403 `CSRF_INVALID` for a missing CSRF header, 200 after login, and 401
for a second cookieless client). The exact public response headers are in
[`public-response-headers.txt`](public-response-headers.txt).

### Access restrictions and session isolation

* Unauthenticated `GET /v1/overview` and `GET /v1/privacy/decisions` return 401
  `AUTH_REQUIRED` and no ledger/decision data. An unauthenticated session
  response has no workspace.
* A second browser context / cookieless client does not inherit the first
  client's session and is denied with 401.
* The session cookie is HttpOnly, SameSite=Lax; the CSRF cookie is intentionally
  readable by the UI and writes require the matching `X-CSRF-Token` header.
* `POST /v1/benchmarks/run`, `POST /v1/imports`, `POST /v1/market/refresh` and
  Strict Hybrid advice all return 403 `DEMO_RESTRICTED` after login.
* **Limitation:** all authenticated visitors share the single seeded P10
  workspace. Per-visitor workspace isolation and per-session reset are not
  implemented. Login cookies are stateless HMAC tokens; logout clears cookies
  client-side and there is no server-side denylist.

### Allowed / blocked payloads and decision trace

* One allowed mock/replay decision (`8406b4d603a8481681bc15acd2c4e509`) was
  seeded through the real compiler + gateway flow with the deterministic mock
  provider. Its capture is the masked typed DTO only:
  `dominant_category`, `horizon_months`, `intent`, `net_savings_band`,
  `schema_version`, `spending_pace_band`. No forbidden field was present, and
  the demo API returns zero headers and no `body_raw`.
* Two blocked decisions were seeded: `demo-replay-blocked-forbidden-field`
  (`FORBIDDEN_FIELD`, attempted extra field `merchant`) and
  `demo-replay-blocked-missing-consent` (`CONSENT_MISSING`). Neither has a
  capture; the gateway denied them before any provider call.
* The allowed run's local audit trace has `chain_valid=true`, `run_state`
  `RESPONSE_VALIDATED`, gateway state `RESPONSE_VALIDATED`, and the events
  `advice.run_started`, `advice.gateway_decision`, `advice.run_completed`.
* The Scenario Lab was changed with the golden preset and recomputed locally:
  baseline ending cash 50,400.00, stress ending cash 21,900.00, cash positive
  through the horizon.
* Stored benchmark evidence is labelled `mock/replay` with `live: BLOCKED`.
  Stored ST-01–ST-16 negative controls show 16 PASS, 0 FAIL at capture time;
  the displayed controls evidence release is `v1.0.0-rc.2` (see limitations).

## Public demo isolation

The public demo is the isolated `pvcfo-demo` Compose project, not the private
stack: separate project, named volumes and ports (127.0.0.1:28000-28002,
Qdrant 26333). The Makefile starts only postgres, qdrant, api, masking-api,
privacy-gateway and port-relay; n8n and the egress proxy are not part of it.
`docker-compose.demo.yml` forces demo mode/local-only/mock, uses a dedicated
public demo login, a dedicated demo masking salt (not the private stack salt),
blanks provider keys, and mounts stored security evidence read-only. The cloud
tunnel intentionally configures no VPS firewall changes; host firewall remains
unapplied.

## Screenshots

22 public-URL screenshots are in [`screenshots/`](screenshots/) and listed in
[`screenshots/manifest.json`](screenshots/manifest.json) with captions,
viewports, hashes and timestamps. The acceptance JSON also embeds the image
inventory and SHA-256 values.

- `01-login-desktop.png`
- `02-overview-desktop.png`
- `03-statement-desktop.png`
- `04-reconciliation-desktop.png`
- `05-scenario-desktop.png`
- `06-privacy-allowed-desktop.png`
- `06b-privacy-allowed-body-desktop.png`
- `07-privacy-blocked-desktop.png`
- `08-audit-trace-desktop.png`
- `09-benchmark-evidence-desktop.png`
- `10-security-controls-desktop.png`
- `11-login-mobile.png`
- `12-overview-mobile.png`
- `13-statement-mobile.png`
- `14-reconciliation-mobile.png`
- `15-scenario-mobile.png`
- `16-privacy-allowed-mobile.png`
- `16b-privacy-allowed-body-mobile.png`
- `17-privacy-blocked-mobile.png`
- `18-audit-trace-mobile.png`
- `19-benchmark-evidence-mobile.png`
- `20-security-controls-mobile.png`

## Known limitations

- Public demo uses replay/mock evidence only. It does not run live cloud calls, benchmark runs, security-lab runs, market refresh or uploads, and it does not claim to demonstrate live network blocking.
- The browser sessions are isolated by cookie/CSRF per context, but all visitors share the single seeded synthetic demo workspace. Per-visitor data isolation and per-session reset are not implemented.
- The stored benchmark report is mock/replay; the stored ST-01–ST-16 security controls shown by the demo are read from the repository evidence directory. The evidence release is recorded in privacy/evidence data.
- The demo login is a public synthetic-demo credential, not a private operator credential; the demo is not intended for real financial data.
- Session cookies are stateless HMAC tokens. Logout clears browser cookies; no server-side session denylist is implemented.
- The public tunnel URL is a Cloudflare quick tunnel and is ephemeral; it should not be treated as a permanent deployment.
- The static capture body is the already typed/masked mock-replay request. Authorization headers are not exposed.

Additional context:

* The open URL is an ephemeral quick tunnel, not a reviewed VPS/reverse-proxy
  deployment. If it is no longer reachable, this evidence still records the
  URL, timestamps, checks and screenshots that were captured while it was live.
* The demo does **not** claim real network blocking. It is replay/mock-only;
  stored benchmark/security evidence is displayed read-only and new runs are
  blocked. The separate live synthetic-provider evidence is in
  [docs/benchmark-live.md](../../../docs/benchmark-live.md) and
  `evidence/v1.0.0-rc.2/benchmark-live/`.
* The public demo login is public by design and must never be used for real
  financial data. The repository URL `https://github.com/SergeyGer/PrivateVault-CFO`
  is public and was verified on 2026-12-24; its rc.3 content push is a Lead
  action.

## Evidence files

* [`acceptance.json`](acceptance.json) — full desktop/mobile acceptance data,
  timestamps, URL, checks, limitations, session-isolation summary.
* [`http-checks.json`](http-checks.json) — independent curl checks.
* [`public-response-headers.txt`](public-response-headers.txt) — public HTTP
  response headers (CSP, Cloudflare edge headers).
* [`screenshots/manifest.json`](screenshots/manifest.json) — image manifest
  with captions and hashes.
* [`checksums.sha256`](checksums.sha256) — SHA-256 for this bundle.

## Reproduce

```bash
make demo-up
make seed-demo
cloudflared tunnel --url http://127.0.0.1:28000 --no-autoupdate --edge-ip-version 4 --protocol http2
# copy the printed https://*.trycloudflare.com URL, then:
RC3_BASE_URL=<public-url> RC3_MODE=public node tests/e2e/rc3-demo.mjs
```

The tunnel is an ephemeral external exposure of the local synthetic demo; stop
it with `kill <cloudflared-pid>` when finished.
