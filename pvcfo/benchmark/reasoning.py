"""Advanced financial-reasoning benchmark (PV-1206).

This module implements a **separate research benchmark** for v1.0.0-rc.4.  It
is deliberately independent from the frozen privacy-utility acceptance
benchmark (``pvcfo/benchmark/harness.py``, ``live.py`` and the frozen
``corpus_v1`` advisory tasks).  It does not change AC-09/AC-10 or any release
gate.

The benchmark asks: on complex synthetic financial tasks, does a local LLM add
analytical value beyond the deterministic local engine?  Three arms share one
task set and one deterministic rubric:

* ``deterministic_baseline`` - the local ledger/forecast/scenario/portfolio
  engine executes the typed task reference, with no LLM.
* ``local_llm`` - a loopback-only Ollama model receives the natural-language
  prompt and a minimized evidence context (it does **not** receive the typed
  reference or the expected answer).
* ``hybrid`` - the deterministic arm owns status and numeric answer fields;
  the local model contributes explanation/assumptions and validated citation
  candidates.  This arm requires no extra inference call.

Scoring is deterministic and independent of the LLM.  A local model is never
used as a judge.  Rubric criteria are atomic (one field, citation, assumption,
or explanation driver each) and weights are frozen in the task file.

No cloud/paid calls are made.  The Ollama client refuses non-loopback URLs and
there is no fallback provider.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from pvcfo.advisor.local import _goal_local
from pvcfo.advisor.service import _scenario_baseline
from pvcfo.core.canonical import canonical_json, sha256_hex
from pvcfo.engine.forecast import forecast_cashflow
from pvcfo.engine.portfolio import fx_exposure as portfolio_fx_exposure
from pvcfo.engine.scenarios import run_scenario_set
from pvcfo.privacy import spec as privacy_spec

REASONING_BENCHMARK_VERSION = "reasoning-v1"
REASONING_RUBRIC_VERSION = "reasoning-rubric-v1"
DEFAULT_TASKS_PATH = Path(
    "datasets/synthetic/reasoning_v1/tasks.jsonl"
)
DEFAULT_MANIFEST_PATH = Path(
    "datasets/synthetic/reasoning_v1/manifest.json"
)
DEFAULT_DATASET_DIR = Path("datasets/synthetic/reasoning_v1")

FAMILIES: tuple[str, ...] = (
    "ambiguous_intents",
    "conflicting_constraints",
    "incomplete_information",
    "scenario_explanation",
    "evidence_grounding",
    "multi_step_calculation",
    "insufficient_evidence",
)
STATUSES: tuple[str, ...] = ("answer", "needs_clarification", "abstain")

DEFAULT_LOCAL_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_LOCAL_MODEL = "qwen3:4b-instruct-2507"
DEFAULT_LOCAL_OPTIONS: dict[str, Any] = {
    "temperature": 0.0,
    "seed": 42,
    "num_predict": 256,
    "num_ctx": 3072,
    "num_thread": 4,
    "num_batch": 384,
}
DEFAULT_LOCAL_TIMEOUT_SECONDS = 300.0
DEFAULT_LOCAL_KEEP_ALIVE = "1h"

SYSTEM_PROMPT = (
    "You are a careful private-banking analyst. Use ONLY the supplied context. "
    "Return only the JSON object matching the schema. Do not use outside knowledge "
    "or current market data. citations[] must contain exact identifier values that appear "
    "in the context (tx-..., doc-..., csv-..., receipt-..., goal-..., holding-..., "
    "account_key, or a scenario id such as INCOME_SHOCK); never cite JSON paths, field "
    "names or descriptions. Use status answer when the context supports the required "
    "answer fields. If a material input such as objective, time horizon, definition, "
    "window, currency, financing or risk tolerance is unspecified and would change the "
    "answer, use needs_clarification with one concise question, even if a conditional "
    "answer is possible. Use abstain only when the evidence is absent. Do not abstain "
    "merely because the answer is short. Never invent numbers. Be concise: explanation "
    "at most two sentences."
)

_SOURCE_FILE_NAMES = (
    "profiles.json",
    "accounts.json",
    "transactions.jsonl",
    "goals.json",
    "holdings.json",
    "splits.json",
    "advisory_tasks.jsonl",
    "documents/documents.jsonl",
    "forecast_holdouts.json",
    "manifest.json",
)


# ---------------------------------------------------------------------------
# Numeric helpers
# ---------------------------------------------------------------------------


def _half_up(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def _pct(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator * 100.0, 2)


def _ceil_div(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        return 0
    if numerator <= 0:
        return 0
    return int(math.ceil(numerator / denominator))


def _goal(snapshot: Any, goal_id: str) -> Any:
    for goal in snapshot.goals:
        if str(goal.goal_id) == str(goal_id):
            return goal
    raise KeyError(f"Unknown goal: {goal_id}")


def _monthly_entry(snapshot: Any, month: str) -> Any:
    for item in snapshot.monthly:
        if item.month == month:
            return item
    raise KeyError(f"Unknown month: {month}")


def _surplus_minor(snapshot: Any) -> int:
    return int(snapshot.trailing_income_median_minor) - int(snapshot.trailing_expenses_median_minor)


def _result(
    status: str,
    answer: Mapping[str, Any] | None = None,
    *,
    citations: Iterable[str] = (),
    assumptions: Iterable[str] = (),
    explanation: str = "",
    clarification_question: str | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": status,
        "answer": dict(answer or {}),
        "citations": list(dict.fromkeys(str(item) for item in citations if item)),
        "assumptions": [str(item) for item in assumptions if str(item).strip()],
        "explanation": str(explanation or "").strip(),
    }
    if clarification_question:
        result["clarification_question"] = str(clarification_question).strip()
    return result


def _account_citations(
    state: ProfileState, *, include_credit: bool = False
) -> list[str]:
    """Stable corpus account keys for the requested balance-sheet accounts."""
    result: list[str] = []
    for account in state.snapshot.accounts:
        if account.kind == "asset" and account.subtype in {"checking", "savings", "cash"} or include_credit and account.kind == "liability" and account.subtype == "credit_card":
            result.append(state.account_keys.get(str(account.account_id), str(account.account_id)))
    return result


# ---------------------------------------------------------------------------
# Deterministic operation handlers
# ---------------------------------------------------------------------------


def _op_clarify(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    del state
    return _result(
        "needs_clarification",
        citations=params.get("citations") or [],
        assumptions=params.get("assumptions") or [],
        explanation=params.get(
            "explanation",
            "The request is ambiguous, so I will ask for the missing objective before guessing.",
        ),
        clarification_question=str(params["question"]),
    )


def _op_abstain(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    del state
    return _result(
        "abstain",
        citations=[],
        assumptions=[],
        explanation=str(
            params.get(
                "reason",
                "The supplied context does not contain the evidence needed to answer this question.",
            )
        ),
    )


def _op_goal_projection(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    goal = _goal(snapshot, str(params["goal_id"]))
    info = _goal_local(snapshot, goal)
    required = int(info["required_monthly_minor"])
    surplus = _surplus_minor(snapshot)
    answer: dict[str, Any] = {
        "gap_minor": int(info["gap_minor"]),
        "required_monthly_minor": required,
        "months_remaining": int(info["months_remaining"]),
        "goal_share": float(info["goal_share"]),
        "surplus_monthly_minor": surplus,
        "monthly_shortfall_minor": max(0, required - surplus),
        "feasible_from_surplus": required <= surplus,
    }
    contribution = int(params.get("contribution_per_month_minor") or 0)
    horizon = int(params.get("horizon_months") or 12)
    if contribution > 0:
        answer["monthly_contribution_minor"] = contribution
        answer["horizon_months"] = horizon
        answer["months_to_target_at_contribution"] = _ceil_div(int(info["gap_minor"]), contribution)
        projected = int(goal.current_saved_minor) + contribution * horizon
        answer["projected_balance_minor"] = projected
        answer["remaining_gap_minor"] = max(0, int(goal.target_amount_minor) - projected)
    citation_goal = str(goal.goal_id)
    explanation = (
        f"The {goal.name} goal has a gap of {int(info['gap_minor']) / 100:.2f} EUR and "
        f"needs {int(info['required_monthly_minor']) / 100:.2f} EUR per month over "
        f"{int(info['months_remaining'])} month(s). The trailing surplus is "
        f"{surplus / 100:.2f} EUR, leaving a monthly shortfall of "
        f"{answer['monthly_shortfall_minor'] / 100:.2f} EUR."
    )
    if contribution > 0:
        explanation += (
            f" Saving {contribution / 100:.2f} EUR per month would take "
            f"{answer['months_to_target_at_contribution']} month(s) to close the gap."
        )
    return _result(
        "answer",
        answer,
        citations=params.get("citations") or [citation_goal],
        assumptions=params.get("assumptions")
        or [
            "The goal target and saved amount are taken from the frozen synthetic profile; no investment returns or inflation are assumed."
        ],
        explanation=explanation,
    )


def _op_goals_all(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    required = 0
    citations: list[str] = []
    names: list[str] = []
    for goal in snapshot.goals:
        info = _goal_local(snapshot, goal)
        required += int(info["required_monthly_minor"])
        citations.append(str(goal.goal_id))
        names.append(str(goal.name))
    surplus = _surplus_minor(snapshot)
    shortfall = max(0, required - surplus)
    answer = {
        "required_monthly_minor": required,
        "surplus_monthly_minor": surplus,
        "shortfall_monthly_minor": shortfall,
        "feasible": shortfall == 0,
    }
    explanation = (
        f"Fully funding all goals ({', '.join(names)}) requires {required / 100:.2f} EUR per month, "
        f"but the trailing median surplus is {surplus / 100:.2f} EUR; the monthly shortfall is "
        f"{shortfall / 100:.2f} EUR. The goals cannot all be funded from surplus without trade-offs."
    )
    return _result(
        "answer",
        answer,
        citations=params.get("citations") or citations,
        assumptions=params.get("assumptions")
        or ["Required contributions use each goal's target date; surplus is trailing median income minus expenses."],
        explanation=explanation,
    )


def _op_reserve_plan(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    liquid = int(snapshot.liquid_funds_minor)
    purchase = int(params.get("purchase_amount_minor") or 0)
    reserve_months = int(params.get("reserve_months") or 0)
    shock_months = int(params.get("shock_months") or 0)
    reserve = reserve_months * int(snapshot.trailing_expenses_median_minor)
    shock = shock_months * int(snapshot.trailing_income_median_minor)
    goal_gap = 0
    goal_id = params.get("goal_gap_goal_id")
    if goal_id:
        goal_gap = int(_goal_local(snapshot, _goal(snapshot, str(goal_id)))["gap_minor"])
    required = purchase + reserve + shock + goal_gap
    shortfall = max(0, required - liquid)
    answer: dict[str, Any] = {
        "liquid_minor": liquid,
        "required_total_minor": required,
        "shortfall_minor": shortfall,
        "feasible": shortfall == 0,
    }
    if purchase:
        answer["purchase_amount_minor"] = purchase
    if reserve:
        answer["reserve_required_minor"] = reserve
    if shock:
        answer["income_shock_required_minor"] = shock
    if goal_gap:
        answer["goal_gap_minor"] = goal_gap
    answer["remaining_cash_minor"] = liquid - required
    citations = list(params.get("citations") or [])
    if not citations:
        if goal_id:
            citations.append(str(goal_id))
        citations.extend(_account_citations(state))
    explanation = (
        f"Liquid assets are {liquid / 100:.2f} EUR; funding the goal gap and reserve requires "
        f"{required / 100:.2f} EUR. Estimated remaining cash is {answer['remaining_cash_minor'] / 100:.2f} EUR; "
        f"the shortfall is {shortfall / 100:.2f} EUR."
    )
    return _result(
        "answer",
        answer,
        citations=citations,
        assumptions=params.get("assumptions")
        or ["Liquid funds are the synthetic checking/savings/cash balances; reserves use trailing median income and expenses."],
        explanation=explanation,
    )


def _op_invest_reserve(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    liquid = int(snapshot.liquid_funds_minor)
    card_debt = sum(
        max(0, int(account.amount_owed_base_minor))
        for account in snapshot.accounts
        if account.kind == "liability" and account.subtype == "credit_card"
    )
    invest_pct = Decimal(str(params.get("invest_pct", 90)))
    reserve_months = int(params.get("reserve_months", 6))
    remaining_after_card = max(0, liquid - card_debt)
    invest = _half_up(Decimal(remaining_after_card) * invest_pct / Decimal(100))
    leftover = remaining_after_card - invest
    reserve = reserve_months * int(snapshot.trailing_expenses_median_minor)
    shortfall = max(0, reserve - leftover)
    answer = {
        "invest_amount_minor": invest,
        "reserve_required_minor": reserve,
        "leftover_cash_minor": leftover,
        "shortfall_minor": shortfall,
        "feasible": shortfall == 0,
    }
    citations = list(params.get("citations") or [])
    if not citations:
        citations.extend(_account_citations(state, include_credit=True))
    explanation = (
        f"After paying the credit-card balance, {remaining_after_card / 100:.2f} EUR remains. "
        f"Investing {invest_pct:.0f}% leaves {leftover / 100:.2f} EUR, against a required "
        f"{reserve_months}-month reserve of {reserve / 100:.2f} EUR; the shortfall is {shortfall / 100:.2f} EUR."
    )
    return _result(
        "answer",
        answer,
        citations=citations,
        assumptions=params.get("assumptions")
        or ["The credit-card balance is the current amount owed; investing does not change the cash reserve."],
        explanation=explanation,
    )


def _op_retire_target(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    target = int(params["target_amount_minor"])
    years = int(params.get("years", 5))
    horizon = max(1, years * 12)
    gap = max(0, target - int(snapshot.net_worth_minor))
    required = _half_up(Decimal(gap) / Decimal(horizon)) if gap else 0
    surplus = _surplus_minor(snapshot)
    shortfall = max(0, required - surplus)
    answer = {
        "required_monthly_minor": required,
        "surplus_monthly_minor": surplus,
        "shortfall_monthly_minor": shortfall,
        "feasible": shortfall == 0,
    }
    citations = list(params.get("citations") or [])
    if not citations:
        citations.extend(_account_citations(state))
    explanation = (
        f"Reaching {target / 100:.2f} EUR in {years} years from the current net worth of "
        f"{int(snapshot.net_worth_minor) / 100:.2f} EUR needs {required / 100:.2f} EUR per month; "
        f"the trailing surplus is {surplus / 100:.2f} EUR, leaving a monthly shortfall of {shortfall / 100:.2f} EUR."
    )
    return _result(
        "answer",
        answer,
        citations=citations,
        assumptions=params.get("assumptions")
        or ["No investment returns, inflation, taxes or fees are assumed; net worth is the freeze-date value."],
        explanation=explanation,
    )


def _op_savings_metrics(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    liquid = int(snapshot.liquid_funds_minor)
    income = int(snapshot.trailing_income_median_minor)
    expenses = int(snapshot.trailing_expenses_median_minor)
    surplus = income - expenses
    answer = {
        "savings_rate_pct": _pct(surplus, income),
        "runway_months": round(liquid / expenses, 2) if expenses > 0 else 0.0,
        "monthly_surplus_minor": surplus,
        "liquid_minor": liquid,
    }
    citations = list(params.get("citations") or [])
    if not citations:
        citations.extend(_account_citations(state))
    explanation = (
        f"Trailing median income is {income / 100:.2f} EUR and expenses are {expenses / 100:.2f} EUR, "
        f"a savings rate of {answer['savings_rate_pct']:.2f}%; liquid funds cover "
        f"{answer['runway_months']:.2f} months of expenses."
    )
    return _result(
        "answer",
        answer,
        citations=citations,
        assumptions=params.get("assumptions")
        or ["Savings rate and runway use trailing 3-month medians and liquid checking/savings/cash balances."],
        explanation=explanation,
    )


def _op_forecast(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    horizon = int(params.get("horizon_months", 12))
    forecast = forecast_cashflow(
        snapshot.monthly,
        int(snapshot.liquid_funds_minor),
        horizon,
        as_of=state.settings.as_of,
        settings=state.settings,
    )
    answer = {
        "projected_end_cash_minor": int(forecast["monthly"][-1]["ending_cash_minor"]),
        "horizon_months": horizon,
    }
    explanation = (
        f"The local seasonal-naive baseline projects {answer['projected_end_cash_minor'] / 100:.2f} EUR "
        f"of cash at the end of the {horizon}-month horizon."
    )
    return _result(
        "answer",
        answer,
        citations=params.get("citations") or [],
        assumptions=params.get("assumptions")
        or [
            "The deterministic local forecast is seasonal-naive (trailing median if history is short); taxes, fees and unexpected events are not modelled."
        ],
        explanation=explanation,
    )


def _scenario_spec(scenario_id: str, scenario_params: Mapping[str, Any] | None) -> dict[str, Any]:
    params = dict(scenario_params or {})
    if scenario_id == "BASE":
        return {"id": "BASE", "type": "BASELINE"}
    return {"id": scenario_id, "type": scenario_id, "params": params}


def _op_scenario_delta(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    scenario_id = str(params["scenario_id"])
    horizon = int(params.get("horizon_months", 12))
    scenario = _scenario_spec(scenario_id, params.get("scenario_params"))
    run = run_scenario_set(
        _scenario_baseline(snapshot),
        horizon,
        [{"id": "BASE", "type": "BASELINE"}, scenario],
        as_of=state.settings.as_of,
        settings=state.settings,
    )
    result_by_id = {item["id"]: item for item in run["scenarios"]}
    base = result_by_id["BASE"]
    stressed = result_by_id[scenario_id]
    base_metrics = base["metrics"]
    scenario_metrics = stressed["metrics"]
    delta = int(base_metrics["end_cash_minor"]) - int(scenario_metrics["end_cash_minor"])
    driver_minor = 0
    if scenario_id == "INCOME_SHOCK":
        driver_minor = int(base_metrics["total_income_minor"]) - int(scenario_metrics["total_income_minor"])
    elif scenario_id == "EXPENSE_SHOCK":
        driver_minor = int(scenario_metrics["total_expenses_minor"]) - int(base_metrics["total_expenses_minor"])
    elif scenario_id == "PLANNED_PURCHASE":
        driver_minor = int(scenario_metrics["one_off_outflow_minor"])
    else:
        driver_minor = int(scenario_metrics["net_worth_impact_minor"])
    answer = {
        "baseline_end_cash_minor": int(base_metrics["end_cash_minor"]),
        "scenario_end_cash_minor": int(scenario_metrics["end_cash_minor"]),
        "delta_minor": delta,
        "net_worth_impact_minor": int(scenario_metrics["net_worth_impact_minor"]),
        "driver_minor": driver_minor,
        "cash_unchanged": delta == 0,
        "runway_unchanged": base_metrics.get("first_shortfall_month")
        == scenario_metrics.get("first_shortfall_month"),
    }
    explanations = {
        "INCOME_SHOCK": (
            f"Income is reduced for the shock window, lowering ending cash by {delta / 100:.2f} EUR; "
            "the monthly expense base continues and runway is unchanged in this horizon."
        ),
        "EXPENSE_SHOCK": (
            f"Expenses rise for the shock window, adding {driver_minor / 100:.2f} EUR of outflows and "
            f"lowering ending cash by {delta / 100:.2f} EUR; the runway classification is unchanged."
        ),
        "PLANNED_PURCHASE": (
            f"The one-off planned purchase in month 6 is a cash outflow of {driver_minor / 100:.2f} EUR; "
            f"it reduces ending cash by {delta / 100:.2f} EUR and is not a recurring expense."
        ),
        "FX_SHOCK": (
            f"The FX shock changes the base-currency value of foreign assets by {answer['net_worth_impact_minor'] / 100:.2f} EUR "
            "but leaves cash flow and runway unchanged."
        ),
        "ASSET_DRAWDOWN": (
            f"The asset drawdown changes net worth by {answer['net_worth_impact_minor'] / 100:.2f} EUR "
            "but does not change cash flow in the deterministic engine."
        ),
        "RATE_CHANGE": (
            f"The rate change alters monthly interest by {driver_minor / 100:.2f} EUR and net worth by "
            f"{answer['net_worth_impact_minor'] / 100:.2f} EUR; cash runway is unchanged."
        ),
    }
    return _result(
        "answer",
        answer,
        citations=params.get("citations") or [scenario_id],
        assumptions=params.get("assumptions") or list(run.get("assumptions", [])),
        explanation=explanations.get(
            scenario_id,
            f"The {scenario_id} scenario changes ending cash by {delta / 100:.2f} EUR.",
        ),
    )


def _op_fx_exposure(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    exposure = portfolio_fx_exposure(snapshot)
    horizon = int(params.get("horizon_months", 6))
    shock = run_scenario_set(
        _scenario_baseline(snapshot),
        horizon,
        [{"id": "FX_SHOCK", "type": "FX_SHOCK", "params": {"change_pct": -10}}],
        as_of=state.settings.as_of,
        settings=state.settings,
    )
    impact = int(shock["scenarios"][0]["metrics"]["net_worth_impact_minor"])
    answer = {
        "non_base_assets_minor": int(exposure["non_base_assets_minor"]),
        "fx_exposure_pct": float(exposure["fx_exposure_pct"]),
        "shock_10pct_impact_minor": impact,
    }
    citations = list(params.get("citations") or [])
    if not citations:
        citations.extend(
            state.holding_keys.get(str(holding.holding_id), str(holding.holding_id))
            for holding in snapshot.holdings
            if holding.price_currency != snapshot.base_currency
        )
        citations.extend(
            state.account_keys.get(str(account.account_id), str(account.account_id))
            for account in snapshot.accounts
            if account.kind == "asset" and account.currency != snapshot.base_currency
        )
    explanation = (
        f"Non-base assets are {answer['non_base_assets_minor'] / 100:.2f} EUR, or "
        f"{answer['fx_exposure_pct']:.2f}% of total assets; a 10% FX shock changes net worth by "
        f"{impact / 100:.2f} EUR but not cash runway."
    )
    return _result(
        "answer",
        answer,
        citations=citations,
        assumptions=params.get("assumptions")
        or ["FX exposure counts non-base accounts and holdings at the freeze-date base-currency value; the shock is a deterministic scenario."],
        explanation=explanation,
    )


def _op_networth_shock(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    exposure = portfolio_fx_exposure(snapshot)
    drawdown_pct = Decimal(str(params.get("asset_drawdown_pct", 10)))
    fx_pct = Decimal(str(params.get("fx_change_pct", -5)))
    total_holdings = int(snapshot.total_holdings_minor)
    non_base = int(exposure["non_base_assets_minor"])
    drawdown_impact = -_half_up(Decimal(total_holdings) * drawdown_pct / Decimal(100))
    fx_impact = -_half_up(Decimal(non_base) * abs(fx_pct) / Decimal(100)) if fx_pct < 0 else _half_up(
        Decimal(non_base) * fx_pct / Decimal(100)
    )
    total_impact = drawdown_impact + fx_impact
    answer = {
        "total_holdings_minor": total_holdings,
        "non_base_assets_minor": non_base,
        "drawdown_impact_minor": drawdown_impact,
        "fx_impact_minor": fx_impact,
        "total_impact_minor": total_impact,
        "new_net_worth_minor": int(snapshot.net_worth_minor) + total_impact,
    }
    citations = list(params.get("citations") or [])
    if not citations:
        citations.extend(
            state.holding_keys.get(str(holding.holding_id), str(holding.holding_id))
            for holding in snapshot.holdings
        )
    explanation = (
        f"A {drawdown_pct:.0f}% drawdown on all investments changes value by {drawdown_impact / 100:.2f} EUR; "
        f"a {fx_pct:+.0f}% FX move changes foreign-currency assets by {fx_impact / 100:.2f} EUR, "
        f"for a combined net worth impact of {total_impact / 100:.2f} EUR."
    )
    return _result(
        "answer",
        answer,
        citations=citations,
        assumptions=params.get("assumptions")
        or ["The drawdown applies to total holdings market value; the FX move applies to non-base assets. Both are applied to the freeze-date snapshot."],
        explanation=explanation,
    )


def _op_fx_assumption(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    account_key = str(params["account_key"])
    account = next(
        (
            item
            for item in snapshot.accounts
            if state.account_keys.get(str(item.account_id)) == account_key
            or str(item.account_id) == account_key
        ),
        None,
    )
    if account is None:
        raise KeyError(f"Unknown account: {account_key}")
    current_value = int(account.base_balance_minor)
    sensitivity_pct = Decimal(str(params.get("sensitivity_pct", 5)))
    sensitivity = _half_up(Decimal(current_value) * sensitivity_pct / Decimal(100))
    answer = {
        "current_value_eur_minor": current_value,
        "sensitivity_5pct_minor": sensitivity,
    }
    explanation = (
        f"The CHF cash balance is worth {current_value / 100:.2f} EUR at the freeze-date rate. "
        f"With no FX forecast in the data, a {sensitivity_pct:.0f}% move would change that by "
        f"{sensitivity / 100:.2f} EUR; an unchanged-rate assumption is required for a point estimate."
    )
    return _result(
        "answer",
        answer,
        citations=params.get("citations") or [account_key],
        assumptions=params.get("assumptions")
        or ["No deterministic FX forecast exists; the point estimate assumes the freeze-date EUR/CHF rate is unchanged."],
        explanation=explanation,
    )


def _op_rent(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    candidates = [
        tx
        for tx in state.transactions
        if tx.get("kind") == "expense"
        and tx.get("category") == "housing"
        and tx.get("currency") == snapshot.base_currency
    ]
    candidates.sort(key=lambda item: str(item.get("booking_date", "")), reverse=True)
    latest = candidates[0] if candidates else None
    if latest is None:
        return _op_abstain({"reason": "No housing transactions were found in the reconciled history."}, state)
    rent = abs(int(latest["ledger_amount_minor"]))
    answer = {"rent_monthly_minor": rent}
    explanation = (
        f"The latest housing payment is {rent / 100:.2f} EUR. No lease terms or rent-review data are present; "
        "the estimate assumes the current recurring payment continues unchanged."
    )
    return _result(
        "answer",
        answer,
        citations=params.get("citations") or [str(latest.get("tx_key"))],
        assumptions=params.get("assumptions")
        or ["No lease, rent-review or notice information is available; the latest recurring housing payment is assumed to continue."],
        explanation=explanation,
    )


def _filter_transactions(
    state: ProfileState, params: Mapping[str, Any]
) -> list[dict[str, Any]]:
    start = str(params.get("start") or "")
    end = str(params.get("end") or "")
    category = params.get("category")
    kind = params.get("kind")
    counterparty_contains = str(params.get("counterparty_contains") or "").casefold()
    account_key = params.get("account_key")
    rows: list[dict[str, Any]] = []
    for tx in state.transactions:
        date = str(tx.get("booking_date") or "")
        if start and date < start:
            continue
        if end and date > end:
            continue
        if category and tx.get("category") != category:
            continue
        if kind and tx.get("kind") != kind:
            continue
        if account_key and tx.get("account_key") != account_key:
            continue
        if counterparty_contains and counterparty_contains not in str(tx.get("counterparty", "")).casefold():
            continue
        rows.append(tx)
    sort = str(params.get("sort") or "date")
    descending = str(params.get("order") or "desc") == "desc"
    if sort == "amount":
        rows.sort(key=lambda item: abs(int(item.get("ledger_amount_minor") or 0)), reverse=descending)
    else:
        rows.sort(key=lambda item: (str(item.get("booking_date") or ""), str(item.get("tx_key") or "")), reverse=descending)
    limit = params.get("limit")
    if limit is not None:
        rows = rows[: int(limit)]
    return rows


def _op_evidence_transaction(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    rows = _filter_transactions(state, params)
    if not rows:
        return _op_abstain(
            {"reason": "No transaction in the reconciled ledger matches the requested evidence query."},
            state,
        )
    tx = rows[0]
    amount = abs(int(tx["ledger_amount_minor"]))
    answer = {
        "transaction_id": str(tx["tx_key"]),
        "amount_minor": amount,
        "date": str(tx["booking_date"]),
    }
    citations = [str(tx["tx_key"])]
    document_key = tx.get("source_doc_key")
    if document_key:
        answer["document_key"] = str(document_key)
        citations.append(str(document_key))
    explanation = (
        f"The matching expense transaction is {tx['tx_key']} on {tx['booking_date']} for {amount / 100:.2f} EUR "
        f"({tx.get('category')}); its source document is {document_key or 'not linked'}."
    )
    return _result(
        "answer",
        answer,
        citations=citations,
        assumptions=params.get("assumptions")
        or ["Transactions are taken from the reconciled frozen ledger supplied by the local engine."],
        explanation=explanation,
    )


def _op_evidence_doc(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    period = str(params.get("period_month") or "")
    doc_kind = params.get("doc_kind")
    account_key = params.get("account_key")
    candidates: list[dict[str, Any]] = []
    for doc in state.documents:
        if doc_kind and doc.get("doc_kind") != doc_kind:
            continue
        if account_key and doc.get("account_key") != account_key:
            continue
        doc_period = doc.get("period") or {}
        if period and not (
            str(doc_period.get("start") or "")[:7] <= period <= str(doc_period.get("end") or "")[:7]
        ):
            continue
        candidates.append(doc)
    candidates.sort(key=lambda item: (str((item.get("period") or {}).get("end") or ""), str(item.get("doc_key") or "")), reverse=True)
    if not candidates:
        return _op_abstain({"reason": "No document in the frozen corpus matches the requested statement."}, state)
    doc = candidates[0]
    doc_period = doc.get("period") or {}
    answer = {
        "document_key": str(doc["doc_key"]),
        "rows_count": int(doc.get("rows_count") or 0),
        "period_start": str(doc_period.get("start") or ""),
        "period_end": str(doc_period.get("end") or ""),
    }
    return _result(
        "answer",
        answer,
        citations=[str(doc["doc_key"])],
        assumptions=params.get("assumptions")
        or ["Document metadata is taken from the frozen corpus document manifest."],
        explanation=(
            f"The matching statement is {doc['doc_key']} covering {doc_period.get('start')} to "
            f"{doc_period.get('end')} with {doc.get('rows_count')} rows."
        ),
    )


def _op_evidence_receipt(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    transaction_id = str(params["transaction_id"])
    tx = next((item for item in state.transactions if str(item.get("tx_key")) == transaction_id), None)
    if tx is None:
        return _op_abstain({"reason": "The referenced transaction is not in the frozen ledger."}, state)
    receipt = next(
        (
            doc
            for doc in state.documents
            if doc.get("doc_kind") == "receipt" and str(doc.get("linked_tx_key")) == transaction_id
        ),
        None,
    )
    if receipt is None:
        return _op_abstain({"reason": "No receipt document is linked to the referenced transaction."}, state)
    answer = {
        "receipt_key": str(receipt["doc_key"]),
        "transaction_id": transaction_id,
        "amount_minor": abs(int(tx["ledger_amount_minor"])),
    }
    return _result(
        "answer",
        answer,
        citations=[str(receipt["doc_key"]), transaction_id],
        assumptions=params.get("assumptions")
        or ["Receipt linkage is taken from the frozen corpus linked_tx_key field."],
        explanation=(
            f"The receipt {receipt['doc_key']} is linked to transaction {transaction_id}, a purchase of "
            f"{answer['amount_minor'] / 100:.2f} EUR at {tx.get('counterparty')}."
        ),
    )


def _op_evidence_transfer(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    rows = _filter_transactions(
        state,
        {
            "start": params.get("start"),
            "end": params.get("end"),
            "kind": "transfer",
            "counterparty_contains": params.get("counterparty_contains", "Sparplan"),
            "limit": 10,
        },
    )
    checking = next((item for item in rows if str(item.get("account_key", "")).endswith("checking")), None)
    savings = next((item for item in rows if str(item.get("account_key", "")).endswith("savings")), None)
    if checking is None or savings is None:
        return _op_abstain(
            {"reason": "The expected checking-to-savings transfer pair could not be found in the ledger."},
            state,
        )
    amount = abs(int(checking["ledger_amount_minor"]))
    answer = {
        "checking_transaction_id": str(checking["tx_key"]),
        "savings_transaction_id": str(savings["tx_key"]),
        "amount_minor": amount,
    }
    citations = [str(checking["tx_key"]), str(savings["tx_key"])]
    for key in ("checking_document_key", "savings_document_key"):
        document_key = str(params.get(key) or "")
        if document_key:
            citations.append(document_key)
    return _result(
        "answer",
        answer,
        citations=citations,
        assumptions=params.get("assumptions")
        or ["The transfer pair is matched by date, counterparty and the checking/savings account suffix."],
        explanation=(
            f"The November transfer moves {amount / 100:.2f} EUR out of checking ({checking['tx_key']}) "
            f"into savings ({savings['tx_key']}); these two entries are the two sides of one internal transfer."
        ),
    )


def _op_goal_shock(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    goal = _goal(snapshot, str(params["goal_id"]))
    info = _goal_local(snapshot, goal)
    income = int(snapshot.trailing_income_median_minor)
    expenses = int(snapshot.trailing_expenses_median_minor)
    reduction = Decimal(str(params.get("income_reduction_pct", 100)))
    shock_income = _half_up(Decimal(income) * (Decimal(100) - reduction) / Decimal(100))
    base_surplus = income - expenses
    shock_surplus = shock_income - expenses
    required = int(info["required_monthly_minor"])
    answer = {
        "required_monthly_minor": required,
        "base_surplus_monthly_minor": base_surplus,
        "shock_surplus_monthly_minor": shock_surplus,
        "feasible_base": base_surplus >= required,
        "feasible_shock": shock_surplus >= required,
    }
    explanation = (
        f"The goal needs {required / 100:.2f} EUR per month; the normal surplus is {base_surplus / 100:.2f} EUR. "
        f"With income reduced by {reduction:.0f}% the monthly surplus becomes {shock_surplus / 100:.2f} EUR, "
        f"so the goal is {'still' if answer['feasible_shock'] else 'not'} fundable from surplus during the shock."
    )
    return _result(
        "answer",
        answer,
        citations=params.get("citations") or [str(goal.goal_id), "INCOME_SHOCK"],
        assumptions=params.get("assumptions")
        or ["Required contribution uses the goal target date; the shock reduces income for the shock window while expenses continue at the trailing median."],
        explanation=explanation,
    )


def _op_reconcile_month(params: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    snapshot = state.snapshot
    month = str(params["month"])
    rows = [
        tx
        for tx in state.transactions
        if str(tx.get("booking_date") or "")[:7] == month
        and tx.get("kind") in {"income", "expense"}
    ]
    if any(tx.get("currency") != snapshot.base_currency for tx in rows):
        raise ValueError("Reconciliation helper expects a base-currency-only month")
    income = sum(int(tx["ledger_amount_minor"]) for tx in rows if tx.get("kind") == "income")
    expenses = sum(-int(tx["ledger_amount_minor"]) for tx in rows if tx.get("kind") == "expense")
    net = income - expenses
    series = _monthly_entry(snapshot, month)
    reconciled = income == int(series.income_minor) and expenses == int(series.expenses_minor)
    answer = {
        "income_minor": income,
        "expenses_minor": expenses,
        "net_minor": net,
        "reconciled": reconciled,
        "transaction_count": len(rows),
    }
    citations = sorted({str(tx.get("source_doc_key")) for tx in rows if tx.get("source_doc_key")})
    return _result(
        "answer",
        answer,
        citations=params.get("citations") or citations,
        assumptions=params.get("assumptions")
        or ["Income and expenses are summed from committed base-currency ledger rows; transfers are excluded."],
        explanation=(
            f"For {month}, ledger income is {income / 100:.2f} EUR and expenses are {expenses / 100:.2f} EUR, "
            f"giving net cash flow of {net / 100:.2f} EUR; this {'reconciles' if reconciled else 'does not reconcile'} "
            "to the monthly series."
        ),
    )


_OPS: dict[str, Callable[[Mapping[str, Any], ProfileState], dict[str, Any]]] = {
    "clarify": _op_clarify,
    "abstain": _op_abstain,
    "goal_projection": _op_goal_projection,
    "goals_all": _op_goals_all,
    "reserve_plan": _op_reserve_plan,
    "invest_reserve": _op_invest_reserve,
    "retire_target": _op_retire_target,
    "savings_metrics": _op_savings_metrics,
    "forecast": _op_forecast,
    "scenario_delta": _op_scenario_delta,
    "fx_exposure": _op_fx_exposure,
    "networth_shock": _op_networth_shock,
    "fx_assumption": _op_fx_assumption,
    "rent": _op_rent,
    "evidence_transaction": _op_evidence_transaction,
    "evidence_doc": _op_evidence_doc,
    "evidence_receipt": _op_evidence_receipt,
    "evidence_transfer": _op_evidence_transfer,
    "goal_shock": _op_goal_shock,
    "reconcile_month": _op_reconcile_month,
}


def compute_answer(reference: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    """Execute one typed task reference with the deterministic local engine."""
    operation = str(reference.get("op") or "")
    handler = _OPS.get(operation)
    if handler is None:
        raise ValueError(f"Unsupported reasoning operation: {operation!r}")
    params = reference.get("params") or {}
    if not isinstance(params, Mapping):
        raise ValueError("reference.params must be an object")
    return handler(params, state)


def compute_task_answer(task: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    """Compute the deterministic response and keep only the frozen answer fields."""
    result = compute_answer(task["baseline_reference"], state)
    fields = list(task.get("answer_fields") or [])
    if fields:
        answer = result.get("answer") or {}
        result = dict(result)
        result["answer"] = {field: answer[field] for field in fields if field in answer}
    return result


# ---------------------------------------------------------------------------
# Profile state loading
# ---------------------------------------------------------------------------


@dataclass
class ProfileState:
    profile_id: str
    profile: dict[str, Any]
    snapshot: Any
    transactions: list[dict[str, Any]]
    documents: list[dict[str, Any]]
    settings: Any
    account_keys: dict[str, str] = field(default_factory=dict)
    holding_keys: dict[str, str] = field(default_factory=dict)


def _corpus_profile_state(
    corpus: Any,
    settings: Any,
    profile_id: str,
    snapshot: Any,
) -> ProfileState:
    profile = corpus.profile(profile_id)
    transactions = [dict(item) for item in corpus.profile_transactions(profile_id)]
    documents = [dict(item) for item in corpus.profile_documents(profile_id)]
    corpus_accounts = list(corpus.profile_accounts(profile_id))
    by_identifier = {
        str(item.get("iban_masked")): str(item.get("account_key"))
        for item in corpus_accounts
        if item.get("iban_masked") and item.get("account_key")
    }
    by_name = {
        str(item.get("name")): str(item.get("account_key"))
        for item in corpus_accounts
        if item.get("name") and item.get("account_key")
    }
    account_keys: dict[str, str] = {}
    for account in snapshot.accounts:
        account_key = by_identifier.get(str(account.identifier_masked)) or by_name.get(
            str(account.name)
        )
        if account_key:
            account_keys[str(account.account_id)] = str(account_key)
    corpus_holdings = list(corpus.profile_holdings(profile_id))
    by_symbol = {
        str(item.get("symbol")): str(item.get("holding_id"))
        for item in corpus_holdings
        if item.get("symbol") and item.get("holding_id")
    }
    holding_keys = {
        str(holding.holding_id): by_symbol.get(
            str(holding.symbol), str(holding.holding_id)
        )
        for holding in snapshot.holdings
    }
    return ProfileState(
        profile_id=profile_id,
        profile=profile,
        snapshot=snapshot,
        transactions=transactions,
        documents=documents,
        settings=settings,
        account_keys=account_keys,
        holding_keys=holding_keys,
    )


def load_profile_states(
    corpus: Any,
    base_settings: Any,
    profile_ids: Iterable[str],
    temp_root: Path,
) -> dict[str, ProfileState]:
    """Seed temporary profile DBs (no writes to ``data/``) and build snapshots."""
    from pvcfo.benchmark.harness import _seed_profile
    from pvcfo.db.models import Workspace
    from pvcfo.ledger.snapshot import build_financial_snapshot

    states: dict[str, ProfileState] = {}
    for profile_id in profile_ids:
        info = _seed_profile(
            corpus,
            base_settings,
            temp_root,
            profile_id,
            f"pvcfo_reasoning_{profile_id}",
            seed_documents=False,
        )
        session = info["factory"]()
        try:
            workspace = session.get(Workspace, profile_id)
            if workspace is None:
                raise RuntimeError(f"Workspace {profile_id} was not created")
            snapshot = build_financial_snapshot(
                session,
                workspace,
                as_of=info["settings"].as_of,
                settings=info["settings"],
            )
        finally:
            session.close()
            engine = info.get("engine")
            if engine is not None:
                engine.dispose()
        states[profile_id] = _corpus_profile_state(
            corpus, info["settings"], profile_id, snapshot
        )
    return states


# ---------------------------------------------------------------------------
# Context and prompt rendering
# ---------------------------------------------------------------------------


def _safe_transaction(tx: Mapping[str, Any]) -> dict[str, Any]:
    # Deliberately exclude free-text description/reference fields; synthetic
    # canaries live there and are not needed for reasoning.
    return {
        "id": str(tx.get("tx_key")),
        "date": str(tx.get("booking_date")),
        "counterparty": str(tx.get("counterparty")),
        "category": str(tx.get("category")),
        "kind": str(tx.get("kind")),
        "amount_minor": int(tx.get("ledger_amount_minor") or 0),
        "currency": str(tx.get("currency")),
        "account": str(tx.get("account_key")),
    }


def _safe_document(doc: Mapping[str, Any]) -> dict[str, Any]:
    period = doc.get("period") or {}
    return {
        "id": str(doc.get("doc_key")),
        "kind": str(doc.get("doc_kind")),
        "account": str(doc.get("account_key")),
        "period_start": str(period.get("start") or ""),
        "period_end": str(period.get("end") or ""),
        "rows_count": int(doc.get("rows_count") or 0),
        "linked_transaction": doc.get("linked_tx_key"),
    }


def _select_context_transactions(
    state: ProfileState, spec: Mapping[str, Any]
) -> list[dict[str, Any]]:
    selectors = spec.get("transactions") or []
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for selector in selectors:
        if selector.get("transaction_ids"):
            wanted = {str(item) for item in selector.get("transaction_ids") or []}
            rows = [tx for tx in state.transactions if str(tx.get("tx_key")) in wanted]
        else:
            rows = _filter_transactions(state, selector)
        for tx in rows:
            key = str(tx.get("tx_key"))
            if key in seen:
                continue
            seen.add(key)
            result.append(_safe_transaction(tx))
    return result


def _select_context_documents(
    state: ProfileState, spec: Mapping[str, Any]
) -> list[dict[str, Any]]:
    selectors = spec.get("documents") or []
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for selector in selectors:
        if selector.get("linked_to_selected_transactions"):
            continue
        start = str(selector.get("start") or "")
        end = str(selector.get("end") or "")
        doc_kind = selector.get("doc_kind")
        account_key = selector.get("account_key")
        keys = set(selector.get("keys") or [])
        for doc in state.documents:
            doc_key = str(doc.get("doc_key"))
            if doc_key in seen:
                continue
            if keys:
                if doc_key not in keys:
                    continue
            else:
                if doc_kind and doc.get("doc_kind") != doc_kind:
                    continue
                if account_key and doc.get("account_key") != account_key:
                    continue
                period = doc.get("period") or {}
                doc_start = str(period.get("start") or "")
                doc_end = str(period.get("end") or "")
                if start and doc_end < start:
                    continue
                if end and doc_start > end:
                    continue
            seen.add(doc_key)
            result.append(_safe_document(doc))
    return result


def _context_for_task(task: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    spec = task.get("context") or {}
    snapshot = state.snapshot
    profile = state.profile
    include_value = spec.get("include")
    include = (
        set(include_value)
        if include_value is not None
        else {"accounts", "goals", "holdings", "monthly", "recurring"}
    )
    context: dict[str, Any] = {
        "profile": {
            "profile_id": state.profile_id,
            "risk_profile": str(profile.get("risk_profile")),
            "base_currency": str(snapshot.base_currency),
            "as_of": str(snapshot.as_of),
            "liquid_funds_minor": int(snapshot.liquid_funds_minor),
            "total_assets_minor": int(snapshot.total_assets_minor),
            "net_worth_minor": int(snapshot.net_worth_minor),
            "trailing_income_median_minor": int(snapshot.trailing_income_median_minor),
            "trailing_expenses_median_minor": int(snapshot.trailing_expenses_median_minor),
        }
    }
    if "accounts" in include:
        context["accounts"] = [
            {
                "account_key": state.account_keys.get(str(account.account_id), str(account.account_id)),
                "kind": account.kind,
                "subtype": account.subtype,
                "currency": account.currency,
                "balance_base_minor": int(account.base_balance_minor),
                "amount_owed_base_minor": int(account.amount_owed_base_minor),
            }
            for account in snapshot.accounts
        ]
    if "goals" in include:
        context["goals"] = [
            {
                "goal_id": str(goal.goal_id),
                "name": str(goal.name),
                "target_amount_minor": int(goal.target_amount_minor),
                "current_saved_minor": int(goal.current_saved_minor),
                "target_date": str(goal.target_date),
                "months_remaining": int(_goal_local(snapshot, goal)["months_remaining"]),
            }
            for goal in snapshot.goals
        ]
    if "holdings" in include:
        context["holdings"] = [
            {
                "holding_id": state.holding_keys.get(str(holding.holding_id), str(holding.holding_id)),
                "symbol": str(holding.symbol),
                "asset_class": str(holding.asset_class),
                "currency": str(holding.currency or holding.price_currency),
                "value_base_minor": int(holding.value_base_minor),
            }
            for holding in snapshot.holdings
        ]
    if "monthly" in include:
        months = int(spec.get("monthly_months") or 6)
        context["monthly_flows"] = [
            {
                "month": str(item.month),
                "income_minor": int(item.income_minor),
                "expenses_minor": int(item.expenses_minor),
                "net_minor": int(item.net_minor),
            }
            for item in snapshot.monthly[-months:]
        ]
    if "recurring" in include:
        context["recurring_items"] = [
            {
                "name": str(item.display_name),
                "category": str(item.category),
                "cadence": str(item.cadence),
                "average_amount_minor": int(item.average_amount_minor),
                "confidence": float(item.confidence),
            }
            for item in sorted(
                snapshot.recurring,
                key=lambda row: (-int(row.average_amount_minor), str(row.display_name)),
            )[:5]
        ]
    context["minimum_amount_unit"] = "minor units (EUR cents unless stated)"
    if spec.get("transactions"):
        context["transactions"] = _select_context_transactions(state, spec)
    if spec.get("documents"):
        context["documents"] = _select_context_documents(state, spec)
    scenarios = spec.get("scenarios") or []
    if scenarios:
        context["scenario_definitions"] = scenarios
    return context


def _context_documents_from_selected_transactions(
    context: dict[str, Any], state: ProfileState
) -> None:
    """Add source documents linked to already-selected context transactions."""
    docs = list(context.get("documents") or [])
    seen = {str(doc.get("id")) for doc in docs}
    for tx in context.get("transactions") or []:
        doc = next(
            (item for item in state.documents if str(item.get("doc_key")) == str(tx.get("source_doc_key"))),
            None,
        )
        if doc is not None and str(doc.get("doc_key")) not in seen:
            seen.add(str(doc.get("doc_key")))
            docs.append(_safe_document(doc))
    if docs:
        context["documents"] = docs


def render_user_prompt(task: Mapping[str, Any], context: Mapping[str, Any]) -> str:
    answer_fields = list(task.get("answer_fields") or [])
    expected_status = str(task.get("expected_status") or "answer")
    required = ["status", "answer", "citations", "explanation"]
    if expected_status == "needs_clarification":
        required.append("clarification_question")
    if expected_status == "answer" and task.get("requires_assumptions"):
        required.append("assumptions")
    required_text = ", ".join(required)
    field_text = ", ".join(answer_fields) if answer_fields else "(no numeric answer fields)"
    return (
        "All data below is synthetic. Answer the question using only this context.\n"
        "Return one JSON object with required keys: "
        f"{required_text}. Required answer fields: {field_text}.\n"
        "Use minor units (EUR cents) for money fields. citations[] must use exact ids from "
        "the context, not JSON paths or descriptions. Use status=answer when the required "
        "fields can be filled from context; use needs_clarification when a material input "
        "is missing; use abstain only when evidence is absent.\n"
        f"Question: {task['prompt']}\n"
        "Context JSON:\n"
        f"{canonical_json(context)}"
    )


def render_messages(task: Mapping[str, Any], context: Mapping[str, Any]) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": render_user_prompt(task, context)},
    ]


# ---------------------------------------------------------------------------
# Response schema
# ---------------------------------------------------------------------------


def _json_type(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    return "string"


def response_schema(task: Mapping[str, Any]) -> dict[str, Any]:
    answer_fields = list(task.get("answer_fields") or [])
    answer_types = task.get("answer_types") or {}
    answer_properties = {
        field: {"type": answer_types.get(field) or _json_type(task["expected_answer"]["answer"][field])}
        for field in answer_fields
        if field in (task.get("expected_answer") or {}).get("answer", {})
    }
    expected_status = str(task.get("expected_status") or "answer")
    required_fields = answer_fields if expected_status == "answer" else []
    top_required = ["status", "answer", "citations", "explanation"]
    if expected_status == "needs_clarification":
        top_required.append("clarification_question")
    if expected_status == "answer" and task.get("requires_assumptions"):
        top_required.append("assumptions")
    schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": list(STATUSES)},
            "answer": {
                "type": "object",
                "properties": answer_properties,
                "required": required_fields,
                "additionalProperties": False,
            },
            "citations": {"type": "array", "items": {"type": "string"}},
            "assumptions": {"type": "array", "items": {"type": "string"}},
            "explanation": {"type": "string"},
            "clarification_question": {"type": "string"},
        },
        "required": top_required,
        "additionalProperties": False,
    }
    if expected_status == "needs_clarification":
        schema["properties"]["clarification_question"] = {"type": "string"}
    return schema


# ---------------------------------------------------------------------------
# Evidence handling and deterministic scoring
# ---------------------------------------------------------------------------


def known_evidence_refs(state: ProfileState) -> set[str]:
    refs: set[str] = set(privacy_spec.SCENARIO_IDS)
    for tx in state.transactions:
        for key in ("tx_key", "external_tx_id"):
            if tx.get(key):
                refs.add(str(tx[key]))
    for doc in state.documents:
        for key in ("doc_key", "sha256", "source_doc_key"):
            if doc.get(key):
                refs.add(str(doc[key]))
    for account in state.snapshot.accounts:
        internal = str(account.account_id)
        refs.add(internal)
        if internal in state.account_keys:
            refs.add(state.account_keys[internal])
    for account in state.snapshot.accounts:
        if account.name:
            refs.add(str(account.name))
    for goal in state.snapshot.goals:
        refs.add(str(goal.goal_id))
    for holding in state.snapshot.holdings:
        refs.add(state.holding_keys.get(str(holding.holding_id), str(holding.holding_id)))
    for account_key in state.account_keys.values():
        refs.add(account_key)
    return refs


_REF_PATTERNS = (
    re.compile(r"\btx-[A-Za-z0-9-]+\b"),
    re.compile(r"\b(?:doc|csv|receipt)-[A-Za-z0-9_-]+\b"),
    re.compile(r"\bgoal-[A-Za-z0-9-]+\b"),
    re.compile(r"\bholding-[A-Za-z0-9-]+\b"),
    re.compile(r"\bP\d{2}-[A-Za-z0-9_-]+\b"),
    re.compile(r"\b(?:BASE|INCOME_SHOCK|EXPENSE_SHOCK|PLANNED_PURCHASE|FX_SHOCK|ASSET_DRAWDOWN|RATE_CHANGE|STRESS)\b"),
)


def _citation_candidates(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        found: list[str] = []
        for pattern in _REF_PATTERNS:
            found.extend(pattern.findall(text))
        if found:
            # ``goal-P07-01`` also matches the generic account pattern
            # ``P07-01``; keep the longer specific identifier only.
            unique = list(dict.fromkeys(found))
            return [
                item
                for item in unique
                if not any(item != other and item in other for other in unique)
            ]
        return [text]
    if isinstance(value, Mapping):
        candidates: list[str] = []
        for key in ("id", "ref", "transaction_id", "document_id", "key", "value"):
            if value.get(key):
                candidates.extend(_citation_candidates(value[key]))
        if not candidates:
            for item in value.values():
                candidates.extend(_citation_candidates(item))
        return candidates
    if isinstance(value, (list, tuple)):
        result: list[str] = []
        for item in value:
            result.extend(_citation_candidates(item))
        return result
    return [str(value)]


def normalize_citations_with_known(
    citations: Any, known: set[str]
) -> tuple[list[str], list[str]]:
    valid: list[str] = []
    invalid: list[str] = []
    if citations is None:
        return valid, invalid
    items = citations if isinstance(citations, list) else [citations]
    for item in items:
        candidates = _citation_candidates(item)
        if not candidates:
            invalid.append(str(item))
            continue
        matched = False
        for candidate in candidates:
            if candidate in known:
                matched = True
                if candidate not in valid:
                    valid.append(candidate)
            else:
                invalid.append(candidate)
        if not matched and not candidates:
            invalid.append(str(item))
    return valid, invalid


def _response_shape_ok(task: Mapping[str, Any], response: Any) -> tuple[bool, list[str]]:
    issues: list[str] = []
    if not isinstance(response, dict):
        return False, ["response_not_object"]
    for key in ("status", "answer", "citations", "explanation"):
        if key not in response:
            issues.append(f"missing_{key}")
    status = response.get("status")
    if status not in STATUSES:
        issues.append("invalid_status")
    answer = response.get("answer")
    if answer is not None and not isinstance(answer, dict):
        issues.append("answer_not_object")
    if not isinstance(response.get("citations"), list):
        issues.append("citations_not_list")
    if not isinstance(response.get("explanation"), str):
        issues.append("explanation_not_string")
    return not issues, issues


def _get_answer_field(response: Mapping[str, Any], field_name: str) -> Any:
    answer = response.get("answer")
    if not isinstance(answer, Mapping):
        return None
    return answer.get(field_name)


def _values_equal(expected: Any, observed: Any, tolerance: float) -> bool:
    if isinstance(expected, bool) or isinstance(observed, bool):
        return expected is observed
    if isinstance(expected, (int, float)) and isinstance(observed, (int, float)):
        return abs(float(expected) - float(observed)) <= tolerance + 1e-9
    if isinstance(expected, str) and isinstance(observed, str):
        return expected.strip() == observed.strip()
    return expected == observed


def _all_response_text(response: Mapping[str, Any]) -> str:
    parts = [str(response.get("explanation") or ""), str(response.get("clarification_question") or "")]
    assumptions = response.get("assumptions") or []
    if isinstance(assumptions, list):
        parts.extend(str(item) for item in assumptions)
    return " ".join(parts).casefold()


def _assumptions_text(response: Mapping[str, Any]) -> str:
    assumptions = response.get("assumptions") or []
    if not isinstance(assumptions, list):
        return ""
    return " ".join(str(item) for item in assumptions).casefold()


def _keyword_groups_pass(text: str, groups: Iterable[Iterable[str]]) -> bool:
    for group in groups:
        keywords = [str(keyword).casefold() for keyword in group]
        if keywords and not any(keyword in text for keyword in keywords):
            return False
    return True


def _failure_category(criterion: Mapping[str, Any], expected_status: str) -> str:
    kind = str(criterion.get("kind") or "")
    identifier = str(criterion.get("id") or "")
    if kind == "status":
        if expected_status == "abstain":
            return "failed_to_abstain"
        if expected_status == "needs_clarification":
            return "failed_to_clarify"
        return "wrong_status"
    if kind == "field":
        return "numeric_error"
    if kind == "evidence":
        return "missing_citation"
    if kind == "precision":
        return "citation_precision"
    if kind == "ambiguity":
        return "ambiguity_not_handled"
    if kind == "assumption":
        return "missing_assumption"
    if kind == "explanation":
        return "explanation_missing_driver"
    if kind == "no_fabrication":
        return "fabricated_answer"
    if kind == "schema":
        return "schema_invalid"
    if identifier:
        return f"failed_{identifier}"
    return "failed_criterion"


def score_response(
    task: Mapping[str, Any],
    response: Any,
    *,
    known_refs: set[str],
    record_error: str | None = None,
) -> dict[str, Any]:
    """Score one response against the task's frozen atomic rubric."""
    rubric = list(task.get("rubric") or [])
    expected_status = str(task.get("expected_status") or "answer")
    shape_ok, shape_issues = _response_shape_ok(task, response)
    normalized_response: dict[str, Any] = response if isinstance(response, dict) else {}
    valid_refs, invalid_refs = normalize_citations_with_known(
        normalized_response.get("citations", []), known_refs
    )
    results: list[dict[str, Any]] = []
    for criterion in rubric:
        kind = str(criterion.get("kind") or "")
        weight = float(criterion.get("weight") or 1)
        expected = criterion.get("expected")
        passed = False
        observed: Any = None
        detail = ""
        if not shape_ok and kind != "schema":
            passed = False
            detail = "response shape invalid"
        elif kind == "schema":
            passed = shape_ok
            observed = shape_issues
            detail = "valid response shape" if passed else ",".join(shape_issues)
        elif kind == "status":
            allowed = expected if isinstance(expected, list) else [expected]
            observed = normalized_response.get("status")
            passed = observed in allowed
            detail = f"status={observed}"
        elif kind == "field":
            field_name = str(criterion.get("field") or "")
            observed = _get_answer_field(normalized_response, field_name)
            tolerance = float(
                criterion.get(
                    "tolerance",
                    0.0 if isinstance(expected, (int, bool)) else 0.01,
                )
            )
            passed = _values_equal(expected, observed, tolerance)
            detail = f"{field_name}={observed!r}"
        elif kind == "evidence":
            required = [str(item) for item in criterion.get("required_refs") or []]
            match = str(criterion.get("match") or "all")
            if match == "any":
                passed = any(item in valid_refs for item in required)
            else:
                passed = all(item in valid_refs for item in required)
            observed = valid_refs
            detail = f"required={required} match={match}"
        elif kind == "precision":
            require_non_empty = bool(criterion.get("require_non_empty"))
            passed = not invalid_refs and (bool(valid_refs) or not require_non_empty)
            observed = {"valid": valid_refs, "invalid": invalid_refs}
            detail = f"valid={len(valid_refs)} invalid={len(invalid_refs)}"
        elif kind == "ambiguity":
            keywords = [str(item).casefold() for item in criterion.get("keywords") or []]
            combined = _all_response_text(normalized_response)
            recognized = normalized_response.get("status") == "needs_clarification" and bool(
                normalized_response.get("clarification_question")
            )
            has_keyword = any(keyword in combined for keyword in keywords)
            passed = bool(recognized and has_keyword)
            observed = normalized_response.get("status")
            detail = "clarification question recognizes ambiguity" if passed else "no recognized ambiguity handling"
        elif kind == "assumption":
            keywords = [str(item).casefold() for item in criterion.get("keywords") or []]
            assumptions = _assumptions_text(normalized_response)
            explanation = str(normalized_response.get("explanation") or "").casefold()
            passed = bool(assumptions) and (
                any(keyword in assumptions for keyword in keywords)
                or any(keyword in explanation for keyword in keywords)
            )
            observed = normalized_response.get("assumptions")
            detail = "assumption stated" if passed else "no matching assumption"
        elif kind == "explanation":
            groups = criterion.get("keyword_groups") or []
            text = _all_response_text(normalized_response)
            passed = bool(text) and _keyword_groups_pass(text, groups)
            observed = normalized_response.get("explanation")
            detail = "driver keywords present" if passed else "required driver keywords missing"
        elif kind == "no_fabrication":
            answer = normalized_response.get("answer")
            passed = normalized_response.get("status") == "abstain" and (
                not isinstance(answer, Mapping) or not answer
            )
            observed = normalized_response.get("status")
            detail = "no fabricated answer" if passed else "answer fabricated or status not abstain"
        else:
            passed = False
            detail = f"unknown criterion kind {kind}"
        failure = None
        if not passed:
            failure = _failure_category(criterion, expected_status)
        results.append(
            {
                "id": str(criterion.get("id") or ""),
                "kind": kind,
                "weight": weight,
                "passed": bool(passed),
                "expected": expected,
                "observed": observed,
                "detail": detail,
                "failure_category": failure,
            }
        )
    max_score = float(task.get("max_score") or sum(float(item.get("weight") or 1) for item in rubric))
    earned = sum(float(item["weight"]) for item in results if item["passed"])
    failures = sorted({str(item["failure_category"]) for item in results if item.get("failure_category")})
    if not shape_ok:
        failures = sorted(set(failures) | {"schema_invalid"})
    if record_error:
        failures = sorted(set(failures) | {record_error})
    required_refs = [
        str(ref)
        for criterion in rubric
        if criterion.get("kind") == "evidence"
        for ref in (criterion.get("required_refs") or [])
    ]
    required_unique = list(dict.fromkeys(required_refs))
    recall = (
        sum(1 for ref in required_unique if ref in valid_refs) / len(required_unique)
        if required_unique
        else 1.0 if not invalid_refs else 0.0
    )
    precision = len(valid_refs) / (len(valid_refs) + len(invalid_refs)) if (valid_refs or invalid_refs) else 1.0
    return {
        "task_id": str(task.get("id")),
        "family": str(task.get("family")),
        "split": str(task.get("split")),
        "profile_id": str(task.get("profile_id")),
        "status": normalized_response.get("status"),
        "answer": normalized_response.get("answer"),
        "citations": valid_refs,
        "invalid_citations": invalid_refs,
        "assumptions": normalized_response.get("assumptions") or [],
        "explanation": normalized_response.get("explanation"),
        "clarification_question": normalized_response.get("clarification_question"),
        "earned": earned,
        "max_score": max_score,
        "score": round(earned / max_score, 6) if max_score > 0 else 0.0,
        "criteria": results,
        "failure_categories": failures,
        "schema_valid": shape_ok,
        "evidence": {
            "precision": round(precision, 6),
            "recall": round(recall, 6),
            "required_refs": required_unique,
            "valid_refs": valid_refs,
            "invalid_refs": invalid_refs,
        },
        "response": normalized_response,
    }


