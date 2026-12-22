# Changelog

All notable changes are documented here. This release candidate is not a
production release. Dates are UTC unless noted. Version labels use the
specification's release naming; the Python package reports `1.0.0rc1`.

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
