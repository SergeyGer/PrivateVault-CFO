"""Exact numerical agreement with ledger/engine and frozen corpus oracles (PV-1106)."""

from __future__ import annotations

from datetime import date

import pytest

from pvcfo.advisor.local import build_local_answer
from pvcfo.advisor.routing import INTENT_ROUTES, classify_question
from pvcfo.advisor.service import _category_totals, _scenario_results
from pvcfo.benchmark.arms import score_numeric
from pvcfo.benchmark.corpus import load_corpus
from pvcfo.core.timeutil import add_months, month_label
from pvcfo.db.models import Workspace
from pvcfo.demo.seed import seed_profile_direct
from pvcfo.engine.forecast import forecast_cashflow
from pvcfo.engine.oracle import GOLDEN_BASELINE, golden_scenarios, verify_golden_scenarios
from pvcfo.engine.scenarios import BaselineInputs, run_scenario_set
from pvcfo.ledger.snapshot import build_financial_snapshot
from pvcfo.ledger.types import MonthlyFlow
from tests.fixtures.ledger.helpers import temp_env


@pytest.mark.parametrize("profile_id", ["P09", "P10"])
def test_local_numeric_answers_match_corpus_golden_oracle(tmp_path, profile_id):
    counts: dict[str, dict[str, int]] = {}
    failures: list[str] = []
    with temp_env(tmp_path, workspace_id=profile_id) as env:
        corpus = load_corpus(env.settings)
        with env.session() as session:
            workspace = session.get(Workspace, env.workspace_id)
            assert workspace is not None
            seed_profile_direct(session, env.settings, workspace, profile_id)
            session.commit()
            snapshot = build_financial_snapshot(
                session,
                workspace,
                as_of=env.settings.as_of,
                settings=env.settings,
            )
            tasks = [task for task in corpus.tasks(split="test") if task["profile_id"] == profile_id]
            for task in tasks:
                intent = str(task["intent"])
                params = task["params"]
                category_totals = (
                    _category_totals(session, env.settings, workspace, int(params.get("months", 3)))
                    if intent == "spending_summary"
                    else None
                )
                scenarios = _scenario_results(snapshot, params, intent, env.settings)
                answer = build_local_answer(
                    snapshot,
                    intent,
                    params,
                    settings=env.settings,
                    category_totals=category_totals,
                    scenario_results=scenarios,
                    evidence=[],
                )
                scores = score_numeric(task["expected"], answer)
                routing_ok = (
                    classify_question(task["question"])["route"] == INTENT_ROUTES[intent]
                )
                ok = routing_ok and all(item["passed"] for item in scores)
                bucket = counts.setdefault(
                    intent, {"total": 0, "passed": 0, "routing_passed": 0}
                )
                bucket["total"] += 1
                bucket["passed"] += int(all(item["passed"] for item in scores))
                bucket["routing_passed"] += int(routing_ok)
                if not ok:
                    failures.append(
                        f"{task['task_id']}: routing_ok={routing_ok} "
                        f"failed={[item for item in scores if not item['passed']]}"
                    )
    assert failures == []
    assert sum(item["total"] for item in counts.values()) == 60
    for intent, bucket in counts.items():
        assert bucket["total"] == 10
        assert bucket["passed"] == bucket["total"], (intent, bucket)
        assert bucket["routing_passed"] == bucket["total"], (intent, bucket)
    assert sum(item["passed"] for item in counts.values()) == 60


def test_forecast_engine_matches_independent_golden_path():
    start = date(2025, 12, 1)
    monthly = [
        MonthlyFlow(
            month=month_label(add_months(start, index)),
            income_minor=1_000 * (index + 1),
            expenses_minor=200 + index,
            net_minor=1_000 * (index + 1) - (200 + index),
        )
        for index in range(12)
    ]
    result = forecast_cashflow(
        monthly,
        100_000,
        3,
        model="baseline",
        as_of="2026-12-22",
    )
    assert result["model"] == "seasonal_naive"
    # First forecast month is 2027-01, matching January 2026 (index 1).
    assert [row["month"] for row in result["monthly"]] == ["2027-01", "2027-02", "2027-03"]
    assert [row["income_minor"] for row in result["monthly"]] == [2_000, 3_000, 4_000]
    assert [row["expenses_minor"] for row in result["monthly"]] == [201, 202, 203]
    assert [row["ending_cash_minor"] for row in result["monthly"]] == [
        100_000 + 2_000 - 201,
        100_000 + 2_000 - 201 + 3_000 - 202,
        100_000 + 2_000 - 201 + 3_000 - 202 + 4_000 - 203,
    ]


def test_scenario_engine_matches_published_golden_oracle():
    result = run_scenario_set(
        BaselineInputs(
            initial_cash_minor=GOLDEN_BASELINE["initial_cash_minor"],
            monthly_income_minor=GOLDEN_BASELINE["monthly_income_minor"],
            monthly_expenses_minor=GOLDEN_BASELINE["monthly_expenses_minor"],
        ),
        GOLDEN_BASELINE["horizon_months"],
        golden_scenarios(),
        as_of="2026-12-22",
    )
    verified = verify_golden_scenarios(result)
    assert verified["passed"] is True, verified["checks"]
    assert {item["name"] for item in verified["checks"]} == {
        "BASE end cash",
        "STRESS month 3 cash",
        "STRESS month 6 cash",
        "STRESS month 12 cash",
        "STRESS no negative cash",
    }
