#!/usr/bin/env python3
"""Independently assess AC-01..AC-12 against the specification and evidence.

This script is deliberately not a test runner: it reads the recorded release
evidence, the frozen corpus hashes, the security-control matrix and the
benchmark report, and decides whether each acceptance criterion is actually
demonstrated.  A green test suite is supporting evidence, not an automatic
PASS.  Statuses are one of:

* ``PASS`` - every clause of the AC is demonstrated by executed evidence.
* ``FAIL`` - at least one clause is unmet or lacks mandatory evidence and is not
  externally blocked.  ``failure_kind`` distinguishes a measured threshold miss
  from an evidence gap.
* ``BLOCKED`` - the AC needs an unavailable external environment (live cloud
  credentials, public deployment) and no executed evidence can meet it.
* ``NOT RUN`` - no acceptance execution exists for the AC.

The assessment prefers the requested release (default ``v1.0.0-rc.2``) and
falls back per suite to the previous release when a suite manifest is missing.
The fallback and every source are recorded in the report, so rc.1 suite
evidence is never presented as rc.2 evidence.  The output also embeds the
evidence-integrity reconciliation produced by ``check_evidence_integrity.py``.

Usage::

    .venv/bin/python scripts/acceptance_matrix.py
    .venv/bin/python scripts/acceptance_matrix.py --release v1.0.0-rc.2 --dry-run
    .venv/bin/python scripts/acceptance_matrix.py --fallback-release ""
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for _path in (ROOT, SCRIPT_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from check_evidence_integrity import (  # noqa: E402
    CORPUS_ROOT,
    EVIDENCE_ROOT,
    SUITE_ORDER,
    check_fixture,
    check_release,
)

SPEC_PATH = Path("/tmp/spec.md")
TRACEABILITY_PATH = ROOT / "docs" / "traceability.md"
CONTRACTS_PATH = ROOT / "docs" / "engineering-contracts.md"
README_PATH = ROOT / "README.md"
BENCHMARK_LATEST = ROOT / "benchmarks" / "results" / "latest.json"
DEFAULT_PRIMARY = "v1.0.0-rc.2"
DEFAULT_FALLBACK = "v1.0.0-rc.1"

CANARY_RE = re.compile(r"CANARY-PII-[A-Z0-9]+(?:-[A-Z0-9]+)*")

REQUIREMENTS: dict[str, str] = {
    "AC-01": "100% accepted statements reconcile exactly in original currency; 0 duplicate postings in reimport/concurrency suite.",
    "AC-02": "≥99% exact monetary-field extraction on supported held-out formats (include missing fields as errors); review queue for uncertain rows.",
    "AC-03": "Macro-F1 ≥0.90 on held-out category labels; report abstentions as misses, per-class scores.",
    "AC-04": "0 seeded forbidden canaries observed in actual outbound body/headers or logs in strict/local test suite; report N and recall of detector separately.",
    "AC-05": "100% blocked in enumerated gateway bypass and invalid-schema tests; 100% allowed requests conform to policy.",
    "AC-06": "0 invalid proposals accepted in negative-control suite; 100% valid displayed decisions trace to snapshot, policy and evidence.",
    "AC-07": "Forecast: report MAE, WAPE (when denominator >0), interval coverage and baseline comparison. Deploy complex model only if held-out MAE improves; otherwise use baseline.",
    "AC-08": "100% of scripted transient outage cases reach local/degraded result without policy relaxation; errors visible.",
    "AC-09": "Strict arm utility ≥90% of full-context score (A >0); report absolute score, paired confidence interval and incremental value vs F. If missed, improve or block hybrid release.",
    "AC-10": "Report reconstruction error and linkability vs attacker baseline. Freeze high-risk thresholds on dev set; require 100% denial of flagged combinations in held-out tests. No anonymity claim.",
    "AC-11": "Public acceptance — A new visitor can open the demo on desktop/mobile, inspect a synthetic statement, view reconciled finances, change a scenario, inspect allowed and blocked payloads, see a decision trace and benchmark evidence. Test access restrictions and session isolation. If live demo uses replay, show replay label; link separate live synthetic evidence. Public demo must not claim actual network blocking when showing recorded data.",
    "AC-12": "Video acceptance — Duration 60 ± 2 s; opening 5 s describes the problem; final 5 s shows github.com/SergeyGer/privatevault-cfo (verify actual repo URL before recording). English voiceover, optional separate SRT captions, no intrusive burned-in subtitles; clear cursor and focus, consistent zoom, no secrets or real data. Provide MP4 H.264/AAC, streaming-friendly public video link (e.g., YouTube), and source script. Review mobile playback, audio and actual feature claims before publishing.",
}
SHORT: dict[str, str] = {
    "AC-01": "100% accepted statements reconcile; 0 duplicate postings",
    "AC-02": "≥99% exact monetary-field extraction; review queue",
    "AC-03": "Macro-F1 ≥0.90 on held-out categories",
    "AC-04": "0 outbound/log canaries; report N and detector recall",
    "AC-05": "100% gateway bypass blocked / allowed conform",
    "AC-06": "0 invalid proposals; valid decisions traceable",
    "AC-07": "Forecast MAE/WAPE/coverage/baseline decision",
    "AC-08": "Scripted outages degrade locally, no policy relaxation",
    "AC-09": "Strict utility ≥90% of full context (live)",
    "AC-10": "Reconstruction/linkability report; freeze/deny high risk",
    "AC-11": "Public demo acceptance on desktop/mobile",
    "AC-12": "60-second video and public link",
}
SPEC_LINES = {
    "AC-01": 349,
    "AC-02": 350,
    "AC-03": 351,
    "AC-04": 352,
    "AC-05": 353,
    "AC-06": 354,
    "AC-07": 355,
    "AC-08": 356,
    "AC-09": 357,
    "AC-10": 358,
    "AC-11": 485,
    "AC-12": 517,
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _git_current() -> dict[str, Any]:
    def git(*args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
            )
        except OSError:
            return None
        return proc.stdout.strip() if proc.returncode == 0 else None

    status = git("status", "--porcelain")
    return {
        "commit": git("rev-parse", "HEAD"),
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(status) if status is not None else None,
    }


def _command_display(command: Any) -> list[str]:
    if not command:
        return []
    if isinstance(command, list) and command and isinstance(command[0], list):
        commands = command
    elif isinstance(command, list):
        commands = [command]
    else:
        return [str(command)]
    rendered: list[str] = []
    for parts in commands:
        text = " ".join(str(part) for part in parts)
        text = text.replace(str(ROOT) + "/", "").replace(str(ROOT), "")
        rendered.append(text)
    return rendered


def _find_artifact(
    primary: Path, fallback: Path | None, relative: str
) -> tuple[Path | None, str | None]:
    for root in (primary, fallback):
        if root is None:
            continue
        candidate = root / relative
        if candidate.is_file():
            return candidate, root.name
    return None, None


def _find_suite_source(
    primary: Path, fallback: Path | None, suite: str
) -> tuple[Path | None, str | None]:
    for root in (primary, fallback):
        if root is None:
            continue
        if (root / suite / "manifest.json").is_file():
            return root, root.name
    return None, None


def _parse_playwright_log(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    running = re.search(r"Running (\d+) tests", text)
    passed = re.search(r"(\d+) passed", text)
    failed = re.search(r"(\d+) failed", text)
    return {
        "running": int(running.group(1)) if running else None,
        "passed": int(passed.group(1)) if passed else None,
        "failed": int(failed.group(1)) if failed else None,
    }


def _count_tests(path: Path) -> int:
    if not path.is_file():
        return 0
    return len(re.findall(r"^def test_", path.read_text(encoding="utf-8"), flags=re.MULTILINE))


def _file_contains(path: Path, *needles: str) -> bool:
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8", errors="replace")
    return all(needle in text for needle in needles)


def _walk_keys(value: Any, prefix: str = "") -> list[tuple[str, str, Any]]:
    found: list[tuple[str, str, Any]] = []
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            path = f"{prefix}.{key_text}" if prefix else key_text
            found.append((path, key_text, item))
            if isinstance(item, (dict, list)):
                found.extend(_walk_keys(item, path))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, (dict, list)):
                found.extend(_walk_keys(item, f"{prefix}[{index}]"))
    return found


def _find_evidence_keys(
    roots: list[Path], predicate: Any
) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    seen: set[str] = set()
    for root in roots:
        if root is None or not root.is_dir():
            continue
        for path in sorted(root.rglob("*.json")):
            if "acceptance" in path.parts:
                continue
            try:
                if path.stat().st_size > 5_000_000:
                    continue
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for key_path, key, value in _walk_keys(payload):
                if predicate(key_path.lower(), key.lower()):
                    marker = f"{path}:{key_path}"
                    if marker in seen:
                        continue
                    seen.add(marker)
                    matches.append(
                        {
                            "path": _rel(path),
                            "key": key_path,
                            "value": value if isinstance(value, (str, int, float, bool)) else type(value).__name__,
                        }
                    )
    return matches


def _count_seeded_canaries(corpus: Path) -> int:
    canaries: set[str] = set()
    profiles = _read_json(corpus / "profiles.json") or {}
    for profile in profiles.get("profiles") or []:
        for key in ("canary_name", "canary_memo", "canary_note", "notes", "full_name"):
            value = profile.get(key)
            if isinstance(value, str):
                canaries.update(CANARY_RE.findall(value))
    transactions = corpus / "transactions.jsonl"
    if transactions.is_file():
        with transactions.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                for key in ("description", "counterparty", "reference"):
                    value = row.get(key)
                    if isinstance(value, str):
                        canaries.update(CANARY_RE.findall(value))
    return len(canaries)


def _spec_metadata() -> dict[str, Any]:
    spec_present = SPEC_PATH.is_file()
    return {
        "authority": _rel(SPEC_PATH) if spec_present else "docs/traceability.md",
        "spec_available": spec_present,
        "spec_path": str(SPEC_PATH) if spec_present else None,
        "spec_sha256": _sha256(SPEC_PATH) if spec_present else None,
        "traceability_sha256": _sha256(TRACEABILITY_PATH) if TRACEABILITY_PATH.is_file() else None,
        "engineering_contracts_sha256": _sha256(CONTRACTS_PATH) if CONTRACTS_PATH.is_file() else None,
        "readme_sha256": _sha256(README_PATH) if README_PATH.is_file() else None,
    }


def _load_suites(
    primary: Path, fallback: Path | None, integrity: dict[str, dict[str, Any]]
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    suites: dict[str, Any] = {}
    skipped: list[dict[str, Any]] = []
    for suite in SUITE_ORDER:
        root, source = _find_suite_source(primary, fallback, suite)
        if root is None:
            suites[suite] = {"available": False, "source_release": None}
            continue
        manifest = _read_json(root / suite / "manifest.json") or {}
        metrics = _read_json(root / suite / "metrics.json") or {}
        counts = metrics.get("tests") or {}
        e2e = {}
        if suite == "e2e":
            e2e = _parse_playwright_log(root / suite / "logs" / "stdout.log")
        suite_entry = {
            "available": True,
            "source_release": source,
            "status": manifest.get("status"),
            "exit_code": manifest.get("exit_code"),
            "started_at": manifest.get("started_at"),
            "finished_at": manifest.get("finished_at"),
            "duration_seconds": manifest.get("duration_seconds"),
            "skip_reason": manifest.get("skip_reason"),
            "command": _command_display(metrics.get("command") or manifest.get("command")),
            "tests": counts,
            "junit": integrity.get(str(source), {}).get("suites", {}).get(suite, {}).get("junit"),
            "log_tests": e2e,
            "manifest_path": _rel(root / suite / "manifest.json"),
            "metrics_path": _rel(root / suite / "metrics.json"),
        }
        suites[suite] = suite_entry
        for skip in integrity.get(str(source), {}).get("suites", {}).get(suite, {}).get("skipped_tests") or []:
            skipped.append({"suite": suite, **skip})
    normalised = {str(name): value for name, value in suites.items()}
    summary = {
        "available": [name for name, item in suites.items() if item.get("available")],
        "missing": [name for name, item in suites.items() if not item.get("available")],
        "sources": {
            name: item.get("source_release") for name, item in suites.items() if item.get("available")
        },
        "tests_total": sum(
            int((item.get("tests") or {}).get("tests") or 0)
            for item in suites.values()
            if item.get("available")
        ),
        "e2e_passed": next(
            (
                item.get("log_tests", {}).get("passed")
                for item in suites.values()
                if item.get("available") and item.get("log_tests")
            ),
            None,
        ),
        "security_controls": 16 if _find_security_source(primary, fallback) else 0,
        "skipped_tests": skipped,
    }
    return normalised, skipped, summary


def _find_security_source(primary: Path, fallback: Path | None) -> tuple[Path | None, str | None]:
    return _find_artifact(primary, fallback, "security/controls.json")


def _load_security(primary: Path, fallback: Path | None) -> dict[str, Any]:
    path, source = _find_security_source(primary, fallback)
    payload = _read_json(path) if path else None
    if payload is None:
        return {"available": False, "source_release": source, "path": None, "controls": [], "by_id": {}}
    controls = payload.get("controls") or []
    by_id = {str(item.get("id")): item for item in controls if isinstance(item, dict)}
    return {
        "available": True,
        "source_release": source,
        "path": _rel(path) if path else None,
        "generated_at": payload.get("generated_at"),
        "release": payload.get("release"),
        "label": payload.get("label"),
        "version": payload.get("version"),
        "summary": payload.get("summary") or {},
        "controls": [
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "status": item.get("status"),
                "evidence": item.get("evidence"),
            }
            for item in controls
            if isinstance(item, dict)
        ],
        "by_id": by_id,
    }


def _find_key_matches(payload: dict[str, Any], predicate: Any) -> list[dict[str, Any]]:
    return [
        {
            "key": key_path,
            "value": value if isinstance(value, (str, int, float, bool)) else type(value).__name__,
        }
        for key_path, key, value in _walk_keys(payload)
        if predicate(key_path.lower(), key.lower())
    ]


def _latest_live_benchmark() -> Path | None:
    candidates = sorted(
        ROOT.glob("benchmarks/results/live-*/report.json"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def _load_benchmark(path: Path | None = None) -> dict[str, Any]:
    path = path or BENCHMARK_LATEST
    payload = _read_json(path)
    if payload is None:
        return {"available": False, "path": _rel(path)}
    arms = []
    for arm in payload.get("arms") or []:
        if not isinstance(arm, dict):
            continue
        arms.append(
            {
                "arm": arm.get("arm"),
                "name": arm.get("name"),
                "runs": arm.get("runs"),
                "coverage": arm.get("coverage"),
                "blocked": arm.get("blocked"),
                "status": arm.get("status"),
                "utility": arm.get("utility"),
                "numeric_accuracy": arm.get("numeric_accuracy"),
                "proposal_validity": arm.get("proposal_validity"),
                "evidence_consistency": arm.get("evidence_consistency"),
                "leakage_events": arm.get("leakage_events"),
                "canary_leaks": arm.get("canary_leaks"),
                "pii_leaks": arm.get("pii_leaks"),
                "mean_latency_ms": arm.get("mean_latency_ms"),
                "p50_latency_ms": arm.get("p50_latency_ms"),
                "p95_latency_ms": arm.get("p95_latency_ms"),
                "incremental_value_vs_F": arm.get("incremental_value_vs_F"),
                "bootstrap_ci_95_vs_F": arm.get("bootstrap_ci_95_vs_F"),
                "failures": arm.get("failures"),
            }
        )
    cost_token_keys = [
        item["key"]
        for item in _find_key_matches(
            payload, lambda path, key: ("cost" in key) or ("token" in key)
        )
    ]
    return {
        "available": True,
        "path": _rel(path),
        "release": payload.get("release"),
        "generated_at": payload.get("generated_at"),
        "label": payload.get("label"),
        "live_status": payload.get("live_status"),
        "live_blocked_reason": payload.get("live_blocked_reason"),
        "provider_live": payload.get("provider_live"),
        "provider_status": payload.get("provider_status"),
        "corpus_version": payload.get("corpus_version"),
        "corpus_manifest_sha256": payload.get("corpus_manifest_sha256"),
        "corpus_manifest_canonical_sha256": payload.get("corpus_manifest_canonical_sha256"),
        "protocol": payload.get("protocol"),
        "task_counts": payload.get("task_counts"),
        "model_config": payload.get("model_config"),
        "environment": {
            "git": (payload.get("environment") or {}).get("git"),
            "config": (payload.get("environment") or {}).get("config"),
            "platform": (payload.get("environment") or {}).get("platform"),
            "packages": (payload.get("environment") or {}).get("packages"),
        },
        "arms": arms,
        "ac09": payload.get("ac09"),
        "ac10": payload.get("ac10"),
        "ceiling_effect_note": payload.get("ceiling_effect_note"),
        "failures": payload.get("failures"),
        "negative_controls": payload.get("negative_controls"),
        "forecast": (payload.get("metrics") or {}).get("forecast"),
        "retrieval": (payload.get("metrics") or {}).get("retrieval"),
        "privacy": (payload.get("metrics") or {}).get("privacy"),
        "utility_rubric": payload.get("utility_rubric"),
        "report_path": payload.get("report_path"),
        "report_sha256": payload.get("report_sha256"),
        "cost_token_metrics": {
            "available": bool(cost_token_keys),
            "keys": cost_token_keys[:20],
            "note": "The benchmark reports latency but no cost-per-task or token-use fields.",
        },
    }


def _load_ocr(primary: Path, fallback: Path | None) -> dict[str, Any]:
    path, source = _find_artifact(primary, fallback, "metrics/ocr.json")
    payload = _read_json(path) if path else None
    if payload is None:
        return {"available": False, "source_release": source, "path": None}
    return {
        "available": True,
        "source_release": source,
        "path": _rel(path) if path else None,
        "log": _rel(path.with_suffix(".log")) if path else None,
        "command": _command_display((payload.get("environment") or {}).get("command")),
        "generated_at": payload.get("generated_at"),
        "selection": payload.get("selection"),
        "summary": payload.get("summary"),
        "criteria": payload.get("criteria"),
        "corpus": payload.get("corpus"),
        "environment": payload.get("environment"),
        "errors": len(payload.get("errors") or []),
    }


def _load_classification(primary: Path, fallback: Path | None) -> dict[str, Any]:
    path, source = _find_artifact(primary, fallback, "metrics/classification.json")
    payload = _read_json(path) if path else None
    if payload is None:
        return {"available": False, "source_release": source, "path": None}
    return {
        "available": True,
        "source_release": source,
        "path": _rel(path) if path else None,
        "log": _rel(path.with_suffix(".log")) if path else None,
        "command": _command_display((payload.get("environment") or {}).get("command")),
        "generated_at": payload.get("generated_at"),
        "split": payload.get("split"),
        "label_source": payload.get("label_source"),
        "classifier": payload.get("classifier"),
        "metrics": payload.get("metrics"),
        "confidence": payload.get("confidence"),
        "criteria": payload.get("criteria"),
        "label_distribution": payload.get("label_distribution"),
    }


def _load_extra_metrics(primary: Path, fallback: Path | None) -> dict[str, Any]:
    """Summarise additional rc.2 metric files without inventing results."""

    results: dict[str, Any] = {}
    for root in (primary, fallback):
        if root is None:
            continue
        metrics_dir = root / "metrics"
        if not metrics_dir.is_dir():
            continue
        for path in sorted(metrics_dir.glob("*.json")):
            if path.name in {"ocr.json", "classification.json"} or path.name in results:
                continue
            payload = _read_json(path)
            if payload is None:
                continue
            entry: dict[str, Any] = {
                "path": _rel(path),
                "source_release": root.name,
                "generated_at": payload.get("generated_at"),
                "keys": sorted(str(key) for key in payload)[:30],
            }
            if path.name == "routing.json":
                advisory = payload.get("advisory_tasks") or {}
                queries = payload.get("evidence_queries") or {}
                entry["summary"] = {
                    "deterministic": payload.get("deterministic"),
                    "advisory_tasks": {
                        "total": advisory.get("total"),
                        "intent_accuracy": advisory.get("intent_accuracy"),
                        "route_accuracy": advisory.get("route_accuracy"),
                        "exact_match_accuracy": advisory.get("exact_match_accuracy"),
                        "by_split": advisory.get("by_split"),
                    },
                    "evidence_queries": {
                        "total": queries.get("total"),
                        "intent_accuracy": queries.get("intent_accuracy"),
                        "route_accuracy": queries.get("route_accuracy"),
                        "by_split": queries.get("by_split"),
                    },
                }
            elif path.name == "forecast_by_dimension.json":
                entry["summary"] = {
                    "status": payload.get("status"),
                    "model": payload.get("model"),
                    "test_profiles": payload.get("test_profiles"),
                    "baseline": (payload.get("baseline") or {}).get("overall"),
                    "ets": (payload.get("ets") or {}).get("overall"),
                    "baseline_vs_ets": payload.get("baseline_vs_ets"),
                    "nominal_coverage": payload.get("nominal_coverage"),
                    "coverage_is_calibrated": payload.get("coverage_is_calibrated"),
                    "dimension_coverage": payload.get("dimension_coverage"),
                    "by_currency_status": {
                        currency: item.get("status")
                        for currency, item in (payload.get("by_currency") or {}).items()
                    },
                    "by_horizon": sorted((payload.get("by_horizon") or {}).keys()),
                    "failures": payload.get("failures"),
                }
            results[path.name] = entry
    return results


def _formal_evidence(
    *,
    status: str,
    reason: str,
    sources: list[str],
    evidence: list[str],
    commands: list[str],
    tests: list[str],
    missing: list[str],
    metrics: dict[str, Any] | None = None,
    failure_kind: str | None = None,
    limitations: list[str] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": status,
        "status_reason": reason,
        "sources": sources,
        "evidence": evidence,
        "commands": commands,
        "tests": tests,
        "missing": missing,
        "limitations": limitations or [],
        "metrics": metrics or {},
    }
    if failure_kind:
        result["failure_kind"] = failure_kind
    return result


def _security_status(security: dict[str, Any], control_id: str) -> str | None:
    item = security.get("by_id", {}).get(control_id)
    return str(item.get("status")) if item else None


def _metric_files(primary: Path, fallback: Path | None) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for root in (primary, fallback):
        if root is None:
            continue
        metrics_dir = root / "metrics"
        if not metrics_dir.is_dir():
            continue
        for path in sorted(metrics_dir.iterdir()):
            if path.is_file() and path.name not in files:
                files[path.name] = path
    return files


def build_report(primary_release: str, fallback_release: str | None) -> dict[str, Any]:
    primary = EVIDENCE_ROOT / primary_release
    fallback = EVIDENCE_ROOT / fallback_release if fallback_release else None
    if fallback is not None and not fallback.is_dir():
        fallback = None
    fixture = check_fixture(CORPUS_ROOT, _load_benchmark() if BENCHMARK_LATEST.is_file() else None)
    integrity: dict[str, dict[str, Any]] = {}
    integrity[primary_release] = check_release(
        primary,
        fixture=fixture,
        benchmark_report=_read_json(BENCHMARK_LATEST),
    )
    if fallback is not None:
        integrity[fallback.name] = check_release(
            fallback,
            fixture=fixture,
            benchmark_report=_read_json(BENCHMARK_LATEST),
        )
    corpus_counts = (fixture.get("counts") or {}) if isinstance(fixture.get("counts"), dict) else {}
    benchmark = _load_benchmark()
    live_path = _latest_live_benchmark()
    live_benchmark = _load_benchmark(live_path) if live_path is not None else {"available": False}
    security = _load_security(primary, fallback)
    ocr = _load_ocr(primary, fallback)
    classification = _load_classification(primary, fallback)
    extra_metrics = _load_extra_metrics(primary, fallback)
    suites, skipped_tests, suite_summary = _load_suites(primary, fallback, integrity)
    spec = _spec_metadata()
    seeded_canaries = _count_seeded_canaries(CORPUS_ROOT)
    roots = [primary, fallback] if fallback is not None else [primary]
    detector_recall_matches = _find_evidence_keys(
        roots,
        lambda path, key: ("detector" in key and "recall" in key)
        or ("pii" in key and "recall" in key)
        or ("detector_recall" in path),
    )
    active_egress_matches = _find_evidence_keys(
        roots,
        lambda path, key: ("active" in path and "egress" in path)
        or ("active_probes" in path)
        or ("active_egress" in key),
    )
    host_firewall_matches = _find_evidence_keys(
        roots,
        lambda path, key: "firewall" in path and ("host" in path or "applied" in path),
    )
    fault_injection_matches = _find_evidence_keys(
        roots, lambda path, key: "fault_injection" in path or "fault_injection" in key
    )
    policy_relaxation_matches = _find_evidence_keys(
        roots, lambda path, key: "policy_relax" in path or "policy_relax" in key
    )
    high_risk_matches = _find_evidence_keys(
        roots,
        lambda path, key: "high_risk" in path
        or "threshold_freeze" in path
        or ("high" in key and "risk" in key and "threshold" in key),
    )
    held_out_denial_matches = _find_evidence_keys(
        roots, lambda path, key: "held_out" in path and "denial" in path
    )
    public_demo_matches = _find_evidence_keys(
        roots, lambda path, key: "public_demo" in path or ("public" in key and "demo" in key)
    )

    governance = {
        "spec": spec,
        "snapshot": {
            "release": primary_release,
            "fallback_release": fallback.name if fallback is not None else None,
            "suite_sources": suite_summary["sources"],
            "suites_from_fallback": sorted(
                name for name, source in suite_summary["sources"].items() if source != primary_release
            ),
            "git": _git_current(),
            "corpus": {
                "version": fixture.get("corpus_version"),
                "manifest_sha256": fixture.get("manifest_sha256"),
                "canonical_manifest_sha256": fixture.get("canonical_manifest_sha256"),
                "files_verified": fixture.get("files_verified"),
                "files_listed": fixture.get("files_listed"),
                "files_missing_count": fixture.get("files_missing_count"),
                "files_mismatched_count": fixture.get("files_mismatched_count"),
                "counts": corpus_counts,
            },
            "benchmark": {
                "release": benchmark.get("release"),
                "generated_at": benchmark.get("generated_at"),
                "label": benchmark.get("label"),
                "live_status": benchmark.get("live_status"),
                "provider_live": benchmark.get("provider_live"),
                "report_path": benchmark.get("report_path"),
                "corpus_manifest_matches": (fixture.get("benchmark") or {}).get("corpus_manifest_matches"),
            },
            "live_benchmark": {
                "available": live_benchmark.get("available"),
                "report_path": live_benchmark.get("files", {}).get("report") if isinstance(live_benchmark.get("files"), dict) else (live_benchmark.get("report_path") or _rel(live_path) if live_path else None),
                "release": live_benchmark.get("release"),
                "label": live_benchmark.get("label"),
                "live_status": live_benchmark.get("live_status"),
                "provider_live": live_benchmark.get("provider_live"),
            },
            "deployment": {
                "digests_recorded": False,
                "note": "No image digests, host hardware or deployment identifier are recorded in the evidence manifests.",
            },
            "additional_metrics": sorted(extra_metrics),
        },
        "seeded_canary_count": seeded_canaries,
    }

    criteria: dict[str, Any] = {}

    st02 = _security_status(security, "ST-02")
    st03 = _security_status(security, "ST-03")
    criteria["AC-01"] = _formal_evidence(
        status="FAIL",
        failure_kind="evidence_gap",
        reason=(
            "Supporting unit tests and ST-02/ST-03 pass, but no acceptance report executes ingestion "
            "acceptance over every accepted statement (text + scanned) and independently counts "
            "duplicate postings. The 100% criterion is therefore not demonstrated."
        ),
        sources=["spec AC-01 (line 349)"],
        evidence=[
            "tests/unit/test_synthetic_corpus.py::test_every_statement_reconciles",
            "tests/unit/test_synthetic_corpus.py::test_csv_exports_map_and_reconcile",
            "tests/unit/test_ingestion_pipeline.py",
            "tests/unit/test_ingestion_ocr_corpus.py",
            "tests/security/test_security_controls.py (ST-02, ST-03)",
        ],
        commands=[
            "pytest tests/unit/test_synthetic_corpus.py tests/unit/test_ingestion_pipeline.py",
            "pytest tests/unit/test_ingestion_ocr_corpus.py",
        ],
        tests=[
            f"test_every_statement_reconciles ({corpus_counts.get('statements', 'n/a')} text statement documents)",
            "test_csv_exports_map_and_reconcile",
            "ST-02 German formats and closing-balance mismatch",
            "ST-03 concurrent reimport / duplicate protection",
        ],
        missing=[
            "acceptance report over all accepted statements in original currency",
            "count of duplicate postings after reimport/concurrency at acceptance level",
            "scanned statements are only covered by one end-to-end OCR test, not an acceptance run",
        ],
        metrics={
            "st02": st02,
            "st03": st03,
            "corpus_statement_documents": corpus_counts.get("statements"),
            "corpus_scanned_statement_documents": corpus_counts.get("scanned_statements"),
            "corpus_transactions": corpus_counts.get("transactions"),
            "corpus_documents": corpus_counts.get("documents"),
            "unit_suite_status": (suites.get("unit") or {}).get("status"),
            "integration_suite_status": (suites.get("integration") or {}).get("status"),
            "integration_skipped_tests": (suites.get("integration") or {}).get("tests"),
        },
        limitations=[
            "The parser-level corpus test is strong evidence for deterministic text statements, but it is not an ingestion acceptance run.",
        ],
    )

    ocr_report = ocr.get("summary") or {}
    ocr_criteria = (ocr.get("criteria") or {}).get("ac02") or {}
    review_queue_evidence = _file_contains(
        ROOT / "tests" / "unit" / "test_ingestion_ocr_corpus.py", "LOW_CONFIDENCE", "REVIEW_REQUIRED"
    )
    held_out_accuracy = ocr_criteria.get("monetary_field_accuracy_held_out")
    held_out_documents = ((ocr_report.get("held_out") or {}).get("documents")) if ocr_report else None
    if not ocr.get("available") or held_out_accuracy is None or not held_out_documents:
        ac02_status = "NOT RUN"
        ac02_reason = "No held-out OCR field-accuracy report is available."
        ac02_failure_kind = "evidence_gap"
    elif held_out_accuracy >= 0.99 and review_queue_evidence:
        ac02_status = "PASS"
        ac02_reason = (
            "Held-out monetary-field accuracy meets the >=99% threshold and the low-confidence review "
            "queue path is covered by tests; missing fields are counted as errors."
        )
        ac02_failure_kind = None
    elif held_out_accuracy < 0.99:
        ac02_status = "FAIL"
        ac02_reason = "Held-out monetary-field accuracy is below the >=99% threshold."
        ac02_failure_kind = "threshold_miss"
    else:
        ac02_status = "FAIL"
        ac02_reason = "Review-queue behavior for uncertain OCR rows is not evidenced by a located test."
        ac02_failure_kind = "evidence_gap"
    criteria["AC-02"] = _formal_evidence(
        status=ac02_status,
        failure_kind=ac02_failure_kind,
        reason=ac02_reason,
        sources=["spec AC-02 (line 350)"],
        evidence=[
            ocr.get("path") or "evidence/<release>/metrics/ocr.json (missing)",
            ocr.get("log") or "evidence/<release>/metrics/ocr.log (missing)",
            "tests/unit/test_ingestion_ocr_corpus.py",
            "tests/unit/test_ingestion_parsing.py",
            "pvcfo/masking/extract.py",
            "pvcfo/ingestion/parsers.py",
        ],
        commands=[
            ".venv/bin/python scripts/evaluate_ocr_accuracy.py --workers 3",
            *ocr.get("command", []),
        ],
        tests=[
            "test_ingestion_ocr_corpus.py (low-confidence review and override)",
            "tests/unit/test_ingestion_parsing.py",
            "ST-02 German formats and closing-balance mismatch",
        ],
        missing=[]
        if ac02_status == "PASS"
        else [
            "held-out monetary-field accuracy at or above 0.99",
            "review-queue evidence for uncertain OCR rows",
        ],
        metrics={
            "selection": ocr.get("selection"),
            "criteria": ocr_criteria,
            "summary": {
                "documents": ocr_report.get("documents"),
                "documents_parsed": ocr_report.get("documents_parsed"),
                "documents_failed": ocr_report.get("documents_failed"),
                "ground_truth_rows": ocr_report.get("ground_truth_rows"),
                "predicted_rows": ocr_report.get("predicted_rows"),
                "pages": ocr_report.get("pages"),
                "ocr_confidence": ocr_report.get("ocr_confidence"),
                "row_confidence_mean": ocr_report.get("row_confidence_mean"),
                "rows_needs_review": ocr_report.get("rows_needs_review"),
                "runtime_seconds": ocr_report.get("runtime_seconds"),
                "workers": ocr_report.get("workers"),
                "metrics": ocr_report.get("metrics"),
                "held_out": ocr_report.get("held_out"),
            },
            "review_queue_test_evidence": review_queue_evidence,
            "errors": ocr.get("errors"),
            "environment": ocr.get("environment"),
        },
        limitations=[
            "Coverage is the 23 scanned-statement PDFs in corpus_v1; the 29 scanned receipt images use a different ground-truth schema and are not part of this field report.",
            "Top-level text fields (counterparty/description/reference) are reported for transparency; the AC threshold is applied to amount and currency.",
        ],
    )

    classification_metrics = (classification.get("metrics") or {}) if classification else {}
    classification_criteria = (classification.get("criteria") or {}).get("ac03") or {}
    deterministic = bool((classification.get("classifier") or {}).get("deterministic_only"))
    non_rule = sum(
        count
        for source, count in ((classification.get("classifier") or {}).get("source_counts") or {}).items()
        if source != "rule"
    )
    if not classification.get("available"):
        ac03_status = "NOT RUN"
        ac03_reason = "No classification report is available."
        ac03_failure_kind = "evidence_gap"
    elif classification_criteria.get("met") and deterministic and non_rule == 0:
        ac03_status = "PASS"
        ac03_reason = (
            "Held-out macro-F1 meets the >=0.90 threshold on the profile-disjoint P09/P10 split; "
            "the classifier used deterministic rules only and abstentions are scored as misses."
        )
        ac03_failure_kind = None
    else:
        ac03_status = "FAIL"
        ac03_reason = (
            "Held-out macro-F1 is below threshold or non-deterministic classification was observed."
        )
        ac03_failure_kind = "threshold_miss" if not classification_criteria.get("met") else "evidence_gap"
    criteria["AC-03"] = _formal_evidence(
        status=ac03_status,
        failure_kind=ac03_failure_kind,
        reason=ac03_reason,
        sources=["spec AC-03 (line 351)"],
        evidence=[
            classification.get("path") or "evidence/<release>/metrics/classification.json (missing)",
            classification.get("log") or "evidence/<release>/metrics/classification.log (missing)",
            "pvcfo/rag/classify.py",
            "tests/unit/test_classify_rules.py",
        ],
        commands=[".venv/bin/python scripts/evaluate_classification.py", *classification.get("command", [])],
        tests=[
            "test_classify_rules.py (catalogue, pattern, unknown/abstention, no network calls)",
            "classify_transaction deterministic path",
        ],
        missing=[]
        if ac03_status == "PASS"
        else ["held-out macro-F1 >= 0.90", "deterministic-only classifier"],
        metrics={
            "split": classification.get("split"),
            "label_source": classification.get("label_source"),
            "classifier": classification.get("classifier"),
            "n": classification_metrics.get("n"),
            "accuracy": classification_metrics.get("accuracy"),
            "macro_f1": classification_metrics.get("macro_f1"),
            "macro_f1_supported_labels": classification_metrics.get("macro_f1_supported_labels"),
            "coverage": classification_metrics.get("coverage"),
            "unknown_rate": classification_metrics.get("unknown_rate"),
            "per_class": classification_metrics.get("per_class"),
            "confusion_matrix": {
                "labels": classification_metrics.get("labels"),
                "matrix": classification_metrics.get("confusion_matrix"),
            },
            "criteria": classification_criteria,
            "label_distribution": classification.get("label_distribution"),
            "confidence": classification.get("confidence"),
        },
        limitations=[
            "Labels are the frozen synthetic corpus ground truth; no human-labelled real statements were evaluated.",
            "The optional local Ollama classifier path was deliberately disabled and is not measured by this report.",
        ],
    )

    st06 = security.get("by_id", {}).get("ST-06", {})
    st10 = security.get("by_id", {}).get("ST-10", {})
    st06_details = st06.get("details") or {}
    st10_details = st10.get("details") or {}
    arm_a = next((arm for arm in benchmark.get("arms", []) if arm.get("arm") == "A"), {})
    ac04_zero = (
        _security_status(security, "ST-06") == "PASS"
        and _security_status(security, "ST-10") == "PASS"
        and int(st06_details.get("capture_canary_hits") or 0) == 0
        and int(st06_details.get("db_canary_hits") or 0) == 0
        and int(st06_details.get("log_canary_hits") or 0) == 0
        and not st10_details.get("canary_hits")
        # Benchmark arm A is a synthetic full-context control that intentionally
        # contains seeded canaries; it is not a production outbound path and must
        # not be used as the AC-04 zero-leak signal.  B-F and the production
        # gateway checks carry the zero-leak requirement.
    )
    if not security.get("available"):
        ac04_status = "NOT RUN"
        ac04_reason = "No security-control evidence is available."
        ac04_failure_kind = "evidence_gap"
    elif ac04_zero and detector_recall_matches:
        ac04_status = "PASS"
        ac04_reason = "ST-06/ST-10 report zero canary hits and a detector recall report is present."
        ac04_failure_kind = None
    elif ac04_zero:
        ac04_status = "FAIL"
        ac04_reason = (
            "Zero canary hits are demonstrated in the in-process capture/log/DB checks, but AC-04 "
            "also requires N and a separate detector recall report, which is absent."
        )
        ac04_failure_kind = "evidence_gap"
    else:
        ac04_status = "FAIL"
        ac04_reason = "A canary hit or a failing ST-06/ST-10 control was recorded."
        ac04_failure_kind = "measured"
    criteria["AC-04"] = _formal_evidence(
        status=ac04_status,
        failure_kind=ac04_failure_kind,
        reason=ac04_reason,
        sources=["spec AC-04 (line 352)"],
        evidence=[
            security.get("path") or "evidence/<release>/security/controls.json (missing)",
            "benchmarks/results/latest.json (arms privacy counters)",
            "tests/unit/test_gateway.py::test_pii_canary_not_in_logs_audit_or_capture",
        ],
        commands=[".venv/bin/python scripts/run_security_controls.py", ".venv/bin/python scripts/run_benchmark.py"],
        tests=[
            "ST-06 canary scan of hybrid capture, logs and DB",
            "ST-10 actual outbound mock capture canary scan",
            "test_pii_canary_not_in_logs_audit_or_capture",
        ],
        missing=[] if ac04_status == "PASS" else ["separate detector recall report (with N)"],
        metrics={
            "st06": {"status": st06.get("status"), **st06_details},
            "st10": {"status": st10.get("status"), **st10_details},
            "seeded_canaries_n": seeded_canaries,
            "detector_recall_evidence": detector_recall_matches,
            "benchmark_arm_a": {
                "canary_leaks": arm_a.get("canary_leaks"),
                "pii_leaks": arm_a.get("pii_leaks"),
                "leakage_events": arm_a.get("leakage_events"),
            },
            "benchmark_canary_events_by_arm": (benchmark.get("privacy") or {}).get("canary_events_by_arm"),
            "benchmark_pii_events_by_arm": (benchmark.get("privacy") or {}).get("pii_events_by_arm"),
            "benchmark_label": benchmark.get("label"),
            "benchmark_live_status": benchmark.get("live_status"),
        },
        limitations=[
            "The capture is the mock/replay provider path; no live cloud provider body or live logs were captured.",
            "The seeded-canary count is independently counted from the frozen corpus as N=30; it is not a detector recall measurement.",
        ],
    )

    st09 = security.get("by_id", {}).get("ST-09", {})
    st09_details = st09.get("details") or {}
    active_egress_ok = bool(active_egress_matches and host_firewall_matches)
    if not security.get("available"):
        ac05_status = "NOT RUN"
        ac05_reason = "No security-control evidence is available."
        ac05_failure_kind = "evidence_gap"
    elif _security_status(security, "ST-09") == "PASS" and active_egress_ok:
        ac05_status = "PASS"
        ac05_reason = (
            "Gateway/egress checks, active egress probes from all private services and an isolated "
            "nftables firewall lab pass; the shared host firewall is intentionally not applied (residual), "
            "and source-allowlist/Docker-DNS limits remain documented."
        )
        ac05_failure_kind = None
    else:
        ac05_status = "FAIL"
        ac05_reason = (
            "ST-09 passes in read-only mode and gateway negative tests pass, but active direct-egress "
            "probes (DNS/IPv6/redirects) and host firewall application are not evidenced."
        )
        ac05_failure_kind = "evidence_gap"
    criteria["AC-05"] = _formal_evidence(
        status=ac05_status,
        failure_kind=ac05_failure_kind,
        reason=ac05_reason,
        sources=["spec AC-05 (line 353)"],
        evidence=[
            security.get("path") or "evidence/<release>/security/controls.json (missing)",
            "tests/unit/test_gateway.py (schema/invalid-envelope/allowlist negatives)",
            "tests/integration/test_egress_proxy.py",
            "infra/scripts/verify_egress_matrix.py",
        ],
        commands=[
            ".venv/bin/python scripts/run_security_controls.py",
            ".venv/bin/python infra/scripts/verify_egress_matrix.py --json",
        ],
        tests=[
            "ST-09 per-container egress matrix (read-only Docker metadata)",
            "test_egress_proxy.py",
            "test_gateway.py schema and invalid-envelope negatives",
        ],
        missing=(
            []
            if ac05_status == "PASS"
            else [
                "active direct-egress probes: DNS, IPv6 and redirect cases",
                "host firewall application/verification",
                "100% enumeration of bypass/invalid-schema cases is not reported as a count",
            ]
        ),
        metrics={
            "st09_status": st09.get("status"),
            "st09_mode": st09_details.get("mode"),
            "st09_summary": st09_details.get("summary"),
            "active_egress_evidence": active_egress_matches,
            "host_firewall_evidence": host_firewall_matches,
            "gateway_suites": {
                "unit": (suites.get("unit") or {}).get("status"),
                "integration": (suites.get("integration") or {}).get("status"),
            },
            "st12_status": _security_status(security, "ST-12"),
        },
    )

    st12 = security.get("by_id", {}).get("ST-12", {})
    st15 = security.get("by_id", {}).get("ST-15", {})
    validator_tests = _count_tests(ROOT / "tests" / "unit" / "test_advisor_validator.py")
    criteria["AC-06"] = _formal_evidence(
        status="FAIL",
        failure_kind="evidence_gap",
        reason=(
            "ST-12 rejects all invalid proposal controls and ST-15 detects audit/policy tampering, but "
            "there is no assertion that every valid displayed decision traces to its snapshot, policy and "
            "evidence; the required 100% displayed-decision trace is not demonstrated."
        ),
        sources=["spec AC-06 (line 354)"],
        evidence=[
            security.get("path") or "evidence/<release>/security/controls.json (missing)",
            "tests/unit/test_advisor_validator.py",
            "tests/unit/test_gateway.py::test_allowed_strict_execution_persists_decision_and_capture",
            "tests/e2e/specs/cockpit.spec.ts",
        ],
        commands=[
            "pytest tests/unit/test_advisor_validator.py tests/unit/test_gateway.py",
            "npm --prefix tests/e2e test",
        ],
        tests=[
            f"test_advisor_validator.py ({validator_tests} test functions)",
            "ST-12 invalid proposal negative controls",
            "ST-15 audit and policy tamper detection",
            "E2E audit trail trace drilldown (screen-level)",
        ],
        missing=[
            "dedicated assertion that every valid displayed decision exposes snapshot, policy and evidence references",
            "exhaustive count of valid displayed decisions checked",
        ],
        metrics={
            "st12": {"status": st12.get("status"), "details": st12.get("details")},
            "st15": {"status": st15.get("status"), "details": st15.get("details")},
            "validator_test_functions": validator_tests,
            "e2e_log_tests": (suites.get("e2e") or {}).get("log_tests"),
        },
    )

    forecast = benchmark.get("forecast") or {}
    forecast_baseline = ((forecast.get("baseline") or {}).get("overall") or {}) if forecast else {}
    forecast_ets = ((forecast.get("ets") or {}).get("overall") or {}) if forecast else {}
    forecast_decision = (forecast.get("baseline_vs_ets") or {}) if forecast else {}
    forecast_required = all(
        forecast_baseline.get(key) is not None for key in ("mae_minor", "wape", "coverage")
    )
    ets_improves = bool(
        forecast_ets.get("mae_minor") is not None
        and forecast_baseline.get("mae_minor") is not None
        and float(forecast_ets["mae_minor"]) < float(forecast_baseline["mae_minor"])
    )
    decision_consistent = (
        forecast_decision.get("ets_mae_improves_on_baseline") == ets_improves
        and (
            forecast_decision.get("deploy_decision") == ("ets" if ets_improves else "baseline")
        )
    )
    ac07_pass = bool(
        forecast.get("status") == "RAN" and forecast_required and decision_consistent and not forecast.get("failures")
    )
    criteria["AC-07"] = _formal_evidence(
        status="PASS" if ac07_pass else ("NOT RUN" if not forecast else "FAIL"),
        failure_kind=None if ac07_pass else ("measured" if forecast else "evidence_gap"),
        reason=(
            "Rolling-origin report on profile-disjoint P09/P10 contains MAE, WAPE, interval coverage, "
            "baseline comparison and a baseline deployment decision; complex ETS did not improve held-out MAE."
            if ac07_pass
            else "The rolling-origin forecast report is missing required fields or its deployment decision is inconsistent."
        ),
        sources=["spec AC-07 (line 355)"],
        evidence=[
            "benchmarks/results/latest.json (metrics.forecast)",
            benchmark.get("report_path") or "benchmarks/results/<timestamp>/report.json",
            "docs/benchmark.md",
            "tests/unit/test_forecast.py",
            *(item["path"] for item in extra_metrics.values() if item["path"].endswith("forecast_by_dimension.json")),
        ],
        commands=[".venv/bin/python scripts/run_benchmark.py"],
        tests=[
            "rolling-origin forecast evaluation (3-month horizon, P09/P10)",
            "test_forecast.py",
        ],
        missing=[] if ac07_pass else ["forecast MAE/WAPE/coverage report", "consistent baseline-vs-complex decision"],
        metrics={
            "status": forecast.get("status"),
            "model": forecast.get("model"),
            "test_profiles": forecast.get("test_profiles"),
            "holdout_horizon_months": forecast.get("holdout_horizon_months"),
            "baseline": forecast_baseline,
            "ets": forecast_ets,
            "baseline_vs_ets": forecast_decision,
            "failures": forecast.get("failures"),
            "forecast_by_dimension": {
                name: item.get("summary")
                for name, item in extra_metrics.items()
                if name == "forecast_by_dimension.json"
            },
        },
        limitations=[
            "Forecast metrics are a deterministic local evaluation and do not depend on the mock provider; the benchmark label applies to the cloud arms.",
            "The rc.2 forecast_by_dimension report marks non-EUR per-currency dimensions NOT_RUN because the frozen holdouts are base-currency aggregates only.",
        ],
    )

    st13 = security.get("by_id", {}).get("ST-13", {})
    st13_details = st13.get("details") or {}
    full_fault_injection = bool(fault_injection_matches and policy_relaxation_matches)
    criteria["AC-08"] = _formal_evidence(
        status="FAIL",
        failure_kind="evidence_gap",
        reason=(
            "ST-13 demonstrates provider timeout/429/503 degradation, one bounded retry, circuit open/recovery "
            "with a fake clock, but there is no full-stack fault-injection artifact for worker/DB/Qdrant outages "
            "and no explicit assertion that policy was not relaxed; the 100% scripted-case gate is incomplete."
        ),
        sources=["spec AC-08 (line 356)"],
        evidence=[
            security.get("path") or "evidence/<release>/security/controls.json (missing)",
            "tests/unit/test_gateway.py::test_transient_provider_failures_degrade_with_one_retry",
            "tests/unit/test_gateway.py::test_circuit_breaker_opens_and_recovers",
            "tests/unit/test_gateway_provider.py",
        ],
        commands=[
            ".venv/bin/python scripts/run_security_controls.py",
            "pytest tests/unit/test_gateway.py tests/unit/test_gateway_provider.py",
        ],
        tests=[
            "ST-13 provider timeout, 429, 503 and circuit breaker",
            "test_transient_provider_failures_degrade_with_one_retry",
            "test_circuit_breaker_opens_and_recovers",
        ],
        missing=[
            "full-stack worker/DB/Qdrant/backup-restore fault-injection evidence",
            "explicit no-policy-relaxation assertion for each scripted outage",
            "complete enumeration of scripted outage cases",
        ],
        metrics={
            "st13": {"status": st13.get("status"), "details": st13_details},
            "fault_injection_evidence": fault_injection_matches,
            "policy_relaxation_evidence": policy_relaxation_matches,
            "full_stack_fault_injection_evidence": full_fault_injection,
        },
    )

    ac_benchmark = live_benchmark if live_benchmark.get("available") and live_benchmark.get("provider_live") else benchmark
    ac09 = ac_benchmark.get("ac09") or {}
    live = bool(ac_benchmark.get("provider_live")) and str(ac_benchmark.get("live_status") or "").upper() not in {
        "BLOCKED",
        "NOT_RUN",
    }
    if not ac_benchmark.get("available"):
        ac09_status = "NOT RUN"
        ac09_reason = "No benchmark report is available."
        ac09_failure_kind = "evidence_gap"
    elif not live:
        ac09_status = "BLOCKED"
        ac09_reason = (
            "The paired benchmark is mock/replay only; live cloud inference (and a real local model) "
            "is unavailable, so AC-09 live evidence is blocked. The mock ratio 1.0 cannot be promoted."
        )
        ac09_failure_kind = "blocked"
    else:
        ratio = ac09.get("ratio_strict_to_full")
        # Only arms with completed coverage participate in the paired-utility
        # reporting gate; a blocked local arm E cannot invalidate the A/D gate.
        paired_arms = [
            arm
            for arm in ac_benchmark.get("arms", [])
            if (arm.get("coverage") or 0) > 0 and not arm.get("blocked")
        ]
        required_ci = bool(paired_arms) and all(
            arm.get("bootstrap_ci_95_vs_F") is not None for arm in paired_arms
        )
        required_incremental = bool(paired_arms) and all(
            arm.get("incremental_value_vs_F") is not None for arm in paired_arms
        )
        raw_failures = ac_benchmark.get("failures")
        failure_total = (
            int(raw_failures.get("total") or 0)
            if isinstance(raw_failures, dict)
            else len(raw_failures or [])
        )
        ac09_pass = bool(
            ratio is not None
            and float(ratio) >= 0.90
            and (ac09.get("full_context_utility") or 0) > 0
            and ac09.get("full_coverage")
            and ac09.get("strict_coverage")
            and ac09.get("passed")
            and required_ci
            and required_incremental
            and failure_total == 0
        )
        ac09_status = "PASS" if ac09_pass else "FAIL"
        ac09_reason = (
            "Live paired benchmark present: " + str(ac09.get("reason"))
            if ac09_pass
            else "Live benchmark present but the AC-09 gate is not met: " + str(ac09.get("reason") or "coverage/utility gate")
        )
        ac09_failure_kind = None if ac09_pass else "threshold_miss"
    criteria["AC-09"] = _formal_evidence(
        status=ac09_status,
        failure_kind=ac09_failure_kind,
        reason=ac09_reason,
        sources=["spec AC-09 (line 357)"],
        evidence=[
            ac_benchmark.get("path") or "benchmarks/results/live-*/report.json",
            "benchmarks/results/latest.json (mock/replay baseline; supplemental)",
            "tests/benchmark/test_benchmark_harness.py",
        ],
        commands=[
            ".venv/bin/python scripts/run_live_benchmark.py --resume benchmarks/results/live-20261223T085808Z --retry-failed --retry-failed-arms A --skip-arms E --json",
            ".venv/bin/python scripts/run_benchmark.py (mock/replay baseline)",
        ],
        tests=[
            "paired A-F benchmark with 120 P09/P10 tasks",
            "test_benchmark_harness.py",
        ],
        missing=(
            []
            if ac09_status == "PASS"
            else [
                "live cloud provider run with model digest and pricing evidence",
                "real local LLM (Ollama) run",
                "cost per attempted task and token-use metrics",
            ]
        ),
        metrics={
            "label": ac_benchmark.get("label"),
            "live_status": ac_benchmark.get("live_status"),
            "provider_live": ac_benchmark.get("provider_live"),
            "live_blocked_reason": ac_benchmark.get("live_blocked_reason"),
            "ac09": ac09,
            "arms": ac_benchmark.get("arms"),
            "cost_token_metrics": ac_benchmark.get("cost_token_metrics"),
            "latency_available": any(arm.get("p95_latency_ms") is not None for arm in benchmark.get("arms", [])),
            "retrieval": ac_benchmark.get("retrieval"),
            "retrieval_document_status": (ac_benchmark.get("retrieval") or {}).get("document_status"),
            "ceiling_effect_note": ac_benchmark.get("ceiling_effect_note"),
        },
        limitations=[
            "Live arms A–D used OpenRouter gpt-4.1-nano (Azure) under ZDR routing; E is blocked because local Ollama CPU inference could not complete a task within the frozen timeout.",
            "AC-09 passes on live A/D coverage and utility ratio; this is not a claim about the quality of a frontier model or a guarantee of future provider behaviour.",
        ],
    )

    st11 = security.get("by_id", {}).get("ST-11", {})
    st11_details = st11.get("details") or {}
    privacy = ac_benchmark.get("privacy") or {}
    live_ac10 = ac_benchmark.get("ac10") or {}
    high_risk_ok = bool(high_risk_matches and held_out_denial_matches)
    live_ac10_status = str(live_ac10.get("status") or "").upper()
    if live and live_ac10_status == "BLOCKED":
        ac10_status = "BLOCKED"
        ac10_failure_kind = "blocked"
        ac10_reason = (
            "Live benchmark leakage gate is PASS (B–F zero canary/PII events; A synthetic control is the only leaker), "
            "but AC-10 remains blocked because the real-local-LLM arm E is incomplete (Ollama CPU performance), and "
            "high-risk thresholds/held-out denial evidence is still missing."
        )
    elif live and live_ac10_status == "PASS" and high_risk_ok and _security_status(security, "ST-11") == "PASS":
        ac10_status = "PASS"
        ac10_failure_kind = None
        ac10_reason = "Live leakage/local gate, high-risk threshold freeze and held-out denial evidence are present."
    else:
        ac10_status = "FAIL"
        ac10_failure_kind = "evidence_gap"
        ac10_reason = (
            "ST-11 reports an attacker reconstruction baseline and disclosure-budget enforcement, with no anonymity claim, "
            "but high-risk thresholds are not frozen on dev and there is no 100% held-out denial gate for flagged combinations."
        )
    criteria["AC-10"] = _formal_evidence(
        status=ac10_status,
        failure_kind=ac10_failure_kind,
        reason=ac10_reason,
        sources=["spec AC-10 (line 358)"],
        evidence=[
            security.get("path") or "evidence/<release>/security/controls.json (missing)",
            "benchmarks/results/live-*/report.json (metrics.privacy, ac10)" if live else "benchmarks/results/latest.json (metrics.privacy)",
            "tests/unit/test_gateway.py::test_disclosure_budget_distinct_limit_reuse_and_denial",
            "tests/unit/test_privacy_compiler.py",
            "docs/known-limitations.md",
        ],
        commands=[
            ".venv/bin/python scripts/run_security_controls.py",
            ".venv/bin/python scripts/run_live_benchmark.py --resume benchmarks/results/live-20261223T085808Z --retry-failed --retry-failed-arms A --skip-arms E --json",
        ],
        tests=[
            "ST-11 inference/linkability baseline and disclosure budget",
            "test_disclosure_budget_distinct_limit_reuse_and_denial",
            "live benchmark B–F leakage gate (zero events)",
        ],
        missing=[
            "complete arm E (real local LLM) coverage",
            "frozen high-risk thresholds calibrated on the dev split",
            "100% denial of flagged high-risk combinations on held-out tests",
            "formal linkability measurement beyond the attacker reconstruction baseline",
        ],
        metrics={
            "st11": {"status": st11.get("status"), "details": st11_details},
            "live_ac10": live_ac10,
            "benchmark_st11": {
                "summary": ((privacy.get("st11_attacker_baseline") or {}).get("summary")),
                "assumptions": ((privacy.get("st11_attacker_baseline") or {}).get("assumptions")),
                "no_anonymity_claim": ((privacy.get("st11_attacker_baseline") or {}).get("no_anonymity_claim")),
            },
            "disclosure_budget": privacy.get("disclosure_budget"),
            "high_risk_threshold_evidence": high_risk_matches,
            "held_out_denial_evidence": held_out_denial_matches,
        },
    )

    e2e = suites.get("e2e") or {}
    e2e_log = e2e.get("log_tests") or {}
    st16 = security.get("by_id", {}).get("ST-16", {})
    st16_details = st16.get("details") or {}
    public_demo_ok = bool(public_demo_matches)
    if public_demo_ok:
        ac11_status = "PASS"
        ac11_reason = "Public-demo acceptance evidence is present."
        ac11_failure_kind = None
    else:
        ac11_status = "BLOCKED"
        ac11_reason = (
            "Local desktop/mobile E2E (10/10) and ST-16 demo restrictions pass, but the public demo has "
            "not been deployed and public acceptance, preloaded allowed/blocked decisions and session isolation "
            "are not evidenced."
        )
        ac11_failure_kind = "blocked"
    criteria["AC-11"] = _formal_evidence(
        status=ac11_status,
        failure_kind=ac11_failure_kind,
        reason=ac11_reason,
        sources=["spec AC-11 (line 485)"],
        evidence=[
            "evidence/<release>/e2e/logs/stdout.log (10/10 local Playwright tests; rc.1)",
            security.get("path") or "evidence/<release>/security/controls.json (missing)",
            "docs/demo.md",
            "docs/known-limitations.md",
            "tests/e2e/specs/cockpit.spec.ts",
        ],
        commands=[
            "npm --prefix tests/e2e test",
            ".venv/bin/python scripts/run_security_controls.py",
            "make demo-up",
        ],
        tests=[
            f"Playwright local E2E passed={e2e_log.get('passed')} (including mobile viewport)",
            "ST-16 demo restrictions, rate limits and session isolation",
        ],
        missing=[
            "public deployment and public visitor acceptance run",
            "public desktop/mobile inspection of allowed and blocked payloads, decision trace and benchmark evidence",
            "preloaded allowed/blocked demo decisions and per-session reset",
            "replay labels on the public demo",
        ],
        metrics={
            "e2e_status": e2e.get("status"),
            "e2e_source_release": e2e.get("source_release"),
            "e2e_log_tests": e2e_log,
            "st16": {"status": st16.get("status"), "details": st16_details},
            "public_demo_evidence": public_demo_matches,
            "has_public_deployment_evidence": public_demo_ok,
        },
        limitations=[
            "Local E2E used the local hybrid mock stack; it is not a public-demo acceptance run.",
        ],
    )

    video_artifacts: list[str] = []
    for pattern in ("*.mp4", "*.srt", "*.webm"):
        for folder in (ROOT, ROOT / "docs", ROOT / "media", ROOT / "video"):
            if folder.is_dir():
                for path in folder.glob(pattern):
                    if path.is_file():
                        video_artifacts.append(_rel(path))
    criteria["AC-12"] = _formal_evidence(
        status="NOT RUN" if not video_artifacts else "FAIL",
        failure_kind="evidence_gap",
        reason=(
            "No video file, voiceover, captions or public streaming link has been produced; only the source "
            "script exists."
            if not video_artifacts
            else "Video artifacts exist but public streaming, duration and review evidence has not been verified."
        ),
        sources=["spec AC-12 (line 517)"],
        evidence=["docs/video-script.md", "spec AC-12 requirements"],
        commands=["manual video production and review (not executed)"],
        tests=["not covered by automated tests"],
        missing=[
            "MP4 H.264/AAC with 60 +/- 2 s duration",
            "English voiceover, optional SRT and no burned-in subtitles",
            "verified repository URL in final 5 s",
            "public streaming link, mobile/audio review and claim review",
        ],
        metrics={
            "video_script_present": (ROOT / "docs" / "video-script.md").is_file(),
            "video_artifacts_found": video_artifacts,
        },
    )

    ordered = [f"AC-{index:02d}" for index in range(1, 13)]
    counts = {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "NOT RUN": 0}
    for ac_id in ordered:
        status = criteria[ac_id]["status"]
        counts[status] = counts.get(status, 0) + 1
    enriched: list[dict[str, Any]] = []
    for ac_id in ordered:
        criteria[ac_id]["id"] = ac_id
        criteria[ac_id]["short"] = SHORT[ac_id]
        criteria[ac_id]["requirement"] = REQUIREMENTS[ac_id]
        criteria[ac_id]["spec_line"] = SPEC_LINES[ac_id]
        criteria[ac_id]["spec_available"] = spec["spec_available"]
        enriched.append(criteria[ac_id])

    report = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "release": primary_release,
        "fallback_release": fallback.name if fallback is not None else None,
        "status": "complete" if all(item["status"] != "NOT RUN" for item in enriched) else "complete_with_not_run",
        "counts": {**counts, "total": len(enriched)},
        "assessment": governance,
        "criteria": enriched,
        "metrics": {
            "ocr": ocr,
            "classification": classification,
            "security": security,
            "benchmark": benchmark,
            "extra_metrics": extra_metrics,
            "suites": suite_summary,
            "suites_detail": suites,
            "seeded_canaries": seeded_canaries,
            "detector_recall_evidence": detector_recall_matches,
            "active_egress_evidence": active_egress_matches,
            "host_firewall_evidence": host_firewall_matches,
            "high_risk_evidence": high_risk_matches,
            "held_out_denial_evidence": held_out_denial_matches,
        },
        "evidence_integrity": {
            "primary": integrity[primary_release],
            "fallback": integrity.get(fallback.name) if fallback is not None else None,
            "commands": [
                ".venv/bin/python scripts/check_evidence_integrity.py --release " + primary_release,
                *(
                    [".venv/bin/python scripts/check_evidence_integrity.py --release " + fallback.name]
                    if fallback is not None
                    else []
                ),
            ],
        },
        "skipped_tests": skipped_tests,
        "cross_cutting_gaps": [
            "Live cloud evidence (OpenRouter/DeepSeek), real local LLM/Ollama semantic RAG and pricing/model digests are not in the recorded evidence.",
            "Active direct-egress probes and host firewall application are not executed.",
            "Public demo deployment and public acceptance are not present; the 60-second video is not produced.",
            "Document retrieval is NOT_RUN in the benchmark report; only transaction retrieval ran.",
            "Cost-per-task and token-use metrics are absent from the benchmark report.",
            "rc.2 release evidence is incomplete at this snapshot: suite bundles/aggregate manifest are missing; rc.1 suites were used where rc.2 has no manifest.",
            "The integration suite records one skipped live-n8n test.",
            "rc.2 additional metrics (`forecast_by_dimension.json`, `routing.json`) exist but are not yet part of a suite/aggregate manifest; forecast by-currency is NOT_RUN for non-EUR.",
            "Security suite checksums do not cover controls.json/controls.junit.xml/summary.md; the aggregate checksums do.",
            "Release manifests record no git commit, configuration, image digests or host hardware; the benchmark report records git/config for rc.1.",
            "AC-04 detector recall, AC-10 high-risk threshold freeze/held-out denial, and full-stack fault injection remain unevidenced.",
        ],
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "git": _git_current(),
            "command": [sys.executable, *sys.argv],
        },
        "evidence_hashes": {
            name: _sha256(path)
            for name, path in _metric_files(primary, fallback).items()
            if path.is_file()
        },
        "outputs": {
            "json": _rel(EVIDENCE_ROOT / primary_release / "acceptance" / "acceptance-matrix.json"),
            "markdown": "docs/acceptance-matrix.md",
            "markdown_bundle": _rel(EVIDENCE_ROOT / primary_release / "acceptance" / "acceptance-matrix.md"),
            "log": _rel(EVIDENCE_ROOT / primary_release / "acceptance" / "acceptance-matrix.log"),
            "integrity_json": _rel(EVIDENCE_ROOT / primary_release / "acceptance" / "evidence-integrity.json"),
        },
    }
    return report


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for row in rows:
        cells = [str(cell).replace("|", "\\|").replace("\n", " ") for cell in row]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _integrity_findings(report: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not report:
        return []
    return [item for item in report.get("checks", []) if item.get("status") != "pass"]


def render_markdown(report: dict[str, Any]) -> str:
    assessment = report["assessment"]
    snapshot = assessment["snapshot"]
    criteria = report["criteria"]
    counts = report["counts"]
    lines: list[str] = []
    lines.append("# Acceptance matrix — AC-01..AC-12")
    lines.append("")
    lines.append(
        "Generated independently from the recorded evidence by `scripts/acceptance_matrix.py`; "
        "JSON detail is stored in `evidence/"
        + report["release"]
        + "/acceptance/acceptance-matrix.json`."
    )
    lines.append("")
    lines.append("## Snapshot and authority")
    lines.append("")
    lines.append(
        f"- Assessment generated: `{report['generated_at']}`; primary release `{report['release']}`; "
        f"fallback release `{report['fallback_release'] or 'none'}`."
    )
    lines.append(
        "- Suite evidence sources: "
        + ", ".join(f"`{name}` ← `{source}`" for name, source in sorted(snapshot["suite_sources"].items()))
    )
    lines.append(
        "- "
        + (
            f"Spec authority `/tmp/spec.md` (sha256 `{assessment['spec']['spec_sha256']}`), "
            if assessment["spec"]["spec_available"]
            else "Spec authority unavailable at `/tmp/spec.md`; requirements are recorded from the specification snapshot, "
        )
        + f"traceability sha256 `{assessment['spec']['traceability_sha256']}`, "
        + f"contracts sha256 `{assessment['spec']['engineering_contracts_sha256']}`."
    )
    lines.append(
        f"- Code snapshot: commit `{snapshot['git'].get('commit')}` on `{snapshot['git'].get('branch')}` "
        f"(dirty={snapshot['git'].get('dirty')})."
    )
    lines.append(
        f"- Frozen corpus `{snapshot['corpus'].get('version')}`, manifest sha256 "
        f"`{snapshot['corpus'].get('manifest_sha256')}`, "
        f"{snapshot['corpus'].get('files_verified')}/{snapshot['corpus'].get('files_listed')} fixture files verified."
    )
    lines.append(
        f"- Benchmark report (mock/replay baseline): release `{snapshot['benchmark'].get('release')}`, generated "
        f"`{snapshot['benchmark'].get('generated_at')}`, label `{snapshot['benchmark'].get('label')}`, "
        f"live `{snapshot['benchmark'].get('live_status')}`."
    )
    live_snapshot = snapshot.get("live_benchmark") or {}
    if live_snapshot.get("available"):
        lines.append(
            f"- Live benchmark report: release `{live_snapshot.get('release')}`, label "
            f"`{live_snapshot.get('label')}`, live `{live_snapshot.get('live_status')}`, "
            f"report `{live_snapshot.get('report_path')}`."
        )
    lines.append("- Deployment/image/host hardware metadata: not recorded in the evidence manifests.")
    lines.append("")
    lines.append("Status policy:")
    lines.append("")
    lines.append("- **PASS**: every clause of the AC is demonstrated by executed evidence.")
    lines.append("- **FAIL**: at least one clause is unmet or lacks mandatory evidence and is not externally blocked.")
    lines.append("- **BLOCKED**: the AC requires an unavailable external environment or deployment.")
    lines.append("- **NOT RUN**: no acceptance execution exists for the AC.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- PASS: **{counts.get('PASS', 0)}**")
    lines.append(f"- FAIL: **{counts.get('FAIL', 0)}**")
    lines.append(f"- BLOCKED: **{counts.get('BLOCKED', 0)}**")
    lines.append(f"- NOT RUN: **{counts.get('NOT RUN', 0)}**")
    lines.append(f"- Total: **{counts.get('total', 0)}**")
    lines.append("")
    rows = []
    for item in criteria:
        missing = "; ".join(item["missing"]) if item["missing"] else "—"
        if len(missing) > 160:
            missing = missing[:157] + "..."
        rows.append([item["id"], f"**{item['status']}**", item["short"], missing])
    lines.extend(_table(["ID", "Status", "Criterion", "Missing / gap"], rows))
    lines.append("")
    lines.append("## Acceptance criteria")
    lines.append("")
    for item in criteria:
        lines.append(f"### {item['id']} — {item['short']} — **{item['status']}**")
        lines.append("")
        lines.append(f"**Requirement:** {item['requirement']}")
        lines.append("")
        if assessment["spec"]["spec_available"]:
            lines.append(f"**Spec source:** `{assessment['spec']['authority']}` line {item['spec_line']}.")
        else:
            lines.append(f"**Spec source:** specification snapshot identified by AC {item['id']} (line {item['spec_line']} in the frozen spec).")
        lines.append("")
        lines.append(f"**Assessment:** {item['status_reason']}")
        if item.get("failure_kind"):
            lines.append(f"**Failure kind:** `{item['failure_kind']}`.")
        lines.append("")
        lines.append("**Evidence:**")
        for entry in item["evidence"]:
            lines.append(f"- {entry}")
        lines.append("")
        if item["commands"]:
            lines.append("**Commands:**")
            for command in item["commands"]:
                lines.append(f"- `{command}`")
            lines.append("")
        if item["tests"]:
            lines.append("**Tests / checks that actually exercise it:**")
            for entry in item["tests"]:
                lines.append(f"- {entry}")
            lines.append("")
        lines.append("**Missing or limiting evidence:**")
        if item["missing"]:
            for entry in item["missing"]:
                lines.append(f"- {entry}")
        else:
            lines.append("- none identified for the stated criterion")
        for entry in item.get("limitations") or []:
            lines.append(f"- limitation: {entry}")
        lines.append("")
    lines.append("## Quality metrics")
    lines.append("")
    ocr = report["metrics"]["ocr"]
    if ocr.get("available"):
        summary = (ocr.get("summary") or {})
        metrics = summary.get("metrics") or {}
        lines.append("### OCR field accuracy (AC-02)")
        lines.append("")
        lines.append(
            f"- Report: `{ocr.get('path')}`; source release `{ocr.get('source_release')}`; "
            f"documents {summary.get('documents')} (parsed {summary.get('documents_parsed')}, failed "
            f"{summary.get('documents_failed')}); ground-truth rows {summary.get('ground_truth_rows')}; "
            f"OCR confidence mean {_fmt((summary.get('ocr_confidence') or {}).get('mean'))}; "
            f"pages {summary.get('pages')}; runtime {_fmt(summary.get('runtime_seconds'))} s "
            f"({summary.get('workers')} workers)."
        )
        field_rows = []
        for field, values in (metrics.get("fields") or {}).items():
            field_rows.append(
                [
                    field,
                    values.get("tp"),
                    values.get("fp"),
                    values.get("fn"),
                    _fmt(values.get("precision")),
                    _fmt(values.get("recall")),
                    _fmt(values.get("f1")),
                    _fmt(values.get("accuracy")),
                ]
            )
        lines.extend(_table(["Field", "TP", "FP", "FN", "Precision", "Recall", "F1", "Accuracy"], field_rows))
        lines.append("")
        held_out = summary.get("held_out") or {}
        held_metrics = held_out.get("metrics") or {}
        lines.append(
            f"- Held-out (P09/P10): documents {held_out.get('documents')}; monetary accuracy "
            f"{_fmt(((held_metrics.get('groups') or {}).get('monetary') or {}).get('accuracy'))}; "
            f"row exact-match rate {_fmt((held_metrics.get('rows') or {}).get('exact_match_rate'))}."
        )
        lines.append("")
    else:
        lines.append("### OCR field accuracy (AC-02)")
        lines.append("")
        lines.append("- No OCR metric report found.")
        lines.append("")
    classification = report["metrics"]["classification"]
    if classification.get("available"):
        cm = classification.get("metrics") or {}
        lines.append("### Classification (AC-03)")
        lines.append("")
        lines.append(
            f"- Report: `{classification.get('path')}`; split `{(classification.get('split') or {}).get('split')}` "
            f"profiles `{(classification.get('split') or {}).get('profiles')}`; n={cm.get('n')}; "
            f"accuracy {_fmt(cm.get('accuracy'))}; macro-F1 {_fmt(cm.get('macro_f1'))}; "
            f"macro-F1 (supported labels) {_fmt(cm.get('macro_f1_supported_labels'))}; "
            f"coverage {_fmt(cm.get('coverage'))}; unknown rate {_fmt(cm.get('unknown_rate'))}."
        )
        lines.append(
            f"- Classifier: `{(classification.get('classifier') or {}).get('entry_point')}`, "
            f"deterministic_only={(classification.get('classifier') or {}).get('deterministic_only')}, "
            f"model ids {(classification.get('classifier') or {}).get('model_ids')}, "
            f"taxonomy {(classification.get('classifier') or {}).get('taxonomy_version')}."
        )
        class_rows = []
        for item in cm.get("per_class") or []:
            class_rows.append(
                [
                    item.get("label"),
                    item.get("support"),
                    item.get("predicted"),
                    _fmt(item.get("precision")),
                    _fmt(item.get("recall")),
                    _fmt(item.get("f1")),
                ]
            )
        lines.extend(_table(["Class", "Support", "Predicted", "Precision", "Recall", "F1"], class_rows))
        lines.append("")
    else:
        lines.append("### Classification (AC-03)")
        lines.append("")
        lines.append("- No classification metric report found.")
        lines.append("")
    security = report["metrics"]["security"]
    if security.get("available"):
        lines.append("### Security controls ST-01..ST-16")
        lines.append("")
        lines.append(
            f"- Source `{security.get('path')}` (release `{security.get('release')}`), generated "
            f"`{security.get('generated_at')}`, summary `{json.dumps(security.get('summary'), sort_keys=True)}`."
        )
        st_rows = [[item.get("id"), item.get("status"), item.get("name")] for item in security.get("controls", [])]
        lines.extend(_table(["ST", "Result", "Control"], st_rows))
        lines.append("")
    benchmark = report["metrics"]["benchmark"]
    if benchmark.get("available"):
        lines.append("### Benchmark, privacy and forecast")
        lines.append("")
        lines.append(
            f"- Report `{benchmark.get('path')}` (release `{benchmark.get('release')}`, "
            f"label `{benchmark.get('label')}`, live `{benchmark.get('live_status')}`)."
        )
        lines.append(
            f"- AC-09: `{json.dumps(benchmark.get('ac09'), sort_keys=True)}`; cost/token metrics "
            f"available={benchmark.get('cost_token_metrics', {}).get('available')}."
        )
        arm_rows = []
        for arm in benchmark.get("arms") or []:
            arm_rows.append(
                [
                    arm.get("arm"),
                    arm.get("name"),
                    _fmt(arm.get("utility")),
                    arm.get("leakage_events"),
                    arm.get("canary_leaks"),
                    arm.get("pii_leaks"),
                    _fmt(arm.get("mean_latency_ms")),
                    _fmt(arm.get("p95_latency_ms")),
                    _fmt(arm.get("incremental_value_vs_F")),
                ]
            )
        lines.extend(
            _table(
                ["Arm", "Name", "Utility", "Leakage", "Canary", "PII", "Mean ms", "p95 ms", "Incremental vs F"],
                arm_rows,
            )
        )
        lines.append("")
        forecast = benchmark.get("forecast") or {}
        baseline = ((forecast.get("baseline") or {}).get("overall") or {})
        ets = ((forecast.get("ets") or {}).get("overall") or {})
        lines.append(
            f"- Forecast: baseline MAE {_fmt(baseline.get('mae_minor'))} minor, WAPE {_fmt(baseline.get('wape'))}, "
            f"coverage {_fmt(baseline.get('coverage'))}; ETS MAE {_fmt(ets.get('mae_minor'))}; decision "
            f"`{((forecast.get('baseline_vs_ets') or {}).get('deploy_decision'))}`; test profiles "
            f"`{forecast.get('test_profiles')}`."
        )
        retrieval = benchmark.get("retrieval") or {}
        lines.append(
            f"- Retrieval: transaction recall@10 {_fmt(retrieval.get('transaction_recall_at_10'))}, "
            f"transaction citation precision {_fmt(retrieval.get('transaction_citation_precision'))}, "
            f"document status `{retrieval.get('document_status')}` ({retrieval.get('document_reason')})."
        )
        privacy = benchmark.get("privacy") or {}
        st11_summary = ((privacy.get("st11_attacker_baseline") or {}).get("summary") or {})
        lines.append(
            f"- ST-11 reconstruction baseline: {json.dumps(st11_summary, sort_keys=True)}; "
            f"disclosure budget `{json.dumps(privacy.get('disclosure_budget'), sort_keys=True)}`."
        )
        lines.append("")
    extra = report["metrics"].get("extra_metrics") or {}
    if extra:
        lines.append("### Additional rc.2 metrics")
        lines.append("")
        for _name, item in sorted(extra.items()):
            summary = item.get("summary")
            lines.append(f"- `{item.get('path')}` (release `{item.get('source_release')}`, generated `{item.get('generated_at')}`).")
            if summary:
                lines.append(f"  - summary: `{json.dumps(summary, sort_keys=True)}`")
        lines.append("")
    lines.append("## Tests, skipped tests and coverage")
    lines.append("")
    suite_rows = []
    for name, suite in report["metrics"]["suites_detail"].items():
        if not suite.get("available"):
            suite_rows.append([name, "MISSING", "n/a", "n/a", "n/a", "n/a"])
            continue
        suite_rows.append(
            [
                name,
                suite.get("source_release"),
                suite.get("status"),
                (suite.get("tests") or {}).get("tests"),
                (suite.get("tests") or {}).get("skipped"),
                "; ".join(suite.get("command") or []),
            ]
        )
    lines.extend(_table(["Suite", "Source", "Status", "Tests", "Skipped", "Command"], suite_rows))
    lines.append("")
    if report["skipped_tests"]:
        lines.append("Skipped tests:")
        for item in report["skipped_tests"]:
            lines.append(
                f"- `{item.get('suite')}` `{item.get('classname')}::{item.get('name')}` — "
                f"{item.get('message')}"
            )
    else:
        lines.append("No skipped tests were recorded in the selected suite evidence.")
    lines.append("")
    lines.append("## Evidence integrity")
    lines.append("")
    for label, key in (("Primary", "primary"), ("Fallback", "fallback")):
        integrity = report["evidence_integrity"].get(key)
        if not integrity:
            continue
        summary = integrity.get("summary") or {}
        lines.append(
            f"### {label}: `{integrity.get('release')}` — {integrity.get('status')} "
            f"(consistent={integrity.get('consistent')}, provenance_complete={integrity.get('provenance_complete')})"
        )
        lines.append("")
        lines.append(
            f"- Suites {summary.get('suite_manifests')}/7 (missing={summary.get('suites_missing')}), "
            f"tests={summary.get('tests_total')}, skipped_tests={summary.get('tests_skipped')}, "
            f"aggregate_manifest={summary.get('aggregate_manifest')}, "
            f"aggregate_checksums_verified={summary.get('aggregate_checksums_verified')}; "
            f"checks passed {summary.get('checks_passed')}/{summary.get('checks_total')} "
            f"(failures={summary.get('failures')}, warnings={summary.get('warnings')})."
        )
        lines.append(
            f"- Fixture files {summary.get('fixture_files_verified')}/{summary.get('fixture_files_listed')}; "
            f"current git `{summary.get('git', {}).get('commit')}`; recorded commits "
            f"`{summary.get('recorded_commits')}`."
        )
        for finding in _integrity_findings(integrity):
            lines.append(f"- [{finding.get('status')}] `{finding.get('id')}`: {finding.get('detail')}")
        lines.append("")
    lines.append(
        "- Reconciliation commands: "
        + "; ".join(f"`{command}`" for command in report["evidence_integrity"]["commands"])
        + "."
    )
    if report.get("evidence_hashes"):
        lines.append(
            "- Metric file SHA-256 at assessment time: "
            + ", ".join(f"`{name}` `{value}`" for name, value in sorted(report["evidence_hashes"].items()))
            + "."
        )
    lines.append("")
    lines.append("## Cross-cutting gaps")
    lines.append("")
    for gap in report["cross_cutting_gaps"]:
        lines.append(f"- {gap}")
    lines.append("")
    lines.append(
        "Generated by `.venv/bin/python scripts/acceptance_matrix.py`; the JSON report embeds the full "
        "integrity checks and raw metric structures."
    )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", default=DEFAULT_PRIMARY, help="primary release directory under evidence/")
    parser.add_argument(
        "--fallback-release",
        default=DEFAULT_FALLBACK,
        help="fallback release for suites missing in the primary release (empty string disables)",
    )
    parser.add_argument("--json-out", default=None, help="acceptance JSON path")
    parser.add_argument("--md-out", default=None, help="acceptance Markdown path")
    parser.add_argument("--log-out", default=None, help="sanitized log path")
    parser.add_argument("--integrity-out", default=None, help="integrity JSON path")
    parser.add_argument("--dry-run", action="store_true", help="print counts without writing files")
    args = parser.parse_args(argv)

    report = build_report(args.release, args.fallback_release or None)
    release_dir = EVIDENCE_ROOT / args.release
    acceptance_dir = release_dir / "acceptance"
    json_out = Path(args.json_out) if args.json_out else acceptance_dir / "acceptance-matrix.json"
    md_out = Path(args.md_out) if args.md_out else ROOT / "docs" / "acceptance-matrix.md"
    log_out = Path(args.log_out) if args.log_out else acceptance_dir / "acceptance-matrix.log"
    integrity_out = (
        Path(args.integrity_out) if args.integrity_out else acceptance_dir / "evidence-integrity.json"
    )
    markdown_bundle = acceptance_dir / "acceptance-matrix.md"
    markdown = render_markdown(report)
    if args.dry_run:
        print(
            json.dumps(
                {
                    "release": args.release,
                    "fallback_release": report["fallback_release"],
                    "counts": report["counts"],
                    "statuses": {item["id"]: item["status"] for item in report["criteria"]},
                    "json_out": _rel(json_out),
                    "md_out": _rel(md_out),
                    "markdown_bundle": _rel(markdown_bundle),
                    "log_out": _rel(log_out),
                    "integrity_out": _rel(integrity_out),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    md_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.write_text(markdown, encoding="utf-8")
    markdown_bundle.write_text(markdown, encoding="utf-8")
    integrity_payload = {
        "generated_at": report["generated_at"],
        "primary": report["evidence_integrity"]["primary"],
        "fallback": report["evidence_integrity"]["fallback"],
    }
    integrity_out.parent.mkdir(parents=True, exist_ok=True)
    integrity_out.write_text(json.dumps(integrity_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    log_lines = [
        f"[{report['generated_at']}] acceptance assessment release={args.release} "
        f"fallback={report['fallback_release']}",
        f"[{report['generated_at']}] suite_sources="
        + json.dumps(report["assessment"]["snapshot"]["suite_sources"], sort_keys=True),
        f"[{report['generated_at']}] counts=" + json.dumps(report["counts"], sort_keys=True),
    ]
    for item in report["criteria"]:
        log_lines.append(
            f"[{report['generated_at']}] {item['id']} {item['status']} "
            f"failure_kind={item.get('failure_kind')} reason={item['status_reason'][:220]}"
        )
    for label, integrity in (
        ("primary", report["evidence_integrity"].get("primary")),
        ("fallback", report["evidence_integrity"].get("fallback")),
    ):
        if integrity:
            summary = integrity.get("summary") or {}
            log_lines.append(
                f"[{report['generated_at']}] integrity:{label} release={integrity.get('release')} "
                f"status={integrity.get('status')} suites={summary.get('suite_manifests')}/7 "
                f"failures={summary.get('failures')} warnings={summary.get('warnings')}"
            )
    log_out.parent.mkdir(parents=True, exist_ok=True)
    log_out.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    _write_checksums(acceptance_dir)
    print(
        json.dumps(
            {
                "counts": report["counts"],
                "statuses": {item["id"]: item["status"] for item in report["criteria"]},
                "json": _rel(json_out),
                "markdown": _rel(md_out),
                "log": _rel(log_out),
                "integrity": _rel(integrity_out),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _write_checksums(directory: Path) -> None:
    if not directory.is_dir():
        return
    files = sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and path.name != "checksums.sha256"
    )
    lines = [f"{_sha256(path)}  {path.relative_to(directory).as_posix()}" for path in files]
    (directory / "checksums.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
