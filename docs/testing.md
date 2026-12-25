# Testing and evidence

Implementation snapshot: `v1.0.0-rc.4` (release label; package metadata reports
`1.0.0rc4`), 2026-12-25. The test tree and evidence are still changing; the rc.4
release tag `v1.0.0-rc.4` is published and final provenance is PASS; the rc.4 public demo and
60-second video have passed AC-11 and AC-12. This document
records the suites, commands, evidence layout and what was **actually run**. A
mock/replay or in-process check is not evidence of live provider behaviour, and
a screenshot is not evidence at all. **Passing tests or a passing suite is not
the same as acceptance-criterion compliance**; the latest generated acceptance
matrix is the independent AC assessment.

Related: [traceability.md](traceability.md),
[known-limitations.md](known-limitations.md), [benchmark.md](benchmark.md),
[benchmark-live.md](benchmark-live.md), [benchmark-live-repeats.md](benchmark-live-repeats.md),
[retrieval-extended.md](retrieval-extended.md), [risk-evaluation.md](risk-evaluation.md),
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
| Live benchmark / metrics | `pvcfo/benchmark/live.py`; `scripts/run_live_benchmark.py`; `scripts/aggregate_live_repeats.py`, `reconcile_openrouter_usage.py`, `evaluate_ocr_accuracy.py`, `evaluate_classification.py`, `report_routing.py`, `report_forecast.py`, `run_retrieval_eval.py`, `scripts/run_arm_e.py` | Paid OpenRouter calls for the live benchmark (hard cap, separate evidence); Arm E/Ollama and other reports are local | Writes `benchmarks/results/live-*`, `benchmarks/results/arm-e-*`; rc.4 Arm E/RAG-HARD evidence under `evidence/v1.0.0-rc.4/{arm-e,rag-hard}/`; rc.3 live repeats are historical under `evidence/v1.0.0-rc.3/benchmark-repeats/`. Live results are separate from the frozen mock report; see [benchmark-live-repeats.md](benchmark-live-repeats.md) and [arm-e.md](arm-e.md). |
| RAG-HARD-01 gate | `pvcfo/rag/gate.py`, `pvcfo/benchmark/rag_hard.py`; `scripts/run_rag_hard_gate.py` | Frozen `datasets/synthetic/rag_hard_v1/`; local embedding providers (BGE-M3 via Ollama, MiniLM, hashing); no cloud | Held-out 235 (177 answerable/58 unanswerable) plus separate expanded 58 unanswerable; primary BGE-M3. Writes `evidence/v1.0.0-rc.4/rag-hard/` and `metrics/rag_hard_gate.json`. `tests/unit/test_rag_gate.py` and `test_rag_hard_regression.py` run in CI. See [rag-hard-gate.md](rag-hard-gate.md). |
| Acceptance matrix | `scripts/acceptance_matrix.py` | Reads evidence and suite artifacts; no model calls | Generates `docs/acceptance-matrix.md` and `evidence/v1.0.0-rc.4/acceptance/acceptance-matrix.{md,json}` after final suites. Do not hand-edit the generated file. |
| E2E | `tests/e2e/` | Playwright 1.66; needs a running stack (real backend) | `specs/cockpit.spec.ts` has 10 tests across seven screens/auth/mobile. rc.1 passed 10/10. rc.4 local and public demo acceptance passed (22 screenshots each, desktop + mobile), the rc.4 `e2e` suite passed, and the rc.4 video/public-review checks passed; **AC-11 and AC-12 PASS**. |
| Evidence/release | `scripts/verify_release.py`; `Makefile`; `scripts/collect_release_provenance.py` | Runs selected suites and writes manifests/JUnit/logs/checksums; provenance tooling exists | Suites with missing prerequisites are SKIPPED; `--strict` turns skips into failure. rc.4 final clean-checkout provenance run PASS (9/9 suites on commit `816a6e6`). |
| Static checks | `scripts/dev_static_checks.py` | Python + PyYAML | Schema/policy parsing, secret-pattern scan, workflow validation, egress allowlist alignment. Not a full SCA/SBOM/image scan. |
| CI | `.github/workflows/ci.yml` | GitHub Actions | Lint/compile, unit (with tesseract installed), frontend typecheck/build, static checks, new `security-controls` and `rag-gate` jobs, Qdrant integration; manual/nightly integration+security. No live provider, browser E2E, host-firewall matrix, image scan or SCA job. |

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
.venv/bin/python scripts/active_egress_tests.py --json --evidence-dir evidence/v1.0.0-rc.4/egress
make evidence [RELEASE=v1.0.0-rc.4] [SUITE=unit]
make verify-release RELEASE=v1.0.0-rc.4

