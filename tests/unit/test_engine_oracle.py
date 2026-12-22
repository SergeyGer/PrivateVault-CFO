"""Independent oracle helpers and golden-oracle verification."""

from __future__ import annotations

from copy import deepcopy

from pvcfo.engine import oracle
from pvcfo.engine.scenarios import BaselineInputs, run_scenario_set


def test_golden_verification_passes_and_detects_drift():
    baseline = BaselineInputs(
        initial_cash_minor=oracle.GOLDEN_BASELINE["initial_cash_minor"],
        monthly_income_minor=oracle.GOLDEN_BASELINE["monthly_income_minor"],
        monthly_expenses_minor=oracle.GOLDEN_BASELINE["monthly_expenses_minor"],
    )
    result = run_scenario_set(
        baseline,
        oracle.GOLDEN_BASELINE["horizon_months"],
        oracle.golden_scenarios(),
        as_of="2026-12-22",
    )
    assert oracle.verify_golden_scenarios(result)["passed"] is True
    broken = deepcopy(result)
    broken["scenarios"][1]["monthly"][5]["ending_cash_minor"] += 1
    assert oracle.verify_golden_scenarios(broken)["passed"] is False


def test_cashflow_identity_detects_tampering():
    result = run_scenario_set(
        BaselineInputs(
            initial_cash_minor=3_000_000, monthly_income_minor=450_000, monthly_expenses_minor=280_000
        ),
        12,
        oracle.golden_scenarios(),
        as_of="2026-12-22",
    )
    for scenario in result["scenarios"]:
        assert oracle.cashflow_identity_violations(scenario) == []
    tampered = deepcopy(result["scenarios"][0])
    tampered["metrics"]["end_cash_minor"] += 1
    assert oracle.cashflow_identity_violations(tampered)


def test_independent_runway_and_monthly_net_flows():
    assert oracle.independent_runway(100, [-50, -50, -50]) == 3
    assert oracle.independent_runway(-1, [0, 0]) == 0
    assert oracle.independent_runway(100, [10, 10]) is None
    rows = [{"net_minor": 5}, {"net_cash_flow_minor": -10}]
    assert oracle.monthly_net_flows(rows) == [5, -10]
