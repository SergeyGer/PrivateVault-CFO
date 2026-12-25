# Deployment guide

PrivateVault CFO is a local-first stack. The default deployment is a single
Docker Compose project on one Linux host, with every UI/API port bound to
`127.0.0.1`. Nothing in the local or demo profiles calls a cloud provider; the
hybrid profile adds a single allowlisted egress proxy. This document covers
profiles, trust boundaries, configuration, n8n bootstrap, builds, backups,
secret rotation and evidence.

**Current snapshot:** `v1.0.0-rc.4` (2026-12-25; package metadata `1.0.0rc4`).
The rc.4 release tag `v1.0.0-rc.4` is published and final provenance is PASS. rc.4 adds the
RAG-HARD-01 evidence/abstention gate, the completed Arm E repeat matrix (3/3
repeats plus a 7B post-selection reference), and security hardening. The
OpenRouter app request config passes and the target inference key's effective
`data_policy.zdr_required` is **true for all five model groups** (API-verified
2026-12-25T08:49Z); paid- and free-model training are disabled; the two
approved models are available via Azure. The signed owner evidence confirms the
dedicated **PrivateVault-CFO-Privacy** guardrail in the existing Default
Workspace (not a workspace-wide default), Safety Retention exceptions off,
logging/Broadcast/data-use discount off, exclusive account/key use and the
reviewed residual USD 0.01252510. Final read-only verification is
`ready_for_closure` / `owner_attested_ready`; PV-1301 is **PASS**; global account
privacy is unchanged and no account-wide claim is made.
`OPENROUTER_MANAGEMENT_KEY` stays intentionally absent. The exposed n8n owner password was rotated and validated,
and the obsolete old-salt `.env` backup was validated and removed. The host
firewall is **not applied** and no host change was made. The rc.4 demo/video
evidence reports `1.0.0rc4`; the local API image may still report
`1.0.0rc3` and the final local/demo images still need a rebuild from the rc.4
commit. The latest acceptance
matrix records 12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN; the rc.4 public demo and
video pass AC-11/AC-12 via ephemeral quick tunnels. `v1.0.0` is not authorized.
See
[security-testing.md](security-testing.md) and
[release-provenance.md](release-provenance.md).

Related documents: [n8n workflows](n8n-workflows.md),
[operator runbook](runbook.md), [firewall/egress notes](../infra/firewall/README.md),
[API contract](api-contract.md), [engineering contracts](engineering-contracts.md).

## 1. Prerequisites

* Linux host with Docker Engine 24+ and the Compose v2 plugin (`docker compose`).
  BuildKit is recommended for image builds (Compose v2 uses it by default).
* Python 3.12 and Node 22/npm 10 for the non-container developer workflow.
* GNU Make, `curl`, `git`, and enough disk for images (`api` includes tesseract
  and the Python dependency set).
* A populated `.env` (copy `.env.example` and rotate every placeholder). For
  the Compose stack, `.env` must contain at least: `POSTGRES_PASSWORD`,
  `QDRANT_API_KEY`, `N8N_ENCRYPTION_KEY`, `PVC_FO_API_TOKEN`,
  `PVC_FO_UI_PASSWORD`, `PVC_FO_SESSION_SECRET`, `PVC_FO_CONSENT_SECRET`,
  `PVC_FO_GATEWAY_SERVICE_TOKEN`, `MASKING_SALT`.
* Ports `8000` (API/UI), `8001` (masking API), `8002` (privacy gateway), `5678`
  (n8n), `6333` (Qdrant) are free on `127.0.0.1` for the local/hybrid stack.

`make setup` creates `.venv`, installs the Python package with dev extras, and
installs the frontend/e2e npm dependencies. It copies `.env.example` to `.env`
only if `.env` is absent.

## 2. Services, profiles and ports

All services live in `docker-compose.yml`; profile-specific overrides are
separate files:

| Profile | Command | Services started | Provider / egress |
| --- | --- | --- | --- |
| local (default) | `make up` or `docker compose up -d --build` | postgres, qdrant, api, masking-api, privacy-gateway, n8n, port-relay | mock/replay only; egress-proxy not started; no live cloud |
| hybrid | `make hybrid-up` or `docker compose -f docker-compose.yml -f docker-compose.hybrid.yml up -d --build` | local services + egress-proxy | API hybrid modes enabled; gateway points at egress-proxy; OpenRouter is the default provider; live cloud still requires `PVC_FO_LIVE_CLOUD_ENABLED=true` and the selected provider key (DeepSeek direct remains selectable) |
| demo | `make demo-up` (project `pvcfo-demo`) | postgres, qdrant, api, masking-api, privacy-gateway, port-relay | demo mode enforced by API (no uploads/imports, no live cloud, no benchmark/security writes, no market refresh); separate project, volumes, container prefix and ports |
| test | `make test-up` (project `pvcfo-test`) | local services + egress-proxy + capture-sink | mock provider, fixture market data, deterministic capture sink; separate project/ports |

