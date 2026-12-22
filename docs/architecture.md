# Architecture

Implementation snapshot for `v1.0.0-rc.1` (package version `1.0.0rc1`),
taken on 2026-12-22. The repository is the source of truth; this document
describes what the code and Compose files implement today, not the full target
vision. Requirement identifiers (for example `FR-12`, `SEC-01`) refer to
`PrivateVault_CFO_Technical_Specification_v1.0`.

Related contracts: [engineering-contracts.md](engineering-contracts.md),
[api-contract.md](api-contract.md), [rag.md](rag.md),
[privacy-gateway.md](privacy-gateway.md) and
[synthetic-corpus.md](synthetic-corpus.md).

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
| Ollama (optional) | External/local endpoint configured by settings | Not a Compose service | No Ollama container; embeddings default to deterministic hashing, local LLM default is `none`. Live local models were **not exercised** in this snapshot. |
| Financial engine | Python libraries `pvcfo.ledger`, `pvcfo.engine` | `api` | Deterministic Decimal/minor-unit calculations and scenario/forecast validation. |
| Privacy compiler | Python library `pvcfo.privacy` | `api` | Compiles the typed DTO and signs consent tokens; never in the gateway. |
| Financial Privacy Gateway | Separate FastAPI service + separate SQLAlchemy metadata/DB | `privacy-gateway` | No ledger, upload or token-vault database access; only policy, gateway DB and provider logic. |
| Public market adapter | Python library `pvcfo.market`, API route, and CLI `services/market-data/main.py` | `api` / operator CLI | Default `fixture`; `ecb` only when hybrid is enabled. No private inputs. |
| External providers | Provider adapters `mock` and `deepseek` | `privacy-gateway` | Live calls require `cloud_provider=deepseek`, `live_cloud_enabled=true` and an API key. With live disabled the adapter falls back to the mock provider. |
| Host firewall | nftables template + operator scripts in `infra/firewall/` | Linux host | **Not applied by tooling** and not exercised in automation; an optional defence-in-depth layer. |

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
    proxy -->|"allowlisted HTTPS CONNECT"| provider["External provider\napi.deepseek.com"]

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
  hosts in `PVC_FO_EGRESS_ALLOWLIST` (default `api.deepseek.com`).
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
| `hybrid` | `mock` unless live flags are set; policy destination `deepseek` | Started | `strict_hybrid` by default (`PVC_FO_HYBRID_MODE` can select `controlled_hybrid`) | Only the gateway can reach the gateway → proxy path; live calls additionally require `PVC_FO_LIVE_CLOUD_ENABLED=true` and `DEEPSEEK_API_KEY`. |
| `test` | `mock` | Started | `local_only` defaults; tests may enable hybrid | Adds `capture-sink`; mock-provider capture enabled. |
| `demo` | `mock` | Not started by the demo override | Forced `local_only`; hybrid disabled | Separate Compose project/volumes expected; uploads, live cloud and write labs are disabled by API guards. |

The local profile can operate without internet access during normal use once
images, base data and any optional local models are provisioned. "Offline
provisioning" itself is a deployment procedure, not an application feature.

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
    participant P as provider (mock or DeepSeek)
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

The gateway is the only process with a permitted provider egress path. The
provider request is assembled from a fixed system template plus the canonical
DTO; run/workspace identifiers and token maps are not included
(`policies/strict_hybrid.yaml`, `pvcfo/gateway/validation.py`).

