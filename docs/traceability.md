# Requirement and evidence traceability

> **Historical v1.0.0-rc.4 traceability snapshot (2026-12-25).** Current
> v1.0.1 status and owner actions: [release notes](release-notes-v1.0.1.md),
> [security triage](security-triage-v1.0.1.md) and
> [Roadmap wiki](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Roadmap).
> rc.4 evidence/tag and the v1.0.0 baseline remain preserved; retired review
> tunnel URLs are not durable links.

Snapshot: `v1.0.0-rc.4` (release label; package metadata reports `1.0.0rc4`),
2026-12-25. The rc.4 release tag `v1.0.0-rc.4` is published and final provenance is PASS;
the rc.4 public demo and video have passed AC-11 and AC-12. Requirements are from
the technical specification v1.0
(`FR-01`–`FR-21`, `SEC-01`–`SEC-09`, `NFR-01`–`NFR-03`, `AC-01`–`AC-12`,
`T01`–`T16`, `ST-01`–`ST-16`). This matrix records what the repository contains
**at this snapshot**; the latest generated acceptance matrix (2026-12-25T13:52:29Z)
records **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN** and may be regenerated
again. Use that generated matrix for current AC status; this table records
requirement-level evidence and gaps. Mandatory gates are reported separately:
RAG-HARD-01 PASS, PV-1302-ARM-E PASS, NET-ENFORCE-01 PASS, PV-1301-OPENROUTER-ZDR
PASS, PV-1305-PROVENANCE PASS.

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
| `evidence/v1.0.0-rc.4/acceptance/` | rc.4 generated matrix (12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN), ingestion/traceability/fault-injection reruns, integrity log. | Final matrix regenerated after provenance PASS (2026-12-25T13:52:29Z). |
| `evidence/v1.0.0-rc.4/rag-hard/` and `metrics/rag_hard_gate.json` | RAG-HARD-01 PASS: frozen 235 (177 answerable/58 unanswerable) + separate 58 unanswerable; BGE-M3 primary, metrics and provider baselines. | Held-out authoring bias; three FX Transfer extra citations; one German document-recall miss. |
| `evidence/v1.0.0-rc.4/arm-e/` and `metrics/arm_e_summary.json` | Arm E 3/3 repeats, 120/120 E+F each, combined utility 0.867361, 7B post-selection reference; integrity/freeze. | CPU-only shared host; small local models; raw validity 0.469444 (all invalid rejected). |
| `evidence/v1.0.0-rc.4/security/` | ST-01–ST-16 16/16; active egress 107/107; N8N password rotation; salt-backup cleanup; secret scan 190 findings/0 real; OpenRouter privacy PASS (API effective `zdr_required` true all five groups; models/Azure PASS; signed owner attestation verified `ready_for_closure`/`owner_attested_ready`; residual accepted as documented unresolved). | Host firewall not applied; residual USD 0.01252510 unattributed; no account-wide ZDR claim. |
| `evidence/v1.0.0-rc.4/{lint,static,unit,integration,security,e2e,benchmark}/` and `manifest.json` | rc.4 suite runs passed; benchmark is mock/replay. | Suite success is not AC compliance. |
| `evidence/v1.0.0-rc.4/{public-demo,screenshots}/` and `docs/screenshots/rc4/` | rc.4 local/public desktop+mobile acceptance, 22 screenshots each, public demo checks passed (**AC-11 PASS**). | Public tunnel is ephemeral; shared workspace; no per-visitor isolation. |
| `evidence/v1.0.0-rc.4/video/` | 60.000 s 1920×1080 H.264/AAC media checks, public HTTP 200/206, mobile 390×844 playback, review evidence; **AC-12 PASS**. | Review URL ephemeral; no YouTube upload; owner visual review pending. |
| `evidence/v1.0.0-rc.4/provenance/` | Scaffold for the final PV-1305 clean-checkout run. | Pending rc.4 commit/image rebuilds. |
| Historical rc.3 `evidence/v1.0.0-rc.3/acceptance/` | Executed ingestion (859/859, 23 OCR, 0 duplicates, 8,636/8,636 ledger), traceability (60/30 valid all traced, 43 invalid/0 accepted) and fault-injection (10/10, 126/126) evidence; rc.3 matrix (12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN). | Retained as history; superseded for rc.4 by the current matrix. |
| Historical rc.3 `evidence/v1.0.0-rc.3/security/` | ST-01–ST-16 16/16; active egress 107/107; salt rotation; secret scan 0 real/suspected; OpenRouter privacy account FAIL/BLOCKED. | Retained as history. |
| Historical rc.3 `evidence/v1.0.0-rc.3/benchmark-repeats/` | Three complete live A–D/F repeats, AC-09 PASS in all; spend/reconciliation; as-run and rescan leakage; prompt variant. | Arm E not included; retained; no new rc.4 paid cloud calls. |
| Historical rc.3 `evidence/v1.0.0-rc.3/retrieval/` | Extended v2 180 queries, 203 docs/448 chunks incl. scans/receipts, 0 skipped; lower precision and unanswerable weakness. | Retained as history; rc.4 gate is RAG-HARD-01. |
| Historical rc.3 `evidence/v1.0.0-rc.3/risk/` | Frozen pv-risk-v1 high-risk gate: 16/16 held-out denied, 17/17 ordinary allowed, budget concurrency/restart, mock regression. | Policy heuristic, not anonymity/DP proof; small synthetic held-out (N=16); retained as AC-10 evidence. |
| Historical rc.3 `evidence/v1.0.0-rc.3/screenshots/` and `public-demo/` | 22 local and 22 public quick-tunnel screenshots; local and public acceptance (15/15 checks, 14 curl checks); rc.3 AC-11 PASS. | Tunnel is ephemeral; shared workspace; not rc.4 evidence. |
| Historical rc.3 `evidence/v1.0.0-rc.3/reasoning/` | Frozen 40-task reasoning benchmark config/manifest. | No results (NOT RUN); separate research benchmark. |
| `evidence/v1.0.0-rc.2/live-smoke/` | OpenRouter six-intent smoke: **6/6 RESPONSE_VALIDATED**, provider cost **$0.02168**; production 5-DTO budget unchanged (sixth denied, then test disclosure rows cleared and rerun). | Synthetic P10 only; a smoke, not the A–F benchmark. |
| `evidence/v1.0.0-rc.2/benchmark-live/` | Live 120-task OpenRouter benchmark: A–D/F full coverage; E 0/120 blocked; spend **$1.400420 of $5**; **AC-09 PASS**, **AC-10 BLOCKED**. | Arms A–C are benchmark-only; synthetic corpus; one temperature-0 sample; E has no result. |
| `evidence/v1.0.0-rc.2/security/` | ST-01–ST-16: **16 PASS, 0 FAIL, 0 NOT_RUN**; ST-09 active **107/107**; duration 260.5 s. | Most controls temporary SQLite/TestClient/fake clock; host firewall not applied; no live provider call in ST. |
| `evidence/v1.0.0-rc.2/egress/` | Active egress 107/107 (17 read-only + 90 active), market ECB lab, isolated redirect lab, nftables netns 8/8. | Host firewall not applied; source restriction uses Docker reverse DNS; gateway/API share destination allowlist. |
| `evidence/v1.0.0-rc.2/metrics/` | OCR (23 scanned/306 rows), classification (n=1,933), routing (144/144), forecast by dimension (MAE 70,984 cents, coverage 0.8011). | Receipt OCR not covered; non-EUR and statistical scenario forecasts NOT_RUN. |
| `evidence/v1.0.0-rc.2/retrieval/` | fastembed multilingual MiniLM and hashing baseline: tx/doc recall 1.0, citation precision 1.0, 0 cross-profile violations. | Scanned statements and receipts not seeded. |
| `evidence/v1.0.0-rc.2/local-ai/environment.json` | VPS/Ollama environment and model list. | CPU timing measurements are documented in `docs/rag.md`, not a separate evidence JSON. |
| `evidence/v1.0.0-rc.2/acceptance/` | Historical rc.2 acceptance matrix plus integrity evidence, including rc.2 live benchmark/active-egress evidence. | Superseded; use the latest generated matrix. |
| `benchmarks/results/latest.json` (`LATEST` points to `20261225T062806Z`) | rc.4 **mock/replay** A–F rerun: label **mock/replay**, live **BLOCKED**, all arms utility 1.0; document retrieval NOT_RUN; no new paid cloud calls. | Mock provider ceiling; rc.2 live and rc.3 repeats are separate. |
| `evidence/v1.0.0-rc.1/` release evidence | rc.1 security (read-only ST-09) and all 7 release-gate suites. | Historical; superseded where rc.2 evidence exists. |
| `tests/unit/*` | Main unit/property coverage | Some required flows have no direct test (see below). |
| `tests/integration/*` | Egress-proxy, Qdrant RAG, ingestion API and workflow static integration tests | Qdrant/n8n-live/active-egress tests are opt-in; rc.4 integration suite passed. |
| `tests/e2e/` | Playwright specs (`specs/cockpit.spec.ts`, 10 tests) plus rc4 demo/video scripts | rc.1 passed 10/10; rc.4 local/public demo acceptance and e2e suite passed (**AC-11 PASS**); rc.4 video/public-review checks passed (**AC-12 PASS**). |
| `tests/security/test_security_controls.py` | pytest wrapper marked `security` that executes the ST matrix in a temp evidence dir | ST-09 requires the live stack for its active verifier; without it that control reports NOT_RUN. |
| `tests/benchmark/test_benchmark_harness.py` | Fast benchmark harness tests marked `benchmark` (scoring, leakage, baseline/probe, local-answer shape) | Does not replace the full scripted benchmark run. |

