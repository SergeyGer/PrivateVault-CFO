# Architecture

**Status (2026-12-28):** **v1.0.0** stable is published (2026-12-25);
**v1.0.1** is the current corrective release candidate (tag/release only after
owner GO). This document describes what the repository code and Compose files
implement; it is not the full target vision. v1.0.0 rc.4 evidence, the
`v1.0.0-rc.4` tag and historical provenance PASS are preserved; current
security/triage status is in [security triage v1.0.1](security-triage-v1.0.1.md)
and v1.0.1 verification is in the release notes/owner report. The repository is
the source of truth. Requirement
identifiers (for example `FR-12`, `SEC-01`) refer to
`PrivateVault_CFO_Technical_Specification_v1.0`.

Related contracts: [engineering-contracts.md](engineering-contracts.md),
[api-contract.md](api-contract.md), [rag.md](rag.md),
[privacy-gateway.md](privacy-gateway.md) and
[synthetic-corpus.md](synthetic-corpus.md).

## Architecture visualization

**Promotion diagrams (post-v1.0.0 docs/media update):**
[System Architecture & Trust Boundaries](architecture/system-architecture.png)
([SVG](architecture/system-architecture.svg)) and
[Hybrid AI Data Flow](architecture/hybrid-ai-data-flow.png)
([SVG](architecture/hybrid-ai-data-flow.svg)); four real n8n captures under
[`screenshots/n8n/`](screenshots/n8n/README.md). The end-to-end overview below
is retained for continuity.

![PrivateVault CFO end-to-end architecture and trust boundaries](architecture/end-to-end-architecture.png)

*Source (editable SVG): [`architecture/end-to-end-architecture.svg`](architecture/end-to-end-architecture.svg). Full-resolution PNG: [`architecture/end-to-end-architecture.png`](architecture/end-to-end-architecture.png).*

Real n8n editor screenshots (local loopback instance; no external n8n access):

| PVC_Workflow_A_Ingestion | PVC_Workflow_C_Advice |
| --- | --- |
| ![n8n PVC_Workflow_A_Ingestion](architecture/n8n-workflow-a-ingestion.png) | ![n8n PVC_Workflow_C_Advice](architecture/n8n-workflow-c-advice.png) |

Capture/provenance notes and trust-boundary key: [`architecture/README.md`](architecture/README.md).
The diagram distinguishes **API/gateway-verified** request configuration from
**owner-attested** guardrail properties; no account-wide ZDR or absolute
confidentiality claim is made.

## 1. Design principles

1. **AI proposes; code verifies; policy enforces.** Financial numbers are
   calculated locally with integer minor units and validated again after any
   model response. A model response is a proposal, never an instruction
   (`FR-12`–`FR-14`).
2. **Construct, do not redact.** The outbound object is compiled from an
   allowlist of typed features. Masking is defence in depth, not the primary
   guarantee (`SEC-03`).
3. **Local by default.** The installation default is `local_only`; hybrid
   modes require explicit configuration and per-preview consent (`SEC-02`).
4. **The gateway is a separate trust boundary.** The Financial Privacy Gateway
   (FPG) has its own database and no ledger or token-vault access (`SEC-01`,
   `SEC-05`).
5. **The ledger is authoritative; the vector index is disposable.** Qdrant can
   be rebuilt from relational rows and is never used to calculate balances
   (`FR-07`).
6. **No "zero leakage" claim.** Controls are bounded and testable; residual
   exposure remains (spec, "Residual exposure").
7. **Pre-egress denial vs post-egress fallback.** A signed consent token is
   required for every hybrid request, whether or not n8n is used; gateway
   validation is independent of n8n. Denial before egress (consent, policy,
   schema, destination, risk or budget) makes no provider call, sends no DTO and
   reserves no disclosure. Once approved, the gateway reserves disclosure budget
   before the provider call, so the approved DTO may already have been sent; a
   post-egress provider failure (`DEGRADED_LOCAL`) or invalid proposal
   (`REJECTED_RESPONSE`) falls back or rejects locally, with disclosure already
   reserved/audited. Local fallback does not undo disclosure.

## 2. Target architecture versus implemented architecture

The specification describes logical components; several are Python libraries
inside the API process rather than containers. The table records the actual
packaging.

