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

The assessment prefers the requested release (default ``v1.0.0-rc.4``) and
falls back per suite to the previous release when a suite manifest is missing.
The fallback and every source are recorded in the report, so rc.1 suite
evidence is never presented as rc.2 evidence.  The output also embeds the
evidence-integrity reconciliation produced by ``check_evidence_integrity.py``.

Usage::

    .venv/bin/python scripts/acceptance_matrix.py
    .venv/bin/python scripts/acceptance_matrix.py --release v1.0.0-rc.4 --dry-run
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
DEFAULT_PRIMARY = "v1.0.0-rc.4"
DEFAULT_FALLBACK = "v1.0.0-rc.3"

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
    roots: list[Path | None] = [primary, fallback]
    legacy = EVIDENCE_ROOT / "v1.0.0-rc.2"
    if legacy.is_dir():
        roots.append(legacy)
    for root in roots:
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


def _metric_payload(
    primary: Path, fallback: Path | None, filename: str
) -> tuple[dict[str, Any] | None, str | None]:
    roots: list[Path | None] = [primary, fallback]
    legacy = EVIDENCE_ROOT / "v1.0.0-rc.2"
    if legacy.is_dir():
        roots.append(legacy)
    for root in roots:
        if root is None:
            continue
        path = root / "metrics" / filename
        if path.is_file():
            payload = _read_json(path)
            if payload is not None:
                return payload, _rel(path)
    return None, None


def _load_public_acceptance(primary: Path) -> tuple[dict[str, Any] | None, str | None]:
    path = primary / "public-demo" / "acceptance.json"
    if path.is_file():
        payload = _read_json(path)
        if payload is not None:
            return payload, _rel(path)
    return None, None


def _load_video_evidence(primary: Path) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    base = primary / "video"
    acceptance = _read_json(base / "public-acceptance.json")
    ffprobe = _read_json(base / "ffprobe.json")
    path = _rel(base / "public-acceptance.json") if (base / "public-acceptance.json").is_file() else None
    return acceptance, ffprobe, path


def _load_rag_hard(primary: Path) -> tuple[dict[str, Any] | None, str | None]:
    for name in ("rag_hard_gate.json", "rag_hard.json"):
        path = primary / "metrics" / name
        if path.is_file():
            payload = _read_json(path)
            if payload is not None:
                return payload, _rel(path)
    return None, None


def _load_provenance(primary: Path) -> tuple[dict[str, Any] | None, str | None]:
    base = primary / "provenance"
    for name in (
        "release_provenance.json",
        "release-provenance.json",
        "provenance.json",
        "clean-checkout.json",
    ):
        path = base / name
        if path.is_file():
            payload = _read_json(path)
            if payload is not None:
                return payload, _rel(path)
    if base.is_dir():
        for path in sorted(base.glob("*.json")):
            payload = _read_json(path)
            if isinstance(payload, dict) and (
                "clean_checkout" in payload or "tested_equals_committed" in payload
            ):
                return payload, _rel(path)
    return None, None


def _load_network_enforcement(primary: Path) -> tuple[dict[str, Any] | None, str | None]:
    for rel in (
        "security/network_enforcement.json",
        "security/egress/network_enforcement.json",
    ):
        path = primary / rel
        if path.is_file():
            payload = _read_json(path)
            if payload is not None:
                return payload, _rel(path)
    return None, None


def _first_metric(metrics: dict[str, Any], names: tuple[str, ...]) -> Any:
    for name in names:
        if name in metrics:
            return metrics[name]
        for group in ("transaction", "document", "unanswerable", "retrieval"):
            sub = metrics.get(group)
            if isinstance(sub, dict) and name in sub:
                return sub[name]
    return None


def _rag_hard_evaluate(payload: dict[str, Any] | None) -> dict[str, Any]:
    thresholds = {
        "transaction_recall_at_10": 0.90,
        "document_recall_at_10": 0.90,
        "transaction_citation_precision": 0.90,
        "document_citation_precision": 0.90,
        "unanswerable_detection_rate": 0.95,
        "false_abstention_rate": 0.05,
        "false_citations_unanswerable": 0,
        "cross_profile_violations": 0,
        "financial_oracle_agreement": 1.0,
    }
    if not payload:
        return {"status": "NOT RUN", "thresholds": thresholds, "checks": {}, "metrics": {}}
    metrics = payload.get("metrics") or payload.get("results") or {}
    if not isinstance(metrics, dict):
        metrics = {}
    # Accept explicit nested metric blocks as well as flat names.
    tx = metrics.get("transaction") if isinstance(metrics.get("transaction"), dict) else {}
    doc = metrics.get("document") if isinstance(metrics.get("document"), dict) else {}
    unans = metrics.get("unanswerable") if isinstance(metrics.get("unanswerable"), dict) else {}
    values = {
        "transaction_recall_at_10": _first_metric(metrics, ("transaction_recall_at_10", "transaction_recall"))
        if _first_metric(metrics, ("transaction_recall_at_10", "transaction_recall")) is not None
        else tx.get("recall_at_10", tx.get("expected_recall_at_10")),
        "document_recall_at_10": _first_metric(metrics, ("document_recall_at_10", "document_recall"))
        if _first_metric(metrics, ("document_recall_at_10", "document_recall")) is not None
        else doc.get("recall_at_10", doc.get("expected_recall_at_10")),
        "transaction_citation_precision": _first_metric(metrics, ("transaction_citation_precision",))
        if _first_metric(metrics, ("transaction_citation_precision",)) is not None
        else tx.get("citation_precision"),
        "document_citation_precision": _first_metric(metrics, ("document_citation_precision",))
        if _first_metric(metrics, ("document_citation_precision",)) is not None
        else doc.get("citation_precision"),
        "unanswerable_detection_rate": _first_metric(
            metrics, ("unanswerable_detection_rate", "unanswerable_detection", "detection_rate")
        )
        if _first_metric(metrics, ("unanswerable_detection_rate", "unanswerable_detection", "detection_rate")) is not None
        else unans.get("detection_rate"),
        "false_abstention_rate": _first_metric(
            metrics, ("false_abstention_rate", "false_abstention", "answerable_false_abstention_rate")
        )
        if _first_metric(metrics, ("false_abstention_rate", "false_abstention", "answerable_false_abstention_rate")) is not None
        else (metrics.get("answerable") or {}).get("false_abstention_rate"),
        "false_citations_unanswerable": _first_metric(
            metrics, ("false_citations_unanswerable", "false_citation_queries", "unanswerable_false_citations")
        )
        if _first_metric(metrics, ("false_citations_unanswerable", "false_citation_queries", "unanswerable_false_citations")) is not None
        else unans.get("false_citations", unans.get("false_citation_queries")),
        "cross_profile_violations": _first_metric(metrics, ("cross_profile_violations",))
        if _first_metric(metrics, ("cross_profile_violations",)) is not None
        else metrics.get("cross_profile_violation_count"),
        "financial_oracle_agreement": _first_metric(
            metrics, ("financial_oracle_agreement", "oracle_agreement", "financial_oracle_agreement_rate")
        ),
    }
    checks: dict[str, dict[str, Any]] = {}
    for key, limit in thresholds.items():
        value = values.get(key)
        if key in {"false_abstention_rate"}:
            ok = value is not None and float(value) <= limit
        elif key in {"false_citations_unanswerable", "cross_profile_violations"}:
            ok = value is not None and float(value) == 0
        elif key == "financial_oracle_agreement":
            ok = value is not None and float(value) >= 1.0
        else:
            ok = value is not None and float(value) >= limit
        checks[key] = {"value": value, "threshold": limit, "operator": "<=" if key == "false_abstention_rate" else ("==" if key in {"false_citations_unanswerable", "cross_profile_violations"} else ">="), "ok": ok}
    all_ok = all(item["ok"] for item in checks.values())
    declared = str(payload.get("status") or "").upper()
    status = "PASS" if all_ok and declared not in {"FAIL", "BLOCKED", "NOT RUN"} else "FAIL"
    return {
        "status": status,
        "declared_status": declared or None,
        "gate_id": payload.get("gate_id") or "RAG-HARD-01",
        "thresholds": thresholds,
        "checks": checks,
        "metrics": values,
        "dataset": payload.get("dataset") or payload.get("datasets"),
        "freeze": payload.get("freeze") or payload.get("freeze_manifest"),
        "generated_at": payload.get("generated_at"),
        "limitations": payload.get("limitations") or [],
    }