# Final RAG-HARD-01 held-out provider runs and aggregate
.venv/bin/python scripts/run_rag_hard_gate.py --aggregate
# Arm E (local-only; no paid cloud)
.venv/bin/python scripts/run_arm_e.py --help
```

Live paid benchmark/smoke commands are **not** in CI and must not be run by
default. They are documented in [benchmark-live.md](benchmark-live.md),
[benchmark-live-repeats.md](benchmark-live-repeats.md) and
`evidence/v1.0.0-rc.2/live-smoke/README.md`; they enforce a hard cap and write
only synthetic evidence. The rc.3 repeats documented spend and account
reconciliation in `evidence/v1.0.0-rc.3/benchmark-repeats/`. Retrieval
evaluation commands are in [rag.md](rag.md#3-qdrant-index).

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
| `evidence/v1.0.0-rc.4/acceptance/acceptance-matrix.{md,json}` and `docs/acceptance-matrix.md` | rc.4 generated matrix (2026-12-25T13:52:29Z): **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN**. AC-11 passes on the rc.4 public demo and AC-12 on the rc.4 video/public-review evidence. Mandatory gates are separate: RAG-HARD-01 PASS, PV-1302-ARM-E PASS, NET-ENFORCE-01 PASS, PV-1301-OPENROUTER-ZDR PASS, PV-1305-PROVENANCE PASS. Final matrix regenerated after provenance PASS (2026-12-25T13:52:29Z; 12/12). |
| `evidence/v1.0.0-rc.4/rag-hard/` and `metrics/rag_hard_gate.json` | **RAG-HARD-01 PASS** on frozen 235 held-out (177 answerable/58 unanswerable) plus separate 58 unanswerable; BGE-M3 primary: Tx R@10 1.000000, Doc R@10 0.994350, Tx precision 0.988701, Doc precision 0.985876, detection 1.000000, false abstention 0.000000, false citations 0, cross-profile 0, oracle 120/120; old nine 9/9, expanded 58/58; MiniLM/hashing identical decisions. |
| `evidence/v1.0.0-rc.4/arm-e/` and `metrics/arm_e_summary.json` | **Arm E 3/3 repeats**, 120/120 E + 120/120 F each; repeat 1 0.89375, repeats 2/3 0.854167, combined 0.867361 (CI 0.854167–0.879861), validity 0.469444, failures 0, outbound leakage 0, response leakage 192, p50/p95 50.99/109.38 s, 2.4332 tok/s pooled. 7B post-selection reference: 12 attempted, 9 complete, 3 parse errors, utility 0.666667. |
| `evidence/v1.0.0-rc.4/security/` | ST-01–ST-16 **16/16 PASS**, active egress **107/107**, redirect 16/16, firewall netns 8/8; N8N owner-password rotation, obsolete salt-backup removal, secret scan 190 findings/0 real; OpenRouter project-key guardrail **BLOCKED**; host firewall not applied. |
| `evidence/v1.0.0-rc.4/{lint,static,unit,integration,security,e2e,benchmark}/` and `manifest.json` | rc.4 suite runs passed on 2026-12-25; `benchmark` is the mock/replay rerun. Suite bundles do not equal AC compliance. |
| `evidence/v1.0.0-rc.4/{public-demo,screenshots,e2e}/` | rc.4 local and public demo acceptance passed (22 screenshots each, desktop + mobile), e2e suite passed; **AC-11 PASS**. Public URL is an ephemeral Cloudflare quick tunnel. |
| `evidence/v1.0.0-rc.4/video/` | 60.000 s 1920×1080 H.264/AAC media checks, public HTTP 200/206, mobile 390×844 playback and review evidence; **AC-12 PASS**. Review URL is an ephemeral Quick Tunnel; no YouTube upload. |
| `evidence/v1.0.0-rc.4/provenance/` | Final provenance PASS: clean-checkout 9/9 suites on commit `816a6e6`; 0 blockers. |
| Historical rc.3 `evidence/v1.0.0-rc.3/acceptance/{acceptance-matrix.json,ingestion,traceability,fault-injection}/` | rc.3 matrix at generation: **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN** (including rc.3 AC-12); superseded for rc.4. Ingestion 859/859 accepted and 100% reconciled, 23/23 scans via OCR, 0 duplicate postings, 8,636/8,636 ledger matches; traceability 60 displayed (30 valid, 100% traced), 43 invalid/0 accepted; fault injection 10/10 cases, 126/126 checks, no policy relaxation. |
| Historical rc.3 `evidence/v1.0.0-rc.3/security/` | ST-01–ST-16 **16/16 PASS**, ST-09 active **107/107**, redirect 16/16, firewall netns 8/8; salt rotation, secret scan (0 real/suspected) and OpenRouter privacy check (account FAIL/BLOCKED). Host firewall not applied. |
| Historical rc.3 `evidence/v1.0.0-rc.3/benchmark-repeats/` and `metrics/benchmark_repeats.json` | Three complete A–D/F repeats; AC-09 PASS in all three; documented spend $4.15282928 of $5.00; account residual $0.01252510; as-run and current-detector leakage reported. Arm E not included. |
| Historical rc.3 `evidence/v1.0.0-rc.3/retrieval/` and `metrics/retrieval_extended.json` | Extended 180-question retrieval v2, 203 docs/448 chunks incl. scans/receipts, 0 skipped; best bge-m3 citation precision 0.8407/0.8417; unanswerable 0/9 abstention; base 120 questions 1.0/1.0/1.0. Superseded as release gate by rc.4 RAG-HARD-01; retained as history. |
| Historical rc.3 `evidence/v1.0.0-rc.3/risk/` and `metrics/reidentification.json` | Frozen high-risk gate: 16/16 held-out high-risk denied, 17/17 ordinary allowed, 0 false denials; known-anchor mean 3.0087 pp; linkability 0.3333 after gate; budget concurrency 5/5, overspend 0; mock arm D utility 1.0 before/after. Retained as AC-10 evidence in rc.4. |
| Historical rc.3 `evidence/v1.0.0-rc.3/screenshots/local-acceptance.json` and `public-demo/` | Local isolated-demo desktop/mobile acceptance passed (22 screenshots); public quick-tunnel acceptance passed (15/15 checks, 22 screenshots, 14 curl checks). Tunnel is ephemeral. rc.3 AC-11 PASS; **not rc.4 evidence**. |
| Historical rc.3 `evidence/v1.0.0-rc.3/reasoning/` | Frozen 40-task reasoning benchmark config/manifest only; no results (NOT RUN). |
| Historical rc.3 `benchmarks/results/arm-e-20261224T130500Z/` | Dev pilot reports (3B selected, 4B); repeat 1 complete (120/120 E, 120/120 F; 1/3 repeats; repeat 2 F-only partial, repeat 3 not started). Superseded by rc.4 3/3 repeats. |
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
| Historical rc.3 `evidence/v1.0.0-rc.3/acceptance/acceptance-matrix.{md,json}` and `docs/acceptance-matrix.md` | rc.3 matrix plus integrity log, including rc.3 ingestion/traceability/fault-injection and live-repeat evidence. The current `docs/acceptance-matrix.md` is the rc.4 generated matrix; regenerate rather than hand-edit. |
| `evidence/v1.0.0-rc.1/security/controls.json`, `summary.md`, `controls.junit.xml` | rc.1 ST-01–ST-16: **16 PASS**, ST-09 read-only live-stack checks. Superseded for rc.2 status by the active run above. |
| `benchmarks/results/latest.json` (`LATEST` points to `20261225T062806Z`) | rc.4 **mock/replay** A–F rerun over 120 test tasks and corpus v1 (P09/P10); all arms utility 1.0 under the deterministic mock; live status BLOCKED; transaction retrieval ran, document retrieval NOT_RUN; forecast baseline retained. No new paid cloud calls. The rc.2 live run is separate (`benchmark-live/`) and is not this file. |
| `evidence/v1.0.0-rc.1/` release-gate directories | rc.1: all 7 suites passed (`lint`, `static`, `unit` 441 tests, `integration` 29 passed/1 skipped, `security`, `e2e` 10 passed, `benchmark` 183 s), aggregated into `evidence/v1.0.0-rc.1/manifest.json` + checksums. A single `strict --suite all` invocation was not used. rc.2 suite bundles/aggregate are still being finalized. |

**Suite success is not AC compliance.** The rc.4 suite runs passed (lint,
static, unit, integration, security, benchmark), yet the rc.4 acceptance matrix
records **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN** and the mandatory
gates PV-1301 and PV-1305 are PASS. rc.3's 12/12 matrix was historical and
included rc.3 evidence. Always read the latest generated acceptance matrix and
the evidence it cites; do not infer AC PASS from a green pytest run or a suite
manifest. A 12/12 matrix would still not authorize `v1.0.0`.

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
| Live OpenRouter | **RAN** in rc.2 (six-intent smoke 6/6; benchmark A–D/F) and rc.3 (three complete A–D/F repeats; AC-09 PASS). rc.4 made **no new paid cloud calls**. Live status is separately labelled; OpenRouter final read-only verification with the signed owner evidence is `ready_for_closure` / `owner_attested_ready` (effective ZDR true all five groups, models available via Azure; residual accepted as documented unresolved); PV-1301 is PASS. |
| Live DeepSeek | Direct DeepSeek was **NOT RUN** in rc.2; OpenRouter was the live route. |
| Local LLM (Ollama) | Optional, default `none`; Ollama 0.40.25 is deployed on the VPS. rc.4 selected `qwen2.5:3b-instruct-q4_K_M` on frozen dev tasks and completed **3/3** held-out repeats (120/120 E, 120/120 F each; combined utility 0.867361, CI 0.854167–0.879861, validity 0.469444, failures 0, outbound leakage 0, response leakage 192, p50/p95 50.99/109.38 s). The 7B row is a post-selection reference (12 attempted, 9 complete, 3 parse errors, utility 0.666667). Classification unit tests use deterministic rules and fakes. |
| Local embeddings | Default hashing; rc.2 text-only evaluation reached recall@10 1.0 / precision 1.0. rc.3 extended v2 (180 queries, 203 docs/448 chunks) reported lower hard-query precision (best bge-m3 0.8407/0.8417) and 0/9 unanswerable abstention; rc.4 **RAG-HARD-01 PASS** on a new frozen 235-query set + separate 58 unanswerable (BGE-M3 primary; Tx R@10 1.000000, Doc R@10 0.994350, precision 0.988701/0.985876, detection 1.000000, false abstention 0.000000, false citations 0, oracle 120/120). |
| Tesseract OCR | rc.2 report: all 23 scanned statements, 306/306 rows, 0 failures; mean confidence 0.944; held-out monetary 158/158. Receipts are not covered by that report. |
| Browser/Playwright | rc.1 **passed 10/10**; rc.3 local/public quick-tunnel acceptance is historical. rc.4 local and public acceptance passed (22 screenshots each, desktop + mobile), the rc.4 e2e suite passed, and the rc.4 video/public-review checks passed; **AC-11 and AC-12 PASS**. Public demo and video review URLs are ephemeral quick tunnels. |
| Host firewall / active egress probes | Active probes **RAN** (107/107), redirect 16/16, isolated nftables netns 8/8; **host firewall is NOT applied** and no host change was made. |
| Performance | NFR-02 targets are **NOT RUN**; the live benchmark reports per-arm latency and the forecast/OCR/routing reports include some timings, but no warm-dashboard/scenario/10-page-OCR acceptance run. |
| Public demo | **PASS (AC-11) for rc.4** via an ephemeral Cloudflare quick tunnel (22 desktop/mobile screenshots); rc.3 acceptance is historical. The rc.4 60-second video (AC-12) is **PASS** (60.000 s, public HTTP 200/206, mobile playback); its review page is another ephemeral tunnel and no YouTube upload was made. Social artwork exists; owner upload pending. |

## 8. CI and automated gates

`.github/workflows/ci.yml` (present at this snapshot) runs:

* Python lint and byte-compile;
* pytest unit suite on Python 3.12 (PVC_FO_PROFILE=test, as-of 2026-12-22) with
  tesseract `eng+deu` installed;
* frontend `npm ci`, typecheck and build;
* static schema/policy/secret/workflow scan;
* new `security-controls` job (pytest security suite) and `rag-gate` job
  (RAG gate/regression tests);
* integration tests with a Qdrant service container (CI-only key);
* on schedule/manual: integration plus security pytest suite, tolerating
  pytest exit code 5 when no tests are collected.

Not in CI: browser E2E, full benchmark regression, live provider/local model
runs, egress-matrix Docker-stack test, host firewall, image/SBOM/SCA scan,
coverage threshold, backup/restore, demo deployment. There is no published PR
job for the Makefile `verify-release` strict gate; branch protection for `main`
is enabled (PR-only, required CI checks, linear history, no force pushes or
deletions, enforced for administrators).

## 9. NOT RUN / BLOCKED / skipped at this snapshot

* **Acceptance:** AC-11 (public demo) and AC-12 (60-second video) are **PASS**
  on the rc.4 evidence (ephemeral quick tunnels; 22 screenshots; video 60.000 s,
  public HTTP 200/206, mobile playback). rc.3 demo/video media is historical,
  not rc.4 evidence. Mandatory gates PV-1301 and PV-1305 are PASS; a 12/12 AC
  matrix would still not authorize `v1.0.0`.
* **Host firewall:** not applied on the shared host (rc.4 active egress 107/107,
  redirect 16/16 pass; isolated netns 8/8); no host change was made. See
  [threat-model.md](threat-model.md) and [operations.md](operations.md).
* **Provenance (PV-1305):** `evidence/v1.0.0-rc.4/provenance/` is final:
  tested runtime == `816a6e6`, clean-checkout 9/9, images/models/rc.3
  preservation PASS, 0 blockers. A fresh provenance run on the final v1.0.0
  commit is required before a v1.0.0 tag.
* **OpenRouter project-key ZDR (PV-1301): PASS.** Final read-only verification
  with the signed owner evidence is `ready_for_closure` / `owner_attested_ready`
  (18/18 checks pass or owner-attested; effective ZDR true all five groups; paid
  and free training disabled; models/Azure PASS; dedicated
  PrivateVault-CFO-Privacy guardrail, Safety Retention/logging/publication/
  inheritance/key exclusivity owner-attested; residual USD 0.01252510 accepted
  as documented unresolved). No account-wide ZDR claim.
* **Forecasting gaps:** non-EUR forecast accuracy and statistical by-scenario
  accuracy are `NOT_RUN` (base EUR only; no scenario labels). The deterministic
  scenario oracle passed 5/5.
* **Retrieval gaps:** RAG-HARD-01 passes on the new frozen set; documented
  residual limits are held-out authoring bias, three `FX Transfer`
  extra-citation queries and one German document-recall miss. The rc.3 extended
  v2 0/9 unanswerable abstention is historical. The OCR field-accuracy report
  still does not cover receipts.
* **Reasoning benchmark:** frozen 40-task config/manifest only; no results
  (NOT RUN); separate from release gates.
* **rc.4 release evidence:** suite bundles exist for lint/static/unit/
  integration/security/e2e/benchmark and the acceptance matrix is 12/12, but
  strict rc.4 provenance PASS (clean-checkout 9/9, 0 blockers). The rc.4 demo/video evidence reports
  `1.0.0rc4`; the local API image may still report `1.0.0rc3` and final
  local/demo images still need a rebuild from the rc.4 commit.
* **Release quality gates:** NFR-02 performance, NFR-03 coverage (no coverage
  report), backup/restore, end-to-end key rotation, and operator index rebuild.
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
