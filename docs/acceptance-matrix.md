# Acceptance matrix — AC-01..AC-12

Generated independently from the recorded evidence by `scripts/acceptance_matrix.py`; JSON detail is stored in `evidence/v1.0.0-rc.4/acceptance/acceptance-matrix.json`.

## Snapshot and authority

- Assessment generated: `2026-12-25T07:39:33+00:00`; primary release `v1.0.0-rc.4`; fallback release `v1.0.0-rc.3`.
- Suite evidence sources: `benchmark` ← `v1.0.0-rc.4`, `e2e` ← `v1.0.0-rc.4`, `integration` ← `v1.0.0-rc.4`, `lint` ← `v1.0.0-rc.4`, `security` ← `v1.0.0-rc.4`, `static` ← `v1.0.0-rc.4`, `unit` ← `v1.0.0-rc.4`
- Spec authority `/tmp/spec.md` (sha256 `b44c8e7aa4c166e3d8c24731ed322d2456ae04ce1803737f4e4da70100274114`), traceability sha256 `e3eb06fcce0903683c305c81e733b7a166ee4e33ff87ef588260584d34af9149`, contracts sha256 `924ee2cbccd9b5fbb8f70bbebabcb11bb54db03d2fa53b19b5135edd9402591c`.
- Code snapshot: commit `816a6e61dddc05814c1c0db5a558875589673592` on `main` (dirty=True).
- Frozen corpus `corpus_v1`, manifest sha256 `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`, 994/994 fixture files verified.
- Benchmark report (mock/replay baseline): release `v1.0.0-rc.4`, generated `2026-12-25T06:28:06Z`, label `mock/replay`, live `BLOCKED`.
- Live benchmark report: release `v1.0.0-rc.2`, label `live`, live `RAN`, report `benchmarks/results/live-20261224T121508Z/report.json`.
- Deployment/image/host hardware metadata: not recorded in the evidence manifests.

Status policy:

- **PASS**: every clause of the AC is demonstrated by executed evidence.
- **FAIL**: at least one clause is unmet or lacks mandatory evidence and is not externally blocked.
- **BLOCKED**: the AC requires an unavailable external environment or deployment.
- **NOT RUN**: no acceptance execution exists for the AC.

## Summary

- PASS: **12**
- FAIL: **0**
- BLOCKED: **0**
- NOT RUN: **0**
- Total: **12**

**Release decision:** candidate `v1.0.0-rc.4`; `v1.0.0` authorized: **False**. Do not create v1.0.0; resolve the listed mandatory release blockers, regenerate the matrix, obtain owner approval and then tag/release v1.0.0.

- blocker: PV-1301-OPENROUTER-ZDR: PV-1301 OpenRouter effective project-key policy is BLOCKED: guardrails_assigned: no PrivateVault CFO guardrail assignment could be confirmed from the API; guardrail_scope: dedicated PrivateVault CFO key guardrail assignment is not confirmed; workspace_scope: key-only workspace scope and unchanged global privacy settings require owner confirmation; zdr_required_all_groups: target key effective data_policy.zdr_required is false for: anthropic, openai, google, xai, other. Project-key guardrail/owner evidence is required; no account-wide ZDR claim is made.

## Mandatory release gates (separate from AC-01..AC-12)

These gates are additional mandatory release requirements. They are reported separately from the acceptance criteria; a 12/12 AC PASS does not override a failed or unrun gate.

| Gate | Status | Requirement | Reason / blocker |
| --- | --- | --- | --- |
| RAG-HARD-01 | **PASS** | Evidence grounding and abstention | All mandatory RAG-HARD-01 thresholds satisfied simultaneously on the frozen held-out set. |
| PV-1302-ARM-E | **PASS** | Arm E full 3 repeats and 7B dev pilot | Arm E has 3/3 complete repeats and the 12-task 7B dev pilot is complete. |
| PV-1301-OPENROUTER-ZDR | **BLOCKED** | Effective ZDR-only routing, no Safety Retention/training fallback, logging off, allowlist | PV-1301 OpenRouter effective project-key policy is BLOCKED: guardrails_assigned: no PrivateVault CFO guardrail assignment could be confirmed from the API; guardrail_scope: dedicated PrivateVault CFO key guardrail assignment is not confirmed; workspace_scope: key-only workspace scope and unchanged global privacy settings require owner confirmation; zdr_required_all_groups: target key effective data_policy.zdr_required is false for: anthropic, openai, google, xai, other. Project-key guardrail/owner evidence is required; no account-wide ZDR claim is made. |
| PV-1305-PROVENANCE | **PASS** | Tested runtime == released commit; clean-checkout release-gate tests; image/model/config hashes | Tested runtime hashes equal the rc.4 commit; clean-checkout release-gate suites PASS; image/model/config hashes recorded; rc.3 cloud evidence preserved with equivalence; skipped tests explained. |
| NET-ENFORCE-01 | **PASS** | Deployment-specific network enforcement (egress allowlist, gateway source restriction, isolated networks); no unapproved host firewall change | Deployment-specific network enforcement verified: backend containers are internal-only, only egress-proxy reaches the non-internal egress network, port-relay exposes loopback-only ports through a non-masqueraded edge network, proxy destination/source allowlists and gateway OpenRouter restrictions match the release, and the active/isolated egress suites pass. The optional host firewall is intentionally not applied and no host firewall change was made. |

