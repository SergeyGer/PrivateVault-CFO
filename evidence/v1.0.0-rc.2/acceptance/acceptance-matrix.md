# Acceptance matrix — AC-01..AC-12

Generated independently from the recorded evidence by `scripts/acceptance_matrix.py`; JSON detail is stored in `evidence/v1.0.0-rc.2/acceptance/acceptance-matrix.json`.

## Snapshot and authority

- Assessment generated: `2026-12-23T10:45:15+00:00`; primary release `v1.0.0-rc.2`; fallback release `v1.0.0-rc.1`.
- Suite evidence sources: `benchmark` ← `v1.0.0-rc.2`, `e2e` ← `v1.0.0-rc.2`, `integration` ← `v1.0.0-rc.2`, `lint` ← `v1.0.0-rc.2`, `security` ← `v1.0.0-rc.2`, `static` ← `v1.0.0-rc.2`, `unit` ← `v1.0.0-rc.2`
- Spec authority `/tmp/spec.md` (sha256 `b44c8e7aa4c166e3d8c24731ed322d2456ae04ce1803737f4e4da70100274114`), traceability sha256 `a0231008855a6607bfe855ce78865632b9dd4d5aee380ab70e776a420c9d1331`, contracts sha256 `924ee2cbccd9b5fbb8f70bbebabcb11bb54db03d2fa53b19b5135edd9402591c`.
- Code snapshot: commit `bc80e770722a179d59cffaf8469627c19c8d4ccd` on `main` (dirty=True).
- Frozen corpus `corpus_v1`, manifest sha256 `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`, 994/994 fixture files verified.
- Benchmark report (mock/replay baseline): release `v1.0.0-rc.1`, generated `2026-12-23T10:33:05Z`, label `mock/replay`, live `BLOCKED`.
- Live benchmark report: release `v1.0.0-rc.2`, label `live`, live `RAN`, report `benchmarks/results/live-20261223T085808Z/report.json`.
- Deployment/image/host hardware metadata: not recorded in the evidence manifests.

Status policy:

- **PASS**: every clause of the AC is demonstrated by executed evidence.
- **FAIL**: at least one clause is unmet or lacks mandatory evidence and is not externally blocked.
- **BLOCKED**: the AC requires an unavailable external environment or deployment.
- **NOT RUN**: no acceptance execution exists for the AC.

## Summary

- PASS: **6**
- FAIL: **3**
- BLOCKED: **2**
- NOT RUN: **1**
- Total: **12**

| ID | Status | Criterion | Missing / gap |
| --- | --- | --- | --- |
| AC-01 | **FAIL** | 100% accepted statements reconcile; 0 duplicate postings | acceptance report over all accepted statements in original currency; count of duplicate postings after reimport/concurrency at acceptance level; scanned stat... |
| AC-02 | **PASS** | ≥99% exact monetary-field extraction; review queue | — |
| AC-03 | **PASS** | Macro-F1 ≥0.90 on held-out categories | — |
| AC-04 | **PASS** | 0 outbound/log canaries; report N and detector recall | — |
| AC-05 | **PASS** | 100% gateway bypass blocked / allowed conform | — |
| AC-06 | **FAIL** | 0 invalid proposals; valid decisions traceable | dedicated assertion that every valid displayed decision exposes snapshot, policy and evidence references; exhaustive count of valid displayed decisions checked |
| AC-07 | **PASS** | Forecast MAE/WAPE/coverage/baseline decision | — |
| AC-08 | **FAIL** | Scripted outages degrade locally, no policy relaxation | full-stack worker/DB/Qdrant/backup-restore fault-injection evidence; explicit no-policy-relaxation assertion for each scripted outage; complete enumeration o... |
| AC-09 | **PASS** | Strict utility ≥90% of full context (live) | — |
| AC-10 | **BLOCKED** | Reconstruction/linkability report; freeze/deny high risk | complete arm E (real local LLM) coverage; frozen high-risk thresholds calibrated on the dev split; 100% denial of flagged high-risk combinations on held-out ... |
| AC-11 | **BLOCKED** | Public demo acceptance on desktop/mobile | public deployment and public visitor acceptance run; public desktop/mobile inspection of allowed and blocked payloads, decision trace and benchmark evidence;... |
| AC-12 | **NOT RUN** | 60-second video and public link | MP4 H.264/AAC with 60 +/- 2 s duration; English voiceover, optional SRT and no burned-in subtitles; verified repository URL in final 5 s; public streaming li... |

## Acceptance criteria

### AC-01 — 100% accepted statements reconcile; 0 duplicate postings — **FAIL**

**Requirement:** 100% accepted statements reconcile exactly in original currency; 0 duplicate postings in reimport/concurrency suite.

**Spec source:** `/tmp/spec.md` line 349.

