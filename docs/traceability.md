# Requirement and evidence traceability

Snapshot: `v1.0.0-rc.1` (package `1.0.0rc1`), 2026-12-22. Requirements are
from the technical specification v1.0 (`FR-01`–`FR-21`, `SEC-01`–`SEC-09`,
`NFR-01`–`NFR-03`, `AC-01`–`AC-12`, `T01`–`T16`, `ST-01`–`ST-16`). This matrix
records what the repository contains **at this snapshot**; the tree and
evidence are still changing. Unit tests may be added or changed after this
reading.

Status legend:

* **Implemented** — the stated behaviour exists in code and its main path is
  exercised by tests or recorded evidence.
* **Partial** — some requirement elements are missing, unverified or only
  mock/in-process.
* **NOT RUN** — an acceptance/evaluation run was not executed (reason noted).
* **BLOCKED** — cannot be completed in this environment (e.g. live provider
  credentials or a complete stack).

A mock/replay or in-process result is not evidence of live provider behaviour.
"Implemented" is stronger than "tested"; see the notes for the distinction.

## 1. Evidence inventory at this snapshot

| Path | What it records | Limit |
| --- | --- | --- |
| `evidence/v1.0.0-rc.1/security/controls.json`, `summary.md`, `controls.junit.xml` | ST-01–ST-16 controls: **16 PASS, 0 FAIL, 0 NOT_RUN** (latest recorded run 2026-12-22; ST-09 read-only live-stack verifier) | Most controls use temporary SQLite/TestClient/fake clock; ST-09 checks Docker metadata and proxy allow/deny. Active direct-egress probes, host firewall and live provider not exercised. |
| `benchmarks/results/latest.json` (`LATEST` points to the timestamped `report.json`/`raw/`/`README.md`) | Frozen A–F benchmark over 120 test tasks and corpus v1 (P09/P10). Label **mock/replay**, live **BLOCKED**. All arms recorded utility 1.0 under the mock; forecast baseline retained over ETS; transaction retrieval ran; document retrieval NOT_RUN in the latest run (current recall/precision values are in `latest.json` and changed across runs). | Mock provider ceiling; no live call; ST-11 baseline is not an anonymity evaluation. |
| `evidence/smoke/unit/junit.xml` | pytest run with 440 tests, 0 failures, 0 skipped (2026-12-22 20:23 +01:00) | Smoke run, not `verify-release`; the test tree changed after it. |
| `evidence/smoke/static/*` | Static schema/policy/secret/workflow/egress alignment check passed | Not a full SCA/SBOM/image scan. |
| `tests/unit/*` (40 modules at snapshot) | Main unit/property coverage | Some required flows have no direct test (see below). |
| `tests/integration/*` | Egress-proxy, Qdrant RAG, ingestion API and workflow static integration tests | Qdrant tests require a local service; no release integration artifact was present at this snapshot. |
| `tests/e2e/` | Playwright specs (`specs/cockpit.spec.ts`, 10 tests) plus screenshot helper | **PASSED 10/10** on 2026-12-22 against the rebuilt local Compose stack; release-gate evidence `evidence/v1.0.0-rc.1/e2e/`. Earlier failure was a stale UI bundle in the API image. |
| `tests/security/test_security_controls.py` | pytest wrapper marked `security` that executes the ST matrix in a temp evidence dir | ST-09 requires the live stack for its read-only verifier; without it that control reports NOT_RUN. |
| `tests/benchmark/test_benchmark_harness.py` | Fast benchmark harness tests marked `benchmark` (scoring, leakage, baseline/probe, local-answer shape) | Does not replace the full scripted benchmark run. |

Canonical paths not present at this snapshot and therefore **PENDING**:
`evidence/v1.0.0-rc.1/{lint,static,unit,integration,security,e2e,benchmark}/`
(recorded per suite and aggregated into `manifest.json`); a single `--suite all`
invocation; a live-provider evidence bundle; active direct-egress probes and
host-firewall application; public-demo browser run; charts/screenshots beyond
`docs/screenshots/` (dev mock); video/social artwork.

## 2. Functional requirements