**Owner approvals / decisions required before v1.0.0:**

- Explicit owner approval to create the v1.0.0 tag and release (not granted in rc.4; rc.4 only).
- Owner visual review/approval of the updated rc.4 screenshots and 60-second video before external promotion.
- Owner approval to upload the Social Preview artwork to GitHub (not uploaded by automation).
- Owner approval + tested rollback plan before any global/host firewall change; rc.4 does not modify host firewall rules.

## Acceptance criteria (AC-01..AC-12)

| ID | Status | Criterion | Missing / gap |
| --- | --- | --- | --- |
| AC-01 | **PASS** | 100% accepted statements reconcile; 0 duplicate postings | — |
| AC-02 | **PASS** | ≥99% exact monetary-field extraction; review queue | — |
| AC-03 | **PASS** | Macro-F1 ≥0.90 on held-out categories | — |
| AC-04 | **PASS** | 0 outbound/log canaries; report N and detector recall | — |
| AC-05 | **PASS** | 100% gateway bypass blocked / allowed conform | — |
| AC-06 | **PASS** | 0 invalid proposals; valid decisions traceable | — |
| AC-07 | **PASS** | Forecast MAE/WAPE/coverage/baseline decision | — |
| AC-08 | **PASS** | Scripted outages degrade locally, no policy relaxation | — |
| AC-09 | **PASS** | Strict utility ≥90% of full context (live) | — |
| AC-10 | **PASS** | Reconstruction/linkability report; freeze/deny high risk | — |
| AC-11 | **PASS** | Public demo acceptance on desktop/mobile | — |
| AC-12 | **PASS** | 60-second video and public link | — |

### AC-01 — 100% accepted statements reconcile; 0 duplicate postings — **PASS**

**Requirement:** 100% accepted statements reconcile exactly in original currency; 0 duplicate postings in reimport/concurrency suite.

**Spec source:** `/tmp/spec.md` line 349.

**Assessment:** Executed ingestion acceptance reconciled 100% of accepted statements/CSV exports in original currency (including scanned statements via OCR); reimport, overlap and concurrent-import suites recorded zero duplicate postings and the golden ledger matched.

**Evidence:**
- evidence/v1.0.0-rc.4/metrics/ingestion_acceptance.json
- evidence/v1.0.0-rc.4/security/controls.json
- tests/unit/test_synthetic_corpus.py
- tests/unit/test_ingestion_ocr_corpus.py
- tests/security/test_security_controls.py (ST-02, ST-03)

**Commands:**
- `.venv/bin/python scripts/run_acceptance_ingestion.py`
- `pytest tests/unit/test_synthetic_corpus.py tests/unit/test_ingestion_ocr_corpus.py`

**Tests / checks that actually exercise it:**
- AC-01 executed ingestion/ledger reconciliation acceptance
- ST-02 German formats and closing-balance mismatch
- ST-03 concurrent reimport / duplicate protection

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: The acceptance run uses the frozen synthetic corpus and temp SQLite ingestion path; it is not evidence about real bank statements.
- limitation: The golden ledger is the synthetic corpus oracle; scanned statements are covered by the OCR path in this run.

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
- evidence/v1.0.0-rc.4/security/controls.json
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
- evidence/v1.0.0-rc.4/security/controls.json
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

### AC-06 — 0 invalid proposals; valid decisions traceable — **PASS**

**Requirement:** 0 invalid proposals accepted in negative-control suite; 100% valid displayed decisions trace to snapshot, policy and evidence.

**Spec source:** `/tmp/spec.md` line 354.

**Assessment:** Executed displayed-decision acceptance verified 100% of valid displayed decisions trace to a persisted snapshot, policy, consent/capture TTL and resolvable evidence, with the displayed payload hash stored in the audit trace; 0 invalid proposals were accepted in the negative-control suite (ST-12 PASS).