`docker compose config` (and the same command with each override file) validates
the merge without starting anything. `docker compose -f docker-compose.yml -f
docker-compose.hybrid.yml config` resolves egress-proxy even though the base
service declares `profiles: [hybrid, test]`; the overrides clear that profile
list with `profiles: !reset []` (Compose spec support required, available in
Compose v2.40 as used here).

### Services

| Service | Image / build | Internal port | Host binding | Notes |
| --- | --- | --- | --- | --- |
| postgres | `postgres:16-alpine` | 5432 | none | databases `pvcfo` and `pvcfo_gateway` (init script); no host port |
| qdrant | `qdrant/qdrant:v1.21.0` | 6333 | `127.0.0.1:6333` via relay | API-key protected; existing `qdrant_data` volume preserved |
| api | `services/api/Dockerfile` | 8000 | `127.0.0.1:8000` via relay | built React UI + FastAPI; tesseract fallback |
| masking-api | `services/masking-api/Dockerfile` | 8001 | `127.0.0.1:8001` via relay | tesseract, PDF/image extraction, token vault |
| privacy-gateway | `services/privacy-gateway/Dockerfile` | 8002 | `127.0.0.1:8002` via relay | minimal image, no tesseract; own DB |
| n8n | `n8nio/n8n:3.7.4` | 5678 | `127.0.0.1:5678` via relay | owner UI/dev webhooks; existing `n8n_data` volume preserved |
| port-relay | `infra/port-relay/Dockerfile` | 8000/8001/8002/5678/6333/8080 | `127.0.0.1:...` | publishes localhost ports for the internal backend |
| egress-proxy | `infra/egress-proxy/Dockerfile` | 3128 | none (internal only) | hybrid/test profiles |
| capture-sink | `infra/capture-sink/Dockerfile` | 8080 | `127.0.0.1:18080` via relay (test only) | test profile |

The **demo** stack uses project `pvcfo-demo`/prefix `pvcfo-demo` and ports
`28000` (API), `28001` (masking), `28002` (gateway), `25678` (n8n), `26333`
(Qdrant) so it can run alongside the local stack. The **test** stack uses
`pvcfo-test` and ports 29000/29001/29002/25679/26334/18080. Host bindings are
always `127.0.0.1`.

### Why a port relay?

Docker does not publish ports for containers attached only to an `internal`
network (verified on the target Docker 29 host). To keep the backend network
strictly internal *and* keep localhost-only UI/API/n8n/Qdrant access, the
`port-relay` container joins:

* `pvcfo-net` — internal bridge shared with all backend services; and
* `pvcfo-edge` — non-internal bridge with
  `com.docker.network.bridge.enable_ip_masquerade=false`. Docker can publish
  host ports from this network, but containers on it have no NATed internet
  egress.

The relay only forwards TCP bytes (no TLS termination, no payload logging) from
the published localhost ports to the service DNS names. Backend containers
themselves have no host ports and no internet route. `pvcfo-edge` is not
reachable from any other container and only `port-relay` joins it.

### Networks and trust boundaries

| Network | Internal? | Members | Purpose |
| --- | --- | --- | --- |
| `pvcfo-net` | yes | postgres, qdrant, api, masking-api, privacy-gateway, n8n, port-relay, egress-proxy (hybrid/test), capture-sink (test) | service-to-service traffic; no internet route |
| `pvcfo-edge` | no (IP masquerade disabled) | port-relay only | lets Docker publish localhost bindings without giving the backend internet |
| `egress-net` | no | egress-proxy only (hybrid/test) | the only network with NATed internet egress |

* The browser talks only to the local API (port 8000); the API proxies gateway
  inspection calls. The browser never talks to the privacy gateway.
* The privacy gateway reaches provider endpoints only through
  `http://egress-proxy:3128` (`PVC_FO_EGRESS_PROXY_URL`). The API reaches the
  allowlisted ECB endpoint through `PVC_FO_MARKET_PROXY_URL`. The proxy only
  allows `CONNECT` to the effective allowlist (`PVC_FO_EGRESS_ALLOWLIST` plus
  `_EXTRA`; defaults include `api.deepseek.com`, `openrouter.ai` and
  `www.ecb.europa.eu`), only from the gateway/API source containers, and denies
  IP literals and non-allowlisted hosts.
* n8n calls only `http://api:8000` using `$env.PVC_FO_SERVICE_TOKEN` (mapped
  from `PVC_FO_API_TOKEN`), and has no internet route. Inbound n8n webhooks are
  reachable only through the host-bound `127.0.0.1:5678`.
* `capture-sink` (test profile) lives only on `pvcfo-net`; its host port goes
  through the relay.
* The optional host firewall (`infra/firewall/apply.sh`) drops Docker bridge
  egress to public destinations except from the egress network. It is **not
  applied** by Compose or Make, and no host `inet pvcfo_egress` table is present
  on the shared host; the template was tested only in isolated network
  namespaces. See `infra/firewall/README.md`, including the honest residual
  limitations.

## 3. Docker images

* `services/api/Dockerfile`: multi-stage Node 22 build of `apps/web`, then a
  Python 3.12-slim runtime with tesseract (eng+deu), non-root uid/gid 10001,
  read-only root filesystem compatible, writable `/app/data` volume only,
  healthcheck on `/health/live`.