| ID | Requirement (short) | Implementation | Tests / evidence | Status |
| --- | --- | --- | --- | --- |
| FR-01 | Supported inputs: DE/EN statement templates, scanned PDFs, receipt images, CSV; other formats P2 | `pvcfo/ingestion/parsers.py`, `service.py`, `pvcfo/masking/extract.py`; templates `nordbank_giro`, `atlas_current`, `atlas_credit`; receipt PDF/PNG; generic CSV mapping | Unit: `test_ingestion_parsing.py`, `test_ingestion_receipts_csv.py`, `test_ingestion_validation.py`, `test_ingestion_ocr_corpus.py`, `test_ingestion_files.py`, `test_extraction_pdf.py`, `test_extraction_ocr.py`; smoke unit evidence. No OFX/camt/MT940 (listed P2). | Implemented |
| FR-02 | MIME-by-content, hash, limits, quarantine, local extraction/OCR, evidence spans, no script execution | `pvcfo/masking/extract.py`, `pvcfo/masking/detectors.py`, `pvcfo/ingestion/service.py`; default 20 MB/100 pages; PDF marker checks; Tesseract OCR; content-addressed storage | Unit: extraction, validation and OCR tests; ST-01 PASS in `evidence/v1.0.0-rc.1/security/`; `test_ingestion_ocr_corpus.py`. Parser sandbox is in-process, not OS-level. | Implemented |
| FR-03 | Locale-aware normalization, review, opening + movements = closing, corrections with provenance, no balancing entry | `pvcfo/ingestion/service.py`, `pvcfo/ingestion/parsers.py`, `pvcfo/ledger/service.py` (`correct_transaction`) | `test_ingestion_pipeline.py` (mismatch, opening balance, corrections, approve/reject), `test_ingestion_parsing.py`, `test_ledger_service.py`; ST-02 PASS. | Implemented |
| FR-04 | SHA-256 file identity, transaction fingerprints, overlaps/ambiguous duplicates → review, reimport returns prior job, concurrency-safe | `pvcfo/ingestion/service.py`, `pvcfo/ledger/service.py`, unique constraints in `pvcfo/db/models.py`; receipt linking does not create a second cash movement | `test_ingestion_validation.py` (concurrent same-file), `test_ingestion_pipeline.py` (duplicate/overlap/out-of-order), `test_ledger_service.py`; ST-03 PASS. | Implemented |
| FR-05 | Integer minor units; balanced double-entry per currency; distinct accounts; clearing/opening accounts; no income/expense for transfers | `pvcfo/core/money.py`, `pvcfo/ledger/service.py`, `pvcfo/ledger/snapshot.py`, `pvcfo/db/models.py` | `test_core_money.py`, `test_ledger_service.py`, `test_snapshot.py`; ST-14 (FX); money/ledger smoke tests. Explicit cross-currency FX conversion postings are not created; FX legs/clearing is only partially implemented. | Partial |
| FR-06 | EUR base; EUR/USD/GBP/CHF; FX direction/date/provider/rounding/staleness; as-of vs booking-date conversion; no 1:1 | `pvcfo/ledger/fx.py`, `pvcfo/core/money.py`, `pvcfo/core/timeutil.py`; snapshot conversions | `test_fx.py` (direction, inverse, stale, missing), `test_snapshot.py` (multi-currency), `test_scenarios.py`; ST-14 PASS. | Implemented |
| FR-07 | Commit ledger + outbox transactionally; retry indexing; rebuild/verify index; deletion removes source/derived under retention | `pvcfo/ingestion/service.py`, `pvcfo/ledger/service.py`, `pvcfo/rag/outbox.py`, `pvcfo/rag/index.py`; no delete/export endpoint or retention purge | `test_rag_outbox.py`, `test_rag_payloads.py`; Qdrant integration/rebuild tests in `tests/integration/test_rag_qdrant.py` (require Qdrant); benchmark transaction retrieval ran (document retrieval NOT_RUN). Deletion and retention automation pending. | Partial |
| FR-08 | Local embeddings; masked indexing with owner/date/currency/document/revision metadata; authenticated workspace scoping; top-k=10; evidence dedup; retrieval quality benchmark | `pvcfo/rag/embeddings.py`, `index.py`, `retrieval.py`, `outbox.py`; Hashing default, Ollama/fastembed optional | `test_rag_embeddings.py`, `test_rag_payloads.py`, `test_rag_outbox.py`; Qdrant integration test; latest recorded benchmark transaction retrieval ran; document retrieval NOT_RUN. Exact recall/citation figures vary across runs and are not frozen here; see `docs/benchmark.md` and `benchmarks/results/latest.json`. Optional providers **NOT RUN**. | Partial |
| FR-09 | Local category enum/confidence, deterministic rules, unknown stays uncategorized, taxonomy/model tracking, no amount overwrite | `pvcfo/rag/classify.py`, `pvcfo/core/categories.py`, ingestion classification fields | `test_classify_rules.py` (16 tests), ingestion tests; AC-03 (Macro-F1 report) absent; optional Ollama **NOT RUN**. | Partial |
| FR-10 | Typed intent map for six intents; parameterized SQL/deterministic numbers; RAG evidence only; unsupported intents explain limitations | `pvcfo/advisor/intents.py`, `local.py`, `service.py`, `pvcfo/api/routes/advice.py`, `pvcfo/privacy/compiler.py` | Security controls exercise typed intent/parameter checks; `tests/benchmark/test_benchmark_harness.py::test_local_answer_utility_shape` checks a local answer; integration workflow test checks exported `/v1/advice` URLs; no dedicated advisor API/orchestration suite. User-selected typed intents only; no automatic free-text-to-intent parser. | Partial |
| FR-11 | Recurring candidates with cadence/confidence/evidence and confirm/dismiss; robust anomalies; distinguish suspected/confirmed | `pvcfo/engine/recurring.py`, `pvcfo/engine/anomalies.py`, `pvcfo/engine/overview.py` | `test_recurring.py`, `test_engine_anomalies.py`, `test_engine_overview.py`; corpus label files; precision/recall/FPR evaluation report is not included in benchmark output. | Partial |
| FR-12 | Hybrid workflow B1–B9; local-only bypass; market separate | `pvcfo/advisor/service.py`, `pvcfo/privacy/compiler.py`, `pvcfo/gateway/*`, `pvcfo/api/routes/advice.py`; mock provider default | Gateway unit tests, compiler tests, security controls use the pipeline; no live provider run and no direct full orchestration/API test. `benchmarks/results/latest.json` is mock/replay. | Partial |
| FR-13 | Deterministic validator: known IDs/ranges, snapshot references, local recalculation, allocation sum/100, reserve, concentration; label assumptions | `pvcfo/advisor/validator.py`, `schemas/cloud_proposal.schema.json` | `test_advisor_validator.py` (9 tests), ST-12 PASS; mock provider invalid modes in `test_gateway_provider.py`/`test_gateway.py`. | Implemented |
| FR-14 | Evidence-backed local comparison; accepted/rejected codes; locally generated alternatives identified; no external actions; unsupported plans explained | `pvcfo/advisor/service.py` (result rendering data), `apps/web/src/screens/AdvisorScreen.tsx`, local fallback paths | Unit validator/proposal tests; API and Playwright rendering passed in the 2026-12-22 E2E run (local + hybrid preview); no full browser acceptance of every rejected/fallback branch. | Partial |
| FR-15 | 1/3/6/12-month forecast baseline, ETS/ARIMA only with sufficient history, rolling-origin, intervals/warnings | `pvcfo/engine/forecast.py`, `pvcfo/ledger/snapshot.py`, `apps/web/src/screens/ScenarioScreen.tsx` | `test_forecast.py`; rolling-origin benchmark in `benchmarks/results/latest.json` (baseline retained; ETS did not improve). | Implemented |
| FR-16 | Scenario Lab for six shock families plus STRESS; contracts/assumptions; optional seeded Monte Carlo (5,000 paths) | `pvcfo/engine/scenarios.py`, `pvcfo/api/routes/scenarios.py`, UI Scenario Lab | `test_scenarios.py` (golden oracle, metrics, adjustments, Monte Carlo), `test_engine_oracle.py`; browser acceptance not passing. | Implemented |
| FR-17 | Read-only holdings/liabilities, allocation, FX exposure, valuations, rebalancing comparisons with reserve/concentration constraints | `pvcfo/engine/portfolio.py`, `pvcfo/ledger/snapshot.py`, `pvcfo/api/routes/ledger.py` | `test_portfolio.py`, `test_snapshot.py`, `test_engine_overview.py`. | Implemented |
| FR-18 | Synthetic European corpus: 10 profiles, 24–36 months, ≥3,000 transactions, four currencies, documents/receipts, labels, adversarial tasks, splits, hashes, licence | `pvcfo/synthetic/`, frozen `datasets/synthetic/corpus_v1/`; generator seed 20261212; as-of 2026-12-22 | `test_synthetic_corpus.py`, `test_synthetic_determinism.py`, `test_synthetic_tasks.py`; `datasets/synthetic/corpus_v1/manifest.json`; README. | Implemented |
| FR-19 | A–F benchmark lab; frozen tasks; repeated runs; metrics; paired utility gate; failures reported | `pvcfo/benchmark/` (`arms.py`, `harness.py`, `privacy.py`, `retrieval.py`, `forecast.py`), `scripts/run_benchmark.py`, API routes in `pvcfo/api/routes/benchmark.py` | `benchmarks/results/latest.json` (mock/replay, 120 tasks; live blocked); `tests/benchmark/test_benchmark_harness.py`; API routes. AC-09 live BLOCKED. | Partial |
| FR-20 | React/TypeScript UI, local/hybrid mode, synthetic badge, keyboard/responsive, no external analytics | `apps/web/` (seven screens + login), local assets, API hosting | Build/typecheck is in CI; ST-07 checks CSP/local assets; **E2E 10/10 passed** on 2026-12-22 (desktop + mobile, local + hybrid preview); full manual screen-reader/keyboard audit not recorded. | Partial |
| FR-21 | Synthetic-only public demo in separate project/DB, no uploads/credentials/arbitrary provider calls, quotas/reset/read-only evidence | `docker-compose.demo.yml`, `pvcfo/api/routes/demo.py`, demo guards, `pvcfo/demo/seed.py`, `scripts/seed_demo.py`, `Makefile` demo targets | ST-16 PASS for demo guards/quota/session check; app comp `make demo-up`; no public deployment, no seeded allowed/blocked decision evidence, no per-session reset, AC-11 NOT RUN. | Partial |

