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

**Release status:** `v1.0.0-rc.3` (release candidate; **not** `v1.0.0`; package
metadata reports `1.0.0rc3`). Public repository:
<https://github.com/SergeyGer/PrivateVault-CFO>; release commit **`f85f943`**,
tag **`v1.0.0-rc.3`**. Evidence manifests were generated from the same dirty
worktree before that commit and therefore record base commit
`86a74f7e24218f10043d794e78651232190a018e` with `dirty=true`; the release commit
adds the evidence and docs without changing the tested runtime code. The wiki is
published at <https://github.com/SergeyGer/PrivateVault-CFO/wiki>. rc.3 adds executed ingestion, decision-trace and
fault-injection acceptance, a frozen high-risk disclosure gate, three live
benchmark repeats, extended OCR-aware retrieval v2, real-stack demo screenshots,
masking-salt rotation and security remediation. The **latest generated acceptance
matrix** at the time of writing records **12 PASS, 0 FAIL,
0 BLOCKED, 0 NOT RUN**; it is regenerated as final evidence lands, so use
[docs/acceptance-matrix.md](docs/acceptance-matrix.md) rather than this sentence
for current counts. **AC-10** is recorded PASS on the independent
re-identification/disclosure-risk evidence; the Arm E local-LLM run has repeat 1
complete (120/120 tasks; mean utility 0.8938, 95% CI 0.8729–0.9146) but only 1/3
repeats and the 7B dev pilot is not completed; it is reported separately under
PV-1204 and blocks the final release. **AC-11** passes public desktop/mobile acceptance through an
**ephemeral Cloudflare quick tunnel**; this is not a durable deployment.
**AC-12** passes on the produced and verified 60-second video (60.000 s, 1920x1080
H.264/AAC, English TTS voiceover, soft English captions, final repository URL;
the public review page was an ephemeral quick tunnel and the durable link is the
GitHub-hosted MP4). The OpenRouter **account/ZDR verification is
still FAIL/BLOCKED** (management key absent; observed account flags are not
ZDR-only), the host firewall is not applied, and the owner must rotate the
N8N owner password and complete the OpenRouter account actions. The default
hybrid provider remains deterministic **mock/replay**; cloud is disabled by
default. See [Known limitations](docs/known-limitations.md) and
[testing](docs/testing.md).

## Screenshots (real isolated synthetic demo, rc.3)

| Overview | Privacy Inspector (allowed) | Privacy Inspector (blocked) |
|---|---|---|
| ![Overview](docs/screenshots/rc3/02-overview-desktop.png) | ![Allowed decision](docs/screenshots/rc3/06-privacy-allowed-desktop.png) | ![Blocked decision](docs/screenshots/rc3/07-privacy-blocked-desktop.png) |

The **rc.3** set contains 22 desktop/mobile PNGs captured from the real isolated
`pvcfo-demo` Compose stack at `127.0.0.1:28000` using the synthetic P10 profile,
`mock/replay`, demo-mode and synthetic-data labels. Local desktop/mobile
acceptance passed (`evidence/v1.0.0-rc.3/screenshots/local-acceptance.json`), and
public acceptance passed through an ephemeral Cloudflare quick tunnel
(`evidence/v1.0.0-rc.3/public-demo/acceptance.json`, 22 screenshots, 14 curl
checks); AC-11 is PASS but the URL is not durable. Captions,
provenance and limitations: [`docs/screenshots/rc3/README.md`](docs/screenshots/rc3/README.md)
and [`docs/screenshots/README.md`](docs/screenshots/README.md). The older **rc.1**
dev-mock stills remain as UI reference and are not evidence; no live provider
traffic is depicted.

## Public artifacts

Everything below is synthetic data or mock/replay evidence; no real banking data,
live-provider traffic or production certification is claimed. The demo and video
review URLs are **ephemeral Cloudflare quick tunnels** and must be re-checked
before any external announcement.

* **Public synthetic demo (AC-11, ephemeral):**
  <https://soonest-locale-path-robertson.trycloudflare.com> — isolated
  `pvcfo-demo` Compose project, local-only, mock/replay, demo-mode guarded; the
  synthetic demo login is documented in [`docs/demo.md`](docs/demo.md).
