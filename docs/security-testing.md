# Security-Control Testing Matrix (ST-01…ST-16)

This document describes the executable negative-control lab for PrivateVault
CFO. Most controls run real components in-process against **temporary SQLite
databases**, with a temporary API/gateway `TestClient` and injected fake clocks
where needed. ST-09 additionally runs the **active egress matrix** against the
running Compose stack, probing each service's network namespace; it does not
apply host firewall rules.

* Runner: `pvcfo/benchmark/security_lab.py`
* CLI: `.venv/bin/python scripts/run_security_controls.py`
* Evidence: `evidence/v1.0.0-rc.4/security/controls.json`,
  `summary.md`, `controls.junit.xml`
* rc.4 run: `2026-12-24T17:46:24Z`, duration 55.5 s (ST-09 active probes)
* API helpers: `pvcfo/benchmark/lab.py` exposes
  `latest_security_controls(settings)` and `run_security_controls(settings)`.

## Status summary

**PASS 16 · FAIL 0 · NOT_RUN 0 · BLOCKED 0** (16 controls), per
`evidence/v1.0.0-rc.4/security/controls.json`. ST-09 executed the **active**
egress matrix (read-only topology plus active probes): **107/107 checks pass**
(17 read-only + 90 active). The host firewall remains **not applied**; the
nftables template was exercised only in an isolated network namespace (8/8)
and the release network allowlist is recorded in
`evidence/v1.0.0-rc.4/security/deployment_config.json` and
`network_enforcement.json`.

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
| ST-09 | Per-container egress matrix | **PASS** | Active mode via `infra/scripts/verify_egress_matrix.py --active`: **107/107** checks passed (17 read-only + 90 active) from the six private services (api, masking-api, privacy-gateway, postgres, qdrant, n8n). Covers direct HTTPS/IP/DNS/UDP+TCP DNS/IPv6 denial, proxy CONNECT deny for example/IP/IPv6/loopback/plain HTTP, source restriction and allowlisted gateway/ECB paths. The isolated redirect lab (16/16) and nftables netns test (8/8) are separate rc.4 evidence; the host firewall is not applied. |
| ST-10 | Actual outbound mock capture canary scan | **PASS** | Valid gateway mock execution capture inspected: fixed provider body embeds the canonical DTO once, Authorization is `***REDACTED***`, no corpus canaries, and no run-id/snapshot/workspace metadata in the provider body; denied canary run had no capture file. |
| ST-11 | Inference/linkability baseline and disclosure budget | **PASS** | Compiler bands + known-anchor reconstruction baseline computed (synthetic snapshot; full P09/P10 benchmark results in `docs/benchmark.md`); real gateway store enforced 5 distinct DTO digests, denied the 6th with `DISCLOSURE_BUDGET_EXCEEDED`, and recorded identical-digest reuse. No anonymity claim is made. |
| ST-12 | Invalid proposal negative controls | **PASS** | Crafted invalid allocations, concentration/reserve violations, undisclosed scenarios, unknown actions/reasons/classes and non-objects all rejected by `validate_proposal`; all 30 corpus `invalid_proposal` payloads rejected by the cloud-proposal schema validator (the corpus labels are advisory-contract reason codes; semantic allocation paths are covered by the crafted controls). |
| ST-13 | Provider timeout, 429, 503 and circuit breaker | **PASS** | Gateway with mock modes and injected fake clock: timeout → `DEGRADED_LOCAL` (`PROVIDER_TIMEOUT`), one retry, attempts=2; 429 → `PROVIDER_RATE_LIMITED`; injected 503 provider → `PROVIDER_5XX`; circuit opened after three failing calls, fourth returned `CIRCUIT_OPEN` with zero provider attempts, recovery after 61 s fake-clock advance. Fake clock recorded 0.5 s backoffs without wall-clock sleeping. |
| ST-14 | Missing and stale FX handling | **PASS** | Missing USD→EUR quote raised `FX_RATE_MISSING` (no 1:1 fallback); a 21-day-old EUR→USD quote returned `stale=true` and conversion returned the stale flag. |
| ST-15 | Audit and policy tamper detection | **PASS** | Ledger hash chain verified before tamper; changing one AuditEvent payload made verification fail at sequence 2 with `event_hash_mismatch`; gateway denied a tampered policy digest (`POLICY_DIGEST_MISMATCH`) and unknown policy (`POLICY_UNAVAILABLE`); gateway audit chain verified. |
| ST-16 | Demo restrictions, rate limits and session isolation | **PASS** | Demo-mode temp API: upload, market refresh and hybrid advice each → 403 `DEMO_RESTRICTED`; demo status advertised benchmark/security run restrictions; wrong-workspace session → 401; demo request quota of 3 returned 200,200,200,429 `RATE_LIMITED`; a fresh limiter was used per test. |