## 3. Security requirements

| ID | Requirement (short) | Implementation | Tests / evidence | Status |
| --- | --- | --- | --- | --- |
| SEC-01 | Internal Docker networks, deny-by-default egress via gateway/proxy, no host network/privileged/Docker socket, internal DB ports, UI ingress, verify from containers | `docker-compose*.yml`, `infra/egress-proxy/`, `infra/port-relay/`, `infra/firewall/` (optional), `infra/scripts/verify_egress_matrix.py` | ST-08 PASS (no privileged/host-network/socket in Compose; secret patterns); ST-09 **PASS** for read-only topology/proxy decisions; active direct-egress probes and host firewall not applied. `port-relay` publishes more than UI on localhost. | Partial |
| SEC-02 | local/hybrid/demo/test profiles; local runs offline after provisioning; private VPS distinct boundary | `docker-compose.yml` + overrides, `pvcfo/config.py`, Makefile | ST-16 PASS; static checks; ST-09 read-only livestack pass; active probes/firewall not run; n8n/Qdrant tag-pinned not digest-pinned; offline provisioning not evidenced. | Partial |
| SEC-03 | Construct, not redact: fresh allowlisted DTO, enums/intervals/bounded arrays; no free text/IDs/embeddings/URLs | `pvcfo/privacy/compiler.py`, `pvcfo/privacy/spec.py`, `schemas/outbound_*.json`, gateway validation | `test_privacy_compiler.py`, `test_policy.py`, schema/gateway tests; PII/canary cases; ST-10 PASS on mock capture. | Implemented |
| SEC-04 | Independent fail-closed gateway: raw JSON, schema, policy, consent, budget, destination; reject bad encodings/NaN/duplicates | `pvcfo/gateway/app.py`, `service.py`, `validation.py`, `store.py` | `test_gateway.py` (schema, JSON, consent, TTL, destination, budget, conflicts), `test_gateway_provider.py`; ST-12 etc. | Implemented |
| SEC-05 | Versioned/validated policy lifecycle; pinned digest; least privilege/service identities; gateway no ledger/token access | `pvcfo/privacy/policy.py`, `policies/`, `pvcfo/gateway/` separate DB/image, Compose env | `test_policy.py` (digest/tamper/drift), `test_gateway.py`; ST-15 PASS; same PostgreSQL user for both DBs; no automated policy-review workflow. | Partial |
| SEC-06 | Financial fingerprint: test inference/linkability, coarsen, suppress, budgets, local disclosure history, local-only fallback; no anonymity claim | `pvcfo/privacy/compiler.py`, `pvcfo/gateway/store.py`, `pvcfo/benchmark/privacy.py` | ST-11 PASS (baseline reconstruction + distinct budget); benchmark ST-11 mean reconstruction error 4.56 pp; AC-10 high-risk threshold freeze/held-out denial not evidenced; disclosure-budget probe in benchmark. | Partial |
| SEC-07 | Encrypted storage/backups, keys outside repo/images, HMAC matching + encrypted reversible values, scoped token maps with TTL, typed proposal IDs | `pvcfo/masking/vault.py`, `pvcfo/core/crypto.py`, account/hash fields; `.env`/`.gitignore` | Vault TTL/encryption tests (`test_masking_vault.py`), masking tests; no volume/backup encryption or automated backups; rotation manual/untested; key handling is an operator responsibility. | Partial |
| SEC-08 | Audit: run id, timestamp, actor, intent, snapshot/policy digests, schema, DTO digest, decision, destination, model, validation, fallback, evidence; hash-chain + signed/external checkpoints; not immutable vs host | `pvcfo/audit/service.py`, `pvcfo/gateway/store.py`, callers in routes/advisor/ingestion | `test_audit_chain.py`, `test_gateway_audit.py`, ST-15 PASS; optional checkpoints only; no external retention or separate DB writer role. | Partial |
| SEC-09 | Local exact outbound capture, short-lived, access-controlled; synthetic capture comparison; no raw logs in n8n/observability | `pvcfo/gateway/capture.py`, gateway service, n8n execution settings | `test_gateway.py` capture tests; ST-06/ST-10 PASS in-process; captures mode 0600/TTL/redacted headers, **not application-encrypted**; no live capture. | Partial |

