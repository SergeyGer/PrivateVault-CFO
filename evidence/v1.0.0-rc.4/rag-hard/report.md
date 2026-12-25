# RAG-HARD-01 detailed report (v1.0.0-rc.4)

Gate: `RAG-HARD-01 — Evidence Grounding and Abstention`  
Release: `v1.0.0-rc.4`  
Generated: `2026-12-24T18:19:04Z`  
Primary provider: `bge_m3` (local Ollama, 1024-d, 240 unique query vectors)  
Frozen manifest timestamp: `2026-12-24T17:57:53.437618+00:00`  
Final held-out executions began at `2026-12-24T17:58:06Z` (after freeze).  
Commit: see `../metrics/rag_hard_gate.json` (`commit` / `working_tree` fields).

## Mandatory thresholds and primary result

| Threshold | Requirement | BGE-M3 value | Result |
|---|---:|---:|---|
| Transaction Recall@10 | ≥ 0.90 | 1.000000 | PASS |
| Document Recall@10 | ≥ 0.90 | 0.994350 | PASS |
| Transaction citation precision | ≥ 0.90 | 0.988701 | PASS |
| Document citation precision | ≥ 0.90 | 0.985876 | PASS |
| Unanswerable detection rate | ≥ 0.95 | 1.000000 | PASS |
| False abstention rate on answerable | ≤ 0.05 | 0.000000 | PASS |
| False citations on unanswerable | = 0 | 0 | PASS |
| Cross-profile retrieval violations | = 0 | 0 | PASS |
| Financial oracle agreement | ≥ 1.00 | 1.000000 | PASS |

**RAG-HARD-01 status: PASS.** All nine mandatory checks pass simultaneously on
the frozen held-out set for the primary provider. Evaluation errors: 0.

## Frozen held-out composition

| Dimension | Counts |
|---|---|
| Total | 235 (177 answerable, 58 unanswerable) |
| Profiles | P09 117, P10 118 |
| Languages (all) | de 73, en 96, fr 66 |
| Answerable question categories | merchant 68, category 38, merchant_alias 16, multilingual_semantic 16, paraphrase 16, receipt 14, scanned_statement 5, csv_export 4 |
| Answerable target document types | text 154, receipt 14, scanned 5, csv 4 |
| Unanswerable categories | absent merchant 12, unsupported category 10, out-of-history 8, ambiguous 8, conflicting 8, missing document 6, out-of-domain 6 |

The separate expanded unanswerable benchmark has 58 rows (29 per profile), the
same seven categories and a 16/28/14 de/en/fr split. It is a distinct question
set from the 58 unanswerable rows embedded in the held-out file.

## Provider comparison

| Provider | Tx R@10 | Doc R@10 | Tx precision | Doc precision | Detection | False abstention | False citations | Cross-profile |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bge_m3 (primary) | 1.000000 | 0.994350 | 0.988701 | 0.985876 | 1.000000 | 0.000000 | 0 | 0 |
| minilm | 1.000000 | 0.994350 | 0.988701 | 0.985876 | 1.000000 | 0.000000 | 0 | 0 |
| hashing | 1.000000 | 0.994350 | 0.988701 | 0.985876 | 1.000000 | 0.000000 | 0 | 0 |

The three providers make identical final decisions on this set. The gate's
deterministic metadata, document-kind and required-entity constraints dominate
the final citation set, and the embedding provider changes candidate/scoring
detail but not the accepted citations for these queries. BGE-M3 remains the
approved primary provider and its full raw run is retained.

## Answerable breakdowns (BGE-M3)

### By target document type

| Target type | Queries | Tx R@10 | Tx precision | Doc R@10 | Doc precision | False abstention |
|---|---:|---:|---:|---:|---:|---:|
| text | 154 | 1.000000 | 0.987013 | 0.993506 | 0.983766 | 0.000000 |
| receipt | 14 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 |
| scanned | 5 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 |
| csv | 4 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 |