## PV-1202 rc.4 security changes

### OpenRouter project-key ZDR/guardrail verification — BLOCKED

`scripts/verify_openrouter_privacy.py` writes
`evidence/v1.0.0-rc.4/security/openrouter_privacy.json`. rc.4 evaluates the
**effective policy of the dedicated PrivateVault CFO inference API key**
(`GET /api/v1/key`), validates the running gateway request configuration,
resolves only target-key-assigned or project-named guardrails (other projects'
guardrails are ignored), and supports a sanitized `--owner-evidence`
attestation path without a persistent management key. See
[openrouter-zdr-owner-actions.md](openrouter-zdr-owner-actions.md) for exact
UI steps, the minimal temporary Management Key permissions and the attestation
schema/template (`evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json`).

Owner decision (2026-12-25): use a **separate Guardrail Policy for the
PrivateVault CFO API key inside the existing Default Workspace**; global account
privacy settings are not changed (other projects may use the account). The
guarantee scope is therefore **project-key-only**; no account-wide ZDR claim is
made.

Verified in rc.4 (API-only read-only run at 2026-12-25T08:49:32Z; no
Management Key; no paid calls):

* application request config **passes**: `cloud_model=openai/gpt-4.1-mini`,
  model allowlist `openai/gpt-4.1-mini,openai/gpt-4.1-nano`, provider allowlist
  `azure`, request-level `provider` block `zdr=true`,
  `data_collection="deny"`, `allow_fallbacks=false`, `require_parameters=true`,
  `prompt_logging=false`, `safety_retention=false`;
* target inference key: workspace `Default`
  (`440802ba-bfcf-56c7-8d11-854f0a2704ee`), fingerprint
  `sha256:33b83cae96d67710`, usage `4.16545738`, limit `30` weekly; standard
  inference key; `paid_model_training_disabled=true` and
  `free_model_training_disabled=true`;
* effective `data_policy.zdr_required` = **true for Anthropic, OpenAI, Google,
  xAI and Other** (previous 06:48Z/08:09Z checks were false for all five);
* `/api/v1/models/user` returns exactly `openai/gpt-4.1-mini` and
  `openai/gpt-4.1-nano`; canonical slugs match the public catalog; batch variant
  `openai/gpt-4.1-mini:batch` exists publicly but is absent from the key
  allowlist; Azure endpoints are available for both (`status=0`, `uptime=100`)
  — `openrouter_models.json` **PASS**;
* runtime key hash appears only in `pvcfo-privacy-gateway` (14 containers
  scanned); fingerprint/label/workspace match `/api/v1/key`;
* request-side ZDR, data-collection denial, no fallbacks, allowlist and
  prompt-logging-off are independently checked by gateway tests.

Still **BLOCKED (owner attestation unsigned; unverified owner-only checks)**:

* `OPENROUTER_MANAGEMENT_KEY` is absent and the sanitized owner attestation is
  unsigned; guardrail assignment and "not workspace default" scope, workspace
  scope/global-unchanged, Safety Retention exclusion (Google/OpenAI/Other),
  OpenRouter use of inputs/outputs, prompt publication, logging/Broadcast,
  inheritance and key exclusivity are owner-attested only;