Canonical paths not present at this snapshot and therefore **PENDING**:
`evidence/v1.0.0-rc.4/social-preview` and the final provenance bundle
(`release_provenance.json`, `clean-checkout.json`, etc.); final
acceptance-matrix regeneration; host-firewall application (not approved). rc.4
public demo, screenshots, video and e2e evidence exist. A live-provider evidence
bundle exists (rc.2 smoke/benchmark and rc.3 repeats); rc.4 made no new paid
cloud calls. Arm E is complete at 3/3; DeepSeek direct remains NOT RUN. rc.3
social-preview artwork and demo acceptance exist as history only.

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
| FR-08 | Local embeddings; masked indexing with owner/date/currency/document/revision metadata; authenticated workspace scoping; top-k=10; evidence dedup; retrieval quality benchmark | `pvcfo/rag/embeddings.py`, `index.py`, `retrieval.py`, `outbox.py`, `gate.py`; hashing default, fastembed ONNX optional, Ollama optional | `test_rag_embeddings.py`, `test_rag_payloads.py`, `test_rag_outbox.py`, `test_rag_gate.py`, `test_rag_hard_regression.py`; rc.4 **RAG-HARD-01 PASS** (235 held-out + 58 expanded unanswerables; Tx R@10 1.000000, Doc R@10 0.994350, precision 0.988701/0.985876, detection 1.000000, false abstention 0.000000, false citations 0, oracle 120/120). rc.3 extended v2 retained as history (precision 0.8407/0.8417, 0/9 abstention). | Implemented; RAG-HARD-01 PASS; authoring-bias/FX Transfer limits documented |
| FR-09 | Local category enum/confidence, deterministic rules, unknown stays uncategorized, taxonomy/model tracking, no amount overwrite | `pvcfo/rag/classify.py`, `pvcfo/core/categories.py`, ingestion classification fields | `test_classify_rules.py`; rc.2 classification report: n=1,933, accuracy/macro-F1 1.0, coverage 1.0 (`evidence/v1.0.0-rc.2/metrics/classification.json`); optional Ollama **NOT RUN**. | Implemented |
| FR-10 | Typed intent map for six intents; parameterized SQL/deterministic numbers; RAG evidence only; unsupported intents explain limitations | `pvcfo/advisor/intents.py`, `local.py`, `service.py`, `pvcfo/advisor/routing.py`, routes in `pvcfo/api/routes/advice.py`, `pvcfo/privacy/compiler.py` | Security controls exercise typed intent/parameter checks; rc.2 deterministic routing eval 144/144 exact (test 120/120), endpoints `GET /v1/advisor/routing` and `POST /v1/advisor/route`; no dedicated full advisor orchestration API suite. | Implemented |
| FR-11 | Recurring candidates with cadence/confidence/evidence and confirm/dismiss; robust anomalies; distinguish suspected/confirmed | `pvcfo/engine/recurring.py`, `pvcfo/engine/anomalies.py`, `pvcfo/engine/overview.py` | `test_recurring.py`, `test_engine_anomalies.py`, `test_engine_overview.py`; corpus label files; precision/recall/FPR evaluation report is not included in benchmark output. | Partial |
| FR-12 | Hybrid workflow B1–B9; local-only bypass; market separate | `pvcfo/advisor/service.py`, `pvcfo/privacy/compiler.py`, `pvcfo/gateway/*`, `pvcfo/api/routes/advice.py`; mock provider default; OpenRouter live optional | Gateway/compiler tests; rc.2 live smoke 6/6; rc.3 three live A–D/F repeats; app OpenRouter request config passes, target-key effective `zdr_required` is true all five groups (API-verified 2026-12-25T08:49Z), models are available via Azure and the signed owner evidence yields `ready_for_closure`/`owner_attested_ready`; PV-1301 is PASS (global account privacy unchanged; no account-wide claim). No dedicated full orchestration/API test; DeepSeek direct not run. | Implemented (partial live coverage) |
| FR-13 | Deterministic validator: known IDs/ranges, snapshot references, local recalculation, allocation sum/100, reserve, concentration; label assumptions | `pvcfo/advisor/validator.py`, `schemas/cloud_proposal.schema.json` | `test_advisor_validator.py` (9 tests), ST-12 PASS; mock provider invalid modes in `test_gateway_provider.py`/`test_gateway.py`. | Implemented |
| FR-14 | Evidence-backed local comparison; accepted/rejected codes; locally generated alternatives identified; no external actions; unsupported plans explained | `pvcfo/advisor/service.py` (result rendering data), `apps/web/src/screens/AdvisorScreen.tsx`, local fallback paths | Unit validator/proposal tests; API and Playwright rendering passed in the 2026-12-22 E2E run (local + hybrid preview); no full browser acceptance of every rejected/fallback branch. | Partial |
| FR-15 | 1/3/6/12-month forecast baseline, ETS/ARIMA only with sufficient history, rolling-origin, intervals/warnings | `pvcfo/engine/forecast.py`, `pvcfo/ledger/snapshot.py`, `apps/web/src/screens/ScenarioScreen.tsx` | `test_forecast.py`; rc.2 by-dimension report: baseline MAE 70,984 EUR cents, WAPE 0.3177, coverage 0.8011, ETS worse; non-EUR/statistical scenario `NOT_RUN` (`evidence/v1.0.0-rc.2/metrics/forecast_by_dimension.json`). | Implemented |
| FR-16 | Scenario Lab for six shock families plus STRESS; contracts/assumptions; optional seeded Monte Carlo (5,000 paths) | `pvcfo/engine/scenarios.py`, `pvcfo/api/routes/scenarios.py`, UI Scenario Lab | `test_scenarios.py` (golden oracle, metrics, adjustments, Monte Carlo), `test_engine_oracle.py`; deterministic scenario oracle 5/5; rc.1 E2E 10/10; rc.4 local/public demo acceptance passed (AC-11). | Implemented |
| FR-17 | Read-only holdings/liabilities, allocation, FX exposure, valuations, rebalancing comparisons with reserve/concentration constraints | `pvcfo/engine/portfolio.py`, `pvcfo/ledger/snapshot.py`, `pvcfo/api/routes/ledger.py` | `test_portfolio.py`, `test_snapshot.py`, `test_engine_overview.py`. | Implemented |
| FR-18 | Synthetic European corpus: 10 profiles, 24–36 months, ≥3,000 transactions, four currencies, documents/receipts, labels, adversarial tasks, splits, hashes, licence | `pvcfo/synthetic/`, frozen `datasets/synthetic/corpus_v1/`; generator seed 20261212; as-of 2026-12-22 | `test_synthetic_corpus.py`, `test_synthetic_determinism.py`, `test_synthetic_tasks.py`; `datasets/synthetic/corpus_v1/manifest.json`; README. | Implemented |
| FR-19 | A–F benchmark lab; frozen tasks; repeated runs; metrics; paired utility gate; failures reported | `pvcfo/benchmark/` (`arms.py`, `harness.py`, `privacy.py`, `retrieval.py`, `forecast.py`, `live.py`, `arm_e.py`), `scripts/run_benchmark.py`, `scripts/run_live_benchmark.py`, `scripts/run_arm_e.py` | rc.4 mock/replay rerun (120 tasks, A–F utility 1.0); rc.2 live A–D/F benchmark and rc.3 three live repeats retained; AC-09 PASS; rc.4 **Arm E 3/3 repeats complete** (120/120 E+F each, combined utility 0.867361, 7B post-selection reference); `tests/benchmark/`. | Implemented; live repeats are rc.3 history, Arm E complete |
| FR-20 | React/TypeScript UI, local/hybrid mode, synthetic badge, keyboard/responsive, no external analytics | `apps/web/` (seven screens + login), local assets, API hosting | Build/typecheck is in CI; ST-07 checks CSP/local assets; rc.1 E2E 10/10 passed; rc.4 local/public desktop+mobile acceptance passed (22 screenshots each; AC-11); full screen-reader/keyboard audit not recorded. | Partial |
| FR-21 | Synthetic-only public demo in separate project/DB, no uploads/credentials/arbitrary provider calls, quotas/reset/read-only evidence | `docker-compose.demo.yml`, `pvcfo/api/routes/demo.py`, demo guards, `pvcfo/demo/seed.py`, `scripts/seed_demo.py`, `Makefile` demo targets | ST-16 PASS; rc.4 local and public quick-tunnel acceptance passed (**AC-11 PASS**); no per-session reset, shared workspace, ephemeral URL, incomplete write-route isolation. | Partial |

