"""Golden scenario oracle, adjustments, impacts, validation and Monte Carlo."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from pvcfo.core.errors import FXRateError
from pvcfo.engine import scenarios
from pvcfo.engine.errors import EngineInputError
from pvcfo.engine.oracle import (
    GOLDEN_EXPECTED,
    cashflow_identity_violations,
    golden_scenarios,
    verify_golden_scenarios,
)
from pvcfo.engine.scenarios import ALLOWED_SCENARIO_IDS, BaselineInputs
from pvcfo.ledger.fx import upsert_fx_rate
from pvcfo.ledger.types import AccountBalance, FinancialSnapshot, HoldingValuation
from tests.fixtures.ledger.helpers import temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def _baseline(**kwargs):
    values = {
        "initial_cash_minor": 3_000_000,
        "monthly_income_minor": 450_000,
        "monthly_expenses_minor": 280_000,
    }
    values.update(kwargs)
    return BaselineInputs(**values)


def test_allowed_scenario_ids_are_exact():
    assert ALLOWED_SCENARIO_IDS == (
        "BASE",
        "INCOME_SHOCK",
        "EXPENSE_SHOCK",
        "PLANNED_PURCHASE",
        "FX_SHOCK",
        "ASSET_DRAWDOWN",
        "RATE_CHANGE",
        "STRESS",
    )


def test_golden_oracle_exact_values(env):
    result = scenarios.run_scenario_set(
        _baseline(), 12, golden_scenarios(), as_of=date(2026, 12, 22)
    )
    verified = verify_golden_scenarios(result)
    assert verified["passed"], verified["checks"]
    base, stress = result["scenarios"]
    assert base["id"] == "BASE" and base["type"] == "BASELINE"
    assert base["metrics"]["end_cash_minor"] == GOLDEN_EXPECTED["BASE_end_cash_minor"]
    assert base["metrics"]["net_change_minor"] == 2_040_000
    assert base["metrics"]["total_income_minor"] == 5_400_000
    assert base["metrics"]["total_expenses_minor"] == 3_360_000
    assert base["metrics"]["min_cash_minor"] == 3_000_000
    assert base["metrics"]["min_cash_month"] == 0
    assert base["metrics"]["first_shortfall_month"] is None
    assert base["metrics"]["runway_months"] is None
    assert base["metrics"]["net_worth_impact_minor"] == 0
    assert base["monte_carlo"] is None
    assert [row["month"] for row in base["monthly"][:1]] == ["2027-01"]
    assert [row["month"] for row in stress["monthly"]] == [
        "2027-01", "2027-02", "2027-03", "2027-04", "2027-05", "2027-06",
        "2027-07", "2027-08", "2027-09", "2027-10", "2027-11", "2027-12",
    ]
    stress_months = {row["month_index"]: row for row in stress["monthly"]}
    assert stress_months[3]["ending_cash_minor"] == 2_160_000
    assert stress_months[6]["ending_cash_minor"] == 1_170_000
    assert stress_months[12]["ending_cash_minor"] == 2_190_000
    assert stress_months[6]["one_off_outflow_minor"] == 1_500_000
    assert stress["metrics"]["first_shortfall_month"] is None
    assert stress["metrics"]["min_cash_minor"] == 1_170_000
    assert stress["metrics"]["net_worth_impact_minor"] == -2_850_000
    assert cashflow_identity_violations(stress) == []
    assert "Taxes and fees are not modelled; figures exclude them." in result["assumptions"]
    assert result["calculated_locally"] is True
    assert len(result["inputs_digest"]) == 64
    # Stable inputs digest across runs.
    again = scenarios.run_scenario_set(
        _baseline(), 12, golden_scenarios(), as_of=date(2026, 12, 22)
    )
    assert again["inputs_digest"] == result["inputs_digest"]
    assert again["scenarios"] == result["scenarios"]


def test_run_cashflow_baseline_labels_and_identity():
    result = scenarios.run_cashflow(
        3_000_000, 450_000, 280_000, 12, as_of="2026-12-22"
    )
    assert result["end_cash_minor"] == 5_040_000
    assert result["metrics"]["end_cash_minor"] == 5_040_000
    assert result["monthly"][0]["month"] == "2027-01"
    assert result["monthly"][-1]["month"] == "2027-12"
    assert cashflow_identity_violations(result) == []
    assert set(result["monthly"][0]) >= {
        "month_index",
        "month",
        "income_minor",
        "expenses_minor",
        "one_off_outflow_minor",
        "interest_delta_minor",
        "net_cash_flow_minor",
        "ending_cash_minor",
    }
    other_as_of = scenarios.run_cashflow(
        3_000_000, 450_000, 280_000, 2, as_of=date(2026, 1, 15)
    )
    assert [row["month"] for row in other_as_of["monthly"]] == ["2026-02", "2026-03"]


def test_shortfall_and_runway_metrics():
    result = scenarios.run_cashflow(100_000, 0, 50_000, 4, as_of="2026-12-22")
    assert [row["ending_cash_minor"] for row in result["monthly"]] == [50_000, 0, -50_000, -100_000]
    assert result["first_shortfall_month"] == 3
    assert result["runway_months"] == 3
    assert result["min_cash_minor"] == -100_000
    assert result["min_cash_month"] == 4
    negative_start = scenarios.run_cashflow(-1, 0, 0, 2, as_of="2026-12-22")
    assert negative_start["runway_months"] == 0
    assert negative_start["first_shortfall_month"] == 1
    assert negative_start["min_cash_month"] == 0


def test_income_and_expense_shock_windows():
    income = scenarios.run_cashflow(
        0, 100, 0, 5,
        adjustments=[
            {"type": "INCOME_SHOCK", "params": {"start_month": 2, "duration_months": 2, "income_reduction_pct": 100}}
        ],
        as_of="2026-12-22",
    )
    assert [row["income_minor"] for row in income["monthly"]] == [100, 0, 0, 100, 100]
    assert income["total_income_minor"] == 300
    expenses = scenarios.run_cashflow(
        0, 0, 50, 5,
        adjustments=[
            {"type": "EXPENSE_SHOCK", "params": {"start_month": 2, "duration_months": 3, "expense_increase_pct": 20}}
        ],
        as_of="2026-12-22",
    )
    assert [row["expenses_minor"] for row in expenses["monthly"]] == [50, 60, 60, 60, 50]
    assert expenses["total_expenses_minor"] == 280
    purchase = scenarios.run_cashflow(
        1_000, 0, 0, 4,
        adjustments=[{"type": "PLANNED_PURCHASE", "params": {"month": 2, "amount_minor": 300}}],
        as_of="2026-12-22",
    )
    assert [row["one_off_outflow_minor"] for row in purchase["monthly"]] == [0, 300, 0, 0]
    assert purchase["end_cash_minor"] == 700
    assert purchase["net_worth_impact_minor"] == -300
    assert purchase["one_off_outflow_minor"] == 300


def test_fx_and_asset_shocks_affect_net_worth_only():
    fx = scenarios.run_cashflow(
        1_000_000, 100_000, 50_000, 6,
        baseline=BaselineInputs(
            initial_cash_minor=1_000_000, monthly_income_minor=100_000,
            monthly_expenses_minor=50_000, foreign_assets_minor=10_000,
        ),
        adjustments=[{"type": "FX_SHOCK", "params": {"change_pct": 10}}],
        as_of="2026-12-22",
    )
    assert fx["net_worth_impact_minor"] == 1_000
    assert fx["end_cash_minor"] == 1_300_000
    assert all(row["net_cash_flow_minor"] == 50_000 for row in fx["monthly"])
    drawdown = scenarios.run_cashflow(
        1_000_000, 100_000, 50_000, 6,
        baseline=BaselineInputs(
            initial_cash_minor=1_000_000, monthly_income_minor=100_000,
            monthly_expenses_minor=50_000, investments_minor=40_000,
        ),
        adjustments=[{"type": "ASSET_DRAWDOWN", "params": {"drawdown_pct": 25}}],
        as_of="2026-12-22",
    )
    assert drawdown["net_worth_impact_minor"] == -10_000
    assert drawdown["end_cash_minor"] == 1_300_000
    combined = scenarios.run_cashflow(
        0, 0, 0, 3,
        baseline=BaselineInputs(
            initial_cash_minor=0, monthly_income_minor=0, monthly_expenses_minor=0,
            investments_minor=10_000, foreign_assets_minor=20_000,
        ),
        adjustments=[
            {"type": "FX_SHOCK", "params": {"change_pct": -20}},
            {"type": "ASSET_DRAWDOWN", "params": {"drawdown_pct": 50}},
        ],
        as_of="2026-12-22",
    )
    assert combined["net_worth_impact_minor"] == -4_000 - 5_000


def test_rate_change_monthly_interest_delta_and_start():
    baseline = BaselineInputs(
        initial_cash_minor=100_000,
        monthly_income_minor=0,
        monthly_expenses_minor=0,
        interest_bearing_cash_minor=100_000,
        variable_rate_debt_minor=40_000,
    )
    result = scenarios.run_cashflow(
        0, 0, 0, 12, baseline=baseline,
        adjustments=[{"type": "RATE_CHANGE", "params": {"change_bps": 600}}],
        as_of="2026-12-22",
    )
    # (100000*600/10000 - 40000*600/10000) / 12 = (6000-2400)/12 = 300
    assert all(row["interest_delta_minor"] == 300 for row in result["monthly"])
    assert result["total_interest_delta_minor"] == 3_600
    assert result["end_cash_minor"] == 103_600
    assert result["net_worth_impact_minor"] == 3_600
    delayed = scenarios.run_cashflow(
        0, 0, 0, 5, baseline=baseline,
        adjustments=[
            {"type": "RATE_CHANGE", "params": {"change_bps": 600, "start_month": 3, "duration_months": 2}}
        ],
        as_of="2026-12-22",
    )
    assert [row["interest_delta_minor"] for row in delayed["monthly"]] == [0, 0, 300, 300, 0]


def test_baseline_aliases_and_override_semantics():
    base = BaselineInputs(
        initial_cash_minor=10_000, income_minor=500, expenses_minor=200
    )
    assert base.monthly_income_minor == 500
    assert base.monthly_expenses_minor == 200
    result = scenarios.run_cashflow(0, 0, 0, 2, baseline=base, as_of="2026-12-22")
    assert result["total_income_minor"] == 1_000
    assert result["total_expenses_minor"] == 400
    assert result["end_cash_minor"] == 10_600


def test_planned_purchase_fx_conversion_requires_rate(env, tmp_path):
    empty_settings = env.settings.model_copy(
        update={"synthetic_dir": str(Path(tmp_path) / "no-synthetic")}
    )
    with env.session() as session:
        base = BaselineInputs(
            initial_cash_minor=1_000_000, monthly_income_minor=0, monthly_expenses_minor=0
        )
        with pytest.raises(FXRateError):
            scenarios.run_cashflow(
                0, 0, 0, 3, baseline=base,
                adjustments=[
                    {"type": "PLANNED_PURCHASE", "params": {"month": 2, "amount_minor": 100_000, "currency": "USD"}}
                ],
                as_of="2026-12-22", settings=empty_settings,
            )
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="USD", rate_micros=125_000_000,
            as_of_date=date(2026, 12, 22), source="test",
        )
        result = scenarios.run_cashflow(
            0, 0, 0, 3, baseline=base,
            adjustments=[
                {"type": "PLANNED_PURCHASE", "params": {"month": 2, "amount_minor": 100_000, "currency": "USD"}}
            ],
            as_of="2026-12-22", session=session, settings=empty_settings,
        )
        assert result["monthly"][1]["one_off_outflow_minor"] == 80_000
        assert result["end_cash_minor"] == 920_000
        assert result["monthly"][1]["one_off_outflow_minor"] != 100_000  # no 1:1 fallback


def test_planned_purchase_fixture_csv_fallback_without_session(env, tmp_path):
    synthetic = Path(tmp_path) / "synthetic"
    market = synthetic / "market"
    market.mkdir(parents=True)
    (market / "fx_rates.csv").write_text(
        "date,base,quote,rate,source\n2026-12-20,EUR,USD,1.25,fixture\n", encoding="utf-8"
    )
    settings = env.settings.model_copy(update={"synthetic_dir": str(synthetic)})
    base = BaselineInputs(
        initial_cash_minor=1_000_000, monthly_income_minor=0, monthly_expenses_minor=0
    )
    result = scenarios.run_cashflow(
        0, 0, 0, 3, baseline=base,
        adjustments=[
            {"type": "PLANNED_PURCHASE", "params": {"month": 1, "amount_minor": 100_000, "currency": "USD"}}
        ],
        as_of="2026-12-22", settings=settings,
    )
    assert result["monthly"][0]["one_off_outflow_minor"] == 80_000


def test_scenario_set_shape_meanings_and_monte_carlo(env):
    result = scenarios.run_scenario_set(
        _baseline(), 6, golden_scenarios(), as_of="2026-12-22",
        monte_carlo=True, seed=42, paths=500,
    )
    assert result["as_of"] == "2026-12-22"
    assert result["base_currency"] == "EUR" and result["horizon_months"] == 6
    assert result["baseline"]["derived"] is False
    assert result["baseline"]["monthly_income_minor"] == 450_000
    assert result["baseline"]["warnings"] == []
    for scenario in result["scenarios"]:
        assert set(scenario) >= {"id", "type", "params", "metrics", "monthly", "monte_carlo"}
        mc = scenario["monte_carlo"]
        assert mc is not None
        assert set(mc) >= {
            "paths", "seed", "probability_shortfall", "p10_end_cash_minor",
            "p50_end_cash_minor", "p90_end_cash_minor", "distribution",
        }
        assert mc["paths"] == 500 and mc["seed"] == 42
        assert 0.0 <= mc["probability_shortfall"] <= 1.0
        assert mc["p10_end_cash_minor"] <= mc["p50_end_cash_minor"] <= mc["p90_end_cash_minor"]
        assert sum(bucket["count"] for bucket in mc["distribution"]["buckets"]) == 500
    again = scenarios.run_scenario_set(
        _baseline(), 6, golden_scenarios(), as_of="2026-12-22",
        monte_carlo=True, seed=42, paths=500,
    )
    assert [s["monte_carlo"] for s in again["scenarios"]] == [
        s["monte_carlo"] for s in result["scenarios"]
    ]
    forced_shortfall = scenarios.run_scenario_set(
        BaselineInputs(initial_cash_minor=-1, monthly_income_minor=0, monthly_expenses_minor=0),
        2, [{"id": "BASE", "type": "BASELINE"}], as_of="2026-12-22",
        monte_carlo=True, seed=1, paths=20,
    )
    assert forced_shortfall["scenarios"][0]["monte_carlo"]["probability_shortfall"] == 1.0
    assert "monte_carlo" not in forced_shortfall["scenarios"][0]["metrics"]


def test_scenario_execution_without_monte_carlo_returns_null():
    result = scenarios.run_scenario_set(
        _baseline(), 3, [{"id": "INCOME_SHOCK", "type": "INCOME_SHOCK"}], as_of="2026-12-22"
    )
    scenario = result["scenarios"][0]
    assert scenario["monte_carlo"] is None
    # Defaults for INCOME_SHOCK: 100% reduction for months 1-3.
    assert [row["income_minor"] for row in scenario["monthly"]] == [0, 0, 0]
    assert scenario["params"]["income_reduction_pct"] == 100.0


@pytest.mark.parametrize(
    "scenarios_payload",
    [
        [{"id": "NOPE", "type": "NOPE"}],
        [{"id": "BASE", "type": "STRESS"}],
        [{"id": "INCOME_SHOCK", "type": "EXPENSE_SHOCK"}],
        [{"id": "BASE", "type": "BASELINE"}, {"id": "BASE", "type": "BASELINE"}],
        [{"id": "BASE", "type": "BASELINE", "params": {"x": 1}}],
    ],
)
def test_scenario_validation_rejects_bad_inputs(scenarios_payload):
    with pytest.raises(EngineInputError):
        scenarios.run_scenario_set(
            _baseline(), 6, scenarios_payload, as_of="2026-12-22"
        )


def test_adjustment_validation_rejects_bad_values():
    base = _baseline()
    bad_adjustments = [
        [{"type": "UNKNOWN", "params": {}}],
        [{"type": "INCOME_SHOCK", "params": {"income_reduction_pct": 101}}],
        [{"type": "EXPENSE_SHOCK", "params": {"expense_increase_pct": -1}}],
        [{"type": "PLANNED_PURCHASE", "params": {"month": 1, "amount_minor": 0}}],
        [{"type": "ASSET_DRAWDOWN", "params": {"drawdown_pct": 150}}],
        [{"type": "INCOME_SHOCK", "params": {"start_month": 0}}],
    ]
    for adjustments in bad_adjustments:
        with pytest.raises((EngineInputError, ValueError)):
            scenarios.run_cashflow(
                0, 1_000, 500, 3, adjustments=adjustments, baseline=base, as_of="2026-12-22"
            )
    with pytest.raises(EngineInputError):
        scenarios.run_cashflow(0, 0, 0, 0, as_of="2026-12-22")
    with pytest.raises(EngineInputError):
        scenarios.run_cashflow(0, 0, 0, 3, adjustments="nope", as_of="2026-12-22")
    assert issubclass(EngineInputError, ValueError)


def test_derive_baseline_from_snapshot():
    snapshot = FinancialSnapshot(
        workspace_id="default",
        as_of=date(2026, 12, 22),
        base_currency="EUR",
        risk_profile="conservative",
        accounts=[
            AccountBalance(
                account_id="a1", name="Giro", kind="asset", subtype="checking", currency="EUR",
                institution=None, asset_class=None, is_liability=False, identifier_masked=None,
                balance_minor=100_000, base_balance_minor=100_000,
            ),
            AccountBalance(
                account_id="a2", name="Spar", kind="asset", subtype="savings", currency="EUR",
                institution=None, asset_class=None, is_liability=False, identifier_masked=None,
                balance_minor=200_000, base_balance_minor=200_000,
            ),
            AccountBalance(
                account_id="a3", name="USD", kind="asset", subtype="checking", currency="USD",
                institution=None, asset_class=None, is_liability=False, identifier_masked=None,
                balance_minor=100_000, base_balance_minor=80_000,
            ),
            AccountBalance(
                account_id="l1", name="Karte", kind="liability", subtype="credit_card", currency="EUR",
                institution=None, asset_class=None, is_liability=True, identifier_masked=None,
                balance_minor=-30_000, base_balance_minor=-30_000, amount_owed_base_minor=30_000,
            ),
            AccountBalance(
                account_id="l2", name="Kredit", kind="liability", subtype="loan", currency="EUR",
                institution=None, asset_class=None, is_liability=True, identifier_masked=None,
                balance_minor=-15_000, base_balance_minor=-15_000, amount_owed_base_minor=15_000,
            ),
        ],
        total_assets_minor=480_000,
        total_liabilities_minor=45_000,
        net_worth_minor=435_000,
        liquid_funds_minor=380_000,
        total_holdings_minor=100_000,
        trailing_income_median_minor=450_000,
        trailing_expenses_median_minor=280_000,
        historical_months_available=12,
        holdings=[
            HoldingValuation(
                holding_id="h1", account_id="a4", instrument_id="i1", symbol="USDEQ", name="USDEQ",
                asset_class="equity", quantity_scaled=1_000_000, price_minor=10_000,
                price_currency="USD", price_as_of="2026-12-22", price_source="test",
                price_stale=False, value_minor=10_000, value_base_minor=40_000,
            ),
            HoldingValuation(
                holding_id="h2", account_id="a5", instrument_id="i2", symbol="EU", name="EU",
                asset_class="equity", quantity_scaled=1_000_000, price_minor=6_000,
                price_currency="EUR", price_as_of="2026-12-22", price_source="test",
                price_stale=False, value_minor=6_000, value_base_minor=60_000,
            ),
        ],
        warnings=["some_warning"],
    )
    baseline = scenarios.derive_baseline_from_snapshot(snapshot)
    assert baseline.derived is True
    assert baseline.initial_cash_minor == 380_000
    assert baseline.monthly_income_minor == 450_000
    assert baseline.monthly_expenses_minor == 280_000
    assert baseline.investments_minor == 100_000
    assert baseline.foreign_assets_minor == 80_000 + 40_000
    assert baseline.interest_bearing_cash_minor == 200_000
    assert baseline.variable_rate_debt_minor == 45_000
    assert "some_warning" in baseline.warnings
    assert "baseline_derived_from_limited_history" not in baseline.warnings
