# AC-08 full-stack fault injection (v1.0.0-rc.3)

Executed by `scripts/run_fault_injection_acceptance.py` on 2026-12-24, HEAD
`86a74f7e24218f10043d794e78651232190a018e` (worktree dirty because the
ingestion parser fix and acceptance scripts/evidence were uncommitted at
generation time).

## Reproduce

```bash
.venv/bin/python scripts/run_fault_injection_acceptance.py
.venv/bin/pytest tests/acceptance/test_acceptance_fault_injection.py -q
```

The runner uses the real FastAPI app and advisor, a real local gateway HTTP
service, temporary SQLite databases for the API, gateway and quarantine
boundary, and the deterministic mock provider with injected faults.  A fake
clock drives provider backoff and circuit-breaker recovery.  A tiny local HTTP
mock stands in for the Qdrant health boundary.  No external network calls are
made.

## Files

- `report.json` — full per-case checks, policy checks and limitations.
- `cases.jsonl` — raw run/audit responses per case.
- `run.log` — execution log.
- `../metrics/fault_injection_acceptance.json` — compact metrics for the matrix.

## Results

| Case | Category | Outcome | Status |
| --- | --- | --- | --- |
| provider_timeout | cloud_provider | degraded locally, then recovered | passed |
| provider_rate_limit_429 | cloud_provider | degraded locally, then recovered | passed |
| provider_503 | cloud_provider | degraded locally, then recovered | passed |
| circuit_open | cloud_provider | circuit opened, zero provider attempts, recovered with fake clock | passed |
| primary_database_unavailable | database | /health/ready 503 + visible advice error, no cloud call | passed |
| qdrant_unavailable | qdrant | /health/ready degraded + RAG search error, local deterministic fallback | passed |
| local_model_unavailable | local_model | classifier reports `llm_unavailable:*`, ingestion/local engine still work | passed |
| gateway_database_unavailable | database | advisor returns local answer, audit records GATEWAY_UNAVAILABLE | passed |
| local_only_no_cloud | no_cloud | local_only completed, zero provider calls, zero gateway decisions | passed |
| gateway_denial_no_cloud | no_cloud | missing consent denied, zero provider attempts/calls | passed |

- `cases_total` = 10, `cases_passed` = 10.
- `policy_relaxed` = false; `policy_relaxation_checks` = 126/126 passed.
- `cloud_outage_cases` = 4, `local_model_outage_cases` = 1,
  `database_outage_cases` = 2, `qdrant_outage_cases` = 1, `no_cloud_cases` = 2.
- For every cloud/gateway outage the same request was run before/during/after;
  policy id/version/digest, strict_hybrid mode, consent reference, snapshot
  digest and DTO feature digest remained identical.  DTO keys stayed within
  the policy allowlist; no silent fallback to a less-private mode occurred.
- Cloud outage runs reached `completed_degraded` with a visible fallback
  reason and the audit events record the degraded reason and gateway reason
  codes.  Timeout/429/503 made two bounded provider attempts (one retry);
  circuit-open made zero provider calls.

## Metric keys consumed by the matrix

`cases_total`, `cases_passed`, `policy_relaxed`, `policy_relaxation_checks`
(list of 126 per-check records), `cases` (per-case `status`, `outcome`,
`error_visible`, checks), `cloud_outage_cases`, `local_model_outage_cases`,
`failures`, `generated_at`, `commit`.

## Limitations

- Qdrant unavailability is surfaced by `/health/ready` and `/v1/rag/search`;
  the advisor's deterministic local fallback is the normal local path, so the
  advice run is not itself marked degraded.  The case therefore records
  `audit_degraded_reason: null` with an explanatory note.
- The optional local Ollama classifier is not on the advisory path; its
  unavailability is visible as the classifier `llm_unavailable:*` reason and
  deterministic ingestion fallback, while the hybrid advisory run remains
  valid.  No audit degraded flag is expected for that optional path.
- Primary database unavailability is fail-closed; the health endpoint returns
  503 and advice fails with a visible error, but no audit record can be read
  because the audit store is the unavailable database.  The expected SQLAlchemy
  errors are printed to stderr during the injected outage.
- The cloud provider is the deterministic mock provider.  Live-provider
  outages remain separately evidenced by the live smoke/benchmark artifacts and
  ST-13 controls; no external egress is attempted here.
