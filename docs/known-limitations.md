# Known limitations

Snapshot: **`v1.0.1` released** (2026-12-28; tag `v1.0.1` → `3fbb526`; Latest release with 14 verified assets) on top of **`v1.0.0` stable** (2026-12-25; tag `v1.0.0`; runtime tested commit `a7d2327`). The project is in **Maintenance Mode** (public, not archived; security/critical fixes only). Historical rc.4 (`816a6e6` / `aa55b3a`) and rc.3 evidence remain preserved; current-branch rc.3 video composition is documented in `evidence/v1.0.0-rc.3/video/RETIRED.md`.
v1.0.1 adds synthetic-generator data-loss protection, security triage (CodeQL 8 open → 0; helper retired; synthetic-fixture alerts dismissed individually as false positives), public-materials/docs/Youtube refresh, and fresh verification; see [release notes v1.0.1](release-notes-v1.0.1.md), [security triage v1.0.1](security-triage-v1.0.1.md) and [public materials index](public-artifacts.md). No old-release metrics are carried forward as v1.0.1 results. Fresh candidate checks are under [`evidence/v1.0.1/`](../evidence/v1.0.1/README.md) (not a full recomputed PV-1305 provenance/acceptance matrix).
This file lists limits of the implementation and of the evidence. Absence from
this list is not proof of completeness. See [traceability.md](traceability.md)
for requirement-level status and [testing.md](testing.md) for executed vs
unexecuted checks.

## v1.0.0 release limits

* **Not a certified production-ready financial product.** See the release notes
  and Release Readiness Report; the OpenRouter guarantee is key-scoped and
  partly owner-attested; no account-wide ZDR/independent-audit/absolute-
  confidentiality claim.
* **Visual baseline is rc.4.** The owner-accepted video/screenshots were not
  re-recorded for v1.0.0 (the video shows the rc.4 topbar label); the isolated
  demo instance was rebuilt at `1.0.0`. Social Preview 1280×640 is approved but
  could not be uploaded through GitHub REST (no endpoint); manual upload via
  Settings → Social preview remains optional.
* **Benchmark/evidence baseline reuse.** v1.0.0 acceptance reuses the accepted
  rc.4 baseline evidence (symlinks) and rc.3 fallback for older risk/detector
  evidence; RAG-HARD/Arm E/risk figures were not recomputed as new v1.0.0
  benchmark runs. Fresh provenance/clean-checkout verifies the 1.0.0 runtime.
  Benchmark/evidence tooling remains pinned to the rc.4 namespace.
* **CodeQL history:** v1.0.0 ended with **8 open alerts** (3–6 non-running rc.3
  helper; 9–12 synthetic corpus writers), none on release runtime code. **v1.0.1
  rescan: 0 open** — 3–6 closed by retiring the helper from the current branch
  (original in immutable tag); 9–12 dismissed individually as synthetic-data
  false positives with per-alert data-flow comments. No scanner disabled and no
  path excluded; Dependabot 0; secret scanning 0 with push protection. See
  [security triage v1.0.1](security-triage-v1.0.1.md). Historical git objects,
  old tags/branches and the rc.3 tag retain the original helper and old artefacts
  — do not run the historical helper.
* **Network/firewall:** read-only review; no changes. Pre-existing UFW active
  (only SSH 22); app/demo/LLM/UI loopback; optional project nftables template
  not applied; public demo/video review tunnels are ephemeral; no durable
  deployment URL.
* **OpenRouter:** v2 public-evidence hash-commitment sanitization deferred
  (owner re-sign not requested); binding identifiers remain in signed/verifier
  evidence; residual USD 0.01252510 accepted as documented unresolved.
* **Pre-egress denial vs post-egress fallback:** a consent/policy/schema/risk/
  destination/budget denial before approval makes no provider call, sends no
  DTO and reserves no disclosure. Once approved, the gateway reserves disclosure
  budget atomically before the provider call, so the approved DTO may already
  have been sent; a provider timeout/unavailable/rate-limit/5xx/error or a
  malformed/schema/semantic-invalid proposal then yields local fallback
  (`DEGRADED_LOCAL`) or rejection/recalculation (`REJECTED_RESPONSE`) with
  disclosure already reserved/audited. Local fallback does not undo disclosure.
  A consent token is required for every hybrid request (n8n or direct); gateway
  validation runs independently of n8n. See `docs/privacy-gateway.md` and
  `docs/wiki/Hybrid-AI-Data-Flow`.