| Logical component (spec) | Implemented as | Runs where | Notes |
| --- | --- | --- | --- |
| Local UI + API | React 19/Vite SPA in `apps/web`, served from `apps/web/dist` by FastAPI | `api` container | Same-origin `/v1`; local static assets only; no external analytics or fonts (`FR-20`). |
| n8n orchestration | Self-hosted n8n container, sanitized workflow exports in `workflows/n8n/` | `n8n` | Workflow A (ingestion) and Workflow C (typed advisory); HTTP nodes only; calls the local API. |
| Ingestion worker | Background asyncio loop inside the API process; standalone loop in `services/ingestion/main.py` for operators | `api` | No separate Compose ingestion service. See section 9. |
| PostgreSQL / Qdrant | PostgreSQL 16 and Qdrant containers | `postgres`, `qdrant` | Two databases (`pvcfo`, `pvcfo_gateway`) in one PostgreSQL instance; one shared database user. Qdrant is local and workspace-filtered. |
| Local models (optional) | Ollama 0.40.25 on the reference VPS (`127.0.0.1:11434`) and fastembed ONNX in the API process; settings select the provider | Not a Compose service | Embeddings default to deterministic hashing; `fastembed` with multilingual MiniLM (384-d) and Ollama `bge-m3` are the measured semantic paths. rc.4 adds the **RAG-HARD-01** citation-support gate (`pvcfo/rag/gate.py`) with a frozen 235-query held-out set plus 58 expanded unanswerables; BGE-M3 passes with Tx R@10 1.000000, Doc R@10 0.994350, precision 0.988701/0.985876, detection 1.000000, false abstention 0.000000, false citations 0, oracle 120/120. The rc.3 extended v2 set (best bge-m3 precision 0.84; 0/9 abstention) is retained as history. rc.4 **Arm E completed 3/3 repeats** (120/120 E+F each, combined utility 0.867361) with a 7B post-selection reference; the selected model remains `qwen2.5:3b-instruct-q4_K_M`, and the local LLM default is `none`. |
| Financial engine | Python libraries `pvcfo.ledger`, `pvcfo.engine` | `api` | Deterministic Decimal/minor-unit calculations and scenario/forecast validation. |
| Privacy compiler | Python library `pvcfo.privacy` | `api` | Compiles the typed DTO and signs consent tokens; never in the gateway. |
| RAG evidence/abstention gate (rc.4) | `pvcfo/rag/gate.py`, shared by the held-out harness and runtime; `POST /v1/rag/answer`; gate documentation in [rag-hard-gate.md](rag-hard-gate.md) | `api` | Deterministic validation of relevance, metadata, source identifiers, workspace/profile isolation, required entities and document kind; explicit `SUPPORTED`/`NOT_FOUND`/`REQUIRES_CLARIFICATION`/`INSUFFICIENT_EVIDENCE` statuses; never LLM-confidence or fabricated citations. RAG-HARD-01 passes on the frozen held-out set. |
| Disclosure-risk gate (rc.3, retained in rc.4) | `pvcfo/privacy/risk.py` and frozen `pv-risk-v1` thresholds; compiler hook and gateway pre-budget denial | `api`, `privacy-gateway` | Checks known-anchor, narrow-band, differencing and linkability risk before budget/provider call; emits audit records. A calibrated policy heuristic, not an anonymity proof. |
| Financial Privacy Gateway | Separate FastAPI service + separate SQLAlchemy metadata/DB | `privacy-gateway` | No ledger, upload or token-vault database access; only policy, gateway DB and provider logic. |
| Public market adapter | Python library `pvcfo.market`, API route, and CLI `services/market-data/main.py` | `api` / operator CLI | Default `fixture`; `ecb` only when hybrid is enabled. No private inputs. |
| External providers | Provider adapters `mock`, `deepseek`, `openrouter` | `privacy-gateway` | Hybrid defaults to OpenRouter; DeepSeek direct is preserved. Live calls require `live_cloud_enabled=true`, a key and a provider explicitly selected. The OpenRouter key is injected only into the gateway. With live disabled the effective provider is mock. Provider/model allowlists, ZDR/data-collection flags, strict structured outputs and audit fields are enforced in the gateway. The owner-attested signed evidence confirms the dedicated project-key guardrail `PrivateVault-CFO-Privacy`; API checks pass (effective ZDR true all five groups, 2026-12-25T08:49Z; paid/free training disabled; allowed models available via Azure). Final read-only verification is `ready_for_closure` / `owner_attested_ready`; PV-1301 is PASS; residual USD 0.01252510 accepted as documented unresolved; global account privacy is unchanged and no account-wide claim is made. |
| Host firewall | nftables template + operator scripts in `infra/firewall/` | Linux host | **Not applied by tooling** on the shared host; the template was exercised only in an isolated network namespace. A defence-in-depth layer, not the primary egress control. |

Implementation contracts for the list above are pinned in
[engineering-contracts.md](engineering-contracts.md). Where this document and
the code disagree, the code is the current behaviour; the discrepancy is
recorded in section 11.

## 3. Deployment topology

The Compose stack (default `docker-compose.yml`) is the reference deployment.
The hybrid/test overrides add services or change settings; the local profile
starts neither `egress-proxy` nor `capture-sink`.

```mermaid
flowchart TB
    subgraph HOST["Single-user Linux host"]
        browser["Browser\nlocal machine"]
        subgraph EDGE["pvcfo-edge bridge (NAT disabled)"]
            relay["port-relay\npublishes 127.0.0.1:8000/8001/8002/5678/6333"]
        end
        subgraph INTERNAL["pvcfo-net (internal, no internet route)"]
            api["api\nFastAPI + built React UI\nledger, engine, compiler, ingestion worker, outbox worker"]
            mask["masking-api\nextraction / OCR / masking\ntoken vault (masking_data)"]
            gw["privacy-gateway\nFPG + gateway DB (pvcfo_gateway)"]
            pg[("postgres\npvcfo + pvcfo_gateway")]
            qd[("qdrant\nmasked vectors")]
            n8n["n8n\nworkflows A and C"]
            sink["capture-sink (test profile only)"]
        end
        subgraph EGRESS["egress-net (non-internal)"]
            proxy["egress-proxy\nCONNECT hostname allowlist"]
        end
        api_data[("api_data\nuploads, derived, captures, checkpoints")]
        mask_data[("masking_data\ntoken_vault.db")]
        gw_data[("gateway_data\ncaptures")]
        n8n_data[("n8n_data")]
        pg_data[("postgres_data")]
        qd_data[("qdrant_data")]
    end

    browser --> relay
    relay --> api
    relay --> mask
    relay --> gw
    relay --> n8n
    relay --> qd
    api --> pg
    api --> qd
    api --> mask
    api --> gw
    api --> api_data
    n8n --> api
    gw --> pg
    gw --> gw_data
    mask --> mask_data
    pg --> pg_data
    qd --> qd_data
    n8n --> n8n_data
    gw --> proxy
    api -->|"market ECB only"| proxy
    proxy -->|"allowlisted HTTPS CONNECT"| provider["External provider\nopenrouter.ai / api.deepseek.com\nwww.ecb.europa.eu"]

    classDef internal fill:#0d1a15,stroke:#e6c05c,color:#f0f5f0
    classDef external fill:#1a3028,stroke:#ff8c7d,color:#f0f5f0
    class api,mask,gw,pg,qd,n8n,sink,proxy,relay internal
    class provider external
```

