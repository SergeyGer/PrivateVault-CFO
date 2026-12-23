"""Forecast evaluation on the frozen chronological holdouts (AC-07)."""

from __future__ import annotations

import importlib.util
from typing import Any

from pvcfo.config import Settings
from pvcfo.engine.forecast import INTERVAL_LEVEL, rolling_origin_evaluate
from pvcfo.engine.oracle import GOLDEN_BASELINE, golden_scenarios, verify_golden_scenarios
from pvcfo.engine.scenarios import BaselineInputs, run_scenario_set

TEST_PROFILES = ("P09", "P10")
REPORT_HORIZONS = (1, 3, 6, 12)
MAE_UNIT = "base_currency_minor_units"
COVERAGE_DEFINITION = (
    "Heuristic 80% empirical residual interval: each rolling-origin point forecast is bracketed by "
    "symmetric +/- the 80th percentile of absolute net-flow residuals from the rolling-origin errors. "
    "It is a trailing-error heuristic, not a calibrated probabilistic guarantee; empirical coverage "
    "is reported against the 80% nominal level."
)


def statsmodels_version() -> str | None:
    if importlib.util.find_spec("statsmodels") is None:
        return None
    try:
        module = importlib.import_module("statsmodels")
        return str(getattr(module, "__version__", "unknown"))
    except Exception:  # noqa: BLE001
        return None