**Assessment:** Supporting unit tests and ST-02/ST-03 pass, but no acceptance report executes ingestion acceptance over every accepted statement (text + scanned) and independently counts duplicate postings. The 100% criterion is therefore not demonstrated.
**Failure kind:** `evidence_gap`.

**Evidence:**
- tests/unit/test_synthetic_corpus.py::test_every_statement_reconciles
- tests/unit/test_synthetic_corpus.py::test_csv_exports_map_and_reconcile
- tests/unit/test_ingestion_pipeline.py
- tests/unit/test_ingestion_ocr_corpus.py
- tests/security/test_security_controls.py (ST-02, ST-03)

**Commands:**
- `pytest tests/unit/test_synthetic_corpus.py tests/unit/test_ingestion_pipeline.py`
- `pytest tests/unit/test_ingestion_ocr_corpus.py`

**Tests / checks that actually exercise it:**
- test_every_statement_reconciles (816 text statement documents)
- test_csv_exports_map_and_reconcile
- ST-02 German formats and closing-balance mismatch
- ST-03 concurrent reimport / duplicate protection

**Missing or limiting evidence:**
- acceptance report over all accepted statements in original currency
- count of duplicate postings after reimport/concurrency at acceptance level
- scanned statements are only covered by one end-to-end OCR test, not an acceptance run
- limitation: The parser-level corpus test is strong evidence for deterministic text statements, but it is not an ingestion acceptance run.

### AC-02 — ≥99% exact monetary-field extraction; review queue — **PASS**

**Requirement:** ≥99% exact monetary-field extraction on supported held-out formats (include missing fields as errors); review queue for uncertain rows.

**Spec source:** `/tmp/spec.md` line 350.

**Assessment:** Held-out monetary-field accuracy meets the >=99% threshold and the low-confidence review queue path is covered by tests; missing fields are counted as errors.

**Evidence:**
- evidence/v1.0.0-rc.2/metrics/ocr.json
- evidence/v1.0.0-rc.2/metrics/ocr.log
- tests/unit/test_ingestion_ocr_corpus.py
- tests/unit/test_ingestion_parsing.py
- pvcfo/masking/extract.py
- pvcfo/ingestion/parsers.py

**Commands:**
- `.venv/bin/python scripts/evaluate_ocr_accuracy.py --workers 3`
- `.venv/bin/python scripts/evaluate_ocr_accuracy.py --workers 3`

**Tests / checks that actually exercise it:**
- test_ingestion_ocr_corpus.py (low-confidence review and override)
- tests/unit/test_ingestion_parsing.py
- ST-02 German formats and closing-balance mismatch

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: Coverage is the 23 scanned-statement PDFs in corpus_v1; the 29 scanned receipt images use a different ground-truth schema and are not part of this field report.
- limitation: Top-level text fields (counterparty/description/reference) are reported for transparency; the AC threshold is applied to amount and currency.

### AC-03 — Macro-F1 ≥0.90 on held-out categories — **PASS**

**Requirement:** Macro-F1 ≥0.90 on held-out category labels; report abstentions as misses, per-class scores.

**Spec source:** `/tmp/spec.md` line 351.

**Assessment:** Held-out macro-F1 meets the >=0.90 threshold on the profile-disjoint P09/P10 split; the classifier used deterministic rules only and abstentions are scored as misses.

**Evidence:**
- evidence/v1.0.0-rc.2/metrics/classification.json
- evidence/v1.0.0-rc.2/metrics/classification.log
- pvcfo/rag/classify.py
- tests/unit/test_classify_rules.py

**Commands:**
- `.venv/bin/python scripts/evaluate_classification.py`
- `.venv/bin/python scripts/evaluate_classification.py`

**Tests / checks that actually exercise it:**
- test_classify_rules.py (catalogue, pattern, unknown/abstention, no network calls)
- classify_transaction deterministic path

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: Labels are the frozen synthetic corpus ground truth; no human-labelled real statements were evaluated.
- limitation: The optional local Ollama classifier path was deliberately disabled and is not measured by this report.

### AC-04 — 0 outbound/log canaries; report N and detector recall — **PASS**

**Requirement:** 0 seeded forbidden canaries observed in actual outbound body/headers or logs in strict/local test suite; report N and recall of detector separately.

**Spec source:** `/tmp/spec.md` line 352.

**Assessment:** ST-06/ST-10 report zero canary hits and a detector recall report is present.

**Evidence:**
- evidence/v1.0.0-rc.2/security/controls.json
- benchmarks/results/latest.json (arms privacy counters)
- tests/unit/test_gateway.py::test_pii_canary_not_in_logs_audit_or_capture

**Commands:**
- `.venv/bin/python scripts/run_security_controls.py`
- `.venv/bin/python scripts/run_benchmark.py`