Network facts taken from `docker-compose.yml`, `docker-compose.hybrid.yml`,
`docker-compose.test.yml` and `docker-compose.demo.yml`:

* `pvcfo-net` is an **internal** bridge. `api`, `masking-api`,
  `privacy-gateway`, `postgres`, `qdrant`, `n8n` and (test profile)
  `capture-sink` attach only to it. Backends have no direct internet route.
* `egress-proxy` is the only service on the non-internal `egress-net` and is
  started only by the hybrid/test overrides. It accepts HTTP `CONNECT` only for
  hosts in the effective allowlist (`PVC_FO_EGRESS_ALLOWLIST` plus optional
  `PVC_FO_EGRESS_ALLOWLIST_EXTRA`; defaults include `api.deepseek.com`,
  `openrouter.ai` and `www.ecb.europa.eu`), and only from the gateway or API
  (market adapter) source containers. The rc.4 active matrix verified 107/107
  checks (redirect 16/16, isolated netns 8/8); host firewall rules are not applied
  and no host change was made.
* `port-relay` joins `pvcfo-net` and the NAT-disabled `pvcfo-edge` so that
  Docker can publish UI/API ports on `127.0.0.1`. It also republishes
  `masking-api` (8001), `privacy-gateway` (8002), `n8n` (5678) and `qdrant`
  (6333), which is broader than the specification's "UI is the sole local
  ingress" target (section 11).
* The gateway cannot reach the ledger database: its only database URL is
  `PVC_FO_GATEWAY_DATABASE_URL`, and its image omits OCR/PDF/vector
  dependencies. The database *instance* is shared and both databases use the
  same PostgreSQL user, so isolation is by separate database and application
  boundary, not by separate database roles.
* `n8n` is configured with execution payload persistence disabled
  (`saveDataSuccessExecution`, `saveDataErrorExecution`, `saveManualExecutions`,
  `saveExecutionProgress`) and no host internet route. The default
  `N8N_BASIC_AUTH_ACTIVE=false`; n8n is still reachable only on localhost via
  the relay.
* Images for `n8n` and `qdrant` use pinned tags (`n8nio/n8n:3.7.4`,
  `qdrant/qdrant:v1.21.0`) but not digest pins; the specification asks for
  pinned versions/digests. API/masking/gateway images are built from this
  repository.

### Local/offline and hybrid paths

| Profile | Provider | Egress proxy | Mode | Network behaviour |
| --- | --- | --- | --- | --- |
| `local` (default) | `mock` | Not started | `local_only` | All containers on internal network; no outbound path; market uses fixture. |
| `hybrid` | `mock` unless live flags are set; default destination `openrouter` (DeepSeek direct preserved) | Started | `strict_hybrid` by default (`PVC_FO_HYBRID_MODE` can select `controlled_hybrid`) | Only the gateway (providers) and API (ECB market) can use the proxy; live calls additionally require `PVC_FO_LIVE_CLOUD_ENABLED=true` and the selected provider key. |
| `test` | `mock` | Started | `local_only` defaults; tests may enable hybrid | Adds `capture-sink`; mock-provider capture enabled. |
| `demo` | `mock` | Not started by the demo override | Forced `local_only`; hybrid disabled | Separate Compose project/volumes expected; uploads, live cloud and write labs are disabled by API guards. |

The local profile can operate without internet access during normal use once
images, base data and any optional local models are provisioned. "Offline
provisioning" itself is a deployment procedure, not an application feature.

### Cloud provider path (PV-1103)

* The hybrid profile defaults to OpenRouter (`cloud_provider=openrouter`,
  destination `openrouter`, endpoint `openrouter.ai/api/v1/chat/completions`)
  with runtime model allowlist (`openai/gpt-4.1-mini`, `openai/gpt-4.1-nano`
  in the reference configuration; policy destination models are broader) and
  provider allowlist `azure`. DeepSeek direct remains a selectable destination.
* **Key isolation.** `OPENROUTER_API_KEY` is passed only to the
  `privacy-gateway` container. The API/advisor process can select the
  destination and may report provider labels, but it never receives the key.
  The gateway fails closed before egress when the key/config is invalid.
* **Request constraints.** The gateway sends explicit provider routing
  (`only`, `allow_fallbacks=false`, `require_parameters=true`, `zdr=true`,
  `data_collection=deny`) with no `models` fallback, native strict JSON-schema
  structured outputs where supported, and local validation against the full
  proposal contract. **ZDR caveat (rc.4, PV-1301 PASS):** the app request
  config passes, but the target inference key's effective `zdr_required` is
  **true for all five model groups** (API-verified 2026-12-25T08:49Z); paid-model training
  is disabled. Request-level `zdr` follows the dedicated project-key guardrail;
  effective ZDR-only requires the owner's dedicated PrivateVault CFO Guardrail
  Policy in the existing Default Workspace (not a workspace-wide default; global
  account privacy unchanged), guardrail assignment, key-exclusivity confirmation,
  Safety Retention exclusion, the exact allowlist and prompt/observability
  logging off, with sanitized attestation. No ZDR-only or account-wide claim is
  made. The runtime provider allowlist remains the fail-closed backstop.
* **Audit.** Gateway decisions and hash-chained gateway audit events include
  the actual provider/model (for example Azure / `openai/gpt-4.1-mini`),
  `model_config`, usage, cost, latency and request/response digests. Historical
  live smoke/benchmark evidence is under `evidence/v1.0.0-rc.2/`; the rc.3
  repeats and reconciliation are under `evidence/v1.0.0-rc.3/benchmark-repeats/`.
  rc.4 made no new paid cloud calls; its Arm E and RAG-HARD evidence is under
  `evidence/v1.0.0-rc.4/{arm-e,rag-hard}/`.

