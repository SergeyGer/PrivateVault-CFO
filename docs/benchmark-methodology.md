# Benchmark methodology, ceilings and oracle independence

This note records how to interpret the frozen privacy-utility benchmark
(FR-19), the rc.3 live A–D/F repeats and the separate `reasoning_v1` research
benchmark for **v1.0.0-rc.4**. It does not replace the result documents
([`benchmark.md`](benchmark.md), [`benchmark-live.md`](benchmark-live.md),
[`benchmark-live-repeats.md`](benchmark-live-repeats.md) and
[`reasoning.md`](reasoning.md)); it documents the methodology, the ceilings and
the limits of what those results establish.

> **Scope of this note.** No paid cloud call and no multi-model comparison was
> initiated for this note. rc.4 may reuse the rc.3 A–D/F cloud repeats only if
> the provenance equivalence checks in
> [`release-provenance.md`](release-provenance.md) pass. Arm E and the
> reasoning benchmark are local-only and separate from AC-09/AC-10. The
> acceptance criteria and the additional mandatory release gates are reported
> separately (see §7).

## 1. What the benchmark measures

### 1.1 Advisory tasks and the four utility components

`corpus_v1` contains 144 advisory tasks; 120 are the frozen test tasks
(`P09`/`P10`, six intents × 20 variants; ten per profile/intent) and 24 are dev
(`P07`/`P08`). The frozen test tasks are the only tasks used for the live
A–D/F repeats. Each task has a frozen `expected` answer produced at corpus
generation time.

Per-task utility is the mean of four equal-weight 0–1 components
([`benchmark.md`](benchmark.md) §3):

| Component | Weight | What is checked |
|---|---:|---|
| Intent correctness | 0.25 | answer intent equals the frozen task intent |
| Numeric correctness | 0.25 | expected fields match exactly (minor units/counts/enums) or within the stated tolerance |
| Proposal feasibility | 0.25 | the proposal passes the canonical local validator |
| Evidence consistency | 0.25 | every cited item resolves to a known transaction/document; an empty list scores 0 |

The live runner constructs the intent, numeric and evidence answer for
**every** arm from the deterministic local answer (`state.local_answer`) and
local evidence result; only the proposal (and therefore proposal feasibility)
comes from the model for arms A–D/E. This is explicit in
[`pvcfo/benchmark/live.py`](../pvcfo/benchmark/live.py) (`_record_for_cloud`
and the local E record call `score_task(..., answer=current.local_answer,
evidence_result=current.evidence_result, ...)`), and is stated in the
limitations of [`benchmark-live.md`](benchmark-live.md) §9.

Consequences:

* F (deterministic, no model call) has intent/numeric/evidence = 1.0 on these
  synthetic tasks and a valid deterministic proposal. Its utility is 1.0.
* A–D/E receive the same deterministic answer and evidence for the first,
  second and fourth components. They cannot **exceed** F on those components;
  they can only lose proposal-feasibility points. Utility is capped at 1.0.
* In the frozen **mock/replay** run, the mock provider also produces valid
  proposals, so all arms A–F have utility 1.0. That run is a harness/leakage
  and determinism artifact, not live model-quality evidence.

For the live repeats, the arithmetic is visible in the results: for example,
Arm E repeat 1 has numeric = 1.0, evidence = 1.0, proposal validity = 0.575 and
utility = 0.75 + 0.25 × 0.575 = **0.89375**. The entire utility gap to F is the
51/120 invalid proposals.

### 1.2 The separate `reasoning_v1` benchmark

`reasoning_v1` has 40 tasks (20 dev `P07`/`P08`, 20 heldout `P09`/`P10`) across
seven families. It is not an AC-09/AC-10 gate and does not modify the advisory
task file. Unlike the advisory tasks, the expected answers in
`datasets/synthetic/reasoning_v1/tasks.jsonl` are generated directly by the
deterministic local engine from each task's typed `baseline_reference`
([`datasets/synthetic/reasoning_v1/build.py`](../datasets/synthetic/reasoning_v1/build.py),
[`pvcfo/benchmark/reasoning.py`](../pvcfo/benchmark/reasoning.py), and
[`reasoning.md`](reasoning.md) §2). The LLM does not see the typed reference or
the expected answer.

