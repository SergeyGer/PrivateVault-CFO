# Public synthetic demo acceptance (AC-11)

**Status: completed on 2026-12-25 UTC.** The isolated `pvcfo-demo` synthetic
demo (rebuilt from the v1.0.0-rc.4 release-candidate worktree) was exposed
through a **Cloudflare Quick Tunnel** and exercised from the public HTTPS URL
with Playwright on desktop (1440 x 900) and mobile (390 x 844).

| Item | Value |
| --- | --- |
| Public URL | [https://contests-namespace-indoor-timely.trycloudflare.com](https://contests-namespace-indoor-timely.trycloudflare.com) |
| URL type | Cloudflare Quick Tunnel (`trycloudflare.com`), ephemeral, no uptime guarantee |
| Tunnel kept running at report time | yes (cloudflared process 2733416; local upstream `http://127.0.0.1:28000`) |
| Tunnel command | `cloudflared tunnel --url http://127.0.0.1:28000 --no-autoupdate --edge-ip-version 4 --protocol http2` |
| VPS / firewall changes | none |
| Acceptance window | 2026-12-25T07:08:22Z to 2026-12-25T07:10:37Z (UTC) |
| Target release | `v1.0.0-rc.4` |
| API/package version | `1.0.0rc4` |
| Frontend meta | `1.0.0-rc.4` |
| Container image labels | `org.opencontainers.image.version=1.0.0-rc.4`, revision `3501e4aac911c8338d37d2146372ad36ee5e5627+rc4-worktree` |
| Git baseline | `3501e4aac911c8338d37d2146372ad36ee5e5627` plus uncommitted rc.4 worktree changes (`dirty=true`, 122 changed/untracked paths) |
| Demo project | Compose project `pvcfo-demo`, synthetic corpus v1 profile P10 |
| Provider / mode | `mock/replay`; `local_only`; `demo_mode=true`; live cloud disabled |
| Login | Documented public synthetic demo credential, not the private `.env` login; no credentials in evidence |

The public demo is the isolated `pvcfo-demo` Compose project, not the private
stack: separate project, named volumes and ports (127.0.0.1:28000-28002,
Qdrant 26333). The Makefile starts only postgres, qdrant, api, masking-api,
privacy-gateway and port-relay; n8n and the egress proxy are not part of it.
`docker-compose.demo.yml` forces demo mode/local-only/mock, uses a dedicated
public demo login, a dedicated demo masking salt (not the private stack salt),
blanks provider keys, and mounts stored security evidence read-only. The
isolated demo app and gateway databases were reset and re-seeded from the
synthetic P10 corpus after the rc.4 image rebuild; the demo salt and public
demo credential were preserved.

## Acceptance result

The acceptance harness passed for both desktop and mobile, recording **22
public-URL screenshots**, **zero browser console errors** and **zero page
errors**.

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

Independent HTTP checks are in [`http-checks.json`](http-checks.json) (16
checks; 401 for anonymous data routes, 403 `DEMO_RESTRICTED` for benchmark,
import, hybrid-advice, security-controls and market-refresh writes, 403
`CSRF_INVALID` for a missing CSRF header, 200 after login, and 401 for a second
cookieless client). The exact public response headers are in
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

* One allowed mock/replay decision (`3e0ebc56f5f04adbacb127ca842c6999`) was
  seeded through the real compiler + gateway flow with the deterministic mock
  provider. Its capture is the masked typed DTO only:
  `dominant_category`, `horizon_months`, `intent`, `net_savings_band`,
  `schema_version`, `spending_pace_band`. No forbidden field was present, and
  the demo API returns zero headers and no `body_raw`.
* Two blocked decisions were seeded: `demo-replay-blocked-forbidden-field`
  (`FORBIDDEN_FIELD`, attempted extra field `merchant`) and
  `demo-replay-blocked-missing-consent` (`CONSENT_MISSING`). Neither has a
  capture; the gateway denied them before any provider call.
* The allowed run's local audit trace has `chain_valid=true` (309 chain
  events), `run_state` `RESPONSE_VALIDATED`, gateway state
  `RESPONSE_VALIDATED`, and the events `advice.run_started`,
  `advice.gateway_decision`, `advice.run_completed`.
* The Scenario Lab was changed with the golden preset and recomputed locally;
  the baseline/stress comparison and positive cash path were verified.
* Stored benchmark evidence is labelled `mock/replay` with `live: BLOCKED`
  (generated 2026-12-25T06:28:06Z). Stored ST-01–ST-16 negative controls show 16
  PASS, 0 FAIL; the displayed controls evidence release is **v1.0.0-rc.4**
  (generated 2026-12-24T17:46:24Z).

## Screenshots

22 public-URL screenshots are in [`screenshots/`](screenshots/) and listed in
[`screenshots/manifest.json`](screenshots/manifest.json) with captions,
viewports, hashes and timestamps. The acceptance JSON also embeds the image
inventory and SHA-256 values.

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
  is public and was verified on 2026-12-24; its rc.4 content push is a Lead
  action.
* The demo is a local fallback when the tunnel is down: `make demo-up` and
  `make seed-demo`, then open `http://127.0.0.1:28000`.

## Evidence files

* [`acceptance.json`](acceptance.json) — full desktop/mobile acceptance data,
  timestamps, URL, checks, limitations, session-isolation summary.
* [`http-checks.json`](http-checks.json) — independent HTTP checks.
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
RC4_BASE_URL=<public-url> RC4_MODE=public node tests/e2e/rc4-demo.mjs
RC4_BASE_URL=<public-url> RC4_MODE=public python3 tests/e2e/rc4_public_checks.py
```

The tunnel is an ephemeral external exposure of the local synthetic demo; stop
it with `kill <cloudflared-pid>` when finished.