Local retrieval uses a fastembed ONNX multilingual MiniLM embedder (384-d) with
hashing as the default/offline fallback; rc.3 extended retrieval also evaluated
`bge-m3` with OCR-seeded scans/receipts, and rc.4 adds the deterministic
RAG-HARD gate and frozen 235-query evaluation. Ollama inference is CPU-bound and
slow (see [rag.md](rag.md), [retrieval-extended.md](retrieval-extended.md) and
[rag-hard-gate.md](rag-hard-gate.md)). An ASUS NUC is an optional secondary
reference platform, not part of this evidence.

## 4. Trust boundaries and data planes

| Boundary | Inside | Outside | What may cross | Enforcement |
| --- | --- | --- | --- | --- |
| **Local data plane** | browser, API, masking-api, token vault, ledger DB, Qdrant, uploads, audit | — | — | Bind to localhost via port-relay; single-workspace auth; workspace filters in queries. |
| **Orchestration plane** | n8n | local API | API calls with the service bearer token; no cloud credentials | Internal network only; HTTP nodes only; workflow exports contain no secrets; execution data persistence disabled. |
| **External reasoning plane** | privacy-gateway, gateway DB, capture files | provider | One typed DTO (strict or controlled) in a fixed provider envelope, plus destination/policy metadata | Gateway schema/policy/consent/disclosure-budget checks; egress-proxy hostname allowlist; host firewall optional. |
| **Test instrumentation** | capture-sink | — | mock provider requests | Only in the test profile; internal network; redacts authorization headers. |

The local data plane and the external reasoning plane are separate processes,
separate databases and separate credentials. The compiler that sees private
data (`pvcfo.privacy`) and the gateway that sees only typed features
(`pvcfo.gateway`) cannot be merged by configuration: the API sends DTOs to the
gateway over HTTP with a service token, and the gateway is started from a
different entry point and image.

The provider response is also untrusted. It is validated against
`schemas/cloud_proposal.schema.json`, then accepted, rejected or recalculated
locally (`FR-13`). The UI never renders provider HTML; structured values are
rendered as text.

Threat boundaries, assumptions and residual risk are detailed in
[threat-model.md](threat-model.md).

## 5. Component and data-flow diagrams

### 5.1 Module and process map

```mermaid
flowchart LR
    subgraph WEB["apps/web (React + TypeScript)"]
        ui["Overview / Documents / Advisor /\nScenario Lab / Privacy Inspector /\nBenchmark & Security / Audit Trail"]
    end
    subgraph API["pvcfo.api (FastAPI)"]
        routes["routes: auth, ledger, imports,\nadvice, scenarios, privacy, audit,\nmarket, rag, demo, health"]
        auth["session + CSRF + service token"]
        worker["background workers:\nimport jobs + RAG outbox"]
    end
    subgraph DOMAIN["pvcfo domain libraries (in api process)"]
        ingest["pvcfo.ingestion\nvalidation, parsers, reconciliation"]
        ledger["pvcfo.ledger\npostings, FX, snapshot"]
        engine["pvcfo.engine\nforecast, scenarios, portfolio,\nrecurring, anomalies"]
        privacy["pvcfo.privacy\nDTO compiler, policy, consent"]
        advisor["pvcfo.advisor\nintents, local answers, validator"]
        rag["pvcfo.rag\nhashing embeddings, index, outbox"]
        audit["pvcfo.audit\nhash chain + checkpoints"]
        market["pvcfo.market\nfixture / ECB public rates"]
        synthetic["pvcfo.synthetic\ncorpus v1 generator"]
        demo["pvcfo.demo\nsynthetic seeding"]
    end
    subgraph SERVICES["Separate containers"]
        mask["masking-api\npvcfo.masking.extract/api\nvault"]
        gw["privacy-gateway\npvcfo.gateway"]
        pg[("postgres")]
        qd[("qdrant")]
        n8n["n8n"]
        proxy["egress-proxy"]
    end

    ui --> routes
    routes --> auth
    routes --> ingest
    routes --> ledger
    routes --> engine
    routes --> privacy
    routes --> advisor
    routes --> rag
    routes --> audit
    routes --> market
    worker --> ingest
    worker --> rag
    ingest --> mask
    routes --> mask
    privacy --> ledger
    advisor --> privacy
    advisor --> engine
    advisor --> ledger
    advisor --> rag
    advisor --> audit
    routes --> gw
    gw --> proxy
    ledger --> pg
    routes --> pg
    qd --> rag
    n8n --> routes
    demo --> ingest
    synthetic --> demo
```

The diagram is a logical view: all libraries listed under "in api process" are
imported into the API container. The masking library also runs in-process when
`PVC_FO_MASKING_URL` is unset (the default for tests and some developer runs);
Compose sets it to the separate masking service.

### 5.2 Ingestion and indexing (Workflow A)

```mermaid
sequenceDiagram
    autonumber
    actor U as Local user / n8n
    participant API as api
    participant DB as postgres
    participant M as masking-api
    participant W as api worker
    participant Q as qdrant

    U->>API: POST /v1/imports (file, multipart, CSRF) or /v1/automation/imports
    API->>API: magic-byte MIME, hash, size/page limits
    API->>DB: Document + ImportJob (RECEIVED), content-addressed file
    API-->>U: 202 + job id
    W->>DB: claim job atomically
    W->>M: extract PDF/image (optional HTTP path) or use in-process extractor
    M-->>W: pages, text, OCR confidence, safety flags
    W->>W: parse template/CSV/receipt; stage rows with evidence
    W->>DB: reconciliation + duplicate/overlap checks
    alt clean and auto-commit
        W->>DB: one transaction: postings, txs, evidence, BalanceSnapshot,\noutbox events, audit, status COMMITTED/INDEX_PENDING
    else mismatch / ambiguity / low confidence
        W->>DB: REVIEW_REQUIRED + reasons (no ledger posting)
    else malformed/encrypted/malicious/oversized
        W->>DB: REJECTED with safe error code
    end
    W->>DB: process index.transaction / index.document events
    W->>Q: upsert masked chunks (UUID5 IDs; workspace filter)
    W->>DB: mark events done; document/job INDEXED when all events done
    Note over W,Q: Qdrant failure retries without rolling back ledger rows.
```

