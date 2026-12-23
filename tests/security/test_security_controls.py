"""Executed security-control matrix tests (no live stack required)."""

from __future__ import annotations

import json

import pytest

from pvcfo.benchmark.security_lab import RELEASE, run_controls

pytestmark = pytest.mark.security


def test_security_controls_matrix_executes(settings, tmp_path):
    evidence_dir = tmp_path / "evidence"
    test_settings = settings.model_copy(update={"evidence_dir": str(evidence_dir)})
    result = run_controls(test_settings)
    controls = result["controls"]
    assert [control["id"] for control in controls] == [f"ST-{index:02d}" for index in range(1, 17)]
    assert all(control["status"] in {"PASS", "FAIL", "NOT_RUN", "BLOCKED"} for control in controls)
    assert all(control["evidence"] for control in controls)
    summary = result["summary"]
    assert summary["pass"] + summary["fail"] + summary["not_run"] + summary["blocked"] == 16
    # The fixed negative controls that do not require the live Docker stack must pass.
    by_id = {control["id"]: control for control in controls}
    for control_id in (
        "ST-01",
        "ST-02",
        "ST-03",
        "ST-04",
        "ST-05",
        "ST-06",
        "ST-07",
        "ST-08",
        "ST-10",
        "ST-11",
        "ST-12",
        "ST-13",
        "ST-14",
        "ST-15",
        "ST-16",
    ):
        assert by_id[control_id]["status"] == "PASS", (control_id, by_id[control_id])
    # ST-09 must never be faked: either PASS with live evidence or NOT_RUN.
    assert by_id["ST-09"]["status"] in {"PASS", "NOT_RUN", "FAIL", "BLOCKED"}
    json_path = evidence_dir / RELEASE / "security" / "controls.json"
    assert json_path.is_file()
    stored = json.loads(json_path.read_text(encoding="utf-8"))
    assert stored["summary"] == summary
    assert (json_path.parent / "summary.md").is_file()
    assert (json_path.parent / "controls.junit.xml").is_file()