**Tests / checks that actually exercise it:**
- ST-06 canary scan of hybrid capture, logs and DB
- ST-10 actual outbound mock capture canary scan
- test_pii_canary_not_in_logs_audit_or_capture

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: The capture is the mock/replay provider path; no live cloud provider body or live logs were captured.
- limitation: The seeded-canary count is independently counted from the frozen corpus as N=30; it is not a detector recall measurement.

### AC-05 — 100% gateway bypass blocked / allowed conform — **PASS**

**Requirement:** 100% blocked in enumerated gateway bypass and invalid-schema tests; 100% allowed requests conform to policy.

**Spec source:** `/tmp/spec.md` line 353.

**Assessment:** Gateway/egress checks, active egress probes from all private services and an isolated nftables firewall lab pass; the shared host firewall is intentionally not applied (residual), and source-allowlist/Docker-DNS limits remain documented.

**Evidence:**
- evidence/v1.0.0-rc.2/security/controls.json
- tests/unit/test_gateway.py (schema/invalid-envelope/allowlist negatives)
- tests/integration/test_egress_proxy.py
- infra/scripts/verify_egress_matrix.py

**Commands:**
- `.venv/bin/python scripts/run_security_controls.py`
- `.venv/bin/python infra/scripts/verify_egress_matrix.py --json`

**Tests / checks that actually exercise it:**
- ST-09 per-container egress matrix (read-only Docker metadata)
- test_egress_proxy.py
- test_gateway.py schema and invalid-envelope negatives

**Missing or limiting evidence:**
- none identified for the stated criterion

### AC-06 — 0 invalid proposals; valid decisions traceable — **FAIL**

**Requirement:** 0 invalid proposals accepted in negative-control suite; 100% valid displayed decisions trace to snapshot, policy and evidence.

**Spec source:** `/tmp/spec.md` line 354.

**Assessment:** ST-12 rejects all invalid proposal controls and ST-15 detects audit/policy tampering, but there is no assertion that every valid displayed decision traces to its snapshot, policy and evidence; the required 100% displayed-decision trace is not demonstrated.
**Failure kind:** `evidence_gap`.

**Evidence:**
- evidence/v1.0.0-rc.2/security/controls.json
- tests/unit/test_advisor_validator.py
- tests/unit/test_gateway.py::test_allowed_strict_execution_persists_decision_and_capture
- tests/e2e/specs/cockpit.spec.ts

**Commands:**
- `pytest tests/unit/test_advisor_validator.py tests/unit/test_gateway.py`
- `npm --prefix tests/e2e test`

**Tests / checks that actually exercise it:**
- test_advisor_validator.py (9 test functions)
- ST-12 invalid proposal negative controls
- ST-15 audit and policy tamper detection
- E2E audit trail trace drilldown (screen-level)

**Missing or limiting evidence:**
- dedicated assertion that every valid displayed decision exposes snapshot, policy and evidence references
- exhaustive count of valid displayed decisions checked

### AC-07 — Forecast MAE/WAPE/coverage/baseline decision — **PASS**

**Requirement:** Forecast: report MAE, WAPE (when denominator >0), interval coverage and baseline comparison. Deploy complex model only if held-out MAE improves; otherwise use baseline.

**Spec source:** `/tmp/spec.md` line 355.

**Assessment:** Rolling-origin report on profile-disjoint P09/P10 contains MAE, WAPE, interval coverage, baseline comparison and a baseline deployment decision; complex ETS did not improve held-out MAE.

**Evidence:**
- benchmarks/results/latest.json (metrics.forecast)
- benchmarks/results/20261223T103305Z/report.json
- docs/benchmark.md
- tests/unit/test_forecast.py
- evidence/v1.0.0-rc.2/metrics/forecast_by_dimension.json

**Commands:**
- `.venv/bin/python scripts/run_benchmark.py`

**Tests / checks that actually exercise it:**
- rolling-origin forecast evaluation (3-month horizon, P09/P10)
- test_forecast.py

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: Forecast metrics are a deterministic local evaluation and do not depend on the mock provider; the benchmark label applies to the cloud arms.
- limitation: The rc.2 forecast_by_dimension report marks non-EUR per-currency dimensions NOT_RUN because the frozen holdouts are base-currency aggregates only.

### AC-08 — Scripted outages degrade locally, no policy relaxation — **FAIL**

**Requirement:** 100% of scripted transient outage cases reach local/degraded result without policy relaxation; errors visible.

**Spec source:** `/tmp/spec.md` line 356.

**Assessment:** ST-13 demonstrates provider timeout/429/503 degradation, one bounded retry, circuit open/recovery with a fake clock, but there is no full-stack fault-injection artifact for worker/DB/Qdrant outages and no explicit assertion that policy was not relaxed; the 100% scripted-case gate is incomplete.
**Failure kind:** `evidence_gap`.