Workflow A in n8n calls the local API only (see
`workflows/n8n/pvcfo_workflow_a_ingestion.json`). Receipts never create a cash
movement; they link to one existing transaction or remain in review
(engineering contract §4).

### 5.3 Local advisory (Workflow C, local-only path)

```mermaid
sequenceDiagram
    autonumber
    actor U as Local user / n8n
    participant API as api
    participant S as snapshot/engine
    participant R as RAG
    participant A as audit

    U->>API: POST /v1/advice/preview or /runs (typed intent + params)
    API->>API: validate intent and parameters; validate question length only
    API->>S: build_financial_snapshot(as_of)
    API->>R: optional masked evidence retrieval (top-k)
    API->>S: deterministic local answer, scenarios and evidence refs
    API->>A: append local advisory audit event
    API-->>U: local answer (no DTO, no consent, no provider call)
    Note over U,API: No outbound request or consent token is created in local_only mode.
```

The typed intent and validated parameters select deterministic code; the
optional free-text question is stored with the run and used only as local
context. It is not sent to a provider and is not interpolated into SQL
(`FR-10`).

### 5.4 Strict hybrid advisory (explicit consent)

```mermaid
sequenceDiagram
    autonumber
    actor U as Local user
    participant API as api
    participant C as privacy compiler
    participant G as privacy-gateway
    participant GD as gateway DB
    participant P as provider (mock, OpenRouter, or DeepSeek)
    participant X as egress-proxy

    U->>API: Preview (intent, params, mode=strict_hybrid)
    API->>C: compute bands from snapshot; compile allowlisted DTO
    alt required feature unavailable / liquidity non-positive
        API-->>U: local-only required (reason codes); no consent
    else valid DTO
        API->>G: register signed consent claims
        G->>GD: consent record (jti, digest, policy, TTL)
        API-->>U: preview: features, destination, purpose, policy digest, budget, consent token
    end
    U->>API: Run with consent_token + preview_id
    API->>API: revalidate session, CSRF, consent, recompute snapshot/DTO
    API->>G: execute(run_id, DTO, policy digest, snapshots, consent token, destination)
    G->>G: raw JSON checks, schema, policy, consent, budget reservation
    alt policy/consent/schema denied
        G-->>API: state DENIED, reason codes, no provider call
    else allowed
        G->>GD: reserve disclosure (atomic); persist decision
        alt mock provider
            G->>P: deterministic proposal from DTO (no network)
        else live enabled
            G->>X: HTTPS CONNECT to allowlisted destination
            X->>P: fixed provider request
            P-->>G: proposal or error/429/5xx
        end
        G->>G: validate response schema, retries/circuit rules
        G->>API: state RESPONSE_VALIDATED / DEGRADED_LOCAL / REJECTED_RESPONSE
        G->>G: capture exact body + redacted headers (TTL 24h), capture digest
    end
    API->>API: deterministic validator: IDs, ranges, allocation constraints, local recalculation
    API-->>U: local answer + accepted/rejected proposal with reason codes
    API->>API: audit event (digests, decision, provider, fallback, no raw body)
```

The gateway is the only process with a permitted **provider** egress path; the
API is separately allowed through the proxy only for allowlisted ECB market
data. The provider request is assembled from a fixed system template plus the
canonical DTO; run/workspace identifiers and token maps are not included
(`policies/strict_hybrid.yaml`, `pvcfo/gateway/validation.py`). For OpenRouter,
the body additionally carries explicit provider routing, ZDR/data-collection
flags and a strict JSON-schema response format; the audit records the actual
provider/model and model configuration.

The mock provider is the default and deterministic; `provider_label` is
`mock/replay`. OpenRouter is the default hybrid destination but cannot be used
until the live flag and key are set; DeepSeek direct remains selectable. The
egress proxy remains deny-by-default for any destination not in its allowlist,
with source restriction to the gateway and API.

## 6. Module map

