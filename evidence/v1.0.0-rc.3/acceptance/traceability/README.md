# AC-06 decision traceability acceptance (v1.0.0-rc.3)

Executed by `scripts/run_acceptance_trace.py` on 2026-12-24, HEAD
`86a74f7e24218f10043d794e78651232190a018e` (worktree dirty because the
ingestion parser fix and acceptance scripts/evidence were uncommitted at
generation time; the parser fix does not affect this criterion).

## Reproduce

```bash
.venv/bin/python scripts/run_acceptance_trace.py
.venv/bin/pytest tests/acceptance/test_acceptance_traceability.py -q
```

The runner uses real in-process FastAPI apps for the API, a real local HTTP
gateway with the deterministic mock provider, and per-profile temporary SQLite
databases.  Each profile uses its own workspace id (`P01`..`P10`) so the
gateway disclosure budget is isolated per profile.  Qdrant is deliberately
unreachable, so local evidence falls back to verified transaction references
from the profile database.

## Files

- `report.json` — full result, per-decision checks, negative controls and ST-12.
- `decisions.jsonl` — raw API response, stored run and audit trace per decision.
- `run.log` — execution log.
- `../metrics/decision_trace_acceptance.json` — compact metrics for the matrix.

## Results

| Metric | Value |
| --- | --- |
| displayed decisions | 60 (30 strict_hybrid + 30 local_only) |
| valid displayed decisions | 30 |
| traced | 30 |
| trace_pct | 100.0 |
| all_traced | true |
| missing snapshot / policy / evidence / TTL / trace / payload hash / audit chain | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| invalid proposals accepted | 0 |
| invalid proposals attempted | 43 (8 ST-12 validator controls + 30 corpus invalid cases + 5 API/gateway controls) |
| ST-12 status | PASS |
| local-only decisions / traced | 30 / 30 |
| audit chains valid | true |

All six intents × ten profiles were exercised.  The three cloud-eligible
reasoning intents (`liquidity_forecast`, `goal_feasibility`,
`portfolio_scenario`) ran in `strict_hybrid` and produced 30 valid cloud
proposals.  The other three intents (`spending_summary`, `recurring_payments`,
`fx_exposure`) ran `local_only`, per the routing policy, and their traces were
verified separately for snapshot, evidence, decision trace, stored payload hash
and audit chain (no policy bundle exists on the FR-12 local-only path).

For every valid decision the runner verified: run/decision id and three-event
audit trace; snapshot digest against preview, stored run and audit events;
consent/capture TTL reference; policy id/version/digest against the policy
endpoint, preview, audit events and gateway decision; consent/permission
decision; evidence references resolved in the live workspace database; exact
SHA-256 equality between the displayed payload, `GET /v1/advice/runs/{id}` and
`/v1/audit/{id}.run`; and the audit chain.

## Negative controls

- `pvcfo.benchmark.security_lab._st12` executed: 8 validator controls and all
  30 frozen corpus invalid-proposal cases were rejected.
- Real API/gateway controls: one gateway-schema-valid but advisor-invalid
  undisclosed-scenario proposal was rejected by the advisor validator with
  `advice.proposal_rejected`; four invalid provider modes
  (`invalid_allocation`, `invalid_schema`, `invalid_ids`, `invalid_response`)
  were rejected by the gateway.

## Metric keys consumed by the matrix

`displayed_decisions`, `valid_decisions`, `traced`, `trace_pct`, `all_traced`,
`missing_snapshot`, `missing_policy`, `missing_evidence`,
`invalid_proposals_accepted`, plus `local_only_decisions`,
`local_only_traced`, `local_only_all_traced`, `invalid_proposals_attempted`,
`st12_status`, `audit_chains_valid`, `intents_seen`, `modes_by_intent`,
`failures`, `generated_at`, `commit`.

## Limitations

- Local-only decisions have no policy bundle by design; `trace_pct` and
  `missing_policy` therefore refer to valid cloud decisions.  Local-only
  snapshots/evidence/audit are reported separately and are all traced.
- Valid decisions come from the deterministic mock provider.  Live-provider
  utility and validation are covered by the live benchmark evidence; AC-06's
  trace/negative-control gates do not require live cloud.
- The audit trace endpoint returns the stored run (including `evidence_refs`)
  alongside the hash-chained events.  Snapshot, policy and feature digests are
  recorded in the event payloads; the displayed payload hash is compared
  against both the stored run and the run embedded in the audit trace.
