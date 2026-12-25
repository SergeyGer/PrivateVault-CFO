# Benchmarks

> Compact confirmed-results view and labels: [Evaluation & Benchmarks](Evaluation-and-Benchmarks).
> Historical live/mock/local detail remains on this page and in `evidence/`.

PrivateVault CFO keeps evidence families separate: the frozen mock/replay
benchmark, live provider runs, and supplementary local evaluations (Arm E,
RAG-HARD, retrieval, risk, reasoning).

## Frozen mock/replay (FR-19)

The rc.4 mock/replay rerun is `benchmarks/results/20261225T062806Z/`
(`latest.json`, release label `v1.0.0-rc.4`): all A–F arms score 1.0 under the
deterministic mock, live status is BLOCKED, and no new paid cloud calls were
made. This is not evidence of live model quality. The rc.1 frozen run remains
the canonical deterministic baseline, and the rc.3 mock rerun is historical.

## Live privacy–utility (PV-1105 / PV-1205, rc.2/rc.3 history)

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

rc.4 made no new paid cloud calls; this live A–D/F evidence is retained as
history.

## Arm E local LLM (PV-1204 / PV-1302, rc.4 PASS)

* rc.4 selected `qwen2.5:3b-instruct-q4_K_M` on frozen dev tasks and completed
  **3/3 held-out repeats**, with 120/120 E and 120/120 F records each.
* Repeat 1 utility 0.89375 (95% CI 0.872917–0.914583); repeats 2/3 0.854167
  (0.831250–0.875000); combined **0.867361** (0.854167–0.879861); proposal
  validity 0.469444; failures 0; outbound leakage 0; response leakage 192;
  e2e p50/p95 50.99/109.38 s; pooled 2.4332 tok/s.
* 7B (`qwen2.5:7b-instruct-q4_K_M`) is a **post-selection reference**: 12
  attempted, 9 complete, 3 `PROPOSAL_JSON_PARSE_ERROR`, 0 timeouts, utility
  0.666667, validity 0.416667, p50 51.29 s, 3.1082 tok/s and peak RSS 4907 MB.
  The selected model remains 3B.
* Raw invalid proposals are rejected by the deterministic validator and never
  accepted as truth; the deterministic intent/numeric/evidence components stay
  1.0. AC-10 is still based on the independent retained risk-gate evidence.

## RAG-HARD-01 (rc.4, PASS)

Frozen held-out **235 queries** (177 answerable, 58 unanswerable) plus a separate
expanded **58-question** unanswerable set. BGE-M3 primary results: transaction
Recall@10 1.000000, document Recall@10 0.994350, transaction precision 0.988701,
document precision 0.985876, unanswerable detection 1.000000, false abstention
0.000000, false citations on unanswerables 0, cross-profile 0, financial oracle
1.000000 (120/120). Old nine unanswerables 9/9; expanded 58/58; MiniLM/hashing
produce identical final decisions. The `false citations = 0` figure applies to
unanswerable queries; limits: held-out authoring bias, one German
document-recall miss and three answerable `FX Transfer` queries with extra
citations (per-query precision 0.333). The gate is a citation-support gate, not
a prose-answer generator.

## Extended retrieval v2 (PV-1205, historical)

180 queries (120 unchanged base + 16 multilingual, 16 paraphrase, 14 receipt,
5 scanned-statement, 9 unanswerable); 203 docs/448 chunks seeded including all 5
scans and 14 receipts, 0 skipped.

| Provider | Tx Recall@10 | Tx precision | Doc Recall@10 | Doc precision | Unans abstention | Unans false citation |
|---|---:|---:|---:|---:|---:|---:|
| bge-m3 | 0.9883 | 0.8407 | 0.9942 | 0.8417 | 0/9 | 9/9 |
| MiniLM | 0.9474 | 0.8250 | 0.9591 | 0.8198 | 0/9 | 9/9 |
| hashing | 0.8772 | 0.7862 | 0.9708 | 0.8287 | 0/9 | 9/9 |

The base 120 questions remain 1.0/1.0/1.0. Hard-query precision was below 0.90
and unanswerable questions a known weakness in rc.3; RAG-HARD-01 is the rc.4
release gate.

## Risk / re-identification (PV-1203, rc.3 evidence retained)

Held-out 16/16 high-risk combinations denied, 17/17 ordinary allowed, 0 false
denials; known-anchor mean error 3.0087 pp (ST-11 baseline 3.7589 pp);
linkability top-1 0.3333 after gate; budget concurrency 5/5 with overspend 0;
mock arm D utility 1.0 before/after. Policy heuristic, not anonymity/DP proof.

## Reasoning benchmark (PV-1206)

40 frozen synthetic tasks/config exist; **no results** (NOT RUN). Separate
research benchmark, not a release gate.

## References

* [docs/benchmark.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/benchmark.md)
* [docs/arm-e.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/arm-e.md)
* [docs/rag-hard-gate.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/rag-hard-gate.md)
* [docs/benchmark-live.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/benchmark-live.md)
* [docs/benchmark-live-repeats.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/benchmark-live-repeats.md)
* [docs/retrieval-extended.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/retrieval-extended.md)
* [docs/risk-evaluation.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/risk-evaluation.md)
* [docs/reasoning.md](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/reasoning.md)
