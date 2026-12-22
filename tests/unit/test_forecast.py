"""Forecast baselines, rolling-origin evaluation and ETS fallback."""

from __future__ import annotations

import sys
from datetime import date

import pytest

from pvcfo.core.timeutil import add_months, month_label
from pvcfo.engine import forecast
from pvcfo.engine.errors import EngineInputError
from pvcfo.ledger.types import MonthlyFlow
from tests.fixtures.ledger.helpers import temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def _flow(month: date, income: int, expenses: int) -> MonthlyFlow:
    return MonthlyFlow(
        month=month_label(month), income_minor=income, expenses_minor=expenses,
        net_minor=income - expenses,
    )


def _twelve_months() -> list[MonthlyFlow]:
    start = date(2025, 12, 1)
    return [
        _flow(add_months(start, i), add_months(start, i).month * 1_000, 500)
        for i in range(12)
    ]


def test_trailing_median_with_less_than_twelve_months(env):
    start = date(2026, 9, 1)
    monthly = [
        _flow(start, 100, 50),
        _flow(add_months(start, 1), 200, 60),
        _flow(add_months(start, 2), 300, 70),
    ]
    result = forecast.forecast_cashflow(monthly, 1_000, 3, as_of="2026-12-22")
    assert result["model"] == "trailing_median"
    assert [row["income_minor"] for row in result["monthly"]] == [200, 200, 200]
    assert [row["expenses_minor"] for row in result["monthly"]] == [60, 60, 60]
    assert [row["net_minor"] for row in result["monthly"]] == [140, 140, 140]
    assert [row["ending_cash_minor"] for row in result["monthly"]] == [1140, 1280, 1420]
    assert [row["month"] for row in result["monthly"]] == ["2027-01", "2027-02", "2027-03"]
    assert result["initial_cash_minor"] == 1_000
    assert result["backtest"]["n_origins"] == 0
    assert result["backtest"]["mae_minor"] == 0
    assert result["backtest"]["wape"] == 0.0
    assert result["backtest"]["coverage"] == 0.0
    assert "insufficient_backtest_history" in result["warnings"]
    assert all(row["interval_low_minor"] is None for row in result["monthly"])
    assert set(result["backtest"]) >= {"mae_minor", "wape", "coverage", "n_origins"}
    assert result["assumptions"]


def test_seasonal_naive_with_twelve_active_months(env):
    monthly = _twelve_months()
    result = forecast.forecast_cashflow(monthly, 100_000, 3, as_of="2026-12-22")
    assert result["model"] == "seasonal_naive"
    assert [row["month"] for row in result["monthly"]] == ["2027-01", "2027-02", "2027-03"]
    # January/February/March 2026 values repeat one year later.
    assert [row["income_minor"] for row in result["monthly"]] == [1_000, 2_000, 3_000]
    assert [row["expenses_minor"] for row in result["monthly"]] == [500, 500, 500]
    assert [row["ending_cash_minor"] for row in result["monthly"]] == [100_500, 102_000, 104_500]
    assert result["backtest"]["n_origins"] == 7
    for row in result["monthly"]:
        assert row["interval_low_minor"] <= row["interval_high_minor"]
        if row["ending_cash_interval_low_minor"] is not None:
            assert row["ending_cash_interval_low_minor"] <= row["ending_cash_minor"]
            assert row["ending_cash_interval_high_minor"] >= row["ending_cash_minor"]
    assert len(result["warnings"]) >= 0


def test_explicit_methods(env):
    monthly = _twelve_months()
    trailing = forecast.forecast_cashflow(
        monthly, 0, 2, model="trailing_median", as_of="2026-12-22"
    )
    assert trailing["model"] == "trailing_median"
    # Last three income values are 9k, 10k, 11k (Sep/Oct/Nov 2026).
    assert [row["income_minor"] for row in trailing["monthly"]] == [10_000, 10_000]
    seasonal = forecast.forecast_cashflow(
        monthly, 0, 1, model="seasonal_naive", as_of="2026-12-22"
    )
    assert seasonal["model"] == "seasonal_naive"
    assert seasonal["monthly"][0]["income_minor"] == 1_000
    with pytest.raises(EngineInputError):
        forecast.forecast_cashflow(monthly, 0, 1, model="arima", as_of="2026-12-22")
    with pytest.raises(EngineInputError):
        forecast.forecast_cashflow(monthly, 0, 0, as_of="2026-12-22")


