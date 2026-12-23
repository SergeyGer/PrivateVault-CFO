# Changelog

All notable changes are documented here. This release candidate is not a
production release. Dates are UTC unless noted. Version labels use the
specification's release naming; the Python package reports `1.0.0rc1`.

## [v1.0.0-rc.2] — 2026-12-23 (release candidate, not final)

Remediation release candidate. It preserves the rc.1 baseline and adds a live
OpenRouter path, a live privacy–utility benchmark, active egress verification
and a real local ONNX embedding path. The default hybrid provider is still
deterministic **mock/replay**; cloud is disabled unless explicitly enabled.
`v1.0.0` is not released: the real local-LLM arm (AC-10) and the public
demo/video deliverables (AC-11/AC-12) remain open.

### Added

* **OpenRouter provider (PV-1103).** Provider-independent adapter with
  mock/replay as default and OpenRouter as the hybrid default; DeepSeek direct
  preserved. Explicit model allowlists (`openai/gpt-4.1-mini`,
  `openai/gpt-4.1-nano` in the reference configuration) and provider allowlist
  (`azure`); ZDR, `data_collection=deny`, `allow_fallbacks=false`,
  `require_parameters=true`; no models fallback; native strict JSON-schema
  outputs, local validation, timeout/retry/circuit; key injected only into
  `privacy-gateway`; audit of actual provider/model, model configuration, usage,
  cost, latency and request/response digests. OpenRouter account/guardrail must
  be ZDR-only with Safety Retention excluded.
* **Live six-intent smoke.** Synthetic P10 strict-hybrid run through OpenRouter
  → `openai/gpt-4.1-mini` (Azure): 6/6 validated. Evidence:
  `evidence/v1.0.0-rc.2/live-smoke/`.
* **Live privacy–utility benchmark (PV-1105).** Separate 120-task A–F run using
  OpenRouter `openai/gpt-4.1-nano` (Azure/ZDR) and an attempted local Ollama
  arm; frozen configuration, budget, ledger and report under
  `benchmarks/results/live-20261223T085808Z/` and
  `evidence/v1.0.0-rc.2/benchmark-live/`.