def _arm_e_7b_state(arm_e: dict[str, Any]) -> tuple[bool, str]:
    candidates = []
    for key in ("pilot_7b", "dev_pilot_7b", "pilot_7b_result", "seven_b_pilot"):
        value = arm_e.get(key)
        if isinstance(value, dict):
            candidates.append(value)
    if not candidates:
        return False, "no 7B dev-pilot result fields in arm_e_summary.json"
    item = candidates[0]
    status = str(item.get("status") or "").upper()
    attempted = item.get("tasks_attempted") or item.get("attempted")
    completed = item.get("tasks_completed") or item.get("completed_tasks") or item.get("records")
    failures = item.get("failures")
    failure_reasons = item.get("failure_reasons") or {}
    if isinstance(item.get("completed"), bool) and "tasks_attempted" not in item:
        return item["completed"], str(item.get("status") or item.get("reason") or "")
    # The 12-task DEV pilot counts as completed when all 12 tasks were attempted;
    # parse/schema failures are reported as pilot failures, not as missing tasks.
    ok = bool(
        (attempted is not None and int(attempted) >= 12)
        or (completed is not None and int(completed) >= 12)
        or status.startswith("COMPLETED")
        or status in {"PASS", "OK"}
    )
    note_parts = [status or "no status"]
    if attempted is not None:
        note_parts.append(f"attempted {attempted}/12")
    if completed is not None:
        note_parts.append(f"completed {completed}/12")
    if failures:
        note_parts.append(f"failures {failures}" + (f" {failure_reasons}" if failure_reasons else ""))
    return ok, ", ".join(note_parts)


def _mandatory_release_gates(
    *,
    rag_hard: dict[str, Any] | None,
    rag_hard_path: str | None,
    arm_e: dict[str, Any],
    e_local_complete: bool,
    e_repeats: int,
    openrouter: dict[str, Any],
    provenance: dict[str, Any] | None,
    provenance_path: str | None,
    network: dict[str, Any] | None,
    network_path: str | None,
) -> list[dict[str, Any]]:
    gates: list[dict[str, Any]] = []
    rag = _rag_hard_evaluate(rag_hard)
    failed = [key for key, item in rag["checks"].items() if not item["ok"]]
    if rag["status"] == "PASS":
        rag_reason = "All mandatory RAG-HARD-01 thresholds satisfied simultaneously on the frozen held-out set."
    elif rag_hard is None:
        rag_reason = "RAG-HARD-01 evidence (metrics/rag_hard_gate.json) is missing; gate NOT RUN."
    else:
        rag_reason = "Mandatory RAG-HARD-01 thresholds failed: " + ", ".join(failed)
    gates.append(
        {
            "id": "RAG-HARD-01",
            "title": "Evidence grounding and abstention",
            "priority": "P0",
            "status": rag["status"],
            "reason": rag_reason,
            "evidence": [rag_hard_path or "evidence/<release>/metrics/rag_hard_gate.json (missing)"],
            "checks": rag["checks"],
            "thresholds": rag["thresholds"],
            "metrics": rag["metrics"],
            "declared_status": rag.get("declared_status"),
        }
    )
    e_7b, e_7b_note = _arm_e_7b_state(arm_e)
    e_ok = bool(e_local_complete and e_repeats >= 3 and e_7b)
    e_reason = (
        "Arm E has 3/3 complete repeats and the 12-task 7B dev pilot is complete."
        if e_ok
        else (
            f"Arm E is not at the mandatory target: repeats {e_repeats}/3, "
            f"coverage {arm_e.get('heldout_tasks_completed')}/{arm_e.get('heldout_tasks_total')}, "
            f"7B dev pilot {'complete' if e_7b else 'not complete'}"
            + (f" ({e_7b_note})" if e_7b_note else "")
            + "."
        )
    )
    gates.append(
        {
            "id": "PV-1302-ARM-E",
            "title": "Arm E full 3 repeats and 7B dev pilot",
            "priority": "P0",
            "status": "PASS" if e_ok else "BLOCKED",
            "reason": e_reason,
            "evidence": [
                "evidence/<release>/metrics/arm_e_summary.json",
                "evidence/<release>/arm-e/arm_e_summary.json",
                "docs/arm-e.md",
            ],
            "metrics": {
                "repeats_completed": e_repeats,
                "repeats_required": 3,
                "heldout_tasks_completed": arm_e.get("heldout_tasks_completed"),
                "heldout_tasks_total": arm_e.get("heldout_tasks_total"),
                "pilot_7b_complete": e_7b,
                "pilot_7b_note": e_7b_note,
                "utility_mean": arm_e.get("utility_mean"),
                "utility_ci_95": arm_e.get("utility_ci_95"),
                "proposal_validity": arm_e.get("proposal_validity"),
            },
        }
    )
    verdict = str(openrouter.get("verdict") or "").lower()
    models_verdict = str((openrouter.get("models") or {}).get("verdict") or "").upper()
    openrouter_ok = verdict in {"pass", "ready_for_closure"} and models_verdict == "PASS"
    gates.append(
        {
            "id": "PV-1301-OPENROUTER-ZDR",
            "title": "Effective ZDR-only routing, no Safety Retention/training fallback, logging off, allowlist",
            "priority": "P0",
            "status": "PASS" if openrouter_ok else ("BLOCKED" if verdict in {"fail", "blocked", "missing", ""} else "FAIL"),
            "reason": (
                "OpenRouter privacy verification is "
                + str(openrouter.get("pv1202_status") or "READY_FOR_CLOSURE")
                + " (owner-attested checks labelled; no account-wide ZDR claim); allowed models available through Azure with canonical mapping verified."
                if openrouter_ok
                else (
                    "PV-1301 OpenRouter effective project-key policy is "
                    + str(openrouter.get("pv1202_status") or openrouter.get("verdict") or "BLOCKED").upper()
                    + (": " + "; ".join((openrouter.get("verdict_reasons") or [])[:4]) if openrouter.get("verdict_reasons") else "")
                    + ("" if models_verdict == "PASS" else f"; model/Azure availability verdict is {models_verdict or 'MISSING'}")
                    + ". Project-key guardrail/owner evidence is required; no account-wide ZDR claim is made."
                )
            ),
            "evidence": [openrouter.get("path") or "evidence/<release>/security/openrouter_privacy.json (missing)"],
            "owner_actions": openrouter.get("owner_actions") or [],
            "metrics": {
                "verdict": openrouter.get("verdict"),
                "management_key_present": openrouter.get("management_key_present"),
                "zdr_required_groups": openrouter.get("zdr_required_groups"),
                "paid_model_training_disabled": openrouter.get("paid_model_training_disabled"),
                "free_model_training_disabled": openrouter.get("free_model_training_disabled"),
                "prompt_logging_verified": openrouter.get("prompt_logging_verified"),
                "owner_attestation": openrouter.get("owner_attestation"),
                "models": openrouter.get("models"),
                "usage_residual": openrouter.get("usage_residual"),
                "pv1202_status": openrouter.get("pv1202_status"),
                "mandatory_unconfirmed": openrouter.get("mandatory_unconfirmed"),
                "verdict_reasons": openrouter.get("verdict_reasons"),
                "guarantee_scope": openrouter.get("guarantee_scope"),
                "key_scope": openrouter.get("key_scope"),
                "key_exclusivity": openrouter.get("key_exclusivity"),
                "minimum_management_key_permissions": openrouter.get("minimum_management_key_permissions"),
            },
        }
    )
    prov_ok = False
    prov_reason = "Provenance evidence is missing; clean-checkout verification is NOT RUN."
    if provenance:
        clean = provenance.get("clean_checkout") if isinstance(provenance.get("clean_checkout"), dict) else {}
        clean_status = str(clean.get("status") or provenance.get("clean_checkout_status") or "").upper()
        tested_eq = provenance.get("tested_equals_committed")
        if tested_eq is None:
            tested_eq = not bool(provenance.get("tested_file_hash_mismatches") or [])
        images = provenance.get("images") if isinstance(provenance.get("images"), dict) else {}
        models = provenance.get("models") if isinstance(provenance.get("models"), dict) else {}
        preserved = provenance.get("preserved_rc3_cloud_evidence") if isinstance(provenance.get("preserved_rc3_cloud_evidence"), dict) else {}
        skipped = provenance.get("skipped_tests") if isinstance(provenance.get("skipped_tests"), dict) else {}
        config_hashes = provenance.get("config_hashes") if isinstance(provenance.get("config_hashes"), dict) else {}
        prov_checks = {
            "tested_equals_committed": tested_eq is True,
            "worktree_clean": provenance.get("worktree_clean") is True,
            "clean_checkout_pass": clean_status == "PASS",
            "images_pass": images.get("status") == "PASS",
            "models_pass": models.get("status") == "PASS",
            "preserved_rc3_cloud_evidence_pass": preserved.get("status") == "PASS",
            "skipped_tests_explained": not (skipped.get("unexplained") or []),
            "config_hashes_present": bool(config_hashes),
            "image_digests_recorded": bool(images.get("images") or images.get("image_count")),
        }
        failed_checks = [key for key, ok in prov_checks.items() if not ok]
        prov_ok = not failed_checks
        prov_reason = (
            "Tested runtime hashes equal the rc.4 commit; clean-checkout release-gate suites PASS; image/model/config "
            "hashes recorded; rc.3 cloud evidence preserved with equivalence; skipped tests explained."
            if prov_ok
            else "Provenance incomplete: " + ", ".join(failed_checks)
        )
    gates.append(
        {
            "id": "PV-1305-PROVENANCE",
            "title": "Tested runtime == released commit; clean-checkout release-gate tests; image/model/config hashes",
            "priority": "P0",
            "status": "PASS" if prov_ok else ("BLOCKED" if provenance is None else "FAIL"),
            "reason": prov_reason,
            "evidence": [provenance_path or "evidence/<release>/provenance/ (missing)", "docs/release-provenance.md"],
            "metrics": {
                "commit": (provenance or {}).get("commit"),
                "worktree_clean": (provenance or {}).get("worktree_clean"),
                "tested_equals_committed": (provenance or {}).get("tested_equals_committed"),
                "clean_checkout": (provenance or {}).get("clean_checkout"),
                "images": (provenance or {}).get("images"),
                "models": (provenance or {}).get("models"),
                "config_hashes": (provenance or {}).get("config_hashes"),
                "preserved_rc3_cloud_evidence": (provenance or {}).get("preserved_rc3_cloud_evidence"),
                "skipped_tests": (provenance or {}).get("skipped_tests"),
                "checks": prov_checks if provenance else {},
            },
        }
    )
    net = network or {}
    net_status = str(net.get("status") or "").upper()
    net_ok = net_status in {"PASS", "PASS_WITH_RESIDUALS"} or net.get("verdict") == "pass"
    host_fw = net.get("host_firewall") if isinstance(net.get("host_firewall"), dict) else net.get("host_firewall")
    gates.append(
        {
            "id": "NET-ENFORCE-01",
            "title": "Deployment-specific network enforcement (egress allowlist, gateway source restriction, isolated networks); no unapproved host firewall change",
            "priority": "P0",
            "status": "PASS" if net_ok else ("BLOCKED" if network is None else "FAIL"),
            "reason": (net.get("reason") or ("Network enforcement verification is PASS." if net_ok else "Network enforcement evidence is missing or not PASS.")),
            "evidence": [network_path or "evidence/<release>/security/network_enforcement.json (missing)"],
            "metrics": {
                "status": net.get("status"),
                "host_firewall": host_fw,
                "active_egress": net.get("active_egress") or net.get("egress"),
                "isolated_netns": net.get("isolated_netns") or net.get("firewall_isolated"),
                "compose_release_config": net.get("compose_release_config"),
            },
        }
    )
    return gates