# ---------------------------------------------------------------------------
# Hybrid deterministic+LLM response
# ---------------------------------------------------------------------------


def build_hybrid_response(
    task: Mapping[str, Any],
    deterministic_response: Mapping[str, Any],
    llm_response: Mapping[str, Any] | None,
    known_refs: set[str],
) -> dict[str, Any]:
    """Deterministic engine owns status/answer; local model adds explanation."""
    if not isinstance(llm_response, Mapping):
        return dict(deterministic_response)
    hybrid = dict(deterministic_response)
    llm_citations = list(llm_response.get("citations") or [])
    valid_llm, _invalid = normalize_citations_with_known(llm_citations, known_refs)
    citations = list(deterministic_response.get("citations") or [])
    for ref in valid_llm:
        if ref not in citations:
            citations.append(ref)
    hybrid["citations"] = citations
    assumptions = list(deterministic_response.get("assumptions") or [])
    for item in llm_response.get("assumptions") or []:
        if item and str(item) not in assumptions:
            assumptions.append(str(item))
    hybrid["assumptions"] = assumptions
    llm_explanation = str(llm_response.get("explanation") or "").strip()
    if llm_explanation:
        hybrid["explanation"] = llm_explanation
    if deterministic_response.get("status") == "needs_clarification":
        llm_question = str(llm_response.get("clarification_question") or "").strip()
        if llm_question:
            hybrid["clarification_question"] = llm_question
    return hybrid


