"""Acceptance coverage for AC-06 decision-traceability evidence."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
METRICS = (
    ROOT
    / "evidence"
    / "v1.0.0-rc.3"
    / "metrics"
    / "decision_trace_acceptance.json"
)
ALL_INTENTS = {
    "spending_summary",
    "recurring_payments",
    "liquidity_forecast",
    "goal_feasibility",
    "fx_exposure",
    "portfolio_scenario",
}
CLOUD_INTENTS = {"liquidity_forecast", "goal_feasibility", "portfolio_scenario"}


def test_official_traceability_acceptance_metrics():
    assert METRICS.is_file(), (
        "AC-06 evidence is missing; run scripts/run_acceptance_trace.py "
        "for the official rc.3 acceptance"
    )
    metrics = json.loads(METRICS.read_text(encoding="utf-8"))
    assert metrics["displayed_decisions"] == 60
    assert metrics["valid_decisions"] >= 30
    assert metrics["valid_decisions"] == 30
    assert metrics["traced"] == metrics["valid_decisions"]
    assert metrics["trace_pct"] == 100.0
    assert metrics["all_traced"] is True
    for key in (
        "missing_snapshot",
        "missing_policy",
        "missing_evidence",
        "missing_ttl",
        "missing_trace",
        "missing_payload_hash",
        "missing_audit_chain",
    ):
        assert metrics[key] == 0, key
    assert metrics["invalid_proposals_accepted"] == 0
    assert metrics["invalid_proposals_attempted"] >= 38
    assert metrics["st12_status"] == "PASS"
    assert metrics["st12_validator_negative_controls"] >= 8
    assert metrics["st12_corpus_invalid_cases"] >= 30
    assert metrics["local_only_decisions"] == 30
    assert metrics["local_only_traced"] == 30
    assert metrics["local_only_all_traced"] is True
    assert metrics["local_only_trace_pct"] == 100.0
    assert metrics["audit_chains_valid"] is True
    assert set(metrics["intents_seen"]) == ALL_INTENTS
    assert metrics["profiles"] == [f"P{index:02d}" for index in range(1, 11)]
    modes = metrics["modes_by_intent"]
    for intent in CLOUD_INTENTS:
        assert modes[intent] == ["strict_hybrid"]
    for intent in ALL_INTENTS - CLOUD_INTENTS:
        assert modes[intent] == ["local_only"]
    assert metrics["failures"] == []
    assert all(not item["accepted"] for item in metrics["api_negative_controls"])
    assert metrics["api_negative_controls"]
    assert (
        ROOT
        / "evidence/v1.0.0-rc.3/acceptance/traceability/report.json"
    ).is_file()
    assert (
        ROOT
        / "evidence/v1.0.0-rc.3/acceptance/traceability/decisions.jsonl"
    ).is_file()


@pytest.mark.slow
def test_acceptance_traceability_p01_partial(tmp_path):
    evidence_dir = tmp_path / "evidence"
    metrics_path = tmp_path / "metrics.json"
    command = [
        sys.executable,
        str(SCRIPTS / "run_acceptance_trace.py"),
        "--profiles",
        "P01",
        "--evidence-dir",
        str(evidence_dir),
        "--metrics-path",
        str(metrics_path),
        "--allow-partial",
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, (
        result.stdout[-4000:] + "\n" + result.stderr[-4000:]
    )
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert metrics["partial_run"] is True
    assert metrics["valid_decisions"] == 3
    assert metrics["traced"] == 3
    assert metrics["trace_pct"] == 100.0
    assert metrics["all_traced"] is True
    assert metrics["invalid_proposals_accepted"] == 0
    assert metrics["st12_status"] == "PASS"
    assert metrics["local_only_decisions"] == 3
    assert metrics["local_only_all_traced"] is True
    assert metrics["audit_chains_valid"] is True
    assert metrics["failures"] == []
    assert (evidence_dir / "report.json").is_file()
    assert (evidence_dir / "decisions.jsonl").is_file()
    assert (evidence_dir / "run.log").is_file()
