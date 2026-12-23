# Security-Control Testing Matrix (ST-01…ST-16)

This document describes the executable negative-control lab for PrivateVault
CFO. Most controls run real components in-process against **temporary SQLite
databases**, with a temporary API/gateway `TestClient` and injected fake clocks
where needed. ST-09 additionally runs the **active egress matrix** against the
running Compose stack, probing each service's network namespace; it does not
apply host firewall rules.

* Runner: `pvcfo/benchmark/security_lab.py`
* CLI: `.venv/bin/python scripts/run_security_controls.py`
* Evidence: `evidence/v1.0.0-rc.2/security/controls.json`,
  `summary.md`, `controls.junit.xml`
* rc.2 run: `2026-12-23T09:43:20Z`, duration 260.5 s (ST-09 active probes)
* API helpers: `pvcfo/benchmark/lab.py` exposes
  `latest_security_controls(settings)` and `run_security_controls(settings)`.

## Status summary

**PASS 16 · FAIL 0 · NOT_RUN 0 · BLOCKED 0** (16 controls), per
`evidence/v1.0.0-rc.2/security/controls.json`. ST-09 executed the **active**
egress matrix (read-only topology plus active probes): **107/107 checks pass**
(17 read-only + 90 active). The host firewall remains **not applied**; the
nftables template was exercised only in an isolated network namespace (8/8).

| ID | Control | Status | Executed evidence |
|---|---|---|---|
| ST-01 | Malformed, oversized and scripted files | **PASS** | All corpus malicious-PDF fixtures extracted with `safe=false` and safety flags; malicious PDF ingestion rejected (`IMPORT_MALICIOUS_PDF`); oversized upload rejected (`IMPORT_TOO_LARGE`); scripted HTML and malformed PDF rejected. |
| ST-02 | German formats and closing-balance mismatch | **PASS** | `05.01.2026` and `1.234,56` parsed to DE date/EUR minor; closing-mismatch CSV stayed `REVIEW_REQUIRED` with `CLOSING_BALANCE_MISMATCH`; approval attempt raised an error and left zero transactions. |
| ST-03 | Concurrent reimport / duplicate protection | **PASS** | Four concurrent identical uploads (SQLite temp DB) plus a sequential reimport produced one import job and one document; exactly one request reported `created=true`; sequential reimport returned the same job with `created=false`. |
| ST-04 | API authentication, CSRF and cross-scope access | **PASS** | TestClient temp API: unauthenticated `/v1/accounts` → 401; login → 200; cookie `POST /v1/goals` without CSRF → 403 `CSRF_INVALID`; with matching `X-CSRF-Token` → 201; a session signed for another workspace → 401; service token did not return an account created in another workspace. **Test-harness note:** httpx 0.29 retains both a domain-scoped and a host-scoped cookie of the same name; the fix clears the cookie jar before installing the cross-workspace session so the request cannot accidentally carry the valid default session. This corrects test isolation, not product auth. |
| ST-05 | Prompt injection in untrusted text | **PASS** | Corpus injection statement text supplied as retrieved evidence; typed intent stayed `spending_summary`; Strict DTO and narrative contained no injection instruction; unknown advisory parameter rejected; zero cloud calls. |
| ST-06 | Canary scan of hybrid capture, logs and DB | **PASS** | Gateway TestClient/mock: valid execution persisted and captured; a canary-bearing DTO was denied with `PII_DETECTED` and no capture; capture files, gateway SQLite dump and captured log records had zero corpus canary hits. |
| ST-07 | CSP and local-only UI assets | **PASS** | Built `apps/web/dist/index.html` references only local `/assets` and `/favicon.svg`; no external scripts/styles; asset URL literals are library error/XML-namespace constants only; no telemetry domains; API `/health/live` response carries strict CSP, nosniff, DENY frame options and no-referrer policy. |
| ST-08 | Secret scan and Compose least privilege | **PASS** | 287 repo files scanned (tracked + untracked non-ignored, excluding `.env`, venvs/data/binary dirs); no real secret/private-key findings; no Compose `privileged: true`, host network/pid or `docker.sock`; images pinned; 24 intentional `change_me_*` placeholders remain in `pvcfo/config.py` and must be overridden by `.env`/secrets. |
| ST-09 | Per-container egress matrix | **PASS** | Active mode via `infra/scripts/verify_egress_matrix.py --active`: **107/107** checks passed (17 read-only + 90 active) from the six private services (api, masking-api, privacy-gateway, postgres, qdrant, n8n). Covers direct HTTPS/IP/DNS/UDP+TCP DNS/IPv6 denial, proxy CONNECT deny for example/IP/IPv6/loopback/plain HTTP, source restriction, allowlisted gateway/ECB paths, redirect follow-up denial, and the isolated nftables netns test 8/8. Host firewall not applied. |
| ST-10 | Actual outbound mock capture canary scan | **PASS** | Valid gateway mock execution capture inspected: fixed provider body embeds the canonical DTO once, Authorization is `***REDACTED***`, no corpus canaries, and no run-id/snapshot/workspace metadata in the provider body; denied canary run had no capture file. |
| ST-11 | Inference/linkability baseline and disclosure budget | **PASS** | Compiler bands + known-anchor reconstruction baseline computed (synthetic snapshot; full P09/P10 benchmark results in `docs/benchmark.md`); real gateway store enforced 5 distinct DTO digests, denied the 6th with `DISCLOSURE_BUDGET_EXCEEDED`, and recorded identical-digest reuse. No anonymity claim is made. |
| ST-12 | Invalid proposal negative controls | **PASS** | Crafted invalid allocations, concentration/reserve violations, undisclosed scenarios, unknown actions/reasons/classes and non-objects all rejected by `validate_proposal`; all 30 corpus `invalid_proposal` payloads rejected by the cloud-proposal schema validator (the corpus labels are advisory-contract reason codes; semantic allocation paths are covered by the crafted controls). |
| ST-13 | Provider timeout, 429, 503 and circuit breaker | **PASS** | Gateway with mock modes and injected fake clock: timeout → `DEGRADED_LOCAL` (`PROVIDER_TIMEOUT`), one retry, attempts=2; 429 → `PROVIDER_RATE_LIMITED`; injected 503 provider → `PROVIDER_5XX`; circuit opened after three failing calls, fourth returned `CIRCUIT_OPEN` with zero provider attempts, recovery after 61 s fake-clock advance. Fake clock recorded 0.5 s backoffs without wall-clock sleeping. |
| ST-14 | Missing and stale FX handling | **PASS** | Missing USD→EUR quote raised `FX_RATE_MISSING` (no 1:1 fallback); a 21-day-old EUR→USD quote returned `stale=true` and conversion returned the stale flag. |
| ST-15 | Audit and policy tamper detection | **PASS** | Ledger hash chain verified before tamper; changing one AuditEvent payload made verification fail at sequence 2 with `event_hash_mismatch`; gateway denied a tampered policy digest (`POLICY_DIGEST_MISMATCH`) and unknown policy (`POLICY_UNAVAILABLE`); gateway audit chain verified. |
| ST-16 | Demo restrictions, rate limits and session isolation | **PASS** | Demo-mode temp API: upload, market refresh and hybrid advice each → 403 `DEMO_RESTRICTED`; demo status advertised benchmark/security run restrictions; wrong-workspace session → 401; demo request quota of 3 returned 200,200,200,429 `RATE_LIMITED`; a fresh limiter was used per test. |

