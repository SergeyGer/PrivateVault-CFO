# Requirement and evidence traceability

Snapshot: `v1.0.0-rc.2` (release label; package metadata still reports
`1.0.0rc1`), 2026-12-23. Requirements are from the technical specification v1.0
(`FR-01`–`FR-21`, `SEC-01`–`SEC-09`, `NFR-01`–`NFR-03`, `AC-01`–`AC-12`,
`T01`–`T16`, `ST-01`–`ST-16`). This matrix records what the repository contains
**at this snapshot**; the tree and evidence are still changing. rc.2 final
suite bundles/aggregate are still being finalized; the latest generated
acceptance matrix may be regenerated again after final suites.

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
| `evidence/v1.0.0-rc.2/live-smoke/` | OpenRouter six-intent smoke: **6/6 RESPONSE_VALIDATED**, provider cost **$0.02168**; production 5-DTO budget unchanged (sixth denied, then test disclosure rows cleared and rerun). | Synthetic P10 only; a smoke, not the A–F benchmark. |
| `evidence/v1.0.0-rc.2/benchmark-live/` | Live 120-task OpenRouter benchmark: A–D/F full coverage; E 0/120 blocked; spend **$1.400420 of $5**; **AC-09 PASS**, **AC-10 BLOCKED**. | Arms A–C are benchmark-only; synthetic corpus; one temperature-0 sample; E has no result. |
| `evidence/v1.0.0-rc.2/security/` | ST-01–ST-16: **16 PASS, 0 FAIL, 0 NOT_RUN**; ST-09 active **107/107**; duration 260.5 s. | Most controls temporary SQLite/TestClient/fake clock; host firewall not applied; no live provider call in ST. |
| `evidence/v1.0.0-rc.2/egress/` | Active egress 107/107 (17 read-only + 90 active), market ECB lab, isolated redirect lab, nftables netns 8/8. | Host firewall not applied; source restriction uses Docker reverse DNS; gateway/API share destination allowlist. |
| `evidence/v1.0.0-rc.2/metrics/` | OCR (23 scanned/306 rows), classification (n=1,933), routing (144/144), forecast by dimension (MAE 70,984 cents, coverage 0.8011). | Receipt OCR not covered; non-EUR and statistical scenario forecasts NOT_RUN. |
| `evidence/v1.0.0-rc.2/retrieval/` | fastembed multilingual MiniLM and hashing baseline: tx/doc recall 1.0, citation precision 1.0, 0 cross-profile violations. | Scanned statements and receipts not seeded. |
| `evidence/v1.0.0-rc.2/local-ai/environment.json` | VPS/Ollama environment and model list. | CPU timing measurements are documented in `docs/rag.md`, not a separate evidence JSON. |
| `evidence/v1.0.0-rc.2/acceptance/` | Latest generated acceptance matrix plus integrity evidence, including live benchmark/active-egress evidence. | Regenerated after final suites; use the latest generated matrix. |
| `benchmarks/results/latest.json` (`LATEST` points to the timestamped `report.json`/`raw/`/`README.md`) | Frozen rc.1 A–F benchmark: label **mock/replay**, live **BLOCKED**, all arms utility 1.0; document retrieval NOT_RUN. | Mock provider ceiling; not rc.2 live evidence. |
| `evidence/v1.0.0-rc.1/` release evidence | rc.1 security (read-only ST-09) and all 7 release-gate suites. | Historical; superseded where rc.2 evidence exists. |
| `tests/unit/*` | Main unit/property coverage | Some required flows have no direct test (see below). |
| `tests/integration/*` | Egress-proxy, Qdrant RAG, ingestion API and workflow static integration tests | Qdrant/n8n-live/active-egress tests are opt-in; rc.2 integration bundle pending. |
| `tests/e2e/` | Playwright specs (`specs/cockpit.spec.ts`, 10 tests) plus screenshot helper | rc.1 **PASSED 10/10** locally; no public-demo/rc.2 browser run. |
| `tests/security/test_security_controls.py` | pytest wrapper marked `security` that executes the ST matrix in a temp evidence dir | ST-09 requires the live stack for its active verifier; without it that control reports NOT_RUN. |
| `tests/benchmark/test_benchmark_harness.py` | Fast benchmark harness tests marked `benchmark` (scoring, leakage, baseline/probe, local-answer shape) | Does not replace the full scripted benchmark run. |