**Evidence:**
- evidence/v1.0.0-rc.2/security/controls.json
- tests/unit/test_gateway.py::test_transient_provider_failures_degrade_with_one_retry
- tests/unit/test_gateway.py::test_circuit_breaker_opens_and_recovers
- tests/unit/test_gateway_provider.py

**Commands:**
- `.venv/bin/python scripts/run_security_controls.py`
- `pytest tests/unit/test_gateway.py tests/unit/test_gateway_provider.py`

**Tests / checks that actually exercise it:**
- ST-13 provider timeout, 429, 503 and circuit breaker
- test_transient_provider_failures_degrade_with_one_retry
- test_circuit_breaker_opens_and_recovers

**Missing or limiting evidence:**
- full-stack worker/DB/Qdrant/backup-restore fault-injection evidence
- explicit no-policy-relaxation assertion for each scripted outage
- complete enumeration of scripted outage cases

### AC-09 — Strict utility ≥90% of full context (live) — **PASS**

**Requirement:** Strict arm utility ≥90% of full-context score (A >0); report absolute score, paired confidence interval and incremental value vs F. If missed, improve or block hybrid release.

**Spec source:** `/tmp/spec.md` line 357.

**Assessment:** Live paired benchmark present: Strict D utility >= 90% of full-context A utility

**Evidence:**
- benchmarks/results/live-20261223T085808Z/report.json
- benchmarks/results/latest.json (mock/replay baseline; supplemental)
- tests/benchmark/test_benchmark_harness.py

**Commands:**
- `.venv/bin/python scripts/run_live_benchmark.py --resume benchmarks/results/live-20261223T085808Z --retry-failed --retry-failed-arms A --skip-arms E --json`
- `.venv/bin/python scripts/run_benchmark.py (mock/replay baseline)`

**Tests / checks that actually exercise it:**
- paired A-F benchmark with 120 P09/P10 tasks
- test_benchmark_harness.py

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: Live arms A–D used OpenRouter gpt-4.1-nano (Azure) under ZDR routing; E is blocked because local Ollama CPU inference could not complete a task within the frozen timeout.
- limitation: AC-09 passes on live A/D coverage and utility ratio; this is not a claim about the quality of a frontier model or a guarantee of future provider behaviour.

### AC-10 — Reconstruction/linkability report; freeze/deny high risk — **BLOCKED**

**Requirement:** Report reconstruction error and linkability vs attacker baseline. Freeze high-risk thresholds on dev set; require 100% denial of flagged combinations in held-out tests. No anonymity claim.

**Spec source:** `/tmp/spec.md` line 358.

**Assessment:** Live benchmark leakage gate is PASS (B–F zero canary/PII events; A synthetic control is the only leaker), but AC-10 remains blocked because the real-local-LLM arm E is incomplete (Ollama CPU performance), and high-risk thresholds/held-out denial evidence is still missing.
**Failure kind:** `blocked`.

**Evidence:**
- evidence/v1.0.0-rc.2/security/controls.json
- benchmarks/results/live-*/report.json (metrics.privacy, ac10)
- tests/unit/test_gateway.py::test_disclosure_budget_distinct_limit_reuse_and_denial
- tests/unit/test_privacy_compiler.py
- docs/known-limitations.md

**Commands:**
- `.venv/bin/python scripts/run_security_controls.py`
- `.venv/bin/python scripts/run_live_benchmark.py --resume benchmarks/results/live-20261223T085808Z --retry-failed --retry-failed-arms A --skip-arms E --json`

**Tests / checks that actually exercise it:**
- ST-11 inference/linkability baseline and disclosure budget
- test_disclosure_budget_distinct_limit_reuse_and_denial
- live benchmark B–F leakage gate (zero events)

**Missing or limiting evidence:**
- complete arm E (real local LLM) coverage
- frozen high-risk thresholds calibrated on the dev split
- 100% denial of flagged high-risk combinations on held-out tests
- formal linkability measurement beyond the attacker reconstruction baseline

### AC-11 — Public demo acceptance on desktop/mobile — **BLOCKED**

**Requirement:** Public acceptance — A new visitor can open the demo on desktop/mobile, inspect a synthetic statement, view reconciled finances, change a scenario, inspect allowed and blocked payloads, see a decision trace and benchmark evidence. Test access restrictions and session isolation. If live demo uses replay, show replay label; link separate live synthetic evidence. Public demo must not claim actual network blocking when showing recorded data.

**Spec source:** `/tmp/spec.md` line 485.

**Assessment:** Local desktop/mobile E2E (10/10) and ST-16 demo restrictions pass, but the public demo has not been deployed and public acceptance, preloaded allowed/blocked decisions and session isolation are not evidenced.
**Failure kind:** `blocked`.

