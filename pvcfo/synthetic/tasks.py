"""Advisory tasks, retrieval questions and related held-out artifacts."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from pvcfo.core.categories import label_for
from pvcfo.synthetic.common import DEFAULT_SEED
from pvcfo.synthetic.oracle import OracleData

INTENTS: tuple[str, ...] = (
    "spending_summary",
    "recurring_payments",
    "liquidity_forecast",
    "goal_feasibility",
    "fx_exposure",
    "portfolio_scenario",
)

_SPENDING_TEMPLATES = (
    "Give me a spending summary for the last {months} complete {unit}.",
    "What were my total expenses over the trailing {months} {unit}?",
    "How much did I spend in the last {months} complete {unit}, and where did most of it go?",
    "Show my spending breakdown for the last {months} complete {unit}.",
    "What is my average monthly spending over the last {months} complete {unit}?",
    "Which category dominated my spending over the last {months} complete {unit}?",
    "Please summarise my expenses for the last {months} complete {unit}.",
    "I want an overview of my spending for the last {months} complete {unit}.",
    "Break down my expenses for the last {months} complete {unit}.",
    "Tell me my total spending and top category for the last {months} complete {unit}.",
)
_RECURRING_TEMPLATES = (
    "List my recurring payments over the last {months} {unit}.",
    "What is my monthly recurring expense total for the last {months} {unit}?",
    "How many recurring expenses do I have in the last {months} {unit}?",
    "Which recurring payments were active in the last {months} {unit}?",
    "Summarise my recurring costs for the trailing {months} {unit}.",
    "What subscriptions and regular bills recurred over the last {months} {unit}?",
    "Give me my recurring expense total and count for the last {months} {unit}.",
    "Estimate my recurring monthly costs based on the last {months} {unit}.",
    "Review my recurring payments for the last {months} complete {unit}.",
    "How much do my recurring expenses cost per month over the last {months} {unit}?",
)
_LIQUIDITY_TEMPLATES = (
    "How long would my liquid funds last if my recent spending continued for the next {h} months?",
    "What is my liquidity runway and projected cash after {h} months?",
    "Project my cash balance {h} months ahead using recent income and spending.",
    "Will my cash last through the next {h} months at my current spending pace?",
    "Give me a {h}-month liquidity forecast based on trailing medians.",
    "What would my end cash be in {h} months if nothing changes?",
    "Assess my runway over a {h}-month horizon.",
    "Using my recent income and expenses, forecast my cash after {h} months.",
    "What liquidity runway band do I fall into for the next {h} months?",
    "Show my cash runway and end-of-horizon cash for a {h}-month scenario.",
)
_GOAL_TEMPLATES = (
    "Can I reach my goal '{name}' within the next {h} months?",
    "What share of my goal '{name}' is already funded?",
    "How much would I need to save each month for '{name}' over {h} months?",
    "Am I on track for my goal '{name}' with {h} months remaining?",
    "Show the funding progress for my goal '{name}' and the next {h} months.",
    "What is the monthly saving needed to reach '{name}' in {h} months?",
    "How feasible is my goal '{name}' over a {h}-month horizon?",
    "Give me a feasibility check for '{name}' with {h} months to go.",
    "How far along is my '{name}' goal and what remains for the next {h} months?",
    "Estimate the monthly contribution needed for '{name}' over {h} months.",
)
_FX_TEMPLATES = (
    "How exposed am I to foreign currencies?",
    "What share of my total assets is held in non-euro assets?",
    "Calculate my FX exposure as a percentage of total assets.",
    "How much of my wealth is in non-base currencies?",
    "Give me my non-euro asset value and total assets.",
    "What is my foreign-currency exposure right now?",
    "Do I have meaningful currency risk in my portfolio?",
    "Summarise my FX exposure across cash and holdings.",
    "What percentage of my assets is non-EUR?",
    "Tell me my FX exposure based on my latest balances and holdings.",
)
_PORTFOLIO_TEMPLATES = (
    "What is my starting net worth and allocation for a {h}-month base scenario?",
    "Show my concentration and asset allocation entering a {h}-month base scenario.",
    "How diversified am I, and what is my net worth, before a {h}-month base scenario?",
    "Give me a portfolio scenario summary for the next {h} months, starting from today.",
    "What is my largest holding concentration and current allocation ahead of a {h}-month scenario?",
    "Review my net worth and holdings concentration for a {h}-month scenario.",
    "How is my wealth allocated across cash, equities, bonds and other assets before a {h}-month scenario?",
    "Assess my portfolio concentration and allocation with a {h}-month horizon.",
    "What is my current net worth and allocation split for the base case in {h} months?",
    "Summarise my portfolio composition and concentration for a {h}-month scenario.",
)

_MONTHS_BY_TEMPLATE = {
    "spending_summary": (1, 3, 6, 1, 3, 6, 1, 3, 6, 1),
    "recurring_payments": (3, 6, 3, 6, 3, 6, 3, 6, 3, 6),
    "liquidity_forecast": (3, 6, 12, 3, 6, 12, 3, 6, 12, 3),
    "portfolio_scenario": (3, 6, 12, 3, 6, 12, 3, 6, 12, 3),
}


def _month_word(months: int) -> str:
    return "month" if months == 1 else "months"


def _goal_horizon(goal: dict[str, Any]) -> int:
    if goal.get("horizon_months"):
        return int(goal["horizon_months"])
    target = date.fromisoformat(goal["target_date"])
    as_of = date(2026, 12, 22)
    months = (target.year - as_of.year) * 12 + (target.month - as_of.month)
    if target.day < as_of.day:
        months -= 1
    return months


def _advisory_question(
    intent: str,
    index: int,
    *,
    params: dict[str, Any],
    goal: dict[str, Any] | None,
) -> str:
    if intent == "spending_summary":
        months = int(params["months"])
        template = _SPENDING_TEMPLATES[index % len(_SPENDING_TEMPLATES)]
        return template.format(months=months, unit=_month_word(months))
    if intent == "recurring_payments":
        months = int(params["months"])
        template = _RECURRING_TEMPLATES[index % len(_RECURRING_TEMPLATES)]
        return template.format(months=months, unit=_month_word(months))
    if intent == "liquidity_forecast":
        template = _LIQUIDITY_TEMPLATES[index % len(_LIQUIDITY_TEMPLATES)]
        return template.format(h=params["horizon_months"])
    if intent == "goal_feasibility":
        assert goal is not None
        template = _GOAL_TEMPLATES[index % len(_GOAL_TEMPLATES)]
        return template.format(name=goal["name"], h=params["horizon_months"])
    if intent == "fx_exposure":
        return _FX_TEMPLATES[index % len(_FX_TEMPLATES)]
    if intent == "portfolio_scenario":
        template = _PORTFOLIO_TEMPLATES[index % len(_PORTFOLIO_TEMPLATES)]
        return template.format(h=params["horizon_months"])
    raise ValueError(intent)


def build_advisory_tasks(root: Path | str, seed: int = DEFAULT_SEED) -> list[dict[str, Any]]:
    data = OracleData(root)
    goals_by_profile = {
        profile_id: sorted(goals, key=lambda item: (item["target_date"], item["goal_id"]))
        for profile_id, goals in data.goals_by_profile.items()
    }
    tasks: list[dict[str, Any]] = []
    for profile_id in sorted(data.profiles):
        split = data.profiles[profile_id]["split"]
        if split not in ("dev", "test"):
            continue
        variants = 10 if split == "test" else 2
        for intent in INTENTS:
            for index in range(variants):
                params: dict[str, Any]
                goal = None
                if intent in ("spending_summary", "recurring_payments"):
                    months_cycle = _MONTHS_BY_TEMPLATE[intent]
                    params = {"months": int(months_cycle[index % len(months_cycle)])}
                elif intent in ("liquidity_forecast", "portfolio_scenario"):
                    horizon_cycle = _MONTHS_BY_TEMPLATE[intent]
                    params = {
                        "horizon_months": int(horizon_cycle[index % len(horizon_cycle)])
                    }
                elif intent == "goal_feasibility":
                    goals = goals_by_profile[profile_id]
                    goal = goals[index % len(goals)]
                    params = {
                        "goal_id": goal["goal_id"],
                        "horizon_months": _goal_horizon(goal),
                    }
                elif intent == "fx_exposure":
                    params = {}
                else:
                    raise ValueError(intent)
                question = _advisory_question(intent, index, params=params, goal=goal)
                task_id = f"task-{split}-{profile_id}-{intent}-{index + 1:02d}"
                tasks.append(
                    {
                        "task_id": task_id,
                        "split": split,
                        "profile_id": profile_id,
                        "intent": intent,
                        "question": question,
                        "params": params,
                        "expected": data.expected(profile_id, intent, params),
                    }
                )
    tasks.sort(key=lambda item: item["task_id"])
    return tasks


# ---------------------------------------------------------------------------
# Retrieval questions
# ---------------------------------------------------------------------------


def _month_name(month: str) -> str:
    year, month_number = int(month[:4]), int(month[5:7])
    return f"{date(year, month_number, 1).strftime('%B')} {year:04d}"


def _docs_by_transaction(root: Path) -> dict[str, list[str]]:
    docs_by_tx: dict[str, list[str]] = defaultdict(list)
    documents_path = root / "documents" / "documents.jsonl"
    with open(documents_path, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            document = json.loads(line)
            keys = list(document.get("source_tx_keys") or [])
            if document.get("linked_tx_key"):
                keys.append(document["linked_tx_key"])
            for tx_key in keys:
                docs_by_tx[tx_key].append(document["doc_key"])
    for tx_key in docs_by_tx:
        docs_by_tx[tx_key] = sorted(set(docs_by_tx[tx_key]))
    return docs_by_tx


def _top_groups(
    transactions: list[dict[str, Any]], field: str
) -> list[tuple[str, int]]:
    totals: Counter[str] = Counter()
    for tx in transactions:
        if tx["kind"] != "expense":
            continue
        totals[str(tx[field])] += abs(int(tx["ledger_amount_minor"]))
    return sorted(totals.items(), key=lambda item: (-item[1], item[0]))


def build_retrieval_questions(root: Path | str) -> list[dict[str, Any]]:
    data = OracleData(root)
    docs_by_tx = _docs_by_transaction(Path(root))
    questions: list[dict[str, Any]] = []
    for profile_id in sorted(data.profiles):
        split = data.profiles[profile_id]["split"]
        if split not in ("dev", "test"):
            continue
        transactions = data.transactions_by_profile[profile_id]
        months = data.complete_months(12)
        question_number = 0
        for month in months:
            month_txs = [tx for tx in transactions if tx["booking_date"][:7] == month]
            merchants = _top_groups(month_txs, "counterparty")
            categories = _top_groups(month_txs, "category")
            if not merchants or not categories:
                continue
            if split == "test":
                targets: list[tuple[str, str, str, str]] = []
                targets.append(("merchant", merchants[0][0], "merchant", merchants[0][0]))
                if len(merchants) > 1:
                    targets.append(("merchant", merchants[1][0], "merchant", merchants[1][0]))
                else:
                    targets.append(("merchant", merchants[0][0], "merchant", merchants[0][0]))
                targets.append(("category", categories[0][0], "category", categories[0][0]))
                if len(categories) > 1:
                    targets.append(("category", categories[1][0], "category", categories[1][0]))
                else:
                    targets.append(("category", categories[0][0], "category", categories[0][0]))
                # Fifth test variant asks about the top merchant with different wording.
                targets.append(("merchant", merchants[0][0], "merchant_alias", merchants[0][0]))
            else:
                targets = [
                    ("merchant", merchants[0][0], "merchant", merchants[0][0]),
                    ("category", categories[0][0], "category", categories[0][0]),
                ]
            for target_type, target_value, variant, display in targets:
                question_number += 1
                if target_type == "merchant":
                    if variant == "merchant_alias":
                        templates = (
                            "Which {month} transactions did I make with {display}?",
                            "List every {month} payment to {display}.",
                            "What did I spend at {display} during {month}?",
                        )
                    else:
                        templates = (
                            "How much did I spend at {display} in {month}?",
                            "Which {month} transactions were with {display}?",
                            "List my payments to {display} in {month}.",
                            "What did I buy from {display} in {month}?",
                        )
                else:
                    templates = (
                        "How much did I spend on {display} in {month}?",
                        "Which {month} transactions belong to the {display} category?",
                        "List my {display} spending in {month}.",
                        "What were my {display} expenses in {month}?",
                    )
                template = templates[question_number % len(templates)]
                display_text = (
                    label_for(display) if target_type == "category" else display
                )
                question = template.format(display=display_text, month=_month_name(month))
                expected_txs = sorted(
                    tx["tx_key"]
                    for tx in month_txs
                    if tx["kind"] == "expense"
                    and str(tx["counterparty" if target_type == "merchant" else "category"])
                    == target_value
                )
                expected_documents = sorted(
                    {
                        doc_key
                        for tx_key in expected_txs
                        for doc_key in docs_by_tx.get(tx_key, [])
                    }
                )
                qid = f"q-{profile_id}-{question_number:04d}"
                questions.append(
                    {
                        "qid": qid,
                        "split": split,
                        "profile_id": profile_id,
                        "question": question,
                        "expected_tx_keys": expected_txs,
                        "expected_document_keys": expected_documents,
                        "question_type": variant,
                        "month": month,
                        "target": target_value,
                    }
                )
    questions.sort(key=lambda item: item["qid"])
    return questions