* the owner reports the dedicated `PrivateVault-CFO-Privacy` guardrail in the
  existing Default Workspace, Safety Retention exceptions off, logging/Broadcast
  off and exclusive key use; 8 confirmations remain in
  `docs/pv-1301-owner-confirmation.md`, and the prepared
  `openrouter_privacy_owner_evidence.DRAFT_03.json` is unsigned;
* the target key's exclusivity is owner-confirmed, not independently proven;
  the runtime/API evidence is consistent (only gateway, usage unchanged since
  rc.3) but cannot prove absence of external use; the rc.3 residual
  USD 0.01252510 remains unattributed (`docs/openrouter-usage-residual.md`).

Owner actions: confirm the 8 remaining items and sign the sanitized attestation
(`attested_by` + `attested_at`); the agent does not sign for the owner. Then
rerun the read-only verifier with `--guardrail-name "PrivateVault-CFO-Privacy"
--owner-evidence <signed>`; expected `ready_for_closure` /
`owner_attested_ready` with owner-attested labels preserved. If a temporary
Management Key is used, it must be workspace-scoped Custom with **Guardrails
Read Only + API keys Read Only**, no Billing/Workspaces/org/write grants, short
expiry, ephemeral environment only and immediate revocation; do not call the
per-key assignment GET. Owner evidence never overrides an observed API failure.
No account-wide ZDR claim is made.

### n8n owner password rotation — PASS

The `.env` owner password did not match the n8n owner hash (pre-rotation login
returned HTTP 401). The owner bcrypt hash was replaced in the n8n SQLite
volume while n8n was stopped, `.env` was updated atomically (mode 0600), and
the service was restarted. New-password login HTTP 200, wrong-password login
HTTP 401, hash match confirmed, `/healthz` HTTP 200, container `healthy`, API
key valid and both workflows active. Evidence:
`evidence/v1.0.0-rc.4/security/n8n_owner_password_rotation.json` records only
fingerprints (`bcf34b43ff56ba66` -> `de47783286c54f39`). The temporary DB
backup was removed after validation. Residual: n8n startup takes about three
minutes on the internal-only network because it cannot reach `api.n8n.io`;
the change mirrors password-change semantics but bypasses the UI/API endpoint,
and session invalidation was not audited.

### Masking-salt rotation, reindex and backup cleanup — PASS

`scripts/rotate_masking_salt.py` atomically rotates `MASKING_SALT`, keeps a
mode-0600 backup under the ignored `data/backups/env/` path, verifies old/new
token and identifier-hash differences and reports only hashes. The rc.3
production rotation changed the salt fingerprint from `033db5b2b7c5d3d8` to
`50205bab5ed7b0dd` (length 48 -> 64);
`evidence/v1.0.0-rc.3/security/salt_rotation.json` remains immutable and
records the remask/reindex.

In rc.4 the obsolete backup was validated and removed. Before removal:

* 3/3 live masking API samples match local output under the active salt and
  differ under the old salt; 45/45 synthetic account identifier fingerprints
  differ between old and current salt;
* production PostgreSQL: 101/101 documents reproduce under the active salt,
  210/210 chunk content hashes valid, 4/4 salt-bound account identifier hashes
  match, audit chain valid (413 events), Qdrant `pvcfo_chunks_v1` verified
  (1,165 points, manifest `sha256:78341ddbb4227cc0`);
* isolated recovery test: a logical `pg_dump` restored into a temporary
  Postgres database passed the same checks (101/101 documents, valid audit
  chain, verified Qdrant), then the temporary database was dropped.

The old backup (`data/backups/env/.env.20261224T131030Z.bak`, mode 0600,
2,872 bytes, file `sha256:8fc799b2ad02e306`, old salt fingerprint
`033db5b2b7c5d3d8`) was overwritten and removed. Evidence:
`evidence/v1.0.0-rc.4/security/salt_backup_cleanup.json`. Recovery basis:
PostgreSQL is authoritative; Qdrant is derived and rebuildable. Restore a
current Postgres backup plus the current `.env` active salt (and the masking
vault for historical detokenization); the old-salt backup is not needed and
would produce tokens that do not match migrated rows.

