# PrivateVault CFO

**Local-first, privacy-preserving personal CFO.** A read-only reference platform for
reconciled multi-currency finances, deterministic forecasting and scenarios, local
RAG, and *auditable* hybrid AI: a separate Financial Privacy Gateway permits only
typed, coarse features — never raw statements, identifiers, merchant text or exact
balances — and fails closed when policy, consent, schema or destination checks do
not pass.

> **AI proposes. Code verifies. Privacy policies enforce.**
>
> This repository contains a synthetic-data-only reference implementation. No real
> financial records, credentials or personal identifiers are included. It is a
> demonstrator of controls, not a certified banking system, a regulated advisor, or
> a guarantee of anonymity.

**Release status:** `v1.0.0-rc.2` (release candidate; **not** `v1.0.0`). rc.2 adds
an OpenRouter provider path with gateway-only key isolation, a live 120-task
privacy–utility benchmark, active per-container egress checks, and a real local
ONNX embedding path. The live six-intent smoke passed 6/6 and **AC-09 passes on the
live benchmark**; **AC-10 remains blocked** because the real local-LLM arm (E) did
not complete. The host firewall is not applied, and the public demo (`AC-11`),
60-second video (`AC-12`) and social artwork are still pending. The default hybrid
provider remains deterministic **mock/replay**; cloud is disabled by default. See
[Known limitations](docs/known-limitations.md) and [testing](docs/testing.md).

## Screenshots (synthetic fixture / mock-replay demo data)

| Overview | Advisor preview | Privacy Inspector |
|---|---|---|
| ![Overview](docs/screenshots/02-overview-desktop.png) | ![Advisor preview](docs/screenshots/04-advisor-preview-desktop.png) | ![Privacy decision](docs/screenshots/07-privacy-decision-desktop.png) |