The deterministic baseline arm therefore scores **1.0** (40/40) by
construction: it is the engine against engine-generated references. The local
LLM and hybrid arms face the same 0–1 rubric; their incremental value over the
baseline is bounded above by zero. Failure modes still inform where a small
model loses points (numbers, citations, ambiguity, abstention, explanation
keywords), but the baseline's 1.0 is not an independently measured
performance.

## 2. The deterministic baseline and the ceiling

### 2.1 Frozen mock/replay (canonical FR-19 artifact)

The frozen run `benchmarks/results/20261223T103305Z/report.json` (release
`mock/replay`, `provider_live=false`) has utility **1.0000** for every arm A–F.
The rc.3 verification rerun (`benchmarks/results/20261224T150626Z/`,
`evidence/v1.0.0-rc.3/benchmark/`) again records A–F utility 1.0, AC-09 mock
ratio 1.0, zero leakage for B–F and canary leak rate 1.0 for A. The mock
provider returns a fixed valid proposal from context bands; it is not a live
model. Do not cite mock utility as live quality.

### 2.2 rc.3 live A–D/F repeats versus deterministic F

Three complete provider-live repeats (120 tasks, arms A–D/F; arm E excluded)
were aggregated in
[`evidence/v1.0.0-rc.3/benchmark-repeats/`](../evidence/v1.0.0-rc.3/benchmark-repeats/README.md)
and summarized in
[`benchmark_repeats.json`](../evidence/v1.0.0-rc.3/metrics/benchmark_repeats.json):

| Arm | Utility mean (3 repeats) | Repeat utilities | Proposal validity mean | Invalid proposals (sum) | Mean incremental vs F |
|---|---:|---|---:|---:|---:|
| A full context | 0.990278 | 0.989583 / 0.991667 / 0.989583 | 0.961111 | 14 | -0.009722 |
| B PII redaction | 0.988194 | 0.985417 / 0.983333 / 0.995833 | 0.952778 | 17 | -0.011806 |
| C ratio masking | 0.999306 | 1.000000 / 0.997917 / 1.000000 | 0.997222 | 1 | -0.000694 |
| D strict minimization | **1.000000** | 1.000000 / 1.000000 / 1.000000 | **1.000000** | 0 | **0.000000** |
| F deterministic baseline | **1.000000** | 1.000000 / 1.000000 / 1.000000 | **1.000000** | 0 | 0.000000 |

All A–D/F arms have numeric accuracy and evidence consistency 1.0; the
utility differences are entirely proposal validity. F is content-stable across
the three repeats. AC-09 (D utility ≥ 90% of A utility, full coverage) passes
in all three repeats: D/A ratios 1.010527, 1.008403, 1.010527 (mean 1.009819).
The ratio is above 1 only because A's denominator is below 1 due to invalid
proposals, not because D adds analytical value over F. D and F tie at 1.0 in
all three repeats, so **cloud arms D and F have zero incremental utility over F
on this rubric**, and A/B/C are below it. Documented spend was
`$4.15282928` of the `$5.00` cap; OpenRouter account usage was `$4.16545738`
with a `$0.01252510` unexplained residual recorded in `cost_reconciliation.json`.

### 2.3 rc.3 Arm E repeat 1

The rc.3 Arm E evidence
([`evidence/v1.0.0-rc.3/arm-e/arm_e_summary.json`](../evidence/v1.0.0-rc.3/arm-e/arm_e_summary.json))
records one complete held-out repeat (120/120) with the dev-selected local
model `qwen2.5:3b-instruct-q4_K_M`:

* utility mean **0.89375** (95% CI 0.872917–0.914583) vs F **1.0**;
* incremental value vs F **-0.10625**;
* proposal validity **0.575**; **51/120** invalid proposals;
* 64 response-leakage events (a separate privacy metric, not part of utility);
* p50 end-to-end latency ~55.6 s; 0 final failures.