## 3. Security requirements

| ID | Requirement (short) | Implementation | Tests / evidence | Status |
| --- | --- | --- | --- | --- |
| SEC-01 | Internal Docker networks, deny-by-default egress via gateway/proxy, no host network/privileged/Docker socket, internal DB ports, UI ingress, verify from containers | `docker-compose*.yml`, `infra/egress-proxy/`, `infra/port-relay/`, `infra/firewall/` (optional), `infra/scripts/verify_egress_matrix.py` | ST-08 PASS; ST-09 active **107/107** (17 read-only + 90 active); **host firewall not applied**; `port-relay` publishes more than UI on localhost. | Partial |
| SEC-02 | local/hybrid/demo/test profiles; local runs offline after provisioning; private VPS distinct boundary | `docker-compose.yml` + overrides, `pvcfo/config.py`, Makefile | ST-16 PASS; static checks; active egress pass; host firewall not applied; n8n/Qdrant tag-pinned not digest-pinned; offline provisioning not evidenced. | Partial |
| SEC-03 | Construct, not redact: fresh allowlisted DTO, enums/intervals/bounded arrays; no free text/IDs/embeddings/URLs | `pvcfo/privacy/compiler.py`, `pvcfo/privacy/spec.py`, `schemas/outbound_*.json`, gateway validation | `test_privacy_compiler.py`, `test_policy.py`, schema/gateway tests; PII/canary cases; ST-10 PASS on mock capture. | Implemented |
| SEC-04 | Independent fail-closed gateway: raw JSON, schema, policy, consent, budget, destination; reject bad encodings/NaN/duplicates | `pvcfo/gateway/app.py`, `service.py`, `validation.py`, `store.py` | `test_gateway.py` (schema, JSON, consent, TTL, destination, budget, conflicts), `test_gateway_provider.py`; ST-12 etc. | Implemented |
| SEC-05 | Versioned/validated policy lifecycle; pinned digest; least privilege/service identities; gateway no ledger/token access | `pvcfo/privacy/policy.py`, `policies/`, `pvcfo/gateway/` separate DB/image, Compose env | `test_policy.py` (digest/tamper/drift), `test_gateway.py`; ST-15 PASS; same PostgreSQL user for both DBs; no automated policy-review workflow. | Partial |
| SEC-06 | Financial fingerprint: test inference/linkability, coarsen, suppress, budgets, local disclosure history, local-only fallback; no anonymity claim | `pvcfo/privacy/compiler.py`, `pvcfo/privacy/risk.py`, `pvcfo/gateway/store.py`, `pvcfo/benchmark/privacy.py` | rc.3 frozen `pv-risk-v1` gate: held-out 16/16 high-risk denied, 17/17 ordinary allowed, 0 false denials; known-anchor mean 3.0087 pp; linkability 0.3333 after gate; budget concurrency/restart pass. ST-11 still PASS. AC-10 PASS on this retained evidence; rc.4 Arm E is complete at 3/3 repeats (utility 0.867361) and reported separately. No anonymity claim, held-out N=16. | Partial (risk evidence added) |
| SEC-07 | Encrypted storage/backups, keys outside repo/images, HMAC matching + encrypted reversible values, scoped token maps with TTL, typed proposal IDs | `pvcfo/masking/vault.py`, `pvcfo/core/crypto.py`, account/hash fields; `.env`/`.gitignore` | Vault TTL/encryption tests (`test_masking_vault.py`), masking tests; no volume/backup encryption or automated backups; rotation manual/untested; key handling is an operator responsibility. | Partial |
| SEC-08 | Audit: run id, timestamp, actor, intent, snapshot/policy digests, schema, DTO digest, decision, destination, model, validation, fallback, evidence; hash-chain + signed/external checkpoints; not immutable vs host | `pvcfo/audit/service.py`, `pvcfo/gateway/store.py`, callers in routes/advisor/ingestion | `test_audit_chain.py`, `test_gateway_audit.py`, ST-15 PASS; rc.2 live smoke records actual provider/model, model_config, usage, cost, latency and digests; optional checkpoints only; no external retention or separate DB writer role. | Partial |
| SEC-09 | Local exact outbound capture, short-lived access controlled; synthetic capture comparison; no raw logs in n8n/observability | `pvcfo/gateway/capture.py`, gateway service, n8n execution settings | `test_gateway.py` capture tests; ST-06/ST-10 PASS; rc.2 live smoke records capture digests with redacted authorization; captures mode 0600/TTL/redacted headers, **not application-encrypted**. | Partial |

