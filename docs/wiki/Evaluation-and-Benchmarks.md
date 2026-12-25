# Evaluation & Benchmarks

The project treats evidence as part of the product: deterministic measurements,
frozen held-out sets, negative controls and explicit limitations. This page
summarises the **confirmed v1.0.0 baseline**; detailed methodology and
historical runs remain in
[Benchmarks](Benchmarks), the repository docs and `evidence/`.

**Labeling:** results below are **deterministic/local** unless marked
**mock/replay** or **historical live**. No new paid inference was made for
v1.0.0; the live-path evidence is historical rc.2/rc.3. No claim of independent
audit or certification is made.

## Headline results

| Area | Result | Kind |
| --- | --- | --- |
| **RAG-HARD-01** retrieval/citation gate | Frozen 235 queries (177 answerable, 58 unanswerable) + 58 expanded unanswerables: Tx R@10 **1.000000**, Doc R@10 **0.994350**, Tx precision **0.988701**, Doc precision **0.985876**, unanswerable detection **1.000000**, false abstention **0**, **false citations 0 on the unanswerable sets**, cross-profile **0**, oracle **1.000000**. Limits: authoring bias, 3 answerable `FX Transfer` queries with extra citations (per-query precision 0.333), 1 document miss (`rh-P09-0027`). | Deterministic local RAG; no cloud calls |
| **Arm E local LLM** | 3/3 repeats; 120/120 E + 120/120 F each; combined utility **0.867361** (95% CI 0.854167–0.879861); validity **0.469444**; **191/360** invalid proposals rejected, **0 accepted**; p50/p95 **50.99/109.38 s**, **2.4332 tok/s**; 7B post-selection pilot: 12 attempted, 9 complete, 3 parse errors, 0 timeouts; selected model 3B. | Local CPU inference; mock/replay benchmark |
| **Security controls** | ST-01–ST-16 **16/16**; active egress **107/107**; redirect lab **16/16**; isolated netns **8/8**; secret scan **190 findings / 0 real or suspected**. Final CodeQL: **8 open**, all synthetic/test or rc.3 historical, none on release runtime code. | Local evidence |
| **Synthetic-data leakage** | Mock/replay arm A: **840** canary events, **2,520** PII events; arms B–F **0**; Arm E outbound leakage **0**, response leakage **192** (rejected/still locally validated). | Mock/replay; not live |
| **Acceptance/gates/provenance** | **12/12 AC PASS**, **5/5 mandatory gates PASS**, `v1_0_0_authorized=true`; fresh provenance PASS on `a7d2327` (clean-checkout 9/9, 0 skipped, 0 blockers); 7/7 CI checks. | Release evidence |
| **Live inference cost** | Historical rc.2/rc.3 documented live ledgers **USD 4.15282928** (+ USD 0.00010300 probe); observed key/account usage **USD 4.16545738**; residual **USD 0.01252510** accepted as documented unresolved. No new v1.0.0 live calls. | Historical live |
| **OpenRouter key-scoped ZDR** | 18/18 checks: 6 API/gateway-verified + 12 owner-attested; key-scoped; no Management Key; no account-wide claim. | API/gateway + owner-attested |

## Interpretation

* **Privacy controls measurably bind on the mock/replay baseline**, while only
  synthetic corpora are used. Arm A's canary/PII events are deliberate negative
  controls; B–F behave correctly; mock/replay is not presented as a live-provider
  result.
* **Local small models are useful but limited:** 0.469444 validity and 191/360
  rejected proposals show why deterministic validation and recalculated numbers
  are mandatory; a 7B pilot on a shared CPU-only host produced three parse errors
  and is a post-selection reference, not the selected model.
* **RAG-HARD is a citation-support/abstention gate**, not a prose answer
  generator; its frozen set has documented authoring bias and a small number of
  known misses. The `false citations = 0` result covers unanswerable queries;
  three answerable `FX Transfer` queries returned extra citations (per-query
  precision 0.333) and one document miss remains, separately from the
  unanswerable false-citation measure. It is deterministic and does not depend
  on cloud inference.
* **Security results are local controls**, not a third-party audit; the host
  firewall template is not applied; pre-existing UFW allows only SSH; app/demo/
  LLM/UI ports are loopback.
* **Live spend is historical** and the residual is owner-accepted as documented
  unresolved; no new paid calls were made for v1.0.0.

## Detailed evidence

* [RAG-HARD-01 report](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/rag-hard-gate.md)
  · `evidence/v1.0.0-rc.4/rag-hard/`
* [Arm E](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/arm-e.md)
  · `evidence/v1.0.0-rc.4/arm-e/`
* [Security testing](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-testing.md)
  · [risk evaluation](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/risk-evaluation.md)
  · `evidence/v1.0.0-rc.4/security/`, `evidence/v1.0.0-rc.3/risk/`
* [Acceptance matrix](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
  · [provenance](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/evidence/v1.0.0/provenance/release_provenance.json)
* [Known limitations](Limitations) · [Security triage](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/security-triage-v1.0.0.md)