* **Screenshots (AC-11):** 22 real-application images at 1440×900 desktop and
  390×844 mobile from the isolated demo, starting at
  [`docs/screenshots/rc3/README.md`](docs/screenshots/rc3/README.md); evidence
  under `evidence/v1.0.0-rc.3/screenshots/`.
* **60-second video (AC-12):**
  [`docs/video/privatevault-cfo-60s.mp4`](docs/video/privatevault-cfo-60s.mp4) —
  60.000 s, 1920×1080, H.264/AAC, English voiceover + SRT/WebVTT/embedded
  captions; poster, review page and source script in [`docs/video/`](docs/video/)
  and [`docs/video-script.md`](docs/video-script.md). Temporary public review
  page (ephemeral): <https://answering-metallica-toronto-dust.trycloudflare.com/>.
  Evidence, manifest and checksums: `evidence/v1.0.0-rc.3/video/`.
* **Social Preview artwork:** [`docs/social-preview/`](docs/social-preview/)
  (1280×640 PNG, 2× export, 640×320 feed check, SVG, alt text, upload
  instructions); GitHub upload is an owner action and has not been performed.
* **Acceptance evidence:** [`evidence/v1.0.0-rc.3/`](evidence/v1.0.0-rc.3/) and
  the generated [`docs/acceptance-matrix.md`](docs/acceptance-matrix.md)
  (**12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN**; the Release decision still records
  the OpenRouter ZDR and Arm E blockers, so `v1.0.0` is not authorized).
