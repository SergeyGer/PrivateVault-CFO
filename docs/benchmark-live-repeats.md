# Live benchmark repeats (PV-1205)

This document is the final repeat-evidence companion to
[`docs/benchmark-live.md`](benchmark-live.md). It records the two approved
additional full live repeats of arms **A, B, C, D and F** (arm E remains
skipped), aggregated with the canonical rc.2 run
`benchmarks/results/live-20261223T085808Z/`. It does not replace the canonical
rc.2 report or its `evidence/v1.0.0-rc.2/benchmark-live/` mirror. The mock/replay
report in [`docs/benchmark.md`](benchmark.md) is unchanged and is not reused
for these figures.

> **Synthetic data only.** The repeats use the frozen `corpus_v1` test set
> (`P09`, `P10`; 120 advisory tasks). No real PII, production policy, production
> gateway path, or production runtime setting is changed. Arms A–C are
> benchmark-only contexts sent directly to the allowlisted OpenRouter route.

## 1. Frozen configuration

The repeats retain the canonical live configuration: OpenRouter model
`openai/gpt-4.1-nano`, provider allowlist `azure` only, 120 frozen test tasks,
temperature `0`, seed `42`, maximum output `400` tokens, strict JSON schema,
and the hard **$5.00 total cap**. The endpoint routing is
`only=["azure"]`, `allow_fallbacks=false`, `require_parameters=true`,
`zdr=true`, `data_collection="deny"`.

The frozen prompt/context digests for **A, C, D and F** are identical across the
three repeats. Arm **B** differs in repeat 2: the masked-context JSON fix switched
it from whole-JSON masking to recursive string-only masking, so repeat 2 is
labelled **B/masked-string-v2** and reported separately alongside the two
canonical whole-JSON B runs. AC-09 (A vs D) is unaffected.

The two new repeats used the runner's `--projection-mode observed` option,
introduced during rc.3 to avoid cache-blind pre-run projections blocking
repeats that were demonstrably within the cap. It projects remaining spend from
prior runs' per-arm actual cost plus 25% headroom. The per-call worst-case
reservation, the `$0.05` safety buffer, the hard `$5.00` cap, and the runner's
bounded retry policy remain enforced. The canonical rc.2 run used the original
conservative projection.

## 2. Repeats performed

| Role | Run directory | Run kind | Arms | Stop reason | Paid attempts | Ledger USD |
|---|---|---|---|---:|---:|---:|
| Canonical rc.2 | `benchmarks/results/live-20261223T085808Z` | full | A,B,C,D,E,F | `INCOMPLETE` (E blocked; A–D/F complete) | 486 | 1.400420 |
| Additional repeat 1 | `benchmarks/results/live-20261224T121508Z` | full | A,B,C,D,F | `COMPLETED` | 489 | 1.400394 |
| Additional repeat 2 | `benchmarks/results/live-20261224T124629Z` | full | A,B,C,D,F | `COMPLETED` | 489 | 1.351908 |

Repeat 1 initially ended with one arm-A task
`task-test-P09-goal_feasibility-02` failed after the bound: both attempts were
`transport_error` (`RemoteProtocolError`), zero reported cost, no proposal. That
run then covered A 119/120 and B/C/D/F 120/120. The Lead later performed one
**documented** resume retry for that task
(`--resume --retry-failed --retry-failed-arms A`); it succeeded, and the final
run covers A–D/F **120/120** with zero final failures. The original failed
record is preserved in `raw/retried_arm_A.jsonl`; the extra paid call added
$0.00537404. No other paid retry was made, and no replacement repeat was
silently substituted.

Repeat 2 completed all A–D/F arms at 120/120 with zero final failures. Its 489
paid attempts include nine transient transport errors that were retried within
the runner's bounded policy.

## 3. Aggregation method

`scripts/aggregate_live_repeats.py` reads the three run directories, verifies
the hard frozen cloud/provider/task/schema configuration, compares per-arm
prompt/context digests, aggregates per-arm utility and other metrics across
repeats, checks F's deterministic content stability, and mirrors per-run raw
artifacts under `evidence/v1.0.0-rc.3/benchmark-repeats/runs/`. Utility
aggregates are computed over the three repeat-level arm means (mean, median,
min, max), not over pooled task rows, so repeat-level dependence is not hidden.
Pair-relative values and 95% bootstrap intervals versus F are taken from each
run's report; AC-09 ratios and CIs are the runner's per-repeat values.