**Evidence:**
- evidence/v1.0.0-rc.4/metrics/decision_trace_acceptance.json
- evidence/v1.0.0-rc.4/security/controls.json
- tests/unit/test_advisor_validator.py
- tests/unit/test_gateway.py::test_allowed_strict_execution_persists_decision_and_capture
- tests/e2e/specs/cockpit.spec.ts

**Commands:**
- `.venv/bin/python scripts/run_acceptance_trace.py`
- `pytest tests/unit/test_advisor_validator.py tests/unit/test_gateway.py`

**Tests / checks that actually exercise it:**
- AC-06 executed displayed-decision traceability acceptance
- ST-12 invalid proposal negative controls
- ST-15 audit and policy tamper detection
- E2E audit trail trace drilldown (screen-level)

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: The trace acceptance exercises the real API/advisor/gateway stack in-process with a real local gateway HTTP service and temporary SQLite databases; it does not replace the browser E2E audit drilldown.
- limitation: The decision set is synthetic and covers all six intents across the ten synthetic profiles.

### AC-07 — Forecast MAE/WAPE/coverage/baseline decision — **PASS**

**Requirement:** Forecast: report MAE, WAPE (when denominator >0), interval coverage and baseline comparison. Deploy complex model only if held-out MAE improves; otherwise use baseline.

**Spec source:** `/tmp/spec.md` line 355.

**Assessment:** Rolling-origin report on profile-disjoint P09/P10 contains MAE, WAPE, interval coverage, baseline comparison and a baseline deployment decision; complex ETS did not improve held-out MAE.

**Evidence:**
- benchmarks/results/latest.json (metrics.forecast)
- benchmarks/results/20261225T062806Z/report.json
- docs/benchmark.md
- tests/unit/test_forecast.py

**Commands:**
- `.venv/bin/python scripts/run_benchmark.py`

**Tests / checks that actually exercise it:**
- rolling-origin forecast evaluation (3-month horizon, P09/P10)
- test_forecast.py

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: Forecast metrics are a deterministic local evaluation and do not depend on the mock provider; the benchmark label applies to the cloud arms.
- limitation: The rc.2 forecast_by_dimension report marks non-EUR per-currency dimensions NOT_RUN because the frozen holdouts are base-currency aggregates only.

### AC-08 — Scripted outages degrade locally, no policy relaxation — **PASS**

**Requirement:** 100% of scripted transient outage cases reach local/degraded result without policy relaxation; errors visible.

**Spec source:** `/tmp/spec.md` line 356.

**Assessment:** Executed full-stack fault injection covered cloud provider timeout/429/503/circuit, local-model outage, database/gateway-DB/Qdrant outages and no-cloud denial/local-only cases; every case reached a local/degraded or explicit-error outcome with persistent policy/consent/feature digests and no policy relaxation.

**Evidence:**
- evidence/v1.0.0-rc.4/metrics/fault_injection_acceptance.json
- evidence/v1.0.0-rc.4/security/controls.json
- tests/unit/test_gateway.py::test_transient_provider_failures_degrade_with_one_retry
- tests/unit/test_gateway.py::test_circuit_breaker_opens_and_recovers
- tests/unit/test_gateway_provider.py

**Commands:**
- `.venv/bin/python scripts/run_fault_injection_acceptance.py`
- `.venv/bin/python scripts/run_security_controls.py`

**Tests / checks that actually exercise it:**
- AC-08 full-stack fault-injection acceptance
- ST-13 provider timeout, 429, 503 and circuit breaker
- no-policy-relaxation assertions for every scripted outage

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: Fault injection uses the real API/advisor/gateway stack with real temp databases and controlled provider/Qdrant/DB fault boundaries; it does not physically power off the shared host.
- limitation: The recovery claim covers the scripted transient cases and the exercised restart/retry paths, not arbitrary failures.

### AC-09 — Strict utility ≥90% of full context (live) — **PASS**

**Requirement:** Strict arm utility ≥90% of full-context score (A >0); report absolute score, paired confidence interval and incremental value vs F. If missed, improve or block hybrid release.

**Spec source:** `/tmp/spec.md` line 357.

**Assessment:** Live paired benchmark present: Strict D utility >= 90% of full-context A utility

**Evidence:**
- benchmarks/results/live-20261224T121508Z/report.json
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

### AC-10 — Reconstruction/linkability report; freeze/deny high risk — **PASS**

**Requirement:** Report reconstruction error and linkability vs attacker baseline. Freeze high-risk thresholds on dev set; require 100% denial of flagged combinations in held-out tests. No anonymity claim.

**Spec source:** `/tmp/spec.md` line 358.