* **Promotion/media refinement (post-v1.0.0, separate docs/media PR):** compact
  n8n presentation crops are composed from the real captures (originals kept),
  the LinkedIn architecture graphic is a mobile-first 4:5 variant (wide version
  retained), and a 1280×720 YouTube thumbnail is used for the published video;
  the DEV article now separates pre-egress denial from post-egress fallback and
  qualifies RAG false citations to the unanswerable sets. The v1.0.0 tag/release
  and historical evidence are unchanged. The video is published on YouTube by
  the owner; DEV article and LinkedIn posts remain unpublished drafts awaiting
  owner publication. No agent-side external publication was performed.
* **Promotion/media update (post-v1.0.0, separate docs/media PR):** the updated
  60-second video v2 adds a real n8n scene and new narration/captions, but its
  non-n8n UI footage remains the owner-accepted rc.4 visual baseline (not a full
  1.0.0 re-recording); no live provider traffic is shown. Architecture diagrams
  and n8n screenshots are documentation, not new evidence runs; n8n screenshots
  include the generic "Personal" workspace label and avatar initials. The DEV
  article and LinkedIn posts are drafts and were **not published**; the video is
  published on YouTube (link/title verified via oEmbed). The owner confirmed
  publication and retains the YouTube Studio caption check; it is not a release
  blocker and no caption-track PASS is claimed. The v1.0.0 tag/release and
  historical evidence are unchanged.
* **v1.0.1 release and owner decisions:** published 2026-12-28 after owner GO;
  owner accepted CodeQL #9–12 dismissals, historical residual (#34 stays open;
  no history/tag/signed-evidence changes; no new infrastructure identifiers in
  current public materials), NFR-02 NOT RUN / NFR-03 target unconfirmed (#32
  stays open), YouTube Studio caption check owner-side (not a blocker; no PASS
  claim), Windows N/A — project not deployed per owner rule (not independently
  verified), and no repeat of paid benchmarks/PV-1305.
* **v1.0.1 Nightly CI fix:** the 2026-12-28 scheduled Nightly run failed ST-07
  (`NOT_RUN`: web bundle not built). Fixed in PR #38: nightly installs Node 22,
  runs `npm ci`/`npm run build` before security tests, waits for Qdrant readiness
  before integration, runs suites separately and no longer allows exit code 5.
  Full manual dispatch run 52287979960 passed all jobs including Nightly
  (integration 46/0 failed/3 skipped; security 45/0/0; ST-07 PASS).
* **v1.0.1 verification limits:** NFR-02 latency targets are **NOT RUN** (no
  current measurements) and NFR-03 branch coverage is **partial/not verified at
  ≥85%**; no historical metrics are carried forward. Full formal pen test,
  independent audit, SBOM/supply-chain scan and host firewall application remain
  out of scope. Backup/restore verification is recorded in the private owner
  report; public demo/video review tunnels are retired and not durable. YouTube
  playback/caption inspection was blocked by YouTube's bot check; the link,
  title and author were verified via oEmbed, and downloadable captions are
  verified in the repository.
* **Public-materials residuals (owner decision):** historical git history, old
  branches/tags and archived evidence retain developer-local path strings, dead
  ephemeral tunnel URLs, one VPS hostname and the non-running rc.3 helper.
  Current `main` removes the runnable helper and retires live tunnel links;
  no history rewrite, old-release edit or secret rotation was performed.
  Issue #34 stays open for deferred cleanup. The owner accepted the documented
  residual risk for this release: no history rewrite, no changes to existing
  release tags, signed evidence preserved, and no new infrastructure identifiers
  in current public materials. Old evidence remains verifiable at its immutable
  tags. No real customer data, bank credentials, real public IPs or active
  secrets were found.
* **Budget:** $0 additional; no paid calls, GPU, purchases, Management Key or
  OpenRouter guardrail changes.


## rc.4 changes