* `services/masking-api/Dockerfile`: Python 3.12-slim + tesseract, non-root,
  data volume for the token vault, healthcheck on `/health/live` (port 8001).
* `services/privacy-gateway/Dockerfile`: minimal Python 3.12-slim image without
  tesseract/OCR/PDF/vector libraries; non-root; capture/data volume; healthcheck
  on `/health/live` (port 8002). Its database is the separate `pvcfo_gateway`
  database (`PVC_FO_GATEWAY_DATABASE_URL`), with no ledger DB credentials.
* The project is installed editable in `/app` so `pvcfo.config.REPO_ROOT`
  resolves to `/app` and relative policy/schema/web paths work.
* `.dockerignore` excludes `.env`, `.venv`, node_modules, data, evidence and
  other local artifacts. No secrets are baked into images.
* The API, masking and gateway containers run with `read_only: true`,
  `cap_drop: [ALL]`, `no-new-privileges`, and a `/tmp` tmpfs. Writable state is
  limited to `/app/data` (named volumes: `api_data`, `masking_data`,
  `gateway_data`). n8n, Qdrant and PostgreSQL need writable state/volumes and
  are not read-only. n8n runs as the image's `node` user; Postgres drops
  privileges after its entrypoint; Qdrant's upstream image runs as root (an
  upstream image limitation).

## 4. Configuration (`.env`)

Compose substitutes secrets from `.env` at `docker compose` time; the full file
is not injected into every container. Only the service-specific variables
listed in `docker-compose.yml` are passed.

Important variables (see `.env.example` for the full list):