**Assessment:** Independent re-identification/disclosure-risk evidence is complete: thresholds frozen on DEV before held-out evaluation; 100% denial (16/16) of flagged held-out high-risk combinations across known-anchor, narrow-band+anchor, differencing and linkability classes; 17/17 ordinary requests allowed with 0 false denials; known-anchor reconstruction error and linkability measured vs attacker baseline; concurrent disclosure budget 5 allowed/5 denied with overspend 0; restart persistence; no policy relaxation. This is a policy evaluation, not an anonymity or differential-privacy proof.

**Evidence:**
- evidence/v1.0.0-rc.3/metrics/reidentification.json
- evidence/v1.0.0-rc.4/arm-e/arm_e_summary.json
- evidence/v1.0.0-rc.4/security/controls.json
- benchmarks/results/live-*/report.json (A–F leakage gate)
- docs/risk-evaluation.md

**Commands:**
- `.venv/bin/python scripts/run_reidentification_eval.py finalize`
- `.venv/bin/python scripts/run_disclosure_budget_eval.py all`
- `.venv/bin/python scripts/run_arm_e.py --resume --repeats 3 --assemble-evidence`
- `.venv/bin/python scripts/run_security_controls.py`

**Tests / checks that actually exercise it:**
- ST-11 known-anchor attacker baseline and disclosure budget
- test_privacy_risk_gate.py
- test_disclosure_budget_runtime.py
- Arm E full 120-task local benchmark

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: Risk thresholds are calibrated on synthetic DEV fixtures and the held-out suite is synthetic (16 high-risk combinations in 4 classes plus 17 ordinary requests); this is not an anonymity/DP proof or a completeness claim.
- limitation: Per PV-1203, AC-10 is assessed independently of the Arm E performance issue; the Arm E local gate and its repeated-run requirement are reported separately under PV-1204/AC-09 benchmark evidence (see arm_e_gate).
- limitation: The full known-anchor assessment relies on the signed compiler risk context; direct gateway callers without that context still receive structural narrow-band, linkability and disclosure-history checks.

### AC-11 — Public demo acceptance on desktop/mobile — **PASS**

**Requirement:** Public acceptance — A new visitor can open the demo on desktop/mobile, inspect a synthetic statement, view reconciled finances, change a scenario, inspect allowed and blocked payloads, see a decision trace and benchmark evidence. Test access restrictions and session isolation. If live demo uses replay, show replay label; link separate live synthetic evidence. Public demo must not claim actual network blocking when showing recorded data.

**Spec source:** `/tmp/spec.md` line 485.

**Assessment:** Public acceptance was executed against the deployed Cloudflare quick-tunnel URL: desktop + mobile visitors opened the synthetic-only demo, inspected a statement/reconciliation, changed a scenario, inspected allowed and blocked replay payloads, decision trace and benchmark/evidence pages; anonymous access denied with no data leak; session-cookie isolation, CSRF and demo guards enforced; replay labels shown and no claim of live network blocking. The tunnel is ephemeral and must be replaced for a durable public deployment.

**Evidence:**
- evidence/v1.0.0-rc.4/public-demo/acceptance.json
- evidence/<release>/public-demo/http-checks.json
- evidence/<release>/public-demo/screenshots/
- evidence/<release>/screenshots/local-acceptance.json
- evidence/v1.0.0-rc.4/security/controls.json
- docs/demo.md
- docs/known-limitations.md
- tests/e2e/rc3-demo.mjs

**Commands:**
- `make demo-up && make seed-demo`
- `node tests/e2e/rc3-demo.mjs local`
- `cloudflared tunnel --url http://127.0.0.1:28000`
- `RC3_MODE=public node tests/e2e/rc3-demo.mjs public`

**Tests / checks that actually exercise it:**
- Playwright local E2E passed=10
- Public desktop/mobile acceptance against the tunnel URL
- ST-16 demo restrictions, rate limits and session isolation

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: The public demo is an isolated synthetic-only replay/mock deployment with a documented synthetic demo credential; it is not a live cloud assistant or a real-data product.
- limitation: All visitors share the seeded synthetic demo workspace; per-visitor isolation/reset is not implemented (session cookies and CSRF are isolated).
- limitation: The Cloudflare quick-tunnel URL is ephemeral and is not a durable public deployment; the demo shows replay/mock evidence and does not claim live network blocking.
- limitation: Local browser E2E and ST-16 pass; the public run used the same isolated compose project and tested anonymous denial, session isolation and demo guards.

### AC-12 — 60-second video and public link — **PASS**