| Path | Responsibility | Primary requirements |
| --- | --- | --- |
| `pvcfo/core/` | Money parsing/formatting, canonical JSON, crypto, categories, errors, time helpers | `FR-05`, `FR-06`, `SEC-07` |
| `pvcfo/db/` | SQLAlchemy models, engine/session/bootstrap, workspace creation | `FR-05`–`FR-07` |
| `pvcfo/masking/` | PII detectors, deterministic masking, extraction/OCR, encrypted token vault, masking API | `FR-02`, `SEC-03`, `SEC-07` |
| `pvcfo/ingestion/` | file validation, statement/receipt/CSV parsers, worker, reconciliation, review, commit | `FR-01`–`FR-04` |
| `pvcfo/ledger/` | system/user accounts, balanced postings, fingerprints, FX, snapshots, reports, corrections | `FR-05`–`FR-07` |
| `pvcfo/engine/` | forecasts, scenario lab, portfolio, recurring detection, anomalies, overview | `FR-11`, `FR-15`–`FR-17` |
| `pvcfo/privacy/` | policy loading/digests, DTO compiler, consent token issuing/verification, gateway client | `SEC-03`–`SEC-05` |
| `pvcfo/gateway/` | isolated FPG app, validation, provider adapters, capture, budget/audit store | `SEC-04`, `SEC-05`, `SEC-08`, `SEC-09` |
| `pvcfo/rag/` | local embeddings, Qdrant index, outbox, retrieval, classification | `FR-07`–`FR-09` |
| `pvcfo/advisor/` | six typed intents, deterministic answers, proposal validator, orchestration, consents | `FR-10`, `FR-12`–`FR-14` |
| `pvcfo/audit/` | per-workspace hash chain, verification, signed checkpoint helpers | `SEC-08` |
| `pvcfo/market/` | public fixture/ECB rates and market snapshot | `FR-06`, `FR-15`–`FR-17`, `T14` |
| `pvcfo/api/` | FastAPI app, auth/CSRF, guards, routes, static UI fallback | `FR-20` |
| `pvcfo/synthetic/` | deterministic corpus generator and oracles | `FR-18` |
| `pvcfo/demo/` | synthetic demo seeding from corpus v1 | `FR-21` |
| `pvcfo/benchmark/` | A–F benchmark harness (mock and live), privacy/retrieval/forecast metrics, ST-01–ST-16 control lab (mostly in-process; ST-09 runs active egress matrix) | `FR-19`, `AC-01`–`AC-10` |
| `apps/web/` | React UI, local mock for UI development | `FR-20` |
| `services/` | thin entry points and Dockerfiles for api, masking-api, privacy-gateway, ingestion worker, market-data | `SEC-01` |
| `policies/`, `schemas/` | versioned YAML policies and JSON Schemas | `SEC-03`–`SEC-05` |
| `workflows/n8n/` | sanitized workflow exports | `FR-01`, `FR-10`, `SEC-01` |
| `infra/` | egress proxy, firewall templates, verifier, capture sink, port relay, Postgres init | `SEC-01` |
| `tests/` | unit tests plus integration scaffolds (see [testing.md](testing.md)) | `NFR-03` |
| `datasets/synthetic/corpus_v1/` | frozen synthetic corpus (10 profiles) | `FR-18` |

## 7. Invariants and enforcement

| Invariant | Enforcement in code/infra | Tests / evidence |
| --- | --- | --- |
| PostgreSQL (or the configured SQL URL) is the authoritative financial record; Qdrant can be rebuilt. | Ledger writes go through `pvcfo.ledger.service`; Qdrant writes occur only from outbox events; `rebuild_index`/`verify_index` compare a manifest to authoritative rows (`pvcfo/rag/index.py`). | `tests/unit/test_ledger_service.py`, `test_rag_outbox.py`, `test_rag_payloads.py`; Qdrant integration test (`tests/integration/test_rag_qdrant.py`) requires local Qdrant. |
| Every transaction balances per currency; transfers do not affect income/expense. | `post_transaction` writes a primary posting and an opposite category/clearing/equity posting; DB stores integer minor units; categories `transfer` and `opening_balance` are immutable for corrections (`pvcfo/ledger/service.py`). | `test_ledger_service.py` (balanced postings, liability signs, transfers net to zero, opening balances excluded). |
| Money is never binary floating point. | `pvcfo.core.money` uses `Decimal` with explicit scale and integer minor units; FX uses integer micros. | `test_core_money.py`, `test_fx.py`. |
| Missing or stale FX is explicit. | `get_fx_quote` chooses the latest rate on/before the date, inverts when necessary, flags stale; missing raises `FXRateError`; no 1:1 fallback. | `test_fx.py`, `test_snapshot.py`. |
| A statement commits only after exact reconciliation. | Opening + rows must equal closing; mismatches produce review, never a balancing entry; overlap/duplicate handling (`pvcfo/ingestion/service.py`). | `test_ingestion_pipeline.py`, `test_ingestion_receipts_csv.py`, `test_ingestion_validation.py`. |
| The gateway sees only typed features, not private records. | DTO compiler constructs a fresh dict; gateway validates allowlists and rejects free text/identifiers; separate DB and image (`pvcfo/privacy/compiler.py`, `pvcfo/gateway/`). | `test_privacy_compiler.py`, `test_gateway.py`, `test_policy.py`. |
| The OpenRouter key exists only in the gateway. | Compose injects `OPENROUTER_API_KEY` only into `privacy-gateway`; provider selection in the API/advisor does not require the key; the gateway fails closed if the key/config is missing. | `tests/unit/test_gateway_openrouter.py`, `test_gateway_provider.py`; live smoke captures show redacted authorization. |
| Cloud provider routing is explicit and fails closed. | Runtime model/provider allowlists; `zdr=true`, `data_collection=deny`, `allow_fallbacks=false`, `require_parameters=true`; no `models` fallback; strict JSON-schema outputs; unknown Safety Retention providers rejected. | `tests/unit/test_gateway_openrouter.py`; rc.4 app request config passes, target-key effective `zdr_required` is true for all five groups (2026-12-25T08:49Z), models are available via Azure, and the signed owner evidence yields `ready_for_closure` / `owner_attested_ready`; PV-1301 is PASS. No account-wide claim. |
| High-risk disclosures are denied before budget/provider call. | Frozen `pv-risk-v1` thresholds; compiler hook marks risk; gateway checks known-anchor, narrow-band, differencing and linkability risk before budget reservation; decisions are audited. | `tests/unit/test_privacy_risk_gate.py`, `tests/integration/test_disclosure_budget_runtime.py`; rc.3 held-out 16/16 denied, 17/17 ordinary allowed, 0 false denials; 10 concurrent budget requests → 5/5, overspend 0. A policy heuristic, not anonymity proof. |
| Denials fail closed and never retry to a less restrictive policy. | Gateway state machine returns `DENIED` before provider call; no policy fallback; schema/policy/consent errors are non-retryable (`pvcfo/gateway/service.py`). | `test_gateway.py` (schema, PII, consent, budget, TTL, destination cases), `test_gateway_provider.py`. |
| Cloud proposals cannot act on the ledger. | Validator accepts only typed proposal enums, then recalculates locally; no execution path exists for payments, trading or account changes (`pvcfo/advisor/validator.py`). | `test_advisor_validator.py`. |
| Every action leaves sanitized, hash-chained audit evidence. | `pvcfo/audit/service.py` chains per-workspace events; gateway policy events are separately hash-chained; checkpoints are helper functions, not automatic external anchors. | `test_audit_chain.py`, `test_gateway_audit.py`; host-admin tamper resistance is out of scope (`SEC-08`). |
| Raw documents/PII do not appear in logs. | Access logs disabled in API entry point; audit payloads use ids/counts/digests; gateway validation logs only decision metadata. Code review plus masking/gateway tests. | `test_masking_masking.py`, `test_gateway.py` canary checks; ST-06/ST-10 canary scans pass in-process. |
| Default and demo deployments make no cloud calls. | Default Compose mode is `local_only`; mock provider unless live flags are set; demo guards reject uploads/hybrid/market refresh; egress-proxy absent in local/demo. | Code paths in `pvcfo/config.py`, `pvcfo/api/deps.py`, `pvcfo/api/routes/advice.py`; tests pending for demo/API guard suite. |
| Indexing is local and masked. | Embedding providers are local; default hashing with optional fastembed ONNX; raw documents are not indexed; masked text only (`docs/rag.md`). | `test_rag_embeddings.py`, `test_rag_outbox.py`; rc.2 text-only retrieval was 1.0/1.0; rc.3 extended v2 (180 questions, OCR-seeded scans/receipts) reported precision 0.84 and 0/9 unanswerable abstention; rc.4 RAG-HARD-01 passes on a new frozen 235-query set + 58 expanded unanswerables. Ollama CPU is slow; rc.4 Arm E is complete at 3/3 repeats. |