More desktop/mobile captures and the fixture manifest are in
[`docs/screenshots/`](docs/screenshots/README.md). The screenshots are **rc.1**
dev fixture/mock stills, not rc.2 real-stack evidence and not live provider
traffic; no rc.2 screenshot set exists yet.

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
  outbound body. See [docs/privacy-gateway.md](docs/privacy-gateway.md).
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
| Local AI & RAG | Deterministic offline hashing embeddings (384-dim) retained as fallback; optional fastembed ONNX path (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 384-d) and an Ollama embed provider. Qdrant index with workspace filters and UUID5 idempotent points, masked text only, outbox indexing + retries, rebuild/verify manifest, semantic+lexical reranked retrieval, deterministic merchant classification (+ optional local Ollama), recurring and anomaly detection. On the rc.2 P09/P10 retrieval evaluation fastembed MiniLM, hashing and a dedicated tuned local Ollama `bge-m3` run each achieved transaction and document Recall@10 1.0 / citation precision 1.0 with 0 cross-profile violations (120 transaction and 120 document questions; scanned statements and receipts not seeded; bge expected-set document recall 0.9417). Local 7B chat is still too slow for the benchmark (0.785 tok/s tuned), so arm E remains blocked. |
| Financial engine | 1/3/6/12-month forecast (seasonal-naive/trailing-median baseline; optional ETS when statsmodels is available), rolling-origin evaluation, deterministic Scenario Lab (income/expense shocks, planned purchase, FX shock, asset drawdown, rate change, combined STRESS; optional seeded Monte Carlo), portfolio allocation/FX exposure/concentration, goal feasibility, recurring and anomaly evaluation. Golden scenario oracle matches: baseline 12m EUR 50,400; stress m3 21,600 / m6 11,700 / m12 21,900. |
| Local-first routing (PV-1106) | Deterministic routes `sql`/`ledger_query`, `engine`, `local_rag`; cloud only for `liquidity_forecast`, `goal_feasibility` and `portfolio_scenario` under explicit hybrid+consent, and never in `local_only`. Routes appear in preview/run/audit; `GET /v1/advisor/routing` and `POST /v1/advisor/route`; routing eval 144/144 (test 120/120) and 120/120 advisory numeric oracle agreement. |
| Hybrid advisory | Typed intents (`spending_summary`, `recurring_payments`, `liquidity_forecast`, `goal_feasibility`, `fx_exposure`, `portfolio_scenario`), deterministic local answers with evidence and assumptions, `strict_hybrid` and `controlled_hybrid` DTO policies, band coarsening/rare-bucket suppression, digest-bound consent, preview/consent/run flow, fail-closed gateway with disclosure budget (5 distinct DTOs/24h, 30 requests), provider timeout/retry/circuit breaker, mock provider modes, typed proposal schema, deterministic validator (allocation sum 100 ±0.1, non-negative, reserve floor, concentration limit, target amounts recalculated locally), local fallback on denial/degradation/rejection. |
| Cloud provider path (PV-1103) | OpenRouter is the hybrid default (mock/replay remains default and DeepSeek direct is preserved). Explicit model/provider allowlists (`openai/gpt-4.1-mini`, `openai/gpt-4.1-nano`; provider `azure`), ZDR + `data_collection=deny` + `allow_fallbacks=false` + `require_parameters=true`, no model fallback, native strict JSON-schema structured outputs, local validation, timeout/retry/circuit. The OpenRouter key is injected only into `privacy-gateway`; audit records actual provider/model, `model_config`, usage, cost, latency and request/response digests. OpenRouter account/guardrail must be ZDR-only with Safety Retention excluded. Live cloud stays disabled by default. |
| Privacy & audit | Deterministic keyed masking tokens, encrypted 15-min token vault, exact outbound capture (24h TTL, redacted headers), hash-chained audit events with optional signed checkpoints and verification, tamper tests, 90-day audit metadata design, no raw payload persistence in n8n, CSP/no-third-party-assets UI. |
| Synthetic corpus (FR-18) | 10 profiles, 36 months max, 8,636 labelled transactions (EUR/USD/GBP/CHF), 925 documents (816 text statements, 23 scanned image-only statements, 66 receipts PDF+PNG, 20 CSV+mappings), 42 holdings, 30 goals, 193 recurring series, 20 anomaly labels, 144 advisory tasks (120 held-out test), 168 retrieval questions, 218 adversarial cases, frozen manifest with 994 file hashes. Generator is byte-deterministic. |
| UI | React 19 + TypeScript + Vite, no external fonts/scripts/analytics; seven screens (Overview, Documents, Advisor, Scenario Lab, Privacy Inspector, Benchmark & Security Lab, Audit Trail) + login; desktop and mobile; synthetic/demo badges; accessible SVG charts; fixture/mock preview mode. |
| Ops & tooling | Docker Compose profiles/overrides (`local`, `hybrid`, `demo`, `test`), internal networks + localhost port relay, isolated gateway image, egress-proxy allowlist service (OpenRouter/DeepSeek/ECB destinations, source-restricted to gateway and API), capture-sink, market adapter through the proxy, n8n workflow exports (Workflow A ingestion, Workflow C advisory), bootstrap/smoke scripts, CI workflow, Makefile, evidence/release verification helpers. Active egress matrix: 107/107 checks pass from all six private services; host firewall remains optional and unapplied. |
| Benchmark & security lab | A–F privacy–utility arms over frozen test tasks, a separate live benchmark (A–D + F complete; arm E blocked), canary/leakage accounting, OCR/classification/routing/forecast reports, retrieval evaluation, ST-01..ST-16 control matrix with active ST-09. See [docs/benchmark.md](docs/benchmark.md), [docs/benchmark-live.md](docs/benchmark-live.md) and [docs/security-testing.md](docs/security-testing.md). |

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
# ZDR-only account/guardrail required; prompt logging and Safety Retention stay off.
```

The OpenRouter key is passed only to `privacy-gateway`; the API/advisor process can
route to the destination but never receives the key. The gateway validates the key,
allowlists, ZDR/data-collection flags and structured-output capability before egress,
and fails closed on misconfiguration. The OpenRouter account/guardrail itself must
be set to **ZDR only** (Safety Retention excluded); request-level `zdr` follows that
account setting. DeepSeek direct remains selectable with
`PVC_FO_HYBRID_CLOUD_PROVIDER=deepseek` and `DEEPSEEK_API_KEY`. Cloud remains
disabled by default. The rc.2 six-intent live smoke (OpenRouter →
`openai/gpt-4.1-mini`, Azure, `strict_hybrid`, synthetic P10) is recorded under
[`evidence/v1.0.0-rc.2/live-smoke/`](evidence/v1.0.0-rc.2/live-smoke/README.md):
6/6 intents `RESPONSE_VALIDATED`, provider cost **$0.02168**. The production
5-distinct-DTO/24h budget was not changed; the sixth intent was first denied with
`DISCLOSURE_BUDGET_EXCEEDED`, then the test gateway disclosure rows were cleared
and that intent rerun. ST-11 continues to verify the 5-DTO limit independently.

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
`num_ctx=1024`, `num_batch=384`, resumable 4-server pool) did complete the real
`bge-m3` P09/P10 retrieval evaluation: transaction and document Recall@10 1.0 /
citation precision 1.0, expected-set document recall 0.9417, 0 cross-profile
violations, 2361 points. Local 7B chat reached ~0.785 tok/s with tuned options;
that remains too slow for a 120-task benchmark arm, so E is **blocked** and no
local-LLM benchmark utility is claimed. See
[`evidence/v1.0.0-rc.2/retrieval/retrieval_eval_bge_m3.json`](evidence/v1.0.0-rc.2/retrieval/retrieval_eval_bge_m3.json).

### Egress and market data

The hybrid/test profiles start `egress-proxy`; only the privacy-gateway and the API
(market adapter) may use it, and only for allowlisted destinations
(`api.deepseek.com`, `openrouter.ai`, `www.ecb.europa.eu`). The rc.2 active matrix
passed **107/107 checks** (17 read-only + 90 active) from all six private services:
direct DNS/HTTPS/IP/IPv6 denied, proxy CONNECT denied for non-allowlisted hosts,
source restriction enforced, allowlisted gateway/ECB paths reachable only via the
proxy, redirect follow-up denied, and an isolated nftables namespace test 8/8.
**The host firewall is not applied**; enforcement on this host is Docker network
isolation plus the proxy's allowlist and source restriction. The market adapter's
ECB refresh uses the proxy in hybrid mode; fixture remains the default.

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
   never reach the provider; provider outages degrade locally without broadening
   disclosure.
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
* The public demo and video/social-preview assets are not published in this
  environment. Replay/mock labels are always shown instead of implying live calls.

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
benchmarks/results/    frozen mock benchmark report + separate rc.2 live run(s) and raw outputs
evidence/<release>/    manifests, JUnit XML, metrics, sanitized logs, checksums
tests/                 unit, integration, security, e2e, benchmark, fixtures
docs/                  architecture, ADRs, threat model, privacy/DPIA, runbook, API, data model,
                       testing, traceability, benchmark, security, limitations, demo, video script
```