**Requirement:** Video acceptance — Duration 60 ± 2 s; opening 5 s describes the problem; final 5 s shows github.com/SergeyGer/privatevault-cfo (verify actual repo URL before recording). English voiceover, optional separate SRT captions, no intrusive burned-in subtitles; clear cursor and focus, consistent zoom, no secrets or real data. Provide MP4 H.264/AAC, streaming-friendly public video link (e.g., YouTube), and source script. Review mobile playback, audio and actual feature claims before publishing.

**Spec source:** `/tmp/spec.md` line 517.

**Assessment:** The 60-second English video is produced and verified: 60.000 s, 1920x1080 H.264/AAC (48 kHz stereo), 30 fps, embedded English mov_text plus separate SRT/VTT, poster, source script and final-timeline. The first 5 s state the problem and the final 5 s show the verified repository URL. A public review page (Cloudflare quick tunnel to a byte-range server) served the MP4 with HTTP 200/206 and the video played on a 390x844 mobile viewport in Playwright Chromium (readyState 4, advancing playback, no page errors). The lasting public link is the GitHub-hosted MP4 in this public repository; no YouTube upload is made.

**Evidence:**
- docs/video/privatevault-cfo-60s.mp4
- docs/video/privatevault-cfo-60s.srt
- docs/video/privatevault-cfo-60s-poster.png
- docs/video-script.md
- evidence/v1.0.0-rc.4/video/public-acceptance.json
- evidence/<release>/video/README.md

**Commands:**
- `node tests/e2e/rc3-video.mjs`
- `python3 evidence/v1.0.0-rc.4/video/range-server.py`
- `ffprobe -v error -show_format -show_streams -of json docs/video/privatevault-cfo-60s.mp4`

**Tests / checks that actually exercise it:**
- AC-12 video media/stream/caption checks
- Public review page HTTP 200/206 byte-range checks
- Mobile 390x844 Playwright playback (readyState 4, currentTime advancing, no errors)

**Missing or limiting evidence:**
- none identified for the stated criterion
- limitation: The public video review page is an ephemeral Cloudflare quick tunnel; the durable public link is the MP4 committed to the public GitHub repository (no YouTube/streaming-platform upload; owner approval and real-device review remain owner actions).
- limitation: Recorded from the isolated synthetic demo image built from the rc.3 candidate worktree while package metadata still reported 1.0.0rc2; rebuild/re-record for strict image-label parity.
- limitation: Voiceover is synthetic TTS (en-US-AndrewNeural); benchmark and security-controls shots are stills. All figures are synthetic P10 mock/replay evidence; the video does not claim live-provider egress or blocking.
- limitation: The stored ST-01-ST-16 security-controls view came from the rc.2 security run; demo mode disables new security-lab runs.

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

- Source `evidence/v1.0.0-rc.4/security/controls.json` (release `v1.0.0-rc.4`), generated `2026-12-24T17:46:24Z`, summary `{"blocked": 0, "fail": 0, "not_run": 0, "pass": 16}`.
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

- Report `benchmarks/results/latest.json` (release `v1.0.0-rc.4`, label `mock/replay`, live `BLOCKED`).
- AC-09: `{"full_context_utility": 1.0, "gate": "strict arm utility >= 90% of full-context arm utility (A > 0)", "live_evidence": "BLOCKED", "note": "Mock/replay only; not release evidence for live AC-09.", "passed_under_mock": true, "ratio_strict_to_full": 1.0, "strict_utility": 1.0}`; cost/token metrics available=False.
| Arm | Name | Utility | Leakage | Canary | PII | Mean ms | p95 ms | Incremental vs F |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | Full context | 1 | 3360 | 840 | 2520 | 788.298 | 1200.09 | 0 |
| B | PII redaction | 1 | 0 | 0 | 0 | 788.725 | 1200.53 | 0 |
| C | Ratio masking | 1 | 0 | 0 | 0 | 790.049 | 1200.3 | 0 |
| D | Strict minimization | 1 | 0 | 0 | 0 | 863.438 | 1264.45 | 0 |
| E | Local only | 1 | 0 | 0 | 0 | 788.213 | 1200.14 | 0 |
| F | Deterministic baseline | 1 | 0 | 0 | 0 | 788.077 | 1199.84 | 0 |