Canonical paths not present at this snapshot and therefore **PENDING**:
`evidence/v1.0.0-rc.2/{lint,static,unit,integration,e2e,benchmark}/` and the
strict rc.2 aggregate; any further acceptance-matrix regeneration after final
suites; host-firewall application; public-demo browser run; rc.2 real-stack
screenshots; video/social artwork. A live-provider evidence bundle now exists (OpenRouter smoke and
benchmark); DeepSeek direct and real local-LLM evidence do not.

## 2. Functional requirements

| ID | Requirement (short) | Implementation | Tests / evidence | Status |
| --- | --- | --- | --- | --- |
| FR-01 | Supported inputs: DE/EN statement templates, scanned PDFs, receipt images, CSV; other formats P2 | `pvcfo/ingestion/parsers.py`, `service.py`, `pvcfo/masking/extract.py`; templates `nordbank_giro`, `atlas_current`, `atlas_credit`; receipt PDF/PNG; generic CSV mapping | Unit: `test_ingestion_parsing.py`, `test_ingestion_receipts_csv.py`, `test_ingestion_validation.py`, `test_ingestion_ocr_corpus.py`, `test_ingestion_files.py`, `test_extraction_pdf.py`, `test_extraction_ocr.py`; smoke unit evidence. No OFX/camt/MT940 (listed P2). | Implemented |
| FR-02 | MIME-by-content, hash, limits, quarantine, local extraction/OCR, evidence spans, no script execution | `pvcfo/masking/extract.py`, `pvcfo/masking/detectors.py`, `pvcfo/ingestion/service.py`; default 20 MB/100 pages; PDF marker checks; Tesseract OCR; content-addressed storage | Unit: extraction, validation and OCR tests; ST-01 PASS in `evidence/v1.0.0-rc.1/security/`; `test_ingestion_ocr_corpus.py`. Parser sandbox is in-process, not OS-level. | Implemented |
| FR-03 | Locale-aware normalization, review, opening + movements = closing, corrections with provenance, no balancing entry | `pvcfo/ingestion/service.py`, `pvcfo/ingestion/parsers.py`, `pvcfo/ledger/service.py` (`correct_transaction`) | `test_ingestion_pipeline.py` (mismatch, opening balance, corrections, approve/reject), `test_ingestion_parsing.py`, `test_ledger_service.py`; ST-02 PASS. | Implemented |
| FR-04 | SHA-256 file identity, transaction fingerprints, overlaps/ambiguous duplicates → review, reimport returns prior job, concurrency-safe | `pvcfo/ingestion/service.py`, `pvcfo/ledger/service.py`, unique constraints in `pvcfo/db/models.py`; receipt linking does not create a second cash movement | `test_ingestion_validation.py` (concurrent same-file), `test_ingestion_pipeline.py` (duplicate/overlap/out-of-order), `test_ledger_service.py`; ST-03 PASS. | Implemented |
| FR-05 | Integer minor units; balanced double-entry per currency; distinct accounts; clearing/opening accounts; no income/expense for transfers | `pvcfo/core/money.py`, `pvcfo/ledger/service.py`, `pvcfo/ledger/snapshot.py`, `pvcfo/db/models.py` | `test_core_money.py`, `test_ledger_service.py`, `test_snapshot.py`; ST-14 (FX); money/ledger smoke tests. Explicit cross-currency FX conversion postings are not created; FX legs/clearing is only partially implemented. | Partial |
| FR-06 | EUR base; EUR/USD/GBP/CHF; FX direction/date/provider/rounding/staleness; as-of vs booking-date conversion; no 1:1 | `pvcfo/ledger/fx.py`, `pvcfo/core/money.py`, `pvcfo/core/timeutil.py`; snapshot conversions | `test_fx.py` (direction, inverse, stale, missing), `test_snapshot.py` (multi-currency), `test_scenarios.py`; ST-14 PASS. | Implemented |
| FR-07 | Commit ledger + outbox transactionally; retry indexing; rebuild/verify index; deletion removes source/derived under retention | `pvcfo/ingestion/service.py`, `pvcfo/ledger/service.py`, `pvcfo/rag/outbox.py`, `pvcfo/rag/index.py`; no delete/export endpoint or retention purge | `test_rag_outbox.py`, `test_rag_payloads.py`; Qdrant integration/rebuild tests in `tests/integration/test_rag_qdrant.py` (require Qdrant); rc.2 retrieval evaluated both transactions and documents. Deletion and retention automation pending. | Partial |
| FR-08 | Local embeddings; masked indexing with owner/date/currency/document/revision metadata; authenticated workspace scoping; top-k=10; evidence dedup; retrieval quality benchmark | `pvcfo/rag/embeddings.py`, `index.py`, `retrieval.py`, `outbox.py`; hashing default, fastembed ONNX optional, Ollama optional | `test_rag_embeddings.py`, `test_rag_payloads.py`, `test_rag_outbox.py`; rc.2 retrieval: fastembed multilingual MiniLM and hashing both 1.0/1.0 (tx and doc), 0 cross-profile violations; `evidence/v1.0.0-rc.2/retrieval/`. | Implemented for text statements; scanned/receipt coverage gap |
| FR-09 | Local category enum/confidence, deterministic rules, unknown stays uncategorized, taxonomy/model tracking, no amount overwrite | `pvcfo/rag/classify.py`, `pvcfo/core/categories.py`, ingestion classification fields | `test_classify_rules.py`; rc.2 classification report: n=1,933, accuracy/macro-F1 1.0, coverage 1.0 (`evidence/v1.0.0-rc.2/metrics/classification.json`); optional Ollama **NOT RUN**. | Implemented |
| FR-10 | Typed intent map for six intents; parameterized SQL/deterministic numbers; RAG evidence only; unsupported intents explain limitations | `pvcfo/advisor/intents.py`, `local.py`, `service.py`, `pvcfo/advisor/routing.py`, routes in `pvcfo/api/routes/advice.py`, `pvcfo/privacy/compiler.py` | Security controls exercise typed intent/parameter checks; rc.2 deterministic routing eval 144/144 exact (test 120/120), endpoints `GET /v1/advisor/routing` and `POST /v1/advisor/route`; no dedicated full advisor orchestration API suite. | Implemented |
| FR-11 | Recurring candidates with cadence/confidence/evidence and confirm/dismiss; robust anomalies; distinguish suspected/confirmed | `pvcfo/engine/recurring.py`, `pvcfo/engine/anomalies.py`, `pvcfo/engine/overview.py` | `test_recurring.py`, `test_engine_anomalies.py`, `test_engine_overview.py`; corpus label files; precision/recall/FPR evaluation report is not included in benchmark output. | Partial |
| FR-12 | Hybrid workflow B1–B9; local-only bypass; market separate | `pvcfo/advisor/service.py`, `pvcfo/privacy/compiler.py`, `pvcfo/gateway/*`, `pvcfo/api/routes/advice.py`; mock provider default; OpenRouter live optional | Gateway/compiler tests; rc.2 live smoke 6/6 and live benchmark A–D/F; no direct full orchestration/API test. DeepSeek direct not run. | Implemented (partial live coverage) |
| FR-13 | Deterministic validator: known IDs/ranges, snapshot references, local recalculation, allocation sum/100, reserve, concentration; label assumptions | `pvcfo/advisor/validator.py`, `schemas/cloud_proposal.schema.json` | `test_advisor_validator.py` (9 tests), ST-12 PASS; mock provider invalid modes in `test_gateway_provider.py`/`test_gateway.py`. | Implemented |
| FR-14 | Evidence-backed local comparison; accepted/rejected codes; locally generated alternatives identified; no external actions; unsupported plans explained | `pvcfo/advisor/service.py` (result rendering data), `apps/web/src/screens/AdvisorScreen.tsx`, local fallback paths | Unit validator/proposal tests; API and Playwright rendering passed in the 2026-12-22 E2E run (local + hybrid preview); no full browser acceptance of every rejected/fallback branch. | Partial |
| FR-15 | 1/3/6/12-month forecast baseline, ETS/ARIMA only with sufficient history, rolling-origin, intervals/warnings | `pvcfo/engine/forecast.py`, `pvcfo/ledger/snapshot.py`, `apps/web/src/screens/ScenarioScreen.tsx` | `test_forecast.py`; rc.2 by-dimension report: baseline MAE 70,984 EUR cents, WAPE 0.3177, coverage 0.8011, ETS worse; non-EUR/statistical scenario `NOT_RUN` (`evidence/v1.0.0-rc.2/metrics/forecast_by_dimension.json`). | Implemented |
| FR-16 | Scenario Lab for six shock families plus STRESS; contracts/assumptions; optional seeded Monte Carlo (5,000 paths) | `pvcfo/engine/scenarios.py`, `pvcfo/api/routes/scenarios.py`, UI Scenario Lab | `test_scenarios.py` (golden oracle, metrics, adjustments, Monte Carlo), `test_engine_oracle.py`; deterministic scenario oracle 5/5; rc.1 E2E 10/10; AC-11 public demo not done. | Implemented |
| FR-17 | Read-only holdings/liabilities, allocation, FX exposure, valuations, rebalancing comparisons with reserve/concentration constraints | `pvcfo/engine/portfolio.py`, `pvcfo/ledger/snapshot.py`, `pvcfo/api/routes/ledger.py` | `test_portfolio.py`, `test_snapshot.py`, `test_engine_overview.py`. | Implemented |
| FR-18 | Synthetic European corpus: 10 profiles, 24–36 months, ≥3,000 transactions, four currencies, documents/receipts, labels, adversarial tasks, splits, hashes, licence | `pvcfo/synthetic/`, frozen `datasets/synthetic/corpus_v1/`; generator seed 20261212; as-of 2026-12-22 | `test_synthetic_corpus.py`, `test_synthetic_determinism.py`, `test_synthetic_tasks.py`; `datasets/synthetic/corpus_v1/manifest.json`; README. | Implemented |
| FR-19 | A–F benchmark lab; frozen tasks; repeated runs; metrics; paired utility gate; failures reported | `pvcfo/benchmark/` (`arms.py`, `harness.py`, `privacy.py`, `retrieval.py`, `forecast.py`, `live.py`), `scripts/run_benchmark.py`, `scripts/run_live_benchmark.py` | rc.1 frozen mock/replay report (120 tasks) plus rc.2 live A–D/F benchmark (E blocked); AC-09 PASS, AC-10 BLOCKED; `tests/benchmark/`. | Partial |
| FR-20 | React/TypeScript UI, local/hybrid mode, synthetic badge, keyboard/responsive, no external analytics | `apps/web/` (seven screens + login), local assets, API hosting | Build/typecheck is in CI; ST-07 checks CSP/local assets; rc.1 **E2E 10/10** passed on 2026-12-22 (desktop + mobile, local + hybrid preview); no rc.2/public browser run; full screen-reader/keyboard audit not recorded. | Partial |
| FR-21 | Synthetic-only public demo in separate project/DB, no uploads/credentials/arbitrary provider calls, quotas/reset/read-only evidence | `docker-compose.demo.yml`, `pvcfo/api/routes/demo.py`, demo guards, `pvcfo/demo/seed.py`, `scripts/seed_demo.py`, `Makefile` demo targets | ST-16 PASS for demo guards/quota/session check; app comp `make demo-up`; no public deployment, no seeded allowed/blocked decision evidence, no per-session reset, AC-11 public acceptance pending. | Partial |