Numeric accuracy and evidence consistency remain 1.0. The utility gap is exactly
the invalid-proposal component. Repeats completed: **1/3**, so this is a
single-repeat result, not a stable three-repeat estimate. The dev pilot
selected the 3B model on 12 dev tasks (utility 0.916667); the other completed
pilot candidate `qwen3:4b-instruct-2507` scored 0.6875 with proposal validity
0.0. The rc.3 7B dev pilot did not complete; rc.4 closure of repeats 2–3 and
the 7B pilot is owned by the Arm E workstream and is tracked separately in
[`arm-e.md`](arm-e.md) and the acceptance matrix. No rc.4 Arm E result is
claimed in this note.

### 2.4 rc.3 reasoning results

The frozen `reasoning_v1` metrics
([`reasoning_benchmark.json`](../evidence/v1.0.0-rc.3/metrics/reasoning_benchmark.json))
record a **PARTIAL** run:

| Arm | Tasks scored | Coverage | Mean score |
|---|---:|---:|---:|
| deterministic baseline | 40 | 1.000 | **1.0000** |
| local LLM (`qwen2.5:3b-instruct-q4_K_M`) | 21 | 0.525 | **0.3989** |
| hybrid (deterministic answer + local LLM explanation/citations) | 21 | 0.525 | **0.9407** |

Of 40 tasks, 21 completed (12 dev, 9 heldout), 1 failed with a parse error
(truncated JSON), 0 timed out and 18 were not attempted within the CPU window.
Local LLM incremental value vs baseline on the 21 paired tasks is **-0.6011**
(0 wins, 20 losses, 1 tie); hybrid is **-0.0593** (0 wins, 7 losses, 14 ties).
The local model never beat the 1.0 engine baseline. Because the held-out
expected answers are engine-generated and the run is only 21/40, neither the
local nor hybrid score is a full-set or independent quality estimate. The
attempted subset was chosen for family/profile coverage and prompt size, not
for favorable outcomes, but it is still a non-random 52.5% subset.

## 3. Oracle construction and independence

### 3.1 What is independent

* **Generator-side advisory oracle.** `advisory_tasks.jsonl` expected values
  were generated by [`pvcfo/synthetic/oracle.py`](../pvcfo/synthetic/oracle.py),
  a separate standard-library implementation that reads only frozen corpus
  artifacts and does not import the ledger, engine, advisor or corpus builder.
  `tests/unit/test_synthetic_tasks.py::test_advisory_expected_matches_independent_oracle`
  recomputes all advisory expectations from the frozen corpus and asserts
  equality. This is a genuine second implementation, not the runtime engine.
* **Frozen held-out fixtures and manifests.** Test profiles `P09`/`P10`,
  advisory tasks, retrieval questions and forecast holdouts are frozen; the
  corpus manifest and file hashes are recorded and checked
  (`scripts/check_evidence_integrity.py`, `tests/unit/test_synthetic_corpus.py`).
  The manifest hash also pins the corpus files used by the live runner.
* **Deterministic scoring rubric and validator.** The utility components,
  tolerances, paired bootstrap convention and proposal validator are fixed code
  and frozen before the run. No model is used as a judge.
* **Deterministic F as a stable reference.** F makes no model call and is
  content-stable across the rc.3 repeats. It is a useful reference for
  *incremental* utility and for content stability, and it anchors the
  observation that model arms cannot exceed 1.0.
* **Independent arithmetic checks.** `pvcfo/engine/oracle.py` and
  `tests/unit/test_engine_oracle.py` contain published golden scenario values
  and independent cash-flow/runway consistency checks that do not call the
  scenario implementation. These check implementation drift, not real-world
  correctness.

### 3.2 What is not independent

* **The advisory oracle shares the specification and authors.** Separate code
  is not a neutral third party: the oracle and engine implement the same
  project-authored definitions, were developed in the same repository and can
  share misinterpretations. The oracle has not been checked against real
  statements, a human reviewer or an external benchmark. A perfect match
  between F and the oracle is consistency, not external validation.