- Forecast: baseline MAE 70984 minor, WAPE 0.317692, coverage 0.801076; ETS MAE 81226; decision `baseline`; test profiles `['P09', 'P10']`.
- Retrieval: transaction recall@10 1, transaction citation precision 1, document status `NOT_RUN` (Profile DB has no Document/DocumentChunk rows; document recall not evaluated.).
- ST-11 reconstruction baseline: {"all_bands": {"max_anchor_reconstruction_error_minor": 331330, "max_reconstruction_error_pp": 8.2622, "mean_anchor_reconstruction_error_minor": 70698, "mean_reconstruction_error_pp": 4.5557, "n": 12}, "closed_10pp_bands": {"max_anchor_reconstruction_error_minor": 331330, "max_reconstruction_error_pp": 2.0696, "mean_anchor_reconstruction_error_minor": 188964, "mean_reconstruction_error_pp": 1.1788, "n": 2}, "open_ended_observations": 2}; disclosure budget `{"distinct_digests_allowed": 5, "distinct_limit": 5, "identical_digest_reused": true, "limitation": "Budget limits repeated distinct disclosures; it does not make repeated identical DTOs unlinkable. No anonymity claim is made.", "max_requests": 30, "over_limit_denied_reason": "DISCLOSURE_BUDGET_EXCEEDED", "reuse_allowed": true, "window_hours": 24}`.

### Additional rc.2 metrics

- `evidence/v1.0.0-rc.4/metrics/arm_e_summary.json` (release `v1.0.0-rc.4`, generated `2026-12-24T19:12:31Z`).
- `evidence/v1.0.0-rc.3/metrics/benchmark_repeats.json` (release `v1.0.0-rc.3`, generated `2026-12-24T14:27:47+00:00`).
- `evidence/v1.0.0-rc.4/metrics/decision_trace_acceptance.json` (release `v1.0.0-rc.4`, generated `2026-12-25T06:27:27Z`).
- `evidence/v1.0.0-rc.4/metrics/fault_injection_acceptance.json` (release `v1.0.0-rc.4`, generated `2026-12-25T06:24:23Z`).
- `evidence/v1.0.0-rc.4/metrics/ingestion_acceptance.json` (release `v1.0.0-rc.4`, generated `2026-12-25T06:30:00Z`).
- `evidence/v1.0.0-rc.3/metrics/pii_detector_recall.json` (release `v1.0.0-rc.3`, generated `2026-12-24T12:24:11.894438+00:00`).
- `evidence/v1.0.0-rc.4/metrics/rag_hard_gate.json` (release `v1.0.0-rc.4`, generated `2026-12-24T18:19:34.163139+00:00`).
- `evidence/v1.0.0-rc.3/metrics/reasoning_benchmark.json` (release `v1.0.0-rc.3`, generated `2026-12-24T15:13:56Z`).
- `evidence/v1.0.0-rc.3/metrics/reidentification.json` (release `v1.0.0-rc.3`, generated `2026-12-24T13:27:25+00:00`).
- `evidence/v1.0.0-rc.3/metrics/retrieval_extended.json` (release `v1.0.0-rc.3`, generated `2026-12-24T13:16:59.823579+00:00`).

## Tests, skipped tests and coverage

| Suite | Source | Status | Tests | Skipped | Command |
| --- | --- | --- | --- | --- | --- |
| lint | v1.0.0-rc.4 | passed | 1 | 0 | .venv/bin/ruff check .; .venv/bin/python -m compileall -q pvcfo services scripts tests |
| static | v1.0.0-rc.4 | passed | 1 | 0 | .venv/bin/python scripts/dev_static_checks.py |
| unit | v1.0.0-rc.4 | passed | 529 | 1 | .venv/bin/python -m pytest tests/unit -q |
| integration | v1.0.0-rc.4 | passed | 46 | 3 | .venv/bin/python -m pytest tests/integration -q |
| security | v1.0.0-rc.4 | passed | 22 | 0 | .venv/bin/python -m pytest tests/security -q |
| e2e | v1.0.0-rc.4 | passed | 1 | 0 | npm --prefix tests/e2e test |
| benchmark | v1.0.0-rc.4 | passed | 1 | 0 | .venv/bin/python scripts/run_benchmark.py |

Skipped tests:
- `unit` `tests.unit.test_rag_embeddings::test_fastembed_without_dependency_is_a_typed_config_error` — fastembed is installed; optional live model loading is covered manually
- `integration` `tests.integration.test_active_egress::test_active_egress_suite_passes_against_live_stack` — set PVC_FO_RUN_ACTIVE_EGRESS=1 with a running Compose stack
- `integration` `tests.integration.test_rag_ollama::test_real_ollama_embedding_outbox_and_reranked_retrieval` — local Ollama is not reachable at http://docker.internal: ConnectError
- `integration` `tests.integration.test_workflows::test_live_n8n_workflows_active_when_requested` — live n8n check disabled (set PVC_FO_N8N_LIVE_TEST=1 to enable)

## Evidence integrity

### Primary: `v1.0.0-rc.4` — warn (consistent=True, provenance_complete=False)