def _monthly(profile_payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in profile_payload.get("monthly") or []:
        rows.append(
            {
                "month": item.get("month"),
                "income_minor": int(item.get("income_base_minor", 0)),
                "expenses_minor": int(item.get("expenses_base_minor", 0)),
            }
        )
    return rows


def _scenario_oracle(settings: Settings) -> dict[str, Any]:
    """Report deterministic scenario oracle exactness separately from statistics."""
    baseline = BaselineInputs(
        initial_cash_minor=int(GOLDEN_BASELINE["initial_cash_minor"]),
        monthly_income_minor=int(GOLDEN_BASELINE["monthly_income_minor"]),
        monthly_expenses_minor=int(GOLDEN_BASELINE["monthly_expenses_minor"]),
    )
    result = run_scenario_set(
        baseline,
        int(GOLDEN_BASELINE["horizon_months"]),
        golden_scenarios(),
        as_of=settings.as_of,
    )
    verified = verify_golden_scenarios(result)
    scenarios: dict[str, dict[str, Any]] = {}
    for scenario_id in ("BASE", "STRESS"):
        checks = [
            check
            for check in verified["checks"]
            if str(check.get("name", "")).startswith(f"{scenario_id} ")
        ]
        passed = sum(1 for check in checks if check.get("passed"))
        scenarios[scenario_id] = {
            "statistical_forecast_accuracy": {
                "status": "NOT_RUN",
                "reason": "frozen_forecast_holdouts_have_no_scenario_labels",
            },
            "deterministic_scenario_oracle": {
                "status": "RAN",
                "metric": "exact_equality",
                "unit": "base_currency_minor_units",
                "checks_passed": passed,
                "checks_total": len(checks),
                "passed": bool(checks) and passed == len(checks),
                "checks": checks,
            },
        }
    return {
        "status": "RAN",
        "definition": (
            "Deterministic scenario oracle exactness: exact equality of published golden scenario "
            "metrics with the local scenario engine, not a statistical forecast-accuracy metric. "
            "Statistical forecast holdouts contain no scenario labels."
        ),
        "scenarios": scenarios,
        "checks_passed": sum(
            item["deterministic_scenario_oracle"]["checks_passed"] for item in scenarios.values()
        ),
        "checks_total": sum(
            item["deterministic_scenario_oracle"]["checks_total"] for item in scenarios.values()
        ),
        "all_passed": all(
            item["deterministic_scenario_oracle"]["passed"] for item in scenarios.values()
        ),
    }


def _horizon_breakdown(
    settings: Settings,
    profiles_payload: dict[str, Any],
    profile_ids: tuple[str, ...],
    official_horizon: int,
    baseline_profiles: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    breakdown: dict[str, Any] = {}
    for horizon in REPORT_HORIZONS:
        horizon_profiles: dict[str, dict[str, Any]] = {}
        for profile_id in profile_ids:
            payload = profiles_payload.get(profile_id)
            if not payload:
                continue
            if horizon == official_horizon and profile_id in baseline_profiles:
                horizon_profiles[profile_id] = baseline_profiles[profile_id]
                continue
            try:
                result = rolling_origin_evaluate(
                    _monthly(payload), horizon=horizon, model="baseline", settings=settings
                )
            except Exception as exc:  # noqa: BLE001
                horizon_profiles[profile_id] = {
                    "error": f"{type(exc).__name__}: {exc}",
                    "n_origins": 0,
                    "n_errors": 0,
                }
                continue
            if int(result.get("n_origins", 0)) == 0:
                continue
            horizon_profiles[profile_id] = {
                "mae_minor": int(result["mae_minor"]),
                "wape": float(result["wape"]),
                "coverage": float(result["coverage"]),
                "n_origins": int(result["n_origins"]),
                "n_errors": int(result["n_errors"]),
            }
        viable = {
            key: value
            for key, value in horizon_profiles.items()
            if "mae_minor" in value and int(value.get("n_errors", 0)) > 0
        }
        breakdown[str(horizon)] = {
            "horizon_months": horizon,
            "status": "RAN" if viable else "NOT_RUN",
            "is_frozen_holdout_horizon": horizon == official_horizon,
            "baseline": _aggregate(viable, horizon) if viable else None,
            "profiles": horizon_profiles,
            "note": (
                "Frozen holdout horizon."
                if horizon == official_horizon
                else "Supplementary rolling-origin diagnostic on the same frozen monthly series."
            ),
        }
    return breakdown


def _aggregate(profiles: dict[str, dict[str, Any]], horizon: int) -> dict[str, Any]:
    if not profiles:
        return {"mae_minor": None, "wape": None, "coverage": None, "n_origins": 0, "n_errors": 0}
    values = list(profiles.values())
    return {
        "mae_minor": round(sum(item["mae_minor"] for item in values) / len(values)),
        "wape": round(sum(item["wape"] for item in values) / len(values), 6),
        "coverage": round(sum(item["coverage"] for item in values) / len(values), 6),
        "n_origins": sum(int(item["n_origins"]) for item in values),
        "n_errors": sum(int(item["n_errors"]) for item in values),
        "horizon": horizon,
        "profiles": len(values),
    }


def evaluate_forecast(
    settings: Settings,
    holdouts: dict[str, Any],
    *,
    profile_ids: tuple[str, ...] = TEST_PROFILES,
    horizon: int | None = None,
) -> dict[str, Any]:
    horizon_value = int(horizon or holdouts.get("holdout_horizon_months", 3))
    profiles_payload = holdouts.get("profiles") or {}
    baseline_profiles: dict[str, dict[str, Any]] = {}
    frozen_origins: dict[str, list[dict[str, Any]]] = {}
    failures: list[dict[str, Any]] = []
    for profile_id in profile_ids:
        payload = profiles_payload.get(profile_id)
        if not payload:
            failures.append({"profile_id": profile_id, "error": "missing_profile"})
            continue
        monthly = _monthly(payload)
        frozen_origins[profile_id] = list(payload.get("holdout_origins") or [])
        try:
            result = rolling_origin_evaluate(
                monthly, horizon=horizon_value, model="baseline", settings=settings
            )
            baseline_profiles[profile_id] = {
                "mae_minor": int(result["mae_minor"]),
                "wape": float(result["wape"]),
                "coverage": float(result["coverage"]),
                "n_origins": int(result["n_origins"]),
                "n_errors": int(result["n_errors"]),
                "mae_income_minor": int(result.get("mae_income_minor", 0)),
                "mae_expenses_minor": int(result.get("mae_expenses_minor", 0)),
                "warnings": list(result.get("warnings") or []),
                "interval_level": result.get("interval_level"),
            }
        except Exception as exc:  # noqa: BLE001
            failures.append(
                {"profile_id": profile_id, "error": f"{type(exc).__name__}: {exc}"}
            )
    ets_status = "NOT_RUN"
    ets_reason = "statsmodels_is_not_installed"
    ets_version = statsmodels_version()
    ets_profiles: dict[str, dict[str, Any]] = {}
    if ets_version is not None:
        ets_status = "RAN"
        ets_reason = None
        for profile_id in profile_ids:
            payload = profiles_payload.get(profile_id)
            if not payload:
                continue
            try:
                result = rolling_origin_evaluate(
                    _monthly(payload), horizon=horizon_value, model="ets", settings=settings
                )
                ets_profiles[profile_id] = {
                    "mae_minor": int(result["mae_minor"]),
                    "wape": float(result["wape"]),
                    "coverage": float(result["coverage"]),
                    "n_origins": int(result["n_origins"]),
                    "n_errors": int(result["n_errors"]),
                    "warnings": list(result.get("warnings") or []),
                }
            except Exception as exc:  # noqa: BLE001
                failures.append(
                    {"profile_id": profile_id, "model": "ets", "error": f"{type(exc).__name__}: {exc}"}
                )
    compare = None
    if ets_profiles:
        baseline_mae = _aggregate(baseline_profiles, horizon_value)["mae_minor"]
        ets_mae = _aggregate(ets_profiles, horizon_value)["mae_minor"]
        if baseline_mae is not None and ets_mae is not None:
            compare = {
                "baseline_mae_minor": baseline_mae,
                "ets_mae_minor": ets_mae,
                "ets_mae_improves_on_baseline": ets_mae < baseline_mae,
                "deploy_decision": "ets" if ets_mae < baseline_mae else "baseline",
            }

    base_currency = str(holdouts.get("base_currency") or settings.base_currency)
    overall_baseline = _aggregate(baseline_profiles, horizon_value)
    by_profile = {
        profile_id: {
            "profile_id": profile_id,
            "split": (profiles_payload.get(profile_id) or {}).get("split"),
            "baseline": baseline_profiles.get(profile_id),
            "ets": ets_profiles.get(profile_id),
        }
        for profile_id in profile_ids
    }
    by_currency: dict[str, Any] = {}
    if base_currency:
        by_currency[base_currency] = {
            "currency": base_currency,
            "status": "RAN" if baseline_profiles else "NOT_RUN",
            "scope": "base_currency_aggregate",
            "unit": MAE_UNIT,
            "baseline": overall_baseline if baseline_profiles else None,
            "ets": _aggregate(ets_profiles, horizon_value) if ets_profiles else None,
            "profiles": list(baseline_profiles.keys()),
            "coverage_note": (
                "Frozen forecast holdouts are base-currency aggregates only. Per-transaction original "
                "currency and non-base-currency forecast targets are not present, so non-EUR/currency-level "
                "statistical accuracy is NOT_RUN (not fabricated)."
            ),
        }
    by_horizon = _horizon_breakdown(
        settings,
        profiles_payload,
        profile_ids,
        horizon_value,
        baseline_profiles,
    )
    by_scenario = _scenario_oracle(settings)
    return {
        "status": "RAN" if baseline_profiles else "NOT_RUN",
        "model": "baseline",
        "model_description": "seasonal-naive (>=12 active months) else trailing 3-month median",
        "holdout_horizon_months": horizon_value,
        "definition": holdouts.get("definition"),
        "history_end": holdouts.get("history_end"),
        "as_of": holdouts.get("as_of"),
        "test_profiles": list(profile_ids),
        "frozen_origins": frozen_origins,
        "base_currency": base_currency,
        "mae_unit": MAE_UNIT,
        "mae_unit_description": (
            "All MAE values are integer minor units of the base currency "
            f"({base_currency} cents in this holdout). WAPE is a unitless ratio."
        ),
        "nominal_coverage": INTERVAL_LEVEL,
        "coverage_definition": COVERAGE_DEFINITION,
        "coverage_is_calibrated": False,
        "by_currency": by_currency,
        "by_horizon": by_horizon,
        "by_profile": by_profile,
        "by_scenario": by_scenario,
        "dimension_coverage": {
            "currency": {
                "covered": [base_currency] if base_currency else [],
                "status": "PARTIAL" if base_currency else "NOT_RUN",
                "note": "Holdout targets are base-currency aggregates only; no per-currency series exist.",
            },
            "horizon": {
                "covered": [str(h) for h in REPORT_HORIZONS],
                "official_holdout_horizon": horizon_value,
                "status": "RAN",
                "note": "Horizons 1/3/6/12 are rolling-origin diagnostics on the same frozen series.",
            },
            "profile": {
                "covered": list(profile_ids),
                "status": "RAN",
            },
            "scenario": {
                "statistical_accuracy": "NOT_RUN",
                "statistical_reason": "forecast_holdouts_have_no_scenario_labels",
                "deterministic_scenario_oracle": ["BASE", "STRESS"],
                "status": "RAN",
                "note": "Statistical accuracy and deterministic scenario oracle exactness are distinct.",
            },
        },
        "baseline": {
            "overall": overall_baseline,
            "profiles": baseline_profiles,
        },
        "ets": {
            "status": ets_status,
            "reason": ets_reason,
            "statsmodels_version": ets_version,
            "overall": _aggregate(ets_profiles, horizon_value) if ets_profiles else None,
            "profiles": ets_profiles,
        },
        "baseline_vs_ets": compare,
        "failures": failures,
        "notes": [
            "rolling_origin_evaluate evaluates every origin with at least 3 training months; "
            "the frozen origin list is reported for traceability.",
            "Aggregate MAE/WAPE/coverage are macro-averages over the test profiles.",
            "Baseline is deployed unless ETS is both available and lower-MAE on these held-out profiles.",
            "All MAE values are in base-currency minor units (EUR cents for corpus_v1); WAPE is unitless.",
            "Nominal coverage is 80% and the interval is a heuristic trailing-error interval, not a calibrated probabilistic guarantee.",
            "By-scenario statistical accuracy is not available because holdouts have no scenario labels; "
            "the deterministic scenario oracle exactness is reported separately.",
        ],
    }
