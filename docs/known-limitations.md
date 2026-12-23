# Known limitations

Snapshot: `v1.0.0-rc.2` (2026-12-23). This file lists limits of the
implementation and of the evidence. Absence from this list is not proof of
completeness. See [traceability.md](traceability.md) for requirement-level
status and [testing.md](testing.md) for executed vs unexecuted checks.

## rc.2 changes

* **AC-09 now passes on live evidence**: the separate OpenRouter benchmark is
  120/120 for A–D and F, with D utility 1.0 vs A 0.9896 (ratio 1.0105), spend
  $1.400420 of $5. **AC-10 remains blocked** because arm E (real local LLM)
  completed 0/120 tasks after its local-model availability probe timed out (a
  prior E attempt is preserved).
* **AC-05 improved by active egress**: ST-09 active is 107/107, but the host
  firewall is still not applied and remains a residual limitation.
* **AC-11/AC-12 remain open**: no public demo deployment, no 60-second video,
  no social artwork. rc.2 real-stack screenshots are not produced; the existing
  stills are rc.1 dev-mock artifacts.
* **AC-02/AC-03 evidence now exists** in `evidence/v1.0.0-rc.2/metrics/` (OCR
  and classification reports), and the live benchmark supersedes the rc.1
  AC-09 status. The latest generated acceptance matrix includes the live
  benchmark and active-egress evidence; it is regenerated after final suites,
  so use the **latest generated acceptance matrix**, not stale counts.
* **Retrieval targets are met on the text-statement benchmark** (1.0/1.0 for
  transactions and documents, both fastembed MiniLM and hashing, 0 cross-profile
  violations); scanned statements and receipts were not seeded.