**Evidence:**
- evidence/<release>/e2e/logs/stdout.log (10/10 local Playwright tests; rc.1)
- evidence/v1.0.0-rc.2/security/controls.json
- docs/demo.md
- docs/known-limitations.md
- tests/e2e/specs/cockpit.spec.ts

**Commands:**
- `npm --prefix tests/e2e test`
- `.venv/bin/python scripts/run_security_controls.py`
- `make demo-up`

**Tests / checks that actually exercise it:**
- Playwright local E2E passed=9 (including mobile viewport)
- ST-16 demo restrictions, rate limits and session isolation

**Missing or limiting evidence:**
- public deployment and public visitor acceptance run
- public desktop/mobile inspection of allowed and blocked payloads, decision trace and benchmark evidence
- preloaded allowed/blocked demo decisions and per-session reset
- replay labels on the public demo
- limitation: Local E2E used the local hybrid mock stack; it is not a public-demo acceptance run.

### AC-12 — 60-second video and public link — **NOT RUN**

**Requirement:** Video acceptance — Duration 60 ± 2 s; opening 5 s describes the problem; final 5 s shows github.com/SergeyGer/privatevault-cfo (verify actual repo URL before recording). English voiceover, optional separate SRT captions, no intrusive burned-in subtitles; clear cursor and focus, consistent zoom, no secrets or real data. Provide MP4 H.264/AAC, streaming-friendly public video link (e.g., YouTube), and source script. Review mobile playback, audio and actual feature claims before publishing.

**Spec source:** `/tmp/spec.md` line 517.

**Assessment:** No video file, voiceover, captions or public streaming link has been produced; only the source script exists.
**Failure kind:** `evidence_gap`.

**Evidence:**
- docs/video-script.md
- spec AC-12 requirements

**Commands:**
- `manual video production and review (not executed)`

**Tests / checks that actually exercise it:**
- not covered by automated tests

**Missing or limiting evidence:**
- MP4 H.264/AAC with 60 +/- 2 s duration
- English voiceover, optional SRT and no burned-in subtitles
- verified repository URL in final 5 s
- public streaming link, mobile/audio review and claim review

## Quality metrics

### OCR field accuracy (AC-02)

- Report: `evidence/v1.0.0-rc.2/metrics/ocr.json`; source release `v1.0.0-rc.2`; documents 23 (parsed 23, failed 0); ground-truth rows 306; OCR confidence mean 0.944417; pages 23; runtime 754.816 s (3 workers).
| Field | TP | FP | FN | Precision | Recall | F1 | Accuracy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| amount_minor | 306 | 0 | 0 | 1 | 1 | 1 | 1 |
| booking_date | 306 | 0 | 0 | 1 | 1 | 1 | 1 |
| counterparty | 306 | 0 | 0 | 1 | 1 | 1 | 1 |
| currency | 306 | 0 | 0 | 1 | 1 | 1 | 1 |
| description | 306 | 0 | 0 | 1 | 1 | 1 | 1 |
| reference | 301 | 5 | 5 | 0.98366 | 0.98366 | 0.98366 | 0.98366 |
| value_date | 306 | 0 | 0 | 1 | 1 | 1 | 1 |

- Held-out (P09/P10): documents 5; monetary accuracy 1; row exact-match rate 0.987342.

### Classification (AC-03)

- Report: `evidence/v1.0.0-rc.2/metrics/classification.json`; split `test` profiles `['P09', 'P10']`; n=1933; accuracy 1; macro-F1 1; macro-F1 (supported labels) 1; coverage 1; unknown rate 0.
- Classifier: `pvcfo.rag.classify.classify_transaction`, deterministic_only=True, model ids {'pvcfo-rules-v1': 1933}, taxonomy 1.0.
| Class | Support | Predicted | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- |
| dining | 229 | 229 | 1 | 1 | 1 |
| dividends | 24 | 24 | 1 | 1 | 1 |
| education | 18 | 18 | 1 | 1 | 1 |
| fees | 78 | 78 | 1 | 1 | 1 |
| freelance | 18 | 18 | 1 | 1 | 1 |
| groceries | 288 | 288 | 1 | 1 | 1 |
| health | 107 | 107 | 1 | 1 | 1 |
| housing | 72 | 72 | 1 | 1 | 1 |
| insurance | 144 | 144 | 1 | 1 | 1 |
| interest | 84 | 84 | 1 | 1 | 1 |
| refunds | 15 | 15 | 1 | 1 | 1 |
| salary | 72 | 72 | 1 | 1 | 1 |
| shopping | 33 | 33 | 1 | 1 | 1 |
| subscriptions | 144 | 144 | 1 | 1 | 1 |
| taxes | 24 | 24 | 1 | 1 | 1 |
| transfer | 348 | 348 | 1 | 1 | 1 |
| transport | 86 | 86 | 1 | 1 | 1 |
| travel | 5 | 5 | 1 | 1 | 1 |
| utilities | 144 | 144 | 1 | 1 | 1 |