## 3. Security requirements

| ID | Requirement (short) | Implementation | Tests / evidence | Status |
| --- | --- | --- | --- | --- |
| SEC-01 | Internal Docker networks, deny-by-default egress via gateway/proxy, no host network/privileged/Docker socket, internal DB ports, UI ingress, verify from containers | `docker-compose*.yml`, `infra/egress-proxy/`, `infra/port-relay/`, `infra/firewall/` (optional), `infra/scripts/verify_egress_matrix.py` | ST-08 PASS; ST-09 active **107/107** (17 read-only + 90 active); **host firewall not applied**; `port-relay` publishes more than UI on localhost. | Partial |
| SEC-02 | local/hybrid/demo/test profiles; local runs offline after provisioning; private VPS distinct boundary | `docker-compose.yml` + overrides, `pvcfo/config.py`, Makefile | ST-16 PASS; static checks; active egress pass; host firewall not applied; n8n/Qdrant tag-pinned not digest-pinned; offline provisioning not evidenced. | Partial |
| SEC-03 | Construct, not redact: fresh allowlisted DTO, enums/intervals/bounded arrays; no free text/IDs/embeddings/URLs | `pvcfo/privacy/compiler.py`, `pvcfo/privacy/spec.py`, `schemas/outbound_*.json`, gateway validation | `test_privacy_compiler.py`, `test_policy.py`, schema/gateway tests; PII/canary cases; ST-10 PASS on mock capture. | Implemented |
| SEC-04 | Independent fail-closed gateway: raw JSON, schema, policy, consent, budget, destination; reject bad encodings/NaN/duplicates | `pvcfo/gateway/app.py`, `service.py`, `validation.py`, `store.py` | `test_gateway.py` (schema, JSON, consent, TTL, destination, budget, conflicts), `test_gateway_provider.py`; ST-12 etc. | Implemented |
| SEC-05 | Versioned/validated policy lifecycle; pinned digest; least privilege/service identities; gateway no ledger/token access | `pvcfo/privacy/policy.py`, `policies/`, `pvcfo/gateway/` separate DB/image, Compose env | `test_policy.py` (digest/tamper/drift), `test_gateway.py`; ST-15 PASS; same PostgreSQL user for both DBs; no automated policy-review workflow. | Partial |
| SEC-06 | Financial fingerprint: test inference/linkability, coarsen, suppress, budgets, local disclosure history, local-only fallback; no anonymity claim | `pvcfo/privacy/compiler.py`, `pvcfo/gateway/store.py`, `pvcfo/benchmark/privacy.py` | ST-11 PASS; live benchmark AC-09 PASS, **AC-10 BLOCKED** (arm E); mean reconstruction error 4.56 pp; high-risk threshold freeze/held-out denial not evidenced; no anonymity claim. | Partial |
| SEC-07 | Encrypted storage/backups, keys outside repo/images, HMAC matching + encrypted reversible values, scoped token maps with TTL, typed proposal IDs | `pvcfo/masking/vault.py`, `pvcfo/core/crypto.py`, account/hash fields; `.env`/`.gitignore` | Vault TTL/encryption tests (`test_masking_vault.py`), masking tests; no volume/backup encryption or automated backups; rotation manual/untested; key handling is an operator responsibility. | Partial |
| SEC-08 | Audit: run id, timestamp, actor, intent, snapshot/policy digests, schema, DTO digest, decision, destination, model, validation, fallback, evidence; hash-chain + signed/external checkpoints; not immutable vs host | `pvcfo/audit/service.py`, `pvcfo/gateway/store.py`, callers in routes/advisor/ingestion | `test_audit_chain.py`, `test_gateway_audit.py`, ST-15 PASS; rc.2 live smoke records actual provider/model, model_config, usage, cost, latency and digests; optional checkpoints only; no external retention or separate DB writer role. | Partial |
| SEC-09 | Local exact outbound capture, short-lived access controlled; synthetic capture comparison; no raw logs in n8n/observability | `pvcfo/gateway/capture.py`, gateway service, n8n execution settings | `test_gateway.py` capture tests; ST-06/ST-10 PASS; rc.2 live smoke records capture digests with redacted authorization; captures mode 0600/TTL/redacted headers, **not application-encrypted**. | Partial |

