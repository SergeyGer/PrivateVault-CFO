# Final Security Triage — remaining CodeQL alerts (v1.0.0)

**Date:** 2026-12-25 · **Scope:** limited classification of the 12 CodeQL alerts
open at Release Finalization (owner-approved). **No artificial zero-alert
target**; alerts remain open where the risk is accepted/documented and tracked
in the post-v1.0.0 roadmap ([Issue #18](https://github.com/SergeyGer/PrivateVault-CFO/issues/18)).
No paid calls/resources, no OpenRouter guardrail changes, no host firewall
changes.

## Classification

| Alert(s) | Rule / CodeQL severity | Component & reachability | Potential impact | Decision / action |
| --- | --- | --- | --- | --- |
| **1** | `py/insecure-protocol` — high | `infra/egress-proxy/probe.py` — stdlib probe run only in the isolated egress test/lab containers, not in the release runtime, not in the API/gateway image. | Probe could negotiate legacy TLS if it were pointed at a legacy endpoint; it reads no application secrets and only reports blocked/allowed metadata. | **Fixed in v1.0.0:** `_https_context()` explicitly sets `minimum_version=TLSv1_2`, retains certificate verification (`CERT_REQUIRED`) and hostname checking; regression test `test_probe_https_context_requires_modern_tls`. Expected to close on rescan. |
| **13** | `py/clear-text-logging-sensitive-data` — high | `scripts/bootstrap_n8n.py` — operator-only bootstrap script, loopback n8n; not a release service. | Message previously interpolated the key label/path near the raw API key; CodeQL over-approximated, but the key itself was not printed. | **Fixed in v1.0.0:** log line is now static (“n8n API key stored … owner-only permissions”); regression test asserts the key is not in stdout. Expected to close. |
| **7, 8** | `py/clear-text-storage-sensitive-data` — high | `scripts/bootstrap_n8n.py` — bootstrap must persist the n8n API key/secret material to `.env` and the local key file by design; `.env` and the key file are ignored and local; no release runtime reachability. | Local credential disclosure only if the host/account is already compromised; n8n is loopback-only; no OpenRouter key or financial data involved. | **Hardened:** secret-bearing files are created with mode 0600 *before* content is written (owner-only temp file; no world-readable race), key file is 0600, atomic replacement preserved; regression tests `test_update_env_file_creates_private_file` / `test_create_api_key_is_private_and_not_logged`. **Accepted residual:** clear-text local persistence is intentional for bootstrap; OS-keychain/encrypted-store replacement deferred to roadmap. Alerts remain open by design. |
| **3–6** | `py/path-injection` — high | `evidence/v1.0.0-rc.3/video/range-server.py` — immutable historical rc.3 evidence, not running; served only public `docs/video` assets; rc.4 copy replaced by a constant 10-file allowlist with traversal tests. | If run, path handling is the old prefix-check pattern; no credentials/app data in `docs/video`; no current exposure. | **No change (historical preservation):** rc.3 evidence/tag kept unchanged; **do not run the rc.3 helper**. Documented and deferred to roadmap/next cleanup. Not a v1.0.0 runtime component. |
| **9–12** | `py/clear-text-storage-sensitive-data` — high | `pvcfo/synthetic/{common,generate,pdf}.py` — synthetic/test-only corpus writers; no production API route imports them for real statement storage; data is synthetic CANARY PII deliberately generated for tests/benchmarks. | Writing synthetic PII fixtures to disk is the intended purpose; no real customer data, no credentials; exposure limited to local test artifacts. | **Accepted (test-only)** — classify as synthetic/test fixtures, not a release vulnerability. Optional cleanup (dedicated allowlist/test utility) deferred to roadmap. Alerts remain open; not auto-dismissed. |
| **2, 22** | `py/weak-sensitive-data-hashing` — warning | Key-fingerprint equality only. | None; SHA-256 is a non-secret equality fingerprint, not password storage. | **Dismissed false positive** (alerts 2/22). |
| **23** | `py/clear-text-logging-sensitive-data` — high | `scripts/dev_static_checks.py` — CI static scan. | No secret value is ever passed to `fail()`; output is rule label/path/exception text and additionally redacted via `redact_secret_values()`; regression test. | **Dismissed reviewed false positive** (alert 23). |
| **24** | `js/clear-text-logging` — high | `apps/web/mock/mock-api.mjs` — DEV-ONLY mock, not shipped. | Startup logs interpolated env-derived values. | **Fixed and closed:** all startup logs are static; regression test asserts no `${...}` interpolation. |

## Result at v1.0.0

* **No substantial vulnerability in the release configuration** was found in the
  remaining set; the two actionable items (egress probe TLS, bootstrap log) are
  fixed with regression tests.
* **Final CodeQL state after the v1.0.0 rescan (commit `e59b75e0`): 8 open
  alerts**, all synthetic/test (9–12) or immutable rc.3 historical (3–6); no
  open alert on release runtime code. Alerts 1, 7, 8 and 13 are fixed and
  closed. Final state is recorded in the release report/Issue #8.
* Remaining alerts are test/synthetic/historical components; they are documented here, linked to
  [Issue #18](https://github.com/SergeyGer/PrivateVault-CFO/issues/18), and are
  **not** claimed closed.
* No secrets were printed or committed in this triage; no host firewall,
  OpenRouter guardrail, Management Key or paid resources were touched.
