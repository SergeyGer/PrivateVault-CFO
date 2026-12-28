# Security Final Review — four CodeQL categories and VPS network exposure

> **Historical v1.0.0 security review.** Current v1.0.1 state: [security triage](security-triage-v1.0.1.md) — CodeQL 8 open → 0; Dependabot 0; secret scanning 0. Some v1.0.0-era network/alert notes are historical.

**Date:** 2026-12-25 · **Scope:** release-finalization review requested by the
owner. **Budget:** $0; no paid calls, no OpenRouter guardrail changes, no
Management Key, no host firewall changes. Evidence:
`evidence/v1.0.0-rc.4/security/final_review.json`.

## 1. CodeQL findings reviewed

At review start, 21 CodeQL alerts were open. The four requested categories were
reviewed individually; alerts were **not** dismissed merely because they were
pre-existing. Two SHA-256 "weak hashing" alerts on key-fingerprint equality
(alert 2 in `verify_openrouter_privacy.py`, alert 22 in
`verify_openrouter_models.py`) were dismissed as false positives: SHA-256 is a
non-secret equality fingerprint, not password storage, and the key value is
never stored.

| Finding | Severity (CodeQL) | Component / runtime reachability | Exploitability & privacy impact | Disposition |
| --- | --- | --- | --- | --- |
| **range-server path-injection** (18–21 rc.4; 3–6 rc.3 historical) | High (error) | `evidence/.../video/range-server.py` — temporary public review helper on `127.0.0.1:28100`, exposed only via an ephemeral Quick Tunnel; not part of the app, API, containers or CI. Serves only `docs/video` public assets. | Before fix, URL path was resolved and prefix-checked to `docs/video`; no symlinks and `urlparse` does not decode; no working traversal found, but the pattern is fragile. If bypassed, only public video assets under `docs/video` could be read — no credentials, app data or evidence tree. | **FIXED in rc.4:** constant allowlist of 10 public files, no arbitrary path, rejects traversal/encoded traversal/symlink/unlisted names. Regression: `tests/security/test_final_security_review.py::test_range_server_allowlist_rejects_traversal`; local traversal/encoded traversal return 404. rc.3 historical copy intentionally unchanged to preserve historical checksums; it is not running. |
| **mock-api logging** (17) | High (error) | `apps/web/mock/mock-api.mjs` — DEV-ONLY mock API (loopback:8010; never imported by the app/build, never shipped). Public demo uses the FastAPI demo API, not this mock. | Only a local developer console could read the dev mock password (default `vault-demo` or `MOCK_PASSWORD`); it is a synthetic dev credential, not an account/OpenRouter/financial secret. No real data or paid API. | **FIXED:** startup log prints only the username and says the password is configured via `MOCK_PASSWORD`. Regression: `test_mock_api_does_not_log_login_password`; `node --check` passes. |
| **detector ReDoS** (15, 16) | Warning | `pvcfo/masking/detectors.py` — production masking path; untrusted statement/PDF text reaches it. | A crafted long input could cause regex backtracking and CPU consumption (availability/DoS); no confidentiality impact, no masking bypass. Canary regex was unbounded; account negative-label regex ran on a 48-char slice. | **FIXED:** bounded unambiguous canary regex (`CANARY-PII-` + 1..64 chars) and manual bounded `_account_negative_label` suffix helper replacing the polynomial regex. Regression: `test_detector_canary_and_account_checks_are_linear` (behavior + timing); masking/synthetic tests pass. |
| **dev-static logging** (14) | High (error) | `scripts/dev_static_checks.py` — CI/dev static secret scan; not deployed. | Failure output prints file/line/rule label, not secret values; CodeQL over-approximated possible taint. No known credential-printing path. | **FIXED (defence in depth):** `fail()` runs every message through `redact_secret_values()` (provider-token-shaped values → `[REDACTED]`). Regression: `test_dev_static_failure_output_redacts_tokens`; `dev_static_checks.py` still 6/6 PASS. |

**CodeQL rescan results (after finalization commit `d9d4922`):** rc.4
range-server alerts **18–21 closed**; detector alerts **15–16 closed**. Two
follow-up alerts were opened on the new lines: **24** (mock API: the log still
interpolated the env-derived username) and **23** (dev-static: CodeQL still
reads the `fail()` parameter as secret-tainted). Alert 24 was fixed by making
all mock startup logs fully static (no env values interpolated) and by
extending the regression test; the rescan after `b6a1df9` **closed alert 24**.
Alert 23 was dismissed as a reviewed false positive: `fail()` receives only rule
labels, file paths/lines and exception text — never a credential value — and all
output is additionally passed through `redact_secret_values()` with a regression
test. These were not dismissed merely because they were pre-existing.

