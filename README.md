# PrivateVault CFO

![PrivateVault CFO — local-first financial intelligence](docs/assets/privatevault-cfo-banner.png)

**Local-first, privacy-preserving personal CFO.** A synthetic-data reference
implementation for OCR-based bank-statement ingestion, reconciliation,
multi-currency double-entry accounting, deterministic forecasting and scenario
analysis, local RAG, and *auditable* hybrid AI. A separate **Financial Privacy
Gateway** permits only typed, coarse-grained features — never raw statements,
identifiers, merchant text or exact balances — and fails closed when consent,
policy, schema, disclosure-budget or destination checks fail.

> **AI proposes. Code verifies. Privacy policies enforce.**
>
> Synthetic-data-only reference implementation and control demonstrator — **not**
> a certified financial product, not an independently audited service, and not a
> guarantee of absolute anonymity, security or account-wide ZDR.

## Key capabilities

- **Local-first financial intelligence** — React 19/TypeScript UI, FastAPI,
  PostgreSQL ledger, Qdrant, local RAG and optional CPU-only Ollama all run in a
  loopback/private environment; live cloud is disabled by default.
- **OCR-based statement ingestion and reconciliation** — PDF/CSV/image
  ingestion, OCR fallback, page/span evidence, reconciliation before commit.
- **Deterministic financial engine** — double-entry ledger, multi-currency
  amounts, forecasts, what-if scenarios and proposal validation are computed in
  code; cloud output is never trusted as arithmetic.
- **Local RAG** — masked retrieval with a citation-support/abstention gate;
  frozen held-out evaluation (RAG-HARD-01).
- **n8n workflow orchestration** — self-hosted, loopback-only workflows A
  (ingestion) and C (consent-gated advisory); HTTP nodes call only the local API.
- **Consent-gated hybrid AI** — Privacy Compiler → typed DTO → Financial
  Privacy Gateway (consent, policy, schema, disclosure budget, risk) → egress
  allowlist → OpenRouter/approved Azure routes; local-only fallback.
- **Auditable AI decisions** — hash-chained API + gateway audit, provider/model
  digests, reason codes, accept/reject/recalculate validation.
- **Reproducible privacy and utility benchmarks** — RAG-HARD-01, Arm E
  local-LLM repeats, security/egress controls and synthetic-leakage evaluation.

## Release status

**`v1.0.0` stable — released 2026-12-25.** [GitHub Release](https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0)
(not pre-release) · tag `v1.0.0` → commit `86060dc` · runtime tested commit
`a7d2327` (clean-checkout 9/9, 0 skipped, 0 blockers; final evidence/tag commit
adds provenance/acceptance/docs only). Python package/API/web/UI metadata and
release images are `1.0.0`. Current state: **12/12 acceptance criteria PASS**,
**5/5 mandatory gates PASS**, owner GO recorded, 7/7 required CI checks, fresh
provenance PASS. Historical `v1.0.0-rc.4` (`aa55b3a`) and `v1.0.0-rc.3`
(`f85f943`) tags/evidence are unchanged. Release notes:
[release-notes-v1.0.0.md](docs/release-notes-v1.0.0.md); report:
[release-readiness-report.md](docs/release-readiness-report.md).

**Hybrid-AI claim scope:** PV-1301 is PASS — 6 API/gateway-verified controls
(request configuration, effective key-scoped ZDR flag, training disabled, model
allowlist/Azure routes, key match, no fallbacks) and 12 owner-attested controls
(dedicated project-key guardrail scope, Safety Retention/logging/publication,
inheritance, exclusive account/key use; no Management Key). No account-wide ZDR,
independent-audit or absolute-confidentiality claim is made. Residual
**USD 0.01252510** is accepted as documented unresolved. OpenRouter guardrails
and the host firewall are unchanged; no paid calls or GPU were used for v1.0.0.

## Demo, video & documentation

- **Updated 60-second video (real n8n scene):**
  [`privatevault-cfo-60s-v2.mp4`](docs/video/privatevault-cfo-60s-v2.mp4) ·
  [SRT](docs/video/privatevault-cfo-60s-v2.srt) ·
  [VTT](docs/video/privatevault-cfo-60s-v2.vtt) ·
  [poster](docs/video/privatevault-cfo-60s-v2-poster.png) · [YouTube thumbnail](docs/video/privatevault-cfo-youtube-thumbnail.png) · [storyboard and
  verification](docs/promotion/video/README.md). **Synthetic data only;
  mock/replay labels; no live provider traffic depicted.** The v1.0.0 accepted
  visual baseline remains [`privatevault-cfo-60s.mp4`](docs/video/privatevault-cfo-60s.mp4).
  Existing quick-tunnel review links are ephemeral and are **not** permanent
  URLs; use the repository/release links.
- **Demo:** run locally — `make demo-up` → <http://127.0.0.1:28000> (isolated
  synthetic `pvcfo-demo` stack; no OpenRouter key; demo mode; mock/replay).
  A public synthetic demo was used for acceptance via an ephemeral tunnel; it is
  not a durable deployment. See [docs/demo.md](docs/demo.md).