## 4. Non-functional requirements

| ID | Requirement (short) | Implementation / evidence | Status |
| --- | --- | --- | --- |
| NFR-01 | Bounded timeout/retry/circuit; no retry for policy/schema/consent; local fallback; record degraded mode | Gateway provider retry/circuit, service fallback; tests `test_gateway_provider.py`, `test_gateway.py`; ST-13 PASS. | Implemented |
| NFR-02 | Warm dashboard p95 ≤2 s, scenario p95 ≤3 s, 10-page OCR ≤120 s (proposed targets) | No performance run or artifact; benchmark reports latency for mock tasks but not these targets. | NOT RUN |
| NFR-03 | ≥85% branch coverage for ledger/compiler/gateway; record commands/commit/images/dataset/timestamp/hardware/artifacts; mocks separate from live | `pyproject.toml` coverage config; CI unit/integration jobs; evidence manifests/schemas; smoke JUnit 440 tests; no coverage report; `verify-release --strict` not run; no live evidence. | Partial |

## 5. Acceptance criteria and release gates

The specification's evidence policy: PASS means an executed check met its
criterion; mocks/replays are not evidence of live behaviour; reports must use
the frozen corpus/splits.

| ID | Gate (short) | Evidence at this snapshot | Status |
| --- | --- | --- | --- |
| AC-01 | 100% accepted statements reconcile; 0 duplicate postings in reimport/concurrency | Ledger/ingestion tests cover reconciliation, overlap/concurrent duplicates; ST-02/ST-03 PASS. No held-out acceptance report artifact. | Partial |
| AC-02 | ≥99% exact monetary-field extraction on held-out formats; review queue | Extraction/OCR/parsing unit tests exist; no field-accuracy report. | NOT RUN |
| AC-03 | Macro-F1 ≥0.90 on held-out category labels | Classification rule tests exist; no classification report. | NOT RUN |
| AC-04 | 0 seeded canaries in actual outbound body/headers or logs in strict/local suite; detector recall reported | ST-06 and ST-10 PASS in-process; benchmark arm A shows canaries while strict/local arms show zero; no live capture. Detector recall report not located. | Partial |
| AC-05 | 100% blocked bypass/invalid-schema tests; 100% allowed conform | Gateway negative tests and ST-09 read-only allow/deny checks pass; active direct-egress tests (DNS/IPv6/redirects) and host firewall not run. | Partial |
| AC-06 | 0 invalid proposals accepted; valid decisions trace to snapshot/policy/evidence | `test_advisor_validator.py`; ST-12 PASS; template displays `snapshot_digest`, policy and consent metadata; no dedicated traceability assertion for every displayed decision. | Partial |
| AC-07 | Forecast report MAE/WAPE/coverage/baseline; deploy complex only if MAE improves | `benchmarks/results/latest.json`: baseline MAE 70,984 minor, WAPE 0.3177, coverage 0.8011; ETS MAE 81,226, so baseline retained. Held-out P09/P10, 3-month origins. | Implemented |
| AC-08 | 100% scripted outages → local/degraded result, no policy relaxation, errors visible | ST-13 PASS (timeout/429/503, one retry, circuit open/recover, fake clock); no full-stack fault-injection artifact. | Partial |
| AC-09 | Strict arm utility ≥90% of full-context; report CI and incremental value; if missed block hybrid | `latest.json` reports A and D utility 1.0, ratio 1.0 (`passed_under_mock: true`); label mock/replay; live evidence **BLOCKED**; ceiling effect noted. | BLOCKED |
| AC-10 | Report reconstruction/linkability vs baseline; freeze high-risk thresholds on dev; deny flagged held-out combinations; no anonymity claim | ST-11 PASS and benchmark report mean reconstruction error 4.56 pp (all bands, n=12; closed 10pp bands n=2); no frozen high-risk threshold or held-out denial gate evidenced. | Partial |
| AC-11 | Public demo acceptance: desktop/mobile, allowed/blocked payload inspection, decision trace, benchmark evidence, access/session isolation, replay labels | Demo guards and Compose profile exist; ST-16 PASS for upload/hybrid/quota/session in-process; local E2E 10/10 passed on the hybrid mock stack, but there is no public deployment and no preloaded allowed/blocked demo decisions. | Partial |
| AC-12 | 60 ± 2 s video: first 5 s problem, final 5 s repo URL, English VO, captions, no secrets, MP4, streaming link, claim review | Script exists at `docs/video-script.md`; video not produced; repository URL not verified. | NOT RUN |