* **The reasoning expected answers are engine-generated.** The baseline arm
  and the expected answers are both the deterministic local engine. This is why
  the baseline is 1.0 by construction; the same-engine dependency is stronger
  than the advisory case. `datasets/synthetic/reasoning_v1/provenance.json`
  states that no LLM generated the expected answers, but it does not make them
  independent of the evaluated engine.
* **F is part of the implementation family.** F is the production deterministic
  answer/validator path, not an independent oracle. Its 1.0 is a statement
  about agreement with frozen expectations and the validator, not proof that
  the calculations or labels are correct.
* **The proposal validator is project code under test.** Proposal feasibility
  is checked by `pvcfo/advisor/validator.py`; F's proposal uses the same
  validator. Validity is therefore not an external judgement of the proposal's
  analytical quality.
* **The live task set and prompts are project-designed.** There is one cloud
  model/provider (`openai/gpt-4.1-nano` via `azure`) and one selected local
  model version in the repeated evidence. The task prompts, contexts,
  rubric and expected answers are all repository artifacts. No external
  task-suite or independent human/LLM judge was used.
* **Human/LLM judging is absent.** Explanation criteria are keyword-group
  heuristics. There is no blinded human evaluation, no inter-rater agreement
  and no LLM-as-judge. The 0.3989/0.9407 scores measure this rubric, not
  general explanatory quality.

### 3.3 Why the ceiling cannot be exceeded

On the measured components, the benchmark is a consistency test, not an
open-ended quality test:

* In the live A–D/F runner, the deterministic local answer and evidence are
  common to every arm. F has a valid deterministic proposal, so F is at the
  rubric ceiling. A–D/E can only match it by producing a valid proposal; any
  invalid proposal lowers utility. In the rc.3 repeats A/B/C had 14/17/1
  invalid proposals and E repeat 1 had 51/120; D and F had none. These invalid
  proposals are the only source of below-1.0 utility in the recorded evidence.
* In `reasoning_v1`, expected answers are engine outputs. The baseline is the
  engine; the local and hybrid arms cannot exceed the 1.0 baseline on this
  rubric. They can only lose on status, field, citation, ambiguity, abstention
  and explanation-keyword criteria.
* The frozen mock provider produces valid proposals for all arms, so mock
  utility is 1.0 across A–F. That is a harness ceiling, not evidence that any
  live model matches F.

This is why `incremental_value_vs_F` for D/F is 0.0 and for A/B/C/E is ≤ 0 in
the recorded runs. It does **not** establish that live models add no value on
tasks outside this rubric, that they could not add value on a different
benchmark, or that a larger local model would behave the same way. Those are
untested questions.

### 3.4 Concrete independent-oracle checks (proposed; not run for rc.4)

These would raise confidence but are not part of rc.4 and are not claimed:

1. **Second independent advisory implementation.** Recompute all 120 test
   expectations from the frozen corpus with a third implementation (for
   example SQL plus a small Python calculation, or a spreadsheet maintained
   independently of `pvcfo/synthetic/oracle.py`), and publish every mismatch
   before any arm is scored.
2. **Manual stratified audit.** A reviewer not involved in implementation
   recomputes a pre-registered stratified sample (for example 18–20 tasks
   covering all six intents and both profiles) directly from the raw synthetic
   statements, blinded to arm outputs and expected values. Report agreement,
   disagreements and the review protocol.
3. **Human-review `reasoning_v1` expectations.** Independently verify the 40
   expected statuses, fields, citations, abstentions and clarification
   requirements from the frozen corpus. Until that exists, the 1.0 baseline is
   engine agreement, not an independent correctness result.
4. **Blinded explanation evaluation.** Use a pre-registered rubric and at least
   two human raters on a sample of local and hybrid explanations; report
   inter-rater agreement and disagreements. This would assess the semantic
   quality that keyword heuristics do not measure. It should not be converted
   into an AC-09 gate retroactively.
5. **Adversarial rubric tests.** Score synthetic responses that are numerically
   correct but cite invalid/missing evidence, that cite correctly but contain
   wrong numbers, that keyword-stuff explanations, and that are schema-valid but
   policy-invalid. Confirm the rubric penalises each failure mode as intended.