* **Known limitations:** [`docs/known-limitations.md`](docs/known-limitations.md).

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
| Local AI & RAG | Deterministic offline hashing embeddings (384-dim) retained as fallback; optional fastembed ONNX path (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 384-d) and an Ollama embed provider. Qdrant index with workspace filters and UUID5 idempotent points, masked text only, outbox indexing + retries, rebuild/verify manifest, semantic+lexical reranked retrieval, deterministic merchant classification (+ optional local Ollama), recurring and anomaly detection. The rc.2 text-only benchmark reached Recall@10 1.0 for all three embedders. **rc.3 extended retrieval v2** adds 60 queries (180 total: 16 multilingual, 16 paraphrase, 14 receipt, 5 scanned-statement, 9 unanswerable) and seeds **203 documents / 448 chunks** including all 5 scans and 14 receipts with 0 skipped. Results are lower: best bge-m3 transaction/doc Recall@10 0.9883/0.9942, expected recall 0.9766/0.9912, citation precision **0.8407/0.8417**; MiniLM 0.9474/0.9591; hashing 0.8772/0.9708. All providers abstained on **0/9** unanswerable questions and falsely cited on **9/9**; base 120 questions remain 1.0/1.0/1.0. See [docs/retrieval-extended.md](docs/retrieval-extended.md). |
| Financial engine | 1/3/6/12-month forecast (seasonal-naive/trailing-median baseline; optional ETS when statsmodels is available), rolling-origin evaluation, deterministic Scenario Lab (income/expense shocks, planned purchase, FX shock, asset drawdown, rate change, combined STRESS; optional seeded Monte Carlo), portfolio allocation/FX exposure/concentration, goal feasibility, recurring and anomaly evaluation. Golden scenario oracle matches: baseline 12m EUR 50,400; stress m3 21,600 / m6 11,700 / m12 21,900. |
| Local-first routing (PV-1106) | Deterministic routes `sql`/`ledger_query`, `engine`, `local_rag`; cloud only for `liquidity_forecast`, `goal_feasibility` and `portfolio_scenario` under explicit hybrid+consent, and never in `local_only`. Routes appear in preview/run/audit; `GET /v1/advisor/routing` and `POST /v1/advisor/route`; routing eval 144/144 (test 120/120) and 120/120 advisory numeric oracle agreement. |
| Hybrid advisory | Typed intents (`spending_summary`, `recurring_payments`, `liquidity_forecast`, `goal_feasibility`, `fx_exposure`, `portfolio_scenario`), deterministic local answers with evidence and assumptions, `strict_hybrid` and `controlled_hybrid` DTO policies, band coarsening/rare-bucket suppression, digest-bound consent, preview/consent/run flow, fail-closed gateway with disclosure budget (5 distinct DTOs/24h, 30 requests), provider timeout/retry/circuit breaker, mock provider modes, typed proposal schema, deterministic validator (allocation sum 100 ±0.1, non-negative, reserve floor, concentration limit, target amounts recalculated locally), local fallback on denial/degradation/rejection. |
| Disclosure-risk gate (PV-1203) | Frozen `pv-risk-v1` thresholds (config SHA-256 `ce397c05…`, frozen 2026-12-24T12:46:10Z) evaluated by `pvcfo/privacy/risk.py`; compiler hook and gateway deny-before-budget with audit records. Held-out 16/16 high-risk combinations denied (4/4 each known-anchor, narrow-band+anchor, differencing, linkability), 17/17 ordinary allowed, 0 false denials, `policy_relaxed=false`, audit chain valid. Known-anchor approved mean reconstruction error 3.0087 pp vs ST-11 baseline 3.7589 pp; linkability top-1 0.3333 after gate (0.4348 baseline, 0.5217 before); 10 concurrent budget requests → 5 allowed/5 denied, overspend 0; restart preserved the budget; mock arm D utility 1.0 before/after. **Policy heuristic, not anonymity/DP proof.** See [docs/risk-evaluation.md](docs/risk-evaluation.md). |
| Cloud provider path (PV-1103) | OpenRouter is the hybrid default (mock/replay remains default and DeepSeek direct is preserved). Explicit model/provider allowlists (`openai/gpt-4.1-mini`, `openai/gpt-4.1-nano`; provider `azure`), ZDR + `data_collection=deny` + `allow_fallbacks=false` + `require_parameters=true`, no model fallback, native strict JSON-schema structured outputs, local validation, timeout/retry/circuit. The OpenRouter key is injected only into `privacy-gateway`; audit records actual provider/model, `model_config`, usage, cost, latency and request/response digests. **rc.3 OpenRouter account verification is FAIL/BLOCKED:** the per-request config passes, but `OPENROUTER_MANAGEMENT_KEY` is absent and the account key info reports `zdr_required=false` and `free_model_training_disabled=false`; no ZDR-only claim is made until the owner completes the documented actions. Live cloud stays disabled by default. |
| Privacy & audit | Deterministic keyed masking tokens, encrypted 15-min token vault, exact outbound capture (24h TTL, redacted headers), hash-chained audit events with optional signed checkpoints and verification, tamper tests, 90-day audit metadata design, no raw payload persistence in n8n, CSP/no-third-party-assets UI. |
| Synthetic corpus (FR-18) | 10 profiles, 36 months max, 8,636 labelled transactions (EUR/USD/GBP/CHF), 925 documents (816 text statements, 23 scanned image-only statements, 66 receipts PDF+PNG, 20 CSV+mappings), 42 holdings, 30 goals, 193 recurring series, 20 anomaly labels, 144 advisory tasks (120 held-out test), 168 retrieval questions, 218 adversarial cases, frozen manifest with 994 file hashes. Generator is byte-deterministic. |
| UI | React 19 + TypeScript + Vite, no external fonts/scripts/analytics; seven screens (Overview, Documents, Advisor, Scenario Lab, Privacy Inspector, Benchmark & Security Lab, Audit Trail) + login; desktop and mobile; synthetic/demo badges; accessible SVG charts; fixture/mock preview mode. |
| Ops & tooling | Docker Compose profiles/overrides (`local`, `hybrid`, `demo`, `test`), internal networks + localhost port relay, isolated gateway image, egress-proxy allowlist service (OpenRouter/DeepSeek/ECB destinations, source-restricted to gateway and API), capture-sink, market adapter through the proxy, n8n workflow exports (Workflow A ingestion, Workflow C advisory), bootstrap/smoke scripts, CI workflow, Makefile, evidence/release verification helpers. Active egress matrix: **107/107** checks pass from all six private services; redirect lab 16/16; isolated nftables netns 8/8; **host firewall remains optional and unapplied**. rc.3 rotated `MASKING_SALT` (fingerprint `033db5b2b7c5d3d8` → `50205bab5ed7b0dd`, services recreated, 101 docs/210 chunks remasked, Qdrant 1,165 points verified, audit chain valid 403→405); the final secret scan classified 126 findings as placeholders/tests/synthetic and **0 real/suspected**. |
| Benchmark & security lab | A–F privacy–utility arms over frozen test tasks; rc.3 **three complete live repeats** (A–D+F, AC-09 PASS in all 3; documented spend $4.15282928 of $5; account residual $0.01252510); arm E repeat 1 complete (3B selected on dev at utility 0.9167; 120/120 held-out, utility 0.8938, validity 0.575, p50 55.6 s; 1/3 repeats; 7B dev pilot not completed); canary/leakage accounting with as-run and current-detector rescan reported; OCR/classification/routing/forecast reports; extended retrieval v2; ST-01..ST-16 control matrix (16/16 PASS, ST-09 active 107/107); risk gate. See [docs/benchmark.md](docs/benchmark.md), [docs/benchmark-live.md](docs/benchmark-live.md), [docs/benchmark-live-repeats.md](docs/benchmark-live-repeats.md), [docs/security-testing.md](docs/security-testing.md) and [docs/risk-evaluation.md](docs/risk-evaluation.md). |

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