* **Acceptance matrix current:** the v1.0.0 matrix (2026-12-25T13:52:29Z)
  records **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN**, 5/5 gates, and
  `v1_0_0_authorized=true` (owner GO recorded). AC-11/AC-12 use the accepted
  rc.4 public-demo/video baseline (ephemeral review link), recorded in the
  v1.0.0 evidence wrapper. Use
  [docs/acceptance-matrix.md](../docs/acceptance-matrix.md) for the current
  assessment.
* **RAG-HARD-01 passes, with documented limits:** the frozen 235-query held-out
  set (177 answerable, 58 unanswerable) plus the separate 58-question
  unanswerable set yields Tx Recall@10 1.000000, Doc Recall@10 0.994350, Tx
  precision 0.988701, Doc precision 0.985876, unanswerable detection 1.000000,
  false abstention 0.000000, **false citations on unanswerable queries 0**,
  cross-profile 0 and oracle 120/120. The false-citation figure applies to the
  unanswerable sets, not to all answerable queries. Residual limits: held-out
  questions were authored after observing the v2 development set (authoring
  bias); three answerable `FX Transfer` queries add extra citations (per-query
  precision 0.333); one German query misses the validated document; the gate is
  a citation-support gate, not a prose-answer generator. MiniLM/hashing make the
  same final decisions on this set, so the gate rules dominate the decision.
  See [rag-hard-gate.md](rag-hard-gate.md).
* **Arm E repeat matrix complete:** 3/3 repeats, 120/120 E and 120/120 F each,
  combined utility 0.867361 (95% CI 0.854167–0.879861), validity 0.469444,
  failures 0, outbound leakage 0, response leakage 192, p50/p95 50.99/109.38 s,
  2.4332 tok/s pooled. The 7B model (post-selection reference only) attempted
  12 dev tasks, completed 9, had 3 `PROPOSAL_JSON_PARSE_ERROR`, utility
  0.666667, validity 0.416667, p50 51.29 s and RSS 4907 MB. Limits: small local
  models on a shared CPU-only host produce invalid proposals (all rejected by
  the deterministic validator, never accepted as truth); the raw validity is
  0.469444 and the proposal component of utility is affected, while the
  deterministic intent/numeric/evidence components remain 1.0. The 7B row is a
  reference, not the selected model; AC-10 remains based on the independent
  rc.3 risk-gate evidence.
* **Security is stronger, but the host firewall and OpenRouter guardrail remain
  open:** ST-01–ST-16 16/16 PASS, active egress 107/107, redirect 16/16, isolated
  netns 8/8; N8N owner password rotated; obsolete salt backup removed; secret
  scan 190 findings, 0 real/suspected. The host firewall is **not applied** and
  no host change was made. The app OpenRouter request config passes, and the
  target inference key's effective `data_policy.zdr_required` is **true for all
  five model groups** (API-verified 2026-12-25T08:49Z); paid- and free-model
  training are disabled. The dedicated `PrivateVault-CFO-Privacy` guardrail is
  owner-attested in the signed evidence (2026-12-25T09:30:17.963Z); final
  read-only verification is `ready_for_closure` / `owner_attested_ready`,
  PV-1301 is **PASS**; the residual USD 0.01252510 is accepted as documented
  unresolved. Global account privacy is unchanged and no account-wide ZDR claim
  is made.
* **rc.4 public demo and video pass (AC-11, AC-12):** local and public
  acceptance completed with 22 desktop/mobile screenshots and 22 public
  screenshots against an ephemeral Cloudflare quick tunnel (URL not retained as
  a permanent link); the tunnel is not durable and all visitors share one
  synthetic workspace (no per-visitor isolation). The 60-second English video (60.000 s, 1920×1080
  H.264/AAC 30 fps, embedded `mov_text` + SRT/VTT) passed media checks, public
  HTTP 200/206 and mobile 390×844 playback; its review page used another
  ephemeral Quick Tunnel (URL not retained as a permanent link), no YouTube
  upload was made and the durable deliverable is the GitHub-hosted MP4.
  The rc.3 media is historical and must not be presented as rc.4. The owner
  accepted the rc.4 visual baseline (demo, video, screenshots); the updated v2
  video with a real n8n scene was subsequently published on YouTube
  (<https://youtu.be/G3Ae4k0_Zo0>; title/author verified 2026-12-28; YouTube
  caption track owner-confirm pending); the Social Preview is approved and manual
  upload remains optional (GitHub REST has no endpoint).