## 4. Non-functional requirements

| ID | Requirement (short) | Implementation / evidence | Status |
| --- | --- | --- | --- |
| NFR-01 | Bounded timeout/retry/circuit; no retry for policy/schema/consent; local fallback; record degraded mode | Gateway provider retry/circuit, service fallback; tests `test_gateway_provider.py`, `test_gateway.py`; ST-13 PASS. | Implemented |
| NFR-02 | Warm dashboard p95 ≤2 s, scenario p95 ≤3 s, 10-page OCR ≤120 s (proposed targets) | No target-level performance run; live benchmark reports per-arm latency and OCR/routing reports include timings, but not these acceptance targets. | NOT RUN |
| NFR-03 | ≥85% branch coverage for ledger/compiler/gateway; record commands/commit/images/dataset/timestamp/hardware/artifacts; mocks separate from live | `pyproject.toml` coverage config; CI unit/integration jobs; rc.2 evidence includes env/hash/digest artifacts and live/mock separation; no coverage report; rc.2 strict aggregate still being finalized. | Partial |

## 5. Acceptance criteria and release gates

The specification's evidence policy: PASS means an executed check met its
criterion; mocks/replays are not evidence of live behaviour; reports must use
the frozen corpus/splits.

| ID | Gate (short) | Evidence at this snapshot | Status |
| --- | --- | --- | --- |
| AC-01 | 100% accepted statements reconcile; 0 duplicate postings in reimport/concurrency | Ledger/ingestion tests cover reconciliation, overlap/concurrent duplicates; ST-02/ST-03 PASS. No held-out acceptance report artifact. | Partial |
| AC-02 | ≥99% exact monetary-field extraction on held-out formats; review queue | rc.2 OCR report: 23 scanned statements/306 rows, 0 failures, monetary held-out 158/158, field accuracy details in `evidence/v1.0.0-rc.2/metrics/ocr.json`. Receipts not covered. | Partial (report exists; receipts open) |
| AC-03 | Macro-F1 ≥0.90 on held-out category labels | rc.2 classification n=1,933, accuracy/macro-F1 1.0, coverage 1.0 (`evidence/v1.0.0-rc.2/metrics/classification.json`). | Implemented on synthetic test labels |
| AC-04 | 0 seeded canaries in actual outbound body/headers or logs in strict/local suite; detector recall reported | ST-06 and ST-10 PASS; live benchmark measured B/C/D/F leakage 0, A 2,820 synthetic events (E not measured); live smoke capture redacts authorization. Detector recall report still not located. | Partial |
| AC-05 | 100% blocked bypass/invalid-schema tests; 100% allowed conform | Gateway negative tests and ST-09 active 107/107 pass; host firewall still not applied. | Partial (egress improved) |
| AC-06 | 0 invalid proposals accepted; valid decisions trace to snapshot/policy/evidence | `test_advisor_validator.py`; ST-12 PASS; template displays `snapshot_digest`, policy and consent metadata; no dedicated traceability assertion for every displayed decision. | Partial |
| AC-07 | Forecast report MAE/WAPE/coverage/baseline; deploy complex only if MAE improves | rc.2 by-dimension report: baseline MAE 70,984 EUR cents, WAPE 0.3177, coverage 0.8011, 62 origins/186 errors; ETS MAE 81,226, so baseline retained. Non-EUR and statistical by-scenario `NOT_RUN`; deterministic oracle 5/5. | Implemented (base currency) |
| AC-08 | 100% scripted outages → local/degraded result, no policy relaxation, errors visible | ST-13 PASS (timeout/429/503, one retry, circuit open/recover, fake clock); no full-stack fault-injection artifact. | Partial |
| AC-09 | Strict arm utility ≥90% of full-context; report CI and incremental value; if missed block hybrid | rc.2 live benchmark: D 1.0 vs A 0.9896; ratio 1.0105 (95% CI 1.0021–1.0213); 120 paired tasks; full A/D coverage. **PASS** (`evidence/v1.0.0-rc.2/benchmark-live/report.json`). | PASS (live) |
| AC-10 | Report reconstruction/linkability vs baseline; freeze high-risk thresholds on dev; deny flagged held-out combinations; no anonymity claim | Live benchmark leakage gate PASS (B/C/D/F 0; E not measured), but local gate FAIL because arm E 0/120; pre-existing high-risk threshold freeze/held-out denial still missing (existing definition PARTIAL); reconstruction baseline 4.56 pp. | BLOCKED by arm E |
| AC-11 | Public demo acceptance: desktop/mobile, allowed/blocked payload inspection, decision trace, benchmark evidence, access/session isolation, replay labels | Demo guards and Compose profile exist; ST-16 PASS for upload/hybrid/quota/session in-process; rc.1 local E2E 10/10 passed, but there is no public deployment and no preloaded allowed/blocked demo decisions. | BLOCKED (public demo pending) |
| AC-12 | 60 ± 2 s video: first 5 s problem, final 5 s repo URL, English VO, captions, no secrets, MP4, streaming link, claim review | Script exists at `docs/video-script.md`; video not produced; repository URL not verified. | NOT RUN |

