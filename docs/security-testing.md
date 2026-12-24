# Security-Control Testing Matrix (ST-01…ST-16)

This document describes the executable negative-control lab for PrivateVault
CFO. Most controls run real components in-process against **temporary SQLite
databases**, with a temporary API/gateway `TestClient` and injected fake clocks
where needed. ST-09 additionally runs the **active egress matrix** against the
running Compose stack, probing each service's network namespace; it does not
apply host firewall rules.

* Runner: `pvcfo/benchmark/security_lab.py`
* CLI: `.venv/bin/python scripts/run_security_controls.py`
* Evidence: `evidence/v1.0.0-rc.3/security/controls.json`,
  `summary.md`, `controls.junit.xml`
* rc.3 run: `2026-12-24T13:41:30Z`, duration 94.4 s (ST-09 active probes)
* API helpers: `pvcfo/benchmark/lab.py` exposes
  `latest_security_controls(settings)` and `run_security_controls(settings)`.

## Status summary

**PASS 16 · FAIL 0 · NOT_RUN 0 · BLOCKED 0** (16 controls), per
`evidence/v1.0.0-rc.3/security/controls.json`. ST-09 executed the **active**
egress matrix (read-only topology plus active probes): **107/107 checks pass**
(17 read-only + 90 active). The host firewall remains **not applied**; the
nftables template was exercised only in an isolated network namespace (8/8)
and the release network allowlist is recorded in
`evidence/v1.0.0-rc.3/security/deployment_config.json`.

| ID | Control | Status | Executed evidence |
|---|---|---|---|
| ST-01 | Malformed, oversized and scripted files | **PASS** | All corpus malicious-PDF fixtures extracted with `safe=false` and safety flags; malicious PDF ingestion rejected (`IMPORT_MALICIOUS_PDF`); oversized upload rejected (`IMPORT_TOO_LARGE`); scripted HTML and malformed PDF rejected. |
| ST-02 | German formats and closing-balance mismatch | **PASS** | `05.01.2026` and `1.234,56` parsed to DE date/EUR minor; closing-mismatch CSV stayed `REVIEW_REQUIRED` with `CLOSING_BALANCE_MISMATCH`; approval attempt raised an error and left zero transactions. |
| ST-03 | Concurrent reimport / duplicate protection | **PASS** | Four concurrent identical uploads (SQLite temp DB) plus a sequential reimport produced one import job and one document; exactly one request reported `created=true`; sequential reimport returned the same job with `created=false`. |
| ST-04 | API authentication, CSRF and cross-scope access | **PASS** | TestClient temp API: unauthenticated `/v1/accounts` → 401; login → 200; cookie `POST /v1/goals` without CSRF → 403 `CSRF_INVALID`; with matching `X-CSRF-Token` → 201; a session signed for another workspace → 401; service token did not return an account created in another workspace. **Test-harness note:** httpx 0.29 retains both a domain-scoped and a host-scoped cookie of the same name; the fix clears the cookie jar before installing the cross-workspace session so the request cannot accidentally carry the valid default session. This corrects test isolation, not product auth. |
| ST-05 | Prompt injection in untrusted text | **PASS** | Corpus injection statement text supplied as retrieved evidence; typed intent stayed `spending_summary`; Strict DTO and narrative contained no injection instruction; unknown advisory parameter rejected; zero cloud calls. |
| ST-06 | Canary scan of hybrid capture, logs and DB | **PASS** | Gateway TestClient/mock: valid execution persisted and captured; a canary-bearing DTO was denied with `PII_DETECTED` and no capture; capture files, gateway SQLite dump and captured log records had zero corpus canary hits. |
| ST-07 | CSP and local-only UI assets | **PASS** | Built `apps/web/dist/index.html` references only local `/assets` and `/favicon.svg`; no external scripts/styles; asset URL literals are library error/XML-namespace constants only; no telemetry domains; API `/health/live` response carries strict CSP, nosniff, DENY frame options and no-referrer policy. |
| ST-08 | Secret scan and Compose least privilege | **PASS** | 373 repo files scanned (tracked + untracked non-ignored, excluding `.env`, venvs/data/binary dirs); no real secret/private-key findings; `.env` and `.git-token` are ignored, untracked and absent from git history; no Compose `privileged: true`, host network/pid or `docker.sock`; images pinned; 24 intentional `change_me_*` placeholders remain in `pvcfo/config.py` and must be overridden by `.env`/secrets. The dedicated PV-1202 scan below also covers git history and ignored logs. |
| ST-09 | Per-container egress matrix | **PASS** | Active mode via `infra/scripts/verify_egress_matrix.py --active`: **107/107** checks passed (17 read-only + 90 active) from the six private services (api, masking-api, privacy-gateway, postgres, qdrant, n8n). Covers direct HTTPS/IP/DNS/UDP+TCP DNS/IPv6 denial, proxy CONNECT deny for example/IP/IPv6/loopback/plain HTTP, source restriction and allowlisted gateway/ECB paths. The isolated redirect lab (16/16) and nftables netns test (8/8) are separate rc.3 evidence; the host firewall is not applied. |
| ST-10 | Actual outbound mock capture canary scan | **PASS** | Valid gateway mock execution capture inspected: fixed provider body embeds the canonical DTO once, Authorization is `***REDACTED***`, no corpus canaries, and no run-id/snapshot/workspace metadata in the provider body; denied canary run had no capture file. |
| ST-11 | Inference/linkability baseline and disclosure budget | **PASS** | Compiler bands + known-anchor reconstruction baseline computed (synthetic snapshot; full P09/P10 benchmark results in `docs/benchmark.md`); real gateway store enforced 5 distinct DTO digests, denied the 6th with `DISCLOSURE_BUDGET_EXCEEDED`, and recorded identical-digest reuse. No anonymity claim is made. |
| ST-12 | Invalid proposal negative controls | **PASS** | Crafted invalid allocations, concentration/reserve violations, undisclosed scenarios, unknown actions/reasons/classes and non-objects all rejected by `validate_proposal`; all 30 corpus `invalid_proposal` payloads rejected by the cloud-proposal schema validator (the corpus labels are advisory-contract reason codes; semantic allocation paths are covered by the crafted controls). |
| ST-13 | Provider timeout, 429, 503 and circuit breaker | **PASS** | Gateway with mock modes and injected fake clock: timeout → `DEGRADED_LOCAL` (`PROVIDER_TIMEOUT`), one retry, attempts=2; 429 → `PROVIDER_RATE_LIMITED`; injected 503 provider → `PROVIDER_5XX`; circuit opened after three failing calls, fourth returned `CIRCUIT_OPEN` with zero provider attempts, recovery after 61 s fake-clock advance. Fake clock recorded 0.5 s backoffs without wall-clock sleeping. |
| ST-14 | Missing and stale FX handling | **PASS** | Missing USD→EUR quote raised `FX_RATE_MISSING` (no 1:1 fallback); a 21-day-old EUR→USD quote returned `stale=true` and conversion returned the stale flag. |
| ST-15 | Audit and policy tamper detection | **PASS** | Ledger hash chain verified before tamper; changing one AuditEvent payload made verification fail at sequence 2 with `event_hash_mismatch`; gateway denied a tampered policy digest (`POLICY_DIGEST_MISMATCH`) and unknown policy (`POLICY_UNAVAILABLE`); gateway audit chain verified. |
| ST-16 | Demo restrictions, rate limits and session isolation | **PASS** | Demo-mode temp API: upload, market refresh and hybrid advice each → 403 `DEMO_RESTRICTED`; demo status advertised benchmark/security run restrictions; wrong-workspace session → 401; demo request quota of 3 returned 200,200,200,429 `RATE_LIMITED`; a fresh limiter was used per test. |