6. **Independent evidence cross-check.** For a sample of tasks, verify every
   cited transaction/document against an independent query of the frozen corpus
   and check that the expected evidence set is complete and non-fabricated.
7. **Freeze and publish the oracle/expected-answer generator.** Record the
   oracle code, generator version and task-file hash before results are
   examined. The current manifests already pin some of this; an explicit
   pre-registration note would make it auditable.
8. **Future provider/model diversity only with separate approval.** Multiple
   cloud providers/models or an LLM judge would require a new, explicitly
   approved and budgeted protocol; no such comparison was run for rc.4.

Limits of these checks: they remain synthetic, small and project-authored;
they can reveal implementation/oracle disagreement but cannot establish
real-world financial accuracy, regulatory suitability, privacy in deployment or
generalisation to other users. A single oracle mismatch should be treated as a
finding to investigate, not automatically as a model failure or success.

## 4. Analytical limitations of the frozen benchmark

* **Synthetic 120-task scope.** 120 advisory tasks, two heldout synthetic
  profiles, six typed intents and ten variants per profile/intent. The corpus
  is 8,636 synthetic transactions/925 synthetic documents. There is no real
  customer data, no real bank statement variation and no production traffic.
  Results do not generalise to real users, other formats or the full space of
  financial questions.
* **Rubric and format focus.** The live runner's model-dependent component is
  proposal feasibility; the intent, numeric and evidence components come from
  the deterministic local answer. The benchmark therefore largely measures
  whether a model can emit a schema-valid, constraint-valid proposal in the
  frozen intent vocabulary. It does not measure the quality of open-ended
  analysis. `reasoning_v1` adds more task families, but its explanation
  criterion is keyword-based.
* **Task design.** The tasks are single-turn prompts generated from fixed
  templates with cycled parameters. They do not cover multi-turn clarification,
  user correction, tool use, document-layout variety, conflicting user goals
  beyond the hand-authored families or adversarial prompt injection in the
  advisory live set. The heldout profiles are synthetic and profile-disjoint,
  which limits leakage but not distribution shift.
* **Paired utility gate.** AC-09 is the ratio `D utility / A utility ≥ 0.90`
  with full A/D coverage, using the per-repeat paired bootstrap convention
  (1,000 resamples, seed `20261222`). It is a relative preservation gate for
  strict minimization against full context.
  It is not a superiority test, not a test of D or A over F, and not a test
  that an LLM adds value. A ratio above 1 can reflect A's invalid proposals.
  The gate's confidence intervals are repeat-level per the evidence; they are
  not a pooled multi-model estimate. The rc.3 aggregate records AC-09 PASS in
  all three repeats, while D and F both sit at 1.0.
* **No independent human/LLM judge.** The rubric is deterministic and
  pre-registered, but it is not externally validated. Keyword explanation
  scores can be gamed; no human or LLM judge was used, so there is no
  inter-rater reliability or semantic-quality measure. The local LLM's
  explanation may be more or less useful than the score suggests.
* **Proposal validity is the main live differentiator.** Across all three
  rc.3 repeats, A/B/C/D numeric accuracy and evidence consistency are 1.0 and
  the only utility differences are invalid proposals. Arm E repeat 1 also
  loses only on proposal validity. A result that improves only this component
  is a valid result for the rubric, but it should be described as
  format/constraint compliance, not as improved financial reasoning.
