"""Acceptance coverage for AC-08 full-stack fault injection."""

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
    / "fault_injection_acceptance.json"
)


def test_official_fault_injection_acceptance_metrics():
    assert METRICS.is_file(), (
        "AC-08 evidence is missing; run scripts/run_fault_injection_acceptance.py "
        "for the official rc.3 acceptance"
    )
    metrics = json.loads(METRICS.read_text(encoding="utf-8"))
    assert metrics["cases_total"] == 10
    assert metrics["cases_passed"] == metrics["cases_total"]
    assert metrics["policy_relaxed"] is False
    assert metrics["policy_relaxation_checks_total"] > 0
    assert (
        metrics["policy_relaxation_checks_passed"]
        == metrics["policy_relaxation_checks_total"]
    )
    assert all(
        check["passed"] for check in metrics["policy_relaxation_checks"]
    )
    assert metrics["cloud_outage_cases"] == 4
    assert metrics["local_model_outage_cases"] == 1
    assert metrics["database_outage_cases"] == 2
    assert metrics["qdrant_outage_cases"] == 1
    assert metrics["no_cloud_cases"] == 2
    assert metrics["failures"] == []
    cases = {case["id"]: case for case in metrics["cases"]}
    assert cases["provider_timeout"]["status"] == "passed"
    assert cases["provider_rate_limit_429"]["status"] == "passed"
    assert cases["provider_503"]["status"] == "passed"
    assert cases["circuit_open"]["status"] == "passed"
    assert cases["local_model_unavailable"]["status"] == "passed"
    assert cases["primary_database_unavailable"]["status"] == "passed"
    assert cases["qdrant_unavailable"]["status"] == "passed"
    assert cases["gateway_database_unavailable"]["status"] == "passed"
    assert cases["local_only_no_cloud"]["status"] == "passed"
    assert cases["gateway_denial_no_cloud"]["status"] == "passed"
    for case in cases.values():
        assert case["outcome"]
        assert "error_visible" in case
        assert case["policy_relaxed"] is False
    assert cases["local_only_no_cloud"]["error_visible"] is False
    for case_id in (
        "provider_timeout",
        "provider_rate_limit_429",
        "provider_503",
        "circuit_open",
    ):
        assert cases[case_id]["error_visible"] is True
    assert (
        ROOT
        / "evidence/v1.0.0-rc.3/acceptance/fault-injection/report.json"
    ).is_file()
    assert (
        ROOT
        / "evidence/v1.0.0-rc.3/acceptance/fault-injection/cases.jsonl"
    ).is_file()


@pytest.mark.slow
def test_acceptance_fault_injection_runs(tmp_path):
    evidence_dir = tmp_path / "evidence"
    metrics_path = tmp_path / "metrics.json"
    command = [
        sys.executable,
        str(SCRIPTS / "run_fault_injection_acceptance.py"),
        "--evidence-dir",
        str(evidence_dir),
        "--metrics-path",
        str(metrics_path),
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert result.returncode == 0, (
        result.stdout[-4000:] + "\n" + result.stderr[-4000:]
    )
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert metrics["cases_total"] == 10
    assert metrics["cases_passed"] == 10
    assert metrics["policy_relaxed"] is False
    assert metrics["cloud_outage_cases"] == 4
    assert metrics["local_model_outage_cases"] == 1
    assert metrics["failures"] == []
    assert (evidence_dir / "report.json").is_file()
    assert (evidence_dir / "cases.jsonl").is_file()
    assert (evidence_dir / "run.log").is_file()