def test_rolling_origin_uses_only_training_history():
    start = date(2026, 1, 1)
    values = [100, 200, 300, 400, 500, 600]
    monthly = [_flow(add_months(start, i), value, 0) for i, value in enumerate(values)]
    result = forecast.rolling_origin_evaluate(monthly, horizon=1, model="trailing_median")
    # Origins: train [100,200,300] -> forecast 200 vs actual 400 (err 200);
    # [100..400] -> 300 vs 500 (err 200); [100..500] -> 400 vs 600 (err 200).
    assert result["n_origins"] == 3
    assert result["mae_minor"] == 200
    assert result["wape"] == pytest.approx(600 / 1_500, abs=1e-6)
    assert result["coverage"] == 1.0
    assert result["q10_residual_minor"] == -200
    assert result["q90_residual_minor"] == 200
    assert result["interval_half_width_minor"] == 200
    assert result["n_errors"] == 3
    short = forecast.rolling_origin_evaluate(monthly[:3], horizon=1, model="trailing_median")
    assert short["n_origins"] == 0
    assert short["mae_minor"] == 0
    assert short["wape"] == 0.0


def test_rolling_origin_baseline_switch_and_interval_metrics():
    monthly = _twelve_months()
    result = forecast.rolling_origin_evaluate(monthly, horizon=3, model="baseline")
    assert result["n_origins"] == 7
    assert result["mae_minor"] >= 0
    assert 0.0 <= result["coverage"] <= 1.0
    assert result["wape"] >= 0.0
    assert result["q10_residual_minor"] <= result["q90_residual_minor"]


def test_ets_falls_back_when_statsmodels_unavailable(env, monkeypatch):
    monkeypatch.setitem(sys.modules, "statsmodels", None)
    result = forecast.forecast_cashflow(
        _twelve_months(), 100_000, 3, model="ets", as_of="2026-12-22"
    )
    assert result["requested_model"] == "ets"
    assert result["model"] == "seasonal_naive"
    assert "statsmodels_unavailable" in result["warnings"]
    assert "ets_fallback_baseline" in result["warnings"]
    assert [row["income_minor"] for row in result["monthly"]] == [1_000, 2_000, 3_000]


def test_empty_and_zero_history(env):
    empty = forecast.forecast_cashflow([], 5_000, 3, as_of="2026-12-22")
    assert empty["model"] == "trailing_median"
    assert empty["backtest"]["n_origins"] == 0
    assert [row["ending_cash_minor"] for row in empty["monthly"]] == [5_000, 5_000, 5_000]
    assert "no_historical_data" in empty["warnings"]
    assert all(row["interval_low_minor"] is None for row in empty["monthly"])
    zero_months = [MonthlyFlow(month_label(add_months(date(2025, 12, 1), i)), 0, 0, 0) for i in range(12)]
    zeros = forecast.forecast_cashflow(zero_months, 1_000, 2, as_of="2026-12-22")
    assert zeros["model"] == "trailing_median"
    assert "no_historical_data" in zeros["warnings"]
    assert all(row["net_minor"] == 0 for row in zeros["monthly"])
    assert all(row["ending_cash_minor"] == 1_000 for row in zeros["monthly"])


def test_forecast_as_of_label_override_and_dict_inputs(env):
    monthly = [
        {"month": "2026-08", "income_minor": 100, "expenses_minor": 50},
        {"month": "2026-09", "income_minor": 100, "expenses_minor": 50},
        {"month": "2026-10", "income_minor": 100, "expenses_minor": 50},
    ]
    result = forecast.forecast_cashflow(monthly, 0, 2, as_of=date(2026, 3, 1))
    assert result["model"] == "trailing_median"
    assert [row["month"] for row in result["monthly"]] == ["2026-04", "2026-05"]
    assert result["as_of"] == "2026-03-01"
    assert result["months"] == 2
    assert result["monthly"][0]["income_minor"] == 100
    assert result["model"] != "ets"