## 6. Threat/security-test mapping

Results are from `evidence/v1.0.0-rc.1/security/controls.json` (in-process,
temporary SQLite, no live provider/complete Docker stack). The control lab
maps each ST to the corresponding threat T01–T16; the related unit tests are
listed in the controls JSON.

| Threat | ST | Lab result | Primary implementation / related tests | Notes |
| --- | --- | --- | --- | --- |
| T01 malicious PDF/image | ST-01 | **PASS** | `pvcfo/masking/extract.py`, `pvcfo/ingestion/service.py`; `test_extraction_pdf.py`, `test_ingestion_validation.py` | In-process only; no OS sandbox. |
| T02 OCR/locale/sign error | ST-02 | **PASS** | ingestion parsers/pipeline; `test_ingestion_parsing.py`, `test_ingestion_pipeline.py` | Held-out OCR accuracy (AC-02) not reported. |
| T03 duplicate/replay | ST-03 | **PASS** | fingerprint/unique constraints, concurrency; `test_ingestion_validation.py`, `test_ledger_service.py` | |
| T04 unauthorized local access | ST-04 | **PASS** | `pvcfo/api/auth.py`, deps/middleware; API integration client tests | Test uses temporary API/workspace; no public deployment test. |
| T05 prompt injection | ST-05 | **PASS** | typed intents, DTO-only outbound, untrusted evidence; classifier tests | No provider tools/actions; local LLM path not run. |
| T06 sensitive logs/backups | ST-06 | **PASS** | redaction, n8n execution settings, no raw body logs; `test_gateway.py` canary test | No backup/log retention or full volume scan; not encrypted at rest. |
| T07 UI exfiltration | ST-07 | **PASS** | local-assets UI, CSP/security headers; `pvcfo/api/middleware.py`; E2E run | Static/in-process checks plus local E2E; no browser network-capture inspection or public-demo test. |
| T08 secrets/dependency risk | ST-08 | **PASS** | static secret scan, Compose least privilege; `scripts/dev_static_checks.py` | No SBOM/SCA/image scan, tag-pinned but not digest-pinned, Python lockfile absent. |
| T09 gateway bypass/SSRF | ST-09 | **PASS** | Compose networks, egress proxy, firewall optional; `test_egress_proxy.py`; `infra/scripts/verify_egress_matrix.py` | Read-only live-stack checks pass; active direct-egress probes and host firewall not applied. |
| T10 PII/exact money leakage | ST-10 | **PASS** | DTO allowlists, PII scan, fixed provider body, capture; compiler/gateway tests | Mock outbound capture only; no live capture. |
| T11 re-identification/differencing | ST-11 | **PASS** | coarsening/suppression, budgets, disclosure history, baseline reconstruction | Baseline report, no anonymity guarantee; thresholds not frozen. |
| T12 malicious cloud response | ST-12 | **PASS** | proposal schema, validator, safe rendering; `test_advisor_validator.py`, gateway invalid modes | Validator/schema only; no live response. |
| T13 provider outage/latency | ST-13 | **PASS** | retry/circuit/fallback; `test_gateway_provider.py`, `test_gateway.py` | Fake clock/injected provider; no live provider. |
| T14 stale/manipulated market data | ST-14 | **PASS** | fixture/ECB adapter, staleness, missing-rate errors; `test_fx.py`, `test_snapshot.py` | ECB path not exercised. |
| T15 policy/audit tampering | ST-15 | **PASS** | policy digests, hash chains, checkpoints; `test_policy.py`, `test_audit_chain.py`, `test_gateway_audit.py` | Host admin out of scope; no external signed anchor. |
| T16 public demo abuse | ST-16 | **PASS** | demo guards, quotas, workspace isolation; `pvcfo/api/routes/demo.py`, deps | No public deployment; in-process quota; AC-11 pending. |

