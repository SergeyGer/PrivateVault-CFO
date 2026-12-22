# Testing and evidence

Implementation snapshot: `v1.0.0-rc.1` (package `1.0.0rc1`), 2026-12-22. The
test tree and evidence are still changing; this document records the suites,
commands, evidence layout and what was **actually run** at this snapshot. A
mock/replay or in-process check is not evidence of live provider behaviour, and
a screenshot is not evidence at all.

Related: [traceability.md](traceability.md),
[known-limitations.md](known-limitations.md), [benchmark.md](benchmark.md),
[security-testing.md](security-testing.md), [../SECURITY.md](../SECURITY.md), and
the contracts in [engineering-contracts.md](engineering-contracts.md).

## 1. Strategy

* **Unit/property/contract first.** Tests use temporary SQLite databases,
  synthetic documents/corpus and injected clocks; they do not touch real
  `data/`, real credentials or a production Qdrant collection.
* **Deterministic mock provider for CI.** Provider failure modes, budgets,
  policy/consent and validators are exercised without network calls. Live
  providers and real local models are separate, explicitly labelled runs.
* **Negative controls are first-class.** Privacy/security behaviour is tested
  by rejecting invalid inputs, bypass attempts, tampering and disclosure
  limits, not only by happy paths.
* **Evidence, not assertion.** Release claims must trace to a command,
  commit/version, dataset/model/container digests, timestamp and artifact hash
  (NFR-03). Skipped or unavailable checks are recorded as NOT RUN/BLOCKED and
  are not counted as passes.
* **Chronological/held-out evaluation** for forecast, retrieval and privacy
  metrics; test-split profiles P09/P10 are not used for tuning.

## 2. Suite map

| Suite | Location | Framework / prerequisites | Notes |
| --- | --- | --- | --- |
| Unit/property | `tests/unit/` | pytest (+ Hypothesis installed) | Covers core/money, canonical JSON, masking, extraction/OCR, ingestion, ledger/FX/snapshot, engine (forecast/scenarios/portfolio/recurring/anomalies/overview), RAG embeddings/payloads/outbox/classification, policy/compiler, proposal validator, gateway/capture/audit, synthetic corpus and determinism. |
| Integration | `tests/integration/` | pytest; the Qdrant test skips unless Qdrant is reachable | Includes in-process egress-proxy allow/deny tests, an ingestion API smoke test, static n8n workflow checks, and Qdrant upsert/search/rebuild tests using throwaway collections. |
| Security controls (ST-01–ST-16) | `pvcfo/benchmark/security_lab.py`; runner `scripts/run_security_controls.py` | Most controls need no Docker or live cloud and use temporary SQLite/TestClient/fake clocks; ST-09 runs the read-only Docker/proxy verifier and needs the live stack | Writes `evidence/<release>/security/`. ST-01–ST-08/10–16 are in-process; ST-09 checks topology and allow/deny decisions. `tests/security/test_security_controls.py` is a pytest wrapper marked `security`. |
| Benchmark (FR-19) | `pvcfo/benchmark/`; `scripts/run_benchmark.py` | Frozen corpus v1; Qdrant required for retrieval arm | A–F arms, leakage/canary accounting, forecast rolling-origin, retrieval, ST-11 baseline, disclosure-budget probe. `tests/benchmark/test_benchmark_harness.py` provides fast benchmark tests marked `benchmark`. |
| E2E | `tests/e2e/` | Playwright 1.66; needs a running stack (real backend) | `specs/cockpit.spec.ts` has 10 tests across seven screens/auth/mobile. **PASSED 10/10** on 2026-12-22 against the rebuilt local Compose stack (hybrid mock/replay; `E2E_BASE_URL=http://127.0.0.1:8000`); release-gate evidence in `evidence/v1.0.0-rc.1/e2e/`. The earlier failure was a stale UI bundle inside the API image, not a backend or spec defect. |
| Evidence/release | `scripts/verify_release.py`; `Makefile` | Runs selected suites and writes manifests/JUnit/logs/checksums | Suites with missing prerequisites are SKIPPED; `--strict` turns skips into failure. |
| Static checks | `scripts/dev_static_checks.py` | Python + PyYAML | Schema/policy parsing, secret-pattern scan, workflow validation, egress allowlist alignment. Not a full SCA/SBOM/image scan. |
| CI | `.github/workflows/ci.yml` | GitHub Actions | Lint/compile, unit, frontend typecheck/build, static checks, Qdrant integration; manual/nightly integration+security. No live provider, browser E2E, host-firewall matrix, image scan or SCA job. |

Markers declared in `pyproject.toml`: `integration`, `security`, `e2e`,
`benchmark`, `slow`. Markers are applied to `tests/integration` (all files), `tests/security/test_security_controls.py` (`security`) and `tests/benchmark/test_benchmark_harness.py` (`benchmark`).

## 3. Commands

The repository has a `Makefile` (see `make help`). Common commands:

```bash
make setup             # .venv, Python/web/e2e dependencies, .env.example -> .env if absent
make lint              # ruff check + compileall
make test-unit         # pytest tests/unit
make test-integration  # pytest tests/integration (Qdrant test skips if unavailable)
make test-security     # pytest tests/security (ST matrix; ST-09 needs the live stack)
make test-e2e          # Playwright tests against a running stack (10 passed on 2026-12-22)
make benchmark         # pytest tests -m benchmark (fast benchmark harness tests)
make web-build         # tsc --noEmit + vite build
```

Direct commands for the suites that are actually implemented:

```bash
.venv/bin/python -m pytest tests/unit -q
.venv/bin/python -m pytest tests/integration -q
.venv/bin/python -m pytest -m integration -q
.venv/bin/python scripts/dev_static_checks.py
.venv/bin/python scripts/run_security_controls.py
.venv/bin/python scripts/run_security_controls.py --json
.venv/bin/python scripts/run_benchmark.py
.venv/bin/python scripts/run_benchmark.py --quick
.venv/bin/python scripts/run_benchmark.py --no-retrieval
```

Other verification helpers:

```bash
.venv/bin/python infra/scripts/verify_egress_matrix.py
.venv/bin/python infra/scripts/verify_egress_matrix.py --active
make evidence [RELEASE=1.0.0rc1] [SUITE=unit]
make verify-release RELEASE=1.0.0rc1
```

`make benchmark-run` posts to `/v1/benchmarks/run` (quick mode) on a running
API; `scripts/run_benchmark.py` is the direct CLI. Benchmark/security runs can
write files under `benchmarks/results/` or `evidence/`; do not run them against
real data. The demo profile blocks these run endpoints.

## 4. Evidence layout

`scripts/verify_release.py` writes, per suite:

```
evidence/<release>/<suite>/
  manifest.json       suite, command, timestamps, status, artifacts, SHA-256s
  junit.xml           pytest JUnit or a minimal equivalent
  metrics.json        duration, exit code, test counts, environment
  logs/stdout.log
  logs/stderr.log
  checksums.sha256
evidence/<release>/manifest.json and checksums.sha256
```

A skipped suite is recorded as SKIPPED; with `--strict` it becomes a failure.
Verify an artifact tree with `sha256sum -c checksums.sha256` from the release
directory. Use synthetic fixtures only; never put real statements, prompts,
captures or secrets in evidence. The specification's evidence policy requires
command, commit, image/model digests, dataset hash, timestamp, hardware, status
and artifact SHA-256; use the generated manifest and add live/model details
for live runs.

## 5. What is recorded at this snapshot

These artifacts exist in the workspace and were read while producing this
document. They are snapshots and may be superseded by a later run.

| Artifact | Result summary |
| --- | --- |
| `evidence/smoke/unit/junit.xml` | Recorded `pytest tests` run: 440 tests, 0 failures, 0 errors, 0 skipped; timestamp 2026-12-22 20:23 +01:00. This is a smoke run, not the release gate, and the test tree has changed since. |
| `evidence/smoke/static/junit.xml`, `metrics.json`, `manifest.json` | Static check passed (schema/policy/secret/workflow alignment); 1 test, 0 failures. |
| `evidence/v1.0.0-rc.1/e2e/{manifest.json,metrics.json,junit.xml,logs/}` | Playwright E2E: **10 passed, 0 failed**, 164 s, against the rebuilt local Compose stack with the latest UI bundle; JUnit and stdout/stderr logs are included. |
| `evidence/v1.0.0-rc.1/security/controls.json`, `summary.md`, `controls.junit.xml` | ST-01–ST-16 controls: **16 PASS, 0 FAIL, 0 NOT_RUN, 0 BLOCKED**. ST-09 used the read-only Docker/proxy verifier against the live stack; active direct-egress probes and host firewall were not applied. The JUnit records 16 tests with 0 skipped. |
| `benchmarks/results/latest.json` (`LATEST` points to the current timestamped run) | Frozen A–F benchmark over 120 test tasks and corpus v1 (P09/P10); label **mock/replay**, live status **BLOCKED**. The latest run(s) recorded all arms at utility 1.0 under the deterministic mock; forecast baseline retained over ETS; transaction retrieval ran and document retrieval was NOT_RUN. Retrieval/precision and latency figures changed across runs; read the canonical file for current numbers. ST-11 baseline and disclosure-budget probe recorded; AC-09 passes under mock only. |
| `evidence/v1.0.0-rc.1/` release-gate directories | **All 7 suites passed**: `lint`, `static`, `unit` (441 tests), `integration` (29 passed, 1 skipped), `security` (pytest wrapper), `e2e` (10 passed) and `benchmark` (183 s), recorded by `scripts/verify_release.py` in separate invocations and aggregated into `evidence/v1.0.0-rc.1/manifest.json` + `checksums.sha256` by `scripts/assemble_evidence.py` (`7 passed, 0 failed, 0 skipped`). A single `strict --suite all` invocation was not run; `evidence/smoke/` is an earlier partial run. |

Most security controls are in-process checks using temporary SQLite and fake
clocks. ST-09 is a read-only Docker/proxy verifier check. These are valuable
regression evidence, but they do not replace active per-container egress
probes, host-firewall verification, a live provider run or a passing browser
E2E run.

## 6. Coverage