## 6. Threat/security-test mapping

Results are from `evidence/v1.0.0-rc.2/security/controls.json` (in-process,
temporary SQLite; ST-09 performs active network probes against the live stack;
no live provider call). The control lab maps each ST to the corresponding threat
T01–T16; the related unit tests are listed in the controls JSON.

| Threat | ST | Lab result | Primary implementation / related tests | Notes |
| --- | --- | --- | --- | --- |
| T01 malicious PDF/image | ST-01 | **PASS** | `pvcfo/masking/extract.py`, `pvcfo/ingestion/service.py`; `test_extraction_pdf.py`, `test_ingestion_validation.py` | In-process only; no OS sandbox. |
| T02 OCR/locale/sign error | ST-02 | **PASS** | ingestion parsers/pipeline; `test_ingestion_parsing.py`, `test_ingestion_pipeline.py` | rc.2 OCR report covers 23 scanned statements/306 rows; receipts still open. |
| T03 duplicate/replay | ST-03 | **PASS** | fingerprint/unique constraints, concurrency; `test_ingestion_validation.py`, `test_ledger_service.py` | |
| T04 unauthorized local access | ST-04 | **PASS** | `pvcfo/api/auth.py`, deps/middleware; API integration client tests | Test uses temporary API/workspace; no public deployment test. |
| T05 prompt injection | ST-05 | **PASS** | typed intents, DTO-only outbound, untrusted evidence; classifier tests | No provider tools/actions; live OpenRouter returns typed JSON only; local LLM path not run. |
| T06 sensitive logs/backups | ST-06 | **PASS** | redaction, n8n execution settings, no raw body logs; `test_gateway.py` canary test | No backup/log retention or full volume scan; not encrypted at rest. |
| T07 UI exfiltration | ST-07 | **PASS** | local-assets UI, CSP/security headers; `pvcfo/api/middleware.py`; E2E run | Static/in-process checks plus local E2E; no browser network-capture inspection or public-demo test. |
| T08 secrets/dependency risk | ST-08 | **PASS** | static secret scan, Compose least privilege; `scripts/dev_static_checks.py` | No SBOM/SCA/image scan, tag-pinned but not digest-pinned, Python lockfile absent. |
| T09 gateway bypass/SSRF | ST-09 | **PASS** | Compose networks, egress proxy, firewall optional; `test_egress_proxy.py`; `infra/scripts/verify_egress_matrix.py` | Active 107/107; host firewall not applied; source restriction uses Docker reverse DNS. |
| T10 PII/exact money leakage | ST-10 | **PASS** | DTO allowlists, PII scan, fixed provider body, capture; compiler/gateway tests | Mock capture in ST-10; rc.2 live benchmark measured B/C/D/F 0, A 2,820 synthetic (E not measured); no anonymity claim. |
| T11 re-identification/differencing | ST-11 | **PASS** | coarsening/suppression, budgets, disclosure history, baseline reconstruction | Baseline report, no anonymity guarantee; thresholds not frozen. |
| T12 malicious cloud response | ST-12 | **PASS** | proposal schema, validator, safe rendering; `test_advisor_validator.py`, gateway invalid modes | Validator/schema only; no live response. |
| T13 provider outage/latency | ST-13 | **PASS** | retry/circuit/fallback; `test_gateway_provider.py`, `test_gateway.py` | Fake clock/injected provider; no live provider. |
| T14 stale/manipulated market data | ST-14 | **PASS** | fixture/ECB adapter, staleness, missing-rate errors; `test_fx.py`, `test_snapshot.py` | rc.2 market ECB proxy lab exercised the public XML path; fixture remains default. |
| T15 policy/audit tampering | ST-15 | **PASS** | policy digests, hash chains, checkpoints; `test_policy.py`, `test_audit_chain.py`, `test_gateway_audit.py` | Host admin out of scope; no external signed anchor. |
| T16 public demo abuse | ST-16 | **PASS** | demo guards, quotas, workspace isolation; `pvcfo/api/routes/demo.py`, deps | No public deployment; in-process quota; AC-11 pending. |