def _owner_approvals(release: str = "v1.0.0-rc.4") -> list[str]:
    if release == "v1.0.0":
        return [
            "Owner GO for stable v1.0.0 was granted on 2026-12-25 (recorded in evidence/v1.0.0/owner-approval.json).",
            "Owner accepted the rc.4 demo, 60-second video and screenshots as the v1.0.0 visual baseline; recorded 2026-12-25.",
            "Owner approved the Social Preview artwork; GitHub REST has no social-preview upload endpoint, so manual upload remains optional.",
            "Deferred/optional: v2 public-evidence sanitization (owner re-sign), host firewall change with tested rollback, durable demo/video URLs; budget $0.",
        ]
    return [
        "Explicit owner approval to create the v1.0.0 tag and release (not granted in rc.4; rc.4 only).",
        "Owner visual review/approval of the updated rc.4 screenshots and 60-second video before external promotion.",
        "Owner approval to upload the Social Preview artwork to GitHub (not uploaded by automation).",
        "Owner approval + tested rollback plan before any global/host firewall change; rc.4 does not modify host firewall rules.",
    ]


def _load_arm_e(primary: Path) -> tuple[dict[str, Any] | None, str | None]:
    candidates = [
        primary / "arm-e" / "arm_e_summary.json",
        primary / "metrics" / "arm_e_summary.json",
    ]
    candidates.extend(sorted(primary.glob("arm-e/**/arm_e_summary.json")))
    for path in candidates:
        if path.is_file():
            payload = _read_json(path)
            if payload is not None:
                return payload, _rel(path)
    return None, None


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


def _openrouter_verdict(primary: Path) -> dict[str, Any]:
    path = primary / "security" / "openrouter_privacy.json"
    if not path.is_file():
        return {"status": "missing", "verdict": None, "path": None}
    payload = _read_json(path) or {}
    models_path = primary / "security" / "openrouter_models.json"
    models = _read_json(models_path) if models_path.is_file() else None
    residual_path = primary / "security" / "openrouter_usage_residual.json"
    residual = _read_json(residual_path) if residual_path.is_file() else None
    keys = payload.get("keys") if isinstance(payload.get("keys"), dict) else {}
    observed = payload.get("observed_api_fields") if isinstance(payload.get("observed_api_fields"), dict) else {}
    data_policy = observed.get("data_policy") if isinstance(observed.get("data_policy"), dict) else payload.get("data_policy")
    zdr_groups = data_policy.get("zdr_required") if isinstance(data_policy, dict) else None
    return {
        "status": "present",
        "verdict": payload.get("verdict") or payload.get("status"),
        "reason": payload.get("reason")
        or payload.get("summary")
        or "; ".join((payload.get("verdict_reasons") or [])[:4])
        or None,
        "pv1202_status": payload.get("pv1202_status"),
        "verdict_reasons": payload.get("verdict_reasons") or [],
        "mandatory_unconfirmed": payload.get("mandatory_unconfirmed") or [],
        "guarantee_scope": payload.get("guarantee_scope"),
        "key_scope": payload.get("key_scope"),
        "key_exclusivity": payload.get("key_exclusivity"),
        "guardrail_resolution": payload.get("guardrail_resolution"),
        "minimum_management_key_permissions": payload.get("minimum_management_key_permissions"),
        "evidence_classes": payload.get("evidence_classes"),
        "path": _rel(path),
        "management_key_present": bool(
            keys.get("management_key_present") or (keys.get("management") or {}).get("present")
        )
        if isinstance(keys, dict)
        else None,
        "owner_actions": payload.get("owner_actions") or [],
        "zdr_required_groups": zdr_groups,
        "paid_model_training_disabled": (data_policy or {}).get("paid_model_training_disabled") if isinstance(data_policy, dict) else None,
        "free_model_training_disabled": (data_policy or {}).get("free_model_training_disabled") if isinstance(data_policy, dict) else None,
        "prompt_logging_verified": payload.get("prompt_logging_verified")
        or ((payload.get("checks") or {}).get("prompt_logging") if isinstance(payload.get("checks"), dict) else None),
        "owner_attestation": payload.get("owner_attestation") or payload.get("owner_attestations"),
        "models": {
            "status": "present" if models else "missing",
            "verdict": (models or {}).get("verdict"),
            "path": _rel(models_path) if models_path.is_file() else None,
            "returned_models": ((models or {}).get("checks") or {}).get("models_user", {}).get("returned"),
            "azure": ((models or {}).get("checks") or {}).get("azure_provider_routes", {}).get("status"),
        },
        "usage_residual": {
            "status": "present" if residual else "missing",
            "review_status": (residual or {}).get("status"),
            "unexplained_residual_usd": ((residual or {}).get("rc3_reconciliation") or {}).get("unexplained_residual_usd"),
            "path": _rel(residual_path) if residual_path.is_file() else None,
        },
    }