## 8. Deployment profiles

| Profile | How it is selected | Services started | Mode/provider | Intended use |
| --- | --- | --- | --- | --- |
| `local` | default `docker-compose.yml` | n8n, qdrant, postgres, api, masking-api, privacy-gateway, port-relay | `local_only`, `mock` | Private local deployment; no outbound provider path. |
| `hybrid` | `docker-compose.yml` + `docker-compose.hybrid.yml` | adds `egress-proxy`; enables hybrid in API/gateway | `strict_hybrid` (default), `controlled_hybrid` opt-in; OpenRouter default, DeepSeek direct selectable; live only with flag+key | Explicit consent-gated cloud advisory. Still mock/replay by default. |
| `demo` | `docker-compose.yml` + `docker-compose.demo.yml` | Uses demo override; to be deployed as a separate Compose project/volumes | Forced `local_only`, mock, fixture | Synthetic-only public/preview demo. |
| `test` | `docker-compose.yml` + `docker-compose.test.yml` | adds `egress-proxy`, `capture-sink`; mock capture | Forced mock; tests may enable hybrid per process | Deterministic integration/security tests. |

Settings accept a `prod` profile literal for completeness, but there is no
`docker-compose.prod.yml` and no production support claim. The single-user
deployment model is an explicit scope decision (see ADR-001).

## 9. In-process versus separate services

| Capability | Current execution model | Consequence |
| --- | --- | --- |
| Financial engine, ledger, compiler, advisor, RAG client, market adapter | Imported Python libraries in the API process | No network hop/extra credentials, but scaling and fault isolation are process-level. |
| Ingestion processing | Background task started in the API lifespan (`_worker_loop`); standalone `services/ingestion/main.py` available | No dedicated Compose worker; jobs stuck in `processing` after a crash are not automatically reclaimed. |
| RAG outbox indexing | Background task in the API lifespan | Same process lifecycle as the API; Qdrant failure retries without blocking ledger writes. |
| Extraction/OCR/masking | `masking-api` container when `PVC_FO_MASKING_URL` is set (Compose does); otherwise library in-process | Container path is the reference deployment; in-process path is intentional for tests. |
| Privacy gateway | Separate service and database | Enforces policy independently; the API cannot validate or constrain provider calls by itself. |
| Qdrant | External service | Index is rebuildable; not involved in balance calculations. |
| Market refresh | API route/CLI, fixture default; ECB refresh uses the allowlisted egress proxy in hybrid | No separate always-on adapter; ECB public rates only. |
| Benchmark/security lab | Python library in the API plus `scripts/run_benchmark.py`, `scripts/run_live_benchmark.py`, `scripts/run_arm_e.py` / `scripts/run_security_controls.py`, repeat aggregation/reconciliation and `/v1/benchmarks*`, `/v1/security/controls*` routes | Runs in-process/CLI; the rc.4 frozen benchmark is mock/replay, rc.3 live repeats are separate labelled history, and rc.4 Arm E/RAG-HARD are separate local evidence. The security lab uses temporary SQLite, TestClient and fake clocks; ST-09 runs active egress probes against the stack. |

## 10. Data-flow summary (what crosses which boundary)

| Flow | Source → destination | Data crossing | Protections |
| --- | --- | --- | --- |
| Upload | Browser/n8n → API | File bytes, metadata | Localhost binding; auth; CSRF for cookie sessions; MIME-by-content, size/page limits; content-addressed storage. |
| Extraction | API → masking-api | File bytes or extracted text | Service token; local network only; no provider URL; token vault stays in masking-api. |
| Ledger commit | API → PostgreSQL | Private rows, postings, evidence, audit | Workspace-scoped queries; database volume; no logs of raw values. |
| Indexing | API/outbox → Qdrant | Masked transaction/document chunks + metadata | Local embedding; UUID5 ids; workspace filter; masked text only. |
| Local advisory | UI → API | Typed intent, params, optional local question | No egress; deterministic compute; evidence from local RAG. |
| Hybrid preview | API → UI | Compiled feature preview, destination, policy digest, budget, consent token | Token preview before any send; no provider call on preview. |
| Hybrid execute | API → FPG | Signed consent token, validated DTO, digests, requested_at | Service token; gateway revalidates schema/policy/consent/TTL; atomic budget reservation. |
| Provider request | FPG → provider | Fixed system template + canonical DTO; model/headers from policy | Egress proxy allowlist; no tools, redirects, user headers/URLs; no token maps or identifiers. |
| Response | provider → FPG → API | Proposal (schema-limited) | JSON schema and local validator; no executable content; UI renders as text. |
| Capture | FPG → local capture store | Exact request body, redacted headers | File permission `0600`, 24h default TTL, capture digest; **not application-encrypted** (host/volume encryption is an operator responsibility). |
| Audit | API/FPG → audit tables/files | Ids, digests, decisions, reason codes | Hash chain, optional checkpoints; no raw bodies. |

