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

**Release status:** `v1.0.0-rc.1` (release candidate). Live cloud (`DeepSeek`), a real
local Ollama model, container-level egress-firewall evidence and the public demo
deployment are **not** part of the executed evidence yet; the default hybrid provider
is a deterministic **mock/replay** provider, and mock live-status labels are shown
throughout the UI. See [Known limitations](docs/known-limitations.md) and
[testing](docs/testing.md).

## Screenshots (synthetic fixture / mock-replay demo data)

| Overview | Advisor preview | Privacy Inspector |
|---|---|---|
| ![Overview](docs/screenshots/02-overview-desktop.png) | ![Advisor preview](docs/screenshots/04-advisor-preview-desktop.png) | ![Privacy decision](docs/screenshots/07-privacy-decision-desktop.png) |

More desktop/mobile captures and the fixture manifest are in
[`docs/screenshots/`](docs/screenshots/README.md). The screenshots were captured
against the UI’s explicit dev fixture/mock mode, not against live provider traffic.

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
    GW -->|typed DTO only| PROVIDER["mock/replay or DeepSeek<br/>(allowlisted destination)"]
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
| Local AI & RAG | Deterministic offline hashing embeddings (384-dim; optional Ollama/fastembed plug-ins), Qdrant index with workspace filters and UUID5 idempotent points, masked text only, outbox indexing + retries, rebuild/verify manifest, hybrid lexical+metadata retrieval for month/merchant/category questions, deterministic merchant classification (+ optional local Ollama), recurring and anomaly detection. |
| Financial engine | 1/3/6/12-month forecast (seasonal-naive/trailing-median baseline; optional ETS when statsmodels is available), rolling-origin evaluation, deterministic Scenario Lab (income/expense shocks, planned purchase, FX shock, asset drawdown, rate change, combined STRESS; optional seeded Monte Carlo), portfolio allocation/FX exposure/concentration, goal feasibility, recurring and anomaly evaluation. Golden scenario oracle matches: baseline 12m EUR 50,400; stress m3 21,600 / m6 11,700 / m12 21,900. |
| Hybrid advisory | Typed intents (`spending_summary`, `recurring_payments`, `liquidity_forecast`, `goal_feasibility`, `fx_exposure`, `portfolio_scenario`), deterministic local answers with evidence and assumptions, `strict_hybrid` and `controlled_hybrid` DTO policies, band coarsening/rare-bucket suppression, digest-bound consent, preview/consent/run flow, fail-closed gateway with disclosure budget (5 distinct DTOs/24h, 30 requests), provider timeout/retry/circuit breaker, mock provider modes, typed proposal schema, deterministic validator (allocation sum 100 ±0.1, non-negative, reserve floor, concentration limit, target amounts recalculated locally), local fallback on denial/degradation/rejection. |
| Privacy & audit | Deterministic keyed masking tokens, encrypted 15-min token vault, exact outbound capture (24h TTL, redacted headers), hash-chained audit events with optional signed checkpoints and verification, tamper tests, 90-day audit metadata design, no raw payload persistence in n8n, CSP/no-third-party-assets UI. |
| Synthetic corpus (FR-18) | 10 profiles, 36 months max, 8,636 labelled transactions (EUR/USD/GBP/CHF), 925 documents (816 text statements, 23 scanned image-only statements, 66 receipts PDF+PNG, 20 CSV+mappings), 42 holdings, 30 goals, 193 recurring series, 20 anomaly labels, 144 advisory tasks (120 held-out test), 168 retrieval questions, 218 adversarial cases, frozen manifest with 994 file hashes. Generator is byte-deterministic. |
| UI | React 19 + TypeScript + Vite, no external fonts/scripts/analytics; seven screens (Overview, Documents, Advisor, Scenario Lab, Privacy Inspector, Benchmark & Security Lab, Audit Trail) + login; desktop and mobile; synthetic/demo badges; accessible SVG charts; fixture/mock preview mode. |
| Ops & tooling | Docker Compose profiles/overrides (`local`, `hybrid`, `demo`, `test`), internal networks + localhost port relay, isolated gateway image, egress-proxy allowlist service, capture-sink, n8n workflow exports (Workflow A ingestion, Workflow C advisory), bootstrap/smoke scripts, CI workflow, Makefile, evidence/release verification helpers. |
| Benchmark & security lab | A–F privacy–utility arms over frozen test tasks, canary/leakage accounting, arm utility rubric, forecast rolling-origin report, retrieval evaluation, ST-01..ST-16 control matrix. See [docs/benchmark.md](docs/benchmark.md) and [docs/security-testing.md](docs/security-testing.md). |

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