## 4. Non-functional requirements

| ID | Requirement (short) | Implementation / evidence | Status |
| --- | --- | --- | --- |
| NFR-01 | Bounded timeout/retry/circuit; no retry for policy/schema/consent; local fallback; record degraded mode | Gateway provider retry/circuit, service fallback; tests `test_gateway_provider.py`, `test_gateway.py`; ST-13 PASS. | Implemented |
| NFR-02 | Warm dashboard p95 ≤2 s, scenario p95 ≤3 s, 10-page OCR ≤120 s (proposed targets) | No target-level performance run; live benchmark reports per-arm latency and OCR/routing reports include timings, but not these acceptance targets. | NOT RUN |
| NFR-03 | ≥85% branch coverage for ledger/compiler/gateway; record commands/commit/images/dataset/timestamp/hardware/artifacts; mocks separate from live | `pyproject.toml` coverage config; CI unit/integration/security-controls/rag-gate jobs; rc.4 evidence includes env/hash/digest artifacts and live/mock separation; no coverage report; rc.4 strict provenance/clean-checkout aggregate PASS (9/9 suites on `816a6e6`). | Partial |

## 5. Acceptance criteria and release gates

The specification's evidence policy: PASS means an executed check met its
criterion; mocks/replays are not evidence of live behaviour; reports must use
the frozen corpus/splits.

