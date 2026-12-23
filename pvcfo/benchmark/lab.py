"""Public lab entrypoints used by the CLI and API routes."""

from __future__ import annotations

import json
from typing import Any

from pvcfo.benchmark.harness import run_full_benchmark, run_quick_benchmark
from pvcfo.config import Settings

RELEASE = "v1.0.0-rc.2"


def latest_benchmark_report(settings: Settings) -> dict[str, Any]:
    """Return the frozen latest report or an explicit unavailable envelope."""

    path = settings.benchmark_path / "latest.json"
    if not path.is_file():
        return {
            "available": False,
            "message": "No frozen benchmark report yet. Run scripts/run_benchmark.py.",
            "label": "mock/replay",
            "live_status": "BLOCKED",
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "message": f"Stored report is unreadable: {type(exc).__name__}"}
    if isinstance(payload, dict):
        payload.setdefault("available", True)
        payload["report_path"] = payload.get(
            "report_path", "benchmarks/results/latest.json"
        )
        return payload
    return {"available": False, "message": "Stored report has an unexpected shape"}


def run_benchmark(settings: Settings, quick: bool = False) -> dict[str, Any]:
    """Run the frozen benchmark, or return the stored report for quick runs."""

    settings = settings or __import__("pvcfo.config", fromlist=["get_settings"]).get_settings()
    if quick:
        return run_quick_benchmark(settings)
    report = run_full_benchmark(settings)
    report.setdefault("available", True)
    report["quick"] = False
    return report


def security_controls_path(settings: Settings):
    return settings.evidence_path / RELEASE / "security" / "controls.json"


def latest_security_controls(settings: Settings) -> dict[str, Any]:
    path = security_controls_path(settings)
    if not path.is_file():
        return {
            "available": False,
            "message": "No security controls evidence yet. Run scripts/run_security_controls.py.",
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "message": f"Security evidence is unreadable: {type(exc).__name__}"}
    if not isinstance(payload, dict):
        return {"available": False, "message": "Security evidence has an unexpected shape"}
    payload = dict(payload)
    payload["available"] = True
    payload["evidence_path"] = str(path)
    return payload


def run_security_controls(settings: Settings) -> dict[str, Any]:
    from pvcfo.benchmark.security_lab import run_controls

    result = run_controls(settings)
    result.setdefault("available", True)
    return result


__all__ = [
    "latest_benchmark_report",
    "run_benchmark",
    "latest_security_controls",
    "run_security_controls",
]