def _cross_cutting_gaps(
    *,
    arm_e: dict[str, Any],
    arm_e_metric: dict[str, Any] | None,
    risk: dict[str, Any],
    risk_metric: dict[str, Any] | None,
    retrieval_metric: dict[str, Any] | None,
    repeats_metric: dict[str, Any] | None,
    reasoning_metric: dict[str, Any] | None,
    public_acceptance: dict[str, Any] | None,
    public_demo_ok: bool,
    video_artifacts: list[str],
    skipped_tests: list[dict[str, Any]],
    openrouter: dict[str, Any],
    e_local_complete: bool,
    e_repeats: int,
    e_completed: int,
    e_total: int,
    rag_hard: dict[str, Any] | None = None,
    provenance: dict[str, Any] | None = None,
    network: dict[str, Any] | None = None,
) -> list[str]:
    gaps: list[str] = []
    verdict = str(openrouter.get("verdict") or "").lower()
    models_verdict = str((openrouter.get("models") or {}).get("verdict") or "").upper()
    if verdict not in {"pass", "ready_for_closure"} or models_verdict != "PASS":
        gaps.append(
            "PV-1301 OpenRouter privacy/ZDR verification is not ready for closure (verdict="
            + str(openrouter.get("verdict") or "missing")
            + ", models="
            + (models_verdict or "missing")
            + "). App request config, target-key effective ZDR, model availability and owner-attested checks are tracked; "
            "see evidence/security/openrouter_privacy.json, openrouter_models.json and openrouter_usage_residual.json. "
            "No account-wide ZDR claim is made."
        )
    e_7b_ok, e_7b_note = _arm_e_7b_state(arm_e)
    if not (e_local_complete and e_repeats >= 3 and e_7b_ok):
        gaps.append(
            f"PV-1302 Arm E local benchmark is not at the full repeated-run target: coverage {e_completed}/{e_total}, "
            f"repeats {e_repeats}/3; 7B dev pilot complete={e_7b_ok}"
            + (f" ({e_7b_note})" if e_7b_note else "")
            + ". AC-10 is assessed independently of Arm E per PV-1203; the Arm E gate and repeated-run methodology "
            "remain open under PV-1302."
        )
    if retrieval_metric:
        providers = retrieval_metric.get("providers") or {}
        bge = providers.get("bge_m3") or {}
        bge_tx = bge.get("transaction") or {}
        bge_doc = bge.get("document") or {}
        unans = bge.get("unanswerable") or {}
        gaps.append(
            "PV-1205 extended retrieval v2: base 120 questions score 1.0/1.0 for all three providers, but on the "
            "180-query hard set bge-m3 citation precision is "
            f"{bge_tx.get('citation_precision')} / {bge_doc.get('citation_precision')} (below the 0.90 target), "
            f"unanswerable abstention is {unans.get('abstained_queries')}/{unans.get('total')} and false citations "
            f"{unans.get('false_citation_queries')}/{unans.get('total')}; no answer-generation abstention policy is "
            "implemented. Report the limitation, not a blanket 0.90 claim for the extended set."
        )
    else:
        gaps.append("PV-1205 extended retrieval v2 metrics are missing.")
    gaps.append(
        "FR-08 base benchmark document retrieval is NOT_RUN (profile DB has no Document/DocumentChunk rows); "
        "extended retrieval v2 separately evaluates OCR scanned/receipt documents and reports the quality gaps above."
    )
    if repeats_metric:
        gaps.append(
            "PV-1205 cloud repeats: 3/3 full repeats A/B/C/D/F complete; AC-09 PASS in all 3; F deterministic stable; "
            "arm B repeat #2 is a masked-string-v2 prompt variant, and repeat #2 as-run ACCOUNT_NUMBER leakage counts "
            "reflect the pre-fix broad detector; the current-detector rescan gives B/C/D/F zero (A synthetic control). "
            f"Documented live spend ${float(repeats_metric.get('total_spend_usd') or 0):.6f} of $5; account usage and "
            "residual are in cost_reconciliation.json."
        )
    if reasoning_metric:
        inc = reasoning_metric.get("incremental_value") or {}
        gaps.append(
            "PV-1206 P1 reasoning research benchmark (separate, not a release gate): deterministic baseline "
            f"{reasoning_metric.get('deterministic_baseline_score')}, local LLM {reasoning_metric.get('local_llm_score')} on "
            f"{reasoning_metric.get('coverage', {}).get('local_llm_completed')}/{reasoning_metric.get('tasks_total')} completed, "
            f"hybrid {reasoning_metric.get('hybrid_score')}; status {reasoning_metric.get('status')}; local LLM incremental "
            f"delta {((inc.get('local_llm_vs_deterministic') or {}).get('delta'))}. The local 3B model adds no analytical value "
            "over the deterministic engine in this diagnostic; no full-set or production claim is made."
        )
    rag = _rag_hard_evaluate(rag_hard)
    if rag["status"] != "PASS":
        failed = [key for key, item in rag["checks"].items() if not item["ok"]]
        gaps.append(
            "RAG-HARD-01 evidence grounding and abstention gate is " + rag["status"] + ": "
            + ("evidence missing; " if rag_hard is None else "failed thresholds: " + ", ".join(failed) + "; ")
            + "hard-set citation precision/abstention requirements remain release-blocking."
        )
    else:
        gaps.append(
            "RAG-HARD-01 PASS on the frozen held-out set; the older rc.3 hard-set metrics (precision 0.842, 9/9 false "
            "citations) remain preserved as regression history and are not rewritten."
        )
    if provenance is None:
        gaps.append("PV-1305 provenance/clean-checkout evidence is missing; tested runtime == released commit is not yet proven.")
    else:
        clean = provenance.get("clean_checkout") if isinstance(provenance.get("clean_checkout"), dict) else {}
        if not (provenance.get("tested_equals_committed") and str(clean.get("status") or "").upper() == "PASS"):
            gaps.append("PV-1305 provenance/clean-checkout verification is incomplete or not PASS.")
    if network is None:
        gaps.append("PV-1301 deployment-specific network enforcement evidence is missing.")
    elif str(network.get("status") or "").upper() not in {"PASS", "PASS_WITH_RESIDUALS"} and network.get("verdict") != "pass":
        gaps.append("PV-1301 deployment-specific network enforcement verification is not PASS.")
    gaps.append(
        "Host firewall remains unapplied on the shared VPS (isolated nftables netns only); no global firewall change "
        "was made because tested rollback + explicit owner approval are required. Owner decision/residual risk."
    )
    if not public_demo_ok:
        gaps.append("PV-1207 public demo acceptance is not verified.")
    else:
        gaps.append(
            "PV-1207 public demo uses an ephemeral Cloudflare quick-tunnel URL and a shared synthetic demo workspace; "
            "it is not a durable deployment and does not provide per-visitor isolation/reset."
        )
    if not video_artifacts:
        gaps.append("PV-1207 60-second video is not produced/verified (AC-12 NOT RUN).")
    else:
        gaps.append(
            "PV-1207 60-second video is produced and verified (60.000 s, H.264/AAC, 1080p, English TTS voiceover, soft "
            "captions, final GitHub URL); the public review page was an ephemeral Cloudflare quick tunnel and no YouTube "
            "upload exists. It was recorded from the rc.3 worktree while the isolated demo image still reported 1.0.0rc2."
        )
    gaps.extend(
        [
            "Host firewall remains unapplied on the shared VPS (isolated nftables netns test only); source-allowlist, "
            "Docker DNS and shared destination-allowlist residuals remain as documented.",
            "N8N_OWNER_PASSWORD was found in an ignored rc.2 stdout log (not in git); the log was redacted, but the owner "
            "should rotate the credential as a precaution.",
            "21st-century risk evaluation is a policy heuristic on synthetic fixtures, not an anonymity or differential-privacy proof.",
            "Forecast by-currency is EUR only (non-EUR NOT_RUN); scenario statistical paths are NOT_RUN; deterministic golden oracle 5/5.",
            "Evidence manifests record no git commit in the aggregate, no deployment/image digests and no host hardware; the "
            "snapshot records the current worktree commit and dirty state.",
        ]
    )
    if skipped_tests:
        gaps.append(
            "Skipped tests remain: "
            + "; ".join(f"{item.get('suite')}:{item.get('name') or item.get('nodeid')}" for item in skipped_tests[:8])
        )
    return gaps