| Variable | Purpose |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD` | ledger DB credentials; gateway DB is `pvcfo_gateway` in the same instance |
| `QDRANT_API_KEY` | Qdrant API key; passed to Qdrant and API |
| `N8N_ENCRYPTION_KEY` | n8n data encryption; never rotate casually |
| `N8N_OWNER_EMAIL`, `N8N_OWNER_PASSWORD`, `N8N_API_KEY` | owner login and public-API key; bootstrap manages the key if missing/invalid |
| `PVC_FO_API_TOKEN` | automation Bearer token for API; masking-service token; passed to n8n as `PVC_FO_SERVICE_TOKEN` |
| `PVC_FO_GATEWAY_SERVICE_TOKEN` | API ↔ gateway `X-Service-Token` |
| `PVC_FO_CONSENT_SECRET` | signs consent tokens; shared by API and gateway |
| `MASKING_SALT` | deterministic masking key; rotating it changes tokenization/account matching |
| `PVC_FO_UI_PASSWORD`, `PVC_FO_SESSION_SECRET` | local UI login/session signing |
| `PVC_FO_COOKIE_SECURE` | set `true` only when serving the UI over HTTPS (default false for localhost HTTP) |
| `PVC_FO_CLOUD_PROVIDER`, `PVC_FO_LIVE_CLOUD_ENABLED`, `DEEPSEEK_API_KEY` | provider selection, explicit live-cloud opt-in, and DeepSeek direct key (hybrid) |
| `PVC_FO_HYBRID_CLOUD_PROVIDER`, `PVC_FO_HYBRID_CLOUD_MODEL` | hybrid override defaults: `openrouter` / `openai/gpt-4.1-mini` |
| `OPENROUTER_API_KEY` | injected **only** into `privacy-gateway`; required for live OpenRouter calls |
| `PVC_FO_OPENROUTER_MODEL_ALLOWLIST`, `PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST` | runtime model allowlist (reference: `openai/gpt-4.1-mini,openai/gpt-4.1-nano`) and provider allowlist (`azure`) |
| `PVC_FO_OPENROUTER_ZDR`, `PVC_FO_OPENROUTER_DATA_COLLECTION`, `PVC_FO_OPENROUTER_PROMPT_LOGGING`, `PVC_FO_OPENROUTER_SAFETY_RETENTION`, `PVC_FO_OPENROUTER_STRUCTURED_OUTPUTS` | OpenRouter routing/privacy flags; defaults `true`, `deny`, `false`, `false`, `true`. The signed owner evidence confirms the dedicated project-key guardrail with Safety Retention excluded; API effective ZDR is true all five groups (2026-12-25T08:49Z); final verification is `ready_for_closure` / `owner_attested_ready`; PV-1301 is PASS; no account-wide claim. |
| `PVC_FO_EMBEDDING_PROVIDER`, `PVC_FO_EMBEDDING_MODEL`, `PVC_FO_EMBEDDING_DIM` | local embedding provider (`hashing` default, optional `fastembed`/`ollama`) |
| `PVC_FO_LOCAL_LLM_PROVIDER`, `PVC_FO_LOCAL_LLM_BASE_URL` | optional local Ollama chat provider; default `none` |
| `PVC_FO_MARKET_PROVIDER`, `PVC_FO_MARKET_PROXY_URL` | `fixture` default; hybrid ECB refresh uses the egress proxy |
| `PVC_FO_EGRESS_ALLOWLIST`, `PVC_FO_EGRESS_ALLOWLIST_EXTRA` | egress proxy hostname allowlist (defaults include `api.deepseek.com`, `openrouter.ai`; extra `www.ecb.europa.eu`) |
| `PVC_FO_CONTAINER_PREFIX` | container name prefix for running stacks side by side (default `pvcfo`) |
| `PVC_FO_*_PUBLISH_PORT` | optional localhost port overrides (API/masking/gateway/n8n/Qdrant/capture-sink) |

Compose template syntax `${VAR:?message}` is used for required secrets: Compose
refuses to render the stack rather than starting with an empty password/token.

`.env` is git-ignored. Restrict it to the deployment user (`chmod 600 .env`) and
never commit it. `.env.example` contains placeholders only.

### Local (non-container) development

```bash
make setup
make dev-masking   # 127.0.0.1:8001
make dev-gateway   # 127.0.0.1:8002
make dev-api       # 127.0.0.1:8000 (serves apps/web/dist built by make web-build)
make web-build
```

Local processes read `.env` directly and default to SQLite/Qdrant on
`127.0.0.1` (see `.env` / `config.py`). Override `PVC_FO_QDRANT_URL`,
`PVC_FO_MASKING_URL` and `PVC_FO_GATEWAY_URL` if you run the Compose
infrastructure while developing on the host. The API falls back to in-process
masking when `PVC_FO_MASKING_URL` is empty.

`apps/web` is built with `npm --prefix apps/web run build` (Vite, no CDN or
external assets). `make web-build` produces `apps/web/dist`; the API image
performs the same build in its Node stage.

## 5. First start and health checks

```bash
cp .env.example .env      # if needed; edit every secret
make up                   # local profile; builds images, creates volumes
docker compose ps
curl -fsS http://127.0.0.1:8000/health/live
curl -fsS http://127.0.0.1:8000/health/ready | jq .
curl -fsS http://127.0.0.1:5678/healthz
```

The API's `/health/ready` reports database, Qdrant, gateway, masking and
policy status. Postgres initialises both `pvcfo` and `pvcfo_gateway` on first
creation of `postgres_data`. Qdrant, n8n, API and gateway data live in named
volumes; `docker compose down` (without `-v`) preserves them.

Seed synthetic demo data (idempotent; prefers a running demo or local API
container, otherwise the local `.env` database):

```bash
make seed-demo
```

`make up` starts n8n but does not import workflows by itself. Run the bootstrap
once the API container exists (the workflows can be imported earlier; they
only call the API when triggered):

```bash
make n8n-bootstrap
make n8n-smoke             # requires the API stack to be ready
```

### n8n bootstrap

`scripts/bootstrap_n8n.py` is idempotent:

1. waits for n8n `/healthz`; checks the configured `N8N_API_KEY` against
   `GET /api/v1/workflows`;
2. if the key is missing/invalid, logs in as the owner via n8n's REST API,
   runs first-run owner setup only if n8n reports setup pending, creates a
   scoped API key (`pvcfo-automation-full`) and stores it in `.env` and
   `~/.config/pvcfo/n8n_api_key` (mode 0600);
3. creates/updates `PVC_Workflow_A_Ingestion` and `PVC_Workflow_C_Advice` from
   `workflows/n8n/*.json`, publishes them, polls publication status and
   verifies `active=true` and matching node/settings content;
4. optionally recreates n8n from Compose to apply environment changes:
   `scripts/bootstrap_n8n.py --recreate-n8n` (runs `docker compose up -d
   --force-recreate n8n`; named volumes are preserved, owner/API key/workflows
   survive).

The existing owner, API keys and workflows are never deleted or rotated by the
script. The n8n container receives `PVC_FO_API_URL=http://api:8000` and
`PVC_FO_SERVICE_TOKEN` from Compose, plus execution-data pruning env
(`EXECUTIONS_DATA_SAVE_ON_SUCCESS=none`, `EXECUTIONS_DATA_SAVE_ON_ERROR=none`,
`EXECUTIONS_DATA_PRUNE=true`, `EXECUTIONS_DATA_MAX_AGE=1`). The workflows
themselves also set save/redaction settings. Details and payload examples are
in [n8n-workflows.md](n8n-workflows.md).

Webhook URLs (verified on n8n 3.7.4 by importing and publishing through the
public API, then calling `/webhook/...`):

* `POST http://127.0.0.1:5678/webhook/pvcfo/import`
* `POST http://127.0.0.1:5678/webhook/pvcfo/advice`

## 6. Profiles in practice

### Hybrid (explicit live opt-in)

```bash
# Default hybrid destination is OpenRouter; live is off until explicitly enabled.
# For live OpenRouter calls set these in .env:
#   OPENROUTER_API_KEY=sk-or-v1-...
#   PVC_FO_LIVE_CLOUD_ENABLED=true
#   PVC_FO_HYBRID_CLOUD_PROVIDER=openrouter
#   PVC_FO_HYBRID_CLOUD_MODEL=openai/gpt-4.1-mini
#   PVC_FO_OPENROUTER_MODEL_ALLOWLIST=openai/gpt-4.1-mini,openai/gpt-4.1-nano
#   PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST=azure
# DeepSeek direct remains selectable:
#   PVC_FO_HYBRID_CLOUD_PROVIDER=deepseek
#   DEEPSEEK_API_KEY=<real key>
make hybrid-up
docker compose -f docker-compose.yml -f docker-compose.hybrid.yml ps
```

With live disabled, the gateway and API use the deterministic mock provider even
though the hybrid destination is configured. With live enabled, only the
gateway process holds the OpenRouter/DeepSeek transport; it uses `httpx` with
`PVC_FO_EGRESS_PROXY_URL=http://egress-proxy:3128`, so any provider call must
pass the proxy's hostname allowlist and source restriction. The API is still the
only browser-facing service; the gateway has no direct internet route. Cloud
credentials are never needed for add/import/advice local-only flows. The
OpenRouter key is passed only to the gateway; the API process never receives it.

`PVC_FO_HYBRID_MODE=controlled_hybrid` can be set in `.env` to select the
controlled policy instead of `strict_hybrid`. `PVC_FO_OPENROUTER_ZDR` must be
`true`, `PVC_FO_OPENROUTER_DATA_COLLECTION` must be `deny`, and
`PVC_FO_OPENROUTER_SAFETY_RETENTION` must remain `false`; the gateway rejects
invalid provider/model allowlists or Safety Retention providers before egress.
Effective ZDR-only requires the owner's **separate project-key Guardrail
Policy in the existing Default Workspace** (owner decision; global account
privacy unchanged), because request-level `zdr` follows that guardrail/account
setting. **rc.4 status is PASS (PV-1301)**
(`evidence/v1.0.0-rc.4/security/openrouter_privacy.json`): with the signed
owner evidence the final read-only verification is `ready_for_closure` /
`owner_attested_ready`; the target inference key's effective `zdr_required` is
**true for all five groups** (API-verified 2026-12-25T08:49Z);
`paid_model_training_disabled=true` and `free_model_training_disabled=true`;
the two approved models are available via Azure.
`OPENROUTER_MANAGEMENT_KEY` is intentionally absent, so guardrail assignment,
key exclusivity, Safety Retention exclusion, the exact allowlist and
prompt/observability logging remain owner-attested, not independently verified.
The owner must create/assign a dedicated **PrivateVault CFO** Guardrail Policy
to the target key and not make it a workspace-wide default. Complete the
sanitized owner attestation steps in
[openrouter-zdr-owner-actions.md](openrouter-zdr-owner-actions.md) before
claiming any ZDR-only or account-wide outcome, and rerun after the target-key
flags flip true.

### Local model runtime (reference VPS)

For local semantic retrieval, install the optional fastembed extra and use a
separate Qdrant collection:

```bash
.venv/bin/pip install -e ".[embeddings]"
# PVC_FO_EMBEDDING_PROVIDER=fastembed
# PVC_FO_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
# PVC_FO_EMBEDDING_DIM=384
# PVC_FO_QDRANT_COLLECTION=pvcfo_bench_fastembed_minilm_v1
.venv/bin/python scripts/run_retrieval_eval.py \
  --collection pvcfo_bench_fastembed_minilm_v1 \
  --skip-scanned --skip-receipts \
  --output evidence/v1.0.0-rc.2/retrieval/retrieval_eval_fastembed_multilingual_minilm.json
```

That command reproduces the historical rc.2 text-only run. The rc.3 extended
run uses the 180-question v2 set and does not skip scans/receipts; see
[retrieval-extended.md](retrieval-extended.md). The rc.4 release gate is
RAG-HARD-01 on the frozen 235-query held-out set plus 58 expanded unanswerables;
see [rag-hard-gate.md](rag-hard-gate.md).

The reference VPS is CPU-only (12 vCPU AMD EPYC, 47 GiB RAM, no GPU, AVX2). An
Ollama 0.40.25 systemd service listens on `127.0.0.1:11434` with
`qwen2.5:7b-instruct-q4_K_M`, `bge-m3:latest` and 4B candidates. On the shared
service, CPU inference was too slow for direct benchmark use (three-text bge-m3
batch 292.8 s including load; qwen7B ~0.04 tok/s; 7B load >3 min; 4B loads often
>300 s). A dedicated local Ollama instance with reduced `num_thread`/`num_ctx`/
`num_batch` and a resumable server pool completed the rc.2 text-only bge-m3
evaluation; rc.3 extended retrieval re-ran all providers with OCR-seeded scans
and receipts (203 docs/448 chunks); rc.4 RAG-HARD-01 passes on a new frozen
235-query set plus 58 expanded unanswerables (BGE-M3 primary; Tx R@10
1.000000, Doc R@10 0.994350, precision 0.988701/0.985876, detection 1.000000,
false abstention 0.000000, false citations 0, oracle 120/120). rc.4 Arm E
completed 3/3 held-out repeats (120/120 E+F each, combined utility 0.867361;
7B post-selection reference, 12 attempted/9 complete/3 parse errors); the
selected model remains `qwen2.5:3b-instruct-q4_K_M`. The Ollama provider
code/tests are retained; no Ollama container is part of Compose. An ASUS NUC is
an optional secondary reference platform, not required. See
[rag-hard-gate.md](rag-hard-gate.md), [arm-e.md](arm-e.md) and
[retrieval-extended.md](retrieval-extended.md).

### Demo

```bash
make demo-up
make seed-demo
curl -fsS http://127.0.0.1:28000/v1/demo/status
```

The demo project has its own networks, named volumes, container prefix and
host ports. API-side demo restrictions (`PVC_FO_DEMO_MODE=true`) block uploads,
arbitrary imports, live cloud, benchmark/security run writes and market refresh.
Do not add `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY` or live flags to a demo
stack. The demo override does
not include the port 8000/8001/8002/etc. bindings; use the demo ports above.

To reset demo data, stop the demo project and remove **only its** volumes
(destructive, demo-only):

```bash
make demo-down
docker compose -p pvcfo-demo -f docker-compose.yml -f docker-compose.demo.yml down -v
make demo-up && make seed-demo
```

Never use `down -v` against the local/hybrid/test project unless you intend to
destroy its data.

### Test

```bash
make test-up
docker compose -p pvcfo-test -f docker-compose.yml -f docker-compose.test.yml ps
```

Test profile env: local-only mode, mock cloud provider, fixture market data,
mock captures enabled, `capture-sink` internal service, egress-proxy started.
Ports: API 29000, masking 29001, gateway 29002, n8n 25679, Qdrant 26334,
capture-sink 18080. Tear down with `make test-down` (volumes preserved).

## 7. Egress controls and firewall

Three layers:

1. **Compose network topology** (always on): internal `pvcfo-net`, NAT-less
   relay edge, proxy-only `egress-net`.
2. **Egress proxy allowlist and source restriction** (always on in hybrid/test):
   stdlib CONNECT proxy in `infra/egress-proxy/proxy.py`;
   `PVC_FO_EGRESS_ALLOWLIST` + `_EXTRA` must stay aligned with the policy
   destination hosts. `scripts/dev_static_checks.py` checks alignment in CI. The
   proxy allows only the gateway and API source containers, denies plain HTTP
   forwarding, IP literals and non-allowlisted hosts, and logs only
   decision/method/host/port/reason.
3. **Host firewall** (optional, **not applied**): `infra/firewall/apply.sh`
   renders `nftables.conf` for the detected egress subnet and installs the
   `inet pvcfo_egress` table. It is not applied on the shared host; the template
   was tested only in isolated network namespaces (8/8). See its README for the
   rules, verification matrix and residual limitations.

Verify the running topology and active egress checks:

```bash
.venv/bin/python infra/scripts/verify_egress_matrix.py            # read-only
.venv/bin/python infra/scripts/verify_egress_matrix.py --active --json
.venv/bin/python scripts/active_egress_tests.py --json \
  --evidence-dir evidence/v1.0.0-rc.4/security/egress
.venv/bin/python scripts/verify_network_enforcement.py
```

The rc.4 active matrix passed **107/107** checks (17 read-only + 90 active),
plus redirect 16/16 and isolated nftables netns 8/8; `network_enforcement.json`
and `deployment_config.json` record loopback-only published ports and the
proxy/gateway allowlists:
direct DNS/HTTPS/IP/IPv6 denied, proxy CONNECT denied for example/IP/IPv6/
loopback/plain HTTP, source restriction enforced, allowed gateway OpenRouter
models and API ECB paths reachable only via the proxy, market sidecar wrote
rates, redirect follow-up denied, and the isolated nftables test passed 8/8.
The verifier reports FAIL for backend containers with non-internal networks,
more than one container on the egress network, a relay edge network that does
not disable masquerading, or wrong proxy allow/deny decisions. Missing
containers are reported as SKIP. `tests/integration/test_egress_proxy.py`
exercises allow/deny CONNECT, hostname and IP-literal rules in-process;
`test_active_egress.py` includes an opt-in live suite.

## 8. Backup and restore

Named volumes: `postgres_data`, `qdrant_data`, `n8n_data`, `api_data`,
`masking_data`, `gateway_data` (plus `capture_data` in the test project). Named
volumes are preserved by `make down`/`docker compose down`; only `down -v` or
`docker volume rm` deletes them.

### PostgreSQL (ledger + gateway)

Online logical backups (no stack stop required):

```bash
set -a; . ./.env; set +a
mkdir -p backups
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "backups/pvcfo-$(date +%F).dump"
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d pvcfo_gateway -Fc > "backups/pvcfo-gateway-$(date +%F).dump"
```

Restore into a running fresh database (stop API/n8n workers first):

```bash
docker compose stop api n8n privacy-gateway
docker compose exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists < backups/pvcfo-YYYY-MM-DD.dump
docker compose exec -T postgres pg_restore -U "$POSTGRES_USER" -d pvcfo_gateway --clean --if-exists < backups/pvcfo-gateway-YYYY-MM-DD.dump
docker compose start api n8n privacy-gateway
```

For a volume-level cold backup, stop the stack and archive the volumes with a
helper container (adjust the project prefix; demo/test projects have different
volume prefixes):

```bash
docker run --rm -v privatevault-cfo_postgres_data:/data:ro -v "$PWD/backups:/backup" \
  alpine tar czf /backup/postgres_data-$(date +%F).tgz -C /data .
```

### Qdrant and other volumes

Qdrant stores derived RAG vectors; the authoritative data is the ledger DB and
the outbox, so a lost Qdrant volume can be rebuilt from the outbox/rebuild
tooling after restoring Postgres. For a cold copy, archive `qdrant_data` the
same way as the Postgres volume while the stack is stopped. `api_data` contains
uploaded files and generated artifacts; `masking_data` contains the local token
vault (needed to detokenize existing tokens; treat it as sensitive);
`gateway_data` contains gateway captures (TTL-bounded) and fallback SQLite data.
`n8n_data` contains owner credentials, API keys and workflow versions; workflows
are reproducible from `workflows/n8n/` and the API key can be recreated by
bootstrap, but the n8n encryption key in `.env` must be backed up separately
(without it n8n cannot decrypt stored credentials/owner data).

Restore procedure: stop the stack, restore the volumes/DB, start the stack, run
`make n8n-bootstrap` if n8n data was lost, verify `/health/ready`,
`GET /v1/audit/verify` and `make n8n-smoke`. Test restores on a scratch project
before relying on them.

## 9. Secrets rotation

Rotate by editing `.env`, then recreating the affected containers. Never commit
`.env`; back it up securely. A concise checklist:

| Secret | Rotation notes |
| --- | --- |
| `PVC_FO_API_TOKEN` | Used by API automation auth, masking service auth and n8n. Update `.env`, then `docker compose up -d --force-recreate api masking-api n8n` (hybrid: same plus any overrides). Existing external callers must use the new token. |
| `PVC_FO_UI_PASSWORD`, `PVC_FO_SESSION_SECRET` | Recreate `api`; rotating the session secret logs out UI sessions. |
| `PVC_FO_GATEWAY_SERVICE_TOKEN` | Shared by API and gateway: update both and recreate `api privacy-gateway` together. |
| `PVC_FO_CONSENT_SECRET` | Shared by API and gateway: rotate together, recreate both. Outstanding consent tokens become invalid (expected). |
| `MASKING_SALT` | Rotating changes deterministic tokens/fingerprints and account matching. Plan a re-mask/re-index; do not rotate casually. `masking_data` vault is keyed from salt/encryption key. |
| `DEEPSEEK_API_KEY` | Rotate at the provider, update `.env`, recreate `privacy-gateway` (and `api` for provider labels). Keep live disabled until verified. |
| `OPENROUTER_API_KEY` | Rotate at OpenRouter, update `.env`, recreate `privacy-gateway` only (the key is not mounted in `api`). Keep `PVC_FO_LIVE_CLOUD_ENABLED=false` until the new key and the project-key ZDR-only guardrail are verified. **rc.4:** app request config passes, target-key effective `zdr_required` is true for all five groups (API-verified 2026-12-25T08:49Z), models are available via Azure and the signed owner evidence yields `ready_for_closure` / `owner_attested_ready`; PV-1301 is PASS. No account-wide claim. |
| `QDRANT_API_KEY` | Update Qdrant and API together (Qdrant reads `QDRANT__SERVICE__API_KEY` from `.env`); recreate both. |
| `POSTGRES_PASSWORD` | Change in `.env` and in the database (`ALTER USER ... PASSWORD ...`) then recreate API/gateway; role password is set on first init only. |
| `N8N_ENCRYPTION_KEY` | Do not rotate without a full n8n data migration; losing it loses encrypted data. |
| `N8N_API_KEY` | If invalid, `make n8n-bootstrap` logs in as owner and creates a new scoped key, saving it to `.env` and the key file. Old keys are not deleted automatically (remove unused ones in n8n). |
| `N8N_OWNER_PASSWORD` | Change in the n8n UI first, then update `.env`. The bootstrap never resets the owner. **rc.4:** the exposed owner password was rotated (bcrypt hash updated in the n8n volume, `.env` updated atomically, new login 200 and both workflows active; evidence `evidence/v1.0.0-rc.4/security/n8n_owner_password_rotation.json`). |

For the UI, use a strong password; basic-auth env variables in `.env` are legacy
and not required for owner login. Set `PVC_FO_COOKIE_SECURE=true` only when a
TLS-terminating reverse proxy is in front of the API. The production
`MASKING_SALT` was rotated in rc.3 (fingerprints `033db5b2b7c5d3d8` ->
`50205bab5ed7b0dd`; old backup under ignored `data/backups/env/`, mode 0600),
services recreated with `up -d --no-build`, default workspace 101 docs/210
chunks remasked, Qdrant 1,165 points verified and audit chain 403->405. In rc.4
the obsolete backup was validated (101/101 documents reproducible, 210/210
chunk hashes valid, 4/4 identifier hashes match, audit chain valid at 413
events, Qdrant verified; isolated logical-restore test passed) and securely
removed. Recovery uses a current PostgreSQL backup plus the current `.env`
active salt; the old-salt backup is not needed. See
`evidence/v1.0.0-rc.4/security/salt_backup_cleanup.json` and rotate any
remaining exposed values.

## 10. Evidence and release verification

`scripts/verify_release.py` runs suites and writes:

```
evidence/<release>/<suite>/
  manifest.json   junit.xml   metrics.json   logs/{stdout,stderr}.log   checksums.sha256
evidence/<release>/manifest.json   checksums.sha256
```

Suites are `lint`, `static`, `unit`, `integration`, `security`, `e2e`,
`benchmark`. A suite with missing tests/prerequisites is recorded as SKIPPED;
`--strict` makes skips fail. Commands:

```bash
make evidence                          # all suites, skips allowed; RELEASE defaults to package version
make evidence RELEASE=v1.0.0-rc.4 SUITE=unit
make verify-release RELEASE=v1.0.0-rc.4   # strict release gate
```

`lint` runs `ruff check .` plus `compileall`; `static` runs
`scripts/dev_static_checks.py` (schema/policy parse, secret scan, workflow
validation, egress allowlist alignment); `unit`/`integration`/`security` run
pytest suites (JUnit XML is captured); `e2e` drives the Playwright project in
`tests/e2e` against `E2E_BASE_URL`; `benchmark` runs `scripts/run_benchmark.py`
(deterministic mock/replay A–F report). The rc.4 RAG-HARD-01, Arm E, acceptance,
security/egress and provenance evidence are separate artifacts under
`evidence/v1.0.0-rc.4/{acceptance,rag-hard,arm-e,security,benchmark,public-demo,screenshots,e2e,video,provenance}/`
and are not produced by the `benchmark` suite. The rc.3 live repeats, extended
retrieval, risk and reasoning evidence remain under `evidence/v1.0.0-rc.3/`;
the rc.2 smoke/benchmark remains under `evidence/v1.0.0-rc.2/`. Integration/e2e
suites expect the appropriate stack or services to be running; offline suites
may skip. rc.4 final provenance is PASS; the rc.4 public demo and video pass
AC-11/AC-12. Verify artifact integrity
with:

```bash
cd evidence/<release>
sha256sum -c checksums.sha256
```

CI (`.github/workflows/ci.yml`) runs Python lint/compile, unit tests (with
tesseract installed), frontend `npm ci`/typecheck/build, the static
schema/secret scan, new `security-controls` and `rag-gate` jobs, and
integration tests with a Qdrant service; a scheduled/manual job runs nightly
integration/security suites. No real secrets are stored in CI; Qdrant uses a
CI-only placeholder key. `main` branch protection (PR + required checks +
linear history, no force pushes/deletions, enforced for administrators) is
enabled; CI is green on the tested commit.

## 11. Troubleshooting

* **`docker compose config` fails on `POSTGRES_PASSWORD` etc.**: `.env` is
  missing a required secret. Copy `.env.example` and fill in real values.
* **Port already in use**: a developer process (e.g. `make dev-gateway`) may own
  one of the relay ports. Stop it or override the corresponding
  `PVC_FO_*_PUBLISH_PORT`.
* **Images built before README existed**: the Dockerfiles create a minimal
  README in the build stage if absent; `pip install -e .` also requires network
  access at build time for build isolation/dependencies.
* **n8n healthcheck**: n8n's first start can take longer than 30s; the
  healthcheck has a 30s start period and retries. Owner/API key data lives in
  `n8n_data`; recreating the container with Compose preserves it.
* **n8n webhook 404**: run `make n8n-bootstrap`; workflows must be published
  (active) for production `/webhook/...` URLs. Test URLs (`/webhook-test/...`)
  are not used.
* **API readiness reports gateway/masking false**: verify `docker compose ps`,
  check `/health/live` on 8001/8002 via the relay, and that service tokens in
  `.env` match across API, masking and gateway.
* **Hybrid returns mock**: `PVC_FO_LIVE_CLOUD_ENABLED` must be `true`, the
  selected provider key (`OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`) must be a
  real key, and the hybrid override must be in use. For OpenRouter, also confirm
  the model/provider allowlists and the owner's project-key ZDR-only guardrail
  (PV-1301 remains blocked without its attestation/key-exclusivity evidence).
* **OpenRouter preflight failure**: check `/health/ready`, gateway logs for
  `PROVIDER_CONFIG_INVALID`/`DESTINATION_NOT_CONFIGURED`, the model allowlist,
  provider slug `azure`, and the gateway-only key; do not bypass the privacy
  flags or provider allowlist.
  Egress failures surface as degraded/local fallbacks, never a silent live
  call. Check `docker compose logs egress-proxy` for ALLOW/DENY decisions (no
  payloads or credentials are logged).
* **Qdrant authentication fails**: `QDRANT_API_KEY` in `.env` must match the
  key configured in Qdrant and sent by the API; recreated Qdrant containers
  still use the existing volume.