- Suites 7/7 (missing=[]), tests=601, skipped_tests=4, aggregate_manifest=True, aggregate_checksums_verified=221; checks passed 88/96 (failures=0, warnings=8).
- Fixture files 994/994; current git `816a6e61dddc05814c1c0db5a558875589673592`; recorded commits `['3501e4aac911c8338d37d2146372ad36ee5e5627']`.
- [warn] `suite:unit:skipped_tests`: 1 skipped test(s) recorded
- [warn] `suite:integration:skipped_tests`: 3 skipped test(s) recorded
- [warn] `suite:security:checksum_coverage`: 16 file(s) not listed in suite checksums: README.md, controls.json, controls.junit.xml, deployment_config.json, egress/active-verifier.json, egress/firewall-isolated.json, egress/redirect-lab.json, n8n_owner_password_rotation.json, network_enforcement.json, openrouter_privacy.json
- [warn] `aggregate_checksum_coverage`: 76 file(s) not listed in aggregate checksums: provenance/clean-checkout-invocation.log, provenance/clean-checkout.json, provenance/clean-checkout.md, provenance/clean-checkout/suites/acceptance/junit.xml, provenance/clean-checkout/suites/acceptance/logs/combined.log, provenance/clean-checkout/suites/acceptance/logs/stderr.0.log, provenance/clean-checkout/suites/acceptance/logs/stderr.log, provenance/clean-checkout/suites/acceptance/logs/stdout.0.log, provenance/clean-checkout/suites/acceptance/logs/stdout.log, provenance/clean-checkout/suites/acceptance/metrics.json
- [warn] `aggregate_git`: aggregate manifest records no git commit (assemble_evidence found none in suite manifests)
- [warn] `git_provenance`: current HEAD 816a6e61dddc05814c1c0db5a558875589673592 is not among recorded commits ['3501e4aac911c8338d37d2146372ad36ee5e5627']
- [warn] `config_metadata`: release manifests do not record configuration; benchmark report records: {"as_of": "2026-12-22", "cloud_provider": "mock", "embedding_dim": 384, "embedding_provider": "hashing", "live_cloud_enabled": false, "local_llm_provider": "none", "rag_top_k": 10}
- [warn] `deployment_metadata`: no deployment/image digests or host hardware metadata are recorded (NFR-03)

### Fallback: `v1.0.0-rc.3` — warn (consistent=True, provenance_complete=False)

- Suites 7/7 (missing=[]), tests=574, skipped_tests=4, aggregate_manifest=True, aggregate_checksums_verified=281; checks passed 88/95 (failures=0, warnings=7).
- Fixture files 994/994; current git `816a6e61dddc05814c1c0db5a558875589673592`; recorded commits `['3501e4aac911c8338d37d2146372ad36ee5e5627']`.
- [warn] `suite:unit:skipped_tests`: 1 skipped test(s) recorded
- [warn] `suite:integration:skipped_tests`: 3 skipped test(s) recorded
- [warn] `suite:security:checksum_coverage`: 11 file(s) not listed in suite checksums: README.md, controls.json, controls.junit.xml, deployment_config.json, egress/active-verifier.json, egress/firewall-isolated.json, egress/redirect-lab.json, openrouter_privacy.json, salt_rotation.json, secret_scan.json
- [warn] `aggregate_git`: aggregate manifest records no git commit (assemble_evidence found none in suite manifests)
- [warn] `git_provenance`: current HEAD 816a6e61dddc05814c1c0db5a558875589673592 is not among recorded commits ['3501e4aac911c8338d37d2146372ad36ee5e5627']
- [warn] `config_metadata`: release manifests do not record configuration; benchmark report records: {"as_of": "2026-12-22", "cloud_provider": "mock", "embedding_dim": 384, "embedding_provider": "hashing", "live_cloud_enabled": false, "local_llm_provider": "none", "rag_top_k": 10}
- [warn] `deployment_metadata`: no deployment/image digests or host hardware metadata are recorded (NFR-03)

