# Testing and evidence

Implementation snapshot: `v1.0.0-rc.2` (release label; package metadata still
reports `1.0.0rc1`), 2026-12-23. The test tree and evidence are still changing;
this document records the suites, commands, evidence layout and what was
**actually run**. A mock/replay or in-process check is not evidence of live
provider behaviour, and a screenshot is not evidence at all. **Passing tests or
a passing suite is not the same as acceptance-criterion compliance**; the
generated acceptance matrix is the independent AC assessment.

Related: [traceability.md](traceability.md),
[known-limitations.md](known-limitations.md), [benchmark.md](benchmark.md),
[benchmark-live.md](benchmark-live.md), [security-testing.md](security-testing.md),
[../SECURITY.md](../SECURITY.md), and the contracts in
[engineering-contracts.md](engineering-contracts.md).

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
| Integration | `tests/integration/` | pytest; the Qdrant test skips unless Qdrant is reachable; the n8n live test skips unless `PVC_FO_N8N_LIVE_TEST=1` (and an API key); the active-egress test skips unless `PVC_FO_RUN_ACTIVE_EGRESS=1` | Includes in-process egress-proxy allow/deny tests, an ingestion API smoke test, static n8n workflow checks, and Qdrant upsert/search/rebuild tests using throwaway collections. |
| Security controls (ST-01–ST-16) | `pvcfo/benchmark/security_lab.py`; runner `scripts/run_security_controls.py` | Most controls need no Docker or live cloud and use temporary SQLite/TestClient/fake clocks; ST-09 runs the **active** egress matrix and needs the complete stack | Writes `evidence/<release>/security/`. ST-01–ST-08/10–16 are in-process; ST-09 is active (107 checks, ~210 s) and reports `NOT_RUN` if the stack is incomplete. `tests/security/test_security_controls.py` is a pytest wrapper marked `security`. |
| Benchmark (FR-19, mock) | `pvcfo/benchmark/`; `scripts/run_benchmark.py` | Frozen corpus v1; Qdrant required for retrieval arm | A–F arms, leakage/canary accounting, forecast rolling-origin, retrieval, ST-11 baseline, disclosure-budget probe. `tests/benchmark/test_benchmark_harness.py` provides fast benchmark tests marked `benchmark`. |
| Live benchmark / rc.2 metrics | `pvcfo/benchmark/live.py`; `scripts/run_live_benchmark.py`; `scripts/evaluate_ocr_accuracy.py`, `evaluate_classification.py`, `report_routing.py`, `report_forecast.py`, `run_retrieval_eval.py` | Paid OpenRouter calls for the live benchmark (hard cap, separate evidence); other reports are local | Writes `benchmarks/results/live-*` and `evidence/v1.0.0-rc.2/{benchmark-live,metrics,retrieval}/`. Live results are separate from the frozen mock report; see [benchmark-live.md](benchmark-live.md). |
| Acceptance matrix | `scripts/acceptance_matrix.py` | Reads evidence and suite artifacts; no model calls | Generates `docs/acceptance-matrix.md` and `evidence/v1.0.0-rc.2/acceptance/acceptance-matrix.{md,json}` after final suites. Do not hand-edit the generated file. |
| E2E | `tests/e2e/` | Playwright 1.66; needs a running stack (real backend) | `specs/cockpit.spec.ts` has 10 tests across seven screens/auth/mobile. The rc.1 run **passed 10/10** on 2026-12-22 against the rebuilt local Compose stack (hybrid mock/replay; `E2E_BASE_URL=http://127.0.0.1:8000`); evidence in `evidence/v1.0.0-rc.1/e2e/`. The earlier failure was a stale UI bundle inside the API image, not a backend or spec defect. A public-demo/rc.2 browser run remains pending. |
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
make test-e2e          # Playwright tests against a running stack (rc.1: 10 passed)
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
.venv/bin/python scripts/evaluate_ocr_accuracy.py
.venv/bin/python scripts/evaluate_classification.py
.venv/bin/python scripts/report_routing.py
.venv/bin/python scripts/report_forecast.py
```

Other verification helpers:

```bash
.venv/bin/python infra/scripts/verify_egress_matrix.py
.venv/bin/python infra/scripts/verify_egress_matrix.py --active --json
.venv/bin/python scripts/active_egress_tests.py --json --evidence-dir evidence/v1.0.0-rc.2/egress
make evidence [RELEASE=v1.0.0-rc.2] [SUITE=unit]
make verify-release RELEASE=v1.0.0-rc.2
```

Live paid benchmark/smoke commands are **not** in CI and must not be run by
default. They are documented in [benchmark-live.md](benchmark-live.md) and
`evidence/v1.0.0-rc.2/live-smoke/README.md`; both enforce a hard cap and write
only synthetic evidence. Retrieval evaluation commands are in
[rag.md](rag.md#3-qdrant-index).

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
| `evidence/v1.0.0-rc.2/live-smoke/{README.md,smoke.json,smoke_run1_five_intents.json,portfolio_scenario_rerun.json}` | Live OpenRouter (`gpt-4.1-mini`, Azure, synthetic P10): **6/6** intents validated, provider cost **$0.02168**. First pass validated five intents and correctly denied the sixth; after clearing test gateway disclosure rows the sixth was rerun. Production budget remains 5/24h. |
| `evidence/v1.0.0-rc.2/benchmark-live/` and `benchmarks/results/live-20261223T085808Z/report.json` | Live 120-task A–F benchmark: A–D/F coverage 120/120; **A 0.9896, B 0.9854, C/D/F 1.0**; A leakage 2,820, B/C/D/F 0 (E not measured); invalid proposals A 5, B 7; **E 0/120 blocked** (local-model availability probe timed out; prior attempt preserved); spend **$1.400420 of $5.00**; **AC-09 PASS, AC-10 BLOCKED**. |
| `evidence/v1.0.0-rc.2/security/controls.json`, `summary.md`, `controls.junit.xml` | ST-01–ST-16: **16 PASS, 0 FAIL, 0 NOT_RUN, 0 BLOCKED**; ST-09 active matrix **107/107**; duration 260.5 s. Host firewall not applied. |
| `evidence/v1.0.0-rc.2/egress/` | 107/107 combined checks: 17 read-only + 90 active, plus isolated redirect lab, market ECB lab, isolated nftables netns 8/8. Active checks never call an inference endpoint (OpenRouter `GET /api/v1/models` only). |
| `evidence/v1.0.0-rc.2/metrics/{ocr,classification,routing,forecast_by_dimension}.json` | OCR 23 scanned statements/306 rows, 0 failures, held-out monetary 158/158; classification n=1,933, accuracy/macro-F1 1.0; routing 144/144 (test 120/120); forecast baseline MAE 70,984 EUR cents / WAPE 0.3177 / coverage 0.8011; scenario oracle 5/5. |
| `evidence/v1.0.0-rc.2/retrieval/` | fastembed multilingual MiniLM and hashing baseline each Recall@10 1.0 / citation precision 1.0 for 120 transaction and 120 document questions; 0 cross-profile violations; text statements/CSV only. |
| `evidence/v1.0.0-rc.2/local-ai/environment.json` | Host/Ollama environment (12 vCPU, 47 GiB RAM, no GPU, AVX2, Ollama 0.40.25, model list). Measured CPU timings are recorded in [rag.md](rag.md); there is no separate timing artifact in this evidence set. |
| `evidence/v1.0.0-rc.2/acceptance/acceptance-matrix.{md,json}` and `docs/acceptance-matrix.md` | Latest generated acceptance matrix plus integrity log, including the live benchmark/active-egress evidence. It is regenerated after final suites. Use the latest generated matrix; do not hardcode its counts. |
| `evidence/v1.0.0-rc.1/security/controls.json`, `summary.md`, `controls.junit.xml` | rc.1 ST-01–ST-16: **16 PASS**, ST-09 read-only live-stack checks. Superseded for rc.2 status by the active run above. |
| `benchmarks/results/latest.json` (`LATEST` points to the current timestamped run) | Frozen **mock/replay** A–F benchmark over 120 test tasks and corpus v1 (P09/P10); all arms utility 1.0 under the deterministic mock; transaction retrieval ran, document retrieval NOT_RUN; forecast baseline retained. The rc.2 live run is separate (`benchmark-live/`) and is not this file. |
| `evidence/v1.0.0-rc.1/` release-gate directories | rc.1: all 7 suites passed (`lint`, `static`, `unit` 441 tests, `integration` 29 passed/1 skipped, `security`, `e2e` 10 passed, `benchmark` 183 s), aggregated into `evidence/v1.0.0-rc.1/manifest.json` + checksums. A single `strict --suite all` invocation was not used. rc.2 suite bundles/aggregate are still being finalized. |

**Suite success is not AC compliance.** All seven rc.1 release-gate suites
passed, but the independent acceptance matrix still recorded FAIL/BLOCKED
criteria. Conversely, rc.2 has new live benchmark, OCR/classification, retrieval
and active-egress evidence, but the generated rc.2 acceptance matrix is not
final yet. Always read the latest generated acceptance matrix and the evidence
it cites; do not infer AC PASS from a green pytest run or a suite manifest.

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
| Live OpenRouter | **RAN** in rc.2: six-intent smoke 6/6; live benchmark A–D/F complete (AC-09 PASS); arm E blocked. Live status is separately labelled. |
| Live DeepSeek | Direct DeepSeek was **NOT RUN** in rc.2; OpenRouter was the live route. |
| Local LLM (Ollama) | Optional, default `none`; Ollama 0.40.25 is deployed on the VPS but **arm E is blocked** (0/120; local availability probe timed out; prior E attempt preserved) due to CPU speed. Classification unit tests use deterministic rules and fakes. |
| Local embeddings | Default hashing; rc.2 also evaluated fastembed multilingual MiniLM and a dedicated tuned local Ollama `bge-m3` run. All three reached recall@10 1.0 / citation precision 1.0 for transactions and documents (text statements only, 0 cross-profile violations; bge expected-set document recall 0.9417, 2361 points). Shared-service Ollama defaults were too slow; local 7B chat ~0.785 tok/s tuned, so arm E remains blocked. |
| Tesseract OCR | rc.2 report: all 23 scanned statements, 306/306 rows, 0 failures; mean confidence 0.944; held-out monetary 158/158. Receipts are not covered by that report. |
| Browser/Playwright | rc.1 **passed 10/10** on 2026-12-22 against the real backend after rebuilding the API image; evidence in `evidence/v1.0.0-rc.1/e2e/`. No public-demo/rc.2 browser run. Screenshots are rc.1 dev-mock artifacts. |
| Host firewall / active egress probes | Active probes **RAN** (107/107); **host firewall is NOT applied**. Isolated nftables netns test 8/8. |
| Performance | NFR-02 targets are **NOT RUN**; the live benchmark reports per-arm latency and the forecast/OCR/routing reports include some timings, but no warm-dashboard/scenario/10-page-OCR acceptance run. |
| Public demo | **NOT RUN**; no deployment, `AC-11` evidence, 60-second video (`AC-12`) or social artwork. |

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

## 9. NOT RUN / BLOCKED / skipped at this snapshot

* **Arm E / AC-10:** real local-LLM benchmark is blocked (0/120 coverage; local
  availability probe timed out; a prior E attempt is preserved; Ollama CPU too
  slow). AC-10 also still lacks the pre-existing high-risk threshold
  freeze/held-out denial gate.
* **Host firewall:** not applied on the shared host (active egress improved
  AC-05 evidence; host firewall remains a residual); only the isolated netns
  test ran. See
  [threat-model.md](threat-model.md) and [operations.md](operations.md).
* **Public demo / media:** AC-11 public demo, AC-12 60-second video,
  social-preview artwork and rc.2 real-stack screenshots are not produced. rc.1
  Playwright passed 10/10 locally, but no public-demo browser run exists.
* **Forecasting gaps:** non-EUR forecast accuracy and statistical by-scenario
  accuracy are `NOT_RUN` (base EUR only; no scenario labels). The deterministic
  scenario oracle passed 5/5.
* **Document coverage gaps:** retrieval evaluation skipped the 5 scanned
  statements and 14 receipts in P09/P10; the OCR report does not cover receipts.
* **rc.2 release evidence:** rc.2 unit/integration/e2e/lint/static/benchmark
  suite bundles and the strict aggregate are being finalized; the acceptance
  matrix may be regenerated again after final suites. No rc.2
  `verify-release` aggregate is recorded here.
* **Release quality gates:** NFR-02 performance, NFR-03 coverage (no coverage
  report), backup/restore, key rotation, and end-to-end operator index rebuild.
* **Skipped tests:** `tests/integration/test_workflows.py::test_live_n8n_workflows_active_when_requested`
  skips unless `PVC_FO_N8N_LIVE_TEST=1` and `N8N_API_KEY` are set;
  `tests/integration/test_rag_qdrant.py` skips without reachable Qdrant;
  `tests/integration/test_active_egress.py::test_active_egress_suite_passes_against_live_stack`
  skips unless `PVC_FO_RUN_ACTIVE_EGRESS=1`. These are expected opt-in skips,
  not passes.
* **Other:** formal penetration test, SBOM/SCA/image scan, complete third-party
  licence review, and the full OCR receipt-accuracy report.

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