> **OpenRouter account action required (rc.3).** The per-request configuration
> passes, but the account check is **FAIL/BLOCKED**: `OPENROUTER_MANAGEMENT_KEY`
> is absent and the non-management key info reports `zdr_required=false` and
> `free_model_training_disabled=false`. Do not claim ZDR-only. The owner must add
> the management key, enable ZDR for all account groups, confirm both Safety
> Retention flags are false, confirm the exact model allowlist and `azure`
> provider, disable training for prompt data, and attest that prompt
> logging/observability is off. Evidence:
> [`evidence/v1.0.0-rc.3/security/openrouter_privacy.json`](evidence/v1.0.0-rc.3/security/openrouter_privacy.json).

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
unanswerable abstention (9/9 false citation) for every provider.

**Local-LLM arm E (rc.3).** A 12-task dev pilot selected
`qwen2.5:3b-instruct-q4_K_M` (utility **0.9167**, proposal validity **0.667**,
p50 **73.0 s**, 1.89 tok/s) over `qwen3:4b-instruct-2507` (utility 0.6875,
validity 0.0, p50 125.7 s); selection used frozen dev tasks only. The 7B 12-task
dev pilot did **not** complete. The full 120-task held-out run started but has
**1/3 repeats complete**: repeat 1 finished all 120 E tasks and 120 F tasks
(E mean utility 0.8938, 95% CI 0.8729–0.9146; F 1.0; 0 failures, 0 outbound
leakage; 62 response-leakage flags), while repeats 2–3 and the 7B dev pilot are
not completed. No three-repeat or 7B local-LLM claim is made; repeat 1 is
reported as a single completed repeat, not as the full repeat matrix. The latest generated matrix records AC-10 PASS on independent
risk-gate evidence, not on an Arm E result. See
[`evidence/v1.0.0-rc.2/retrieval/retrieval_eval_bge_m3.json`](evidence/v1.0.0-rc.2/retrieval/retrieval_eval_bge_m3.json)
(rc.2) and `benchmarks/results/arm-e-20261224T130500Z/`.

### Egress and market data

The hybrid/test profiles start `egress-proxy`; only the privacy-gateway and the API
(market adapter) may use it, and only for allowlisted destinations
(`api.deepseek.com`, `openrouter.ai`, `www.ecb.europa.eu`). The rc.3 active matrix
passed **107/107 checks** (17 read-only + 90 active) from all six private services:
direct DNS/HTTPS/IP/IPv6 denied, proxy CONNECT denied for non-allowlisted hosts,
source restriction enforced, allowlisted gateway/ECB paths reachable only via the
proxy, redirect follow-up denied (redirect lab 16/16), and an isolated nftables
namespace test 8/8. **The host firewall is not applied**; enforcement on this host
is Docker network isolation plus the proxy's allowlist and source restriction.
The market adapter's ECB refresh uses the proxy in hybrid mode; fixture remains
the default. rc.3 also rotated the production masking salt (see
[security-testing.md](docs/security-testing.md)); the owner should still rotate
`N8N_OWNER_PASSWORD` because an active value appeared in an ignored rc.2 stdout
log, though it was not in git and has been redacted.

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
[docs/risk-evaluation.md](docs/risk-evaluation.md) and
`evidence/v1.0.0-rc.3/metrics/reidentification.json`.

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
* The 60-second video is produced and verified (AC-12 PASS); the public review
  page and synthetic demo ran through ephemeral Cloudflare quick tunnels and are
  not durable deployments. All visitors share one synthetic workspace. There is
  no YouTube/streaming-platform upload; the durable video link is the
  GitHub-hosted MP4, and owner/real-device review and social-preview upload remain
  owner actions. Social-preview artwork exists under
  [`docs/social-preview/`](docs/social-preview/) with manifest/checksums under
  `evidence/v1.0.0-rc.3/social-preview/`. Replay/mock labels are always shown
  instead of implying live calls.