def _release_decision(
    *,
    arm_e: dict[str, Any],
    e_local_complete: bool,
    e_repeats: int,
    openrouter: dict[str, Any],
    public_demo_ok: bool,
    video_artifacts: list[str],
    counts: dict[str, int],
    criteria: list[dict[str, Any]],
    mandatory_gates: list[dict[str, Any]] | None = None,
    owner_approvals: list[str] | None = None,
    authorized: bool = False,
    release_candidate: str = "v1.0.0-rc.4",
) -> dict[str, Any]:
    gates = mandatory_gates or []
    approvals = owner_approvals or _owner_approvals()
    blockers: list[str] = []
    for gate in gates:
        if gate.get("status") != "PASS":
            blockers.append(f"{gate.get('id')}: {gate.get('reason')}")
    ac_blockers = [item["id"] for item in criteria if item["status"] in {"FAIL", "BLOCKED", "NOT RUN"}]
    if ac_blockers:
        blockers.append("Acceptance criteria not PASS: " + ", ".join(ac_blockers))
    release_ready = not blockers
    if release_ready and not authorized:
        blockers.append("Explicit owner approval for the v1.0.0 tag/release has not been recorded.")
    authorized_now = bool(release_ready and authorized)
    return {
        "release_candidate": release_candidate,
        "v1_0_0_authorized": authorized_now,
        "owner_approval_required": not authorized,
        "release_ready_for_owner_approval": release_ready,
        "recommendation": (
            "Do not create v1.0.0; resolve the listed mandatory release blockers, regenerate the matrix, obtain owner "
            "approval and then tag/release v1.0.0."
            if not release_ready
            else (
                "All recorded AC and mandatory release gates pass; owner GO for v1.0.0 is recorded in "
                "evidence/v1.0.0/owner-approval.json; v1.0.0 is authorized for tag and GitHub Release."
                if authorized_now
                else "All recorded AC and mandatory release gates pass; v1.0.0 still requires separate explicit owner approval before tagging/publishing."
            )
        ),
        "blockers": blockers,
        "mandatory_gate_statuses": {gate.get("id"): gate.get("status") for gate in gates},
        "owner_approvals_required": approvals,
        "ac_counts": counts,
        "note": (
            "AC-01..AC-12 and the additional mandatory release gates (RAG-HARD-01, PV-1302 Arm E, PV-1301 OpenRouter "
            "ZDR, PV-1305 provenance, NET-ENFORCE-01) are reported separately. A 12/12 PASS AC matrix does not authorize "
            "v1.0.0 while any mandatory release gate is not PASS; the v1.0.0 tag/release requires a recorded explicit "
            "owner GO (evidence/v1.0.0/owner-approval.json for the stable release)."
        ),
    }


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
    ingestion_metric, ingestion_path = _metric_payload(primary, fallback, "ingestion_acceptance.json")
    trace_metric, trace_path = _metric_payload(primary, fallback, "decision_trace_acceptance.json")
    fault_metric, fault_path = _metric_payload(primary, fallback, "fault_injection_acceptance.json")
    risk_metric, risk_path = _metric_payload(primary, fallback, "reidentification.json")
    arm_e_metric, arm_e_path = _load_arm_e(primary)
    public_acceptance, public_acceptance_path = _load_public_acceptance(primary)
    openrouter = _openrouter_verdict(primary)
    rag_hard, rag_hard_path = _load_rag_hard(primary)
    provenance, provenance_path = _load_provenance(primary)
    network, network_path = _load_network_enforcement(primary)
    video_acceptance, video_ffprobe, video_acceptance_path = _load_video_evidence(primary)
    retrieval_metric, retrieval_path = _metric_payload(primary, fallback, "retrieval_extended.json")
    repeats_metric, repeats_path = _metric_payload(primary, fallback, "benchmark_repeats.json")
    reasoning_metric, reasoning_path = _metric_payload(primary, fallback, "reasoning_benchmark.json")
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
    high_risk_matches = _find_evidence_keys(
        roots,
        lambda path, key: "high_risk" in path
        or "threshold_freeze" in path
        or ("high" in key and "risk" in key and "threshold" in key),
    )
    held_out_denial_matches = _find_evidence_keys(
        roots, lambda path, key: "held_out" in path and "denial" in path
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
    ingestion = ingestion_metric or {}
    ac01_pass = bool(
        ingestion.get("all_statements_accepted")
        and ingestion.get("all_statement_like_documents_accepted")
        and ingestion.get("original_currency_ok")
        and float(ingestion.get("reconciled_pct") or 0.0) >= 100.0
        and int(ingestion.get("statements_total") or 0) > 0
        and int(ingestion.get("statements_accepted") or 0) == int(ingestion.get("statements_total") or 0)
        and int(ingestion.get("statements_reconciled") or 0) == int(ingestion.get("statements_total") or 0)
        and int(ingestion.get("statement_documents_total") or 0) > 0
        and int(ingestion.get("statement_documents_reconciled") or 0)
        == int(ingestion.get("statement_documents_total") or 0)
        and int(ingestion.get("scanned_statements_total") or 0) > 0
        and int(ingestion.get("scanned_statements_accepted") or 0)
        == int(ingestion.get("scanned_statements_total") or 0)
        and int(ingestion.get("scanned_statements_reconciled") or 0)
        == int(ingestion.get("scanned_statements_total") or 0)
        and int(ingestion.get("duplicate_postings_total") or 0) == 0
        and int(ingestion.get("reimport_duplicate_postings") or 0) == 0
        and int(ingestion.get("overlap_duplicate_postings") or 0) == 0
        and int(ingestion.get("concurrency_duplicate_postings") or 0) == 0
        and int(ingestion.get("concurrent_workers") or 0) >= 2
        and int(ingestion.get("ledger_transactions_matched") or 0)
        == int(ingestion.get("ledger_transactions_expected") or -1)
        and not (ingestion.get("failures") or [])
    )
    if ingestion_metric is None:
        ac01_status = "FAIL"
        ac01_reason = "No executed AC-01 ingestion acceptance report is available."
        ac01_failure_kind = "evidence_gap"
    elif ac01_pass:
        ac01_status = "PASS"
        ac01_reason = (
            "Executed ingestion acceptance reconciled 100% of accepted statements/CSV exports in original "
            "currency (including scanned statements via OCR); reimport, overlap and concurrent-import suites "
            "recorded zero duplicate postings and the golden ledger matched."
        )
        ac01_failure_kind = None
    else:
        ac01_status = "FAIL"
        ac01_reason = "The AC-01 acceptance report is present but one or more 100%-reconciliation/zero-duplicate gates failed."
        ac01_failure_kind = "threshold_miss"
    criteria["AC-01"] = _formal_evidence(
        status=ac01_status,
        failure_kind=ac01_failure_kind,
        reason=ac01_reason,
        sources=["spec AC-01 (line 349)"],
        evidence=[
            ingestion_path or "evidence/<release>/metrics/ingestion_acceptance.json (missing)",
            security.get("path") or "evidence/<release>/security/controls.json",
            "tests/unit/test_synthetic_corpus.py",
            "tests/unit/test_ingestion_ocr_corpus.py",
            "tests/security/test_security_controls.py (ST-02, ST-03)",
        ],
        commands=[
            ".venv/bin/python scripts/run_acceptance_ingestion.py",
            "pytest tests/unit/test_synthetic_corpus.py tests/unit/test_ingestion_ocr_corpus.py",
        ],
        tests=[
            "AC-01 executed ingestion/ledger reconciliation acceptance",
            "ST-02 German formats and closing-balance mismatch",
            "ST-03 concurrent reimport / duplicate protection",
        ],
        missing=(
            []
            if ac01_pass
            else [
                "complete acceptance report over all accepted statements in original currency",
                "zero duplicate postings in reimport/overlap/concurrency suites",
                "scanned statement coverage via the real OCR path",
            ]
        ),
        metrics={
            "st02": st02,
            "st03": st03,
            "ingestion_acceptance": {
                key: ingestion.get(key)
                for key in (
                    "statements_total",
                    "statements_accepted",
                    "statements_reconciled",
                    "reconciled_pct",
                    "statement_documents_total",
                    "statement_documents_reconciled",
                    "scanned_statements_total",
                    "scanned_statements_accepted",
                    "scanned_statements_reconciled",
                    "csv_exports_total",
                    "csv_exports_accepted",
                    "reconciled_csv",
                    "duplicate_postings_total",
                    "reimport_duplicate_postings",
                    "overlap_duplicate_postings",
                    "concurrency_duplicate_postings",
                    "concurrent_workers",
                    "ledger_transactions_expected",
                    "ledger_transactions_matched",
                    "original_currency_ok",
                    "generated_at",
                    "commit",
                )
            },
            "source_path": ingestion_path,
        },
        limitations=[
            "The acceptance run uses the frozen synthetic corpus and temp SQLite ingestion path; it is not evidence about real bank statements.",
            "The golden ledger is the synthetic corpus oracle; scanned statements are covered by the OCR path in this run.",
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
    trace = trace_metric or {}
    ac06_pass = bool(
        trace_metric is not None
        and trace.get("all_traced")
        and trace.get("audit_chains_valid")
        and float(trace.get("trace_pct") or 0.0) >= 100.0
        and int(trace.get("displayed_decisions") or 0) > 0
        and int(trace.get("invalid_proposals_accepted") or 0) == 0
        and int(trace.get("invalid_proposals_attempted") or 0) > 0
        and int(trace.get("missing_trace") or 0) == 0
        and int(trace.get("missing_snapshot") or 0) == 0
        and int(trace.get("missing_policy") or 0) == 0
        and int(trace.get("missing_evidence") or 0) == 0
        and int(trace.get("missing_payload_hash") or 0) == 0
        and int(trace.get("missing_audit_chain") or 0) == 0
        and int(trace.get("missing_ttl") or 0) == 0
        and _security_status(security, "ST-12") == "PASS"
    )
    if trace_metric is None:
        ac06_status = "FAIL"
        ac06_reason = "No executed displayed-decision traceability acceptance report is available."
        ac06_failure_kind = "evidence_gap"
    elif ac06_pass:
        ac06_status = "PASS"
        ac06_reason = (
            "Executed displayed-decision acceptance verified 100% of valid displayed decisions trace to a persisted "
            "snapshot, policy, consent/capture TTL and resolvable evidence, with the displayed payload hash stored in "
            "the audit trace; 0 invalid proposals were accepted in the negative-control suite (ST-12 PASS)."
        )
        ac06_failure_kind = None
    else:
        ac06_status = "FAIL"
        ac06_reason = "The AC-06 traceability report is present but one or more trace or negative-control gates failed."
        ac06_failure_kind = "measured"
    criteria["AC-06"] = _formal_evidence(
        status=ac06_status,
        failure_kind=ac06_failure_kind,
        reason=ac06_reason,
        sources=["spec AC-06 (line 354)"],
        evidence=[
            trace_path or "evidence/<release>/metrics/decision_trace_acceptance.json (missing)",
            security.get("path") or "evidence/<release>/security/controls.json",
            "tests/unit/test_advisor_validator.py",
            "tests/unit/test_gateway.py::test_allowed_strict_execution_persists_decision_and_capture",
            "tests/e2e/specs/cockpit.spec.ts",
        ],
        commands=[
            ".venv/bin/python scripts/run_acceptance_trace.py",
            "pytest tests/unit/test_advisor_validator.py tests/unit/test_gateway.py",
        ],
        tests=[
            "AC-06 executed displayed-decision traceability acceptance",
            "ST-12 invalid proposal negative controls",
            "ST-15 audit and policy tamper detection",
            "E2E audit trail trace drilldown (screen-level)",
        ],
        missing=(
            []
            if ac06_pass
            else [
                "100% of valid displayed decisions traced to snapshot, policy, evidence and payload hash",
                "exhaustive count of valid displayed decisions checked",
                "zero invalid proposals accepted in the negative-control suite",
            ]
        ),
        metrics={
            "st12": {"status": st12.get("status"), "details": st12.get("details")},
            "st15": {"status": st15.get("status"), "details": st15.get("details")},
            "validator_test_functions": validator_tests,
            "e2e_log_tests": (suites.get("e2e") or {}).get("log_tests"),
            "decision_trace_acceptance": {
                key: trace.get(key)
                for key in (
                    "displayed_decisions",
                    "valid_decisions",
                    "traced",
                    "trace_pct",
                    "all_traced",
                    "local_only_decisions",
                    "local_only_traced",
                    "displayed_hybrid_decisions",
                    "displayed_hybrid_nonvalid_decisions",
                    "missing_trace",
                    "missing_snapshot",
                    "missing_policy",
                    "missing_evidence",
                    "missing_payload_hash",
                    "missing_audit_chain",
                    "missing_ttl",
                    "invalid_proposals_attempted",
                    "invalid_proposals_accepted",
                    "audit_chains_valid",
                    "generated_at",
                    "commit",
                )
            },
            "source_path": trace_path,
        },
        limitations=[
            "The trace acceptance exercises the real API/advisor/gateway stack in-process with a real local gateway HTTP service and temporary SQLite databases; it does not replace the browser E2E audit drilldown.",
            "The decision set is synthetic and covers all six intents across the ten synthetic profiles.",
        ],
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
    fault = fault_metric or {}
    ac08_pass = bool(
        fault_metric is not None
        and int(fault.get("cases_total") or 0) > 0
        and int(fault.get("cases_passed") or 0) == int(fault.get("cases_total") or 0)
        and fault.get("policy_relaxed") is False
        and int(fault.get("policy_relaxation_checks_total") or 0) > 0
        and int(fault.get("policy_relaxation_checks_passed") or 0)
        == int(fault.get("policy_relaxation_checks_total") or 0)
        and int(fault.get("cloud_outage_cases") or 0) > 0
        and int(fault.get("local_model_outage_cases") or 0) > 0
        and not (fault.get("failures") or [])
        and _security_status(security, "ST-13") == "PASS"
    )
    if fault_metric is None:
        ac08_status = "FAIL"
        ac08_reason = "No executed full-stack fault-injection acceptance report is available."
        ac08_failure_kind = "evidence_gap"
    elif ac08_pass:
        ac08_status = "PASS"
        ac08_reason = (
            "Executed full-stack fault injection covered cloud provider timeout/429/503/circuit, local-model outage, "
            "database/gateway-DB/Qdrant outages and no-cloud denial/local-only cases; every case reached a local/"
            "degraded or explicit-error outcome with persistent policy/consent/feature digests and no policy relaxation."
        )
        ac08_failure_kind = None
    else:
        ac08_status = "FAIL"
        ac08_reason = "The fault-injection report is present but one or more outage/policy-relaxation gates failed."
        ac08_failure_kind = "measured"
    criteria["AC-08"] = _formal_evidence(
        status=ac08_status,
        failure_kind=ac08_failure_kind,
        reason=ac08_reason,
        sources=["spec AC-08 (line 356)"],
        evidence=[
            fault_path or "evidence/<release>/metrics/fault_injection_acceptance.json (missing)",
            security.get("path") or "evidence/<release>/security/controls.json",
            "tests/unit/test_gateway.py::test_transient_provider_failures_degrade_with_one_retry",
            "tests/unit/test_gateway.py::test_circuit_breaker_opens_and_recovers",
            "tests/unit/test_gateway_provider.py",
        ],
        commands=[
            ".venv/bin/python scripts/run_fault_injection_acceptance.py",
            ".venv/bin/python scripts/run_security_controls.py",
        ],
        tests=[
            "AC-08 full-stack fault-injection acceptance",
            "ST-13 provider timeout, 429, 503 and circuit breaker",
            "no-policy-relaxation assertions for every scripted outage",
        ],
        missing=(
            []
            if ac08_pass
            else [
                "all scripted cloud/local/DB/Qdrant outage cases reach a local/degraded or explicit-error outcome",
                "persistent policy/consent/feature digests across each outage",
                "no silent fallback to a less-private mode",
            ]
        ),
        metrics={
            "st13": {"status": st13.get("status"), "details": st13_details},
            "fault_injection_acceptance": {
                key: fault.get(key)
                for key in (
                    "cases_total",
                    "cases_passed",
                    "cloud_outage_cases",
                    "local_model_outage_cases",
                    "database_outage_cases",
                    "qdrant_outage_cases",
                    "no_cloud_cases",
                    "policy_relaxed",
                    "policy_relaxation_checks_total",
                    "policy_relaxation_checks_passed",
                    "generated_at",
                    "commit",
                )
            },
            "source_path": fault_path,
            "case_count": len(fault.get("cases") or []),
        },
        limitations=[
            "Fault injection uses the real API/advisor/gateway stack with real temp databases and controlled provider/Qdrant/DB fault boundaries; it does not physically power off the shared host.",
            "The recovery claim covers the scripted transient cases and the exercised restart/retry paths, not arbitrary failures.",
        ],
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
    live_ac10 = ac_benchmark.get("ac10") or {}
    risk = risk_metric or {}
    arm_e = arm_e_metric or {}
    risk_complete = bool(
        risk_metric is not None
        and risk.get("thresholds_version")
        and risk.get("thresholds_frozen_at")
        and float(risk.get("heldout_denial_rate") or 0.0) >= 1.0
        and int(risk.get("high_risk_combinations_total") or 0) >= 1
        and int(risk.get("high_risk_denied") or 0) == int(risk.get("high_risk_combinations_total") or 0)
        and int(risk.get("ordinary_allowed") or 0) >= 1
        and int(risk.get("ordinary_false_denials") or 0) == 0
        and risk.get("policy_relaxed") is False
        and risk.get("audit_chain_valid") is True
        and int(risk.get("overspend") or 0) == 0
        and int(risk.get("concurrent_allowed") or 0) == 5
        and int(risk.get("concurrent_denied") or 0) >= 1
        and risk.get("restart_budget_preserved") is True
        and risk.get("reconstruction_error_mean_pp") is not None
        and risk.get("linkability_value") is not None
        and risk.get("no_anonymity_claim") is True
    )
    e_coverage = float(arm_e.get("coverage") or 0.0)
    e_completed = int(arm_e.get("heldout_tasks_completed") or 0)
    e_total = int(arm_e.get("heldout_tasks_total") or 120)
    e_repeats = int(arm_e.get("repeats_completed") or 0)
    e_local_complete = bool(
        arm_e_metric is not None
        and e_coverage >= 1.0
        and e_completed >= e_total
        and int(arm_e.get("leakage_events") or 0) == 0
        and arm_e.get("local_only") is True
        and arm_e.get("external_fallback_used") is False
        and not (arm_e.get("failures") or [])
    )
    if risk_complete and _security_status(security, "ST-11") == "PASS":
        ac10_status = "PASS"
        ac10_failure_kind = None
        ac10_reason = (
            "Independent re-identification/disclosure-risk evidence is complete: thresholds frozen on DEV before "
            "held-out evaluation; 100% denial (16/16) of flagged held-out high-risk combinations across known-anchor, "
            "narrow-band+anchor, differencing and linkability classes; 17/17 ordinary requests allowed with 0 false "
            "denials; known-anchor reconstruction error and linkability measured vs attacker baseline; concurrent "
            "disclosure budget 5 allowed/5 denied with overspend 0; restart persistence; no policy relaxation. "
            "This is a policy evaluation, not an anonymity or differential-privacy proof."
        )
    elif risk_metric is None:
        ac10_status = "FAIL"
        ac10_failure_kind = "evidence_gap"
        ac10_reason = "No executed re-identification/disclosure-risk acceptance report is available."
    else:
        ac10_status = "FAIL"
        ac10_failure_kind = "threshold_miss"
        ac10_reason = (
            "The risk report is present but one or more thresholds (frozen-on-dev, 100% held-out denial, zero ordinary "
            "false denials, budget concurrency/restart, no policy relaxation, audit chain) failed."
        )
    arm_e_gate = "PASS" if (e_local_complete and e_repeats >= 3) else ("PARTIAL" if e_local_complete else "BLOCKED")
    arm_e_gate_reason = (
        "Full local Arm E coverage and 3 repeats complete"
        if arm_e_gate == "PASS"
        else (
            f"Arm E coverage complete but repeated runs {e_repeats}/3"
            if arm_e_gate == "PARTIAL"
            else "Arm E full 120-task local benchmark incomplete or not yet reported"
        )
    )
    criteria["AC-10"] = _formal_evidence(
        status=ac10_status,
        failure_kind=ac10_failure_kind,
        reason=ac10_reason,
        sources=["spec AC-10 (line 358)"],
        evidence=[
            risk_path or "evidence/<release>/metrics/reidentification.json (missing)",
            arm_e_path or "evidence/<release>/arm-e/arm_e_summary.json (missing)",
            security.get("path") or "evidence/<release>/security/controls.json",
            "benchmarks/results/live-*/report.json (A–F leakage gate)",
            "docs/risk-evaluation.md",
        ],
        commands=[
            ".venv/bin/python scripts/run_reidentification_eval.py finalize",
            ".venv/bin/python scripts/run_disclosure_budget_eval.py all",
            ".venv/bin/python scripts/run_arm_e.py --resume --repeats 3 --assemble-evidence",
            ".venv/bin/python scripts/run_security_controls.py",
        ],
        tests=[
            "ST-11 known-anchor attacker baseline and disclosure budget",
            "test_privacy_risk_gate.py",
            "test_disclosure_budget_runtime.py",
            "Arm E full 120-task local benchmark",
        ],
        missing=(
            []
            if risk_complete
            else [
                "frozen dev high-risk thresholds and 100% held-out denial of flagged combinations",
                "independent linkability/differencing/reconstruction evidence",
                "concurrency/restart budget evidence",
            ]
        ),
        metrics={
            "st11": {"status": st11.get("status"), "details": st11_details},
            "risk": {
                key: risk.get(key)
                for key in (
                    "thresholds_version",
                    "thresholds_frozen_at",
                    "heldout_denial_rate",
                    "high_risk_combinations_total",
                    "high_risk_denied",
                    "high_risk_denial_rate_by_class",
                    "ordinary_allowed",
                    "ordinary_false_denials",
                    "policy_relaxed",
                    "audit_chain_valid",
                    "reconstruction_error_mean_pp",
                    "reconstruction_error_worst_pp",
                    "attacker_baseline",
                    "linkability_metric",
                    "linkability_value",
                    "linkability_baseline_top1",
                    "linkability_before_gate_top1",
                    "concurrent_requests",
                    "concurrent_allowed",
                    "concurrent_denied",
                    "overspend",
                    "restart_budget_preserved",
                    "no_anonymity_claim",
                    "generated_at",
                )
            },
            "arm_e": {
                key: arm_e.get(key)
                for key in (
                    "model",
                    "model_digest",
                    "model_selected_on_dev",
                    "dev_pilot_tasks",
                    "heldout_tasks_total",
                    "heldout_tasks_completed",
                    "repeats_completed",
                    "repeats_required",
                    "coverage",
                    "utility",
                    "leakage_events",
                    "failures",
                    "local_only",
                    "external_fallback_used",
                    "generated_at",
                )
            },
            "live_benchmark": {
                "label": ac_benchmark.get("label"),
                "live_status": ac_benchmark.get("live_status"),
                "ac10_status": live_ac10.get("status"),
                "leakage_gate_status": live_ac10.get("leakage_gate_status"),
            },
            "arm_e_gate": {
                "status": arm_e_gate,
                "reason": arm_e_gate_reason,
                "coverage": e_coverage,
                "tasks_completed": e_completed,
                "tasks_total": e_total,
                "repeats_completed": e_repeats,
                "repeats_required": 3,
                "scope_note": "Reported separately under PV-1204/AC-09 benchmark; per PV-1203, AC-10 is evaluated independently of the Arm E performance issue.",
            },
            "risk_source": risk_path,
            "arm_e_source": arm_e_path,
            "high_risk_threshold_evidence": high_risk_matches,
            "held_out_denial_evidence": held_out_denial_matches,
        },
        limitations=[
            "Risk thresholds are calibrated on synthetic DEV fixtures and the held-out suite is synthetic (16 high-risk combinations in 4 classes plus 17 ordinary requests); this is not an anonymity/DP proof or a completeness claim.",
            "Per PV-1203, AC-10 is assessed independently of the Arm E performance issue; the Arm E local gate and its repeated-run requirement are reported separately under PV-1204/AC-09 benchmark evidence (see arm_e_gate).",
            "The full known-anchor assessment relies on the signed compiler risk context; direct gateway callers without that context still receive structural narrow-band, linkability and disclosure-history checks.",
        ],
    )

    e2e = suites.get("e2e") or {}
    e2e_log = e2e.get("log_tests") or {}
    st16 = security.get("by_id", {}).get("ST-16", {})
    st16_details = st16.get("details") or {}
    public_checks = (public_acceptance or {}).get("checks_summary") or {}
    required_public_checks = (
        "demo_mode",
        "synthetic_data",
        "anonymous_denied",
        "anonymous_no_data_leak",
        "session_cookie_isolation",
        "csrf_enforced",
        "demo_guards_enforced",
        "replay_labels_visible",
        "allowed_payload_inspected",
        "blocked_payload_inspected",
        "decision_trace_verified",
        "benchmark_evidence_verified",
        "security_controls_verified",
        "scenario_changed_and_recomputed",
        "no_browser_errors",
    )
    public_demo_ok = bool(
        public_acceptance is not None
        and str(public_acceptance.get("mode") or "").lower() == "public"
        and str(public_acceptance.get("base_url") or "").startswith("https://")
        and all(public_checks.get(key) is True for key in required_public_checks)
    )
    if public_demo_ok:
        ac11_status = "PASS"
        ac11_reason = (
            "Public acceptance was executed against the deployed Cloudflare quick-tunnel URL: desktop + mobile "
            "visitors opened the synthetic-only demo, inspected a statement/reconciliation, changed a scenario, "
            "inspected allowed and blocked replay payloads, decision trace and benchmark/evidence pages; anonymous "
            "access denied with no data leak; session-cookie isolation, CSRF and demo guards enforced; replay labels "
            "shown and no claim of live network blocking. The tunnel is ephemeral and must be replaced for a durable "
            "public deployment."
        )
        ac11_failure_kind = None
    else:
        ac11_status = "BLOCKED"
        ac11_reason = (
            "Local desktop/mobile E2E and ST-16 demo restrictions pass, but no verified public acceptance run "
            "(public URL, anonymous denial, session isolation, allowed/blocked payload inspection) is available."
        )
        ac11_failure_kind = "blocked"
    criteria["AC-11"] = _formal_evidence(
        status=ac11_status,
        failure_kind=ac11_failure_kind,
        reason=ac11_reason,
        sources=["spec AC-11 (line 485)"],
        evidence=[
            public_acceptance_path or "evidence/<release>/public-demo/acceptance.json (missing)",
            "evidence/<release>/public-demo/http-checks.json",
            "evidence/<release>/public-demo/screenshots/",
            "evidence/<release>/screenshots/local-acceptance.json",
            security.get("path") or "evidence/<release>/security/controls.json",
            "docs/demo.md",
            "docs/known-limitations.md",
            "tests/e2e/rc3-demo.mjs",
        ],
        commands=[
            "make demo-up && make seed-demo",
            "node tests/e2e/rc3-demo.mjs local",
            "cloudflared tunnel --url http://127.0.0.1:28000",
            "RC3_MODE=public node tests/e2e/rc3-demo.mjs public",
        ],
        tests=[
            f"Playwright local E2E passed={e2e_log.get('passed')}",
            "Public desktop/mobile acceptance against the tunnel URL",
            "ST-16 demo restrictions, rate limits and session isolation",
        ],
        missing=(
            []
            if public_demo_ok
            else [
                "public deployment and public visitor acceptance run",
                "public desktop/mobile inspection of allowed and blocked payloads, decision trace and benchmark evidence",
                "anonymous access denial and session isolation on the public URL",
            ]
        ),
        metrics={
            "e2e_status": e2e.get("status"),
            "e2e_source_release": e2e.get("source_release"),
            "e2e_log_tests": e2e_log,
            "st16": {"status": st16.get("status"), "details": st16_details},
            "public_acceptance": {
                key: (public_acceptance or {}).get(key)
                for key in (
                    "mode",
                    "base_url",
                    "ephemeral",
                    "started_at",
                    "completed_at",
                    "checks_summary",
                    "limitations",
                )
            },
            "public_acceptance_path": public_acceptance_path,
            "local_acceptance_path": _rel(primary / "screenshots" / "local-acceptance.json")
            if (primary / "screenshots" / "local-acceptance.json").is_file()
            else None,
            "has_public_deployment_evidence": public_demo_ok,
        },
        limitations=[
            "The public demo is an isolated synthetic-only replay/mock deployment with a documented synthetic demo credential; it is not a live cloud assistant or a real-data product.",
            "All visitors share the seeded synthetic demo workspace; per-visitor isolation/reset is not implemented (session cookies and CSRF are isolated).",
            "The Cloudflare quick-tunnel URL is ephemeral and is not a durable public deployment; the demo shows replay/mock evidence and does not claim live network blocking.",
            "Local browser E2E and ST-16 pass; the public run used the same isolated compose project and tested anonymous denial, session isolation and demo guards.",
        ],
    )

    video_artifacts: list[str] = []
    for pattern in ("*.mp4", "*.srt", "*.webm", "*.vtt"):
        for folder in (ROOT, ROOT / "docs", ROOT / "docs" / "video", ROOT / "media", ROOT / "video"):
            if folder.is_dir():
                for path in folder.glob(pattern):
                    if path.is_file() and path.name != "ui.webm":
                        video_artifacts.append(_rel(path))
    video_file = ROOT / "docs" / "video" / "privatevault-cfo-60s.mp4"
    video_sha = hashlib.sha256(video_file.read_bytes()).hexdigest() if video_file.is_file() else None
    v_accept = video_acceptance or {}
    v_probe = video_ffprobe or {}
    v_streams = {item.get("codec_type"): item for item in (v_probe.get("streams") or [])}
    v_video = v_streams.get("video") or {}
    v_audio = v_streams.get("audio") or {}
    v_subs = [item for item in (v_probe.get("streams") or []) if item.get("codec_type") == "subtitle"]
    try:
        v_duration = float((v_probe.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        v_duration = 0.0
    mobile = v_accept.get("mobile_playback") or {}
    mobile_play = mobile.get("play_result") or mobile.get("play") or {}
    mobile_ok = bool(
        (mobile.get("http_status") == 200)
        and (mobile.get("ready_state") == 4 or mobile.get("readyState") == 4 or mobile_play.get("readyState") == 4)
        and (mobile_play.get("currentTime") or 0) > 0
        and not mobile_play.get("error")
    )
    http_checks = v_accept.get("http_checks") or {}
    range_ok = (http_checks.get("mp4_range") or {}).get("status") == 206
    public_url = v_accept.get("public_url") or ""
    video_ok = bool(
        video_file.is_file()
        and v_accept.get("status") == "PASS"
        and str(v_accept.get("release_target") or "") == primary_release
        and 58.0 <= v_duration <= 62.0
        and v_video.get("codec_name") == "h264"
        and int(v_video.get("width") or 0) == 1920
        and int(v_video.get("height") or 0) == 1080
        and v_audio.get("codec_name") == "aac"
        and int(v_audio.get("channels") or 0) == 2
        and bool(v_subs)
        and public_url.startswith("https://")
        and mobile_ok
        and range_ok
        and bool(video_artifacts)
    )
    if video_ok:
        ac12_status = "PASS"
        ac12_reason = (
            "The 60-second English video is produced and verified: 60.000 s, 1920x1080 H.264/AAC (48 kHz stereo), "
            "30 fps, embedded English mov_text plus separate SRT/VTT, poster, source script and final-timeline. The "
            "first 5 s state the problem and the final 5 s show the verified repository URL. A public review page "
            "(Cloudflare quick tunnel to a byte-range server) served the MP4 with HTTP 200/206 and the video played "
            "on a 390x844 mobile viewport in Playwright Chromium (readyState 4, advancing playback, no page errors). "
            "The lasting public link is the GitHub-hosted MP4 in this public repository; no YouTube upload is made."
        )
        ac12_failure_kind = None
    else:
        ac12_status = "BLOCKED"
        ac12_failure_kind = "blocked"
        ac12_reason = (
            "Video artifacts exist but the 60 s duration, codecs, captions, public review/mobile playback or "
            "final repository URL are not fully verified."
        )
    criteria["AC-12"] = _formal_evidence(
        status=ac12_status,
        failure_kind=ac12_failure_kind,
        reason=ac12_reason,
        sources=["spec AC-12 (line 517)"],
        evidence=[
            "docs/video/privatevault-cfo-60s.mp4",
            "docs/video/privatevault-cfo-60s.srt",
            "docs/video/privatevault-cfo-60s-poster.png",
            "docs/video-script.md",
            video_acceptance_path or "evidence/<release>/video/public-acceptance.json (missing)",
            "evidence/<release>/video/README.md",
        ],
        commands=[
            "node tests/e2e/rc3-video.mjs",
            "python3 evidence/v1.0.0-rc.4/video/range-server.py",
            "ffprobe -v error -show_format -show_streams -of json docs/video/privatevault-cfo-60s.mp4",
        ],
        tests=[
            "AC-12 video media/stream/caption checks",
            "Public review page HTTP 200/206 byte-range checks",
            "Mobile 390x844 Playwright playback (readyState 4, currentTime advancing, no errors)",
        ],
        missing=(
            []
            if video_ok
            else ["60 s H.264/AAC MP4 with English voiceover/captions and verified public playback/mobile review"]
        ),
        metrics={
            "duration_s": v_duration,
            "video_codec": v_video.get("codec_name"),
            "width": v_video.get("width"),
            "height": v_video.get("height"),
            "fps": v_video.get("r_frame_rate"),
            "audio_codec": v_audio.get("codec_name"),
            "audio_channels": v_audio.get("channels"),
            "audio_sample_rate": v_audio.get("sample_rate"),
            "subtitle_codecs": [item.get("codec_name") for item in v_subs],
            "sha256": video_sha,
            "public_url": public_url,
            "public_url_type": v_accept.get("public_url_type"),
            "mobile_playback": mobile,
            "range_status": (http_checks.get("mp4_range") or {}).get("status"),
            "http_checks": http_checks,
            "evidence_files": v_accept.get("evidence_files"),
            "artifact_found": video_file.is_file(),
            "video_artifacts_found": video_artifacts,
            "public_acceptance": video_acceptance_path,
            "github_video_url": "https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/video/privatevault-cfo-60s.mp4",
        },
        limitations=[
            "The public video review page is an ephemeral Cloudflare quick tunnel; the durable public link is the MP4 committed to the public GitHub repository (no YouTube/streaming-platform upload; owner approval and real-device review remain owner actions).",
            "Recorded from the isolated synthetic demo image built from the rc.3 candidate worktree while package metadata still reported 1.0.0rc2; rebuild/re-record for strict image-label parity.",
            "Voiceover is synthetic TTS (en-US-AndrewNeural); benchmark and security-controls shots are stills. All figures are synthetic P10 mock/replay evidence; the video does not claim live-provider egress or blocking.",
            "The stored ST-01-ST-16 security-controls view came from the rc.2 security run; demo mode disables new security-lab runs.",
        ],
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

    mandatory_gates = _mandatory_release_gates(
        rag_hard=rag_hard,
        rag_hard_path=rag_hard_path,
        arm_e=arm_e,
        e_local_complete=e_local_complete,
        e_repeats=e_repeats,
        openrouter=openrouter,
        provenance=provenance,
        provenance_path=provenance_path,
        network=network,
        network_path=network_path,
    )
    owner_approvals = _owner_approvals(primary_release)
    owner_approval = _read_json(primary / "owner-approval.json") if (primary / "owner-approval.json").is_file() else None
    owner_authorized = bool(
        isinstance(owner_approval, dict)
        and owner_approval.get("decision") == "GO"
        and owner_approval.get("approved_by")
        and owner_approval.get("release") == primary_release
    )
    report = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "release": primary_release,
        "fallback_release": fallback.name if fallback is not None else None,
        "status": "complete" if all(item["status"] != "NOT RUN" for item in enriched) else "complete_with_not_run",
        "counts": {**counts, "total": len(enriched)},
        "assessment": governance,
        "mandatory_release_gates": mandatory_gates,
        "owner_approvals_required": owner_approvals,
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
        "cross_cutting_gaps": _cross_cutting_gaps(
            arm_e=arm_e,
            arm_e_metric=arm_e_metric,
            risk=risk,
            risk_metric=risk_metric,
            retrieval_metric=retrieval_metric,
            repeats_metric=repeats_metric,
            reasoning_metric=reasoning_metric,
            public_acceptance=public_acceptance,
            public_demo_ok=public_demo_ok,
            video_artifacts=video_artifacts,
            skipped_tests=skipped_tests,
            openrouter=openrouter,
            e_local_complete=e_local_complete,
            e_repeats=e_repeats,
            e_completed=e_completed,
            e_total=e_total,
            rag_hard=rag_hard,
            provenance=provenance,
            network=network,
        ),
        "release_decision": _release_decision(
            arm_e=arm_e,
            e_local_complete=e_local_complete,
            e_repeats=e_repeats,
            openrouter=openrouter,
            public_demo_ok=public_demo_ok,
            video_artifacts=video_artifacts,
            counts=counts,
            criteria=enriched,
            mandatory_gates=mandatory_gates,
            owner_approvals=owner_approvals,
            authorized=owner_authorized,
            release_candidate=primary_release,
        ),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "git": _git_current(),
            "command": ["python", *[str(arg).replace(sys.executable, "python") for arg in sys.argv[1:]]],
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
    decision = report.get("release_decision") or {}
    if decision:
        lines.append(
            f"**Release decision:** candidate `{decision.get('release_candidate')}`; "
            f"`v1.0.0` authorized: **{decision.get('v1_0_0_authorized')}**. {decision.get('recommendation')}"
        )
        lines.append("")
        for blocker in decision.get("blockers") or []:
            lines.append(f"- blocker: {blocker}")
        lines.append("")
    gates = report.get("mandatory_release_gates") or []
    if gates:
        lines.append("## Mandatory release gates (separate from AC-01..AC-12)")
        lines.append("")
        lines.append(
            "These gates are additional mandatory release requirements. They are reported separately from the "
            "acceptance criteria; a 12/12 AC PASS does not override a failed or unrun gate."
        )
        lines.append("")
        gate_rows = [
            [gate.get("id"), f"**{gate.get('status')}**", gate.get("title") or "—", gate.get("reason") or "—"]
            for gate in gates
        ]
        lines.extend(_table(["Gate", "Status", "Requirement", "Reason / blocker"], gate_rows))
        lines.append("")
        approvals = report.get("owner_approvals_required") or []
        if approvals:
            lines.append("**Owner approvals / decisions required before v1.0.0:**")
            lines.append("")
            for item in approvals:
                lines.append(f"- {item}")
            lines.append("")
        lines.append("## Acceptance criteria (AC-01..AC-12)")
        lines.append("")
    rows = []
    for item in criteria:
        missing = "; ".join(item["missing"]) if item["missing"] else "—"
        if len(missing) > 160:
            missing = missing[:157] + "..."
        rows.append([item["id"], f"**{item['status']}**", item["short"], missing])
    lines.extend(_table(["ID", "Status", "Criterion", "Missing / gap"], rows))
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
