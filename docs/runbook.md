# Operator runbook

This runbook covers the local/hybrid/demo/test Compose stacks. Deployment
details, service configuration, backups and secret rotation are in
[deployment.md](deployment.md). Workflow payloads and n8n specifics are in
[n8n-workflows.md](n8n-workflows.md).

## 1. Quick reference

| What | Command / URL |
| --- | --- |
| Local stack (mock provider) | `make up` then `docker compose ps` |
| Hybrid stack (egress proxy) | `make hybrid-up` |
| Isolated demo stack | `make demo-up` (API on `127.0.0.1:28000`) |
| Test stack (mock + capture sink) | `make test-up` (API on `127.0.0.1:29000`) |
| Stop local/default project (volumes preserved) | `make down` |
| Stop demo / test | `make demo-down` / `make test-down` |
| API liveness/readiness | `curl -fsS http://127.0.0.1:8000/health/live`, `curl -sS http://127.0.0.1:8000/health/ready \| jq .` |
| n8n health | `curl -fsS http://127.0.0.1:5678/healthz` |
| Masking / gateway liveness | `curl -fsS http://127.0.0.1:8001/health/live`, `curl -fsS http://127.0.0.1:8002/health/live` |
| Qdrant readiness | `curl -fsS -H "api-key: $QDRANT_API_KEY" http://127.0.0.1:6333/readyz` |
| Workflow import/publish | `.venv/bin/python scripts/bootstrap_n8n.py` |
| Webhook smoke (API must be up) | `.venv/bin/python scripts/n8n_smoke.py` |
| Egress matrix verification | `.venv/bin/python infra/scripts/verify_egress_matrix.py [--active]` |
| Static checks | `.venv/bin/python scripts/dev_static_checks.py` |
| Evidence / release gate | `make evidence [RELEASE=...]` / `make verify-release RELEASE=...` |

Host ports are bound to `127.0.0.1` only. `port-relay` provides the API
(8000), masking (8001), gateway (8002), n8n (5678) and Qdrant (6333) bindings;
the backend containers themselves are on the internal `pvcfo-net` network.

## 2. Routine checks

```bash
docker compose ps
.venv/bin/python infra/scripts/verify_egress_matrix.py
curl -sS http://127.0.0.1:8000/health/ready | jq '{status, checks}'
curl -fsS -H "X-N8N-API-KEY: $(grep '^N8N_API_KEY=' .env | cut -d= -f2-)" \
  'http://127.0.0.1:5678/api/v1/workflows?limit=100' \
  | jq '.data[] | {name, active, activeVersionId}'
```

Expected: all services `Up (healthy)` where healthchecks exist; API readiness
checks for database, Qdrant, gateway, masking and policies are `ok`; both n8n
workflows report `active: true` with an `activeVersionId`.

`/health/ready` may legitimately report not-ready briefly during start-up
while Postgres/Qdrant/masking/gateway settle. If it stays not-ready, see the
playbooks below.

## 3. Lifecycle playbooks

### Start / restart

```bash
make up                  # local profile (builds images)
docker compose restart api
docker compose up -d --force-recreate api
```

Volumes are preserved by `down`, `stop` and `restart`. Only `down -v` or
`docker volume rm` deletes data; never run those against a stack whose data you
need. After changing `.env` values that a service reads, recreate that service
(`docker compose up -d --force-recreate <service>`); changing Compose networks
may require `docker compose down` (no `-v`) followed by `up`.

### n8n container recreation (owner/API key/workflows survive)

The n8n data volume `n8n_data` holds the owner, API keys and workflow versions.
Applying Compose environment changes:

```bash
.venv/bin/python scripts/bootstrap_n8n.py --recreate-n8n
```

or manually:

```bash
docker compose up -d --force-recreate n8n
.venv/bin/python scripts/bootstrap_n8n.py
```