Operational note: Docker Compose `restart` keeps the old container env; after
future `.env` salt changes recreate `masking-api`, `privacy-gateway` and `api`
with `up -d --no-build`. Residual: the restore test used the same Postgres
server rather than an off-host DR environment; external artifacts embedding
pre-rotation tokens cannot be re-derived; historical local token-vault entries
are not rewritten.

### Secret scan and remediation — PASS

`scripts/scan_secrets.py` combines gitleaks 8.24.2 (git history,
`--log-opts=--all`), a custom rule scan over history, the tracked and
untracked tree, logs, evidence and tests. Final evidence
`evidence/v1.0.0-rc.4/security/secret_scan.json`:

* 10 commits, 2,289 tracked files, 1 untracked non-ignored file (the new
  scanner test, committed immediately after) and 2,262 current files scanned (10 MB limit/binary skips recorded), plus history;
  `.env` and `.git-token` are ignored, untracked and absent from git history;
  `.git-token` content was not read;
* gitleaks produced 1,413 raw history matches; after deduplication, 188
  findings remain, all non-secret: 59 placeholder, 86 synthetic corpus value,
  34 test fixture, 5 documentation example and 4 integrity hash; **0
  real/suspected**;
* integrity-hash classification: a 64-hex value is exempt only when the same
  JSON line is a `sha256`/`keys_sha256`/`digest`/`fingerprint` field, so the
  config hashes of `.env.example` in provenance/acceptance/manifest evidence are
  classified as `integrity_hash`; the same digest under any other field is not
  exempt (unit-tested in `tests/security/test_secret_scan_integrity_hash.py`);
* classification now recognizes synthetic account-key (`P07-fx-gbp`-style)
  and acceptance run/document-key (`acceptance-…`-style) identifiers matched
  by gitleaks' generic-api-key rule, without suppressing known provider tokens
  or active `.env` values;
* the exposed `N8N_OWNER_PASSWORD` was rotated and the obsolete salt/env backup
  removed; no credential values were written to evidence. No history rewrite
  was performed.

### Account-number detection — PASS (rc.3 evidence preserved)

`pvcfo/masking/detectors.py` detects standalone 8–9 digit account-number
canaries while rejecting compact dates, amounts/currencies, negative reference
labels, IBAN/card spans and code-like contexts. Frozen corpus account-number
recall is **45/45 (1.0)** bare and **45/45 (1.0)** labelled, with masking
removal 45/45. The rc.3 adversarial fixture
`datasets/synthetic/adversarial/pii_detection_cases.jsonl` has 41 cases
(11 account-number, 3 IBAN, 4 card, 1 phone, 1 email, 21 non-PII negatives):
all supported classes are exact and the non-PII false-positive rate is **0/21
(0.0)**. Overall structured recall and seeded-canary recall remain 1.0; the
report is `evidence/v1.0.0-rc.3/metrics/pii_detector_recall.json`. This
workstream preserved the rc.3 metric and did not rerun detector evaluation.
The trade-off is a privacy-safe over-masking of ambiguous standalone numeric
identifiers.

### Network enforcement — PASS

* `infra/scripts/verify_egress_matrix.py --active --json` on the running
  `docker-compose.yml + docker-compose.hybrid.yml` stack: **107/107** checks
  pass (source allowlist, gateway/OpenRouter and API/ECB allowed paths, direct
  DNS/HTTPS/IPv4/IPv6 denies, proxy CONNECT denies, plain-HTTP deny, market
  path). Evidence: `evidence/v1.0.0-rc.4/security/egress/active-verifier.json`.
* Isolated redirect lab: **16/16** (allowlisted redirector tunnelled; follow-up
  CONNECT to the redirect target denied). `egress/redirect-lab.json`.
* Isolated nftables netns test: **8/8**; the host table `inet pvcfo_egress`
  remains **absent** and host `net.ipv4.ip_forward` stayed `1`.
  `egress/firewall-isolated.json`.