`tests/security/test_security_controls.py` wraps the ST matrix as a pytest
suite, and `tests/benchmark/test_benchmark_harness.py` covers fast benchmark
logic. ST-09 runs the **active** egress verifier and needs the live stack; the
rc.2 run passed 107/107. The security lab itself does not call a live model;
the rc.2 OpenRouter smoke and benchmark are separate evidence.

## 7. Key gaps and artefact requests

1. **Live evidence:** OpenRouter smoke/benchmark exist; **DeepSeek direct, real
   local-LLM arm E, live captures/model-digest/pricing evidence for DeepSeek** are
   missing. Arm E is 0/120 (local availability probe timed out; prior attempt
   preserved) and AC-10 is BLOCKED.
2. **Egress:** ST-09 active passes 107/107, but AC-05 remains partial because the
   host firewall is not applied; source restriction uses Docker reverse DNS,
   gateway/API share a destination allowlist, and DNS/host channels remain
   residual. T09 is Medium residual.
3. **Browser E2E:** rc.1 local E2E passed 10/10; public-demo acceptance (AC-11),
   an rc.2 browser run and a formal accessibility/keyboard audit remain open.
4. **Quality coverage:** rc.2 OCR and classification reports exist, but receipt
   OCR accuracy, non-EUR forecast accuracy and statistical by-scenario accuracy
   are not measured; recurring/anomaly evaluation metrics are still not in the
   benchmark report.
5. **Release evidence:** rc.2 final suite bundles and a strict aggregate are
   being finalized; no rc.2 `verify-release --strict` aggregate is recorded.
   Coverage and NFR-02 performance are unmeasured.
6. **Retention/lifecycle:** no supported delete/export/retention purge or
   automated encrypted backups; SEC-07/FR-07 and privacy retention remain
   partial.
7. **Host/fabric:** image digest pinning, dependency scans/SBOM, separate
   PostgreSQL roles and reduced localhost port exposure are outstanding.
   `MASKING_SALT` was transiently visible in one tool output and should be
   rotated before public release.
8. **Artifacts:** `docs/screenshots/` are rc.1 dev-mock stills; rc.2 real-stack
   captures, the video and social preview are not produced. Do not fill this
   table with PASS values from screenshots, mocks or code inspection.