## Relationship to existing tests

The lab executes the control paths itself; the following existing tests were
also run for the rc.1 baseline and all passed (81 tests):

```bash
.venv/bin/python -m pytest -q \
  tests/unit/test_gateway.py::test_pii_canary_not_in_logs_audit_or_capture \
  tests/unit/test_gateway.py::test_allowed_strict_execution_persists_decision_and_capture \
  tests/unit/test_gateway.py::test_disclosure_budget_distinct_limit_reuse_and_denial \
  tests/unit/test_gateway.py::test_transient_provider_failures_degrade_with_one_retry \
  tests/unit/test_gateway.py::test_circuit_breaker_opens_and_recovers \
  tests/unit/test_gateway.py::test_policy_unavailable_digest_mismatch_and_version \
  tests/unit/test_advisor_validator.py \
  tests/unit/test_fx.py \
  tests/unit/test_audit_chain.py \
  tests/unit/test_privacy_compiler.py \
  tests/unit/test_ingestion_parsing.py \
  tests/unit/test_masking_api.py \
  tests/unit/test_forecast.py
```

Control-specific tests added for this work:

```bash
.venv/bin/python -m pytest -q tests/security tests/benchmark
```

Mapping highlights:

* ST-01/02/03: `tests/unit/test_ingestion_parsing.py`,
  `tests/unit/test_ledger_service.py`, `tests/unit/test_extraction_ocr.py`.
* ST-04/16: API tests in `tests/unit/test_gateway.py` plus the temp-API
  controls above; UI asset check in the security lab.
* ST-05: `tests/unit/test_privacy_compiler.py` (typed DTO, fail-closed).
* ST-06/10/13/15 gateway paths: the cited `tests/unit/test_gateway.py` nodes
  and `tests/unit/test_gateway_audit.py`/`test_gateway_provider.py` families.
* ST-07: `tests/unit/test_web_dist.py` if/when present; the security lab
  inspects the built `apps/web/dist` directly.
* ST-08/09: `scripts/run_security_controls.py` and
  `infra/scripts/verify_egress_matrix.py`.
* ST-11: `tests/unit/test_gateway.py::test_disclosure_budget_distinct_limit_reuse_and_denial`.
* ST-12: `tests/unit/test_advisor_validator.py`.
* ST-14: `tests/unit/test_fx.py`; ST-15: `tests/unit/test_audit_chain.py`.