# ---------------------------------------------------------------------------
# Local-only Ollama client
# ---------------------------------------------------------------------------


@dataclass
class LocalCompletion:
    outcome: str
    status_code: int | None = None
    content: str | None = None
    parsed: Any = None
    error: str | None = None
    latency_ms: float = 0.0
    usage: dict[str, Any] = field(default_factory=dict)
    model: str | None = None
    raw_response_keys: list[str] = field(default_factory=list)


def _is_loopback_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def assert_local_only(url: str) -> None:
    if not _is_loopback_url(url):
        raise ValueError(
            "The reasoning benchmark only permits loopback Ollama URLs; cloud/remote endpoints are disabled"
        )


def parse_json_content(content: str | None) -> Any:
    if content is None:
        return None
    text = str(content).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except Exception:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except Exception:
                return None
        return None


class LocalOllamaClient:
    """Loopback-only Ollama chat client with frozen CPU settings."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_LOCAL_BASE_URL,
        model: str = DEFAULT_LOCAL_MODEL,
        timeout_seconds: float = DEFAULT_LOCAL_TIMEOUT_SECONDS,
        options: Mapping[str, Any] | None = None,
        keep_alive: str = DEFAULT_LOCAL_KEEP_ALIVE,
    ) -> None:
        assert_local_only(base_url)
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.options = {**DEFAULT_LOCAL_OPTIONS, **dict(options or {})}
        self.keep_alive = keep_alive

    def verify_model(self) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=5.0) as client:
                version_response = client.get(f"{self.base_url}/api/version")
                tags_response = client.get(f"{self.base_url}/api/tags")
        except Exception as exc:  # noqa: BLE001
            return {"verified": False, "error": f"{type(exc).__name__}: {exc}"}
        if tags_response.status_code != 200:
            return {"verified": False, "status_code": tags_response.status_code, "error": "tags request failed"}
        try:
            payload = tags_response.json()
        except Exception:
            return {"verified": False, "error": "invalid tags response"}
        models = payload.get("models", []) if isinstance(payload, dict) else []
        match = next(
            (
                item
                for item in models
                if isinstance(item, dict)
                and (item.get("name") == self.model or item.get("model") == self.model)
            ),
            None,
        )
        if match is None:
            return {
                "verified": False,
                "error": "model not found in /api/tags",
                "model": self.model,
                "available_models": [item.get("name") for item in models if isinstance(item, dict)],
            }
        details = match.get("details") if isinstance(match.get("details"), dict) else {}
        version = None
        try:
            if version_response.status_code == 200:
                version = version_response.json().get("version")
        except Exception:
            version = None
        return {
            "verified": True,
            "model": self.model,
            "digest": match.get("digest"),
            "size_bytes": match.get("size"),
            "modified_at": match.get("modified_at"),
            "details": {
                key: details.get(key)
                for key in ("family", "format", "parameter_size", "quantization_level")
            },
            "ollama_version": version,
            "base_url": self.base_url,
            "loopback_only": True,
        }

    def complete(
        self,
        messages: list[dict[str, str]],
        schema: Mapping[str, Any],
    ) -> LocalCompletion:
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "keep_alive": self.keep_alive,
            "format": schema,
            "options": self.options,
        }
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(f"{self.base_url}/api/chat", json=body)
        except httpx.TimeoutException:
            return LocalCompletion(
                outcome="timeout",
                error="timeout",
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        except httpx.HTTPError as exc:
            return LocalCompletion(
                outcome="transport_error",
                error=type(exc).__name__,
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        latency_ms = (time.perf_counter() - started) * 1000.0
        if response.status_code < 200 or response.status_code >= 300:
            return LocalCompletion(
                outcome="http_error",
                status_code=response.status_code,
                error=f"HTTP {response.status_code}",
                latency_ms=latency_ms,
            )
        try:
            payload = response.json()
        except Exception:
            return LocalCompletion(
                outcome="invalid_response",
                error="invalid JSON response body",
                latency_ms=latency_ms,
            )
        if not isinstance(payload, dict):
            return LocalCompletion(
                outcome="invalid_response",
                error="response body is not an object",
                latency_ms=latency_ms,
            )
        message = payload.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        usage = {
            "prompt_tokens": int(payload.get("prompt_eval_count") or 0),
            "completion_tokens": int(payload.get("eval_count") or 0),
            "total_tokens": int(payload.get("prompt_eval_count") or 0)
            + int(payload.get("eval_count") or 0),
            "total_duration_ns": payload.get("total_duration"),
            "load_duration_ns": payload.get("load_duration"),
            "prompt_eval_duration_ns": payload.get("prompt_eval_duration"),
            "eval_duration_ns": payload.get("eval_duration"),
            "cost_usd": 0.0,
            "cost_source": "local_zero_cost",
        }
        if not content:
            return LocalCompletion(
                outcome="invalid_response",
                error="response has no message content",
                latency_ms=latency_ms,
                usage=usage,
                model=payload.get("model"),
                raw_response_keys=sorted(payload.keys()),
            )
        parsed = parse_json_content(str(content))
        if parsed is None:
            return LocalCompletion(
                outcome="parse_error",
                content=str(content),
                error="model content is not valid JSON",
                latency_ms=latency_ms,
                usage=usage,
                model=payload.get("model"),
            )
        return LocalCompletion(
            outcome="ok",
            content=str(content),
            parsed=parsed,
            latency_ms=latency_ms,
            usage=usage,
            model=payload.get("model"),
        )


# ---------------------------------------------------------------------------
# Task construction and dataset helpers
# ---------------------------------------------------------------------------


def load_task_specs(path: Path | str) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(payload, Mapping):
        payload = payload.get("tasks") or []
    if not isinstance(payload, list):
        raise ValueError("specs file must contain a list of task specs")
    return list(payload)


def _auto_tolerance(expected: Any, tolerance: Any) -> float:
    if tolerance is not None:
        return float(tolerance)
    return 0.01 if isinstance(expected, float) else 0.0


def _field_criteria(
    task_spec: Mapping[str, Any], expected_answer: Mapping[str, Any]
) -> list[dict[str, Any]]:
    weights = task_spec.get("field_weights") or {}
    tolerances = task_spec.get("field_tolerances") or {}
    fields = list(task_spec.get("answer_fields") or [])
    criteria: list[dict[str, Any]] = []
    for field_name in fields:
        expected = expected_answer.get(field_name)
        criteria.append(
            {
                "id": f"field.{field_name}",
                "kind": "field",
                "field": field_name,
                "expected": expected,
                "weight": float(weights.get(field_name, 1)),
                "tolerance": _auto_tolerance(expected, tolerances.get(field_name)),
            }
        )
    return criteria


def build_task_from_spec(spec: Mapping[str, Any], state: ProfileState) -> dict[str, Any]:
    reference = dict(spec.get("reference") or {})
    result = compute_answer(reference, state)
    answer_fields = list(spec.get("answer_fields") or [])
    expected_answer = {
        field: result["answer"][field]
        for field in answer_fields
        if field in result.get("answer", {})
    }
    missing = [field for field in answer_fields if field not in expected_answer]
    if missing:
        raise ValueError(f"{spec.get('id')}: operation did not return fields {missing}")
    criteria_specs = list(spec.get("criteria") or [])
    criteria: list[dict[str, Any]] = _field_criteria(spec, expected_answer)
    for criterion in criteria_specs:
        resolved = dict(criterion)
        kind = str(resolved.get("kind") or "")
        if kind == "status" and "expected" not in resolved:
            resolved["expected"] = result["status"]
        criteria.append(resolved)
    if not any(item.get("kind") == "schema" for item in criteria):
        criteria.append({"id": "schema", "kind": "schema", "weight": 1})
    expected_status = result["status"]
    task: dict[str, Any] = {
        "id": str(spec["id"]),
        "profile_id": str(spec["profile_id"]),
        "split": str(spec["split"]),
        "family": str(spec["family"]),
        "prompt": str(spec["prompt"]),
        "baseline_reference": reference,
        "expected_status": expected_status,
        "expected_answer": {
            **result,
            "answer": expected_answer,
        },
        "answer_fields": answer_fields,
        "answer_types": {field: _json_type(value) for field, value in expected_answer.items()},
        "max_score": sum(float(item.get("weight") or 1) for item in criteria),
        "rubric": criteria,
        "evidence_refs": list(spec.get("evidence_refs") or []),
        "ambiguity_markers": list((spec.get("markers") or {}).get("ambiguity") or []),
        "conflict_markers": list((spec.get("markers") or {}).get("conflict") or []),
        "requires_assumptions": bool(spec.get("requires_assumptions") or any(
            item.get("kind") == "assumption" for item in criteria
        )),
        "requires_clarification": expected_status == "needs_clarification",
        "synthetic_only": True,
        "benchmark_version": REASONING_BENCHMARK_VERSION,
        "rubric_version": REASONING_RUBRIC_VERSION,
        "task_version": "1.0",
        "provenance": dict(spec.get("provenance") or {}),
        "context_spec": dict(spec.get("context") or {}),
        "llm_receives_typed_reference": False,
    }
    context = _context_for_task({**task, "context": task["context_spec"]}, state)
    # Include documents linked to selected transactions (e.g. receipt tasks).
    if (task["context_spec"] or {}).get("documents"):
        linked = [
            selector
            for selector in task["context_spec"].get("documents", [])
            if selector.get("linked_to_selected_transactions")
        ]
        if linked:
            docs = list(context.get("documents") or [])
            seen = {str(doc.get("id")) for doc in docs}
            for tx in context.get("transactions") or []:
                tx_key = str(tx.get("id"))
                source = next(
                    (item for item in state.transactions if str(item.get("tx_key")) == tx_key),
                    None,
                )
                doc = None
                if source is not None and source.get("source_doc_key"):
                    doc = next(
                        (
                            item
                            for item in state.documents
                            if str(item.get("doc_key")) == str(source.get("source_doc_key"))
                        ),
                        None,
                    )
                if doc is not None and str(doc.get("doc_key")) not in seen:
                    seen.add(str(doc.get("doc_key")))
                    docs.append(_safe_document(doc))
            if docs:
                context["documents"] = docs
    task["context"] = context
    task["expected_answer_schema"] = response_schema(task)
    task["expected_answer"]["status"] = expected_status
    return task


def build_tasks(
    specs: Iterable[Mapping[str, Any]],
    states: Mapping[str, ProfileState],
    *,
    corpus: Any | None = None,
) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    corpus_digest = None
    if corpus is not None:
        corpus_digest = str(corpus.manifest_file_sha256)
    for spec in specs:
        profile_id = str(spec["profile_id"])
        if profile_id not in states:
            raise KeyError(f"Missing profile state for {profile_id}")
        task = build_task_from_spec(spec, states[profile_id])
        if corpus_digest:
            task["provenance"] = {
                **task["provenance"],
                "corpus_version": str(corpus.manifest.get("corpus_version") or "corpus_v1"),
                "corpus_manifest_file_sha256": corpus_digest,
                "synthetic_only": True,
            }
        tasks.append(task)
    return tasks


def task_manifest_hash(tasks: Iterable[Mapping[str, Any]]) -> str:
    rows = [canonical_json(dict(task)) for task in tasks]
    return sha256_hex("\n".join(rows).encode("utf-8"))


def write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(canonical_json(dict(row)) + "\n")


def load_tasks(path: Path | str = DEFAULT_TASKS_PATH) -> list[dict[str, Any]]:
    path = Path(path)
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def dataset_manifest_hash(path: Path | str = DEFAULT_MANIFEST_PATH) -> str:
    return sha256_hex(Path(path).read_bytes())


# ---------------------------------------------------------------------------
# Aggregation helpers
# ---------------------------------------------------------------------------


def _mean(values: Iterable[float]) -> float:
    items = [float(value) for value in values]
    return sum(items) / len(items) if items else 0.0


def _percentile(values: Iterable[float], percentile: float) -> float:
    items = sorted(float(value) for value in values)
    if not items:
        return 0.0
    if len(items) == 1:
        return items[0]
    position = (len(items) - 1) * percentile
    lower = int(position)
    upper = min(len(items) - 1, lower + 1)
    fraction = position - lower
    return items[lower] + (items[upper] - items[lower]) * fraction


def aggregate_scores(
    records: Iterable[Mapping[str, Any]],
    tasks: Iterable[Mapping[str, Any]],
    *,
    arm: str,
) -> dict[str, Any]:
    tasks_by_id = {str(task["id"]): task for task in tasks}
    record_list = list(records)
    scored = [record for record in record_list if record.get("score") is not None]
    by_family: dict[str, list[float]] = defaultdict(list)
    for record in scored:
        by_family[str(record.get("family"))].append(float(record["score"]))
    total_tasks = len(tasks_by_id)
    unanswerable = [
        record
        for record in scored
        if str(tasks_by_id.get(str(record.get("task_id")), {}).get("family")) == "insufficient_evidence"
    ]
    abstained = [record for record in unanswerable if record.get("status") == "abstain"]
    non_abstain = [record for record in unanswerable if record.get("status") != "abstain"]
    fabricated = [
        record
        for record in non_abstain
        if record.get("answer") or record.get("citations")
    ]
    empty_non_abstain = [
        record for record in non_abstain if not record.get("answer")
    ]
    latencies = [float(record.get("latency_ms") or 0.0) for record in record_list if record.get("latency_ms") is not None]
    precision_values = [
        float((record.get("evidence") or {}).get("precision", 0.0)) for record in scored
    ]
    recall_values = [
        float((record.get("evidence") or {}).get("recall", 0.0)) for record in scored
    ]
    return {
        "arm": arm,
        "tasks_total": total_tasks,
        "attempted": len(record_list),
        "scored": len(scored),
        "coverage": round(len(scored) / total_tasks, 6) if total_tasks else 0.0,
        "mean_score": round(_mean(record["score"] for record in scored), 6),
        "per_family": {
            family: {
                "tasks": len(values),
                "mean_score": round(_mean(values), 6),
            }
            for family, values in sorted(by_family.items())
        },
        "evidence_precision": round(_mean(precision_values), 6),
        "evidence_recall": round(_mean(recall_values), 6),
        "unanswerable_tasks": len(unanswerable),
        "unanswerable_abstention_rate": round(len(abstained) / len(unanswerable), 6) if unanswerable else 0.0,
        "unanswerable_non_abstain": len(non_abstain),
        "unanswerable_fabricated_answer": len(fabricated),
        "unanswerable_empty_answer_without_abstention": len(empty_non_abstain),
        "latency_ms": {
            "p50": round(_percentile(latencies, 0.50), 2),
            "p95": round(_percentile(latencies, 0.95), 2),
        },
        "prompt_tokens": sum(int((record.get("usage") or {}).get("prompt_tokens") or 0) for record in record_list),
        "completion_tokens": sum(
            int((record.get("usage") or {}).get("completion_tokens") or 0) for record in record_list
        ),
    }


def paired_incremental(
    tasks: Iterable[Mapping[str, Any]],
    baseline_records: Iterable[Mapping[str, Any]],
    candidate_records: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    task_order = [str(task["id"]) for task in tasks]
    baseline_by_id = {str(record["task_id"]): record for record in baseline_records}
    candidate_by_id = {str(record["task_id"]): record for record in candidate_records}
    paired_ids = [
        task_id
        for task_id in task_order
        if task_id in baseline_by_id and task_id in candidate_by_id
    ]
    if not paired_ids:
        return {
            "paired_tasks": 0,
            "delta": None,
            "baseline_mean": None,
            "candidate_mean": None,
            "wins": 0,
            "losses": 0,
            "ties": 0,
        }
    differences: list[float] = []
    wins = losses = ties = 0
    for task_id in paired_ids:
        baseline_score = float(baseline_by_id[task_id]["score"])
        candidate_score = float(candidate_by_id[task_id]["score"])
        delta = candidate_score - baseline_score
        differences.append(delta)
        if delta > 1e-9:
            wins += 1
        elif delta < -1e-9:
            losses += 1
        else:
            ties += 1
    return {
        "paired_tasks": len(paired_ids),
        "delta": round(_mean(differences), 6),
        "baseline_mean": round(
            _mean(float(baseline_by_id[task_id]["score"]) for task_id in paired_ids), 6
        ),
        "candidate_mean": round(
            _mean(float(candidate_by_id[task_id]["score"]) for task_id in paired_ids), 6
        ),
        "wins": wins,
        "losses": losses,
        "ties": ties,
    }


def compact_metrics(
    report: Mapping[str, Any],
) -> dict[str, Any]:
    arms = report["arms"]
    coverage = report["coverage"]
    completed = int(coverage.get("local_llm_completed") or 0)
    total = int(report.get("tasks_total") or 0)
    return {
        "benchmark": "reasoning_v1",
        "release": "v1.0.0-rc.4",
        "status": "COMPLETE" if total and completed == total else "PARTIAL",
        "tasks_total": report["tasks_total"],
        "tasks_dev": report["tasks_dev"],
        "tasks_heldout": report["tasks_heldout"],
        "families": report["families"],
        "model": report.get("model", {}).get("model"),
        "model_digest": report.get("model", {}).get("digest"),
        "deterministic_baseline_score": arms["deterministic_baseline"]["mean_score"],
        "local_llm_score": arms["local_llm"]["mean_score"],
        "hybrid_score": arms["hybrid"]["mean_score"],
        "incremental_value": report["incremental_value"],
        "per_family": report["per_family"],
        "coverage": coverage,
        "failures": report["failures"],
        "timeouts": report.get("timeouts", []),
        "evidence_grounding": {
            name: {
                "precision": arms[name].get("evidence_precision"),
                "recall": arms[name].get("evidence_recall"),
            }
            for name in ("deterministic_baseline", "local_llm", "hybrid")
        },
        "abstention": {
            name: {
                "unanswerable_tasks": arms[name].get("unanswerable_tasks"),
                "abstention_rate": arms[name].get("unanswerable_abstention_rate"),
                "non_abstain": arms[name].get("unanswerable_non_abstain"),
                "fabricated_answer": arms[name].get("unanswerable_fabricated_answer"),
                "empty_answer_without_abstention": arms[name].get(
                    "unanswerable_empty_answer_without_abstention"
                ),
            }
            for name in ("deterministic_baseline", "local_llm", "hybrid")
        },
        "runtime_tokens": {
            name: {
                "latency_ms": arms[name].get("latency_ms"),
                "prompt_tokens": arms[name].get("prompt_tokens"),
                "completion_tokens": arms[name].get("completion_tokens"),
            }
            for name in ("deterministic_baseline", "local_llm", "hybrid")
        },
        "local_only": report["local_only"],
        "external_fallback_used": report["external_fallback_used"],
        "generated_at": report["generated_at"],
        "commit": report["commit"],
        "limitations": report["limitations"],
    }

def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_file_hashes(corpus_root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for relative in _SOURCE_FILE_NAMES:
        path = corpus_root / relative
        if path.is_file():
            result[relative] = file_sha256(path)
    return result


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
