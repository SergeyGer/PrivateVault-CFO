"""Independent deterministic metric checks used by tests/local verification.

This module intentionally does *not* call the scenario/forecast implementations
to compute expected values.  It stores the published golden-oracle values and
provides small independent consistency checks (cash-flow identities, snapshot
totals) so that the benchmark and tests can detect implementation drift.
"""

from __future__ import annotations

from typing import Any

from pvcfo.ledger.types import FinancialSnapshot

# Golden oracle values in minor units (major-unit figures * 100).
GOLDEN_BASELINE = {
    "initial_cash_minor": 3_000_000,
    "monthly_income_minor": 450_000,
    "monthly_expenses_minor": 280_000,
    "horizon_months": 12,
}
GOLDEN_STRESS_ADJUSTMENTS: list[dict[str, Any]] = [
    {
        "type": "INCOME_SHOCK",
        "params": {"start_month": 1, "duration_months": 3, "income_reduction_pct": 100},
    },
    {
        "type": "PLANNED_PURCHASE",
        "params": {"month": 6, "amount_minor": 1_500_000, "currency": "EUR"},
    },
]
GOLDEN_EXPECTED = {
    "BASE_end_cash_minor": 5_040_000,
    "STRESS_month_3_cash_minor": 2_160_000,
    "STRESS_month_6_cash_minor": 1_170_000,
    "STRESS_month_12_cash_minor": 2_190_000,
    "STRESS_no_negative_cash": True,
}


def golden_scenarios() -> list[dict[str, Any]]:
    """Scenario input list for the published golden oracle."""
    return [
        {"id": "BASE", "type": "BASELINE"},
        {"id": "STRESS", "type": "STRESS", "adjustments": GOLDEN_STRESS_ADJUSTMENTS},
    ]


def verify_golden_scenarios(result: dict[str, Any]) -> dict[str, Any]:
    """Compare a ``run_scenario_set`` result against the golden oracle.

    Returns ``{"passed": bool, "checks": [...]}`` with no nested large data.
    """
    scenarios = {item.get("id"): item for item in result.get("scenarios", [])}
    checks: list[dict[str, Any]] = []

    def add(name: str, expected: Any, actual: Any) -> None:
        checks.append(
            {"name": name, "expected": expected, "actual": actual, "passed": expected == actual}
        )

    base = scenarios.get("BASE")
    if base is None:
        add("BASE present", True, False)
    else:
        add("BASE end cash", GOLDEN_EXPECTED["BASE_end_cash_minor"], base["metrics"].get("end_cash_minor"))
    stress = scenarios.get("STRESS")
    if stress is None:
        add("STRESS present", True, False)
    else:
        months = {row["month_index"]: row for row in stress.get("monthly", [])}

        add(
            "STRESS month 3 cash",
            GOLDEN_EXPECTED["STRESS_month_3_cash_minor"],
            months.get(3, {}).get("ending_cash_minor"),
        )
        add(
            "STRESS month 6 cash",
            GOLDEN_EXPECTED["STRESS_month_6_cash_minor"],
            months.get(6, {}).get("ending_cash_minor"),
        )
        add(
            "STRESS month 12 cash",
            GOLDEN_EXPECTED["STRESS_month_12_cash_minor"],
            months.get(12, {}).get("ending_cash_minor"),
        )
        min_cash = stress["metrics"].get("min_cash_minor")
        add("STRESS no negative cash", True, bool(min_cash is not None and min_cash >= 0))
    return {"passed": all(check["passed"] for check in checks), "checks": checks}


def cashflow_identity_violations(result: dict[str, Any]) -> list[str]:
    """Check internal arithmetic of a ``run_cashflow``/scenario result."""
    violations: list[str] = []
    metrics = result.get("metrics", {})
    monthly = result.get("monthly", [])
    if not monthly:
        return ["monthly rows missing"]
    initial = metrics.get("initial_cash_minor", 0)
    previous = initial
    for row in monthly:
        expected_net = (
            row["income_minor"]
            - row["expenses_minor"]
            - row["one_off_outflow_minor"]
            + row["interest_delta_minor"]
        )
        if row["net_cash_flow_minor"] != expected_net:
            violations.append(f"month {row['month_index']} net mismatch")
        if row["ending_cash_minor"] != previous + row["net_cash_flow_minor"]:
            violations.append(f"month {row['month_index']} ending cash mismatch")
        previous = row["ending_cash_minor"]
    expected_end = (
        initial
        + metrics.get("total_income_minor", 0)
        - metrics.get("total_expenses_minor", 0)
        - metrics.get("one_off_outflow_minor", 0)
        + metrics.get("total_interest_delta_minor", 0)
    )
    if metrics.get("end_cash_minor") != expected_end:
        violations.append("end cash does not equal initial + income - expenses - one-off + interest")
    if metrics.get("end_cash_minor") != previous:
        violations.append("end cash differs from final monthly row")
    first_negative = next(
        (row["month_index"] for row in monthly if row["ending_cash_minor"] < 0), None
    )
    if metrics.get("first_shortfall_month") != first_negative:
        violations.append("first_shortfall_month mismatch")
    return violations


def independent_runway(initial_cash_minor: int, monthly_net_flows: list[int]) -> int | None:
    """Independent runway calculation: first month with ending cash < 0."""
    if initial_cash_minor < 0:
        return 0
    cash = initial_cash_minor
    for index, net in enumerate(monthly_net_flows, start=1):
        cash += net
        if cash < 0:
            return index
    return None


def snapshot_violations(snapshot: FinancialSnapshot) -> list[str]:
    """Check snapshot arithmetic and frozen field lengths."""
    violations: list[str] = []
    if len(snapshot.monthly) != 12:
        violations.append("monthly must contain 12 complete months")
    for flow in snapshot.monthly:
        if flow.net_minor != flow.income_minor - flow.expenses_minor:
            violations.append(f"monthly net mismatch for {flow.month}")
    expected_assets = (
        sum(a.base_balance_minor for a in snapshot.accounts if a.kind == "asset")
        + snapshot.total_holdings_minor
    )
    if snapshot.total_assets_minor != expected_assets:
        violations.append("total_assets_minor mismatch")
    expected_liabilities = -sum(
        a.base_balance_minor for a in snapshot.accounts if a.kind == "liability"
    )
    if snapshot.total_liabilities_minor != expected_liabilities:
        violations.append("total_liabilities_minor mismatch")
    if snapshot.net_worth_minor != snapshot.total_assets_minor - snapshot.total_liabilities_minor:
        violations.append("net_worth_minor mismatch")
    if snapshot.total_holdings_minor != sum(h.value_base_minor for h in snapshot.holdings):
        violations.append("total_holdings_minor mismatch")
    required_market = {
        "snapshot_date",
        "snapshot_fetched_at",
        "market_stale",
        "policy_rate_percent",
        "rate_regime",
        "fx_latest_date",
        "fx_stale",
    }
    if not required_market.issubset(snapshot.market):
        violations.append("market snapshot keys missing")
    return violations


def monthly_net_flows(monthly_rows: list[dict[str, Any]]) -> list[int]:
    """Extract net cash flows from scenario/forecast monthly rows."""
    return [int(row.get("net_cash_flow_minor", row.get("net_minor", 0))) for row in monthly_rows]