- **Documentation:** [Wiki](https://github.com/SergeyGer/PrivateVault-CFO/wiki) ·
  [architecture](docs/architecture.md) · [architecture visuals](docs/architecture/README.md) ·
  [n8n workflows](docs/n8n-workflows.md) · [privacy gateway](docs/privacy-gateway.md) ·
  [known limitations](docs/known-limitations.md) · [evidence](evidence/v1.0.0/README.md) ·
  [Quick start](#quick-start-docker-compose-recommended).

## Screenshots (real isolated synthetic demo, rc.4)

| Overview | Privacy Inspector (allowed) | Privacy Inspector (blocked) |
|---|---|---|
| ![Overview](docs/screenshots/rc4/02-overview-desktop.png) | ![Allowed decision](docs/screenshots/rc4/06-privacy-allowed-desktop.png) | ![Blocked decision](docs/screenshots/rc4/07-privacy-blocked-desktop.png) |

The **rc.4** set contains 22 desktop/mobile PNGs captured from the rc.4 isolated
`pvcfo-demo` Compose stack using the synthetic P10 profile, `mock/replay`,
demo-mode and synthetic-data labels. Local desktop/mobile acceptance passed
(`evidence/v1.0.0-rc.4/screenshots/local-acceptance.json`), and public acceptance
passed through an ephemeral Cloudflare quick tunnel
(`evidence/v1.0.0-rc.4/public-demo/acceptance.json`: 22 public screenshots,
desktop + mobile, all named checks true); **AC-11 is PASS**, but the URL is
ephemeral and not a durable deployment. Images and captions:
[`docs/screenshots/rc4/`](docs/screenshots/rc4/) and
[`docs/screenshots/rc4/manifest.json`](docs/screenshots/rc4/manifest.json). The
older rc.3 set under [`docs/screenshots/rc3/`](docs/screenshots/rc3/) is
retained as history and is not rc.4 evidence; the rc.1 dev-mock stills remain
non-evidence. No live-provider traffic is depicted.

## Public artifacts and demo

* **GitHub Release v1.0.0:** <https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0>
  — release notes, MP4, Social Preview artwork, architecture diagram (PNG/SVG),
  real n8n screenshots, provenance JSON, acceptance JSON.
* **Updated 60-second video:** [`privatevault-cfo-60s-v2.mp4`](docs/video/privatevault-cfo-60s-v2.mp4)
  (60.000 s, 1920×1080, H.264/AAC, 30 fps; embedded English `mov_text` +
  SRT/VTT; captions 9/14 style readability checked; 5 s opener / 5 s GitHub end
  card; real n8n consent-gated workflow scene at 17–23 s). Poster:
  [`privatevault-cfo-60s-v2-poster.png`](docs/video/privatevault-cfo-60s-v2-poster.png);
  a separate 1280×720 [YouTube thumbnail](docs/video/privatevault-cfo-youtube-thumbnail.png)
  is prepared for owner upload (not published). The v1.0.0 baseline remains [`privatevault-cfo-60s.mp4`](docs/video/privatevault-cfo-60s.mp4)
  (accepted rc.4 visual baseline). Ephemeral review-page tunnel URLs are not
  permanent links.
* **Screenshots:** 22 real-application images (1440×900 desktop, 390×844 mobile)
  under [`docs/screenshots/rc4/`](docs/screenshots/rc4/), plus 4 high-resolution
  n8n workflow captures under [`docs/screenshots/n8n/`](docs/screenshots/n8n/).
  Local/public acceptance evidence is under [`evidence/v1.0.0-rc.4/`](evidence/v1.0.0-rc.4/);
  accepted visual baseline.
* **Architecture visuals:** [`docs/architecture/system-architecture.png`](docs/architecture/system-architecture.png),
  [`hybrid-ai-data-flow.png`](docs/architecture/hybrid-ai-data-flow.png),
  [`end-to-end-architecture.png`](docs/architecture/end-to-end-architecture.png);
  editable SVG sources alongside. Capture notes: [docs/architecture/README.md](docs/architecture/README.md).
* **Evidence:** [evidence/v1.0.0/](evidence/v1.0.0/README.md) (fresh provenance +
  acceptance), [docs/acceptance-matrix.md](docs/acceptance-matrix.md),
  [security triage](docs/security-triage-v1.0.0.md),
  [known limitations](docs/known-limitations.md).
* **Social Preview:** 1280×640 artwork is in the repository and release assets;
  owner approved it, but GitHub REST has no social-preview upload endpoint, so
  manual upload via Settings → Social preview remains optional.
* **Historical media:** [`docs/screenshots/rc3/`](docs/screenshots/rc3/) and
  `evidence/v1.0.0-rc.3/` are preserved for history only; do not reuse dead
  rc.3 quick-tunnel URLs.

## Architecture & Workflows

![PrivateVault CFO system architecture and trust boundaries](docs/architecture/system-architecture.png)

**System architecture and trust boundaries.** The local environment owns raw
documents, the OCR/masking pipeline, the PostgreSQL double-entry ledger, local
RAG/Qdrant, the deterministic forecasting/scenario engine and optional CPU-only
Ollama. n8n is local orchestration only: both workflows call the local API and
carry no cloud credentials. The Financial Privacy Gateway is a **separate
service** with its own database; it independently enforces consent, policy,
schema, disclosure-budget and risk checks before the egress proxy may reach
OpenRouter/approved Azure routes. Only allowlisted, coarse, typed features plus
destination/policy metadata cross the private→cloud boundary; raw statements,
identifiers, merchant text and exact balances never do. Provider responses are
untrusted and are schema-checked and deterministically validated/recalculated
locally before an answer is accepted, rejected or degraded to local-only.

![Hybrid AI data flow](docs/architecture/hybrid-ai-data-flow.png)

**Consent-gated hybrid AI data flow.** The Privacy Compiler builds a typed,
coarse-grained DTO from local calculations and risk bands; a consent preview
registers short-lived signed claims. A signed consent token is required for
every hybrid request, whether it arrives via n8n or directly; the gateway
validates consent and policy independently of n8n. **Pre-egress denials**
(consent, policy, schema, risk, destination or disclosure-budget checks before
approval) return reason codes with no provider call, no DTO sent and no
disclosure budget reserved. Once approved, the gateway reserves budget
atomically before calling the provider, so the approved DTO may already have
been sent; a **post-egress** provider failure or invalid proposal becomes local
fallback (`DEGRADED_LOCAL`) or rejection/recalculation (`REJECTED_RESPONSE`),
with disclosure already reserved and audited — local fallback does not undo
disclosure. Provider output remains untrusted: schema checks in the gateway and
deterministic ID/range/allocation validation and recalculation in the API
decide what is accepted. Denials, fallbacks and rejections produce reason codes
and audit records; the provider key exists only in the gateway process. Editable
sources:
[`system-architecture.svg`](docs/architecture/system-architecture.svg) and
[`hybrid-ai-data-flow.svg`](docs/architecture/hybrid-ai-data-flow.svg); detailed
trust-boundary notes in [docs/architecture.md](docs/architecture.md) and
[docs/privacy-gateway.md](docs/privacy-gateway.md).

### n8n workflows — real editor screenshots

**PVC_Workflow_A_Ingestion — overview.** A statement webhook is normalized and
validated, then submitted to the local API. The workflow enters a bounded
polling loop (`Poll Wait` → `Poll Import` → `Poll OK?` → `Update Poll State` →
`Terminal Or Exhausted?`) and returns a final status; explicit branches handle
invalid input, submit and polling errors. The loop only calls the local API.
JSON export: [`workflows/n8n/pvcfo_workflow_a_ingestion.json`](workflows/n8n/pvcfo_workflow_a_ingestion.json).

![n8n PVC_Workflow_A_Ingestion overview — compact presentation crop](docs/screenshots/n8n/workflow-a-ingestion-overview-compact.png)

*Compact presentation crop; full-size originals:*
[overview 3840×2160](docs/screenshots/n8n/workflow-a-ingestion-overview.png) ·
[detail 2560×1440](docs/screenshots/n8n/workflow-a-ingestion-detail.png) ·
[compact detail](docs/screenshots/n8n/workflow-a-ingestion-detail-compact.png).

**PVC_Workflow_C_Advice — overview.** The advisory webhook normalizes and
validates input, then evaluates `Hybrid Consent Present?`. Without consent, the
`false` branch goes directly to `Respond Consent Required` and **no hybrid
processing occurs**; with consent, the workflow previews advice, builds a run
request, creates the advice run, summarizes it and responds. Preview/run errors
have explicit branches. n8n calls only the local API; the separate Financial
Privacy Gateway — not an n8n node — enforces consent and policy before any cloud
provider call. JSON export:
[`workflows/n8n/pvcfo_workflow_c_advice.json`](workflows/n8n/pvcfo_workflow_c_advice.json).

![n8n PVC_Workflow_C_Advice overview — compact presentation crop](docs/screenshots/n8n/workflow-c-advice-overview-compact.png)

*Compact presentation crop; full-size originals:*
[overview 3840×2160](docs/screenshots/n8n/workflow-c-advice-overview.png) ·
[detail 2560×1440](docs/screenshots/n8n/workflow-c-advice-detail.png) ·
[compact detail](docs/screenshots/n8n/workflow-c-advice-detail-compact.png).

Capture source/version/permissions: [docs/screenshots/n8n/README.md](docs/screenshots/n8n/README.md).
Workflow-by-workflow documentation: [docs/n8n-workflows.md](docs/n8n-workflows.md)
and the Wiki pages [n8n Workflows](https://github.com/SergeyGer/PrivateVault-CFO/wiki/n8n-Workflows),
[Ingestion Workflow](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Ingestion-Workflow)
and [Advisory Workflow](https://github.com/SergeyGer/PrivateVault-CFO/wiki/Advisory-Workflow).
Watch the [updated 60-second demo](docs/video/privatevault-cfo-60s-v2.mp4).

## Evidence & benchmarks

Compact view of confirmed v1.0.0 evidence; full results, methodology and
historical detail remain in [docs/](docs/), the Wiki, CHANGELOG and
[`evidence/`](evidence/). Labels distinguish **deterministic/local**,
**mock/replay** and **historical live** results.

| Evidence area | Confirmed result (v1.0.0 baseline) | Kind |
| --- | --- | --- |
| RAG-HARD-01 retrieval & citation gate | Frozen 235 queries (177 answerable, 58 unanswerable) + 58 expanded unanswerables: Tx R@10 **1.000000**, Doc R@10 **0.994350**, Tx precision **0.988701**, Doc precision **0.985876**, unanswerable detection **1.000000**, false abstention **0**, **false citations 0 on the unanswerable sets**, cross-profile **0**, oracle **1.000000**. Limits: authoring bias, 3 answerable `FX Transfer` queries with extra citations (per-query precision 0.333), 1 document miss. | Deterministic local RAG; no cloud calls |
| Arm E local LLM (CPU-only) | 3/3 repeats; 120/120 E + 120/120 F each; combined utility **0.867361** (95% CI 0.854167–0.879861); validity **0.469444**; **191/360** invalid proposals rejected, **0 accepted**; p50/p95 latency **50.99/109.38 s**, **2.4332 tok/s**. 7B post-selection pilot: 12 attempted, 9 complete, 3 parse errors, 0 timeouts; selected model 3B. | Local CPU inference; mock/replay benchmark |
| Security controls | ST-01–ST-16 **16/16**; active egress **107/107**; redirect **16/16**; isolated netns **8/8**; secret scan **190 findings / 0 real or suspected**; final CodeQL **8 open**, all synthetic/test or rc.3 historical, none on runtime code. | Local security evidence |
| Synthetic-data leakage evaluation | Mock/replay arm A: **840** canary events and **2,520** PII events; arms B–F: **0**; Arm E outbound leakage **0**, response leakage **192** (rejected by local validation). No raw data sent to cloud; mock/replay baseline, not a live-provider claim. | Mock/replay |
| Acceptance, gates & provenance | **12/12 AC PASS**, **5/5 mandatory gates PASS**, `v1_0_0_authorized=true`; fresh provenance PASS on `a7d2327` (clean-checkout 9/9, 0 skipped, 0 blockers; 1,363 files; 12 images/14 containers; models PASS); 7/7 required CI checks. | Release evidence |
| Live inference cost | No new paid inference for v1.0.0. Historical rc.2/rc.3 documented live ledgers **USD 4.15282928** (+ USD 0.00010300 direct probe); observed key/account usage **USD 4.16545738**; residual **USD 0.01252510** accepted as documented unresolved. | Historical live (rc.2/rc.3) |
| OpenRouter key-scoped ZDR | 18/18 checks: 6 API/gateway-verified (request config, effective ZDR true all five groups, training disabled, model/Azure allowlist, key match, no fallbacks) + 12 owner-attested (dedicated project-key guardrail, Safety Retention/logging/publication, inheritance, exclusive use). No account-wide ZDR claim; no Management Key. | API/gateway-verified + owner-attested |

**Limitations are part of the evidence:** see [known limitations](docs/known-limitations.md),
[security triage](docs/security-triage-v1.0.0.md) and
[release notes](docs/release-notes-v1.0.0.md). The OpenRouter guarantee is
key-scoped; Safety Retention/logging/publication/inheritance/key-exclusivity are
owner-attested where not API-visible; the key-scoped API cannot prove absence of
external use. No claim of absolute confidentiality, independent audit or
certification is made.

## Architecture at a glance

```mermaid
flowchart LR
  subgraph local["Trusted local boundary (single user, 127.0.0.1 ingress)"]
    UI["React UI<br/>apps/web"] --> API["api<br/>FastAPI + worker"]
    API --> DB[(PostgreSQL<br/>authoritative ledger)]
    API --> FILES[(uploads / evidence<br/>local volume)]
    API --> MASK["masking-api<br/>PII detect / OCR / extract"]
    API --> QD[(Qdrant<br/>masked local index)]
    N8N["n8n<br/>Workflow A / C"] -->|internal API only| API
    API -->|typed DTO + consent token| GW["privacy-gateway<br/>isolated FPG"]
    GW --> GDB[(gateway DB<br/>consents / decisions / budget / audit)]
    GW -->|typed DTO only| PROVIDER["mock/replay, OpenRouter or DeepSeek<br/>(allowlisted destination)"]
  end
  GW -.->|hybrid only, allowlisted CONNECT| PROXY["egress proxy"]
  PROXY --> INTERNET((external provider))
```

* **Authoritative data:** PostgreSQL (`pvcfo` DB) holds the double-entry ledger,
  documents/evidence, outbox, audit chain and advice runs. Qdrant is a rebuildable
  local index of **masked** text only.
* **Privacy compiler:** sees the local snapshot; builds a fresh DTO from a versioned
  allowlist. It never redacts a document and never passes free text.
* **Privacy Gateway:** separate service and database, no ledger or token-vault
  access. It independently validates schema, policy digest, typed fields, consent,
  destination, request freshness and disclosure budget, then captures the exact
  outbound body. Its checks run for every hybrid request whether or not n8n is
  used; pre-egress denial reserves nothing, while a post-egress failure/invalid
  proposal can occur after the budget was reserved and the DTO sent. See
  [docs/privacy-gateway.md](docs/privacy-gateway.md).
* **Deterministic engine:** forecasts, scenarios, recurring/anomaly detection,
  portfolio valuation and proposal validation are computed locally. Cloud output is
  untrusted typed JSON and never changes a local number or triggers an action.
* **n8n orchestrates only local API calls** (`/v1/automation/imports`, preview/run)
  and never calls external providers.

Detailed diagrams and trust-boundary notes: [docs/architecture.md](docs/architecture.md).
Data model and accounting rules: [docs/data-model.md](docs/data-model.md).

## What is implemented

| Area | Highlights |
|---|---|
| Document intelligence & ingestion | MIME-by-magic validation, SHA-256 content addressing, size/page limits, encrypted/malicious PDF rejection, text PDF + image-only scanned PDF OCR, image receipts, CSV mapping, two bank-style templates (DE checking, EN checking, EN credit card), extraction evidence (page/span/confidence), review/corrections with revision history, duplicate/overlap handling, atomic commit + outbox, outbox retries. |
| Canonical ledger | Double-entry postings balanced per currency; assets/liabilities/income/expense/clearing/equity system accounts; opening balances; FX with direction, rounding, explicit stale flag and no 1:1 fallback; balance snapshots per statement; reconciled statement arithmetic; multi-currency EUR/USD/GBP/CHF; holdings/prices; immutable posted amounts with metadata-only corrections. |
| Local AI & RAG | Deterministic offline hashing embeddings (384-dim) retained as fallback; optional fastembed ONNX path (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 384-d) and an Ollama embed provider. Qdrant index with workspace filters and UUID5 idempotent points, masked text only, outbox indexing + retries, rebuild/verify manifest, semantic+lexical reranked retrieval, deterministic merchant classification (+ optional local Ollama), recurring and anomaly detection. The rc.2 text-only benchmark reached Recall@10 1.0 for all three embedders. The **rc.3 extended retrieval v2** set (180 queries; **0/9** unanswerable abstention, 9/9 false citations; best citation precision 0.8407/0.8417) is retained as history. **rc.4 RAG-HARD-01 (PASS)** evaluates a new frozen held-out **235-query** set (177 answerable, 58 unanswerable) plus a separate 58-question unanswerable set with BGE-M3 primary: Tx R@10 **1.000000**, Doc R@10 **0.994350**, Tx precision **0.988701**, Doc precision **0.985876**, unanswerable detection **1.000000**, false abstention **0.000000**, false citations **0**, cross-profile **0**, financial oracle **120/120**. MiniLM/hashing make identical final decisions; old nine unanswerables 9/9 and expanded 58/58 detected. See [docs/rag-hard-gate.md](docs/rag-hard-gate.md) and [docs/retrieval-extended.md](docs/retrieval-extended.md). |
| Financial engine | 1/3/6/12-month forecast (seasonal-naive/trailing-median baseline; optional ETS when statsmodels is available), rolling-origin evaluation, deterministic Scenario Lab (income/expense shocks, planned purchase, FX shock, asset drawdown, rate change, combined STRESS; optional seeded Monte Carlo), portfolio allocation/FX exposure/concentration, goal feasibility, recurring and anomaly evaluation. Golden scenario oracle matches: baseline 12m EUR 50,400; stress m3 21,600 / m6 11,700 / m12 21,900. |
| Local-first routing (PV-1106) | Deterministic routes `sql`/`ledger_query`, `engine`, `local_rag`; cloud only for `liquidity_forecast`, `goal_feasibility` and `portfolio_scenario` under explicit hybrid+consent, and never in `local_only`. Routes appear in preview/run/audit; `GET /v1/advisor/routing` and `POST /v1/advisor/route`; routing eval 144/144 (test 120/120) and 120/120 advisory numeric oracle agreement. |
| Hybrid advisory | Typed intents (`spending_summary`, `recurring_payments`, `liquidity_forecast`, `goal_feasibility`, `fx_exposure`, `portfolio_scenario`), deterministic local answers with evidence and assumptions, `strict_hybrid` and `controlled_hybrid` DTO policies, band coarsening/rare-bucket suppression, digest-bound consent, preview/consent/run flow, fail-closed gateway with disclosure budget (5 distinct DTOs/24h, 30 requests), provider timeout/retry/circuit breaker, mock provider modes, typed proposal schema, deterministic validator (allocation sum 100 ±0.1, non-negative, reserve floor, concentration limit, target amounts recalculated locally), local fallback on denial/degradation/rejection. |
| Disclosure-risk gate (PV-1203) | Frozen `pv-risk-v1` thresholds (config SHA-256 `ce397c05…`, frozen 2026-12-24T12:46:10Z) evaluated by `pvcfo/privacy/risk.py`; compiler hook and gateway deny-before-budget with audit records. Held-out 16/16 high-risk combinations denied (4/4 each known-anchor, narrow-band+anchor, differencing, linkability), 17/17 ordinary allowed, 0 false denials, `policy_relaxed=false`, audit chain valid. Known-anchor approved mean reconstruction error 3.0087 pp vs ST-11 baseline 3.7589 pp; linkability top-1 0.3333 after gate (0.4348 baseline, 0.5217 before); 10 concurrent budget requests → 5 allowed/5 denied, overspend 0; restart preserved the budget; mock arm D utility 1.0 before/after. **Policy heuristic, not anonymity/DP proof.** See [docs/risk-evaluation.md](docs/risk-evaluation.md). |
| Cloud provider path (PV-1103) | OpenRouter is the hybrid default (mock/replay remains default and DeepSeek direct is preserved). Explicit model/provider allowlists (`openai/gpt-4.1-mini`, `openai/gpt-4.1-nano`; provider `azure`), ZDR + `data_collection=deny` + `allow_fallbacks=false` + `require_parameters=true`, no model fallback, native strict JSON-schema structured outputs, local validation, timeout/retry/circuit. The OpenRouter key is injected only into `privacy-gateway`; audit records actual provider/model, `model_config`, usage, cost, latency and request/response digests. **rc.4 OpenRouter/ZDR is PASS (PV-1301):** final read-only verification with the signed owner evidence returned `ready_for_closure` / `owner_attested_ready`; effective `zdr_required` true for all five groups, paid/free training disabled, exactly the two approved models available via Azure, gateway key match. Owner-attested: dedicated `PrivateVault-CFO-Privacy` guardrail (not workspace default), Safety Retention exceptions off, logging/Broadcast/data-use discount off, publication off, inheritance, exclusive account/key use. Residual USD 0.01252510 accepted as documented unresolved; no account-wide ZDR claim. Live cloud stays disabled by default. |
| Privacy & audit | Deterministic keyed masking tokens, encrypted 15-min token vault, exact outbound capture (24h TTL, redacted headers), hash-chained audit events with optional signed checkpoints and verification, tamper tests, 90-day audit metadata design, no raw payload persistence in n8n, CSP/no-third-party-assets UI. |
| Synthetic corpus (FR-18) | 10 profiles, 36 months max, 8,636 labelled transactions (EUR/USD/GBP/CHF), 925 documents (816 text statements, 23 scanned image-only statements, 66 receipts PDF+PNG, 20 CSV+mappings), 42 holdings, 30 goals, 193 recurring series, 20 anomaly labels, 144 advisory tasks (120 held-out test), 168 retrieval questions, 218 adversarial cases, frozen manifest with 994 file hashes. Generator is byte-deterministic. |
| UI | React 19 + TypeScript + Vite, no external fonts/scripts/analytics; seven screens (Overview, Documents, Advisor, Scenario Lab, Privacy Inspector, Benchmark & Security Lab, Audit Trail) + login; desktop and mobile; synthetic/demo badges; accessible SVG charts; fixture/mock preview mode. |
| Ops & tooling | Docker Compose profiles/overrides (`local`, `hybrid`, `demo`, `test`), internal networks + localhost port relay, isolated gateway image, egress-proxy allowlist service (OpenRouter/DeepSeek/ECB destinations, source-restricted to gateway and API), capture-sink, market adapter through the proxy, n8n workflow exports (Workflow A ingestion, Workflow C advisory), bootstrap/smoke scripts, CI workflow, Makefile, evidence/release verification helpers. Active egress matrix: **107/107** checks pass from all six private services; redirect lab 16/16; isolated nftables netns 8/8; **host firewall remains optional and unapplied**. rc.3 rotated `MASKING_SALT` (fingerprint `033db5b2b7c5d3d8` → `50205bab5ed7b0dd`); rc.4 validated and removed the obsolete old-salt backup, rotated the exposed `N8N_OWNER_PASSWORD`, and recorded a 190-finding secret scan with **0 real/suspected** findings. CI now installs tesseract for the unit job and adds `security-controls` and `rag-gate` jobs. |
| Benchmark & security lab | A–F privacy–utility arms over frozen test tasks; rc.4 mock/replay rerun (`benchmarks/results/20261225T062806Z`, A–F utility 1.0) with no new paid cloud calls; rc.3 **three complete live A–D/F repeats** retained (AC-09 PASS in all 3; documented spend $4.15282928 of $5; account residual $0.01252510); rc.4 **Arm E 3/3 repeats** complete (combined utility 0.867361; 7B post-selection reference) and **RAG-HARD-01 PASS**; canary/leakage accounting with as-run and current-detector rescan reported; OCR/classification/routing/forecast reports; ST-01..ST-16 control matrix (16/16 PASS, ST-09 active 107/107); risk gate. See [docs/benchmark.md](docs/benchmark.md), [docs/benchmark-live.md](docs/benchmark-live.md), [docs/benchmark-live-repeats.md](docs/benchmark-live-repeats.md), [docs/security-testing.md](docs/security-testing.md) and [docs/risk-evaluation.md](docs/risk-evaluation.md). |

## Quick start (Docker Compose, recommended)

Prerequisites: Docker + Compose v2. The reference local deployment runs on a Docker
host and reaches the UI only on `127.0.0.1`.

```bash
cp .env.example .env
# Generate strong, unique values for every change_me_* secret in .env.
# Required runtime secrets: POSTGRES_PASSWORD, PVC_FO_UI_PASSWORD,
# PVC_FO_SESSION_SECRET, PVC_FO_API_TOKEN, PVC_FO_CONSENT_SECRET,
# PVC_FO_GATEWAY_SERVICE_TOKEN, MASKING_SALT, QDRANT_API_KEY, N8N_ENCRYPTION_KEY.

docker compose up -d --build
# UI + API:   http://127.0.0.1:8000
# n8n editor: http://127.0.0.1:5678
# Qdrant:     http://127.0.0.1:6333
```

Seed the synthetic demo workspace through the **real ingestion pipeline** (100 P10
documents → reconciled ledger, receipts, masked chunks, local index). It takes a
couple of minutes; indexing is retried by the API worker if Qdrant is still warming:

```bash
docker compose exec api python -m pvcfo.demo.seed --profile P10 --mode import
```

Open `http://127.0.0.1:8000` and sign in with the `PVC_FO_UI_USERNAME` /
`PVC_FO_UI_PASSWORD` values from your `.env` (never commit `.env`).

For the hybrid flow with the **mock/replay** provider (no live cloud calls), start the
hybrid override and enable consent in the UI:

```bash
docker compose -f docker-compose.yml -f docker-compose.hybrid.yml up -d --build
```

With live disabled, every hybrid panel is visibly labelled `mock/replay`. To enable
the live OpenRouter path, set these values in `.env` before starting the hybrid
override:

```bash
OPENROUTER_API_KEY=sk-or-v1-...
PVC_FO_LIVE_CLOUD_ENABLED=true
PVC_FO_HYBRID_CLOUD_PROVIDER=openrouter
PVC_FO_HYBRID_CLOUD_MODEL=openai/gpt-4.1-mini
PVC_FO_OPENROUTER_MODEL_ALLOWLIST=openai/gpt-4.1-mini,openai/gpt-4.1-nano
PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST=azure
# Effective ZDR-only requires the owner's project-key Guardrail Policy; prompt logging and Safety Retention stay off.
```

The OpenRouter key is passed only to `privacy-gateway`; the API/advisor process can
route to the destination but never receives the key. The gateway validates the key,
allowlists, ZDR/data-collection flags and structured-output capability before egress,
and fails closed on misconfiguration. The OpenRouter guardrail must enforce
**ZDR only** with Safety Retention excluded; request-level `zdr` follows the
guardrail/account setting. The rc.4 owner decision is to use a
**separate project-key Guardrail Policy in the existing Default Workspace** and
to leave global account privacy settings unchanged; this does not by itself
authorize an account-wide claim. DeepSeek direct remains selectable with
`PVC_FO_HYBRID_CLOUD_PROVIDER=deepseek` and `DEEPSEEK_API_KEY`. Cloud remains
disabled by default. The rc.2 six-intent live smoke (OpenRouter →
`openai/gpt-4.1-mini`, Azure, `strict_hybrid`, synthetic P10) is recorded under
[`evidence/v1.0.0-rc.2/live-smoke/`](evidence/v1.0.0-rc.2/live-smoke/README.md):
6/6 intents `RESPONSE_VALIDATED`, provider cost **$0.02168**. The production
5-distinct-DTO/24h budget was not changed; the sixth intent was first denied with
`DISCLOSURE_BUDGET_EXCEEDED`, then the test gateway disclosure rows were cleared
and that intent rerun. ST-11 continues to verify the 5-DTO limit independently.

> **OpenRouter project-key ZDR verified (rc.4; PV-1301 PASS).**
> Final read-only verification with the signed owner evidence
> (`attested_by=SergeyGer`, `attested_at=2026-12-25T09:30:17.963Z`,
> fingerprint `sha256:4e9022c98c4150c1`) returned **`ready_for_closure` /
> `owner_attested_ready`**: all 18 mandatory checks pass or are owner-attested,
> 0 unconfirmed, 0 conflicts. API checks: effective `zdr_required` **true for
> all five groups**, paid/free training disabled, exactly the two approved models
> available via Azure (canonical slugs match; batch absent), gateway key hash only
> in `pvcfo-privacy-gateway`. Owner-attested: dedicated
> `PrivateVault-CFO-Privacy` guardrail assigned directly to the key (not
> workspace default), key-only scope/global unchanged, Safety Retention
> Google/OpenAI/All other off, logging/Broadcast/data-use discount off, prompt
> publication off, inheritance and exclusive account/key use. Residual
> USD 0.01252510 reviewed and accepted as documented unresolved; no account-wide
> ZDR claim. Evidence: [`openrouter_privacy.json`](evidence/v1.0.0-rc.4/security/openrouter_privacy.json),
> [`openrouter_models.json`](evidence/v1.0.0-rc.4/security/openrouter_models.json),
> [`openrouter_usage_residual.json`](evidence/v1.0.0-rc.4/security/openrouter_usage_residual.json),
> signed [`openrouter_privacy_owner_evidence.json`](evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json);
> runbook: [openrouter-zdr-owner-actions.md](docs/openrouter-zdr-owner-actions.md).

### Local embeddings and local LLM

The default embedder is offline hashing. For the real local ONNX path:

```bash
.venv/bin/pip install -e ".[embeddings]"
PVC_FO_EMBEDDING_PROVIDER=fastembed \
PVC_FO_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 \
PVC_FO_EMBEDDING_DIM=384 \
PVC_FO_QDRANT_COLLECTION=pvcfo_chunks_fastembed_minilm_v1 \
.venv/bin/python scripts/run_retrieval_eval.py \
  --collection pvcfo_chunks_fastembed_minilm_v1 \
  --output evidence/v1.0.0-rc.2/retrieval/retrieval_eval_fastembed_multilingual_minilm.json
```

Use a separate collection per embedding space; the index will not silently mix
models. Ollama `0.40.25` (bge-m3 embeddings, qwen2.5:7b chat) is deployed on the
reference VPS at `127.0.0.1:11434`. On the shared service, CPU performance was far
below what the benchmark arm needs: a three-text bge-m3 batch took **292.8 s**
including load (~76 s/text), qwen7B generated about **0.04 tok/s**, 7B load
exceeded 3 minutes and 4B candidates often needed >300 s to load. A dedicated
local Ollama instance with reduced threads/context/batch (`num_thread=2`,
`num_ctx=1024`, `num_batch=384`, resumable 4-server pool) completed the rc.2
`bge-m3` text-only P09/P10 retrieval evaluation (2361 points), and rc.3 extended
retrieval v2 re-ran all three providers with OCR seeding (203 documents / 448
chunks; 0 skipped). The extended results are lower and are reported honestly in
[docs/retrieval-extended.md](docs/retrieval-extended.md) and
[`evidence/v1.0.0-rc.3/metrics/retrieval_extended.json`](evidence/v1.0.0-rc.3/metrics/retrieval_extended.json):
best bge-m3 transaction/document citation precision 0.8407/0.8417 and 0/9
unanswerable abstention (9/9 false citation) for every provider. The rc.3
extended v2 evidence is retained for history; rc.4's release gate is the new
RAG-HARD-01 set described next.

**RAG-HARD-01 (rc.4) — PASS.** A new frozen held-out set of **235 queries**
(177 answerable, 58 unanswerable) plus a **separate expanded 58-question
unanswerable** set is evaluated with BGE-M3 as the primary provider. Results:
transaction Recall@10 **1.000000**, document Recall@10 **0.994350**,
transaction citation precision **0.988701**, document citation precision
**0.985876**, unanswerable detection **1.000000**, false abstention **0.000000**,
false citations on unanswerables **0**, cross-profile violations **0**, financial-oracle agreement
**1.000000 (120/120)**. The old nine v2 unanswerables are detected **9/9**, the
expanded unanswerable set **58/58**, and MiniLM/hashing produce the same final
decisions on this set. The `false citations = 0` result applies to unanswerable
queries; three answerable `FX Transfer` queries add extra citations and one
document miss remains. Known limitations include held-out authoring bias; these
are documented in
[`docs/rag-hard-gate.md`](docs/rag-hard-gate.md). Evidence:
[`evidence/v1.0.0-rc.4/rag-hard/`](evidence/v1.0.0-rc.4/rag-hard/) and
[`evidence/v1.0.0-rc.4/metrics/rag_hard_gate.json`](evidence/v1.0.0-rc.4/metrics/rag_hard_gate.json).

**Local-LLM arm E (rc.4) — PV-1302 PASS.** The 3B model
(`qwen2.5:3b-instruct-q4_K_M`) remains selected on the frozen DEV tasks. All
**3/3 held-out repeats** are complete with 120/120 E and 120/120 F records each:
repeat 1 utility **0.89375** (95% CI 0.872917–0.914583), repeats 2 and 3
**0.854167** (95% CI 0.831250–0.875000), combined utility **0.867361**
(95% CI 0.854167–0.879861), proposal validity **0.469444**, failures **0**,
outbound leakage **0**, response-leakage events **192**, e2e p50/p95
**50.99/109.38 s**, pooled **2.4332 tok/s**. The 7B model
(`qwen2.5:7b-instruct-q4_K_M`) is a **post-selection reference only**: 12/12
dev tasks attempted, 9 complete, 3 `PROPOSAL_JSON_PARSE_ERROR`, 0 timeouts,
utility **0.666667**, validity **0.416667**, p50 **51.29 s**, 3.1082 tok/s,
peak RSS 4907 MB. See [`docs/arm-e.md`](docs/arm-e.md) and
[`evidence/v1.0.0-rc.4/arm-e/`](evidence/v1.0.0-rc.4/arm-e/). rc.3's 1/3-repeat
evidence is preserved at `evidence/v1.0.0-rc.3/arm-e/`; the rc.2 retrieval
evidence is also preserved.

### Egress and market data

The hybrid/test profiles start `egress-proxy`; only the privacy-gateway and the API
(market adapter) may use it, and only for allowlisted destinations
(`api.deepseek.com`, `openrouter.ai`, `www.ecb.europa.eu`). The rc.4 active matrix
passed **107/107 checks** (17 read-only + 90 active) from all six private services:
direct DNS/HTTPS/IP/IPv6 denied, proxy CONNECT denied for non-allowlisted hosts,
source restriction enforced, allowlisted gateway/ECB paths reachable only via the
proxy, redirect follow-up denied (redirect lab 16/16), and an isolated nftables
namespace test 8/8. **The host firewall is not applied** and no host change was
made; enforcement on this host is Docker network isolation plus the proxy's
allowlist and source restriction. The market adapter's ECB refresh uses the proxy
in hybrid mode; fixture remains the default. rc.4 rotated the exposed
`N8N_OWNER_PASSWORD` (fingerprints only), validated and removed the obsolete
old-salt `.env` backup, and recorded a 190-finding secret scan with **0
real/suspected** findings (`.env` and `.git-token` ignored and untracked). See
[security-testing.md](docs/security-testing.md) and
[`evidence/v1.0.0-rc.4/security/`](evidence/v1.0.0-rc.4/security/).

### n8n workflows

`workflows/n8n/pvcfo_workflow_a_ingestion.json` and
`workflows/n8n/pvcfo_workflow_c_advice.json` are imported/active in the local n8n
(Workflow IDs are recorded by `scripts/n8n_smoke.py`; run
`python scripts/bootstrap_n8n.py` to (re)import idempotently). Both call only the
local API and disable execution payload persistence.

```bash
# Workflow A: local upload (base64) -> ingestion -> poll -> terminal status
curl -s http://127.0.0.1:5678/webhook/pvcfo/import \
  -H 'Content-Type: application/json' \
  -d @payload.json

# Workflow C: typed local advisory (local-only by default)
curl -s http://127.0.0.1:5678/webhook/pvcfo/advice \
  -H 'Content-Type: application/json' \
  -d '{"intent":"spending_summary","params":{"months":3},"mode":"local_only"}'
```

See [docs/n8n-workflows.md](docs/n8n-workflows.md) for payloads/limits and
[docs/deployment.md](docs/deployment.md) for topology, profiles, backups and egress
controls.

## Local development (without containers)

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
npm --prefix apps/web ci && npm --prefix apps/web run build

# Local services (Qdrant is required for RAG/indexing; n8n is optional):
#   qdrant on 127.0.0.1:6333 with QDRANT_API_KEY
# The quickest path is still `docker compose up -d qdrant postgres` or the full stack.

cp .env.example .env            # edit secrets/paths; set PVC_FO_AS_OF_DATE=2026-12-22
.venv/bin/python -m pvcfo.demo.seed --profile P10 --mode import
.venv/bin/python services/api/main.py          # starts the API + worker + built UI
.venv/bin/python services/privacy-gateway/main.py
.venv/bin/python services/masking-api/main.py
```

Run tests with the project venv (see [docs/testing.md](docs/testing.md)):

```bash
make test-unit           # pytest tests/unit
make test-integration    # Qdrant/Postgres/n8n compose-dependent checks
make test-security       # ST-01..ST-16 controls and negative tests
make test-e2e            # Playwright against a running app (E2E_BASE_URL)
make benchmark           # deterministic A–F benchmark + forecast/retrieval report
make verify-release      # mandatory checks + evidence manifest
```

AC-10 re-identification/disclosure-risk evidence is reproducible locally with
synthetic fixtures and isolated temporary gateway DBs (no live provider call):

```bash
.venv/bin/python -m pytest tests/unit/test_privacy_risk_gate.py \
  tests/integration/test_disclosure_budget_runtime.py -q
.venv/bin/python scripts/run_reidentification_eval.py fixtures
.venv/bin/python scripts/run_reidentification_eval.py calibrate
.venv/bin/python scripts/run_disclosure_budget_eval.py all
.venv/bin/python scripts/run_reidentification_eval.py heldout
.venv/bin/python scripts/run_reidentification_eval.py finalize
.venv/bin/python scripts/run_benchmark.py --no-retrieval
```

The thresholds are a policy heuristic, not an anonymity proof; see
[docs/risk-evaluation.md](docs/risk-evaluation.md). The re-identification
evidence is the rc.3 run retained for rc.4 at
`evidence/v1.0.0-rc.3/metrics/reidentification.json` (AC-10 does not depend on
the rc.4 Arm E run).

## Privacy model in one page

1. **Local Only** is the default and needs no consent/egress. Local models and the
   deterministic engine are sufficient for every numeric answer.
2. **Strict Hybrid** is explicitly enabled by deployment configuration. Before any
   call, the UI shows the exact typed features, destination, purpose, policy version
   and digest. The user grants a short-lived, revocable consent bound to the DTO,
   snapshot and policy digests.
3. The **compiler** builds a fresh DTO containing only allowlisted coarse bands and
   enums (for example `liquidity_runway_band`, `goal_share_band`, `risk_profile`,
   scenario IDs, coarse market context). It omits `market_context` when public data
   is stale and forces local-only when liquidity is non-positive, required bands are
   unknown, no goal/holdings exist, or history is insufficient.
4. The **gateway** re-validates everything independently, reserves disclosure budget
   atomically, sends a fixed system template + DTO JSON to the allowlisted provider
   only, captures the exact serialized outbound body for 24h, and validates the typed
   response against a versioned schema. Policy/schema/consent/destination failures
   never reach the provider. Once approved, the budget is reserved before the call
   and the DTO may already be sent; provider outages or invalid proposals degrade
   or reject locally without broadening disclosure, but any disclosure already made
   is not undone.
5. The **local validator** accepts only known scenario/action IDs, re-checks
   allocations against reserve and concentration constraints, and recalculates target
   amounts from local records. No model output can execute a payment, trade or account
   change.

The band definitions, allowlists and limits are in
[docs/privacy.md](docs/privacy.md) and [policies/](policies/). Policies and schemas are
generated from one contract source (`pvcfo/privacy/spec.py` →
`scripts/build_contracts.py`) and pinned by digest; a reviewed change is required.

### Explicit non-claims

* No formal anonymity, differential privacy, GDPR certification or “air-gap” claim.
* The host OS/administrator, Docker daemon and disk encryption are trusted. A
  compromised host can defeat local controls; container isolation is not a host
  security boundary.
* Allowed coarse features can still leak information in combination or across
  repeated disclosures; the budget/coarsening controls reduce but do not eliminate
  residual inference risk.
* The rc.4 public demo is **PASS (AC-11)** through an **ephemeral Cloudflare
  quick tunnel** (22 desktop/mobile screenshots; the URL is re-checked before
  announcement and is not durable). The **rc.4 60-second video is PASS
  (AC-12)**: public review, mobile playback and media checks passed, but the
  review page is another **ephemeral Quick Tunnel**, no YouTube upload was made,
  and owner visual/real-device review remains pending. The rc.3 video,
  screenshots and quick-tunnel acceptance are preserved as historical artifacts
  only and must not be presented as rc.4. All visitors share one synthetic
  workspace; there is no per-visitor isolation or session reset. Social-preview
  artwork exists under [`docs/social-preview/`](docs/social-preview/); owner
  review and GitHub upload remain pending. Replay/mock labels are always shown
  instead of implying live calls.
* The public GitHub repository is
  <https://github.com/SergeyGer/PrivateVault-CFO>; the rc.3 and rc.4 tags,
  documentation and evidence trees are published. The rc.4 tag is
  `v1.0.0-rc.4` (tested runtime/provenance commit `816a6e6`).

## Repository map

```
pvcfo/                 domain package: masking, ingestion, ledger, engine, privacy, gateway,
                       rag, advisor, audit, market, api, synthetic, benchmark, demo
services/              deployable entrypoints + Dockerfiles (api, masking-api, privacy-gateway)
apps/web/              React/TypeScript UI (Vite; built output served by the API)
policies/ schemas/     versioned YAML policies + JSON Schemas (generated from spec.py)
datasets/synthetic/    frozen corpus_v1 (README + manifest + 994 hashed files)
workflows/n8n/         sanitized Workflow A/C exports
infra/                 egress proxy, capture sink, port relay, firewall rules, postgres init
scripts/               bootstrap_n8n, n8n_smoke, seed_demo, run_benchmark, run_live_benchmark,
                       live_smoke, run_retrieval_eval, run_security_controls, verify_release,
                       acceptance_matrix, check_evidence_integrity, build_contracts
benchmarks/results/    frozen mock report, rc.3 live repeats, rc.4 RAG-HARD/Arm E outputs
evidence/<release>/    manifests, JUnit XML, metrics, sanitized logs, checksums
tests/                 unit, integration, security, e2e, benchmark, fixtures
docs/                  architecture, ADRs, threat model, privacy/DPIA, runbook, API, data model,
                       testing, traceability, benchmark, security, limitations, demo,
                       risk/retrieval/reasoning evaluations, screenshots, social artwork, video script
```

## Documentation

* [Architecture](docs/architecture.md) · [Data model](docs/data-model.md) · [ADRs](docs/adr/README.md)
* [Threat model](docs/threat-model.md) · [Privacy & DPIA](docs/privacy.md) · [Operations/retention](docs/operations.md)
* [API contract](docs/api-contract.md) · [Privacy gateway](docs/privacy-gateway.md) · [Ingestion](docs/ingestion.md)
* [Ledger & engine notes](docs/ledger-engine-notes.md) · [RAG](docs/rag.md) · [Synthetic corpus](docs/synthetic-corpus.md)
* [Benchmark](docs/benchmark.md) · [Live benchmark](docs/benchmark-live.md) · [Forecasting](docs/forecasting.md) · [Acceptance matrix](docs/acceptance-matrix.md)
* [Security testing](docs/security-testing.md) · [Testing](docs/testing.md)
* [Disclosure-risk evaluation](docs/risk-evaluation.md) · [Extended retrieval](docs/retrieval-extended.md) · [Reasoning benchmark](docs/reasoning.md)
* [Live benchmark repeats](docs/benchmark-live-repeats.md)
* [Traceability](docs/traceability.md) · [Known limitations](docs/known-limitations.md) · [Demo](docs/demo.md)
* [Screenshots](docs/screenshots/README.md) · [Wiki drafts](docs/wiki/Home.md)
* [Deployment](docs/deployment.md) · [Runbook](docs/runbook.md) · [n8n workflows](docs/n8n-workflows.md)
* [Video script](docs/video-script.md) · [Social preview](docs/social-preview.md) · [Licensing](docs/licensing.md)
* [Security policy](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

## Status and honest limitations

**Release decision:** `v1.0.0-rc.4` is a release candidate, **not `v1.0.0`**.
No `v1.0.0` tag or release is authorized; that requires separate explicit owner
approval. The final generated acceptance matrix (2026-12-25T13:52:29Z) shows
**12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN**; AC-11 passes on the rc.4 public demo
and AC-12 passes on the rc.4 video/public-review evidence, though the review
link is an ephemeral Quick Tunnel. Mandatory gates are separate:
**RAG-HARD-01 PASS**, **PV-1302-ARM-E PASS**, **NET-ENFORCE-01 PASS**,
**PV-1301-OPENROUTER-ZDR PASS**, **PV-1305-PROVENANCE PASS**. Provenance is
PASS: `tested_equals_committed=True`, worktree clean, clean-checkout 9/9 suites
on `816a6e6`, images 11/11 and models PASS, preserved rc.3 evidence PASS, 0
blockers; the final release commit adds only provenance/acceptance evidence and
documentation on top of `816a6e6` (no runtime changes). The only mandatory
release blocker is **PV-1301-OPENROUTER-ZDR**, plus the owner approvals listed
below. rc.4 made no new paid cloud calls and no GPU/hardware purchases; the
rc.3 live A–D/F repeats are retained as history.

* **Executed for rc.4:**
  * **RAG-HARD-01 (PASS):** frozen held-out 235 queries (177 answerable, 58
    unanswerable) plus a separate 58-question unanswerable set; BGE-M3 primary:
    Tx R@10 **1.000000**, Doc R@10 **0.994350**, Tx precision **0.988701**,
    Doc precision **0.985876**, unanswerable detection **1.000000**, false
    abstention **0.000000**, false citations on unanswerables **0**, cross-profile **0**,
    oracle **1.000000 (120/120)**; old nine 9/9 and expanded 58/58 detected.
    MiniLM/hashing identical final decisions. Evidence:
    `evidence/v1.0.0-rc.4/rag-hard/`; limitations include held-out authoring
    bias and three `FX Transfer` extra-citation queries.
  * **Arm E (PV-1302 PASS):** 3/3 repeats, 120/120 E and 120/120 F each;
    repeat 1 utility 0.89375 (CI 0.872917–0.914583), repeats 2/3 0.854167
    (CI 0.831250–0.875000), combined **0.867361** (CI 0.854167–0.879861),
    validity 0.469444, failures 0, outbound leakage 0, response leakage 192,
    p50/p95 50.99/109.38 s, 2.4332 tok/s pooled. 7B is a post-selection
    reference: 12 attempted, 9 complete, 3 `PROPOSAL_JSON_PARSE_ERROR`,
    utility 0.666667, validity 0.416667, p50 51.29 s, 3.1082 tok/s, RSS
    4907 MB. 3B remains selected. Evidence: `evidence/v1.0.0-rc.4/arm-e/`.
  * **Security (PV-1202):** ST-01–ST-16 **16/16 PASS**; N8N owner password
    rotated (fingerprints only); obsolete salt backup validated and removed;
    secret scan **190 findings, 0 real/suspected** (`.env`/`.git-token` ignored);
    active egress **107/107**, redirect **16/16**, isolated netns **8/8**;
    **host firewall not applied, no host change**. Evidence:
    `evidence/v1.0.0-rc.4/security/`.
  * **Public demo (AC-11 PASS):** rc.4 local and public acceptance completed;
    desktop + mobile, 22 screenshots, anonymous denial, session/CSRF isolation,
    allowed/blocked payload inspection, decision trace and benchmark/evidence
    checks, mock/replay labels; the public URL is an ephemeral Cloudflare quick
    tunnel. Evidence: `evidence/v1.0.0-rc.4/{public-demo,screenshots,e2e}/` and
    `docs/screenshots/rc4/`.
  * **rc.4 suites and benchmark:** `lint`, `static`, `unit`, `integration`,
    `security`, `e2e` and `benchmark` suites passed on the rc.4 worktree
    (2026-12-25); the mock/replay rerun is
    `benchmarks/results/20261225T062806Z` (A–F utility 1.0; not a live result).
    Evidence:
    `evidence/v1.0.0-rc.4/{lint,static,unit,integration,security,e2e,benchmark}/`.
  * **Historical rc.3/rc.2 evidence:** ingestion/decision-trace/fault-injection,
    three live A–D/F repeats, extended retrieval v2, risk gate and rc.3 demo
    media remain preserved under `evidence/v1.0.0-rc.3/` and
    `evidence/v1.0.0-rc.2/`; they are not relabelled as rc.4.
* **Remaining owner actions / limitations:**
  * **OpenRouter project-key ZDR (PV-1301 PASS):** signed owner evidence
    (2026-12-25T09:30:17.963Z; fingerprint `sha256:4e9022c98c4150c1`) verified
    read-only: `ready_for_closure` / `owner_attested_ready`; 18/18 checks pass or
    owner-attested; effective ZDR true all five, training disabled, exactly two
    models available via Azure, gateway key match; residual USD 0.01252510
    accepted as documented unresolved; account and key exclusive to PrivateVault
    CFO per owner; no account-wide ZDR claim. Remaining owner actions are visual
    acceptance, Social Preview upload, optional durable URLs/host firewall and
    the separate `v1.0.0` approval. See [visual acceptance](docs/visual-acceptance.md)
    and the [Release Readiness Report](docs/release-readiness-report.md).
  * **rc.4 video (AC-12 PASS; owner review/upload pending):** the 60-second
    video, mobile playback and public-review checks passed and the matrix records
    AC-12 PASS. The public review URL is an ephemeral Quick Tunnel; the durable
    deliverable is the GitHub-hosted MP4, with no YouTube upload. Owner
    visual/real-device review and Social Preview upload remain pending; do not
    present rc.3 media as rc.4.
  * **Provenance (PV-1305 PASS):** `evidence/v1.0.0-rc.4/provenance/` is
    final: tested runtime == commit `816a6e6`, worktree clean, clean-checkout
    suites 9/9 (lint, static, web_build, unit, integration, security,
    acceptance, benchmark_tests, rag), images 11/11 and models PASS, preserved
    rc.3 evidence PASS, 4 skipped tests explained, 0 blockers. The release tag
    commit adds only evidence/docs on top of `816a6e6`.
  * **Release approval:** explicit owner approval for any `v1.0.0` tag/release;
  draft notes in [docs/release-notes-v1.0.0.md](docs/release-notes-v1.0.0.md)
  (not released). Visual acceptance, Social Preview upload, optional
  public-evidence v2 sanitization and optional host firewall/durable URLs remain
  owner actions. **`v1.0.0` is not authorized.**
  * **Host firewall:** optional and not applied; requires explicit owner approval
    and a tested rollback before any host/global change.
  * **Retrieval residual:** RAG-HARD-01 passes, but the authoring-bias and
    `FX Transfer` extra-citation limitations remain; extended v2's 0/9
    unanswerable abstention remains historical. **Reasoning benchmark:** config
    exists, no results (NOT RUN). NFR-02 performance and NFR-03 coverage remain
    unmeasured; backups/restore/rotation are documented but not fully exercised.
* **CI and governance:** the GitHub Actions workflow fixes the unit job by
  installing tesseract and adds `security-controls` and `rag-gate` jobs. GitHub
  Issues [#1–#10](https://github.com/SergeyGer/PrivateVault-CFO/issues) and
  milestones track the workstreams; [issue #10](https://github.com/SergeyGer/PrivateVault-CFO/issues/10)
  is the rc.4 tracking issue. `main` branch protection is **enabled**: changes
  land only through pull requests with the seven required CI checks
  (`Python lint`, `Unit and property tests`, `Frontend typecheck and build`,
  `Schema, policy, secret and workflow scan`, `Integration tests (Qdrant service)`,
  `Security controls and privacy tests`, `RAG evidence gate and regression`),
  strict up-to-date branches, linear history, no force pushes/deletions and
  rules enforced for administrators. CI is green on the release and
  finalization commits; nightly job skipped on push. GitHub About topics are set
  (fintech, personal-finance, privacy-preserving, privacy-by-design,
  data-masking, data-governance, ai-governance, llm, rag, local-llm, ollama,
  qdrant, n8n, ocr, openrouter, cybersecurity, self-hosted and related tags).
* **Reference infrastructure:** a shared CPU-only VPS (12 vCPU AMD EPYC, 47 GiB
  RAM / 48 GB nominal, no GPU, AVX2) ran the live OpenRouter benchmark and Ollama
  measurements. Default shared-service Ollama CPU inference is slow; the rc.4
  Arm E selected model remains 3B. Fastembed ONNX multilingual MiniLM and
  hashing remain supported local paths; an ASUS NUC is retained only as an
  optional secondary reference platform. See [docs/rag.md](docs/rag.md) and
  [docs/known-limitations.md](docs/known-limitations.md).
* **Security hygiene:** `MASKING_SALT` was rotated in rc.3 and the obsolete
  old-salt backup was removed in rc.4 after validation; the exposed
  `N8N_OWNER_PASSWORD` was rotated in rc.4. Keep `.env` and `.git-token` ignored,
  untracked and out of history.
* **Scope:** single-user, read-only. No payment initiation, trading, custody, tax
  advice, live bank connectors or multi-tenant production hardening. Synthetic data
  only.

## License

Original code is licensed under the [Apache License 2.0](LICENSE). The synthetic
corpus is released under CC0-1.0; see [NOTICE](NOTICE) and
[docs/licensing.md](docs/licensing.md). n8n is a separate project under its own
Sustainable Use License; this repository does not redistribute n8n.