## Documentation

* [Architecture](docs/architecture.md) · [Data model](docs/data-model.md) · [ADRs](docs/adr/README.md)
* [Threat model](docs/threat-model.md) · [Privacy & DPIA](docs/privacy.md) · [Operations/retention](docs/operations.md)
* [API contract](docs/api-contract.md) · [Privacy gateway](docs/privacy-gateway.md) · [Ingestion](docs/ingestion.md)
* [Ledger & engine notes](docs/ledger-engine-notes.md) · [RAG](docs/rag.md) · [Synthetic corpus](docs/synthetic-corpus.md)
* [Benchmark](docs/benchmark.md) · [Live benchmark](docs/benchmark-live.md) · [Forecasting](docs/forecasting.md) · [Acceptance matrix](docs/acceptance-matrix.md)
* [Security testing](docs/security-testing.md) · [Testing](docs/testing.md)
* [Traceability](docs/traceability.md) · [Known limitations](docs/known-limitations.md) · [Demo](docs/demo.md)
* [Deployment](docs/deployment.md) · [Runbook](docs/runbook.md) · [n8n workflows](docs/n8n-workflows.md)
* [Video script](docs/video-script.md) · [Social preview](docs/social-preview.md) · [Licensing](docs/licensing.md)
* [Security policy](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

## Status and honest limitations

**Release decision:** `v1.0.0-rc.2` is a remediation release candidate, **not
`v1.0.0`**. The mandatory local-LLM benchmark (arm E / AC-10) and the public
demo/video/social deliverables (AC-11/AC-12) remain open. The host firewall is not
applied.

* **Executed for rc.2:**
  * **Live six-intent smoke** (OpenRouter → `openai/gpt-4.1-mini`, Azure,
    `strict_hybrid`, synthetic P10): **6/6** intents `RESPONSE_VALIDATED`, provider
    cost **$0.02168**. The production 5-distinct-DTO/24h budget was unchanged: the
    first five intents passed, the sixth was correctly denied, the test gateway
    disclosure rows were cleared and only that intent was rerun. ST-11 independently
    verifies 5 allowed / 6th denied / reuse.
  * **Live privacy–utility benchmark** (120 frozen tasks, P09/P10,
    `openai/gpt-4.1-nano`, Azure/ZDR): A coverage 120/120 and utility **0.9896**
    (95% CI 0.9792–0.9979), B 120/120 and 0.9854, C/D/F 120/120 and 1.0. Arm E
    (real local LLM) is **0/120, blocked**: the local-model availability probe
    timed out and a prior E attempt is preserved (no local-LLM utility claimed). Leakage: A 2,820
    events, B/C/D/F 0 (E not measured). Invalid proposals: A 5, B 7, C/D/F 0. Spend **$1.400420 of
    $5.00**. **AC-09 PASS** (D utility 1.0 ≥ 90% of A 0.9896; ratio 1.0105; 120
    paired tasks); **AC-10 BLOCKED** by incomplete arm E.
  * **Security lab 16/16 PASS**, with ST-09 now running the active egress matrix:
    **107/107 checks** (17 read-only + 90 active). Host firewall rules were not
    applied; isolated nftables namespace test 8/8.
  * **OCR** across all 23 scanned statements / 306 rows, 0 failures: amount+currency,
    dates, counterparty/description 100%; reference and row-exact 98.37%; mean OCR
    confidence 0.944; held-out P09/P10 monetary extract 158/158. **Classification**
    on P09/P10 n=1,933: accuracy 1.0, macro-F1 1.0, coverage 1.0.
  * **Retrieval** (P09/P10, 120 transaction and 120 document questions evaluated
    independently, text statements only): fastembed multilingual MiniLM and the
    hashing baseline both reached Recall@10 **1.0** / citation precision **1.0**;
    cross-profile violations **0**. Scanned statements and receipts were not seeded.
  * **Routing/forecast**: 144/144 advisory tasks routed exactly (test split
    120/120); 120/120 advisory numeric oracle agreement; forecast baseline MAE
    **70,984 EUR cents**, WAPE 0.3177, empirical coverage 0.8011 at nominal 0.80;
    deterministic scenario oracle 5/5. Non-EUR and statistical by-scenario
    forecasts are `NOT_RUN`.
  * rc.1 evidence remains valid where not superseded, including E2E 10/10 and the
    frozen mock/replay benchmark. Its mock/replay results are not reused as rc.2
    live results.
* **NOT RUN / BLOCKED / pending:** the host firewall is not applied (the active
  egress matrix improved AC-05 evidence; host firewall still not applied); real local LLM arm E and the mandatory
  local-LLM benchmark; public demo deployment and public browser acceptance
  (AC-11); 60-second video (AC-12) and social-preview artwork; rc.2 real-stack
  screenshots; non-EUR and statistical by-scenario forecast accuracy; scanned/
  receipt document retrieval coverage; full receipt-OCR accuracy; final rc.2
  suite bundles/aggregate. The latest generated acceptance matrix
  ([docs/acceptance-matrix.md](docs/acceptance-matrix.md)) includes the live
  benchmark and active-egress evidence; it is regenerated after final suites,
  so use the latest generated matrix rather than stale PASS/FAIL counts.
* **Reference infrastructure:** a shared CPU-only VPS (12 vCPU AMD EPYC, 47 GiB
  RAM / 48 GB nominal, no GPU, AVX2) ran the live OpenRouter benchmark and Ollama measurements.
  Default shared-service Ollama CPU inference is slow; a dedicated tuned local
  Ollama instance completed the real bge-m3 retrieval evaluation, while 7B chat
  remains too slow for benchmark arm E. Fastembed ONNX multilingual MiniLM and
  hashing are also supported local paths; an ASUS NUC is retained only as an
  optional secondary reference platform. See [docs/local AI notes](docs/rag.md#9-limitations-and-test-status).
* **Security hygiene:** `MASKING_SALT` was transiently visible in one tool output
  during this cycle (not in evidence). Rotate it before any public release.
* **Scope:** single-user, read-only. No payment initiation, trading, custody, tax
  advice, live bank connectors or multi-tenant production hardening. Synthetic data
  only.

## License

Original code is licensed under the [Apache License 2.0](LICENSE). The synthetic
corpus is released under CC0-1.0; see [NOTICE](NOTICE) and
[docs/licensing.md](docs/licensing.md). n8n is a separate project under its own
Sustainable Use License; this repository does not redistribute n8n.