**Final open CodeQL set (12 alerts, all outside the reviewed rc.4 categories):**
bootstrap-n8n clear-text storage/logging (`7`, `8`, `13`), synthetic-corpus
clear-text storage (`9`–`12`), historical rc.3 range-server (`3`–`6`),
egress-proxy probe insecure TLS (`1`). No open alert remains for the rc.4
range-server, mock API, detector ReDoS or dev-static categories; alerts `2`,
`22` and `23` are dismissed false positives. A separate triage of the remaining
12 is recommended and is not claimed complete here.

The rc.3 historical `range-server.py` copy keeps alerts 3–6 because it is
immutable historical evidence and is not running; do not run it. Other
pre-existing alerts outside the requested four categories were **not** reviewed
or auto-dismissed: bootstrap-n8n/synthetic clear-text storage/logging
(7–13), egress-proxy probe insecure TLS (1), and SHA-256 fingerprint false
positives (2, 22; dismissed as false positives). A separate triage is
recommended; this review does not claim the whole CodeQL backlog is closed.

## 2. VPS network exposure — read-only check

Method: `ss -lntup`, `docker ps`, Docker network inspect, UFW/nft/iptables
status, loopback/health checks and external-IP port checks from the host. **No
firewall, routing, port or firewall configuration was changed.** No public IP
is published in this document.

* **Host firewall:** UFW is **active** (pre-existing): default incoming deny,
  default outgoing allow, allowed inbound TCP **22 only** (v4/v6). The project's
  optional nftables host template was **not** applied; earlier "host firewall
  not applied" statements refer to that project template, not to UFW.
* **Public listeners:** SSH `0.0.0.0:22` / `[::]:22` only. External-IP checks on
  ports 8000, 28000, 28100, 5678, 6333 and 11434 were **closed**.
* **Loopback-only services:** API 8000, masking 8001, gateway 8002, n8n 5678,
  Qdrant 6333, Ollama 11434, demo API/masking/gateway 28000–28002, demo
  n8n/Qdrant 25678/26333, video review 28100 and internal harness/tunnel
  control listeners — all bound to `127.0.0.1` (or `[::1]`).
* **Docker:** all published project/demo ports use `127.0.0.1` loopback
  bindings via the port-relay; Postgres/Qdrant/internal services are not
  published. `pvcfo-net`/`pvcfo-demo_pvcfo-net` are `internal=true`; only the
  port-relay is attached to the non-internal edge network.
* **Public exposure intentionally created for review:** two Cloudflare Quick
  Tunnels — demo (→127.0.0.1:28000) and video review (→127.0.0.1:28100).
  They are unauthenticated public HTTP(S) endpoints and ephemeral; stop them
  when owner acceptance ends. No other service is reachable through them.
* **Demo isolation:** public demo gateway has **no OpenRouter key**
  (`OPENROUTER_API_KEY` empty, length 0), `PVC_FO_LIVE_CLOUD_ENABLED=false`,
  provider `mock`, `demo_mode=true`; anonymous API requests return 401
  `AUTH_REQUIRED`; root serves the login SPA; demo guards restrict
  benchmark/import/security-controls/hybrid; only synthetic P10 data is present.
  Public demo therefore provides **no paid OpenRouter access and no real
  financial data**.
* **Local non-demo stack:** its privacy-gateway holds the OpenRouter key with
  `live_cloud_enabled=true` from local configuration; all its ports are
  loopback-only and it is not exposed through the demo tunnel. No inference
  calls were made in this stage.

## 3. Tests executed

`tests/security/test_final_security_review.py` (new), `tests/security/test_openrouter_privacy.py`,
`tests/security/test_openrouter_models.py`, masking/synthetic unit suites,
`scripts/dev_static_checks.py` 6/6, `ruff check .` (Python scope), `node --check`
on the mock API. Full CI runs on the finalization commit.

## 3b. v1.0.0 stable release triage

The 12 alerts remaining at Release Finalization were classified per alert
(severity, reachability, impact, decision) in
[security-triage-v1.0.0.md](security-triage-v1.0.0.md). Egress-probe TLS
(alert 1) and bootstrap-n8n logging/secret-write handling (alerts 13, 7, 8)
were fixed with regression tests and **closed on the v1.0.0 rescan**; alerts
2/22/23 are reviewed false positives and 24 closed earlier. **8 open alerts
remain, all synthetic/test (9–12) or immutable rc.3 historical (3–6); no open
alert on release runtime code.** Deferred items are tracked in
[Issue #18](https://github.com/SergeyGer/PrivateVault-CFO/issues/18).

## 4. Residual risks / limitations

* Review server is unauthenticated by design for public review assets; stop it
  after acceptance.
* rc.3 historical range-server copy and synthetic/test corpus alerts remain
  (8 total at v1.0.0; see triage); do not run the rc.3 helper. No open alert
  remains on release runtime code.
* Public demo is a shared synthetic workspace without per-visitor isolation or
  session reset (documented limitation); it never has the paid key.
* Quick-tunnel URLs are ephemeral; SSH remains the only public service under
  UFW.