* The public GitHub repository is
  <https://github.com/SergeyGer/PrivateVault-CFO>; the rc.3 documentation and
  evidence tree is **not yet pushed** at this snapshot.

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
benchmarks/results/    frozen mock report, rc.3 live repeats, Arm E pilot/repeat outputs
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

**Release decision:** `v1.0.0-rc.3` is a release candidate, **not `v1.0.0`**.
No `v1.0.0` release is authorized. The latest generated acceptance matrix
currently shows **12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN** (AC-12); use
[docs/acceptance-matrix.md](docs/acceptance-matrix.md) for the current assessment
because evidence may be regenerated. AC-10 is PASS on the independent risk-gate
evidence and is explicitly independent of the still-incomplete Arm E full run;
AC-11 and AC-12 are PASS on the public quick-tunnel acceptance and the produced
and verified video respectively; the public review/demo tunnels are ephemeral.
The OpenRouter account/ZDR verification, the Arm E repeated runs and 7B dev
pilot, the host firewall and the retrieval-quality gaps remain open, so
`v1.0.0` is not authorized.

* **Executed for rc.3:**
  * **Full ingestion acceptance (AC-01):** 859/859 frozen statements/CSV
    equivalents accepted, reconciled 100% in original currency including 23/23
    scanned statements via OCR; reimport/overlap/concurrency produced **0
    duplicate postings** (4 workers); 8,636/8,636 ledger transactions matched.
    Evidence: `evidence/v1.0.0-rc.3/acceptance/ingestion/`.
  * **Decision traceability (AC-06):** 60 displayed decisions (30 valid, all 30
    traced = 100%), 43 invalid proposals attempted with 0 accepted; audit chains
    valid; snapshot, policy, evidence, payload hash and TTL all present.
  * **Fault injection (AC-08):** 10/10 cases passed (cloud timeout/429/503/circuit,
    local-model outage, gateway DB/DB/Qdrant outages, no-cloud local-only and
    denial controls); 126/126 policy-relaxation checks passed,
    `policy_relaxed=false`.
  * **Three live benchmark repeats (AC-09):** all 3 complete for A–D/F; D utility
    1.0 vs A 0.9896/0.9917/0.9896; ratios 1.010527/1.008403/1.010527 (mean
    1.009819); F deterministic content stable. Documented spend **$4.15282928 of
    $5.00**; account usage $4.16545738; unexplained residual **$0.01252510**; no
    unapproved live attempts. As-run leakage and the current-detector rescan are
    reported separately (A 3,360 rescan events including 840 canaries and 540
    ACCOUNT_NUMBER; B/C/D/F 0). Arm E remains outside this repeat claim.
  * **Security (PV-1202):** ST-01–ST-16 **16/16 PASS**, ST-09 active **107/107**,
    redirect 16/16, firewall netns 8/8; **host firewall NOT applied**. Production
    salt rotated (fingerprints `033db5b2b7c5d3d8` → `50205bab5ed7b0dd`), services
    recreated, 4/4 live tokens differ, 101 docs/210 chunks remasked, 1,165 Qdrant
    points verified, audit chain 403→405 valid, old-salt backup retained with
    mode 0600. Final secret scan: 126 placeholder/test/synthetic findings, **0
    real/suspected**; `.env`/`.git-token` ignored/untracked/absent from history.
  * **Extended retrieval v2:** 180 queries, 203 documents/448 chunks seeded
    including 5 scans and 14 receipts, 0 skipped; best bge-m3 transaction/doc
    Recall@10 0.9883/0.9942, citation precision **0.8407/0.8417**; all three
    providers abstained on **0/9** unanswerable questions and falsely cited
    **9/9**; base 120 questions remain 1.0/1.0/1.0.
  * **Demo and media:** 22 real-stack screenshots, local desktop/mobile
    acceptance passed; public acceptance passed through an **ephemeral Cloudflare
    quick tunnel** (22 screenshots, 14 curl checks, 15/15 checks). The tunnel is
    not a durable deployment and all visitors share one synthetic workspace.
    Social-preview artwork exists under `docs/social-preview/`; the video is not
    produced.
  * rc.1/rc.2 evidence remains valid where not superseded. The rc.2 live smoke
    (6/6) and canonical live benchmark are preserved in `evidence/v1.0.0-rc.2/`.