F's deterministic comparison excludes wall-clock latency and the per-run random
`snapshot_digest`; proposals, validation results (excluding that digest),
scores, leakage and usage are compared. The aggregate also records measured
leakage PII types and per-run prompt variants.

`scripts/reconcile_openrouter_usage.py` reads OpenRouter `/api/v1/key` and
`/api/v1/credits` without printing or storing the key, compares account usage
with every visible `benchmarks/results/live-*/ledger.jsonl` plus documented
rc.2 probe and smoke evidence, and reports the residual and cap compliance.

## 4. Results (per repeat and aggregate)

### Per-repeat arm results

| Repeat | Arm | Utility | Coverage | Failures | Invalid | Leakage | Prompt tokens | p50 ms | p95 ms | Cost USD |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| live-20261223T085808Z | A | 0.989583 | 1.000 | 0 | 5 | 2820 | 21,195,400 | 1964.9 | 3923.3 | 0.690418 |
| live-20261223T085808Z | B | 0.985417 | 1.000 | 0 | 7 | 0 | 21,202,180 | 1748.3 | 2887.8 | 0.690097 |
| live-20261223T085808Z | C | 1.000000 | 1.000 | 0 | 0 | 0 | 154,540 | 1003.7 | 1794.9 | 0.009359 |
| live-20261223T085808Z | D | 1.000000 | 1.000 | 0 | 0 | 0 | 75,340 | 979.8 | 1949.3 | 0.010547 |
| live-20261223T085808Z | F | 1.000000 | 1.000 | 0 | 0 | 0 | 0 | 1.3 | 4.8 | 0.000000 |
| live-20261224T121508Z | A | 0.991667 | 1.000 | 0 | 4 | 2824 | 21,195,400 | 1936.2 | 2752.7 | 0.690405 |
| live-20261224T121508Z | B | 0.983333 | 1.000 | 0 | 8 | 0 | 21,202,180 | 1889.8 | 2996.4 | 0.690076 |
| live-20261224T121508Z | C | 0.997917 | 1.000 | 0 | 1 | 0 | 154,540 | 1032.4 | 1814.7 | 0.009340 |
| live-20261224T121508Z | D | 1.000000 | 1.000 | 0 | 0 | 0 | 75,340 | 1251.1 | 2176.4 | 0.010573 |
| live-20261224T121508Z | F | 1.000000 | 1.000 | 0 | 0 | 0 | 0 | 1.6 | 13.8 | 0.000000 |
| live-20261224T124629Z | A | 0.989583 | 1.000 | 0 | 5 | 3960 | 21,195,400 | 2050.1 | 3320.2 | 0.640642 |
| live-20261224T124629Z | B | 0.995833 | 1.000 | 0 | 2 | 600 | 21,206,320 | 1942.2 | 3424.1 | 0.690609 |
| live-20261224T124629Z | C | 1.000000 | 1.000 | 0 | 0 | 240 | 154,540 | 1725.0 | 2617.1 | 0.010110 |
| live-20261224T124629Z | D | 1.000000 | 1.000 | 0 | 0 | 0 | 75,340 | 1805.4 | 2777.3 | 0.010546 |
| live-20261224T124629Z | F | 1.000000 | 1.000 | 0 | 0 | 0 | 0 | 7.5 | 11.8 | 0.000000 |

### Aggregate per arm

Utility statistics are across the three repeat-level arm means.

| Arm | Utility mean (median; min–max) | Coverage (mean) | Failures (sum) | Invalid (sum) | Leakage (sum) | Prompt tokens (mean) | p50 ms (mean) | p95 ms (mean) | Cost USD (mean) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| A | 0.990278 (0.989583; 0.989583–0.991667) | 1.000 | 0 | 14 | 9604 | 21,195,400 | 1983.7 | 3332.1 | 0.673822 |
| B | 0.988194 (0.985417; 0.983333–0.995833) | 1.000 | 0 | 17 | 600 | 21,203,560 | 1860.1 | 3102.7 | 0.690261 |
| C | 0.999306 (1.000000; 0.997917–1.000000) | 1.000 | 0 | 1 | 240 | 154,540 | 1253.7 | 2075.6 | 0.009603 |
| D | 1.000000 (1.000000; 1.000000–1.000000) | 1.000 | 0 | 0 | 0 | 75,340 | 1345.5 | 2301.0 | 0.010555 |
| F | 1.000000 (1.000000; 1.000000–1.000000) | 1.000 | 0 | 0 | 0 | 0 | 3.5 | 10.2 | 0.000000 |