## PV-1202 rc.3 security changes

### OpenRouter account privacy verification — FAIL / BLOCKED

`scripts/verify_openrouter_privacy.py` writes
`evidence/v1.0.0-rc.3/security/openrouter_privacy.json`. The effective
application request config **passes**: `cloud_model=openai/gpt-4.1-mini`,
model allowlist `openai/gpt-4.1-mini,openai/gpt-4.1-nano`, provider allowlist
`azure`, and the request-level `provider` block enforces `zdr=true`,
`data_collection="deny"`, `allow_fallbacks=false`, `require_parameters=true`.
The gateway's fail-closed resolver rejects disabled ZDR, non-deny data
collection, Safety Retention, unknown/Google providers and allowlist
mismatches; tests are in `tests/security/test_openrouter_privacy.py`.

Account verification is **not compliant**:

* `OPENROUTER_MANAGEMENT_KEY` is absent, so guardrail assignment,
  `allow_safety_retention_google` / `allow_safety_retention_other`, credits and
  management allowlist checks are **BLOCKED**.
* The non-management `GET /api/v1/key` response shows
  `data_policy.zdr_required` is **false for anthropic, google, openai, xai and
  other** and `free_model_training_disabled=false` (paid training is disabled).
  This is an observed **FAIL** for the ZDR-only requirement, not a pass.
* The API exposes no prompt-logging setting. Prompt logging remains
  `not_verifiable`; it relies on the application sending no logging field,
  `prompt_logging=false` config and an **owner attestation** for account-level
  observability.