* **Privacy and utility are separate.** Leakage events, canary leak rates and
  response leakage are reported separately. In the mock run A leaks 2,820
  events and B–F leak 0. In the rc.3 live repeats A leaks in every repeat
  (2,820 / 2,824 / 3,960 events; 840 canary leaks each time). B and C record 0
  in the first two repeats but 600 and 240 PII events in the third after the
  ACCOUNT_NUMBER detector was broadened; D and F record 0 throughout. The
  aggregate README explicitly notes that this leakage difference includes the
  broadened detector and labels the changed B prompt variant; it is not a
  utility change (all arms' numeric/evidence components remain 1.0). Arm E's 64
  response-leakage events in repeat 1 are a privacy observation, not a utility
  component. A zero leakage count is not a proof against inference,
  differencing or future attacks; see [`privacy.md`](privacy.md) and
  [`risk-evaluation.md`](risk-evaluation.md).
* **Incomplete local-model evidence.** Arm E has only 1/3 complete repeats at
  rc.3 and the 7B dev pilot did not complete. The reasoning benchmark is
  21/40 (52.5%), with non-random missingness. Do not read either local-model
  number as a full-set or stable estimate. The shared CPU host increases
  latency and truncation; no GPU or larger-model result is claimed.
* **Provider/model scope.** The live cloud evidence uses one model
  (`openai/gpt-4.1-nano`), one provider (`azure`), temperature 0, seed 42 and a
  frozen JSON schema. It is not a general multi-model comparison. ZDR and
  OpenRouter account-level verification remain separate mandatory release
  gates (see the acceptance matrix and `security/` evidence); request-level
  routing flags are not a provider-level attestation.
* **Repetition and statistics.** Three repeats are better than one but are not
  a large sample; they do not establish tail behaviour or provider
  reliability. The paired bootstrap intervals are conditional on the frozen
  task sample. The mock/replay run is deterministic and has a single recorded
  run.

## 5. Reporting rules for rc.4

1. **Do not promote mock results to live.** The frozen mock A–F 1.0 results and
   the live A–D/F repeats are separate evidence sets.
2. **Do not claim positive incremental LLM value vs F from these runs.** The
   recorded values are 0 for D (tie) and ≤ 0 for A/B/C/E. The reasoning
   baseline is 1.0 by construction; local and hybrid are negative.
3. **Describe Arm E's utility gap as proposal validity.** For repeat 1,
   0.89375 = 0.75 + 0.25 × 0.575. Also report the 51/120 invalid proposals and
   the 64 response-leakage events separately.
4. **Report the ceiling and the oracle dependence.** State that F is
   deterministic, that the advisory oracle is a generator-side implementation
   (not an external ground truth) and that reasoning_v1 expected answers are
   engine-generated.
5. **No new paid cloud or multi-model claim.** rc.4 does not initiate paid
   cloud benchmarks. Reuse of rc.3 A–D/F repeats is conditional on the
   provenance/clean-checkout equivalence checks and on the mandatory release
   gates.
6. **Separate AC results from additional gates.** AC-01..AC-12 and
   RAG-HARD-01, Arm E 3-repeat+7B, OpenRouter ZDR, provenance/clean-checkout
   and network enforcement are reported separately by the
   acceptance matrix; a 12/12 AC count does not authorize v1.0.0. See
   [`release-provenance.md`](release-provenance.md) and
   [`acceptance-matrix.md`](acceptance-matrix.md).

## 6. Evidence map

* Frozen mock/replay: `benchmarks/results/20261223T103305Z/`,
  `evidence/v1.0.0-rc.3/benchmark/` (rc.3 rerun).
* Live rc.3 A–D/F repeats: `evidence/v1.0.0-rc.3/benchmark-repeats/` and
  [`benchmark_repeats.json`](../evidence/v1.0.0-rc.3/metrics/benchmark_repeats.json).
* Arm E rc.3: [`evidence/v1.0.0-rc.3/arm-e/arm_e_summary.json`](../evidence/v1.0.0-rc.3/arm-e/arm_e_summary.json)
  and [`arm-e.md`](arm-e.md).
* Reasoning rc.3: [`evidence/v1.0.0-rc.3/reasoning/`](../evidence/v1.0.0-rc.3/reasoning/README.md),
  [`reasoning_benchmark.json`](../evidence/v1.0.0-rc.3/metrics/reasoning_benchmark.json)
  and [`reasoning.md`](reasoning.md).
* Oracle and fixtures: [`pvcfo/synthetic/oracle.py`](../pvcfo/synthetic/oracle.py),
  [`tests/unit/test_synthetic_tasks.py`](../tests/unit/test_synthetic_tasks.py),
  [`datasets/synthetic/corpus_v1/manifest.json`](../datasets/synthetic/corpus_v1/manifest.json).
* Release provenance and preserved-evidence checks:
  [`docs/release-provenance.md`](release-provenance.md).
