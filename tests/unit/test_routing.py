"""Deterministic local-first routing policy and evaluation (PV-1106)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pvcfo.advisor.routing import (
    CLOUD_REASONING_INTENTS,
    EVIDENCE_INTENT,
    INTENT_ROUTES,
    LEDGER_QUERY_INTENT,
    ROUTE_CLOUD,
    ROUTE_ENGINE,
    ROUTE_LOCAL_RAG,
    ROUTE_SQL,
    build_routing,
    classify_question,
    evaluate_routing,
    route_question,
    routing_policy,
)

ROOT = Path(__file__).resolve().parents[2] / "datasets" / "synthetic" / "corpus_v1"


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


TASKS = _jsonl(ROOT / "advisory_tasks.jsonl")
QUESTIONS = _jsonl(ROOT / "retrieval_questions.jsonl")


@pytest.mark.parametrize(
    ("intent", "question"),
    [
        ("spending_summary", "What were my total expenses over the trailing 3 months?"),
        ("recurring_payments", "List my recurring payments over the last 3 months."),
        ("liquidity_forecast", "What is my liquidity runway and projected cash after 6 months?"),
        ("goal_feasibility", "Can I reach my goal 'Emergency buffer' within the next 3 months?"),
        ("fx_exposure", "How exposed am I to foreign currencies?"),
        ("portfolio_scenario", "What is my starting net worth and allocation for a 3-month base scenario?"),
        (EVIDENCE_INTENT, "Which December 2025 transactions were with Wohnbau AG?"),
    ],
)
def test_examples_route_to_expected_intent_and_route(intent: str, question: str) -> None:
    classification = classify_question(question)
    assert classification["intent"] == intent
    expected_route = INTENT_ROUTES.get(intent, ROUTE_LOCAL_RAG)
    assert classification["route"] == expected_route


def test_all_advisory_task_questions_classify_exactly() -> None:
    for task in TASKS:
        classification = classify_question(task["question"])
        assert classification["intent"] == task["intent"], task["task_id"]
        assert classification["route"] == INTENT_ROUTES[task["intent"]], task["task_id"]


def test_all_retrieval_questions_route_to_local_rag() -> None:
    for question in QUESTIONS:
        classification = classify_question(question["question"])
        assert classification["intent"] == EVIDENCE_INTENT, question["qid"]
        assert classification["route"] == ROUTE_LOCAL_RAG, question["qid"]


def test_routing_evaluation_reports_perfect_accuracy() -> None:
    report = evaluate_routing(TASKS, QUESTIONS, corpus_version="corpus_v1")
    tasks = report["advisory_tasks"]
    assert tasks["total"] == 144
    assert tasks["route_accuracy"] == 1.0
    assert tasks["intent_accuracy"] == 1.0
    assert tasks["exact_match_accuracy"] == 1.0
    assert tasks["by_split"]["test"]["total"] == 120
    assert tasks["by_split"]["test"]["route_accuracy"] == 1.0
    evidence = report["evidence_queries"]
    assert evidence["total"] == 168
    assert evidence["route_accuracy"] == 1.0
    assert evidence["intent_accuracy"] == 1.0


def test_required_routing_decision_fields_are_present() -> None:
    decision = build_routing("liquidity_forecast", "What is my runway?", mode="local_only")
    assert set(decision) >= {
        "route",
        "intent",
        "deterministic",
        "reasons",
        "data_sources",
        "local_rag_required",
        "cloud_allowed",
        "cloud_required",
        "fallback_route",
    }
    assert decision["deterministic"] is True
    assert decision["route"] == ROUTE_ENGINE
    assert decision["fallback_route"] == ROUTE_ENGINE


@pytest.mark.parametrize("intent", sorted(INTENT_ROUTES))
def test_local_only_mode_never_routes_to_cloud(intent: str) -> None:
    decision = build_routing(
        intent,
        "comparing scenarios and uncertainty",
        mode="local_only",
        hybrid_enabled=True,
        consent_allowed=True,
    )
    assert decision["route"] != ROUTE_CLOUD
    assert decision["route"] == INTENT_ROUTES[intent]
    assert decision["cloud_allowed"] is False
    assert decision["cloud_required"] is False


def test_local_only_required_policy_forces_local_even_in_hybrid() -> None:
    decision = build_routing(
        "portfolio_scenario",
        "Compare my portfolio scenarios and uncertainty.",
        mode="strict_hybrid",
        hybrid_enabled=True,
        consent_allowed=True,
        local_only_required=True,
    )
    assert decision["route"] == ROUTE_ENGINE
    assert decision["fallback_route"] == ROUTE_ENGINE
    assert decision["cloud_allowed"] is False
    assert decision["cloud_required"] is False


def test_hybrid_cloud_only_for_consented_reasoning_intents() -> None:
    for intent in CLOUD_REASONING_INTENTS:
        decision = build_routing(
            intent,
            "Compare scenarios and explain the uncertainty.",
            mode="strict_hybrid",
            hybrid_enabled=True,
            consent_allowed=True,
        )
        assert decision["route"] == ROUTE_CLOUD
        assert decision["cloud_allowed"] is True
        assert decision["cloud_required"] is True
        assert decision["fallback_route"] == INTENT_ROUTES[intent]
        assert "privacy_filtered_typed_features" in decision["data_sources"]
    no_consent = build_routing(
        "portfolio_scenario",
        "Compare scenarios.",
        mode="strict_hybrid",
        hybrid_enabled=True,
        consent_allowed=False,
    )
    assert no_consent["route"] == ROUTE_ENGINE
    assert no_consent["cloud_allowed"] is False
    spending = build_routing(
        "spending_summary",
        "What were my total expenses?",
        mode="strict_hybrid",
        hybrid_enabled=True,
        consent_allowed=True,
    )
    assert spending["route"] == ROUTE_SQL
    assert spending["cloud_allowed"] is False
    assert spending["cloud_required"] is False
    disabled = build_routing(
        "goal_feasibility",
        "Can I reach my goal?",
        mode="strict_hybrid",
        hybrid_enabled=False,
        consent_allowed=True,
    )
    assert disabled["route"] == ROUTE_ENGINE
    assert disabled["cloud_allowed"] is False


def test_evidence_route_never_cloud_and_requires_local_rag() -> None:
    decision = build_routing(
        EVIDENCE_INTENT,
        "Which December 2025 transactions were with Wohnbau AG?",
        mode="controlled_hybrid",
        hybrid_enabled=True,
        consent_allowed=True,
    )
    assert decision["route"] == ROUTE_LOCAL_RAG
    assert decision["local_rag_required"] is True
    assert decision["cloud_allowed"] is False
    assert decision["cloud_required"] is False


def test_balance_fee_and_income_questions_route_to_ledger_sql() -> None:
    for question in (
        "What is my checking account balance?",
        "How much did I pay in bank fees?",
        "What is my monthly income?",
    ):
        classification = classify_question(question)
        assert classification["intent"] == LEDGER_QUERY_INTENT, question
        assert classification["route"] == ROUTE_SQL, question
    routed = route_question("How much did I pay in bank fees?", mode="local_only")
    assert routed["routing"]["intent"] == LEDGER_QUERY_INTENT
    assert routed["routing"]["route"] == ROUTE_SQL
    assert routed["routing"]["cloud_allowed"] is False


def test_routing_policy_examples_cover_all_intents_and_evidence() -> None:
    policy = routing_policy()
    assert policy["deterministic"] is True
    examples = policy["examples"]
    assert {item["intent"] for item in examples} >= set(INTENT_ROUTES) | {
        EVIDENCE_INTENT,
        LEDGER_QUERY_INTENT,
    }
    for example in examples:
        classification = classify_question(example["question"])
        assert classification["intent"] == example["intent"]
        assert classification["route"] == example["route"]
    assert policy["local_only_guarantee"]
    assert policy["numeric_source_guarantee"]


def test_route_question_helper_handles_explicit_intent_and_invalid_input() -> None:
    helper = route_question("What is my cash runway?", mode="local_only")
    assert helper["classification"]["intent"] == "liquidity_forecast"
    assert helper["routing"]["route"] == ROUTE_ENGINE
    explicit = route_question(
        "Show me the evidence for my last payment.",
        intent="spending_summary",
        mode="local_only",
    )
    assert explicit["routing"]["intent"] == "spending_summary"
    assert explicit["routing"]["route"] == ROUTE_SQL
    assert explicit["routing"]["local_rag_required"] is True
    with pytest.raises(ValueError):
        route_question("What is my runway?", intent="not-an-intent")