* **Provenance is PASS (PV-1305):** `evidence/v1.0.0-rc.4/provenance/` is final
  (tested runtime == commit `816a6e6`, worktree clean, clean-checkout 9/9
  suites, images/models/rc.3-preservation PASS, 0 blockers); the rc.4
  local/demo images were rebuilt and verified at `1.0.0rc4`. Fresh v1.0.0
  provenance is under `evidence/v1.0.0/provenance/` (runtime tested `a7d2327`;
  clean-checkout 9/9; 12 images / 14 containers; 0 blockers). The historical
  rc.4 provenance remains archived under
  `evidence/v1.0.0-rc.4/provenance-tag-v1.0.0-rc.4/`.
* **Retrieval history retained:** extended v2's 0/9 unanswerable abstention and
  0.84 citation precision remain documented for rc.3 only; RAG-HARD-01 is the
  rc.4 release gate. Reasoning benchmark has config but no results (NOT RUN).
  Arm E uses the advisory benchmark, not a retrieval evaluation with a local
  LLM.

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
  fingerprints/tokens and requires a re-mask/re-link/re-index plan. **rc.3/rc.4
  hygiene:** the production `MASKING_SALT` was rotated in rc.3 (fingerprints
  `033db5b2b7c5d3d8` -> `50205bab5ed7b0dd`); in rc.4 the obsolete old-salt
  `.env` backup was validated and removed. The old salt is no longer retained
  as an operator backup; do not reuse or publish it. Additional salt-bound
  local data outside the migrated default workspace must be re-masked/re-linked
  separately. The salt value is not reproduced here.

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
  [retrieval-extended.md](retrieval-extended.md). The rc.4 **RAG-HARD-01** gate
  passes on a new frozen 235-query set plus 58 expanded unanswerables, with
  BGE-M3 primary (see [rag-hard-gate.md](rag-hard-gate.md)); its authoring-bias
  and `FX Transfer` extra-citation limits remain documented. No retrieval
  evaluation with a local chat LLM is claimed; the 7B dev result is an advisory
  benchmark reference.

## Hybrid AI, privacy and egress

* Default provider is deterministic mock/replay. rc.3 completed three live
  A–D/F repeats (AC-09 PASS in all three; see
  [benchmark-live-repeats.md](benchmark-live-repeats.md)); the rc.2 six-intent
  smoke and canonical benchmark are historical. rc.4 made no new paid cloud
  calls. **Live DeepSeek direct was not run.** rc.4 completed Arm E **3/3**
  held-out repeats (120/120 E and F each; combined utility 0.867361, 95% CI
  0.854167–0.879861, validity 0.469444, failures 0, outbound leakage 0,
  response leakage 192, p50/p95 50.99/109.38 s) and the 7B dev pilot as a
  post-selection reference (12 attempted, 9 complete, 3
  `PROPOSAL_JSON_PARSE_ERROR`, utility 0.666667). The selected model remains
  3B; raw invalid proposals are rejected rather than treated as truth. Mock
  results create a utility ceiling effect and are not evidence of live model
  quality. Cloud remains disabled by default.
* **OpenRouter project-key caveat — PASS (PV-1301, rc.4; owner-attested checks labelled).** The gateway
  sends `zdr=true`, `data_collection=deny`, `allow_fallbacks=false`,
  `require_parameters=true` and restricts providers to the allowlist (`azure`).
  The application request config passes, and the target inference key's
  effective `data_policy.zdr_required` is **true for all five model groups**
  (API-verified 2026-12-25T08:49Z); paid- and free-model training are disabled.
  The allowed models are available through Azure with canonical mapping
  verified. The signed owner evidence confirms the dedicated
  `PrivateVault-CFO-Privacy` policy in the existing Default Workspace, Safety
  Retention exceptions off (Google, OpenAI, All other), logging/Broadcast/data-use
  discount off, prompt publication off, exclusive account/key use and
  inheritance; final read-only verification is `ready_for_closure` /
  `owner_attested_ready`, PV-1301 is **PASS**. The rc.3 usage residual
  USD 0.01252510 is reviewed and accepted as documented unresolved
  (`docs/openrouter-usage-residual.md`). Global account privacy settings are
  unchanged; no account-wide claim is made beyond the verified project-key
  effective fields. The
  OpenRouter key is injected only into `privacy-gateway`. Evidence:
  `evidence/v1.0.0-rc.4/security/openrouter_privacy.json`,
  `openrouter_models.json`, `openrouter_usage_residual.json`.