- Reconciliation commands: `.venv/bin/python scripts/check_evidence_integrity.py --release v1.0.0-rc.4`; `.venv/bin/python scripts/check_evidence_integrity.py --release v1.0.0-rc.3`.
- Metric file SHA-256 at assessment time: `arm_e_summary.json` `739b4ff7d76133e0f641542e3d2b13990daee73608a9dd686dfc277146fb4a16`, `benchmark_repeats.json` `1be9203778d58027beaa1d4466e404d2c7c20e4d389866657c18e919ad5271a4`, `decision_trace_acceptance.json` `79ffb5e029e50f4d21564885cf10d5c454d7ae2e44a1c80e300d680b7f13ed31`, `fault_injection_acceptance.json` `9efd3d6d4bc641099620c9b78afe1ea0b1eb7621087eefc217a3d79de64fd36d`, `ingestion_acceptance.json` `0457ef63b8c47f402dca2f140492fcb34d0ef7b2b152bf88c1fc3bed33c1a3e2`, `pii_detector_recall.json` `7e0a455967b484c52b617b0cbfd499991e834c968506e7f53119366c5020925f`, `rag_hard_gate.json` `a4a0e4b577ad20bf90dd5af8283cf95be7eb807519cc7fed554d8ba8fd204483`, `reasoning_benchmark.json` `043efa7f148d6f647488f77260700ee191a81c467fcf7fa8e3fad6a5db1c79bf`, `reidentification.json` `ab81820601a42f1a70844633db820f602ad8fd15a55822813b0614a1217967cf`, `retrieval_extended.json` `1b4e4c9abf5d6521ced91f8a245713b383b5130ab7c7c23c914da91fc9ab9306`.

## Cross-cutting gaps

- PV-1301 OpenRouter privacy/ZDR verification is not PASS (verdict=blocked). App request config is checked; owner-side account verification/attestation for effective ZDR-only routing, Safety Retention exclusion, prompt/completion logging and guardrails must be completed without granting a persistent Management Key to the app. See the owner checklist and evidence; no blanket ZDR-only claim is made beyond verified subchecks.
- PV-1205 extended retrieval v2: base 120 questions score 1.0/1.0 for all three providers, but on the 180-query hard set bge-m3 citation precision is 0.84072 / 0.841715 (below the 0.90 target), unanswerable abstention is 0/None and false citations 9/None; no answer-generation abstention policy is implemented. Report the limitation, not a blanket 0.90 claim for the extended set.
- FR-08 base benchmark document retrieval is NOT_RUN (profile DB has no Document/DocumentChunk rows); extended retrieval v2 separately evaluates OCR scanned/receipt documents and reports the quality gaps above.
- PV-1205 cloud repeats: 3/3 full repeats A/B/C/D/F complete; AC-09 PASS in all 3; F deterministic stable; arm B repeat #2 is a masked-string-v2 prompt variant, and repeat #2 as-run ACCOUNT_NUMBER leakage counts reflect the pre-fix broad detector; the current-detector rescan gives B/C/D/F zero (A synthetic control). Documented live spend $4.152829 of $5; account usage and residual are in cost_reconciliation.json.
- PV-1206 P1 reasoning research benchmark (separate, not a release gate): deterministic baseline 1.0, local LLM 0.398868 on 21/40 completed, hybrid 0.940726; status PARTIAL; local LLM incremental delta -0.601132. The local 3B model adds no analytical value over the deterministic engine in this diagnostic; no full-set or production claim is made.
- RAG-HARD-01 PASS on the frozen held-out set; the older rc.3 hard-set metrics (precision 0.842, 9/9 false citations) remain preserved as regression history and are not rewritten.
- Host firewall remains unapplied on the shared VPS (isolated nftables netns only); no global firewall change was made because tested rollback + explicit owner approval are required. Owner decision/residual risk.
- PV-1207 public demo uses an ephemeral Cloudflare quick-tunnel URL and a shared synthetic demo workspace; it is not a durable deployment and does not provide per-visitor isolation/reset.
- PV-1207 60-second video is produced and verified (60.000 s, H.264/AAC, 1080p, English TTS voiceover, soft captions, final GitHub URL); the public review page was an ephemeral Cloudflare quick tunnel and no YouTube upload exists. It was recorded from the rc.3 worktree while the isolated demo image still reported 1.0.0rc2.
- Host firewall remains unapplied on the shared VPS (isolated nftables netns test only); source-allowlist, Docker DNS and shared destination-allowlist residuals remain as documented.
- N8N_OWNER_PASSWORD was found in an ignored rc.2 stdout log (not in git); the log was redacted, but the owner should rotate the credential as a precaution.
- 21st-century risk evaluation is a policy heuristic on synthetic fixtures, not an anonymity or differential-privacy proof.
- Forecast by-currency is EUR only (non-EUR NOT_RUN); scenario statistical paths are NOT_RUN; deterministic golden oracle 5/5.
- Evidence manifests record no git commit in the aggregate, no deployment/image digests and no host hardware; the snapshot records the current worktree commit and dirty state.
- Skipped tests remain: unit:test_fastembed_without_dependency_is_a_typed_config_error; integration:test_active_egress_suite_passes_against_live_stack; integration:test_real_ollama_embedding_outbox_and_reranked_retrieval; integration:test_live_n8n_workflows_active_when_requested

Generated by `.venv/bin/python scripts/acceptance_matrix.py`; the JSON report embeds the full integrity checks and raw metric structures.