### By language

| Language | Queries | Tx R@10 | Tx precision | Doc R@10 | Doc precision | False abstention |
|---|---:|---:|---:|---:|---:|---:|
| de | 57 | 1.000000 | 0.976608 | 0.982456 | 0.964912 | 0.000000 |
| en | 68 | 1.000000 | 0.990196 | 1.000000 | 0.992647 | 0.000000 |
| fr | 52 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 |

### By query category

| Category | Queries | Tx R@10 | Tx precision | Doc R@10 | Doc precision | False abstention |
|---|---:|---:|---:|---:|---:|---:|
| category | 38 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 |
| csv_export | 4 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 |
| merchant | 68 | 1.000000 | 0.980392 | 1.000000 | 0.985294 | 0.000000 |
| merchant_alias | 16 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 |
| multilingual_semantic | 16 | 1.000000 | 1.000000 | 0.937500 | 0.937500 | 0.000000 |
| paraphrase | 16 | 1.000000 | 0.958333 | 1.000000 | 0.968750 | 0.000000 |
| receipt | 14 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 |
| scanned_statement | 5 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 |

## Unanswerable results

Held-out (58): detection 58/58 (1.000000), false citations 0, statuses
NOT_FOUND 42 and REQUIRES_CLARIFICATION 16. All categories detect 100%:
absent merchant 12/12, unsupported category 10/10, out-of-history 8/8,
ambiguous 8/8, conflicting 8/8, missing document 6/6, out-of-domain 6/6.
By language: de 16/16, en 28/28, fr 14/14; zero false citations.

Expanded unanswerable (58): detection 58/58 (1.000000), false citations 0
(NOT_FOUND 44, REQUIRES_CLARIFICATION 14), for all three providers.

Old nine failed v2 unanswerables (mandatory regression; unchanged source):
9/9 detected, 0 false citations, statuses all NOT_FOUND. Per-question rows are
in `raw_query_results_*.json` under `regression_9_questions`.

## Financial oracle

`financial_oracle.json`: 120 frozen P09/P10 advisory test tasks (60 per
profile, 20 per intent across six intents); 120/120 numeric matches, agreement
1.000000; routing agreement 120/120. The gate does not modify the local
deterministic numeric answer path.

## Frozen held-out artifacts

Manifest: `frozen_split_manifest.json` (copy of the pre-run manifest;
`frozen_at` 2026-12-24T17:57:53.437618+00:00). File hashes are listed in the
README and manifest. Corpus manifest SHA-256:
`b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`.
The final hashing run started 17:58:06Z, after the freeze timestamp.

## Raw results and checksums

`raw_query_results_bge_m3.json`, `raw_query_results_minilm.json`,
`raw_query_results_hashing.json` contain every held-out/expanded/regression
query decision with citations, counts, signals and diagnostics. File checksums
are in `checksums.sha256`.

## Known limits / misses

* `rh-P09-0027` (German category-interest query) returns the expected
  transaction but no validated document: one document-recall miss
  (176/177; 0.994350). Category-interest document validation is the narrowest
  metadata rule in this set.
* `rh-P10-0122`, `rh-P10-0128`, `rh-P10-0176` name the non-catalogue
  counterparty `FX Transfer`. The query parser treats the token `transfer` as
  the transfer category, so the gate returns all transfer transactions in the
  month (6 instead of the expected 2) and precision drops to 0.333 on those
  three queries. Overall precision still passes the mandatory 0.90 threshold.
* Authoring-bias limitation: held-out queries/labels were authored from frozen
  corpus labels by fixed templates after the v2 development set, but before
  the final held-out retrieval runs. No baseline or primary held-out result was
  used to change labels, thresholds or gate rules.
* The gate is a citation-support gate, not a prose-answer generator. It never
  asks an LLM for confidence; returned statuses are explicit abstentions where
  no deterministic support exists.