* **Local AI / RAG (PV-1104).** `fastembed` ONNX path with
  `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384-d) and
  retained hashing fallback; retrieval evaluation for transactions and
  documents (120 questions each); Ollama embed provider code/tests retained;
  Ollama 0.40.25 plus models measured on the CPU-only VPS.
* **Deterministic routing and forecast reporting (PV-1106).** Local-first
  routing (`sql`, `engine`, `local_rag`, `cloud` only for
  `liquidity_forecast`/`goal_feasibility`/`portfolio_scenario` under explicit
  hybrid+consent); routes exposed in preview/run/audit; `GET
  /v1/advisor/routing` and `POST /v1/advisor/route`; forecast report by
  currency/horizon/profile/scenario with EUR-cent MAE.
* **OCR/classification metrics (PV-1101).** Scanned-statement OCR accuracy
  report (23 statements, 306 rows) and P09/P10 classification report.
* **Active egress and market proxy (PV-1102).** Active egress matrix from the
  six private services, source restriction, redirect denial, market ECB refresh
  through the proxy, isolated nftables namespace test; ST-09 now runs the active
  matrix. 107/107 checks pass; host firewall remains unapplied.
* **Acceptance/evidence tooling.** Acceptance matrix generator, evidence
  integrity checker (`scripts/check_evidence_integrity.py`) and live
  benchmark/retrieval/metrics scripts.
* **ADRs.** ADR-006 (OpenRouter/key isolation/ZDR) and ADR-007 (VPS local
  runtime: fastembed, Ollama measurements, optional ASUS NUC).

### Changed

* Hybrid profile defaults to OpenRouter; egress allowlist includes
  `openrouter.ai` and `www.ecb.europa.eu`; API market refresh uses
  `PVC_FO_MARKET_PROXY_URL`. Egress source restriction allows only the gateway
  and API.
* The security lab ST-09 control invokes `--active` with a 360 s timeout, and
  its evidence/status is `evidence/v1.0.0-rc.2/security/` (16/16, active).
* Documentation release status moved to `v1.0.0-rc.2`; mock/replay and live
  results are kept explicitly separate. `docs/benchmark-live.md` now records
  final arm/AC results.
* Forecast reporting now states MAE in base-currency minor units (EUR cents)
  and separates statistical from deterministic scenario oracles.

### Fixed

* **ST-04 test isolation:** httpx 0.29 keeps both domain- and host-scoped
  cookies; the security lab now clears the cookie jar before installing a
  cross-workspace session so the control cannot accidentally send the valid
  default session. This is a test-harness fix, not an auth change.
* Security-lab ST-09 and the egress verifier now exercise active probes rather
  than only Docker metadata/read-only allow/deny checks.
* Forecast `mae_unit`/coverage definitions and benchmark live/mock separation
  were clarified in reports and docs.

### Evidence

* `evidence/v1.0.0-rc.2/live-smoke/`: 6/6 `RESPONSE_VALIDATED`, provider cost
  **$0.02168**. Production 5-distinct-DTO/24h budget unchanged (first pass five
  intents, sixth denied with `DISCLOSURE_BUDGET_EXCEEDED`; test disclosure rows
  cleared and sixth rerun).
* `evidence/v1.0.0-rc.2/benchmark-live/`: A 120/120 utility **0.9896**
  (95% CI 0.9792–0.9979), B 120/120 **0.9854**, C/D/F 120/120 **1.0**; A
  leakage 2,820, B/C/D/F 0 (E not measured); invalid proposals A 5, B 7, C/D/F 0; E **0/120**
  blocked (local-model availability probe timed out; a prior E attempt is
  preserved); spend **$1.400420 of $5.00**. **AC-09 PASS**
  (ratio 1.0105); **AC-10 BLOCKED**. No rc.1 mock/replay result is reused as
  live.
* `evidence/v1.0.0-rc.2/security/`: 16/16 controls; ST-09 active **107/107**.
* `evidence/v1.0.0-rc.2/retrieval/`: fastembed multilingual MiniLM and hashing
  baseline each Recall@10 1.0 / citation precision 1.0 for 120 transaction and
  120 document questions; 0 cross-profile violations; text statements/CSV only.
* `evidence/v1.0.0-rc.2/metrics/`: OCR 23 scanned statements/306 rows, 0
  failures (held-out monetary 158/158); classification n=1,933, accuracy and
  macro-F1 1.0; routing 144/144; forecast baseline MAE 70,984 EUR cents, WAPE
  0.3177, coverage 0.8011, scenario oracle 5/5.
* rc.1 evidence remains under `evidence/v1.0.0-rc.1/`. rc.2 suite bundles and
  aggregate are still being finalized; the latest generated acceptance matrix
  includes the live benchmark/active-egress evidence and may be regenerated
  after final suites.

### Known gaps

* **Arm E / AC-10:** real local LLM did not complete any of 120 tasks; the
  local-model availability probe timed out and a prior E attempt is preserved.
  Ollama CPU inference is pathologically slow on the reference VPS. The
  pre-existing AC-10 high-risk threshold freeze/held-out denial gate is also
  still missing.
* **Host firewall:** not applied; active egress passes, but the host firewall
  remains a residual limitation.
* **AC-11 / AC-12:** public demo, 60-second video, social artwork and rc.2
  real-stack screenshots are not produced. No public deployment or demo
  acceptance. rc.1 dev-mock screenshots are not evidence.
* **Coverage gaps:** scanned/receipt document retrieval not seeded; receipt OCR
  accuracy not measured; non-EUR forecast accuracy and statistical by-scenario
  accuracy `NOT_RUN`; DeepSeek direct not run live.
* **Release/ops:** rc.2 final suite aggregate/strict verify-release pending;
  NFR-02 performance and NFR-03 coverage unmeasured; backups/restore/rotation
  still untested operationally. Python package metadata still reports
  `1.0.0rc1` while the release label is `v1.0.0-rc.2` (version bump pending).
* **Security hygiene:** `MASKING_SALT` was transiently visible in one tool
  output during this cycle (not in evidence); rotate before public release.

## [v1.0.0-rc.1] — 2026-12-22 (release candidate, not final)

The first implementation baseline of PrivateVault CFO. It is a synthetic-data
local-first demonstrator of reconciled personal finance, deterministic
analytics, local RAG and a consent-gated, typed hybrid AI path. It is **not**
a certified banking system, regulated adviser or anonymity guarantee.

### Added

* **Architecture and safety baseline.** Local-only default; separate
  `masking-api`, `api` and `privacy-gateway` services; internal Docker
  networks; localhost port relay; optional hybrid `egress-proxy`; mock
  provider by default; synthetic/demo badges. Compose profiles/overrides for
  local, hybrid, demo and test plus a Makefile.
* **Document intelligence and ledger.** Content-addressed uploads;
  MIME-by-magic validation; 20 MB/100-page limits; encrypted/malicious PDF
  rejection; text PDF and Tesseract OCR; German/English statement templates
  (including a credit-card liability template); receipt linkage; CSV mapping;
  review/correction with provenance; reconciliation; duplicate/overlap
  handling; integer-minor-unit double-entry postings; clearing/opening
  accounts; FX with direction/rounding/staleness (no 1:1 fallback); balance
  checkpoints; multi-currency reporting; holdings/prices.
* **Deterministic engine.** Cash-flow forecasts (1/3/6/12 months, baseline
  plus optional ETS), rolling-origin backtests, Scenario Lab shocks, STRESS
  and optional seeded Monte Carlo, recurring/anomaly detection, portfolio
  allocation/FX exposure/concentration, goals and golden oracles.
* **Local RAG.** Offline deterministic hashing embeddings (384 dims, optional
  Ollama/fastembed), masked-only Qdrant index, deterministic point ids,
  transactional outbox with retries, rebuild/verify manifests, workspace
  filters, evidence deduplication, rule-based classification and optional
  local LLM classification.
* **Financial Privacy Gateway.** Separate service and DB; compiled typed DTOs
  with schema/policy allowlists, coarsening and rare-bucket suppression;
  signed short-lived consent; fail-closed validation; disclosure budgets
  (5 distinct DTOs and 30 requests per 24 h); provider allowlist; mock and
  DeepSeek adapters with timeout/retry/circuit breaker; denial/degrade
  fallback; local deterministic proposal validation; exact local capture with
  24 h TTL and redacted headers.
* **Audit and operations.** Hash-chained local and gateway audit events,
  optional signed checkpoint helpers, evidence capture, password/session/CSRF
  auth, CSP/security headers, credential rotation guidance, backup/restore and
  index-rebuild procedures, egress-proxy topology, host nftables template and
  optional verifier, n8n workflow exports and bootstrap/smoke scripts.
* **UI.** React 19/TypeScript/Vite UI with Overview, Documents, Advisor,
  Scenario Lab, Privacy Inspector, Benchmark & Security Lab and Audit Trail
  screens plus login; local assets only; synthetic/replay labeling; desktop
  and mobile screenshots in `docs/screenshots/` (captured from the UI **dev
  mock**, not evidence).
* **Synthetic corpus v1 (FR-18).** 10 profiles, 8,636 transactions across
  EUR/USD/GBP/CHF, 925 documents, 144 advisory tasks, 168 retrieval questions
  and 218 adversarial cases; deterministic generator and frozen manifest;
  CC0-1.0 data.
* **Benchmark and security lab.** A–F arms over frozen tasks, leakage/canary
  accounting, disclosure-budget probe, ST-11 reconstruction baseline,
  forecast rolling-origin report, retrieval evaluator, ST-01–ST-16
  controls (mostly in-process; ST-09 uses the read-only Docker/proxy verifier);
  CLI scripts, API routes and a Makefile benchmark target.
* **Tooling and documentation.** CI workflow, static schema/policy/secret/
  workflow checks, release evidence runner, architecture/data-model/ADRs,
  threat model, privacy/DPIA-style template, traceability, testing, deployment,
  runbook, ingestion/gateway/RAG/corpus notes, this changelog and support
  files. Synthetic corpus and CI use no real financial data or secrets.

### Recorded in this release-candidate snapshot

* Unit smoke run: 440 tests, 0 failures/skips (`evidence/smoke/unit/junit.xml`);
  static checks passed (`evidence/smoke/static/`).
* Security controls: **16 PASS, 0 FAIL, 0 NOT_RUN, 0 BLOCKED**. ST-09 used the
  read-only Docker/proxy verifier against the live stack; active direct-egress
  probes and host firewall were not applied.
* Benchmark: frozen mock/replay run over 120 test tasks; live status BLOCKED;
  transaction retrieval ran against Qdrant (see `benchmarks/results/latest.json`
  for current figures, which changed across runs); forecast
  baseline retained because ETS did not improve MAE; mock utility ceiling
  explicitly reported.
* Screenshots: 19 desktop/mobile stills from the dev mock (not benchmark,
  security or browser-E2E evidence).

### Not run / blocked / known issues

* Live DeepSeek API call, provider terms review, live capture/model/pricing
  evidence; optional second cloud provider. Label remains `mock/replay`.
* Real local Ollama/fastembed embeddings or local LLM classification; real
  local vision model.
* Active direct-egress probes (direct IP/DNS/IPv6/redirects) and host nftables
  application. The read-only ST-09 topology/proxy check passed; host
  networking, DNS/IPv6/redirect gaps remain documented residual risks.
* Playwright E2E acceptance NOT RUN: specs now exist, but the latest attempt
  failed; no passing mobile/keyboard E2E evidence. Public demo (AC-11), public
  deployment, per-session demo reset and seeded allowed/blocked evidence remain
  pending.
* AC-02 OCR field-accuracy report, AC-03 classification Macro-F1 report,
  recurring/anomaly evaluation report, NFR-02 performance measurements, NFR-03
  coverage report, backups/restore, key-rotation and end-to-end index rebuild
  verification.
* 60-second video (AC-12) and social-preview artwork; repository URL still
  unverified.
* No Alembic migrations (schema via `create_all`); no supported delete/export
  or automated retention purge; local DB/uploads/captures not
  application-encrypted; no automated/encrypted backups; captures/logs/audit
  retention targets not automated.
* Images n8n/Qdrant are tag-pinned but not digest-pinned; no SBOM/SCA/image
  scan or complete Python lockfile; PyMuPDF is AGPL/commercial and needs review
  before redistribution;
  n8n's Sustainable Use License applies to n8n.
* No formal anonymity/differential-privacy/GDPR certification, penetration test
  or host-security claim. Container isolation is not host security.

### Security summary

No previous release exists, so there are no upgrade notes. Operators must
rotate every placeholder secret, keep the default local-only profile, and not
expose port-relay services beyond localhost. Treat the release candidate as a
demonstrator of controls with synthetic data; see
[docs/known-limitations.md](docs/known-limitations.md) and
[docs/threat-model.md](docs/threat-model.md).

### Changed

* Nothing prior to this baseline. Future changes will be recorded here with
  evidence and migration/rollback notes.