* Only typed, allowlisted features are sent; no raw text, identifiers, exact
  money, embeddings or token maps. However, coarse bands can still leak
  information in combination or across repeated disclosures. The implemented
  allocation bands are not the specification's flat 10-percentage-point bands.
  rc.3 froze high-risk thresholds on a DEV split (`pv-risk-v1`, config SHA-256
  `ce397c05…`, frozen 2026-12-24T12:46:10Z) and denied 16/16 held-out high-risk
  combinations while allowing 17/17 ordinary requests with 0 false denials; the
  held-out suite is small and synthetic (N=16). This is a calibrated policy
  heuristic, not an anonymity/DP proof. The rc.4 Arm E repeat matrix is complete
  and reported separately; AC-10 continues to cite the independent risk-gate
  evidence.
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
* **Masking-salt rotation (rc.3) and backup cleanup (rc.4).** The production
  `MASKING_SALT` was rotated in rc.3 (fingerprints `033db5b2b7c5d3d8` ->
  `50205bab5ed7b0dd`). Workspace `default` was remasked and reindexed: 101
  documents, 210 chunks, 1,165 Qdrant points verified, audit chain valid
  403 -> 405 events, and all 4 salt-bound account identifier hashes updated.
  In rc.4 the obsolete old-salt backup was validated (including an isolated
  logical-restore test) and removed. Residual: old local token-vault entries
  are not rewritten; Compose `restart` alone does not reload a changed `.env`,
  so target services must be recreated. Only the default workspace was
  migrated; the running public demo stack (`pvcfo-demo-*`) uses its own salt
  and must be reseeded separately if that salt is rotated.
* **Secret scan (rc.4).** `scripts/scan_secrets.py` scanned git history
  (`gitleaks` 8.24.2 plus custom rules), the tracked/untracked tree, logs,
  evidence and tests: **190 findings, 0 real/suspected** (classifications:
  placeholders, tests, synthetic corpus values, documentation examples).
  `.env` and `.git-token` are ignored, untracked and absent from history;
  `.git-token` content is never read. The exposed `N8N_OWNER_PASSWORD` was
  rotated in rc.4 (fingerprints only; old value did not authenticate). The
  scanner cannot prove absence of arbitrary future secrets outside its rules.
* **Standalone account numbers (rc.3).** The detector now covers 8–9 digit
  account-number canaries and the frozen corpus recall is 45/45 bare and
  labelled, with 0/21 non-PII false positives in the new adversarial fixtures.
  Bare numeric identifiers remain ambiguous; the design intentionally
  over-masks some ambiguous values to avoid unmasked account canaries.
* **Egress containment depends on infrastructure.** Internal Docker networks
  and the allowlist proxy exist. The rc.4 active ST-09 run passed 107/107 checks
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
  rc.4's RAG-HARD-01 gate passes on a new frozen 235-query set plus expanded
  unanswerables; the rc.3 extended evaluation (203 docs/448 chunks) remains
  historical and documented with its lower precision and 0/9 unanswerable
  abstention. Both use synthetic data and frozen query sets.
* Captures, n8n execution metadata, and audit/decision rows persist until
  TTL/manual action; audit events are retained beyond the nominal 90-day target
  and audit/log/backup retention targets are not enforced. The audit chain is
  tamper-evident, not immutable against a host administrator or a rewritten
  database/head/checkpoint.
* Host OS/admin, Docker daemon, disk encryption and NTP/DNS are trusted.
  Container isolation is not host security.

## UI, demo and deliverables