Do not delete the volume or reset the owner unless you deliberately want a new
n8n instance. The bootstrap checks `/healthz`, validates/recreates the API key
only if needed, imports/publishes workflows, and verifies activation. If
Compose reports that the network must be recreated, run
`docker compose down` (no `-v`) and start again.

### n8n owner/API-key recovery

* **Owner login fails**: verify `N8N_OWNER_EMAIL` / `N8N_OWNER_PASSWORD` in
  `.env`. The bootstrap does not reset the owner. If the owner truly does not
  exist (first run), the script uses n8n's setup endpoint; otherwise recover
  access through n8n's supported password reset/CLI (`docker exec -it pvcfo-n8n
  n8n user-management:reset` resets owner state — this is destructive to the
  owner and not run by project scripts; understand the consequences first).
  **rc.4:** the exposed owner password was rotated (old `.env` fingerprint
  `bcf34b43ff56ba66` -> `de47783286c54f39`), new-password login returned HTTP
  200, the n8n container is healthy and both workflows are active; see
  `evidence/v1.0.0-rc.4/security/n8n_owner_password_rotation.json`. Do not
  restore the pre-rotation value; it did not authenticate before the rotation.
* **API key rejected/missing**: `.venv/bin/python scripts/bootstrap_n8n.py`
  logs in with the owner credentials, creates a new scoped key
  (`pvcfo-automation-full`), writes it to `.env` and
  `~/.config/pvcfo/n8n_api_key`, then continues. Old keys are not deleted.
* **Workflows missing or inactive**: run the bootstrap. It creates/updates from
  `workflows/n8n/`, publishes, and verifies `active=true`. If a webhook path
  conflict occurs, inspect other n8n workflows via the API/UI before deleting
  anything.

### Qdrant

* Qdrant volume is `qdrant_data`; it is preserved across recreation.
* If the API reports Qdrant unavailable, check the container and
  `curl -H "api-key: $QDRANT_API_KEY" http://127.0.0.1:6333/collections`.
  Restart Qdrant if needed. If the volume is corrupted/lost, restore from
  backup or rebuild the derived RAG index from the ledger/outbox after the
  database is healthy. Qdrant is not the authoritative ledger.
* Rotating `QDRANT_API_KEY` requires updating `.env` and recreating both
  Qdrant and API; otherwise the API receives 401/403.

### PostgreSQL

* PostgreSQL is internal-only; connect with
  `docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"`.
* The gateway has its own database `pvcfo_gateway` (created by
  `infra/postgres/init-databases.sh` on first volume initialisation).
