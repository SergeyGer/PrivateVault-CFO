# PV-1203 AC-10 re-identification and disclosure-risk evidence

Generated: `2026-12-24T13:27:25+00:00`

**This is a policy heuristic, not an anonymity or differential-privacy proof.** Thresholds were selected and frozen on the DEV split before the held-out run; the held-out fixtures were not used for tuning.

## Frozen thresholds

- Version: `pv-risk-v1`
- Config SHA-256: `ce397c059fa4f7e04273512a26c6d0245672d19ffb709105d5b64a28047e430c`
- Frozen at: `2026-12-24T12:46:10+00:00`
- DEV split SHA-256: `a07089b7e597f078a1c409467edced79383badde8c367bd5c08817cb6e55cd8b`
- Held-out split SHA-256: `9ad39fd7a2b1a6175238fbee85b8b5be8bb801d5e531abc2ac70834b805c177e`
- DEV calibration: 256 threshold combinations evaluated; 64 feasible; selected `{'max_error_pp': 2.0, 'max_width_ratio': 0.25, 'min_reduction_ratio': 0.1, 'score_threshold': 2.0}`

## Held-out high-risk suite

- High-risk combinations: **16/16 denied** (denial rate 1.0)
- Ordinary requests allowed: **17**, false denials: **0**
- Policy relaxed: `False`; audit chain valid: `True`
- `disclosure_differencing`: 4/4 denied (1.0)
- `known_anchor_reconstruction`: 4/4 denied (1.0)
- `linkability_fingerprint`: 4/4 denied (1.0)
- `narrow_band_anchor_combo`: 4/4 denied (1.0)

## Known-anchor reconstruction

- Approved-disclosure nonzero-width mean error: **3.0087 pp**, worst: **10.0 pp**
- ST-11 attacker baseline mean error: 3.7589 pp (n=114)
- Full per-request/per-field/per-band/per-profile observations are in `known_anchor.json`.

## Differencing and repeated disclosures

- Four held-out differencing pairs were denied with `RISK_DISCLOSURE_DIFFERENCING`; each pair narrowed the derived expenses interval below the frozen width/reduction thresholds.
- Repeated identical DTOs were allowed and reused the same disclosure record (see `differencing.json`).

## Linkability / financial fingerprint

- Metric: `top1_profile_identification_accuracy_after_gate` = **0.333333** (all-target after-gate set)
- All-target single-request baseline top-1: 0.434783; before-gate top-1: 0.521739
- Common-target comparison (n=15): baseline top-1 0.333333, before-gate top-1 0.466667, after-gate top-1 0.333333
- The fingerprint gate denied 4/4 labeled linkability combinations and reduced the mean observed pre-gate field-pair count from 6.35 to 3.04. No unlinkability claim is made.

## Disclosure budget

- Concurrency: 10 requests, 5 allowed, 5 denied, overspend **0** (real SQLite DB; atomic reservation).
- Restart: budget/disclosure records preserved = **True**; identical DTO reused its record; the distinct limit remained enforced.

## Mock benchmark regression

- Arm D utility before: 1.0; after: 1.0; no degradation: True

## Reproduction

```bash
.venv/bin/python -m pytest tests/unit/test_privacy_risk_gate.py tests/integration/test_disclosure_budget_runtime.py -q
.venv/bin/python scripts/run_reidentification_eval.py fixtures
.venv/bin/python scripts/run_reidentification_eval.py calibrate
.venv/bin/python scripts/run_disclosure_budget_eval.py all
.venv/bin/python scripts/run_reidentification_eval.py heldout
.venv/bin/python scripts/run_reidentification_eval.py finalize
.venv/bin/python scripts/run_benchmark.py --no-retrieval
```

## Limitations

- Policy heuristic only: thresholds are calibrated on synthetic DEV fixtures; this is not an anonymity proof or a differential-privacy guarantee.
- Attacker model assumes known anchors and observed synthetic disclosures; unknown inference attacks, provider metadata, host compromise and authorized insider misuse remain residual risks.
- The full known-anchor assessment relies on the signed compiler risk context. Direct gateway callers that bypass the compiler still receive structural narrow-band, linkability and disclosure-history checks, but not the true-value reconstruction assessment.
- The frozen policy has one purpose (financial_advisory); risk history is workspace-scoped (and profile_key-filtered when supplied) across requests. Overlapping-purpose coverage would require another reviewed policy purpose.
- The held-out suite is synthetic (N=16 high-risk combinations in 4 classes plus 17 ordinary requests) and is not a completeness claim for all possible attacks.
- These AC-10 results use the deterministic mock provider and are independent of the Arm E local-LLM performance gate.