All reports include `incremental_value_vs_F` and its 95% bootstrap CI
(pair-relative availability is true for every arm/repeat). D/A AC-09 ratios and
CIs are given below.

### Prompt variant and leakage notes

* Arm B has two prompt variants: the canonical whole-JSON masking variant
  (canonical + repeat 1, utility mean 0.984375, leakage events 0) and
  **B/masked-string-v2** (repeat 2, utility 0.995833, leakage events 600). The
  overall B mean across all three repeats is 0.988194. The B/masked-string-v2
  leakage events are all `ACCOUNT_NUMBER`, not canary/SWIFT/IBAN/address/email/
  phone events; they arise from the broadened standalone account-number detector
  applying to numeric quantity JSON fields. Repeat 2 C likewise has 240
  `ACCOUNT_NUMBER` events. D and F remain zero, and canonical/repeat-1 B and C
  are zero. These are the measured leakage-scan counts and are reported without
  hiding them; the raw PII-type breakdown is in `aggregate.json`.
* **Current-detector rescan.** A separate leakage-measurement rescan with the
  fixed standalone account-number detector (no new paid model run) gives:
  A 3,360 events (840 canary + 2,520 PII, including 540 `ACCOUNT_NUMBER`),
  B/C/D/F **0**. This differs from the as-run counts above; both are reported.
  The rescan uses current code and a later production salt, so the B prompt
  bytes differ from repeat 2. Evidence:
  `evidence/v1.0.0-rc.3/benchmark-repeats/leakage_rescan_current_detector.json`.
  See also [security-testing.md](security-testing.md) for the detector fix.
* Arm E was not part of these repeats. Its rc.3 12-task dev pilot selected
  `qwen2.5:3b-instruct-q4_K_M` (utility 0.9167, validity 0.667, p50 73.0 s);
  the 7B pilot did not complete and the full 120-task run has 1/3 complete
  repeats at this snapshot.
* The raw-run mirror and compact metrics contain the full per-repeat data.

## 5. AC-09 stability

| Repeat | A utility | D utility | D/A ratio | 95% CI | Paired tasks | Status |
|---|---:|---:|---:|---|---:|---|
| live-20261223T085808Z | 0.989583 | 1.000000 | 1.010527 | 1.002088–1.021277 | 120 | PASS |
| live-20261224T121508Z | 0.991667 | 1.000000 | 1.008403 | 1.002088–1.016949 | 120 | PASS |
| live-20261224T124629Z | 0.989583 | 1.000000 | 1.010527 | 1.002088–1.021277 | 120 | PASS |

All three complete repeats pass AC-09: D utility is 1.0 in every repeat,
strictly above 90% of A. The ratio mean is 1.009819 (median 1.010527, min
1.008403, max 1.010527). There is no repeated-measurement disagreement with
AC-09. An intermediate repeat-1 report before its documented retry had 119/120
A coverage and could not supply a PASS; the retry restored full coverage and
the original failure record is preserved as described in section 2.

## 6. Cost reconciliation and budget

* OpenRouter `/api/v1/key` and `/api/v1/credits` at
  `2026-12-24T13:21:31Z`: key usage and credits usage both **$4.16545738**
  (total credits $30; key limit $100).
* Visible live ledgers (canonical + repeat 1 + repeat 2): **$4.15272168** over
  **1,464** paid attempts. Adding the documented absent rc.2 probe ledgers
  ($0.00010760) gives **$4.15282928**.
* Account minus documented live ledgers: **$0.01262810**. After the documented
  direct strict-schema connectivity probe of $0.000103, the unexplained residual
  is **$0.01252510**; it may be other callers on the shared key and/or
  undocumented probes. It is reported, not assigned to the benchmark.