* Backup/restore commands are in
  [deployment.md](deployment.md#8-backup-and-restore). After restoring, restart
  API/n8n/gateway, then verify `GET /health/ready`, `GET /v1/audit/verify`, and
  run `make n8n-smoke`.
* **Salt/recovery note (rc.4):** restore a current PostgreSQL backup plus the
  current `.env` active salt (`50205bab5ed7b0dd` fingerprint) and the masking
  vault if historical detokenization is needed. The obsolete old-salt `.env`
  backup was removed after verification; Qdrant is derived and must be rebuilt
  or verified against authoritative rows. The rc.4 isolated logical-restore test
  in `evidence/v1.0.0-rc.4/security/salt_backup_cleanup.json` passed
  (101/101 documents reproducible, audit chain valid, Qdrant verified).

### Masking service / token vault

* `masking_data` contains the token vault (`token_vault.db`); treat it as
  sensitive. Losing it prevents detokenizing existing tokens but does not
  alter the ledger.
* `POST /v1/extract`, `/v1/mask`, `/v1/detokenize` require
  `X-Service-Token` equal to `PVC_FO_API_TOKEN`; the API and masking service
  share that value from `.env`. A 401 from masking usually means the token was
  rotated in one service but not the other.
* Tesseract is installed in the masking and API images; OCR pages are slower
  and consume more memory. If masking is repeatedly unhealthy, check container
  memory limits/logs for extraction failures (avoid logging raw documents).

### Privacy gateway

* Gateway readiness depends on its separate DB, policies and schemas. Check
  `docker compose logs privacy-gateway` and `/health/live`.
* The gateway has no internet route in any profile. In hybrid mode it calls
  the provider only through `egress-proxy:3128`. If the proxy is down, the
  gateway degrades/fails closed; the API still returns a local deterministic
  answer with a degraded status. Restart the egress-proxy and retry.
* A wrong `PVC_FO_GATEWAY_SERVICE_TOKEN` between API and gateway causes
  gateway 401s; rotate both services together.

## 4. Hybrid/egress incident playbook

Symptoms: cloud answers are unexpectedly mock, hybrid runs report degraded, or
the gateway logs provider unavailability.

1. Confirm the stack was started with the hybrid override
   (`docker compose -f docker-compose.yml -f docker-compose.hybrid.yml ps`)
   and that `PVC_FO_LIVE_CLOUD_ENABLED=true` plus a real `DEEPSEEK_API_KEY` are
   in `.env` for the gateway/API.
2. Check the proxy container is healthy and attached to `egress-net` and
   `pvcfo-net`:
   `docker compose logs --tail=100 egress-proxy`. Log lines are
   `egress_decision=ALLOW|DENY method=CONNECT host=... port=...`; they never
   contain headers, tokens or payloads.
3. Confirm the destination is in `PVC_FO_EGRESS_ALLOWLIST` and that the policy
   destination allowlist agrees (`scripts/dev_static_checks.py`).
4. Run `.venv/bin/python infra/scripts/verify_egress_matrix.py` (and
   `--active` for direct-egress probes when the stack is fully up).
5. If compromise is suspected, stop hybrid immediately (`make down` or
   `docker compose ... stop api privacy-gateway n8n egress-proxy`), preserve
   logs/evidence, rotate `DEEPSEEK_API_KEY`, inspect gateway decisions and
   audit trail (`/v1/privacy/decisions`, `/v1/audit`), and keep live cloud
   disabled until the cause is understood. The local-only/mock path remains
   usable.

Host firewall rules (`infra/firewall/apply.sh`) are optional and not applied
by Compose/Make. **Do not apply or change them without explicit owner approval
and a tested rollback** (`sudo ./infra/firewall/remove.sh`); rc.4 made no
host/global firewall change. If they are installed, verify the matrix after any
network change; see `infra/firewall/README.md` for limitations (DNS,
compromised proxy, NAT-less edge, root access, etc.) and
`evidence/v1.0.0-rc.4/security/network_enforcement.json` for the current
observation.

## 5. Security incident basics

* **Suspected raw PII egress**: switch/keep the API in local-only mode, disable
  live cloud, stop the gateway/proxy, preserve `gateway_data` captures and
  audit records, rotate provider credentials, and review
  `/v1/privacy/decisions` and `/v1/audit`. The architecture expects only masked
  DTOs to leave via the gateway; treat any unmasked data exposure as an
  incident.
* **Leaked `.env` or service token**: rotate the affected secrets per the
  table in [deployment.md](deployment.md#9-secrets-rotation), recreate the
  matching services, and review audit events/executions. Do not delete volumes
  containing evidence. If `.env` was committed, remove it from the repository
  and treat the credentials as compromised.
* **n8n webhook abuse**: the webhooks are unauthenticated by design and bound
  to localhost; if they are unexpectedly reachable, stop n8n/publishing or
  firewall the host port, inspect executions (note success/error payload
  persistence is disabled), rotate `PVC_FO_API_TOKEN`, and review audit logs.
  There should be no payload history to purge, but verify
  `EXECUTIONS_DATA_SAVE_ON_*` on the container.
* **Lost/compromised consent token**: revoke the consent via
  `POST /v1/privacy/consents/{id}/revoke` or the UI; tokens also expire. Rotate
  `PVC_FO_CONSENT_SECRET` if signing compromise is suspected.
* **Demo restrictions**: demo mode must never have live flags or cloud keys.
  If a demo stack appears to have uploads/cloud access, stop it, remove the
  exposed `.env` values/override, and recreate the demo project.

## 6. Demo reset

Demo uses project `pvcfo-demo`, prefix `pvcfo-demo`, volumes
`pvcfo-demo_*`, and ports 28000-28002/25678/26333. Reset **only** the demo
project when its synthetic state must be wiped:

```bash
make demo-down
docker compose -p pvcfo-demo -f docker-compose.yml -f docker-compose.demo.yml down -v
make demo-up
make seed-demo
```

This is destructive to the demo volumes. Never run it for the local, hybrid or
test project. `make seed-demo` is idempotent and prefers a running demo API
container; if none is running it seeds the local `.env` database.

## 7. Evidence and release gate

```bash
make evidence RELEASE=v1.0.0-rc.4
make verify-release RELEASE=v1.0.0-rc.4
cd evidence/v1.0.0-rc.4 && sha256sum -c checksums.sha256
```

`make evidence` runs available suites and records skipped suites as SKIPPED;
`make verify-release` is strict (skips fail). Evidence includes lint, static
checks, unit, integration, security, e2e and benchmark suites as available.
Integration/e2e/benchmark suites need their prerequisites (for example a
running API stack for e2e, a Qdrant service for RAG integration tests, and
benchmark-marked tests). CI runs lint, unit (with tesseract), frontend build,
static scan, new security-controls and rag-gate jobs, and integration with a
Qdrant service; nightly/manual CI runs integration and security suites. rc.4
public demo and video pass AC-11/AC-12; final provenance/clean-checkout remains
pending. Check CI job logs and artifacts for exact failures.

Do not hand-edit evidence bundles; rerun the verifier so manifests, JUnit,
metrics, logs and checksums stay consistent. Preserve failed bundles for
post-mortems.

## 8. Logs and diagnostics

```bash
docker compose logs --tail=200 api
docker compose logs --tail=200 privacy-gateway masking-api
docker compose logs --tail=200 n8n egress-proxy
docker logs --tail=200 pvcfo-port-relay
```

No service intentionally logs raw document contents, PII, provider payloads or
secrets. Do not enable verbose request-body logging on the API/gateway/n8n;
treat stack traces and API error details as potentially sensitive. Container
logs are not execution history: n8n execution payload persistence is disabled
by settings and environment. Check `EXECUTIONS_DATA_*` env if that ever looks
wrong.

## 9. Known gaps and caveats

* **rc.4 release evidence is still being finalized:** the rc.4 public demo
  and video pass AC-11/AC-12 via ephemeral tunnels, but final provenance
  clean-checkout (PV-1305) and the OpenRouter project-key guardrail attestation
  (PV-1301) are pending. rc.4 suite runs exist, but a
  suite pass is not AC compliance and `v1.0.0` is not authorized. The rc.4
  demo/video evidence reports `1.0.0rc4`; the local API image may report
  `1.0.0rc3` and the final local/demo images still need a rebuild from the rc.4
  commit.
* The host firewall is documentation + script only; it must be applied by an
  operator after explicit owner approval and rollback review, and is not tested
  in CI. rc.4 did not apply it. Compose network isolation and the egress proxy
  allowlist are the always-on controls.
* Qdrant's upstream image runs as root; the gateway minimal image intentionally
  does not include tesseract/PDF/vector libraries, so verify any future
  dependencies before adding imports there.
* `port-relay` is a raw TCP forwarder with no authentication; it only binds
  127.0.0.1 and the target services perform their own auth. Keep the host
  single-user/trusted.
* The rc.4 e2e/public-demo, benchmark and security evidence must be verified
  again after the final image rebuild and commit; the evidence runner records
  SKIPPED suites rather than pretending they ran. CI now covers the security
  suite and RAG gate tests; `main` branch protection is enabled (PR-only,
  required checks, linear history, no force pushes/deletions, enforced for
  administrators) and CI is green on the tested commit.
