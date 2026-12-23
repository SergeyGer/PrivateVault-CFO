"""Forecast reporting dimensions, units, coverage and scenario oracle (PV-1106)."""

from __future__ import annotations

import json

import pytest

import pvcfo.benchmark.forecast as forecast_benchmark

pytestmark = pytest.mark.benchmark


def _holdouts(settings) -> dict:
    path = settings.synthetic_path / "forecast_holdouts.json"
    return json.loads(path.read_text("utf-8"))


def test_forecast_breakdowns_preserve_aggregates_and_units(settings, monkeypatch):
    # Keep the test fast and deterministic: ETS is covered by existing tests.
    monkeypatch.setattr(forecast_benchmark, "statsmodels_version", lambda: None)
    report = forecast_benchmark.evaluate_forecast(settings, _holdouts(settings))

    # Existing aggregate keys remain intact.
    assert report["status"] == "RAN"
    assert set(report["baseline"]["overall"]) >= {
        "mae_minor",
        "wape",
        "coverage",
        "n_origins",
        "n_errors",
    }
    assert report["baseline"]["profiles"].keys() == {"P09", "P10"}
    assert report["ets"]["status"] == "NOT_RUN"
    assert report["baseline_vs_ets"] is None

    assert report["base_currency"] == "EUR"
    assert report["mae_unit"] == "base_currency_minor_units"
    assert "EUR cents" in report["mae_unit_description"]
    assert report["nominal_coverage"] == 0.8
    assert report["coverage_is_calibrated"] is False
    assert "not a calibrated probabilistic guarantee" in report["coverage_definition"]
    assert "80th percentile" in report["coverage_definition"]

    assert set(report["by_currency"]) == {"EUR"}
    eur = report["by_currency"]["EUR"]
    assert eur["scope"] == "base_currency_aggregate"
    assert eur["unit"] == "base_currency_minor_units"
    assert eur["baseline"]["mae_minor"] == report["baseline"]["overall"]["mae_minor"]
    assert report["dimension_coverage"]["currency"]["status"] == "PARTIAL"

    assert set(report["by_horizon"]) == {"1", "3", "6", "12"}
    for key, entry in report["by_horizon"].items():
        assert entry["status"] == "RAN", key
        assert entry["horizon_months"] == int(key)
        assert entry["baseline"]["mae_minor"] >= 0
        assert isinstance(entry["baseline"]["mae_minor"], int)
        assert 0.0 <= entry["baseline"]["coverage"] <= 1.0
        assert entry["profiles"].keys() <= {"P09", "P10"}
    assert report["by_horizon"]["3"]["is_frozen_holdout_horizon"] is True
    assert report["by_horizon"]["1"]["is_frozen_holdout_horizon"] is False
    assert (
        report["by_horizon"]["3"]["baseline"]["mae_minor"]
        == report["baseline"]["overall"]["mae_minor"]
    )

    assert set(report["by_profile"]) == {"P09", "P10"}
    for profile_id, entry in report["by_profile"].items():
        assert entry["profile_id"] == profile_id
        assert entry["split"] == "test"
        assert entry["baseline"]["mae_minor"] == report["baseline"]["profiles"][profile_id]["mae_minor"]
        assert isinstance(entry["baseline"]["mae_minor"], int)


def test_forecast_scenario_oracle_is_separate_from_statistical_accuracy(settings, monkeypatch):
    monkeypatch.setattr(forecast_benchmark, "statsmodels_version", lambda: None)
    report = forecast_benchmark.evaluate_forecast(settings, _holdouts(settings))
    scenario = report["by_scenario"]
    assert scenario["status"] == "RAN"
    assert scenario["all_passed"] is True
    assert scenario["checks_total"] == scenario["checks_passed"] == 5
    assert set(scenario["scenarios"]) == {"BASE", "STRESS"}
    base = scenario["scenarios"]["BASE"]
    stress = scenario["scenarios"]["STRESS"]
    assert base["statistical_forecast_accuracy"]["status"] == "NOT_RUN"
    assert stress["statistical_forecast_accuracy"]["status"] == "NOT_RUN"
    assert base["deterministic_scenario_oracle"]["unit"] == "base_currency_minor_units"
    assert base["deterministic_scenario_oracle"]["metric"] == "exact_equality"
    assert base["deterministic_scenario_oracle"]["passed"] is True
    assert base["deterministic_scenario_oracle"]["checks_total"] == 1
    assert stress["deterministic_scenario_oracle"]["passed"] is True
    assert stress["deterministic_scenario_oracle"]["checks_total"] == 4
    assert report["dimension_coverage"]["scenario"]["statistical_accuracy"] == "NOT_RUN"
    assert report["dimension_coverage"]["scenario"]["deterministic_scenario_oracle"] == [
        "BASE",
        "STRESS",
    ]