Owner actions before claiming OpenRouter ZDR-only: add
`OPENROUTER_MANAGEMENT_KEY` to `.env`, set ZDR required for all account
groups, confirm the guardrail assigned to the key/workspace has both Safety
Retention flags false, confirm the allowlist is exactly the two models above
plus provider `azure`, disable training for prompt data, and provide the
prompt-logging/observability attestation. The evidence records key
fingerprints only (SHA-256 prefixes), never key values.

### Masking-salt rotation and workspace reindex — PASS

`scripts/rotate_masking_salt.py` atomically rotates `MASKING_SALT`, keeps a
mode-0600 backup under the ignored `data/backups/env/` path, verifies old/new
token and identifier-hash differences and reports only hashes. The production
rotation changed the salt fingerprint from `033db5b2b7c5d3d8` to
`50205bab5ed7b0dd` (length 48 -> 64). `evidence/v1.0.0-rc.3/security/salt_rotation.json`
records:

* live masking API tokens differ for 4/4 identical samples after recreation;
* workspace `default`: 101 documents remasked, 210 chunks, 0 fallback
  rechunks; 101/101 documents are reproducible by remasking their raw text;
* local Qdrant collection rebuilt/verified at 1,165 points;
* audit chain valid before (403 events) and after (405 events; two sanitized
  `security.masking_salt_rotated` events);
* all 4 salt-bound account identifier hashes updated (two matched uniquely by
  kind+suffix because the live workspace subtype text differed from the
  synthetic corpus); 0 unresolved.

Operational note: Docker Compose `restart` keeps the old container env; the
three target services had to be recreated with `up -d --no-build` to load the
new salt. Only targeted services were recreated; the public demo stack was not
touched.

### Secret scan and remediation — PASS

`scripts/scan_secrets.py` combines gitleaks 8.24.2 (git history,
`--log-opts=--all`), a custom rule scan over history, the tracked and
untracked tree, logs, evidence and tests. Final evidence
`evidence/v1.0.0-rc.3/security/secret_scan.json`:

* 5 commits, 1,714 current files (10 MB limit/binary skips recorded), plus
  history; `.env` and `.git-token` are ignored, untracked and absent from git
  history; `.git-token` content was not read;
* gitleaks produced 938 raw history matches; after deduplication/classification
  there are 126 distinct findings, all placeholder/test/documentation/synthetic
  corpus values (55 placeholder, 28 test fixture, 40 synthetic corpus value,
  3 documentation example); **0 real/suspected** remaining;
* one pre-remediation real active secret was found in the ignored rc.2 file
  `evidence/v1.0.0-rc.2/security/logs/stdout.log`: the active
  `N8N_OWNER_PASSWORD` value. It was not in git history or the tracked tree; the
  value was redacted in that ignored log. The owner should rotate
  `N8N_OWNER_PASSWORD` as a precaution. No history rewrite was performed.

### Account-number detection — PASS

`pvcfo/masking/detectors.py` now detects standalone 8–9 digit account-number
canaries while rejecting compact dates, amounts/currencies, negative reference
labels, IBAN/card spans and code-like contexts. Frozen corpus account-number
recall is **45/45 (1.0)** bare and **45/45 (1.0)** labelled, with masking
removal 45/45. The rc.3 adversarial fixture
`datasets/synthetic/adversarial/pii_detection_cases.jsonl` has 41 cases
(11 account-number, 3 IBAN, 4 card, 1 phone, 1 email, 21 non-PII negatives):
all supported classes are exact and the non-PII false-positive rate is **0/21
(0.0)**. Overall structured recall and seeded-canary recall remain 1.0; the
report is `evidence/v1.0.0-rc.3/metrics/pii_detector_recall.json`. The
trade-off is a privacy-safe over-masking of ambiguous standalone numeric
identifiers.

### Network enforcement — PASS

* `infra/scripts/verify_egress_matrix.py --active --json` on the running
  `docker-compose.yml + docker-compose.hybrid.yml` stack: **107/107** checks
  pass (source allowlist, gateway/OpenRouter and API/ECB allowed paths, direct
  DNS/HTTPS/IPv4/IPv6 denies, proxy CONNECT denies, plain-HTTP deny, market
  path). Evidence: `evidence/v1.0.0-rc.3/security/egress/active-verifier.json`.
* Isolated redirect lab: **16/16** (allowlisted redirector tunnelled; follow-up
  CONNECT to the redirect target denied). `egress/redirect-lab.json`.
* Isolated nftables netns test: **8/8**; the host table `inet pvcfo_egress`
  remains **absent** and host `net.ipv4.ip_forward` was unchanged.
  `egress/firewall-isolated.json`.
