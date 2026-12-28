# Restore verification (candidate, 2026-12-28)

Owner-private backups were verified without touching the running/local data;
the public copy omits backup paths (owner-private, not in Git).

## Ledger/gateway PostgreSQL

- Logical dump restored into a disposable loopback-only `postgres:16-alpine`
  container (removed after the test): **0 errors**; `pvcfo` and `pvcfo_gateway`
  created; `pvcfo` public tables **25**.
- Row spot checks: transactions **955**, postings **1910**, evidence **959**,
  audit_events **417**, document_chunks **210**, fx_rates **3354**,
  staging_transactions **952**.
- No production DB was restored over or modified.

## n8n volume archive

- Archive extracted to a temp dir (not started against any service); SQLite
  opened read-only: **211 tables**; `workflow_entity` **2** rows, both active
  (`PVC_Workflow_A_Ingestion`, `PVC_Workflow_C_Advice`); `user` 2;
  `credentials_entity` 0.
- Full n8n container restore was **not** performed; archive integrity/open and
  workflow presence were verified. Planned during post-GO cleanup if the n8n
  volume is removed.

## Limits

Demo/clean project data is synthetic and reproducible via `make demo-seed`.
Windows machines were not accessible; no Windows backup/restore was tested
(**BLOCKED**).