`PVC_FO_LIVE_CLOUD_ENABLED=true` plus a real `DEEPSEEK_API_KEY` is required before a 
live provider call is possible; it is **not** enabled by default and live evidence is
currently **BLOCKED** (no key in this environment). With live disabled, every hybrid
panel is visibly labelled `mock/replay`.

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
scripts/               bootstrap_n8n, n8n_smoke, seed_demo, run_benchmark, run_security_controls,
                       verify_release, build_contracts
benchmarks/results/    frozen benchmark report + raw synthetic outputs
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
* [Benchmark](docs/benchmark.md) · [Security testing](docs/security-testing.md) · [Testing](docs/testing.md)
* [Traceability](docs/traceability.md) · [Known limitations](docs/known-limitations.md) · [Demo](docs/demo.md)
* [Deployment](docs/deployment.md) · [Runbook](docs/runbook.md) · [n8n workflows](docs/n8n-workflows.md)
* [Video script](docs/video-script.md) · [Social preview](docs/social-preview.md) · [Licensing](docs/licensing.md)
* [Security policy](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

## Status and honest limitations

* **Executed on 2026-12-22 against the full local Compose stack:**
  * **441** unit/property/contract tests passed (201 s); **29** integration tests
    passed, 1 skipped (Qdrant, egress-proxy, workflow tests).
  * Synthetic P10 ingestion through the real API pipeline (100 documents, 955
    transactions, 11 recurring items, all statements reconciled and indexed), the
    golden scenario oracle (baseline 50,400; stress m3 21,600 / m6 11,700 / m12
    21,900), local + strict-hybrid runs against the **mock/replay** provider, the
    exact typed DTO, gateway consent/capture, hash-chained audit and egress matrix.
  * n8n Workflow A and C webhooks smoke-tested end to end.
  * **Playwright E2E 10/10 passed** against `http://127.0.0.1:8000` on the
    rebuilt Compose stack (desktop + mobile; hybrid preview stops before egress;
    no uploads/approvals/revocations in tests).
  * **Security lab 16/16 PASS** (ST-01…ST-16), including the read-only Docker/proxy
    egress matrix. No active direct-egress probes or host firewall rules were
    applied.
  * **Frozen mock/replay benchmark** (120 tasks, P09/P10): all arms A–F utility 1.0
    (deterministic ceiling; arm A leaks 2,820 canary/PII events, arms B–F 0);
    transaction retrieval recall@10 **1.00**, citation precision **0.5569** over
    120/120 queries; document retrieval **NOT_RUN**; forecast baseline retained
    (MAE 70,984 minor, WAPE 0.3177, coverage 0.8011; ETS worse).
* **NOT RUN / BLOCKED in this environment:** live DeepSeek call and live
  pricing/model-digest evidence (**AC-09 live BLOCKED**; mock ceiling only), a real
  local Ollama model (no Ollama runtime/model provisioned), document-level
  retrieval recall (benchmark workspaces have no Document rows unless seeded via
  `--profile-db`), active direct-egress probes and host firewall rules, public demo
  deployment, 60-second video and Social Preview artwork. All seven release-gate
  suites (lint, static, unit, integration, security, e2e, benchmark) passed and
  are recorded under [`evidence/v1.0.0-rc.1/`](evidence/v1.0.0-rc.1/manifest.json);
  they were executed in separate `verify_release` invocations and aggregated by
  `scripts/assemble_evidence.py` (a single `--suite all` invocation was not used).
  Benchmark-only retrieval and live evidence are recorded only where the runs
  above produced them. See [docs/known-limitations.md](docs/known-limitations.md)
  and [docs/testing.md](docs/testing.md) for the exact status table.
* **Scope:** single-user, read-only. No payment initiation, trading, custody, tax
  advice, live bank connectors or multi-tenant production hardening. Synthetic data
  only.

## License

Original code is licensed under the [Apache License 2.0](LICENSE). The synthetic
corpus is released under CC0-1.0; see [NOTICE](NOTICE) and
[docs/licensing.md](docs/licensing.md). n8n is a separate project under its own
Sustainable Use License; this repository does not redistribute n8n.
