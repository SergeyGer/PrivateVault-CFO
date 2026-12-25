# Operations: backup, restore, retention, deletion, keys and incidents

Scope: operating the reference Compose stack for `v1.0.0-rc.4` (snapshot
2026-12-25; the rc.4 release tag `v1.0.0-rc.4` is published and final provenance is PASS).
Deployment details live in [deployment.md](deployment.md) and the day-to-day
operator playbook is [runbook.md](runbook.md). This document integrates the
requirements that are easy to miss: what is backed up, what is retained or
deletable, how secrets can be rotated safely, how to rebuild the vector index,
and how to respond to an incident.

**Untested procedures.** Full off-host backup/restore, automated backups/
retention, workspace deletion and end-to-end operator index rebuild are
documented operator procedures; no automated backup/retention job exists, and
no full off-host disaster-recovery restore has been exercised. rc.4 did record
an isolated logical `pg_dump` restore into a temporary database on the same
Postgres server (with the active salt, audit chain and Qdrant verified), plus
the N8N owner-password rotation and old-salt backup cleanup; that is not an
off-host DR test. Test procedures on a scratch project before relying on them.
Never use real data for tests.

## 1. State inventory

| State | Location (Compose) | Authoritative? | Contains sensitive data | Backup priority |
| --- | --- | --- | --- | --- |
| Ledger/application DB | `postgres_data`, database `pvcfo` (SQLite `data/pvcfo.db` outside Compose) | Yes | Yes: ledger, documents metadata, extracted text, advice runs, consents, audit | Required |
| Gateway DB | same PostgreSQL instance, database `pvcfo_gateway` (SQLite `data/gateway.db`) | Yes for gateway decisions | Yes: consent metadata, decisions, typed proposals, audit chain | Required, logically paired with ledger |
| Source uploads and derived artifacts | `api_data` (`data/uploads`, `data/derived`, captures for in-process runs, audit checkpoints) | Uploaded documents are primary evidence; others are derived | Yes: raw statements/receipts | Required for source evidence |
| Masking/token vault | `masking_data` (`token_vault.db`), and API data when the masking service is not used | Primary for detokenization; no ledger effect | Yes: encrypted token mappings, 15-min TTL | Sensitive; back up if detokenization is needed |
| Qdrant | `qdrant_data` | No; rebuildable from DB/outbox | Masked text/embeddings, still private-derived | Low; snapshot optional |
| n8n | `n8n_data` | Workflows are reproducible; credentials/owner state are not | API keys, n8n credentials | Credentials/owner state; back up with encryption |
| Environment/secrets | `.env` (not a volume) | Yes for reproducibility and decryption | All service secrets | Store separately, encrypted, never in the repo |
| Test capture sink | `capture_data` (test project only) | No | Mock provider requests | Discardable |
| Evidence/benchmark outputs | `evidence/<release>/`, `benchmarks/results/` | Release evidence | Synthetic canary data only by policy | Include in release artifacts |

`make down`/`docker compose down` preserve named volumes; only `down -v` or
`docker volume rm` deletes them. Never run those against data you need. The
ledger and gateway databases form one logical state: restoring one without the
other can leave consents/decisions inconsistent with the ledger.

## 2. Backup and restore