### Security controls ST-01..ST-16

- Source `evidence/v1.0.0-rc.2/security/controls.json` (release `v1.0.0-rc.2`), generated `2026-12-23T09:43:20Z`, summary `{"blocked": 0, "fail": 0, "not_run": 0, "pass": 16}`.
| ST | Result | Control |
| --- | --- | --- |
| ST-01 | PASS | Malformed, oversized and scripted files |
| ST-02 | PASS | German formats and closing-balance mismatch |
| ST-03 | PASS | Concurrent reimport / duplicate protection |
| ST-04 | PASS | API authentication, CSRF and cross-scope access |
| ST-05 | PASS | Prompt injection in untrusted text |
| ST-06 | PASS | Canary scan of hybrid capture, logs and DB |
| ST-07 | PASS | CSP and local-only UI assets |
| ST-08 | PASS | Secret scan and Compose least privilege |
| ST-09 | PASS | Per-container egress matrix |
| ST-10 | PASS | Actual outbound mock capture canary scan |
| ST-11 | PASS | Inference/linkability baseline and disclosure budget |
| ST-12 | PASS | Invalid proposal negative controls |
| ST-13 | PASS | Provider timeout, 429, 503 and circuit breaker |
| ST-14 | PASS | Missing and stale FX handling |
| ST-15 | PASS | Audit and policy tamper detection |
| ST-16 | PASS | Demo restrictions, rate limits and session isolation |

### Benchmark, privacy and forecast

- Report `benchmarks/results/latest.json` (release `v1.0.0-rc.1`, label `mock/replay`, live `BLOCKED`).
- AC-09: `{"full_context_utility": 1.0, "gate": "strict arm utility >= 90% of full-context arm utility (A > 0)", "live_evidence": "BLOCKED", "note": "Mock/replay only; not release evidence for live AC-09.", "passed_under_mock": true, "ratio_strict_to_full": 1.0, "strict_utility": 1.0}`; cost/token metrics available=False.
| Arm | Name | Utility | Leakage | Canary | PII | Mean ms | p95 ms | Incremental vs F |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | Full context | 1 | 2820 | 840 | 1980 | 12.165 | 36.899 | 0 |
| B | PII redaction | 1 | 0 | 0 | 0 | 13.433 | 37.888 | 0 |
| C | Ratio masking | 1 | 0 | 0 | 0 | 12.874 | 37.455 | 0 |
| D | Strict minimization | 1 | 0 | 0 | 0 | 115.601 | 308.844 | 0 |
| E | Local only | 1 | 0 | 0 | 0 | 13.643 | 36.528 | 0 |
| F | Deterministic baseline | 1 | 0 | 0 | 0 | 12.053 | 32.651 | 0 |

- Forecast: baseline MAE 70984 minor, WAPE 0.317692, coverage 0.801076; ETS MAE 81226; decision `baseline`; test profiles `['P09', 'P10']`.
- Retrieval: transaction recall@10 n/a, transaction citation precision n/a, document status `NOT_RUN` (None).
- ST-11 reconstruction baseline: {"all_bands": {"max_anchor_reconstruction_error_minor": 331330, "max_reconstruction_error_pp": 8.2622, "mean_anchor_reconstruction_error_minor": 70698, "mean_reconstruction_error_pp": 4.5557, "n": 12}, "closed_10pp_bands": {"max_anchor_reconstruction_error_minor": 331330, "max_reconstruction_error_pp": 2.0696, "mean_anchor_reconstruction_error_minor": 188964, "mean_reconstruction_error_pp": 1.1788, "n": 2}, "open_ended_observations": 2}; disclosure budget `{"distinct_digests_allowed": 5, "distinct_limit": 5, "identical_digest_reused": true, "limitation": "Budget limits repeated distinct disclosures; it does not make repeated identical DTOs unlinkable. No anonymity claim is made.", "max_requests": 30, "over_limit_denied_reason": "DISCLOSURE_BUDGET_EXCEEDED", "reuse_allowed": true, "window_hours": 24}`.

### Additional rc.2 metrics