The mock provider is the default and deterministic; `provider_label` is
`mock/replay`. A configured DeepSeek provider cannot be used until the live
flags are set, and the egress proxy remains deny-by-default for any destination
not in its allowlist.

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
| `pvcfo/benchmark/` | A–F benchmark harness, privacy/retrieval/forecast metrics, ST-01–ST-16 control lab (mostly in-process; ST-09 runs the read-only Docker/proxy verifier) | `FR-19`, `AC-01`–`AC-10` |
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
| Denials fail closed and never retry to a less restrictive policy. | Gateway state machine returns `DENIED` before provider call; no policy fallback; schema/policy/consent errors are non-retryable (`pvcfo/gateway/service.py`). | `test_gateway.py` (schema, PII, consent, budget, TTL, destination cases), `test_gateway_provider.py`. |
| Cloud proposals cannot act on the ledger. | Validator accepts only typed proposal enums, then recalculates locally; no execution path exists for payments, trading or account changes (`pvcfo/advisor/validator.py`). | `test_advisor_validator.py`. |
| Every action leaves sanitized, hash-chained audit evidence. | `pvcfo/audit/service.py` chains per-workspace events; gateway policy events are separately hash-chained; checkpoints are helper functions, not automatic external anchors. | `test_audit_chain.py`, `test_gateway_audit.py`; host-admin tamper resistance is out of scope (`SEC-08`). |
| Raw documents/PII do not appear in logs. | Access logs disabled in API entry point; audit payloads use ids/counts/digests; gateway validation logs only decision metadata. Code review plus masking/gateway tests. | `test_masking_masking.py`, `test_gateway.py` canary checks; formal log scan (`ST-06`) not present. |
| Default and demo deployments make no cloud calls. | Default Compose mode is `local_only`; mock provider unless live flags are set; demo guards reject uploads/hybrid/market refresh; egress-proxy absent in local/demo. | Code paths in `pvcfo/config.py`, `pvcfo/api/deps.py`, `pvcfo/api/routes/advice.py`; tests pending for demo/API guard suite. |
| Indexing is local and masked. | Embedding providers are local; default hashing; raw documents are not indexed; masked text only (`docs/rag.md`). | `test_rag_embeddings.py`, `test_rag_outbox.py`; live Ollama/fastembed **NOT RUN**. |

## 8. Deployment profiles

| Profile | How it is selected | Services started | Mode/provider | Intended use |
| --- | --- | --- | --- | --- |
| `local` | default `docker-compose.yml` | n8n, qdrant, postgres, api, masking-api, privacy-gateway, port-relay | `local_only`, `mock` | Private local deployment; no outbound provider path. |
| `hybrid` | `docker-compose.yml` + `docker-compose.hybrid.yml` | adds `egress-proxy`; enables hybrid in API/gateway | `strict_hybrid` (default), `controlled_hybrid` opt-in; live DeepSeek only with flags+key | Explicit consent-gated cloud advisory. Still mock/replay by default. |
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
| Market refresh | API route/CLI, fixture default | ECB fetch is only allowed with hybrid opt-in; no separate always-on adapter. |
| Benchmark/security lab | Python library in the API plus `scripts/run_benchmark.py` / `scripts/run_security_controls.py` and `/v1/benchmarks*`, `/v1/security/controls*` routes | Runs in-process/CLI; results are mock/replay and labelled. The security lab uses temporary SQLite, TestClient and fake clocks. |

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

1. **Not executed live paths.** No evidence for a live DeepSeek call, a real
   local Ollama/fastembed model, a passing Playwright browser run (the latest
   attempt failed), active direct-egress probes, the optional host firewall, or
   performance measurements. The ST-01–ST-16 control lab recorded 16 PASS;
   ST-09 is a read-only topology/proxy check against the live stack, not active
   egress testing or live-provider use.
2. **Benchmark and security lab are mock/replay.** The benchmark harness and
   API routes exist, and `benchmarks/results/latest.json` records a frozen
   mock/replay run (live status BLOCKED; retrieval ran against Qdrant).
   The React Benchmark & Security screen is present; screenshots under
   `docs/screenshots/` were captured against the dev mock and are not benchmark
   evidence. The mock utility ceiling is documented in the report.
3. **Public demo.** Demo mode restrictions and a demo Compose override exist,
   but no public deployment, session-isolation test, or AC-11 evidence exists.
4. **Network enforcement is layered but not host-complete.** The read-only
   ST-09 egress verifier passed 14 checks against the live stack (internal
   networks, gateway isolation, proxy allow/deny). Host firewall rules are
   optional and not applied by tooling, and active direct-egress probes
   (direct IP, DNS, IPv6, redirects) were not run. Egress-proxy destination
   control is hostname-based; DNS rebinding, DNS exfiltration, IPv6, and a
   compromised proxy are documented residual risks
   (`infra/firewall/README.md`).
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
    unauthenticated, CSRF and cross-workspace rejection; there is no public
    multi-user deployment or browser E2E for this.