* `scripts/verify_network_enforcement.py` records the internal `pvcfo-net`,
  proxy-only non-internal `egress-net`, NAT-less `pvcfo-edge`, loopback-only
  published ports (8000-8002, 5678, 6333), proxy source allowlist
  `pvcfo-privacy-gateway,pvcfo-api,pvcfo-market-data`, destination allowlist
  plus `www.ecb.europa.eu`, and gateway OpenRouter allowlists in
  `deployment_config.json` and `network_enforcement.json`. Shared VPS
  firewall rules were not modified. Applying the optional host firewall
  requires explicit owner approval, a reviewed `apply.sh --print`/`--check`
  and the tested rollback `sudo ./infra/firewall/remove.sh`.

Runtime note: the currently running API image was built before the rc.4
package version bump and `/health/live` reports `1.0.0rc3`; the network, salt
and n8n checks cover the running Compose topology and data. Rebuild the rc.4
images and rerun the evidence before release.

#### Host firewall owner-approval and rollback checklist (documentation only)

No host/global firewall change is approved or applied in rc.4. Before any
future application on a dedicated host:

- [ ] Record explicit owner approval for the exact host, egress subnet and
      command.
- [ ] Review `./infra/firewall/apply.sh --print`, then run
      `sudo ./infra/firewall/apply.sh --check`; confirm the rendered rules match
      the intended source restriction before applying.
- [ ] Record baseline `nft list table inet pvcfo_egress` (expected absent) and
      `sysctl -n net.ipv4.ip_forward`.
- [ ] Apply, then rerun `infra/scripts/verify_egress_matrix.py --active` and
      `infra/firewall/test_isolated.py --json`; verify the host table and
      forwarding value changed only as expected.
- [ ] If anything fails, run the tested rollback
      `sudo ./infra/firewall/remove.sh`, confirm the table is absent, and
      re-verify the active egress matrix.
- [ ] Record before/after evidence. Do not modify Docker's own tables or global
      forwarding without separate owner approval.

### Tests and lint

* `tests/security` (22 tests, including the controls matrix, PII fixtures and
  the expanded OpenRouter privacy/owner-evidence tests) passes.
* `ruff check` on `scripts/verify_openrouter_privacy.py`,
  `scripts/scan_secrets.py`, `scripts/verify_network_enforcement.py` and
  `tests/security/test_openrouter_privacy.py` passes.
* `scripts/run_security_controls.py`: PASS 16 / FAIL 0; evidence
  `evidence/v1.0.0-rc.4/security/controls.json`.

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
* ST-08/09: `scripts/run_security_controls.py`,
  `infra/scripts/verify_egress_matrix.py` and
  `scripts/verify_network_enforcement.py`.
* ST-11: `tests/unit/test_gateway.py::test_disclosure_budget_distinct_limit_reuse_and_denial`.
* ST-12: `tests/unit/test_advisor_validator.py`.
* ST-14: `tests/unit/test_fx.py`; ST-15: `tests/unit/test_audit_chain.py`.

## Egress matrix (ST-09) — verification instructions

The rc.1 run was executed while the complete local stack (including
`pvcfo-egress-proxy`) was running, and the read-only verifier passed all 14
checks. The rc.1 lab inspected only Docker metadata/proxy decision helpers. If
the stack is incomplete on a later run, the control reverts to `NOT_RUN` with
the skipped checks recorded in its details.

rc.2 introduced the full active mode, and the rc.3/rc.4 ST-09 control runs it.
`--active` requires the full stack and takes roughly 55–210 s on this host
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
.venv/bin/python scripts/active_egress_tests.py --json   --evidence-dir evidence/v1.0.0-rc.4/security/egress
.venv/bin/python scripts/verify_network_enforcement.py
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

The rc.4 evidence is under `evidence/v1.0.0-rc.4/security/egress/`
(`active-verifier.json`, `redirect-lab.json`, `firewall-isolated.json`) plus
the ST-09 details in `controls.json`; the rc.3 and rc.2 folders retain their
historical evidence unchanged. rc.4 records **107/107** combined ST-09 checks
(17 read-only + 90 active), with the isolated redirect lab at **16/16** and the
isolated nftables namespace test at **8/8**. It includes gateway
`GET /api/v1/models` via the proxy and direct failure, and successful ECB XML
fetch/parse through the proxy from the API market adapter. Host firewall rules
(`infra/firewall/`) are **not applied** on the shared host;
Docker network isolation plus the proxy allowlist/source restriction are the
enforcement there. See `infra/firewall/README.md` for the host-level backstop
and its limitations.