* **Local LLM remains blocked by CPU performance**; the supported semantic
  embedding path is fastembed ONNX MiniLM, not Ollama. See
  [rag.md](rag.md#9-limitations-and-test-status).

## Scope and product

* **Single-user, externally read-only.** One authenticated local owner and one
  workspace; no payments, trading, custody, private keys, bank connectors,
  multi-tenancy, delegated access or household roles. Read-only means no
  external financial action; local records are mutable.
* **No regulated advice or tax/benefit modelling.** It does not calculate
  taxes, social benefits, fees or suitability; assumptions explicitly say taxes
  and fees are not modelled where relevant. Outputs are not legal, tax or
  investment advice.
* **No live banking/broker/wallet connectors.** Imports are manual
  PDF/scan/receipt/CSV. OFX, camt.053 and MT940 are not implemented (P2 in the
  specification). No local vision model is wired in for difficult pages.
* **Not a production or certified system.** No claim of GDPR certification,
  DORA/bank-grade compliance, anonymity, differential privacy, unlinkability,
  physical air-gap or formal security certification.

## Data and extraction

* Three statement templates (`nordbank_giro`, `atlas_current`,
  `atlas_credit`) plus receipt and generic CSV support; other formats require
  new parsers. CSV requires an explicit mapping JSON and balances for approval.
* OCR is Tesseract-based (text PDFs via PyMuPDF) and quality depends on scan
  quality/layout. OCR pages are slower and memory-hungry. Parser limits are
  in-process; there is no separate OS-level parser sandbox or local vision
  fallback. The rc.2 report covers all 23 scanned statements / 306 rows with 0
  failures (amount+currency, dates, counterparty/description 100%; reference and
  row-exact 98.37%; mean confidence 0.944; held-out P09/P10 monetary 158/158),
  but **receipts are not covered** by that OCR field-accuracy report.
* Category classification is deterministic merchant/pattern rules by default;
  the optional Ollama path is not exercised and unknown/low-confidence rows
  remain uncategorized. The rc.2 P09/P10 report scores n=1,933 rows with
  accuracy 1.0, macro-F1 1.0 and coverage 1.0 on synthetic held-out labels.
* The token vault, uploads and extracted text are local but not encrypted by
  the application. Token-vault encryption protects token maps only. Database,
  upload and backup encryption is an operator responsibility.
* Identifier matching depends on the masking salt; rotating it changes
  fingerprints/tokens and requires a re-mask/re-link/re-index plan. **Security
  hygiene:** `MASKING_SALT` was transiently visible in one tool output during
  the rc.2 cycle (not in evidence). Rotate it before any public release; the
  salt value is not reproduced here.

## Ledger and analytics

* Money is integer minor units for EUR/USD/GBP/CHF; other currencies are
  rejected. Quantity/price conventions are fixed by model.
* Double-entry postings are balanced per currency, but cross-currency
  conversion is performed for reporting; explicit FX conversion transactions
  and an active `fx_clearing` posting path are not implemented. This is a
  partial `FR-05`.
* Statements must reconcile exactly to commit; intentionally this blocks
  mismatches but can require manual correction. Receipts link to one existing
  transaction and never create a cash movement.
* Forecasts use seasonal-naive/trailing-median by default; ETS is optional and
  in the recorded benchmark was worse than baseline over the synthetic
  holdouts. Monte Carlo is optional, requires explicit seed/paths and is not a
  guarantee.
* Recurring/anomaly detection is heuristic (median/MAD and cadence classes);
  confirmed/suspected states require user review. Precision/recall/FPR reports
  are not part of the benchmark output. No advanced portfolio optimization,
  VaR/CVaR or stochastic solvency modelling.
* Retrieval defaults to lexical hashing embeddings; it does not understand
  synonyms. rc.2 adds a real local fastembed ONNX multilingual MiniLM path and
  evaluates transactions and documents independently: both fastembed and
  hashing reached Recall@10 1.0 / citation precision 1.0 with 0 cross-profile
  violations. This covers text statements/CSV only; the 5 scanned statements and
  14 receipts in P09/P10 were skipped. The rc.1 frozen mock report's
  transaction-only/`NOT_RUN` retrieval figures remain a separate, older result.
  Real local LLM and full-document-corpus retrieval remain unproven.

## Hybrid AI, privacy and egress

* Default provider is deterministic mock/replay. rc.2 ran a live six-intent
  OpenRouter smoke (6/6) and a live 120-task OpenRouter benchmark (A–D/F
  complete; AC-09 PASS). **Live DeepSeek direct was not run** in rc.2. Arm E
  (real local Ollama LLM) was attempted but its availability probe timed out;
  **AC-10 is blocked**.
  Mock results create a utility ceiling effect and are not evidence of live
  model quality. Cloud remains disabled by default.
* **OpenRouter ZDR caveat.** The gateway sends `zdr=true`,
  `data_collection=deny`, `allow_fallbacks=false`, `require_parameters=true` and
  restricts providers to the allowlist (`azure`), but request-level `zdr`
  follows the OpenRouter account/guardrail setting. The account must be set to
  **ZDR only** with Safety Retention excluded; the application cannot change
  that setting. The OpenRouter key is injected only into `privacy-gateway`.
  Live-provider account/terms review and key rotation before public release
  remain operator tasks.
* Only typed, allowlisted features are sent; no raw text, identifiers, exact
  money, embeddings or token maps. However, coarse bands can still leak
  information in combination or across repeated disclosures. Thresholds are
  provisional; the implemented allocation bands are not the specification's
  flat 10-percentage-point bands. High-risk thresholds have not been frozen
  from a dev-set inference test.
* No formal anonymity/differential-privacy guarantee; no proof of
  unlinkability against a determined attacker. Repeated identical DTOs reuse
  the disclosure record but can remain linkable to the provider.
* Provider request captures are stored locally for 24 h with redacted
  headers and mode `0600`, but are **not application-encrypted**. Audit/log/
  backup retention (90/30/30 days) is a target, not an automated job.
* The compiler is in the API process. The gateway is a separate service and DB,
  but both PostgreSQL databases share one instance and user in Compose.
* No in-product workspace deletion/export or retention purge; no automated
  encrypted backups or tested restore. Source records remain until manual
  action, and backups may retain copies.
* **Egress containment depends on infrastructure.** Internal Docker networks
  and the allowlist proxy exist. The rc.2 active ST-09 run passed 107/107 checks
  (17 read-only + 90 active), including direct DNS/HTTPS/IP/IPv6 denial, proxy
  CONNECT deny, source restriction, redirect follow-up denial and an isolated
  nftables namespace test (8/8). **The host nftables firewall is not applied** on
  the shared host. Source restriction uses Docker reverse-DNS labels; the
  gateway and API share one destination allowlist; Docker DNS/host channels
  remain outside container-level controls. DNS rebinding/poisoning, a
  compromised proxy, or a container incorrectly attached to a non-internal
  network are not eliminated. T09 remains Medium residual.
* `port-relay` publishes API, masking, gateway (all localhost), n8n and Qdrant
  on 127.0.0.1; this is broader than the specification's "UI is the sole local
  ingress". n8n basic auth is disabled by default. Do not expose these ports
  beyond localhost without a reviewed reverse proxy/TLS and hardening.
* `n8n` and `qdrant` images use pinned tags (`n8nio/n8n:3.7.4`,
  `qdrant/qdrant:v1.21.0`) but no digest pinning; no full SBOM/SCA/image scan
  exists. Optionally required local models and provider
  terms must be reviewed. PyMuPDF is AGPL-3.0/commercial — an unresolved
  licensing risk for Apache-2.0 image distribution.
* Live-provider metadata (provider account/IP/timing) remains visible to the
  provider.

## Persistence, concurrency and operations

* SQLite is the local default outside Compose; PostgreSQL is used in Compose,
  but cross-database parity and migrations are not proven. Schema creation uses
  SQLAlchemy `create_all`; there is no Alembic migration history, so upgrading
  an existing database volume is not guaranteed. Restore/rollback needs care.
* The ingestion worker and RAG outbox worker run in the API process; a
  standalone `services/ingestion/main.py` exists but is not a Compose service.
  Jobs/outbox events left in `processing` after a crash are not reclaimed
  automatically; an operator must investigate/reset. One API process makes
  in-process rate limits/circuit breakers non-distributed.
* Single-user API uses in-memory rate limiting; secrets/default credentials
  must be rotated by the operator. No TLS or remote-access design is included;
  `PVC_FO_COOKIE_SECURE` must be enabled only behind TLS.
* Backup/restore, workspace deletion, retention purge, key rotation and
  end-to-end index rebuild are documented/partly scripted but **not tested**
  in this snapshot's evidence. Backups are not automated; the masking salt and
  token-vault key have invasive rotation semantics.
* The Qdrant integration tests are skipped without a reachable local Qdrant.
  The rc.2 retrieval evaluation executed both transaction and document
  questions on text statements; older rc.1 records marked document retrieval
  `NOT_RUN` remain in the history. Scanned/receipt documents were not seeded.
* Captures, n8n execution metadata, and audit/decision rows persist until
  TTL/manual action; audit events are retained beyond the nominal 90-day target
  and audit/log/backup retention targets are not enforced. The audit chain is
  tamper-evident, not immutable against a host administrator or a rewritten
  database/head/checkpoint.
* Host OS/admin, Docker daemon, disk encryption and NTP/DNS are trusted.
  Container isolation is not host security.

## UI, demo and deliverables

* The React UI has seven screens plus login and uses only local assets. The
  rc.1 Playwright run passed 10/10 against the local Compose stack, but there is
  no public-demo browser acceptance (AC-11) and no rc.2 real-stack capture.
  Screenshots in `docs/screenshots/` are rc.1 dev-mock stills, include fixture
  benchmark/control values, and are not evidence. Keyboard/responsive/mobile
  acceptance beyond that local run is unverified.
* The synthetic demo has an isolated Compose project and demo-mode guards, but
  no public deployment (AC-11) or browser acceptance. On a fresh seed there is
  no preloaded allowed/blocked hybrid decision or benchmark evidence to inspect
  (demo mode forbids new hybrid runs), no per-session reset, and the demo login
  uses local owner credentials. Public visitors do not get isolated accounts.
  Demo guards also do not cover every local write route (review/retry,
  transaction metadata, goals).
* Video (AC-12) is not produced; the repository URL is not verified. Social
  preview artwork is not produced and awaits owner approval. The proposed
  GitHub URL should not be published until it exists.
* Benchmark and security lab are implemented. The rc.2 live benchmark is
  separate evidence (A–D/F complete; E blocked); the frozen mock/replay report
  remains the deterministic FR-19 baseline. The pytest suites under
  `tests/benchmark/` and `tests/security/` are thin wrappers/fast checks, and
  the full benchmark is driven by scripts. Exact large-run results depend on
  the generated artifacts under `benchmarks/results/`. ST-09 passed the active
  suite (107 checks); the host firewall remains unapplied.
* CI runs lint/unit/frontend/static/Qdrant integration and a nightly
  integration/security pytest job; it does not run browser E2E, benchmark
  regression, live/local model tests, the host-firewall egress matrix,
  image/SCA/SBOM scans, coverage thresholds, backups or demo deployment.
* Performance targets (NFR-02), coverage target (NFR-03 ≥85% branch for ledger/
  compiler/gateway), and the evidence policy's full rc.2 release-gate manifest
  were not measured/recorded. rc.1 evidence remains valid where not superseded;
  rc.2 suite bundles/aggregate are being finalized, and no strict rc.2
  `verify-release` aggregate is evidenced yet.
* Optional dependencies (Presidio, fastembed, statsmodels) are not all
  installed in the default environment; the rc.2 retrieval evaluation used the
  optional fastembed extra, but it is not a default dependency. Model
  weights/terms are not vendored.

## Residual risk statement

The strongest residual risks at this snapshot are unauthorized local access or
host compromise, a partly verified egress boundary (T09; active probes pass but
the host firewall is not applied), the incomplete real-local-LLM arm (AC-10
blocked), inference from repeated coarse disclosures, sensitive data in
unencrypted local storage/backups/logs, and supply-chain/licence exposure. The
system is a demonstrator of controls with synthetic data, not a guarantee of
privacy or security. See [threat-model.md](threat-model.md).
