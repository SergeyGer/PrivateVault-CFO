# Known limitations

Snapshot: `v1.0.0-rc.3` (2026-12-24). This file lists limits of the
implementation and of the evidence. Absence from this list is not proof of
completeness. See [traceability.md](traceability.md) for requirement-level
status and [testing.md](testing.md) for executed vs unexecuted checks.

## rc.3 changes

* **Acceptance evidence expanded (PV-1201):** executed ingestion, decision-trace
  and fault-injection acceptance now exists. The **latest generated acceptance
  matrix** at the time of writing shows **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT
  RUN** (including AC-12). Use the generated file rather than stale counts.
  Full ingestion acceptance covers 859/859 frozen statements/CSV
  equivalents (23/23 scans via OCR), 8,636/8,636 ledger transactions and zero
  duplicate postings; decision trace covers 60 decisions (30 valid, all traced)
  with 43 invalid proposals and 0 accepted; fault injection covers 10/10 cases
  and 126/126 policy-relaxation checks.
* **AC-09 passes on three live repeats:** all three A–D/F repeats complete, D
  utility 1.0 vs A 0.9896/0.9917/0.9896 (ratios 1.010527/1.008403/1.010527,
  mean 1.009819), documented spend $4.15282928 of $5.00. The latest generated
  matrix records **AC-10 PASS** on the independent frozen risk gate (PV-1203:
  16/16 held-out high-risk denied, 17/17 ordinary allowed). That assessment is
  explicitly independent of the Arm E performance run. Arm E has repeat 1
  complete (120/120 tasks; mean utility 0.8938, 95% CI 0.8729–0.9146) but only
  1/3 repeats; the 7B dev pilot did not complete. No three-repeat or 7B utility
  claim is made.
* **AC-05 evidence improved, host firewall still not applied:** ST-09 active is
  107/107, redirect lab 16/16, firewall netns 8/8, but the host firewall table is
  still absent.
* **OpenRouter account/ZDR is not compliant:** request-level config passes but
  `OPENROUTER_MANAGEMENT_KEY` is absent, `data_policy.zdr_required` is false and
  `free_model_training_disabled=false`; owner actions are required. Do not claim
  ZDR-only.
* **AC-11 passes; AC-12 video produced:** local acceptance and 22 rc.3 screenshots
  passed, and public desktop/mobile acceptance passed through an **ephemeral
  Cloudflare quick tunnel** (15/15 checks, 22 public screenshots, 14 curl
  checks). The tunnel is not a durable deployment, all visitors share one
  synthetic workspace, and there is no per-session reset. The 60-second video
  (AC-12) is produced and verified: 60.000 s, 1920 × 1080, H.264/AAC, English
  voiceover + SRT/VTT, the verified repository URL in the final 5 s, and a public
  review page with a mobile playback check; the review link is another ephemeral
  Quick Tunnel and there is no durable video-platform upload. The generated
  acceptance matrix records AC-12 as PASS. Social-preview artwork is produced under
  `docs/social-preview/` with manifest/checksums under
  `evidence/v1.0.0-rc.3/social-preview/`; owner approval and GitHub upload are
  pending.
* **Retrieval coverage improved, quality lower than rc.2:** extended v2 seeds
  all 203 documents/448 chunks including 5 scans and 14 receipts, but best
  citation precision is 0.84 and all providers give 0/9 abstention and 9/9 false
  citations on unanswerable questions. See [retrieval-extended.md](retrieval-extended.md).
