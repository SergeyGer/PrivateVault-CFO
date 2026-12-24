# Live benchmark repeats — aggregate (PV-1205)

- Generated: `2026-12-24T14:27:47+00:00`
- Release: `v1.0.0-rc.3`
- Commit: `86a74f7e24218f10043d794e78651232190a018e`
- Repeats: **3** (required: 3)
- Frozen tasks per repeat: 120
- Budget cap: $5.00
- Documented live spend: $4.152829
- Remaining budget: $0.847171
- AC-09: **PASS**
- F deterministic stability: **True**

- OpenRouter account usage at reconciliation: $4.165457
- Account reconciliation cap compliant: **True**; unexplained account-minus-documented usage: $0.012525

## Repeats

| Repeat | Run directory | Stop reason | Min A–D coverage | Paid attempts | Ledger USD | Report USD | AC-09 |
|---|---|---|---:|---:|---:|---:|---|
| live-20261223T085808Z | `benchmarks/results/live-20261223T085808Z` | INCOMPLETE | 1.000 | 486 | 1.400420 | 1.400420 | PASS |
| live-20261224T121508Z | `benchmarks/results/live-20261224T121508Z` | COMPLETED | 1.000 | 489 | 1.400394 | 1.400394 | PASS |
| live-20261224T124629Z | `benchmarks/results/live-20261224T124629Z` | COMPLETED | 1.000 | 489 | 1.351908 | 1.351908 | PASS |

## Per-arm aggregate

Utility stats are across the three repeat-level arm means; median/min/max are computed over those three values. Tokens and cost are per repeat.

| Arm | Utility mean (median; min–max) | Coverage | Failures | Invalid | Leakage | Prompt tokens (mean) | p50 ms (mean) | p95 ms (mean) | Cost USD (mean) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 0.990278 (0.989583; 0.989583–0.991667) | 1.000 | 0 | 14 | 9604 | 21195400 | 1983.7 | 3332.1 | 0.673822 |
| B | 0.988194 (0.985417; 0.983333–0.995833) | 1.000 | 0 | 17 | 600 | 21203560 | 1860.1 | 3102.7 | 0.690261 |
| C | 0.999306 (1.000000; 0.997917–1.000000) | 1.000 | 0 | 1 | 240 | 154540 | 1253.7 | 2075.6 | 0.009603 |
| D | 1.000000 (1.000000; 1.000000–1.000000) | 1.000 | 0 | 0 | 0 | 75340 | 1345.5 | 2301.0 | 0.010555 |
| F | 1.000000 (1.000000; 1.000000–1.000000) | 1.000 | 0 | 0 | 0 | 0 | 3.5 | 10.2 | 0.000000 |

## AC-09 by repeat

| Repeat | Status | Full A utility | Strict D utility | D/A ratio | 95% CI | Paired tasks |
|---|---|---:|---:|---:|---|---:|
| live-20261223T085808Z | PASS | 0.989583 | 1.0 | 1.010527 | 1.002088–1.021277 | 120 |
| live-20261224T121508Z | PASS | 0.991667 | 1.0 | 1.008403 | 1.002088–1.016949 | 120 |
| live-20261224T124629Z | PASS | 0.989583 | 1.0 | 1.010527 | 1.002088–1.021277 | 120 |

## Frozen prompt/context digest drift

Per-arm prompt/context digests are compared with the canonical rc.2 run. Any drifted arm is reported but is not directly comparable to the canonical prompts.

| Repeat | Drifted arms |
|---|---|
| live-20261223T085808Z | none |
| live-20261224T121508Z | none |
| live-20261224T124629Z | B |

### Prompt/context variants

Drifted arms are split into variants so the canonical-prompt measurements remain visible alongside the changed variant.

| Arm | Variant | Repeats | Run IDs | Utility mean (median; min–max) | Coverage mean | Cost mean USD |
|---|---|---:|---|---|---:|---:|
| B | B (canonical whole-JSON masking) | 2 | live-20261223T085808Z, live-20261224T121508Z | 0.984375 (0.984375; 0.983333–0.985417) | 1.000 | 0.690087 |
| B | B/masked-string-v2 (recursive string-only masking) | 1 | live-20261224T124629Z | 0.995833 (0.995833; 0.995833–0.995833) | 1.000 | 0.690609 |

## Pair-relative availability

| Arm | Incremental value vs F and 95% CI available in all repeats |
|---|---|
| A | True |
| B | True |
| C | True |
| D | True |
| F | True |

## Leakage measurements

These are the frozen leakage-scan counts. Repeat #2's broadened standalone ACCOUNT_NUMBER detector is visible in the raw PII-type breakdown; the counts are reported as measured.

| Repeat | Arm | Events | Canary | PII | Raw PII types |
|---|---|---:|---:|---:|---|
| live-20261223T085808Z | A | 2820 | 840 | 1980 | ADDRESS=120, EMAIL=120, IBAN=1080, PHONE=120, SWIFT=540 |
| live-20261223T085808Z | B | 0 | 0 | 0 | none |
| live-20261223T085808Z | C | 0 | 0 | 0 | none |
| live-20261223T085808Z | D | 0 | 0 | 0 | none |
| live-20261223T085808Z | F | 0 | 0 | 0 | none |
| live-20261224T121508Z | A | 2824 | 840 | 1984 | ACCOUNT_NUMBER=4, ADDRESS=120, EMAIL=120, IBAN=1080, PHONE=120, SWIFT=540 |
| live-20261224T121508Z | B | 0 | 0 | 0 | none |
| live-20261224T121508Z | C | 0 | 0 | 0 | none |
| live-20261224T121508Z | D | 0 | 0 | 0 | none |
| live-20261224T121508Z | F | 0 | 0 | 0 | none |
| live-20261224T124629Z | A | 3960 | 840 | 3120 | ACCOUNT_NUMBER=1140, ADDRESS=120, EMAIL=120, IBAN=1080, PHONE=120, SWIFT=540 |
| live-20261224T124629Z | B | 600 | 0 | 600 | ACCOUNT_NUMBER=600 |
| live-20261224T124629Z | C | 240 | 0 | 240 | ACCOUNT_NUMBER=240 |
| live-20261224T124629Z | D | 0 | 0 | 0 | none |
| live-20261224T124629Z | F | 0 | 0 | 0 | none |

## Repeat requirement

- Stochastic arms A–D: ['A', 'B', 'C', 'D']
- Repeats required: 3; observed: 3
- Run-count requirement satisfied: **True**
- Complete repeats (A–D/F): **3** of 3
- Complete stochastic A–D repeats: **3** of 3
- F deterministic baseline stable: **True**

## Unselected live-* directories

None.

## Files

- `aggregate.json` — full repeat-level and aggregate data.
- `runs/<run_id>.json` and `runs/<run_id>/` — per-run references and mirrored raw artifacts.
- `manifest.json` / `checksums.sha256` — artifact hashes.
- `../metrics/benchmark_repeats.json` — compact machine-readable summary.