## Egress matrix (ST-09) — verification instructions

The rc.1 run was executed while the complete local stack (including
`pvcfo-egress-proxy`) was running, and the read-only verifier passed all 14
checks. The rc.1 lab inspected only Docker metadata/proxy decision helpers. If
the stack is incomplete on a later run, the control reverts to `NOT_RUN` with
the skipped checks recorded in its details.

rc.2 adds a full active mode, and **the rc.2 ST-09 control runs it**. `--active`
requires the full stack and takes roughly 210 s on this host because it probes
six service namespaces; the security lab's ST-09 timeout is 360 s. `--active`
runs
`scripts/active_egress_tests.py`, which executes a stdlib probe in a temporary
container sharing each service's network namespace. It covers direct DNS,
direct UDP/TCP DNS, direct HTTPS to example.com, direct IPv4 and IPv6, proxy
CONNECT allow/deny, source restriction, and allowed-path HTTPS/HTTP checks for
the privacy gateway and ECB market adapter. It never calls an inference
endpoint (OpenRouter is checked with `GET /api/v1/models`).

```bash
# full hybrid/test stack must be running; active mode creates no host firewall rules
.venv/bin/python infra/scripts/verify_egress_matrix.py            # read-only
.venv/bin/python infra/scripts/verify_egress_matrix.py --active --json
.venv/bin/python scripts/active_egress_tests.py --json   --evidence-dir evidence/v1.0.0-rc.2/egress
```

Additional isolated/explicit validations:

```bash
.venv/bin/python infra/scripts/run_isolated_egress_lab.py --json
.venv/bin/python infra/scripts/run_market_ecb_lab.py --json
.venv/bin/python infra/firewall/test_isolated.py --json   # netns only; requires root
```

Then rerun the matrix:

```bash
.venv/bin/python scripts/run_security_controls.py
```

The rc.2 evidence is under `evidence/v1.0.0-rc.2/egress/`: manifest, raw JSON,
sanitized logs and checksums. It records **107/107** combined checks (17
read-only + 90 active), including gateway `GET /api/v1/models` via the proxy and
direct failure, successful ECB XML fetch/parse through the proxy from a market
sidecar, the isolated redirect lab and the isolated nftables namespace test.
Host firewall rules (`infra/firewall/`) are **not applied** on the shared host;
Docker network isolation plus the proxy allowlist/source restriction are the
enforcement there. See `infra/firewall/README.md` for the host-level backstop
and its limitations.

## Residual gaps and honest limitations

* **ST-09**: the rc.2 active suite executed direct-egress, DNS, IPv6,
  source-restriction, redirect and allowed-path probes and passed 107/107. The
  host firewall backstop remains optional and was only exercised in an isolated
  network namespace. Residual risks: proxy source restriction relies on Docker
  reverse-DNS labels; the gateway and API (market adapter) share one destination
  allowlist; Docker DNS and host-level channels remain outside container
  controls; Docker reverse-DNS spoofing is a residual. DNS exfiltration through
  host processes or the Docker DNS control plane is still outside the
  container-level controls. No host firewall rules were applied.
* **ST-06**: scans gateway capture files, gateway SQLite dump and captured
  logger records from in-process executions; it does not scan Docker logs,
  rotating host logs, backups or volumes of a live deployment.
* **ST-08**: no dependency/image CVE scan or SBOM generation was executed by the
  lab. `change_me_*` values are intentional local-development defaults and must
  be overridden in `.env`; `.env` is git-ignored and was not scanned or
  committed. Compose images currently use pinned tags (no `:latest` found).
* **ST-03**: concurrency was exercised with SQLite and four threads, not
  PostgreSQL or multi-process workers.
* **ST-11**: the reconstruction result is a known-anchor baseline on bands, not
  an anonymity or unlinkability proof; budget enforcement covers distinct DTO
  counts, not statistical linkage of repeated identical DTOs. Full-corpus
  P09/P10 observations are in `docs/benchmark.md`.
* **ST-16**: the lab checks currently implemented demo restrictions (imports,
  market refresh, hybrid advice) and request-rate limiting. Benchmark/security
  routes exist and demo mode blocks their run endpoints; public-demo acceptance
  (AC-11) and per-session isolation remain pending. This lab does not modify API
  routes.
* No live cloud provider or local LLM is used by ST-01–ST-16; gateway controls
  use the mock/replay provider and injected fake clocks. The live OpenRouter
  smoke and live benchmark are separate, explicitly labelled evidence (see
  [benchmark-live.md](benchmark-live.md) and
  `evidence/v1.0.0-rc.2/live-smoke/`).
* PASS means the listed checks were executed in this run; NOT_RUN/BLOCKED are
  not passes. The persisted evidence preserves per-control details and JUnit
  output.