The commands below mirror [deployment.md §8](deployment.md#8-backup-and-restore)
and are provided for convenience. They are conventional PostgreSQL `pg_dump`
operations, not project automation.

### 2.1 Logical backup (recommended starting point)

```bash
set -a; . ./.env; set +a
mkdir -p backups
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc \
  > "backups/pvcfo-$(date +%F).dump"
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d pvcfo_gateway -Fc \
  > "backups/pvcfo-gateway-$(date +%F).dump"
```

Also copy/protect the source document volume (`api_data`), the masking vault if
needed, `.env` (separately, encrypted), and optionally `n8n_data`. Include the
application version/commit, `.env` checksum (not values), corpus version/hash,
and the date in a backup manifest. Encrypt backups at rest (age/GPG/LUKS or
equivalent) and store them off-host; the project does not do this for you.
Captures and derived vectors are TTL-limited/rebuildable; including them in
long-lived backups increases exposure.

### 2.2 Restore

1. Put the affected stack into maintenance; stop `api`, `n8n` and
   `privacy-gateway` so no writes occur.
2. Restore the ledger database, then the gateway database, from the **same**
   backup set:

   ```bash
   docker compose stop api n8n privacy-gateway
   docker compose exec -T postgres pg_restore -U "$POSTGRES_USER" \
     -d "$POSTGRES_DB" --clean --if-exists < backups/pvcfo-YYYY-MM-DD.dump
   docker compose exec -T postgres pg_restore -U "$POSTGRES_USER" \
     -d pvcfo_gateway --clean --if-exists < backups/pvcfo-gateway-YYYY-MM-DD.dump
   docker compose start api n8n privacy-gateway
   ```

   For a cold restore, restore the named volumes while the stack is stopped
   (see deployment.md). Restoring `n8n_data` requires the corresponding
   `N8N_ENCRYPTION_KEY`; without it n8n data cannot be decrypted.

3. Restore source uploads to `api_data` at their original paths if real files
   are needed; the DB stores storage paths and hashes.
4. If Qdrant is restored empty/lost, rebuild derived vectors from the DB after
   the API is healthy (section 5). Never treat Qdrant as the source of truth.
5. Verify: `GET /health/ready`, `GET /v1/audit/verify` (ledger chain), gateway
   `/v1/audit/verify`, a sample document/source page, a scenario query,
   `make n8n-smoke` if n8n is used.
6. Record the restore in the operator log with the backup manifest hash. If the
   restored ledger audit chain does not verify, do not "repair" the head;
   preserve the state and investigate (section 6).

### 2.3 What an operator still needs

* Rotation of backups after the specification's 30-day target.
* Periodic restore tests on a separate project/volume with synthetic data.
* Encryption and access control for the backup medium; host/disk encryption.
* Deletion of backups containing data that was requested deleted (otherwise
  the backup is a residual copy).

None of these are automated in the repository; the specification's backup
default (30 days, encrypted) is a target, not an implemented retention job.

## 3. Retention, deletion and export

### 3.1 Implemented retention/lifecycle controls

| Control | Behaviour |
| --- | --- |
| Token vault | Fernet-encrypted SQLite entries; default TTL 15 min (`PVC_FO_TOKEN_MAP_TTL_MINUTES`); expired entries are not returned; `TokenVault.purge_expired` removes them. |
| Gateway captures | Default 24 h TTL (`PVC_FO_CAPTURE_TTL_HOURS`); cleanup on access; authorization/cookie headers redacted; file mode `0600`; not application-encrypted. |
| Consent/request validity | Consent 600 s; execution request freshness 300 s. Expired records remain in DB for audit. |
| n8n execution payloads | Success/error/progress payload persistence disabled; execution metadata pruning configured (`EXECUTIONS_DATA_MAX_AGE=1`, max 200). |
| Derived index | Qdrant is rebuildable; outbox retries. Deleting a source record requires removing its chunks/points as well; no supported delete endpoint exists. |
| Idempotency keys | Stored; no automatic retention job. |

### 3.2 Retention defaults from the specification and current status

| Data class | Specification default | Current implementation |
| --- | --- | --- |
| Source records | Retain until user deletes | Retained until manual action; no delete endpoint. |
| Transient extraction files | 24 h | No automatic purge; extracted text is persisted. |
| Token maps | 15 min | Implemented. |
| Captures | 24 h | Implemented. |
| Redacted logs | 30 days | No retention configuration in repo; container logging is host-controlled. |
| Audit metadata | 90 days | Rows persist; no purge job. |
| Backups | 30 days | No automated backup, expiry or encryption. |

Log retention is delegated to the Docker daemon/host; do not assume the
application rotates logs. Some audit/decision summaries are retained because
they are the evidence chain; deleting them selectively can undermine audit
verification.

### 3.3 Export

There is no in-product export endpoint. A coarse local export is a logical
database dump plus the source file volume:

```bash
# Protect the resulting files: dumps contain raw identifiers/statement text.
pg_dump ... pvcfo and pvcfo_gateway
# Archive data/uploads, data/derived (optional), masking_data (token vault),
# captured metadata, and .env separately.
```

For portability, export the ledger plus documents rather than Qdrant (derived).
Do not place exports in the repository, CI artifacts, chat or public buckets.
A product-level export with retention/redaction guarantees is a known gap
(`FR-07`-related limitation); manual exports must be handled as sensitive
personal data.

### 3.4 Deletion

There is no supported delete-workspace/delete-account operation in this
release candidate. The only simple, complete removal is destroying all local
state (volumes plus uploads/checkpoints/backups) deliberately. That is
destructive and must be done only after confirming the exact Compose project,
volumes and backup scope. For example, `make down` does **not** delete data;
`docker compose down -v` does. Do not run `down -v` unless you mean to destroy
everything for that project.

A per-record or per-workspace purge requires a reviewed script or manual
procedure that respects foreign keys and includes all copies. At minimum:

* source file(s) under `api_data` referenced by `documents.storage_path`;
* `documents`, `document_chunks`/Qdrant points, `evidence`, `corrections`,
  `staging_transactions`, `statement_extracts`, `import_jobs`, metadata in the
  ledger DB and the import worker state;
* transaction/posting/balance records and related `advice_runs`, consents and
  audit events, if the whole account is being removed;
* gateway consents/decisions/policy events and capture files for the same
  workspace, or the gateway DB if all data is removed;
* masking token-vault entries (often already expired);
* logs, crash dumps, backups and filesystem snapshots outside the application.

Because selective deletion can break the hash chain, the resulting state may
fail `GET /v1/audit/verify`. A documented retention-delete design, a company
delete endpoint or a supported tombstone/re-chain policy is required before
this is a product feature. Until then, treat deletion as an incident-level,
operator-reviewed action and record it. Backups/snapshots may still contain
deleted records.

## 4. Key and secret rotation

Change values in `.env`, then recreate the affected services. Never commit
`.env`; back it up encrypted. The table extends
[deployment.md §9](deployment.md#9-secrets-rotation).

| Secret / setting | Shared by | Rotation impact and sequence |
| --- | --- | --- |
| `PVC_FO_API_TOKEN` | API (bearer automation), masking service (`X-Service-Token`), n8n | Recreate API, masking-api and n8n together; update n8n env/workflows' bearer token. Old automation clients fail with 401. |
| `PVC_FO_UI_PASSWORD`, `PVC_FO_SESSION_SECRET` | API browser sessions | Recreate API. Rotating session secret invalidates all browser sessions; the password should be changed if exposure is suspected. |
| `PVC_FO_GATEWAY_SERVICE_TOKEN` | API ↔ gateway | Update both, recreate both; pending requests fail closed. |
| `PVC_FO_CONSENT_SECRET` | API ↔ gateway | Update both, recreate both. Outstanding consent tokens are invalid (expected). Revoke active consents before/after. |
| `MASKING_SALT` | Masking tokens, account identifier matching, deterministic fingerprints; falls back as vault key if `PVC_FO_ENCRYPTION_KEY` is unset | **Do not rotate casually.** New tokens/hashes will not match existing data; token-vault ciphertext may become unreadable. Plan a re-mask/account re-link/re-index and test on a scratch copy. **rc.3/rc.4 status:** rotated in production (fingerprints `033db5b2b7c5d3d8` -> `50205bab5ed7b0dd`), services recreated, 101 docs/210 chunks remasked, Qdrant 1,165 points verified, audit chain 403->405. The obsolete old-salt `.env` backup was validated and removed in rc.4 (`evidence/v1.0.0-rc.4/security/salt_backup_cleanup.json`); the demo stack uses its own salt. |
| `PVC_FO_ENCRYPTION_KEY` (if set) | Token vault encryption | Changing it makes entries written under the old key unreadable unless re-encrypted; old and new keys are not both supported by the vault API. Expire/allow TTL expiry before rotation. |
| `DEEPSEEK_API_KEY` | Gateway (DeepSeek direct; API provider label) | Revoke at the provider, update `.env`, recreate gateway/API. Keep `PVC_FO_LIVE_CLOUD_ENABLED=false` until verified. |
| `OPENROUTER_API_KEY` | Gateway only | Revoke at OpenRouter, update `.env`, recreate only `privacy-gateway` (the API must not receive it). rc.4 effective ZDR-only is **PASS (PV-1301)**: the target-key `zdr_required` is true for all five groups (API-verified 2026-12-25T08:49Z), models are available via Azure, and the signed owner evidence yields `ready_for_closure` / `owner_attested_ready` (dedicated PrivateVault-CFO-Privacy guardrail; Safety Retention/logging/publication/inheritance/key exclusivity owner-attested; residual USD 0.01252510 accepted as documented unresolved; no account-wide claim). Live cloud remains disabled by default; enable only under explicit owner approval. |
| `QDRANT_API_KEY` | Qdrant, API, integration tests | Update `.env`, recreate Qdrant and API; check the key in scripts/CI uses a placeholder only. |
| `POSTGRES_PASSWORD` | PostgreSQL, API, gateway | Change with `ALTER USER ... PASSWORD ...` (or re-init) and `.env`, then recreate API/gateway. Init scripts set it only on first volume creation. |
| `N8N_ENCRYPTION_KEY` | n8n data volume | Losing it loses encrypted n8n credentials/state. Do not rotate without a full n8n migration/backup. |
| `N8N_OWNER_PASSWORD` / `N8N_API_KEY` | n8n | Change owner in the UI first; bootstrap creates a scoped API key only when needed and never resets the owner. Old API keys are not auto-revoked. **rc.4:** the exposed owner password was rotated and validated (fingerprints only; `evidence/v1.0.0-rc.4/security/n8n_owner_password_rotation.json`); old sessions were not audited. |
| TLS private key / reverse-proxy certificate | If an operator adds a reverse proxy | Outside this repository; rotate at the proxy and, if the cookie is enabled, set `PVC_FO_COOKIE_SECURE=true` behind TLS. |

After any rotation: recreate affected containers, check `/health/ready` and
the specific service status, run a synthetic end-to-end sanity flow, and record
the rotation. Rotating secrets does not invalidate already-captured provider
requests/decisions in the audit store; review retention and access.

## 5. Rebuilding the vector index

Qdrant is derived. The authoritative sources are committed transactions and
`document_chunks` (masked). `pvcfo.rag.index` provides `rebuild_index` and
`verify_index`; the outbox worker can also process pending `index.*` events.
Rebuild is an admin action. It reads the ledger, embeds masked text with the
configured `embedding_provider` and writes points. Changing embedding provider
or dimension requires recreating the collection and rebuilding; Qdrant
collection checks fail on dimension mismatch, and the code never silently
switches spaces.

One operator form from inside the API container (untested as a one-liner; run
on a scratch copy first):

```bash
docker compose exec -T api python - <<'PY'
from pvcfo.config import get_settings
from pvcfo.db.session import session_scope
from pvcfo.rag.index import rebuild_index, verify_index
s = get_settings()
with session_scope(s) as session:
    print(rebuild_index(session, s.workspace_id, settings=s))
    print(verify_index(session, s.workspace_id, settings=s))
PY
```

Notes:

* `recreate_collection=True` deletes the whole Qdrant collection (including
  other workspaces) and is admin-only; do not use it casually.
* A failed Qdrant operation does not roll back ledger rows; the outbox retries
  and documents stay `INDEX_PENDING` until events finish. Stuck `processing`
  events after a crash are not reclaimed automatically (no claim timestamp);
  an operator must inspect/reset them before retrying. Never edit ledger rows
  to force indexing.
* Verify the returned `verified`/manifest and the document/job index statuses.
  Qdrant `verify_index` compares stored payloads to authoritative rows.
* If you change `MASKING_SALT`, the masked text/token values and thus point
  payloads change; re-index after the re-mask plan. Do not mix embedding spaces.
  The rc.3 production rotation used the documented remask/reindex path and
  recreated the affected services (`restart` kept the old env).
* The semantic path uses fastembed ONNX multilingual MiniLM (384-d) and a
  separate collection; the default hashing collection remains untouched. Ollama
  embedding is still selectable but CPU inference is slow on the reference VPS.
  A collection vector-size mismatch fails rather than silently mixing providers.
* rc.3 extended retrieval seeded all P09/P10 documents, including scans and
  receipts (203 docs/448 chunks); rc.4 **RAG-HARD-01** evaluates a new frozen
  235-query held-out set plus 58 expanded unanswerables with BGE-M3 primary and
  passes (Tx R@10 1.000000, Doc R@10 0.994350, precision 0.988701/0.985876,
  detection 1.000000, false abstention 0.000000, false citations 0, oracle
  120/120). Re-measure recall/precision after any index or corpus change; the
  rc.2 text-only 1.0/1.0 figures are not current full-corpus quality.

The integration test `tests/integration/test_rag_qdrant.py` covers rebuild and
workspace filtering against a real Qdrant when one is available; it is skipped
otherwise. No standalone rebuild UI/button exists.

## 6. Incident and rollback playbooks

### 6.1 Suspected hybrid/egress incident

1. Disable hybrid immediately: set `PVC_FO_HYBRID_ENABLED=false` (and
   `PVC_FO_LIVE_CLOUD_ENABLED=false`) for API/gateway, stop `egress-proxy` and
   the gateway if necessary, then recreate the API. The local deterministic
   path remains usable.
2. Rotate the selected provider key (`OPENROUTER_API_KEY` or
   `DEEPSEEK_API_KEY`) at the provider and revoke it if leakage is possible.
   Rotate service/consent tokens if they may have been exposed. If OpenRouter
   was involved, verify the project-key ZDR/Safety Retention guardrail and key
   exclusivity; no account-wide claim is assumed.
3. Preserve (do not delete) gateway decisions, policy events, capture files,
   audit chain, n8n logs and container logs. Capture files may expire in 24 h;
   copy them to encrypted incident storage if needed.
4. Inspect `/v1/privacy/decisions`, gateway decision details, `/v1/audit`, raw
   outbound captures (redacted headers), and egress-proxy decision logs. Check
   that no unapproved destination was contacted. Record facts separately from
   hypotheses.
5. Determine whether a policy, consent, token, destination or code change
   enabled the event. Revert the change, re-run policy/schema/unit checks, and
   do not re-enable live until verified.
6. Follow the operator's incident process and any provider notification
   obligations. No formal incident-response certification is claimed.

### 6.2 Suspected local compromise or unauthorized access

1. Isolate the host; stop the stack without deleting volumes (preserve
   evidence), take a copy of volumes/logs if feasible.
2. Rotate all local secrets (API/UI/gateway/consent/Qdrant/Postgres/n8n/
   provider) and invalidate browser sessions. If `MASKING_SALT` or the vault
   encryption key may have been exposed, treat stored identifiers as
   compromised and plan re-masking.
3. Verify the audit chain(s). A break indicates tampering or corruption; do not
   silently rebuild the head. Compare optional checkpoint files and back them
   up.
4. Rebuild from a trusted backup; prefer a fresh host/stack for sensitive data.
   Re-index Qdrant only after the database is trusted.
5. Review `.env` permissions, port bindings, browser sessions, Docker socket
   access and host accounts. Container isolation is not host security.

### 6.3 Bad deployment/policy change

Policies are versioned and digest-pinned; an incompatible policy/schema should
fail closed at startup instead of widening outbound data. To roll back:

1. Stop API/gateway (or the affected service).
2. Restore the previous policy/schema files from version control, ensuring
   their digest matches the deployed contract; restart both services.
3. Verify policy digests via `/v1/privacy/policies` and gateway health.
4. If a schema change affected the database, note that schema creation uses
   `create_all` and there is **no migration history**: restore the pre-change
   backup or provide a manual migration. A `create_all` run will not alter
   existing columns safely; test on a copy.
5. Re-run unit/static checks and a synthetic local+hybrid sanity flow. Label
   old evidence as superseded; do not mix release artifacts.

### 6.4 Lost/corrupt Qdrant or audit chain

* Qdrant: rebuild (section 5); documents stay pending until events complete.
  Do not restore a stale Qdrant snapshot and treat it as current; verify its
  manifest against the ledger.
* Ledger audit chain: stop writes, preserve the DB/checkpoints, run
  `/v1/audit/verify`. Restoring a known-good backup may lose recent events; if
  the chain is broken because of selective deletion, document the retention
  action rather than silently rewriting hashes. There is no supported
  re-anchoring tool for a compromised chain.
* Gateway audit chain: verify via gateway `/v1/audit/verify`; restore the
  gateway DB only together with the ledger backup to keep decisions coherent.

### 6.5 Storage exhaustion

Import limits (20 MB/100 pages/file), container memory limits and Qdrant data
growth can still fill the host. Monitor disk; prune old synthetic evidence,
captures (24 h), and Qdrant only with the rebuild plan. Do not delete
`postgres_data` or `masking_data` to free space.

## 7. Monitoring, logs and routine checks

* `GET /health/live` for liveness; `GET /health/ready` for DB, Qdrant, gateway,
  masking and policy checks. A non-ready or degraded readiness is not a
  substitute for a security signal.
* Gateway logs record decisions/denials and provider errors by reason code;
  egress-proxy logs `ALLOW|DENY` host decisions only. n8n execution payload
  persistence is disabled; do not change that to debug with real data.
* No Prometheus/OpenTelemetry/alerting stack is included. Rate limits and
  circuit breakers are in-process and reset on restart. Monitor container
  logs and disk yourself.
* Routine checks and health commands are in [runbook.md](runbook.md).

## 8. Evidence and operations status

* `evidence/` contains release-specific artifacts with manifests, JUnit XML,
  logs and checksums. Use the checksums to verify integrity; never place raw
  private data in evidence. rc.4 evidence includes:
  `evidence/v1.0.0-rc.4/acceptance/` (generated matrix, ingestion/traceability/
  fault-injection reruns), `rag-hard/` and `metrics/rag_hard_gate.json`,
  `arm-e/` and `metrics/arm_e_summary.json`, `security/` (ST-16/16, active
  egress 107/107, N8N rotation, salt-backup cleanup, secret scan, OpenRouter
  privacy), `benchmark/` (mock/replay rerun), `public-demo/`, `screenshots/`
  and `e2e/` (AC-11 PASS), `video/` (AC-12 PASS) and `provenance/` (scaffold).
  rc.3 evidence includes
  acceptance, security, the three live A–D/F repeats, extended retrieval v2,
  risk, screenshots/public demo and the historical video; rc.1/rc.2 evidence
  remains valid where not superseded. rc.4 suite bundles exist, but final
  provenance/clean-checkout is PASS. Treat the latest generated artifacts as
  current rather than these prose summaries.
* There is no automated backup/retention purge or workspace deletion/export;
  full off-host restore, end-to-end operator index rebuild and routine key
  rotation remain partially tested/known gaps. The host firewall is not applied
  and is an optional owner approval; the old-salt backup was removed and the
  N8N owner password rotated in rc.4.