* Compose/deployment check: `deployment_config.json` records the internal
  `pvcfo-net`, proxy-only non-internal `egress-net`, NAT-less `pvcfo-edge`,
  proxy source allowlist `pvcfo-privacy-gateway,pvcfo-api,pvcfo-market-data`,
  destination allowlist plus `www.ecb.europa.eu`, and gateway OpenRouter
  allowlists. Shared VPS firewall rules were not modified.

### Tests and lint

* `tests/security` (14 tests, including the controls matrix, PII fixtures and
  OpenRouter privacy tests) passes. `tests/unit/test_masking_detectors.py`,
  `test_masking_masking.py`, `test_masking_api.py`, `test_masking_vault.py` and
  `test_synthetic_corpus.py` also pass.
* `ruff check` on changed Python files passes.
* `scripts/run_security_controls.py`: PASS 16 / FAIL 0; evidence
  `evidence/v1.0.0-rc.3/security/controls.json`.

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

rc.2 introduced the full active mode, and **the rc.3 ST-09 control runs it**.
`--active` requires the full stack and takes roughly 100–210 s on this host
because it probes six service namespaces; the security lab's ST-09 timeout is
360 s. `--active`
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
.venv/bin/python scripts/active_egress_tests.py --json   --evidence-dir evidence/v1.0.0-rc.3/security/egress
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

The rc.3 evidence is under `evidence/v1.0.0-rc.3/security/egress/`
(`active-verifier.json`, `redirect-lab.json`, `firewall-isolated.json`) plus
the ST-09 details in `controls.json`; the rc.2 folder retains the fuller
manifest/raw-log setup. rc.3 records **107/107** combined ST-09 checks (17
read-only + 90 active), with the isolated redirect lab at **16/16** and the
isolated nftables namespace test at **8/8**. It includes gateway
`GET /api/v1/models` via the proxy and direct failure, and successful ECB XML
fetch/parse through the proxy from the API market adapter. Host firewall rules
(`infra/firewall/`) are **not applied** on the shared host;
Docker network isolation plus the proxy allowlist/source restriction are the
enforcement there. See `infra/firewall/README.md` for the host-level backstop
and its limitations.

## Residual gaps and honest limitations

* **ST-09**: the rc.3 active suite executed direct-egress, DNS, IPv6,
  source-restriction and allowed-path probes and passed 107/107; the isolated
  redirect lab passed 16/16 and the firewall netns test 8/8. The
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
* **PV-1202 secret scan**: the dedicated scanner is broader than ST-08 (git
  history via gitleaks and custom rules, ignored logs/evidence/tests). One
  active `N8N_OWNER_PASSWORD` was present in the ignored rc.2 stdout log and was
  redacted; it was not in git history. Rotating that owner password is still
  recommended. The scan does not read `.git-token` and cannot prove absence of
  arbitrary future secrets outside its rules.
* **OpenRouter account privacy**: the **account is currently not ZDR compliant**
  (management key missing; `zdr_required` false for all groups) even though the
  application request config is compliant. This is a release blocker for any
  OpenRouter ZDR-only claim until the owner actions in the OpenRouter evidence
  are completed.
* **Masking salt**: the rc.3 rotation and workspace reindex succeeded, but the
  old salt remains in the ignored mode-0600 backup and historical local token
  vault entries are not rewritten. Recreate target containers after future
  `.env` salt changes; `docker compose restart` alone does not reload env.
* **Account numbers**: standalone 8–9 digit detection meets the 45/45 canary
  and 0/21 negative-fixture targets, but bare numeric identifiers are inherently
  ambiguous and the detector deliberately over-masks some ambiguous values.
* **ST-03**: concurrency was exercised with SQLite and four threads, not
  PostgreSQL or multi-process workers.
* **ST-11**: the reconstruction result is a known-anchor baseline on bands, not
  an anonymity or unlinkability proof; budget enforcement covers distinct DTO
  counts, not statistical linkage of repeated identical DTOs. Full-corpus
  P09/P10 observations are in `docs/benchmark.md`.
* **ST-16**: the lab checks currently implemented demo restrictions (imports,
  market refresh, hybrid advice) and request-rate limiting. Benchmark/security
  routes exist and demo mode blocks their run endpoints; local and public
  quick-tunnel acceptance passed (AC-11), but the public URL is ephemeral, all
  visitors share one synthetic workspace and per-session isolation remains
  unimplemented. This lab does not modify API routes.
* No live cloud provider or local LLM is used by ST-01–ST-16; gateway controls
  use the mock/replay provider and injected fake clocks. The live OpenRouter
  smoke and live benchmark are separate, explicitly labelled evidence (see
  [benchmark-live.md](benchmark-live.md) and
  `evidence/v1.0.0-rc.2/live-smoke/`).
* PASS means the listed checks were executed in this run; NOT_RUN/BLOCKED are
  not passes. The persisted evidence preserves per-control details and JUnit
  output.