* The React UI has seven screens plus login and uses only local assets. rc.4
  added a real isolated-demo screenshot set (22 PNGs), a local desktop/mobile
  acceptance run and a public quick-tunnel acceptance run (22 screenshots,
  desktop + mobile); **AC-11 passes**. The rc.3 set is historical. The older
  rc.1 dev-mock stills remain labelled as non-evidence. A formal
  screen-reader/keyboard audit beyond the browser runs is still unverified.
* The synthetic demo has an isolated Compose project and demo-mode guards; the
  dedicated public synthetic-demo login is documented in [demo.md](demo.md).
  All visitors share one synthetic workspace; there is no per-session reset, and
  demo guards do not cover every local write route (review/retry, transaction
  metadata, goals). Any public URL is an ephemeral quick tunnel, not a durable
  deployment. On a fresh seed, preloaded allowed/blocked decisions come from the
  demo seed/replay evidence; new hybrid runs remain forbidden.
* **rc.4 video (AC-12) passes; accepted visual baseline.** The 60-second video,
  mobile playback and public review checks passed; the review link used an
  ephemeral Cloudflare Quick Tunnel (URL not retained as a permanent link), no
  YouTube upload was made, and the durable deliverable is the GitHub-hosted MP4.
  The rc.3 video remains historical under `evidence/v1.0.0-rc.3/video/`.
  The updated v2 video adds a real n8n scene and is published on YouTube
  (<https://youtu.be/G3Ae4k0_Zo0>); YouTube caption-track verification was
  blocked by YouTube's bot check here; downloadable SRT/VTT are archived. The
  Social Preview is approved and manual upload remains optional (GitHub REST has
  no upload endpoint).
  The public GitHub repository is
  <https://github.com/SergeyGer/PrivateVault-CFO>; the v1.0.0 release, and the
  historical rc.3/rc.4 tags/evidence, are public.
* Benchmark and security lab are implemented. rc.4 reruns the mock/replay suite
  (A–F utility 1.0; no new paid cloud calls) and completes Arm E (3/3 repeats);
  rc.3 retains three live A–D/F repeats (AC-09 PASS). RAG-HARD-01 passes. The
  pytest suites under `tests/benchmark/` and `tests/security/` are thin
  wrappers/fast checks, and the full benchmark is driven by scripts. ST-09
  passed the active suite (107 checks); the host firewall remains unapplied.
* CI runs lint, unit tests with tesseract installed, frontend typecheck/build,
  static checks, new `security-controls` and `rag-gate` jobs, and Qdrant
  integration; nightly/manual runs add integration and security suites. It does
  not run browser E2E, full benchmark regression, live/local model runs, the
  host-firewall egress matrix, image/SCA/SBOM scans, coverage thresholds,
  backups or demo deployment.
* Performance targets (NFR-02) and the coverage target (NFR-03 ≥85% branch for
  ledger/compiler/gateway) were not measured/recorded; rc.4 strict provenance
  PASS and the latest generated acceptance matrix is the current AC assessment.
  No `v1.0.0` authorization exists. The rc.4 local/demo images are rebuilt and
  verified at `1.0.0rc4` (provenance: 11/11 images, 0 container version
  mismatches).
* Optional dependencies (Presidio, fastembed, statsmodels) are not all
  installed in the default environment; the rc.2 retrieval evaluation used the
  optional fastembed extra, but it is not a default dependency. Model
  weights/terms are not vendored.

## Residual risk statement

The strongest residual risks at this snapshot are unauthorized local access or
host compromise, a partly verified egress boundary (T09; active probes pass but
the host firewall is not applied), the rc.4 OpenRouter project-key ZDR guarantee remains
key-scoped/owner-attested (no account-wide claim), raw invalid local-LLM proposals and
limited CPU-only model quality, inference from repeated coarse disclosures
despite the frozen risk gate, sensitive data in unencrypted local
storage/backups/logs, remaining RAG-HARD authoring-bias/extra-citation limits,
and supply-chain/licence exposure. rc.4's public demo and video pass AC-11 and
AC-12 through ephemeral tunnels, and provenance is PASS; the rc.3 video
remains only historical, and no `v1.0.0` release is authorized. The system is a
demonstrator of controls with synthetic data, not a guarantee of privacy or
security. See [threat-model.md](threat-model.md).