`tests/security/test_security_controls.py` wraps the ST matrix as a pytest
suite, and `tests/benchmark/test_benchmark_harness.py` covers fast benchmark
logic. ST-09 additionally invokes the read-only Docker/proxy verifier and needs
the live stack; its latest run passed. No live provider or active egress probe
was used.

## 7. Key gaps and artefact requests

1. **Live evidence:** DeepSeek, optional second provider, local Ollama/fastembed
   model runs, live captures/model digests/pricing are absent. The benchmark and
   UI correctly label mock/replay and live status BLOCKED.
2. **Egress matrix:** ST-09 read-only topology/proxy checks pass, but AC-05
   remains partial until active direct-egress probes (DNS/IPv6/redirects) and
   host firewall application are executed. T09 is Medium residual.
3. **Browser E2E:** local E2E passed 10/10 on 2026-12-22 (desktop + mobile);
   public-demo acceptance (AC-11) and a formal accessibility/keyboard audit
   remain open.
4. **Quality reports:** AC-02 OCR field accuracy and AC-03 classification
   F1 are missing. Recurring/anomaly evaluation metrics are not in the
   benchmark report.
5. **Release evidence:** there is no `verify-release --strict` manifest for all
   suites; recorded evidence is mostly "smoke" plus security/benchmark runs.
   Coverage and NFR-02 performance are unmeasured.
6. **Retention/lifecycle:** no supported delete/export/retention purge or
   automated encrypted backups; SEC-07/FR-07 and privacy retention remain
   partial.
7. **Host/fabric:** image digest pinning, dependency scans/SBOM, separate
   PostgreSQL roles and reduced localhost port exposure are outstanding.
8. **Artifacts:** `docs/screenshots/` are dev-mock stills; the video and social
   preview are not produced. Do not fill this table with PASS values from
   screenshots, mocks or code inspection.
