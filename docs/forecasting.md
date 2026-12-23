# Forecast accuracy reporting (PV-1106)

This document defines the forecast metrics and the by-dimension report produced
by `pvcfo/benchmark/forecast.py` and `scripts/report_forecast.py`. The frozen
evaluation data is `datasets/synthetic/corpus_v1/forecast_holdouts.json`
(profiles `P09` and `P10`, test split, historical months through `2026-11`).

## Metric definitions and units

| Metric | Definition | Unit |
| --- | --- | --- |
| `mae_minor` | Mean absolute error of monthly net cash flow (`income - expenses`) across rolling-origin forecasts. | **Base-currency minor units**, i.e. EUR cents for corpus_v1. |
| `wape` | Sum of absolute net-flow errors divided by the sum of absolute actual net flows. Unitless; a value of `0.32` means 32% of actual net-flow volume. | Ratio |
| `coverage` | Fraction of rolling-origin actual net flows that fall inside the nominal 80% interval. | Ratio (0–1) |
| `n_origins` / `n_errors` | Number of forecast origins and individual month errors aggregated. | Count |

`mae_unit` in the report is `base_currency_minor_units`, and
`mae_unit_description` states the actual base currency (EUR in corpus_v1). All
`*_minor` values are integer minor units; no major-unit conversion is implied.
WAPE is scale-free and is not in cents.

## Coverage definition (important)

`nominal_coverage` is **0.80**. The interval is a **heuristic trailing-error
interval**, not a calibrated probabilistic guarantee:

- `rolling_origin_evaluate` computes the 80th percentile of absolute
  out-of-sample net-flow residuals from its rolling-origin errors and uses it
  as a symmetric half-width around each point forecast.
- `forecast_cashflow` additionally reports signed residual 10th/90th
  percentile intervals on its monthly rows; the benchmark `coverage` metric is
  the rolling-origin symmetric-interval result.
- Coverage is empirical coverage on the same rolling-origin errors used to
  estimate the residual scale. It is a diagnostic, not a formal conformal or
  probabilistic calibration. Report empirical coverage next to the 80% nominal
  level and do not interpret 80% as a guarantee.
- `coverage_definition` and `coverage_is_calibrated: false` are included in the
  JSON report so downstream readers do not have to infer this.

## Dimensions covered

The report keeps all previous aggregate keys (`status`, `baseline.overall`,
`baseline.profiles`, `ets`, `baseline_vs_ets`, `failures`) and adds:

- `by_currency`: `EUR` only. The frozen holdout series are **base-currency
  aggregates** by construction; they contain no per-transaction original
  currency or non-EUR target series. Currency coverage is therefore marked
  `PARTIAL` and non-EUR/statistical original-currency accuracy is `NOT_RUN`, not
  fabricated.
- `by_horizon`: horizons `1`, `3`, `6`, `12` months. Horizon `3` is the frozen
  holdout horizon (`holdout_horizon_months=3`). Horizons 1/6/12 are
  supplementary rolling-origin diagnostics on the same frozen monthly series;
  they are labelled `is_frozen_holdout_horizon: false` and are not extra
  holdout targets.
- `by_profile`: `P09` and `P10`, including split, baseline and ETS (when
  statsmodels is available).
- `by_scenario`: separates two different notions:
  - `statistical_forecast_accuracy`: `NOT_RUN` for `BASE` and `STRESS`, because
    the frozen holdouts have no scenario label. No scenario-specific
    probabilistic accuracy is claimed.
  - `deterministic_scenario_oracle`: exact-equality checks of the deterministic
    scenario engine against the published golden oracle
    (`BASE` end cash and `STRESS` month 3/6/12 cash and no-negative-cash).
    This is deterministic calculation exactness in base-currency minor units,
    not a statistical forecast metric.
- `dimension_coverage`: machine-readable notes on what each dimension covers.

The model remains the baseline deployed model (seasonal-naive with at least 12
active months, otherwise trailing 3-month median). ETS comparison is unchanged.

## Current rc.2 baseline results (EUR cents)

From `evidence/v1.0.0-rc.2/metrics/forecast_by_dimension.json`:

- Overall baseline (P09+P10, horizon 3): MAE **70,984 EUR cents**, WAPE
  **0.317692**, empirical coverage **0.801076** at nominal 0.80, 62 origins,
  186 errors.
- By profile: P09 MAE 67,263; P10 MAE 74,704.
- By horizon (supplementary for 1/6/12): MAE/coverage — 1 month: 69,740 /
  0.787879; 3 months: 70,984 / 0.801076; 6 months: 70,911 / 0.797619; 12
  months: 71,975 / 0.799242.
- By scenario: deterministic oracle 5/5 checks passed (BASE 1/1, STRESS 4/4);
  statistical by-scenario accuracy `NOT_RUN` (no scenario labels).

## Reproduce

```bash
.venv/bin/python -m pytest tests/benchmark/test_forecast_reporting.py tests/unit/test_forecast.py -q
.venv/bin/python scripts/report_forecast.py \
  --output evidence/v1.0.0-rc.2/metrics/forecast_by_dimension.json
```

The script preserves existing aggregate keys and adds `by_currency`,
`by_horizon`, `by_profile`, `by_scenario`, `mae_unit`, `nominal_coverage`,
`coverage_definition`, `coverage_is_calibrated` and `dimension_coverage`.
`pvcfo/benchmark/harness.py` calls `evaluate_forecast`, so the same fields are
available under `metrics.forecast` when the Lead reruns the full benchmark.

## Suggested merge note for `docs/benchmark.md` §5

> The forecast report now includes breakdowns by currency (EUR base-currency
> aggregate only; no per-currency holdouts), horizon (1/3/6/12 rolling-origin
> diagnostics; only 3 is the frozen holdout horizon), profile (P09/P10) and
> scenario. Statistical by-scenario accuracy is `NOT_RUN` because holdouts have
> no scenario labels; deterministic scenario oracle exactness is reported
> separately (`BASE`/`STRESS`, 5/5 golden checks). MAE is in base-currency
> minor units (EUR cents), WAPE is unitless, and coverage is empirical coverage
> against a nominal 80% heuristic trailing-error interval (not a calibrated
> probabilistic guarantee). Existing aggregate baseline/ETS keys are unchanged.