## Residual gaps and honest limitations

* **ST-09**: the rc.4 active suite executed direct-egress, DNS, IPv6,
  source-restriction and allowed-path probes and passed 107/107; the isolated
  redirect lab passed 16/16 and the firewall netns test 8/8. The
  host firewall backstop remains optional and was only exercised in an isolated
  network namespace. Residual risks: proxy source restriction relies on Docker
  reverse-DNS labels; the gateway and API (market adapter) share one destination
  allowlist; Docker DNS and host-level channels remain outside container
  controls; Docker reverse-DNS spoofing is a residual. DNS exfiltration through
  host processes or the Docker DNS control plane is still outside the
  container-level controls. No host firewall rules were applied; owner approval
  and a tested rollback are required before any future application.
* **ST-06**: scans gateway capture files, gateway SQLite dump and captured
  logger records from in-process executions; it does not scan Docker logs,
  rotating host logs, backups or volumes of a live deployment.
* **ST-08**: no dependency/image CVE scan or SBOM generation was executed by the
  lab. `change_me_*` values are intentional local-development defaults and must
  be overridden in `.env`; `.env` is git-ignored and was not scanned or
  committed. Compose images currently use pinned tags (no `:latest` found).
* **PV-1202 secret scan**: the dedicated scanner is broader than ST-08 (git
  history via gitleaks and custom rules, ignored logs/evidence/tests). rc.4
  reports 188 non-secret findings and 0 real/suspected; the exposed
  `N8N_OWNER_PASSWORD` was rotated, the obsolete salt/env backup removed, and
  no history rewrite was performed. The scanner now classifies synthetic
  account/acceptance identifiers that trigger gitleaks' generic-api-key rule.
  It does not read `.git-token` and cannot prove absence of arbitrary future
  secrets outside its rules.
* **OpenRouter project-key privacy**: app request config and paid-training
  disabling are verified, but the target inference key's effective
  `data_policy.zdr_required` is **true for all five groups** at the 2026-12-25
  check (API-verified 2026-12-25T08:49Z); paid/free training are disabled and
  the two approved models are available through Azure. The owner reports the
  dedicated `PrivateVault-CFO-Privacy` guardrail, Safety Retention exceptions
  off and exclusive key use; the sanitized attestation is unsigned (8
  confirmations open) and the rc.3 residual USD 0.01252510 remains
  unattributed. PV-1202/PV-1301 remain **BLOCKED**; guarantee scope is
  project-key-only (no account-wide ZDR claim); global account privacy settings
  were not changed. See [pv-1301-owner-confirmation.md](pv-1301-owner-confirmation.md),
  [openrouter-usage-residual.md](openrouter-usage-residual.md) and
  [openrouter-zdr-owner-actions.md](openrouter-zdr-owner-actions.md).
* **Masking salt**: the rc.3 rotation and workspace reindex succeeded and the
  rc.4 cleanup removed the obsolete old-salt backup after live validation and
  an isolated restore test. Historical token-vault entries are not rewritten;
  external artifacts embedding pre-rotation tokens cannot be re-derived.
  Recreate target containers after future `.env` salt changes;
  `docker compose restart` alone does not reload env.
* **Runtime image version**: the currently running API image predates the rc.4
  package version bump and reports `1.0.0rc3`; security evidence was captured
  against the running stack and rc.4 worktree. Rebuild the images and rerun the
  evidence before release.
* **Account numbers**: standalone 8–9 digit detection meets the 45/45 canary
  and 0/21 negative-fixture targets, but bare numeric identifiers are inherently
  ambiguous and the detector deliberately over-masks some ambiguous values. The
  rc.4 workstream preserved the rc.3 detector metrics rather than rerunning the
  evaluation.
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