## 11. Residual gaps and current discrepancies

These are observed in this snapshot and are tracked in
[known-limitations.md](known-limitations.md) and
[traceability.md](traceability.md).

1. **Live paths: partial acceptance, Arm E complete.** rc.3 has three complete
   live A–D/F repeats (`benchmark-repeats/`) and **AC-09 PASS**; rc.4 made no new
   paid cloud calls. The rc.4 local-LLM arm E completed 3/3 repeats (120/120 E
   and 120/120 F each; combined utility 0.867361; 7B post-selection reference),
   and RAG-HARD-01 passes. The current matrix records AC-10 PASS on the
   independent retained risk-gate evidence. The rc.2 canonical live
   smoke/benchmark is historical; DeepSeek direct was not called live.
   Playwright E2E passed 10/10 for rc.1; rc.4 local and public quick-tunnel
   acceptance passed (**AC-11 PASS**) and the rc.4 video passed public/mobile
   checks (**AC-12 PASS**); both use ephemeral tunnels. Active egress passed; the
   host firewall is not applied.
   Performance measurements (NFR-02) remain missing. OpenRouter effective
   ZDR-only is READY_FOR_CLOSURE (PV-1301; owner-attested checks labelled): the target-key effective `zdr_required` is
   true for all five groups (API-verified 2026-12-25T08:49Z), models are
   available through Azure; the owner attestation is signed and verified
   (`ready_for_closure` / `owner_attested_ready`), the residual USD 0.01252510
   is accepted as documented unresolved, and PV-1301 is PASS; no account-wide
   ZDR claim is made.
2. **Benchmark evidence has multiple labels.** `benchmarks/results/latest.json`
   records the rc.4 mock/replay rerun. rc.2 live, rc.3 repeat and rc.4 Arm E
   evidence are separate. The React Benchmark & Security screen displays stored
   evidence; rc.3 screenshots under `docs/screenshots/rc3/` are historical
   isolated-demo captures, while older screenshots are dev-mock reference only.
   The mock utility ceiling is documented in the report.
3. **Public demo and media.** Demo mode restrictions and a demo Compose override
   exist. rc.4 local + public quick-tunnel acceptance passed (22 screenshots,
   desktop + mobile; AC-11). Any tunnel is ephemeral, all visitors share one
   workspace and there is no per-session reset. The rc.4 60-second video passed
   public/mobile checks (AC-12) via an ephemeral review tunnel; rc.3 video is
   historical;
   social-preview artwork exists under `docs/social-preview/` and owner upload
   is pending.
4. **Network enforcement is layered but not host-complete.** ST-09 active mode
   passed 107/107 checks (17 read-only + 90 active); the host firewall is not
   applied. Source restriction relies on Docker reverse-DNS labels, the gateway
   and API share one destination allowlist, and Docker DNS/host channels remain
   outside container controls. Hostname-based destination control means DNS
   rebinding, DNS exfiltration, IPv6 and a compromised proxy remain documented
   residual risks (`infra/firewall/README.md`).
5. **Exposure surface wider than the target.** `port-relay` publishes Qdrant,
   n8n, masking-api and privacy-gateway on `127.0.0.1` in addition to the API.
   Localhost-only binding limits remote exposure but does not satisfy the
   specification's "UI is the sole local ingress" wording. n8n basic auth is
   disabled by default.
6. **Image pinning.** n8n and Qdrant use pinned tags, not digests; a full
   SBOM/SCA/image scan is still absent.
7. **Schema management.** Tables are created with SQLAlchemy
   `create_all`; there is no Alembic migration history. Upgrades of existing
   volumes are not guaranteed schema-compatible.
8. **Shared database user.** The gateway has its own database and image but
   uses the same PostgreSQL user as the ledger in Compose; per-service roles
   are not provisioned automatically.
9. **No native deletion/export.** The API exposes downloads for documents but
   not a workspace export or retention-driven deletion endpoint. Token-vault
   and capture TTLs are implemented; log/audit/backup retention defaults are
   policy targets, not automated jobs (see [privacy.md](privacy.md)).
10. **n8n end-to-end.** Workflow A calls `/v1/automation/imports`, which is
    registered in `pvcfo/api/routes/imports.py`; Workflow C uses the advice
    routes. Static workflow tests exist, but the n8n live import/publish and
    webhook smoke flow was not recorded as executed evidence.
11. **n8n export version.** Workflows are documented as built for n8n 3.7.x;
    the image tag is pinned (`n8nio/n8n:3.7.4`) but not digest-pinned, and the
    live import/publish/smoke flow was not recorded as executed evidence. Recheck
    import compatibility after an upgrade.
12. **Capture storage.** Capture files are local, mode `0600`, TTL-limited and
    redacted, but not encrypted by the application, and the path is a filesystem
    path rather than a separately access-controlled store (`SEC-09`).
13. **Same-workspace single user.** Multi-tenant isolation is not a goal.
    Workspace filters exist and the in-process ST-04 control exercises
    unauthenticated, CSRF and cross-workspace rejection; rc.4 local and public
    quick-tunnel acceptance exercised anonymous denial, CSRF and session-cookie
    isolation, but there is no public multi-user deployment or per-visitor
    workspace isolation.
