# PrivateVault CFO benchmark run

- Generated: `2026-12-24T15:06:26Z`
- Label: **mock/replay** (live cloud: BLOCKED)
- Corpus: `corpus_v1` manifest sha256 `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`
- Tasks: 120 frozen test tasks on P09, P10

| Arm | Name | Utility | Numeric | Proposal | Evidence | Leakage events | Canary leak rate | Failures | p50 ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | Full context | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 3360 | 1.0000 | 0 | 1284.37 | 2930.69 |
| B | PII redaction | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 1285.46 | 2931.16 |
| C | Ratio masking | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 1285.10 | 2931.24 |
| D | Strict minimization | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 1412.05 | 3024.52 |
| E | Local only | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 1284.40 | 2930.55 |
| F | Deterministic baseline | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 1284.07 | 2930.47 |

## Provider status

All cloud arms use the deterministic mock/replay provider. This creates a utility ceiling effect: proposal validity/utility is not evidence of live model quality. Real AC-09 evidence remains BLOCKED until a live synthetic run is performed.

## Metrics

- Retrieval transaction recall@10: 1.0
- Retrieval document status: NOT_RUN
- Forecast baseline MAE: 70984
- Forecast ETS: RAN
- ST-11 mean reconstruction error (pp): 4.5557

Raw per-task outputs are under `raw/`. No real data was used.
