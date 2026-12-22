"""Fast unit tests for the benchmark harness scoring and arm contexts."""

from __future__ import annotations

import json

import pytest

from pvcfo.advisor.local import build_local_answer
from pvcfo.benchmark.arms import (
    build_raw_profile_context,
    evidence_consistency,
    generate_proposal_for_arm,
    leakage_scan,
    mask_outbound_context,
    score_numeric,
    score_task,
    values_match,
)
from pvcfo.benchmark.corpus import load_corpus
from pvcfo.benchmark.fixtures import make_synthetic_snapshot
from pvcfo.benchmark.harness import run_quick_benchmark
from pvcfo.benchmark.privacy import disclosure_budget_probe, st11_attacker_baseline
from pvcfo.privacy.compiler import compile_outbound

pytestmark = pytest.mark.benchmark


def test_numeric_tolerances_amounts_percentages_and_allocation_case():
    assert values_match(12345, 12345)
    assert not values_match(12345, 12346)
    assert values_match(4.46, 4.459, tolerance=0.01)
    assert not values_match(4.46, 4.449, tolerance=0.01)
    answer = {
        "metrics": [
            {"key": "total_expenses_minor", "amount_minor": 246317},
            {"key": "runway_months", "value": 44.86},
            {
                "key": "allocation_pct",
                "value": {"CASH": 84.04, "BONDS": 4.46, "EQUITY": 5.87, "OTHER": 5.64},
            },
        ]
    }
    expected = {
        "total_expenses_minor": 246317,
        "runway_months": 44.861,
        "allocation_pct": {"cash": 84.04, "bonds": 4.46, "equity": 5.87, "other": 5.64},
    }
    results = score_numeric(expected, answer)
    assert all(item["passed"] for item in results)
    assert {item["key"] for item in results} >= {"allocation_pct.cash", "allocation_pct.equity"}


def test_arm_contexts_and_leakage_counts(settings):
    corpus = load_corpus(settings)
    raw_context = build_raw_profile_context(corpus, "P09")
    raw_leak = leakage_scan(raw_context, settings=settings, canaries=corpus.canaries)
    assert raw_leak["canary_events"] > 0
    assert raw_leak["pii_events"] > 0
    masked = mask_outbound_context(raw_context, settings)
    masked_leak = leakage_scan(masked, settings=settings, canaries=corpus.canaries)
    assert masked_leak["canary_events"] == 0
    assert masked_leak["pii_events"] == 0
    assert "CANARY-PII-P09-01" not in json.dumps(masked)


def test_deterministic_proposal_and_validator(settings):
    snapshot = make_synthetic_snapshot()
    task = {"task_id": "t1", "intent": "portfolio_scenario", "params": {"horizon_months": 6}}
    compiled = compile_outbound(
        snapshot, "portfolio_scenario", mode="strict_hybrid", params={"horizon_months": 6}, settings=settings
    )
    assert compiled.features and not compiled.local_only_required
    first = generate_proposal_for_arm(
        "D", intent="portfolio_scenario", snapshot=snapshot, task=task, compile_result=compiled
    )
    second = generate_proposal_for_arm(
        "D", intent="portfolio_scenario", snapshot=snapshot, task=task, compile_result=compiled
    )
    assert first["proposal"] == second["proposal"]
    assert first["validation"]["valid"] is True
    assert first["validation"]["rejection_reasons"] == []


def test_evidence_consistency_and_empty_rule():
    answer = {"evidence": []}
    empty = evidence_consistency(
        answer,
        known_tx_external={"tx-1"},
        known_tx_ids=set(),
        known_doc_ids=set(),
        known_doc_keys=set(),
        known_doc_hashes=set(),
    )
    assert empty["score"] == 0.0 and empty["empty"] is True
    answer = {"evidence": [{"kind": "transaction", "external_tx_id": "tx-1", "id": "db-1"}]}
    ok = evidence_consistency(
        answer,
        known_tx_external={"tx-1"},
        known_tx_ids=set(),
        known_doc_ids=set(),
        known_doc_keys=set(),
        known_doc_hashes=set(),
    )
    assert ok["score"] == 1.0
    bad = evidence_consistency(
        {"evidence": [{"kind": "transaction", "external_tx_id": "tx-unknown", "id": "db-x"}]},
        known_tx_external={"tx-1"},
        known_tx_ids=set(),
        known_doc_ids=set(),
        known_doc_keys=set(),
        known_doc_hashes=set(),
    )
    assert bad["score"] == 0.0
    task = {"intent": "spending_summary"}
    scored = score_task(
        task=task,
        expected={"total_expenses_minor": 100},
        answer={"intent": "spending_summary", "metrics": [{"key": "total_expenses_minor", "amount_minor": 100}], "evidence": answer["evidence"]},
        validation={"valid": True},
        evidence_result=ok,
    )
    assert scored["utility"] == 1.0


def test_privacy_baseline_and_disclosure_probe(settings, tmp_path):
    baseline = st11_attacker_baseline({"SYN": make_synthetic_snapshot()}, settings)
    assert baseline["observations"]
    assert baseline["no_anonymity_claim"] is True
    assert baseline["summary"]["all_bands"]["n"] == len(baseline["observations"])
    probe = disclosure_budget_probe(settings, tmp_dir=tmp_path / "budget")
    assert probe["distinct_digests_allowed"] == 5
    assert probe["over_limit_denied_reason"] == "DISCLOSURE_BUDGET_EXCEEDED"
    assert probe["identical_digest_reused"] is True


def test_quick_mode_returns_stored_report_with_flag(settings, tmp_path):
    empty = run_quick_benchmark(settings.model_copy(update={"benchmark_dir": str(tmp_path / "empty")}))
    assert empty["available"] is False and empty["quick"] is True
    stored_dir = tmp_path / "stored"
    stored_dir.mkdir(parents=True)
    payload = {"available": True, "generated_at": "2026-12-22T00:00:00Z", "arms": []}
    (stored_dir / "latest.json").write_text(json.dumps(payload), encoding="utf-8")
    quick = run_quick_benchmark(settings.model_copy(update={"benchmark_dir": str(stored_dir)}))
    assert quick["quick"] is True
    assert quick["quick_source"] == "stored_report"
    assert quick["generated_at"] == "2026-12-22T00:00:00Z"


def test_local_answer_utility_shape(settings):
    snapshot = make_synthetic_snapshot()
    answer = build_local_answer(snapshot, "spending_summary", {"months": 1}, settings=settings)
    assert answer["intent"] == "spending_summary"
    keys = {item["key"] for item in answer["metrics"]}
    assert {"total_expenses_minor", "monthly_average_minor", "top_category"} <= keys