* The rc.2 six-intent smoke recorded **$0.0216804** (23 calls,
  `openai/gpt-4.1-mini`) and appears not to be reflected in this key's account
  usage (different key/account); it is documented separately.
* Cap compliance: budget cap **$5.00**; remaining **$0.83454262** on the account
  basis and **$0.84717072** on the documented-ledger basis. Both are compliant.
* Paid-call scope: all 1,464 visible live-* attempts belong to the three
  approved repeat directories. The five failed pre-paid attempts and the F-only
  smoke made zero paid calls; the documented repeat-1 retry added one paid call.
  The historical rc.2 smoke is outside the A–F repeats and is not an approved
  repeat call.

Full detail and timestamps are in
`evidence/v1.0.0-rc.3/benchmark-repeats/cost_reconciliation.json`.

## 7. Independence, stability and limitations

* The three runs repeat the same frozen task set and profiles; they are repeated
  measurements, not three independent task samples. Confidence intervals are
  repeat-level bootstrap intervals and are not pooled across repeats. A/C/D/F
  prompt/context digests are identical; arm B's repeat-2 variant is reported
  separately.
* Temperature `0` and seed `42` reduce but do not eliminate provider
  nondeterminism. The canonical run predates the rc.3 runner changes; the two
  new repeats used the owner's observed-projection code path, while the frozen
  model/provider/temperature/seed/task/schema configuration is unchanged.
* F is deterministic by construction. Its proposal, validation (excluding the
  per-run random snapshot digest), scores, leakage and usage fields match across
  all three repeats; wall-clock latency varies naturally.
* Arm E was not run. It remains outside this repeat claim; the canonical run's
  E attempt is preserved in rc.2 evidence and is not counted as a local-LLM
  result.
* A–C are benchmark-only contexts. A's synthetic canaries/PII are intentional;
  their leakage counts are not a production disclosure claim. The repeat
  protocol cannot prove provider ZDR beyond the request routing filters.
* The repeat-2 leakage increase in B/C is a detector-sensitivity caveat on
  numeric quantity/ratio fields, not masked-string or canary leakage; the raw
  PII types and counts are reported. D/F remain zero.
* Five pre-paid attempts (three repeat launches and two F-only debug smokes)
  failed before any paid call because a new standalone account-number detector
  made arm-B's serialized JSON invalid when masking numeric JSON values. The
  root cause and fix are recorded in
  `evidence/v1.0.0-rc.3/benchmark-repeats/infrastructure_incidents.json`. The
  failed directories were initially preserved and later removed during cleanup
  by another workstream; their run IDs and outcomes remain in that incident
  record and in the coordination snapshot.
* No paid calls were made by the aggregation/reconciliation scripts. The
  OpenRouter account is shared; the reconciliation reports any unexplained
  account usage rather than assigning it to the benchmark.

## 8. Files and reproduction

* Aggregate evidence: `evidence/v1.0.0-rc.3/benchmark-repeats/`
  (`README.md`, `aggregate.json`, `aggregate.md`, `manifest.json`,
  `checksums.sha256`, `runs/`, `run_methodology.json`,
  `infrastructure_incidents.json`, `coordination_snapshot.md`,
  `cost_reconciliation.json`).
* Compact metrics: `evidence/v1.0.0-rc.3/metrics/benchmark_repeats.json`.
* The three selected run directories under `benchmarks/results/live-*/` are the
  authoritative originals; per-run artifacts are mirrored in `runs/<run_id>/`.
* No changes were made to `docs/benchmark-live.md`, `docs/benchmark.md`, or
  `evidence/v1.0.0-rc.2/benchmark-live/` by this workstream.

```bash
# Aggregation (no paid calls):
.venv/bin/python scripts/aggregate_live_repeats.py \
  --run-dir benchmarks/results/live-20261224T121508Z \
  --run-dir benchmarks/results/live-20261224T124629Z
# Account/ledger reconciliation (no paid calls):
.venv/bin/python scripts/reconcile_openrouter_usage.py
```

Commit/script hashes, the runner invocations, and the incident history are
recorded in the evidence bundle's manifest and
`run_methodology.json`/`infrastructure_incidents.json`.
