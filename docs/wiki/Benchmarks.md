# Benchmarks

PrivateVault CFO keeps three evidence families separate: the frozen
mock/replay benchmark, live provider runs, and supplementary evaluations
(retrieval, risk, reasoning).

## Frozen mock/replay (FR-19)

The rc.1 report under `benchmarks/results/latest.json` remains the canonical
deterministic mock/replay baseline: all A–F arms score 1.0 under the
deterministic mock, and it is not evidence of live model quality.

## Live privacy–utility (PV-1105 / PV-1205)

The live benchmark uses synthetic P09/P10 tasks, 120 tasks per repeat, arm E
being the real local-LLM arm.

* rc.2 canonical run: A–D/F complete; AC-09 PASS; spend $1.400420.
* rc.3 added two approved repeats and aggregated all three:
  * three complete A–D/F repeats; AC-09 PASS in all three;
  * D utility 1.0 vs A 0.9896 / 0.9917 / 0.9896;
  * D/A ratios 1.010527 / 1.008403 / 1.010527 (mean 1.009819);
  * documented spend **$4.15282928 of $5.00**; account usage $4.16545738;
    unexplained residual $0.01252510; no unapproved live attempts;
  * F deterministic content stable;
  * Arm B repeat 2 is a `masked-string-v2` prompt variant and is reported
    separately;
  * as-run leakage and a current-detector rescan are both reported (rescan:
    A 3,360 events including 840 canaries and 540 `ACCOUNT_NUMBER`;
    B/C/D/F 0). A 1,464 paid attempts in total across the three runs.

## Arm E local LLM (PV-1204)

* 12-task dev pilot: `qwen2.5:3b-instruct-q4_K_M` utility 0.9167, validity
  0.667, p50 73.0 s, 1.89 tok/s; `qwen3:4b-instruct-2507` utility 0.6875,
  validity 0.0, p50 125.7 s. Selection used frozen dev tasks only.
* 7B 12-task dev pilot did **not** complete.
* Full 120-task held-out run started but has **1/3 repeats complete** at this
  snapshot (repeat 1: 120/120 E, 120/120 F). No full-run local-LLM utility is
  claimed.
* The latest generated acceptance matrix records AC-10 PASS on the independent
  risk gate, not on Arm E.

## Extended retrieval v2 (PV-1205)

180 queries (120 unchanged base + 16 multilingual, 16 paraphrase, 14 receipt,
5 scanned-statement, 9 unanswerable); 203 docs/448 chunks seeded including all 5
scans and 14 receipts, 0 skipped.

| Provider | Tx Recall@10 | Tx precision | Doc Recall@10 | Doc precision | Unans abstention | Unans false citation |
|---|---:|---:|---:|---:|---:|---:|
| bge-m3 | 0.9883 | 0.8407 | 0.9942 | 0.8417 | 0/9 | 9/9 |
| MiniLM | 0.9474 | 0.8250 | 0.9591 | 0.8198 | 0/9 | 9/9 |
| hashing | 0.8772 | 0.7862 | 0.9708 | 0.8287 | 0/9 | 9/9 |

The base 120 questions remain 1.0/1.0/1.0. Hard-query precision is below 0.90
and unanswerable questions are a known weakness.

## Risk / re-identification (PV-1203)

Held-out 16/16 high-risk combinations denied, 17/17 ordinary allowed, 0 false
denials; known-anchor mean error 3.0087 pp (ST-11 baseline 3.7589 pp);
linkability top-1 0.3333 after gate; budget concurrency 5/5 with overspend 0;
mock arm D utility 1.0 before/after. Policy heuristic, not anonymity/DP proof.

## Reasoning benchmark (PV-1206)

40 frozen synthetic tasks/config exist; **no results** (NOT RUN). Separate
research benchmark, not a release gate.

## References

* [docs/benchmark.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/benchmark.md)
* [docs/benchmark-live.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/benchmark-live.md)
* [docs/benchmark-live-repeats.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/benchmark-live-repeats.md)
* [docs/retrieval-extended.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/retrieval-extended.md)
* [docs/risk-evaluation.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/risk-evaluation.md)
* [docs/reasoning.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/reasoning.md)