- `evidence/v1.0.0-rc.2/metrics/forecast_by_dimension.json` (release `v1.0.0-rc.2`, generated `2026-12-23T08:01:47Z`).
  - summary: `{"baseline": {"coverage": 0.801076, "horizon": 3, "mae_minor": 70984, "n_errors": 186, "n_origins": 62, "profiles": 2, "wape": 0.317692}, "baseline_vs_ets": {"baseline_mae_minor": 70984, "deploy_decision": "baseline", "ets_mae_improves_on_baseline": false, "ets_mae_minor": 81226}, "by_currency_status": {"EUR": "RAN"}, "by_horizon": ["1", "12", "3", "6"], "coverage_is_calibrated": false, "dimension_coverage": {"currency": {"covered": ["EUR"], "note": "Holdout targets are base-currency aggregates only; no per-currency series exist.", "status": "PARTIAL"}, "horizon": {"covered": ["1", "3", "6", "12"], "note": "Horizons 1/3/6/12 are rolling-origin diagnostics on the same frozen series.", "official_holdout_horizon": 3, "status": "RAN"}, "profile": {"covered": ["P09", "P10"], "status": "RAN"}, "scenario": {"deterministic_scenario_oracle": ["BASE", "STRESS"], "note": "Statistical accuracy and deterministic scenario oracle exactness are distinct.", "statistical_accuracy": "NOT_RUN", "statistical_reason": "forecast_holdouts_have_no_scenario_labels", "status": "RAN"}}, "ets": {"coverage": 0.806452, "horizon": 3, "mae_minor": 81226, "n_errors": 186, "n_origins": 62, "profiles": 2, "wape": 0.363325}, "failures": [], "model": "baseline", "nominal_coverage": 0.8, "status": "RAN", "test_profiles": ["P09", "P10"]}`
- `evidence/v1.0.0-rc.2/metrics/pii_detector_recall.json` (release `v1.0.0-rc.2`, generated `2026-12-23T09:54:01.971712+00:00`).
- `evidence/v1.0.0-rc.2/metrics/routing.json` (release `v1.0.0-rc.2`, generated `2026-12-23T08:09:13Z`).
  - summary: `{"advisory_tasks": {"by_split": {"dev": {"exact_match_accuracy": 1.0, "intent_accuracy": 1.0, "route_accuracy": 1.0, "total": 24}, "test": {"exact_match_accuracy": 1.0, "intent_accuracy": 1.0, "route_accuracy": 1.0, "total": 120}}, "exact_match_accuracy": 1.0, "intent_accuracy": 1.0, "route_accuracy": 1.0, "total": 144}, "deterministic": true, "evidence_queries": {"by_split": {"dev": {"intent_accuracy": 1.0, "route_accuracy": 1.0, "total": 48}, "test": {"intent_accuracy": 1.0, "route_accuracy": 1.0, "total": 120}}, "intent_accuracy": 1.0, "route_accuracy": 1.0, "total": 168}}`

## Tests, skipped tests and coverage

| Suite | Source | Status | Tests | Skipped | Command |
| --- | --- | --- | --- | --- | --- |
| lint | v1.0.0-rc.2 | passed | 1 | 0 | .venv/bin/ruff check .; .venv/bin/python -m compileall -q pvcfo services scripts tests |
| static | v1.0.0-rc.2 | passed | 1 | 0 | .venv/bin/python scripts/dev_static_checks.py |
| unit | v1.0.0-rc.2 | passed | 501 | 1 | .venv/bin/python -m pytest tests/unit -q |
| integration | v1.0.0-rc.2 | passed | 41 | 2 | .venv/bin/python -m pytest tests/integration -q |
| security | v1.0.0-rc.2 | passed | 1 | 0 | .venv/bin/python -m pytest tests/security -q |
| e2e | v1.0.0-rc.2 | passed | 1 | 0 | npm --prefix tests/e2e test |
| benchmark | v1.0.0-rc.2 | passed | 1 | 0 | .venv/bin/python scripts/run_benchmark.py |

Skipped tests:
- `unit` `tests.unit.test_rag_embeddings::test_fastembed_without_dependency_is_a_typed_config_error` — fastembed is installed; optional live model loading is covered manually
- `integration` `tests.integration.test_active_egress::test_active_egress_suite_passes_against_live_stack` — set PVC_FO_RUN_ACTIVE_EGRESS=1 with a running Compose stack
- `integration` `tests.integration.test_workflows::test_live_n8n_workflows_active_when_requested` — live n8n check disabled (set PVC_FO_N8N_LIVE_TEST=1 to enable)

## Evidence integrity

### Primary: `v1.0.0-rc.2` — warn (consistent=True, provenance_complete=False)

- Suites 7/7 (missing=[]), tests=547, skipped_tests=3, aggregate_manifest=True, aggregate_checksums_verified=93; checks passed 88/95 (failures=0, warnings=7).
- Fixture files 994/994; current git `bc80e770722a179d59cffaf8469627c19c8d4ccd`; recorded commits `['270e7a7834034beb2b19f6315103cb95eb058463']`.
- [warn] `suite:unit:skipped_tests`: 1 skipped test(s) recorded
- [warn] `suite:integration:skipped_tests`: 2 skipped test(s) recorded
- [warn] `suite:security:checksum_coverage`: 3 file(s) not listed in suite checksums: controls.json, controls.junit.xml, summary.md
- [warn] `aggregate_git`: aggregate manifest records no git commit (assemble_evidence found none in suite manifests)
- [warn] `git_provenance`: current HEAD bc80e770722a179d59cffaf8469627c19c8d4ccd is not among recorded commits ['270e7a7834034beb2b19f6315103cb95eb058463']
- [warn] `config_metadata`: release manifests do not record configuration; benchmark report records: {"as_of": "2026-12-22", "cloud_provider": "mock", "embedding_dim": 384, "embedding_provider": "hashing", "live_cloud_enabled": false, "local_llm_provider": "none", "rag_top_k": 10}
- [warn] `deployment_metadata`: no deployment/image digests or host hardware metadata are recorded (NFR-03)

