"""Tests for the separate PV-1206 advanced-reasoning benchmark."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from pvcfo.benchmark.fixtures import make_synthetic_snapshot
from pvcfo.benchmark.reasoning import (
    FAMILIES,
    LocalOllamaClient,
    ProfileState,
    assert_local_only,
    build_hybrid_response,
    compact_metrics,
    compute_answer,
    file_sha256,
    load_tasks,
    normalize_citations_with_known,
    paired_incremental,
    parse_json_content,
    response_schema,
    score_response,
)
from pvcfo.config import Settings

pytestmark = pytest.mark.benchmark

DATASET_DIR = Path("datasets/synthetic/reasoning_v1")
CANARY_RE = re.compile(r"CANARY-PII-[A-Z0-9]+(?:-[A-Z0-9]+)*")


def _tasks():
    return load_tasks(DATASET_DIR / "tasks.jsonl")


def _evidence_task(**overrides):
    task = {
        "id": "test-task",
        "family": "multi_step_calculation",
        "split": "dev",
        "profile_id": "P07",
        "expected_status": "answer",
        "expected_answer": {"status": "answer", "answer": {"gap_minor": 100}},
        "answer_fields": ["gap_minor"],
        "max_score": 5.0,
        "rubric": [
            {"id": "status", "kind": "status", "expected": "answer", "weight": 1},
            {"id": "field.gap", "kind": "field", "field": "gap_minor", "expected": 100, "weight": 1},
            {
                "id": "evidence",
                "kind": "evidence",
                "required_refs": ["tx-1"],
                "match": "all",
                "weight": 1,
            },
            {"id": "precision", "kind": "precision", "weight": 1},
            {"id": "schema", "kind": "schema", "weight": 1},
        ],
    }
    task.update(overrides)
    return task


def _response(**overrides):
    response = {
        "status": "answer",
        "answer": {"gap_minor": 100},
        "citations": ["tx-1"],
        "assumptions": [],
        "explanation": "The gap is 1.00 EUR.",
    }
    response.update(overrides)
    return response


def test_dataset_shape_and_provenance():
    tasks = _tasks()
    assert 30 <= len(tasks) <= 50
    assert len(tasks) == 40
    assert {task["split"] for task in tasks} == {"dev", "heldout"}
    assert sum(1 for task in tasks if task["split"] == "dev") == 20
    assert sum(1 for task in tasks if task["split"] == "heldout") == 20
    assert {task["family"] for task in tasks} == set(FAMILIES)
    assert len({task["id"] for task in tasks}) == len(tasks)
    for task in tasks:
        for key in (
            "id",
            "profile_id",
            "split",
            "family",
            "prompt",
            "expected_answer",
            "rubric",
            "evidence_refs",
            "baseline_reference",
            "synthetic_only",
            "max_score",
            "context",
        ):
            assert key in task, f"{task['id']} missing {key}"
        assert task["synthetic_only"] is True
        assert task["expected_answer"]["status"] == task["expected_status"]
        assert task["max_score"] == sum(criterion["weight"] for criterion in task["rubric"])
        assert all(criterion["id"] and criterion["kind"] for criterion in task["rubric"])
        assert task["expected_answer_schema"]["type"] == "object"
    assert CANARY_RE.search((DATASET_DIR / "tasks.jsonl").read_text(encoding="utf-8")) is None


def test_dataset_splits_use_dev_and_heldout_profiles():
    tasks = _tasks()
    dev_profiles = {task["profile_id"] for task in tasks if task["split"] == "dev"}
    heldout_profiles = {task["profile_id"] for task in tasks if task["split"] == "heldout"}
    assert dev_profiles == {"P07", "P08"}
    assert heldout_profiles == {"P09", "P10"}
    assert dev_profiles.isdisjoint(heldout_profiles)


def test_manifest_hashes_match_frozen_files():
    manifest = json.loads((DATASET_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["task_count"] == 40
    assert manifest["synthetic_only"] is True
    assert manifest["task_file_sha256"] == file_sha256(DATASET_DIR / "tasks.jsonl")
    assert manifest["files"]["tasks.jsonl"] == file_sha256(DATASET_DIR / "tasks.jsonl")
    assert manifest["files"]["rubric.json"] == file_sha256(DATASET_DIR / "rubric.json")
    recorded = (DATASET_DIR / "manifest.sha256").read_text(encoding="utf-8").split()[0]
    assert recorded == file_sha256(DATASET_DIR / "manifest.json")


def test_rubric_scorer_perfect_response_and_numeric_failure():
    task = _evidence_task()
    perfect = score_response(task, _response(), known_refs={"tx-1"})
    assert perfect["score"] == 1.0
    wrong = score_response(
        task, _response(answer={"gap_minor": 101}), known_refs={"tx-1"}
    )
    assert wrong["score"] < 1.0
    assert "numeric_error" in wrong["failure_categories"]


def test_rubric_scorer_citation_precision_and_missing_required_refs():
    task = _evidence_task()
    fabricated = _response(citations=["tx-1", "tx-does-not-exist"])
    scored = score_response(task, fabricated, known_refs={"tx-1"})
    assert scored["score"] < 1.0
    assert "citation_precision" in scored["failure_categories"]
    missing = score_response(task, _response(citations=[]), known_refs={"tx-1"})
    assert "missing_citation" in missing["failure_categories"]


def test_rubric_scorer_abstention_and_fabrication():
    task = {
        "id": "abstain-task",
        "family": "insufficient_evidence",
        "split": "dev",
        "profile_id": "P07",
        "expected_status": "abstain",
        "expected_answer": {"status": "abstain", "answer": {}},
        "answer_fields": [],
        "max_score": 3.0,
        "rubric": [
            {"id": "status", "kind": "status", "expected": "abstain", "weight": 1},
            {"id": "no_fabrication", "kind": "no_fabrication", "weight": 1},
            {"id": "schema", "kind": "schema", "weight": 1},
        ],
    }
    abstained = {
        "status": "abstain",
        "answer": {},
        "citations": [],
        "explanation": "No evidence is available.",
    }
    assert score_response(task, abstained, known_refs=set())["score"] == 1.0
    fabricated = dict(abstained)
    fabricated["answer"] = {"value": 42}
    scored = score_response(task, fabricated, known_refs=set())
    assert scored["score"] < 1.0
    assert "fabricated_answer" in scored["failure_categories"]
    invented = dict(abstained)
    invented["status"] = "answer"
    assert "failed_to_abstain" in score_response(task, invented, known_refs=set())["failure_categories"]


def test_rubric_scorer_ambiguity_and_assumption():
    task = {
        "id": "ambiguous-task",
        "family": "ambiguous_intents",
        "split": "dev",
        "profile_id": "P07",
        "expected_status": "needs_clarification",
        "expected_answer": {"status": "needs_clarification", "answer": {}},
        "answer_fields": [],
        "max_score": 3.0,
        "rubric": [
            {"id": "status", "kind": "status", "expected": "needs_clarification", "weight": 1},
            {
                "id": "ambiguity",
                "kind": "ambiguity",
                "keywords": ["objective", "risk"],
                "weight": 1,
            },
            {"id": "schema", "kind": "schema", "weight": 1},
        ],
    }
    clarified = {
        "status": "needs_clarification",
        "answer": {},
        "citations": [],
        "explanation": "The objective and risk tolerance are unspecified.",
        "clarification_question": "What objective and risk tolerance should I use?",
    }
    assert score_response(task, clarified, known_refs=set())["score"] == 1.0
    guessed = {
        "status": "answer",
        "answer": {"value": 1},
        "citations": [],
        "explanation": "Invest it.",
    }
    scored = score_response(task, guessed, known_refs=set())
    assert "failed_to_clarify" in scored["failure_categories"]
    assert "ambiguity_not_handled" in scored["failure_categories"]


def test_normalize_citations_extracts_and_filters_overlaps():
    known = {"goal-P07-01", "P07-eur-checking", "tx-P07-000929"}
    valid, invalid = normalize_citations_with_known(
        ["goal-P07-01", "P07-eur-checking", "tx-P07-000929", "tx-nope"],
        known,
    )
    assert valid == ["goal-P07-01", "P07-eur-checking", "tx-P07-000929"]
    assert invalid == ["tx-nope"]
    valid2, invalid2 = normalize_citations_with_known(
        ["The goal is goal-P07-01 (P07-eur-checking)"], known
    )
    assert valid2 == ["goal-P07-01", "P07-eur-checking"]
    assert invalid2 == []


def test_compute_answer_goal_operation_with_synthetic_snapshot():
    snapshot = make_synthetic_snapshot()
    state = ProfileState(
        profile_id="P99",
        profile={"risk_profile": "balanced"},
        snapshot=snapshot,
        transactions=[],
        documents=[],
        settings=Settings(_env_file=None, as_of_date="2026-12-22"),
    )
    result = compute_answer(
        {"op": "goal_projection", "params": {"goal_id": "goal-synthetic-1"}}, state
    )
    assert result["status"] == "answer"
    assert result["answer"]["gap_minor"] == 320_000
    assert result["answer"]["required_monthly_minor"] > 0
    assert result["citations"] == ["goal-synthetic-1"]


def test_response_schema_reflects_task_status_and_fields():
    tasks = {task["id"]: task for task in _tasks()}
    answer_task = tasks["reason-v1-dev-P07-conflict-01"]
    schema = response_schema(answer_task)
    assert "status" in schema["required"]
    assert "answer" in schema["required"]
    assert "feasible" in schema["properties"]["answer"]["required"]
    clarify_task = tasks["reason-v1-dev-P07-amb-01"]
    clarify_schema = response_schema(clarify_task)
    assert "clarification_question" in clarify_schema["required"]
    assert clarify_schema["properties"]["answer"]["required"] == []


def test_hybrid_keeps_deterministic_answer_and_filters_llm_citations():
    task = _evidence_task()
    deterministic = {
        "status": "answer",
        "answer": {"gap_minor": 100},
        "citations": ["tx-1"],
        "assumptions": ["deterministic assumption"],
        "explanation": "Deterministic explanation.",
    }
    llm = {
        "status": "abstain",
        "answer": {"gap_minor": 999},
        "citations": ["tx-1", "tx-fabricated"],
        "assumptions": ["llm assumption"],
        "explanation": "LLM explanation mentions the driver.",
    }
    hybrid = build_hybrid_response(task, deterministic, llm, {"tx-1"})
    assert hybrid["status"] == "answer"
    assert hybrid["answer"] == {"gap_minor": 100}
    assert hybrid["citations"] == ["tx-1"]
    assert hybrid["explanation"] == "LLM explanation mentions the driver."
    assert "llm assumption" in hybrid["assumptions"]


def test_parse_json_content_handles_fences_and_surrounding_text():
    assert parse_json_content('```json\n{"status": "answer"}\n```') == {"status": "answer"}
    assert parse_json_content('Here: {"status": "abstain"} thanks') == {"status": "abstain"}
    assert parse_json_content("not json") is None


def test_local_only_is_enforced():
    assert_local_only("http://127.0.0.1:11434")
    assert_local_only("http://localhost:11434")
    with pytest.raises(ValueError):
        assert_local_only("https://openrouter.ai")
    with pytest.raises(ValueError):
        LocalOllamaClient(base_url="https://api.example.com", model="m")


def test_paired_incremental_scores():
    tasks = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    baseline = [
        {"task_id": "a", "score": 1.0},
        {"task_id": "b", "score": 0.5},
        {"task_id": "c", "score": 0.0},
    ]
    candidate = [
        {"task_id": "a", "score": 1.0},
        {"task_id": "b", "score": 0.75},
        {"task_id": "c", "score": 0.25},
    ]
    paired = paired_incremental(tasks, baseline, candidate)
    assert paired["paired_tasks"] == 3
    assert paired["delta"] == pytest.approx(0.166667, abs=1e-6)
    assert paired["wins"] == 2
    assert paired["ties"] == 1
    assert paired["losses"] == 0


def test_compact_metrics_has_required_fields():
    report = {
        "tasks_total": 40,
        "tasks_dev": 20,
        "tasks_heldout": 20,
        "families": {family: 1 for family in FAMILIES},
        "arms": {
            "deterministic_baseline": {"mean_score": 1.0},
            "local_llm": {"mean_score": 0.5},
            "hybrid": {"mean_score": 1.0},
        },
        "incremental_value": {},
        "per_family": {},
        "coverage": {},
        "failures": [],
        "local_only": True,
        "external_fallback_used": False,
        "generated_at": "2026-01-01T00:00:00Z",
        "commit": "abc",
        "limitations": [],
    }
    compact = compact_metrics(report)
    for key in (
        "tasks_total",
        "tasks_dev",
        "tasks_heldout",
        "families",
        "deterministic_baseline_score",
        "local_llm_score",
        "incremental_value",
        "per_family",
        "coverage",
        "failures",
        "local_only",
        "external_fallback_used",
        "generated_at",
        "commit",
        "limitations",
    ):
        assert key in compact
    assert compact["external_fallback_used"] is False
