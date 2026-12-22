"""Forecast evaluation on the frozen chronological holdouts (AC-07)."""

from __future__ import annotations

import importlib.util
from typing import Any

from pvcfo.config import Settings
from pvcfo.engine.forecast import rolling_origin_evaluate

TEST_PROFILES = ("P09", "P10")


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
        "baseline": {
            "overall": _aggregate(baseline_profiles, horizon_value),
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
        ],
    }