| ID | Gate (short) | Evidence at this snapshot | Status |
| --- | --- | --- | --- |
| AC-01 | 100% accepted statements reconcile; 0 duplicate postings in reimport/concurrency | rc.3 executed ingestion acceptance: 859/859 accepted, 100% reconciled in original currency incl. 23/23 scans via OCR; reimport/overlap/concurrency (4 workers) 0 duplicate postings; 8,636/8,636 ledger transactions matched. `evidence/v1.0.0-rc.3/metrics/ingestion_acceptance.json`. | PASS (synthetic evidence) |
| AC-02 | ≥99% exact monetary-field extraction on held-out formats; review queue | rc.2 OCR report: 23 scanned statements/306 rows, 0 failures, monetary held-out 158/158, field accuracy details in `evidence/v1.0.0-rc.2/metrics/ocr.json`. rc.3 retrieval seeded scans/receipts but did not add a receipt field-accuracy report. | PASS (receipt field accuracy open) |
| AC-03 | Macro-F1 ≥0.90 on held-out category labels | rc.2 classification n=1,933, accuracy/macro-F1 1.0, coverage 1.0 (`evidence/v1.0.0-rc.2/metrics/classification.json`). | PASS (synthetic test labels) |
| AC-04 | 0 seeded canaries in actual outbound body/headers or logs in strict/local suite; detector recall reported | ST-06 and ST-10 PASS; rc.3 repeats report as-run leakage and a current-detector rescan; PII detector recall report now exists (`evidence/v1.0.0-rc.3/metrics/pii_detector_recall.json`, bare/labelled 45/45, adversarial 41 exact, non-PII FP 0/21). Account-number detector false positives in as-run repeat 2 are explained by the pre-fix detector. | PASS (with reported A leakage) |
| AC-05 | 100% blocked bypass/invalid-schema tests; 100% allowed conform | Gateway negative tests and ST-09 active 107/107 pass; redirect 16/16; host firewall still not applied. | PASS (host firewall residual) |
| AC-06 | 0 invalid proposals accepted; valid decisions trace to snapshot/policy/evidence | rc.3 decision-trace acceptance: 60 displayed decisions (30 valid, all traced = 100%), 43 invalid proposals attempted/0 accepted; audit chains valid; snapshot/policy/evidence/payload-hash/TTL present. `evidence/v1.0.0-rc.3/metrics/decision_trace_acceptance.json`. | PASS (synthetic evidence) |
| AC-07 | Forecast report MAE/WAPE/coverage/baseline; deploy complex only if MAE improves | rc.2 by-dimension report: baseline MAE 70,984 EUR cents, WAPE 0.3177, coverage 0.8011, 62 origins/186 errors; ETS MAE 81,226, so baseline retained. Non-EUR and statistical by-scenario `NOT_RUN`; deterministic oracle 5/5. | PASS (base currency) |
| AC-08 | 100% scripted outages → local/degraded result, no policy relaxation, errors visible | rc.3 fault-injection acceptance: 10/10 cases (cloud timeout/429/503/circuit, local-model outage, gateway DB/DB/Qdrant outages, no-cloud local-only/denial), 126/126 policy-relaxation checks, `policy_relaxed=false`; ST-13 still covers the unit path. | PASS (synthetic evidence) |
| AC-09 | Strict arm utility ≥90% of full-context; report CI and incremental value; if missed block hybrid | rc.3 three complete live repeats: D 1.0 vs A 0.9896/0.9917/0.9896; ratios 1.010527/1.008403/1.010527 (mean 1.009819); 120 paired tasks each. **PASS** in all three (`evidence/v1.0.0-rc.3/benchmark-repeats/`). | PASS (live repeats) |
| AC-10 | Report reconstruction/linkability vs baseline; freeze high-risk thresholds on dev; deny flagged held-out combinations; no anonymity claim | rc.3 frozen gate denies 16/16 held-out high-risk combinations, allows 17/17 ordinary (0 false denials), known-anchor mean 3.0087 pp, linkability 0.3333 after gate; budget concurrency/restart and mock regression pass. Current rc.4 matrix records **PASS** on this retained evidence, independent of the now-complete Arm E 3/3 run (utility 0.867361). | PASS (risk gate) |
| AC-11 | Public demo acceptance: desktop/mobile, allowed/blocked payload inspection, decision trace, benchmark evidence, access/session isolation, replay labels | rc.4 local and public quick-tunnel acceptance passed: 22 screenshots each, desktop + mobile, anonymous denial, session/CSRF isolation, demo guards, allowed/blocked payload inspection, decision trace and benchmark/evidence checks, replay labels. The acceptance tunnel was ephemeral and is retired; its URL is not retained in current docs. | PASS (ephemeral public tunnel) |
| AC-12 | 60 ± 2 s video: first 5 s problem, final 5 s repo URL, English VO, captions, no secrets, MP4, streaming link, claim review | rc.4 60.000 s 1920×1080 H.264/AAC 30 fps video with embedded `mov_text` + SRT/VTT, English TTS voiceover, public HTTP 200/206 and mobile 390×844 playback; verified repository URL in the final 5 s. The review page used an ephemeral Quick Tunnel (retired; URL not retained); the video was later published on YouTube (<https://youtu.be/G3Ae4k0_Zo0>); downloadable SRT/VTT and the GitHub-hosted MP4 are the durable archive. | PASS (ephemeral review page; owner visual review pending) |

## 6. Threat/security-test mapping

Results are from `evidence/v1.0.0-rc.4/security/controls.json` (in-process,
temporary SQLite; ST-09 performs active network probes against the live stack;
no live provider call). The control lab maps each ST to the corresponding threat
T01–T16; the related unit tests are listed in the controls JSON. rc.3 control
evidence is preserved as history.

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
| T10 PII/exact money leakage | ST-10 | **PASS** | DTO allowlists, PII scan, fixed provider body, capture; compiler/gateway tests | Mock capture in ST-10; rc.2 live benchmark measured B/C/D/F 0, A 2,820 synthetic; rc.4 Arm E outbound leakage 0 (response leakage 192); no anonymity claim. |
| T11 re-identification/differencing | ST-11 | **PASS** | coarsening/suppression, budgets, disclosure history, baseline reconstruction, frozen risk gate | Baseline report plus rc.3 frozen `pv-risk-v1` gate; no anonymity guarantee. |
| T12 malicious cloud response | ST-12 | **PASS** | proposal schema, validator, safe rendering; `test_advisor_validator.py`, gateway invalid modes | Validator/schema only; no live response. |
| T13 provider outage/latency | ST-13 | **PASS** | retry/circuit/fallback; `test_gateway_provider.py`, `test_gateway.py` | Fake clock/injected provider; no live provider. |
| T14 stale/manipulated market data | ST-14 | **PASS** | fixture/ECB adapter, staleness, missing-rate errors; `test_fx.py`, `test_snapshot.py` | rc.2 market ECB proxy lab exercised the public XML path; fixture remains default. |
| T15 policy/audit tampering | ST-15 | **PASS** | policy digests, hash chains, checkpoints; `test_policy.py`, `test_audit_chain.py`, `test_gateway_audit.py` | Host admin out of scope; no external signed anchor. |
| T16 public demo abuse | ST-16 | **PASS** | demo guards, quotas, workspace isolation; `pvcfo/api/routes/demo.py`, deps | rc.4 public quick-tunnel acceptance passed (AC-11); ephemeral URL, shared workspace, no per-visitor reset. |

`tests/security/test_security_controls.py` wraps the ST matrix as a pytest
suite, and `tests/benchmark/test_benchmark_harness.py` covers fast benchmark
logic. ST-09 runs the **active** egress verifier and needs the live stack; the
rc.2 run passed 107/107. The security lab itself does not call a live model;
the rc.2 OpenRouter smoke and benchmark are separate evidence.

## 7. Key gaps and artefact requests

1. **Live evidence:** rc.2 OpenRouter smoke/benchmark and rc.3 three complete
   A–D/F repeats exist; rc.4 made no new paid cloud calls. **rc.4 Arm E is
   complete at 3/3 repeats** (120/120 E+F each, combined utility 0.867361,
   validity 0.469444, outbound leakage 0, response leakage 192) and the 7B row is
   a post-selection reference (12 attempted, 9 complete, 3 parse errors). The
   selected model remains 3B. DeepSeek direct remains NOT RUN. OpenRouter
   target-key effective `zdr_required` is true for all five groups
   (API-verified 2026-12-25T08:49Z); signed owner evidence yields
   `ready_for_closure`/`owner_attested_ready`; PV-1301 is PASS; no account-wide
   claim.
2. **Egress:** ST-09 active passes 107/107, but AC-05 remains partial because the
   host firewall is not applied; source restriction uses Docker reverse DNS,
   gateway/API share a destination allowlist, and DNS/host channels remain
   residual. T09 is Medium residual.
3. **Browser E2E / public demo / video:** rc.4 local and public desktop/mobile
   acceptance passed (**AC-11 PASS**) and the rc.4 60-second video passed
   public/mobile checks (**AC-12 PASS**), both via ephemeral quick tunnels. A
   durable deployment/video platform, formal accessibility/keyboard audit and
   per-visitor isolation remain open.
4. **Quality coverage:** RAG-HARD-01 passes, with held-out authoring-bias,
   three `FX Transfer` extra-citation queries and one German document-recall
   miss documented. rc.3 extended v2's lower precision and 0/9 unanswerable
   abstention are historical. Receipt field OCR accuracy, non-EUR forecast
   accuracy and statistical by-scenario accuracy are not measured;
   recurring/anomaly evaluation metrics are still not in the benchmark report.
5. **Release evidence:** rc.4 suite bundles and a current acceptance matrix
   (12 PASS/0 BLOCKED) exist, but final provenance (clean-checkout run) and image
   rebuilds are pending. Coverage, NFR-02 performance
   and the reasoning benchmark (NOT RUN) remain unmeasured.
6. **Retention/lifecycle:** no supported delete/export/retention purge or
   automated encrypted backups; SEC-07/FR-07 and privacy retention remain
   partial.
7. **Host/fabric:** image digest pinning, dependency scans/SBOM, separate
   PostgreSQL roles and reduced localhost port exposure are outstanding.
   rc.4 rotated `N8N_OWNER_PASSWORD` and validated/removed the old-salt backup;
   the host firewall remains optional and unapplied.
8. **Artifacts:** rc.4 screenshots, local/public demo acceptance (22 images each)
   and 60-second video evidence exist; their review URLs are ephemeral. The
   Social Preview refresh is pending and rc.3 media is historical. Owner
   visual/real-device review and Social Preview upload remain owner actions. The
   rc.4 release tag `v1.0.0-rc.4` is published. Do not fill this table with PASS
   values from screenshots, mocks or code inspection.
9. **Governance:** CI now has tesseract for unit tests and new
   `security-controls`/`rag-gate` jobs; GitHub Issues #1–#10 and milestones
   exist (issue #10 tracks rc.4); `main` branch protection is enabled and enforced;
   final CI green. A 12/12 AC matrix would still not authorize `v1.0.0`.
