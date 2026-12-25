# ADR-010: RAG evidence grounding and abstention gate (RAG-HARD-01)

- **Status:** Accepted for `v1.0.0-rc.4` (date 2026-12-25). RAG-HARD-01 PASS.
- **Decision owner:** Project maintainer
- **Related requirements:** `FR-08`, `FR-10`, `NFR-03`; mandatory release gate
  `RAG-HARD-01` (reported separately from AC-01–AC-12)

## Context

The rc.3 extended retrieval v2 evaluation seeded all 203 documents/448 chunks
including scans and receipts, but the hard-query set reported citation precision
0.8407/0.8417 for the best provider and 0/9 abstention on unanswerable
questions. The release therefore needed an explicit, reproducible evidence
grounding and abstention gate, evaluated on a frozen held-out set, rather than
relying on an unbounded LLM confidence judgement.

## Decision

1. **Deterministic citation-support gate.** `pvcfo/rag/gate.py` accepts
   retrieved candidates and returns `SUPPORTED`, `INSUFFICIENT_EVIDENCE`,
   `NOT_FOUND` or `REQUIRES_CLARIFICATION`. Only `SUPPORTED` returns citations.
   Validation covers a relevance-score floor, workspace/profile equality,
   source identifiers, required transaction/document metadata, period and document
   kind matching, deduplication and a top-10 cap. The gate never uses
   LLM-generated confidence and never fabricates citations.
2. **Shared harness/runtime path.** The held-out harness and the advisor/RAG API
   use the same gate; `POST /v1/rag/answer` exposes citations or an explicit
   abstention status and reason. The existing `/v1/rag/search` diagnostic route
   is retained.
3. **Frozen held-out evaluation.** `datasets/synthetic/rag_hard_v1/` contains
   235 held-out queries (177 answerable, 58 unanswerable) plus a separate
   58-question unanswerable set, with languages de/en/fr and profiles P09/P10.
   The manifest freezes questions, labels, thresholds, scoring rules and hashes
   before the final run. BGE-M3 is the approved primary provider; MiniLM and
   hashing are retained baselines.
4. **Mandatory thresholds recorded in the gate artifact.** Transaction/document
   Recall@10 ≥0.90, transaction/document citation precision ≥0.90, unanswerable
   detection ≥0.95, false abstention on answerable ≤0.05, zero false citations on
   unanswerables, zero cross-profile violations and financial-oracle agreement
   1.00. The old nine v2 unanswerables remain a mandatory regression.
5. **Limitations kept visible.** The held-out questions were authored after
   observing the v2 development set (authoring bias), three `FX Transfer` queries
   add extra citations and one German query misses its validated document. The
   gate is a citation-support gate, not a prose-answer generator.

## Consequences

Positive:

* Release-gate evidence for grounding, citation support and abstraction is
  reproducible and independent of model prose confidence.
* Unsupported questions abstain explicitly; the runtime and evaluation share
  rules, so a passing artifact is not a different code path.
* Provider baselines and their identical final decisions are visible rather
  than hidden.

Negative / accepted:

* The gate is strict and heuristic; a question can abstain even when a model
  could answer from broader context.
* MiniLM/hashing make identical decisions on this set, so this gate does not
  demonstrate embedding-provider quality differences.
* The held-out set is synthetic and authoring-biased; it is not a real-bank
  evaluation or a completeness claim.

## Alternatives considered

| Alternative | Why not chosen |
| --- | --- |
| Use LLM confidence or self-reported citations | Not reproducible, not fail-closed, and could accept unsupported claims. |
| Keep the v2 set as the release gate | Its precision and abstention behaviour did not meet the release requirement. |
| Evaluate only the base 120 questions | Insufficient coverage of hard multilingual, receipt, scanned and unanswerable cases. |
| Hide provider baselines | Obscures that the deterministic gate, not the embedder, dominates final decisions on this set. |

## Implementation files

- `pvcfo/rag/gate.py`, `pvcfo/advisor/service.py`, `pvcfo/api/routes/rag.py`
- `pvcfo/benchmark/rag_hard.py`, `scripts/run_rag_hard_gate.py`
- `datasets/synthetic/rag_hard_v1/`
- `tests/unit/test_rag_gate.py`, `tests/unit/test_rag_hard_regression.py`
- `docs/rag-hard-gate.md`, `evidence/v1.0.0-rc.4/rag-hard/`,
  `evidence/v1.0.0-rc.4/metrics/rag_hard_gate.json`

## Verification

RAG-HARD-01 PASS: 235 held-out queries (177 answerable/58 unanswerable) plus
separate 58 unanswerables; BGE-M3 Tx R@10 1.000000, Doc R@10 0.994350, Tx
precision 0.988701, Doc precision 0.985876, unanswerable detection 1.000000,
false abstention 0.000000, false citations 0, cross-profile 0, oracle 1.000000
(120/120); old nine 9/9 and expanded 58/58 detected. Evaluation errors: 0.