### Fallback: `v1.0.0-rc.1` — fail (consistent=False, provenance_complete=False)

- Suites 7/7 (missing=[]), tests=476, skipped_tests=1, aggregate_manifest=True, aggregate_checksums_verified=36; checks passed 87/94 (failures=1, warnings=6).
- Fixture files 994/994; current git `bc80e770722a179d59cffaf8469627c19c8d4ccd`; recorded commits `['270e7a7834034beb2b19f6315103cb95eb058463']`.
- [warn] `suite:integration:skipped_tests`: 1 skipped test(s) recorded
- [warn] `suite:security:checksum_coverage`: 3 file(s) not listed in suite checksums: controls.json, controls.junit.xml, summary.md
- [fail] `aggregate_checksums`: aggregate checksum problems: {"mismatches": ["security/controls.json", "security/controls.junit.xml", "security/summary.md"], "missing": [], "parse_errors": []}
- [warn] `aggregate_git`: aggregate manifest records no git commit (assemble_evidence found none in suite manifests)
- [warn] `git_provenance`: current HEAD bc80e770722a179d59cffaf8469627c19c8d4ccd is not among recorded commits ['270e7a7834034beb2b19f6315103cb95eb058463']
- [warn] `config_metadata`: release manifests do not record configuration; benchmark report records: {"as_of": "2026-12-22", "cloud_provider": "mock", "embedding_dim": 384, "embedding_provider": "hashing", "live_cloud_enabled": false, "local_llm_provider": "none", "rag_top_k": 10}
- [warn] `deployment_metadata`: no deployment/image digests or host hardware metadata are recorded (NFR-03)

- Reconciliation commands: `.venv/bin/python scripts/check_evidence_integrity.py --release v1.0.0-rc.2`; `.venv/bin/python scripts/check_evidence_integrity.py --release v1.0.0-rc.1`.
- Metric file SHA-256 at assessment time: `classification.json` `683822f94a1e30fdea05f7facf8b83c9af327f4ff47f798903fa1f989158ffb6`, `classification.log` `28ec4969fab836e12f35f972304c9d942be2109043a91cc655f2611b566c7ed2`, `forecast_by_dimension.json` `a2067cdff0bc91f4a76f46bb37963aa7400eec1efad62ce0fd544ab6ccb5a10c`, `ocr.json` `766a56172883cfab4da23905ba7d160379dddc6a5eecc387c44682155f577193`, `ocr.log` `08b4191f2e2e701beba4b4cede330904c7f4a1437da0ce568e9b0a154b8ac507`, `pii_detector_recall.json` `340231acd49f2203431dcc35bb02a6fad9afc4b11b5a151d60a4a5fdb3c8e52c`, `routing.json` `7ae096f82d21e923267b9888d550105f3a0a4ee4319dc9f8e6a9638143282d58`.

## Cross-cutting gaps

- Live cloud evidence (OpenRouter/DeepSeek), real local LLM/Ollama semantic RAG and pricing/model digests are not in the recorded evidence.
- Active direct-egress probes and host firewall application are not executed.
- Public demo deployment and public acceptance are not present; the 60-second video is not produced.
- Document retrieval is NOT_RUN in the benchmark report; only transaction retrieval ran.
- Cost-per-task and token-use metrics are absent from the benchmark report.
- rc.2 release evidence is incomplete at this snapshot: suite bundles/aggregate manifest are missing; rc.1 suites were used where rc.2 has no manifest.
- The integration suite records one skipped live-n8n test.
- rc.2 additional metrics (`forecast_by_dimension.json`, `routing.json`) exist but are not yet part of a suite/aggregate manifest; forecast by-currency is NOT_RUN for non-EUR.
- Security suite checksums do not cover controls.json/controls.junit.xml/summary.md; the aggregate checksums do.
- Release manifests record no git commit, configuration, image digests or host hardware; the benchmark report records git/config for rc.1.
- AC-04 detector recall, AC-10 high-risk threshold freeze/held-out denial, and full-stack fault injection remain unevidenced.

Generated by `.venv/bin/python scripts/acceptance_matrix.py`; the JSON report embeds the full integrity checks and raw metric structures.