`pyproject.toml` configures branch coverage for `pvcfo`, omitting
`pvcfo/synthetic`, `pvcfo/benchmark` and `pvcfo/demo`, and sets `pytest-cov`
as a dependency. NFR-03's initial target is ≥85% branch coverage for the
ledger, privacy compiler and gateway core. **No coverage report exists** in the
evidence or workspace at this snapshot, so coverage is unmeasured. Suggested
command (not yet recorded as evidence):

```bash
.venv/bin/python -m pytest tests/unit \
  --cov=pvcfo --cov-branch --cov-report=term-missing --cov-report=xml:coverage.xml
```

Coverage is supplementary, not a substitute for security controls. The current
test suite's breadth and passing smoke run should not be read as a coverage
claim.

## 7. Mock versus live

| Path | Current environment |
| --- | --- |
| Provider | `MockProvider` deterministic, default and test provider; modes include valid, invalid_allocation, invalid_schema, invalid_ids, invalid_response, timeout, unavailable, rate_limit, bad_json. |
| Live DeepSeek | Configured but **NOT RUN**. No live request, capture, model digest, token/pricing or latency evidence exists. Live status is blocked/labelled accordingly. |
| Local LLM (Ollama) | Optional, default `none`; **NOT RUN** (no Ollama runtime/model provisioned). Classification unit tests use deterministic rules and fakes. |
| Local embeddings | Default hashing is unit-tested and used in the benchmark; the latest recorded transaction-retrieval run used it against Qdrant (document retrieval NOT_RUN). See `benchmarks/results/latest.json` for current recall/precision, which changed across runs. Ollama/fastembed embedding providers are optional and not exercised. |
| Tesseract OCR | Used in tests/images; no held-out OCR field-accuracy report exists (`AC-02` pending). |
| Browser/Playwright | **PASSED** 10/10 on 2026-12-22 against the real backend after rebuilding the API image with the latest UI bundle; evidence in `evidence/v1.0.0-rc.1/e2e/`. Screenshots still come from the dev mock, not from this acceptance run. |
| Host firewall / active egress probes | **NOT RUN**; ST-09 read-only topology/proxy checks pass, active probes and firewall rules not applied. |
| Performance | **NOT RUN**; no NFR-02 measurements (warm dashboard p95, scenario latency, OCR time). |
| Public demo | **NOT RUN**; no deployment, `AC-11` evidence or video (`AC-12`). |

## 8. CI and automated gates

`.github/workflows/ci.yml` (present at this snapshot) runs:

* Python lint and byte-compile;
* pytest unit suite on Python 3.12 (PVC_FO_PROFILE=test, as-of 2026-12-22);
* frontend `npm ci`, typecheck and build;
* static schema/policy/secret/workflow scan;
* integration tests with a Qdrant service container (CI-only key);
* on schedule/manual: integration plus security pytest suite, tolerating
  pytest exit code 5 when no tests are collected.

Not in CI: browser E2E, benchmark regression, live provider/local model runs,
egress-matrix Docker-stack test, host firewall, image/SBOM/SCA scan, coverage
threshold, backup/restore, demo deployment. There is no published PR job for
the Makefile `verify-release` strict gate.

## 9. NOT RUN / BLOCKED at this snapshot

* Active per-container egress probes (direct IP/DNS/IPv6/redirects) and host
  firewall application. The read-only ST-09 verifier check passed; all seven release-gate suites were recorded; see
  [threat-model.md](threat-model.md) and [operations.md](operations.md).
* Live DeepSeek synthetic call (and any second provider); no live capture.
* Real local Ollama model / fastembed; no model digests or latency.
* Playwright E2E/mobile acceptance: **PASSED** 10/10 against the local Compose
  stack on 2026-12-22; evidence in `evidence/v1.0.0-rc.1/e2e/`. A public-demo
  browser run remains NOT RUN.
* Document retrieval in the benchmark remains NOT_RUN (the latest recorded
  run executed transaction retrieval only). Qdrant integration tests passed
  against the local Qdrant (`29 passed, 1 skipped`).
* OCR field-accuracy report (AC-02), classification Macro-F1 report (AC-03),
  performance measurements (NFR-02), coverage (NFR-03), backup/restore, key
  rotation, index rebuild as an end-to-end operator exercise.
* Public demo deployment, AC-11, 60-second video (AC-12), social preview
  artwork.
* Formal penetration test, SBOM/SCA/image scan, complete third-party licence
  review.

## 10. Test integrity checklist

When adding or changing tests/evidence:

1. Use synthetic data and isolated temp DBs; never real records or secrets.
2. Record the exact command, commit/version, image/model/dataset digests,
   timestamp, hardware and artifact SHA-256 in the manifest.
3. Mark unavailable checks NOT RUN/BLOCKED with the reason and next step;
   never convert a skip into a pass.
4. Keep mock/replay and live evidence separate; do not label a mock run as
   live.
5. Add tests for new privacy/security controls (masking edge cases, policy
   digest, budget, IDs, malformed input, HTTP contracts).
6. Update this document, [traceability.md](traceability.md) and the relevant
   ADR when behaviour or evidence status changes.