* **Blocked / owner actions:**
  * **OpenRouter account/ZDR:** application request config passes, but account
    verification is **FAIL/BLOCKED** — management key absent, `zdr_required=false`
    and `free_model_training_disabled=false`; the owner must complete the actions
    in [security-testing.md](docs/security-testing.md) before any ZDR-only claim.
  * **Arm E:** full 120-task repeat 1 **complete** (120/120 E and 120/120 F;
    E mean utility 0.8938, 95% CI 0.8729–0.9146, proposal validity 0.575,
    e2e p50/p95 55.6/106.2 s, 0 failures, 0 outbound leakage, 64 response-leakage
    flags including 62 generic uppercase enum-like tokens; F 1.0). **1/3 repeats**
    complete (repeat 2 was abandoned at 0/38; repeat 3 not started) and the 7B
    12-task dev pilot did not complete; no three-repeat or 7B claim is made.
    Selection used frozen dev tasks only. AC-10's latest PASS is independent of
    this Arm E performance evidence.
  * **AC-12:** produced and verified — 60.000 s, 1920x1080 H.264/AAC, English
    TTS voiceover, embedded mov_text plus SRT/WebVTT, poster, source script and
    final repository URL; public review page HTTP 200/206 and mobile playback
    passed. The review page and demo are ephemeral quick tunnels; the durable
    video link is the GitHub-hosted MP4 in this repository (no YouTube upload;
    owner/real-device review and social-preview upload remain owner actions).
  * **Retrieval quality:** precision is below 0.90 on the extended/hard query set
    and the unanswerable set is not useful as an abstention control (0/9
    abstained, 9/9 false citations for all providers).
  * **Reasoning benchmark:** frozen 40 tasks (20 dev/20 held-out) and config exist,
    but no results; treat as NOT RUN and separate from release gates.
  * **Host/ops:** host firewall not applied; owner should rotate
    `N8N_OWNER_PASSWORD` (an active value appeared in an ignored rc.2 stdout log,
    was redacted and was not in git); old-salt backup remains a residual.
  * **Release/ops:** rc.3 final suite aggregate/strict verify-release pending;
    NFR-02 performance and NFR-03 coverage unmeasured; backups/restore/rotation
    still not fully exercised.
* **Reference infrastructure:** a shared CPU-only VPS (12 vCPU AMD EPYC, 47 GiB
  RAM / 48 GB nominal, no GPU, AVX2) ran the live OpenRouter benchmark and Ollama
  measurements. Default shared-service Ollama CPU inference is slow; the rc.3
  dev pilot selected a 3B model. Fastembed ONNX multilingual MiniLM and hashing
  remain supported local paths; an ASUS NUC is retained only as an optional
  secondary reference platform. See [docs/rag.md](docs/rag.md) and
  [docs/known-limitations.md](docs/known-limitations.md).
* **Security hygiene:** `MASKING_SALT` has been rotated in production and the old
  salt backup remains under the ignored `data/backups/env/` path (mode 0600). Do
  not reuse or publish it; rotate `N8N_OWNER_PASSWORD`.
* **Scope:** single-user, read-only. No payment initiation, trading, custody, tax
  advice, live bank connectors or multi-tenant production hardening. Synthetic data
  only.

## License

Original code is licensed under the [Apache License 2.0](LICENSE). The synthetic
corpus is released under CC0-1.0; see [NOTICE](NOTICE) and
[docs/licensing.md](docs/licensing.md). n8n is a separate project under its own
Sustainable Use License; this repository does not redistribute n8n.