* **Reasoning benchmark:** 40 frozen tasks/config exist, no results; treat as
  NOT RUN and separate from release gates. The Arm E 7B 12-task dev pilot did
  not complete. See [rag.md](rag.md#9-limitations-and-test-status).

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
  fingerprints/tokens and requires a re-mask/re-link/re-index plan. **rc.3
  hygiene:** the production `MASKING_SALT` was rotated (fingerprints
  `033db5b2b7c5d3d8` -> `50205bab5ed7b0dd`, mode-0600 ignored backup retained).
  The old salt remains a residual in that backup; do not reuse or publish it.
  Additional salt-bound local data outside the migrated default workspace must
  be re-masked/re-linked separately. The salt value is not reproduced here.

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
  synonyms. rc.2 text-only evaluation reached Recall@10 1.0 / citation precision
  1.0 for fastembed MiniLM and hashing on 120 transactions and 120 documents.
  **rc.3 extended v2** adds 60 hard queries and seeds all 203 documents/448
  chunks, including the 5 scans and 14 receipts, with 0 skipped; quality drops
  substantially (best bge-m3 transaction/document Recall@10 0.9883/0.9942,
  expected recall 0.9766/0.9912, citation precision **0.8407/0.8417**). All
  providers abstained on 0/9 unanswerable questions and falsely cited 9/9. The
  base 120 questions remain 1.0/1.0/1.0. See
  [retrieval-extended.md](retrieval-extended.md). Real local LLM full-run
  retrieval remains unproven; the 7B dev pilot did not complete.

## Hybrid AI, privacy and egress

* Default provider is deterministic mock/replay. rc.3 completed three live
  A–D/F repeats (AC-09 PASS in all three; see
  [benchmark-live-repeats.md](benchmark-live-repeats.md)); the rc.2 six-intent
  smoke and canonical benchmark are historical. **Live DeepSeek direct was not
  run.** Arm E has a completed 12-task dev pilot (selected
  `qwen2.5:3b-instruct-q4_K_M`, utility 0.9167, validity 0.667, p50 73.0 s); the
  full 120-task run is incomplete (1/3 repeats at this snapshot) and the 7B dev
  pilot did not complete; the latest matrix records AC-10 PASS on the independent
  risk gate, not on Arm E. Mock results create a utility ceiling effect and are
  not evidence of live model quality. Cloud remains disabled by default.
* **OpenRouter ZDR caveat — currently FAIL / BLOCKED (rc.3).** The gateway
  sends `zdr=true`, `data_collection=deny`, `allow_fallbacks=false`,
  `require_parameters=true` and restricts providers to the allowlist (`azure`),
  but request-level `zdr` follows the OpenRouter account/guardrail setting. The
  application-side rc.3 check passes, but the account is **not compliant**: the
  management key is absent, and the non-management key info reports
  `data_policy.zdr_required=false` for anthropic, google, openai, xai and other,
  with `free_model_training_disabled=false`. Guardrail assignment, Safety
  Retention fields, credits and the management allowlist could not be verified
  (BLOCKED), and prompt logging is not exposed by the API (owner attestation
  required). Owner actions: add `OPENROUTER_MANAGEMENT_KEY` to `.env`, enable
  ZDR for all account groups, set `allow_safety_retention_google=false` and
  `allow_safety_retention_other=false` on the assigned guardrail, confirm the
  allowlist is exactly `openai/gpt-4.1-mini, openai/gpt-4.1-nano` with provider
  `azure`, disable training for prompt data, and attest that prompt
  logging/observability is disabled. Until then no OpenRouter ZDR-only claim can
  be made. The OpenRouter key is injected only into `privacy-gateway`;
  live-provider account/terms review and key rotation before public release
  remain operator tasks.
* Only typed, allowlisted features are sent; no raw text, identifiers, exact
  money, embeddings or token maps. However, coarse bands can still leak
  information in combination or across repeated disclosures. The implemented
  allocation bands are not the specification's flat 10-percentage-point bands.
  rc.3 froze high-risk thresholds on a DEV split (`pv-risk-v1`, config SHA-256
  `ce397c05…`, frozen 2026-12-24T12:46:10Z) and denied 16/16 held-out high-risk
  combinations while allowing 17/17 ordinary requests with 0 false denials; the
  held-out suite is small and synthetic (N=16). This is a calibrated policy
  heuristic, not an anonymity/DP proof, and it does not replace the incomplete
  Arm E performance evidence.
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
* **Masking-salt rotation (rc.3).** The production `MASKING_SALT` was rotated
  (fingerprints `033db5b2b7c5d3d8` -> `50205bab5ed7b0dd`; old salt backup kept
  mode 0600 under ignored `data/backups/env/`). Workspace `default` was
  remasked and reindexed: 101 documents, 210 chunks, 1,165 Qdrant points
  verified, audit chain valid 403 -> 405 events, and all 4 salt-bound account
  identifier hashes updated (0 unresolved). Residual: the old salt remains in
  that ignored backup and old local token-vault entries are not rewritten;
  Compose `restart` alone did not reload the new env, so the target services
  had to be recreated with `up -d --no-build`. Only the default workspace was
  migrated; the running public demo stack (`pvcfo-demo-*`) uses its own salt
  and was not touched. It must be reseeded separately if its own salt is ever
  rotated.
* **Secret scan (rc.3).** `scripts/scan_secrets.py` scanned git history
  (`gitleaks` 8.24.2 plus custom rules), the tracked/untracked tree, logs,
  evidence and tests: no real or suspected secrets remain in tracked files or
  history. One active `N8N_OWNER_PASSWORD` was found in the ignored rc.2
  `security/logs/stdout.log`; it was redacted in place, was not in git history,
  and the owner should rotate it. `.env` and `.git-token` are ignored,
  untracked and absent from history; `.git-token` content is never read. The
  scanner cannot prove absence of arbitrary future secrets outside its rules.
* **Standalone account numbers (rc.3).** The detector now covers 8–9 digit
  account-number canaries and the frozen corpus recall is 45/45 bare and
  labelled, with 0/21 non-PII false positives in the new adversarial fixtures.
  Bare numeric identifiers remain ambiguous; the design intentionally
  over-masks some ambiguous values to avoid unmasked account canaries.
* **Egress containment depends on infrastructure.** Internal Docker networks
  and the allowlist proxy exist. The rc.3 active ST-09 run passed 107/107 checks
  (17 read-only + 90 active), including direct DNS/HTTPS/IP/IPv6 denial, proxy
  CONNECT deny, source restriction and allowed gateway/ECB paths; the isolated
  redirect lab passed 16/16 and the isolated nftables namespace test 8/8.
  `deployment_config.json` records the release compose env/network allowlists.
  **The host nftables firewall is not applied** on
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
  The rc.3 extended evaluation seeded text statements, scans and receipts
  (203 docs/448 chunks) but still uses synthetic data and a single frozen query
  set; precision is below 0.90 and unanswerable questions are a known weakness.
* Captures, n8n execution metadata, and audit/decision rows persist until
  TTL/manual action; audit events are retained beyond the nominal 90-day target
  and audit/log/backup retention targets are not enforced. The audit chain is
  tamper-evident, not immutable against a host administrator or a rewritten
  database/head/checkpoint.
* Host OS/admin, Docker daemon, disk encryption and NTP/DNS are trusted.
  Container isolation is not host security.

## UI, demo and deliverables

* The React UI has seven screens plus login and uses only local assets. rc.3
  added a real isolated-demo screenshot set (22 PNGs), a local desktop/mobile
  acceptance run and a public quick-tunnel acceptance run (15/15 checks, 22
  public screenshots, 14 curl checks); **AC-11 passes**. The older rc.1 dev-mock
  stills remain labelled as non-evidence. Keyboard/responsive/mobile acceptance
  beyond those runs is unverified.
* The synthetic demo has an isolated Compose project and demo-mode guards; the
  dedicated public synthetic-demo login is documented in [demo.md](demo.md).
  All visitors share one synthetic workspace; there is no per-session reset, and
  demo guards do not cover every local write route (review/retry, transaction
  metadata, goals). The public URL is an ephemeral quick tunnel, not a durable
  deployment. On a fresh seed, preloaded allowed/blocked decisions come from the
  demo seed/replay evidence; new hybrid runs remain forbidden.
* Video (AC-12) is produced and verified: 60.000 s, 1920 × 1080,
  H.264/AAC, English voiceover and SRT/WebVTT captions, synthetic/mock labels,
  and the repository URL in the final 5 s. The benchmark/negative-controls shots
  are real-UI stills; the public review page is an ephemeral Quick Tunnel and no
  durable video-platform upload has been performed. The video was recorded from
  the isolated demo image that reports package `1.0.0rc2` while source metadata
  is `1.0.0rc3`; the generated acceptance matrix records AC-12 as PASS.
  Evidence and manifest are
  under `evidence/v1.0.0-rc.3/video/`; open the public review page through
  `docs/video/index.html` or the recorded URL. Social-preview artwork is
  produced under `docs/social-preview/` with manifest/checksums under
  `evidence/v1.0.0-rc.3/social-preview/`; owner approval and GitHub upload are
  pending. The public GitHub repository is
  <https://github.com/SergeyGer/PrivateVault-CFO>; the rc.3 tree push is pending.
* Benchmark and security lab are implemented. rc.3 has three live A–D/F
  repeats (AC-09 PASS) and a partial Arm E full run (1/3 repeats); the frozen
  mock/replay report remains the deterministic FR-19 baseline. The pytest suites
  under `tests/benchmark/` and `tests/security/` are thin wrappers/fast checks,
  and the full benchmark is driven by scripts. ST-09 passed the active suite
  (107 checks); the host firewall remains unapplied.
* CI runs lint/unit/frontend/static/Qdrant integration and a nightly
  integration/security pytest job; it does not run browser E2E, benchmark
  regression, live/local model tests, the host-firewall egress matrix,
  image/SCA/SBOM scans, coverage thresholds, backups or demo deployment.
* Performance targets (NFR-02), coverage target (NFR-03 ≥85% branch for ledger/
  compiler/gateway), and a strict rc.3 `verify-release` aggregate were not
  measured/recorded. rc.1/rc.2 evidence remains valid where not superseded; the
  latest generated acceptance matrix is the current AC assessment, and no
  `v1.0.0` authorization exists. The main API container was rebuilt to
  `1.0.0rc3` at this snapshot; the isolated public demo image used for
  screenshots/video carries the `1.0.0rc2` package label from the same worktree
  and should be rebuilt before a durable deployment.
* Optional dependencies (Presidio, fastembed, statsmodels) are not all
  installed in the default environment; the rc.2 retrieval evaluation used the
  optional fastembed extra, but it is not a default dependency. Model
  weights/terms are not vendored.

## Residual risk statement

The strongest residual risks at this snapshot are unauthorized local access or
host compromise, a partly verified egress boundary (T09; active probes pass but
the host firewall is not applied), the incomplete real-local-LLM arm, the
unverified OpenRouter account/guardrail (ZDR requirement not
compliant), inference from repeated coarse disclosures despite the frozen risk
gate, sensitive data in unencrypted local storage/backups/logs, restricted
retrieval precision on hard/unanswerable queries, and supply-chain/licence
exposure. The 60-second video is produced and verified on a temporary review
link, but a durable video host and a durable public deployment remain open, and
no `v1.0.0` release is authorized. The system is a demonstrator of controls with synthetic
data, not a guarantee of privacy or security. See
[threat-model.md](threat-model.md).
