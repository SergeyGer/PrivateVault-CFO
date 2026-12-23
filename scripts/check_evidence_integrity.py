#!/usr/bin/env python3
"""Reconcile release evidence manifests, checksums and fixture versions.

The check is read-only.  It compares:

* per-suite ``manifest.json`` entries with their artifacts, checksums, JUnit
  counts and metrics;
* the aggregate ``manifest.json`` with the per-suite manifests (status, exit
  code, timing, suite counts and timestamps);
* aggregate and per-suite checksum lists with the files on disk;
* provenance metadata (git commit, configuration, deployment/image digests)
  against the NFR-03 evidence requirements;
* the frozen corpus manifest, every listed fixture file hash and the benchmark
  report's recorded corpus manifest hash.

Output is JSON-serialisable and deliberately never includes secrets or fixture
document content.

Usage::

    .venv/bin/python scripts/check_evidence_integrity.py --release v1.0.0-rc.1
    .venv/bin/python scripts/check_evidence_integrity.py --release v1.0.0-rc.2 --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_ROOT = ROOT / "evidence"
CORPUS_ROOT = ROOT / "datasets" / "synthetic" / "corpus_v1"
BENCHMARK_LATEST = ROOT / "benchmarks" / "results" / "latest.json"
SUITE_ORDER = ("lint", "static", "unit", "integration", "security", "e2e", "benchmark")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.is_file():
        return None, "file does not exist"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if not isinstance(payload, dict):
        return None, "JSON root is not an object"
    return payload, None


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _check(checks: list[dict[str, Any]], check_id: str, status: str, detail: str) -> None:
    checks.append({"id": check_id, "status": status, "detail": detail})


def _verify_checksum_file(
    checksum_path: Path, root: Path
) -> dict[str, Any]:
    listed: dict[str, str] = {}
    parse_errors: list[str] = []
    if not checksum_path.is_file():
        return {
            "exists": False,
            "lines": 0,
            "verified": 0,
            "mismatches": [],
            "missing": [],
            "unlisted_files": [],
            "parse_errors": [],
        }
    for line_number, line in enumerate(checksum_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        if "  " not in line:
            parse_errors.append(f"line {line_number}: malformed")
            continue
        digest, relative = line.split("  ", 1)
        listed[relative] = digest.strip()
    mismatches: list[str] = []
    missing: list[str] = []
    for relative, expected in listed.items():
        target = root / relative
        if not target.is_file():
            missing.append(relative)
            continue
        actual = _sha256(target)
        if actual != expected:
            mismatches.append(relative)
    all_files = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path.name != "checksums.sha256"
    }
    unlisted = sorted(all_files - set(listed))
    return {
        "exists": True,
        "lines": len(listed),
        "verified": len(listed) - len(missing) - len(mismatches),
        "mismatches": sorted(mismatches),
        "missing": sorted(missing),
        "unlisted_files": unlisted,
        "parse_errors": parse_errors,
    }


def _artifact_checks(suite_dir: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    mismatches: list[dict[str, str]] = []
    artifacts = manifest.get("artifacts") or []
    for artifact in artifacts:
        relative = str(artifact.get("path", ""))
        target = suite_dir / relative
        if not target.is_file():
            mismatches.append({"path": relative, "reason": "missing"})
            continue
        if artifact.get("sha256") and _sha256(target) != artifact.get("sha256"):
            mismatches.append({"path": relative, "reason": "sha256_mismatch"})
            continue
        if artifact.get("bytes") is not None and target.stat().st_size != int(artifact["bytes"]):
            mismatches.append({"path": relative, "reason": "bytes_mismatch"})
    return {"declared": len(artifacts), "mismatches": mismatches}


def _junit_counts(path: Path) -> dict[str, int]:
    import xml.etree.ElementTree as ET

    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    if not path.is_file():
        return counts
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return counts
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    for suite in suites:
        for key in counts:
            try:
                counts[key] += int(float(suite.attrib.get(key, "0")))
            except ValueError:
                pass
    return counts


def _junit_skipped(path: Path) -> list[dict[str, str]]:
    import xml.etree.ElementTree as ET

    skipped: list[dict[str, str]] = []
    if not path.is_file():
        return skipped
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return skipped
    for case in root.iter("testcase"):
        skip = case.find("skipped")
        if skip is None:
            continue
        skipped.append(
            {
                "classname": case.attrib.get("classname", ""),
                "name": case.attrib.get("name", ""),
                "message": (skip.attrib.get("message") or (skip.text or "")).strip()[:240],
            }
        )
    return skipped


def check_fixture(
    corpus_root: Path,
    benchmark_report: dict[str, Any] | None,
) -> dict[str, Any]:
    """Verify every fixture file hash and compare against benchmark metadata."""

    manifest_path = corpus_root / "manifest.json"
    manifest, error = _read_json(manifest_path)
    result: dict[str, Any] = {
        "path": str(manifest_path.relative_to(ROOT)) if manifest_path.is_relative_to(ROOT) else str(manifest_path),
        "manifest_sha256": _sha256(manifest_path) if manifest_path.is_file() else None,
        "exists": manifest is not None,
        "error": error,
        "counts": None,
        "corpus_version": None,
        "canonical_manifest_sha256": None,
        "files_listed": 0,
        "files_verified": 0,
        "files_missing": [],
        "files_mismatched": [],
        "benchmark": {},
    }
    if manifest is None:
        return result
    result["counts"] = manifest.get("counts")
    result["corpus_version"] = manifest.get("corpus_version")
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    result["canonical_manifest_sha256"] = hashlib.sha256(canonical).hexdigest()
    missing: list[str] = []
    mismatched: list[str] = []
    verified = 0
    for item in manifest.get("files") or []:
        relative = str(item.get("path", ""))
        target = corpus_root / relative
        if not target.is_file():
            missing.append(relative)
            continue
        if _sha256(target) != item.get("sha256"):
            mismatched.append(relative)
            continue
        if item.get("bytes") is not None and target.stat().st_size != int(item["bytes"]):
            mismatched.append(relative)
            continue
        verified += 1
    result["files_listed"] = len(manifest.get("files") or [])
    result["files_verified"] = verified
    result["files_missing"] = sorted(missing)[:50]
    result["files_mismatched"] = sorted(mismatched)[:50]
    result["files_missing_count"] = len(missing)
    result["files_mismatched_count"] = len(mismatched)
    if benchmark_report:
        result["benchmark"] = {
            "release": benchmark_report.get("release"),
            "generated_at": benchmark_report.get("generated_at"),
            "label": benchmark_report.get("label"),
            "live_status": benchmark_report.get("live_status"),
            "corpus_version": benchmark_report.get("corpus_version"),
            "corpus_manifest_sha256": benchmark_report.get("corpus_manifest_sha256"),
            "corpus_manifest_matches": benchmark_report.get("corpus_manifest_sha256")
            == result["manifest_sha256"],
            "canonical_manifest_sha256": benchmark_report.get("corpus_manifest_canonical_sha256"),
            "canonical_manifest_matches": benchmark_report.get("corpus_manifest_canonical_sha256")
            == result["canonical_manifest_sha256"],
        }
    return result


def check_release(
    release_dir: Path,
    *,
    repo_root: Path = ROOT,
    fixture: dict[str, Any] | None = None,
    benchmark_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a detailed integrity report for one release directory."""

    checks: list[dict[str, Any]] = []
    release = release_dir.name
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "release": release,
        "path": str(release_dir.relative_to(repo_root)) if release_dir.is_relative_to(repo_root) else str(release_dir),
        "status": "fail",
        "consistent": False,
        "provenance_complete": False,
        "checks": checks,
        "summary": {},
        "suites": {},
    }
    if not release_dir.is_dir():
        _check(checks, "release_directory", "fail", "release directory does not exist")
        return report
    _check(checks, "release_directory", "pass", "release directory exists")

    aggregate, aggregate_error = _read_json(release_dir / "manifest.json")
    if aggregate is None:
        _check(checks, "aggregate_manifest", "fail", aggregate_error or "aggregate manifest is missing")
    else:
        _check(checks, "aggregate_manifest", "pass", "aggregate manifest parsed")

    suite_results: dict[str, Any] = {}
    present_suites: list[str] = []
    skipped_tests: list[dict[str, str]] = []
    tests_total = 0
    for suite in SUITE_ORDER:
        suite_dir = release_dir / suite
        manifest_path = suite_dir / "manifest.json"
        manifest, manifest_error = _read_json(manifest_path)
        suite_result: dict[str, Any] = {
            "directory": suite_dir.is_dir(),
            "manifest": manifest is not None,
            "error": manifest_error,
            "status": None,
            "started_at": None,
            "finished_at": None,
            "exit_code": None,
            "duration_seconds": None,
            "skip_reason": None,
            "tests": None,
            "junit": None,
            "checksums": None,
            "unchecksummed_files": [],
            "skipped_tests": [],
        }
        if not suite_dir.is_dir():
            _check(checks, f"suite:{suite}:directory", "fail", "suite directory is missing")
        else:
            _check(checks, f"suite:{suite}:directory", "pass", "suite directory exists")
        if manifest is None:
            _check(checks, f"suite:{suite}:manifest", "fail", manifest_error or "suite manifest missing")
            suite_results[suite] = suite_result
            continue
        present_suites.append(suite)
        status = manifest.get("status")
        suite_result.update(
            {
                "status": status,
                "started_at": manifest.get("started_at"),
                "finished_at": manifest.get("finished_at"),
                "exit_code": manifest.get("exit_code"),
                "duration_seconds": manifest.get("duration_seconds"),
                "skip_reason": manifest.get("skip_reason"),
            }
        )
        if manifest.get("suite") != suite:
            _check(
                checks,
                f"suite:{suite}:name",
                "fail",
                f"manifest suite field is {manifest.get('suite')!r}",
            )
        else:
            _check(checks, f"suite:{suite}:name", "pass", "suite name matches directory")
        if manifest.get("release") != release:
            _check(
                checks,
                f"suite:{suite}:release",
                "fail",
                f"manifest release field is {manifest.get('release')!r}",
            )
        else:
            _check(checks, f"suite:{suite}:release", "pass", "release name matches directory")
        started = _parse_time(manifest.get("started_at"))
        finished = _parse_time(manifest.get("finished_at"))
        if started and finished and started <= finished:
            _check(checks, f"suite:{suite}:timestamps", "pass", "started_at <= finished_at")
        else:
            _check(checks, f"suite:{suite}:timestamps", "fail", "missing or inverted timestamps")

        artifacts = _artifact_checks(suite_dir, manifest)
        suite_result["artifacts"] = artifacts
        if artifacts["mismatches"]:
            _check(
                checks,
                f"suite:{suite}:artifacts",
                "fail",
                f"{len(artifacts['mismatches'])} artifact mismatch(es): {artifacts['mismatches'][:5]}",
            )
        else:
            _check(
                checks,
                f"suite:{suite}:artifacts",
                "pass",
                f"{artifacts['declared']} declared artifact(s) match bytes and sha256",
            )

        metrics, metrics_error = _read_json(suite_dir / "metrics.json")
        if metrics is None:
            _check(checks, f"suite:{suite}:metrics", "fail", metrics_error or "metrics.json missing")
        else:
            suite_result["tests"] = metrics.get("tests")
            if metrics.get("command") != manifest.get("command"):
                _check(
                    checks,
                    f"suite:{suite}:command",
                    "fail",
                    "manifest and metrics commands differ",
                )
            else:
                _check(checks, f"suite:{suite}:command", "pass", "manifest and metrics commands agree")
            if metrics.get("status") != status:
                _check(
                    checks,
                    f"suite:{suite}:status",
                    "fail",
                    f"metrics status {metrics.get('status')!r} != manifest status {status!r}",
                )
            else:
                _check(checks, f"suite:{suite}:status", "pass", f"status {status!r} agrees")
            metrics_tests = metrics.get("tests") or {}
            tests_total += int(metrics_tests.get("tests") or 0)
            if int(metrics_tests.get("skipped") or 0) > 0:
                _check(
                    checks,
                    f"suite:{suite}:skipped_tests",
                    "warn",
                    f"{metrics_tests.get('skipped')} skipped test(s) recorded",
                )

        junit_path = suite_dir / "junit.xml"
        junit = _junit_counts(junit_path)
        suite_result["junit"] = junit
        if junit["tests"] == 0:
            _check(checks, f"suite:{suite}:junit", "fail", "JUnit report missing or has zero tests")
        else:
            _check(checks, f"suite:{suite}:junit", "pass", f"JUnit parses ({junit['tests']} tests)")
        skip_entries = _junit_skipped(junit_path)
        suite_result["skipped_tests"] = skip_entries
        skipped_tests.extend({"suite": suite, **entry} for entry in skip_entries)
        if metrics is not None:
            metrics_tests = metrics.get("tests") or {}
            for key in ("tests", "failures", "errors", "skipped"):
                if int(metrics_tests.get(key) or 0) != int(junit.get(key) or 0):
                    _check(
                        checks,
                        f"suite:{suite}:junit_counts",
                        "fail",
                        f"{key}: metrics={metrics_tests.get(key)} junit={junit.get(key)}",
                    )
                    break
            else:
                _check(checks, f"suite:{suite}:junit_counts", "pass", "metrics and JUnit counts agree")

        checksums = _verify_checksum_file(suite_dir / "checksums.sha256", suite_dir)
        suite_result["checksums"] = checksums
        suite_result["unchecksummed_files"] = checksums["unlisted_files"]
        if not checksums["exists"]:
            _check(checks, f"suite:{suite}:checksums", "fail", "suite checksums.sha256 is missing")
        elif checksums["mismatches"] or checksums["missing"] or checksums["parse_errors"]:
            _check(
                checks,
                f"suite:{suite}:checksums",
                "fail",
                "checksum problems: "
                + json.dumps(
                    {
                        "mismatches": checksums["mismatches"][:10],
                        "missing": checksums["missing"][:10],
                        "parse_errors": checksums["parse_errors"][:5],
                    }
                ),
            )
        else:
            _check(
                checks,
                f"suite:{suite}:checksums",
                "pass",
                f"{checksums['verified']} checksum(s) verified",
            )
        if checksums["unlisted_files"]:
            _check(
                checks,
                f"suite:{suite}:checksum_coverage",
                "warn",
                f"{len(checksums['unlisted_files'])} file(s) not listed in suite checksums: "
                + ", ".join(checksums["unlisted_files"][:10]),
            )
        suite_results[suite] = suite_result

    report["suites"] = suite_results
    missing_suites = [suite for suite in SUITE_ORDER if suite not in present_suites]
    if missing_suites:
        _check(checks, "suite_set", "fail", "missing suite manifests: " + ", ".join(missing_suites))
    else:
        _check(checks, "suite_set", "pass", "all expected suite manifests are present")

    if aggregate is not None:
        if aggregate.get("release") != release:
            _check(
                checks,
                "aggregate_release",
                "fail",
                f"aggregate release field is {aggregate.get('release')!r}",
            )
        else:
            _check(checks, "aggregate_release", "pass", "aggregate release matches directory")
        aggregate_suites = {
            str(entry.get("suite")): entry
            for entry in aggregate.get("suites") or []
            if isinstance(entry, dict)
        }
        if set(aggregate_suites) != set(present_suites):
            _check(
                checks,
                "aggregate_suite_set",
                "fail",
                f"aggregate suites {sorted(aggregate_suites)} != present suites {sorted(present_suites)}",
            )
        else:
            _check(checks, "aggregate_suite_set", "pass", "aggregate lists exactly the present suites")
        for suite in sorted(set(aggregate_suites) & set(suite_results)):
            aggregate_entry = aggregate_suites[suite]
            manifest_entry = suite_results[suite]
            differences = []
            for key in ("status", "exit_code", "skip_reason", "duration_seconds"):
                if aggregate_entry.get(key) != manifest_entry.get(key):
                    differences.append(key)
            if differences:
                _check(
                    checks,
                    f"aggregate_suite:{suite}",
                    "fail",
                    "aggregate differs from suite manifest in: " + ", ".join(differences),
                )
            else:
                _check(
                    checks,
                    f"aggregate_suite:{suite}",
                    "pass",
                    "aggregate suite status/exit/skip matches manifest",
                )
        computed = {
            "passed": sum(1 for item in suite_results.values() if item.get("status") == "passed"),
            "failed": sum(1 for item in suite_results.values() if item.get("status") == "failed"),
            "skipped": sum(1 for item in suite_results.values() if item.get("status") == "skipped"),
        }
        recorded = {key: aggregate.get(key) for key in ("passed", "failed", "skipped")}
        if recorded != computed:
            _check(
                checks,
                "aggregate_counts",
                "fail",
                f"aggregate counts {recorded} != recomputed {computed}",
            )
        else:
            _check(checks, "aggregate_counts", "pass", f"aggregate counts agree ({computed})")
        expected_status = (
            "passed" if computed["failed"] == 0 and computed["skipped"] == 0 else "failed"
        )
        if aggregate.get("status") != expected_status:
            _check(
                checks,
                "aggregate_status",
                "fail",
                f"aggregate status {aggregate.get('status')!r} != expected {expected_status!r}",
            )
        else:
            _check(checks, "aggregate_status", "pass", f"aggregate status {expected_status!r} is coherent")
        started_values = [
            value
            for value in (_parse_time(item.get("started_at")) for item in suite_results.values())
            if value is not None
        ]
        finished_values = [
            value
            for value in (_parse_time(item.get("finished_at")) for item in suite_results.values())
            if value is not None
        ]
        aggregate_started = _parse_time(aggregate.get("started_at"))
        aggregate_finished = _parse_time(aggregate.get("finished_at"))
        if (
            started_values
            and finished_values
            and aggregate_started == min(started_values)
            and aggregate_finished == max(finished_values)
        ):
            _check(
                checks,
                "aggregate_timestamps",
                "pass",
                "aggregate start/finish equal min/max suite timestamps",
            )
        else:
            _check(
                checks,
                "aggregate_timestamps",
                "fail",
                f"aggregate {aggregate.get('started_at')}..{aggregate.get('finished_at')} "
                f"!= suite bounds {min(started_values) if started_values else None}.."
                f"{max(finished_values) if finished_values else None}",
            )
        checksums = _verify_checksum_file(release_dir / "checksums.sha256", release_dir)
        report["aggregate_checksums"] = checksums
        if not checksums["exists"]:
            _check(checks, "aggregate_checksums", "fail", "aggregate checksums.sha256 is missing")
        elif checksums["mismatches"] or checksums["missing"] or checksums["parse_errors"]:
            _check(
                checks,
                "aggregate_checksums",
                "fail",
                "aggregate checksum problems: "
                + json.dumps(
                    {
                        "mismatches": checksums["mismatches"][:10],
                        "missing": checksums["missing"][:10],
                        "parse_errors": checksums["parse_errors"][:5],
                    }
                ),
            )
        else:
            _check(
                checks,
                "aggregate_checksums",
                "pass",
                f"{checksums['verified']} aggregate checksum(s) verified",
            )
        if checksums["unlisted_files"]:
            _check(
                checks,
                "aggregate_checksum_coverage",
                "warn",
                f"{len(checksums['unlisted_files'])} file(s) not listed in aggregate checksums: "
                + ", ".join(checksums["unlisted_files"][:10]),
            )
        recorded_git = aggregate.get("git") if isinstance(aggregate.get("git"), dict) else {}
        if not recorded_git:
            _check(
                checks,
                "aggregate_git",
                "warn",
                "aggregate manifest records no git commit (assemble_evidence found none in suite manifests)",
            )
        else:
            _check(checks, "aggregate_git", "pass", f"aggregate records git {recorded_git}")

    fixture_payload = fixture or check_fixture(CORPUS_ROOT, benchmark_report)
    report["fixture"] = fixture_payload
    if not fixture_payload.get("exists"):
        _check(checks, "fixture_manifest", "fail", fixture_payload.get("error") or "corpus manifest missing")
    elif fixture_payload.get("files_missing_count") or fixture_payload.get("files_mismatched_count"):
        _check(
            checks,
            "fixture_files",
            "fail",
            f"{fixture_payload.get('files_missing_count')} missing, "
            f"{fixture_payload.get('files_mismatched_count')} mismatched fixture file(s)",
        )
    else:
        _check(
            checks,
            "fixture_files",
            "pass",
            f"{fixture_payload.get('files_verified')}/{fixture_payload.get('files_listed')} fixture files match manifest",
        )
    benchmark = fixture_payload.get("benchmark") or {}
    if benchmark:
        if benchmark.get("corpus_manifest_matches") and benchmark.get("canonical_manifest_matches"):
            _check(
                checks,
                "fixture_benchmark_hash",
                "pass",
                f"benchmark report ({benchmark.get('release')}) records matching corpus manifest hashes",
            )
        else:
            _check(
                checks,
                "fixture_benchmark_hash",
                "fail",
                "benchmark report corpus manifest hash does not match the current frozen corpus",
            )

    current_git = _current_git(repo_root)
    report["current_git"] = current_git
    recorded_commits: set[str] = set()
    if isinstance(aggregate, dict) and isinstance(aggregate.get("git"), dict):
        commit = aggregate["git"].get("commit")
        if commit:
            recorded_commits.add(str(commit))
    for suite, _suite_result in suite_results.items():
        manifest, _ = _read_json(release_dir / suite / "manifest.json")
        if manifest and isinstance(manifest.get("git"), dict) and manifest["git"].get("commit"):
            recorded_commits.add(str(manifest["git"]["commit"]))
    benchmark_git = ((benchmark_report or {}).get("environment") or {}).get("git") or {}
    if isinstance(benchmark_git, dict) and benchmark_git.get("commit"):
        recorded_commits.add(str(benchmark_git["commit"]))
    report["recorded_commits"] = sorted(recorded_commits)
    if not recorded_commits:
        _check(
            checks,
            "git_provenance",
            "warn",
            "no git commit is recorded in the release manifests; "
            f"current HEAD is {current_git.get('commit')} (dirty={current_git.get('dirty')})",
        )
    elif current_git.get("commit") in recorded_commits:
        _check(
            checks,
            "git_provenance",
            "pass",
            f"current HEAD {current_git.get('commit')} is recorded in evidence",
        )
    else:
        _check(
            checks,
            "git_provenance",
            "warn",
            f"current HEAD {current_git.get('commit')} is not among recorded commits {sorted(recorded_commits)}",
        )
    config = ((benchmark_report or {}).get("environment") or {}).get("config")
    if config:
        _check(
            checks,
            "config_metadata",
            "warn",
            "release manifests do not record configuration; benchmark report records: "
            + json.dumps(config, sort_keys=True),
        )
    else:
        _check(
            checks,
            "config_metadata",
            "warn",
            "no configuration metadata is recorded for this release (NFR-03)",
        )
    deployment_fields = []
    if aggregate:
        for key in ("deployment", "image_digests", "container_digests", "host_hardware"):
            if key in aggregate:
                deployment_fields.append(key)
    if not deployment_fields:
        _check(
            checks,
            "deployment_metadata",
            "warn",
            "no deployment/image digests or host hardware metadata are recorded (NFR-03)",
        )
    else:
        _check(checks, "deployment_metadata", "pass", "deployment metadata present: " + ",".join(deployment_fields))

    report["summary"] = {
        "suite_manifests": len(present_suites),
        "suites_present": present_suites,
        "suites_missing": missing_suites,
        "suites_passed": sum(1 for item in suite_results.values() if item.get("status") == "passed"),
        "suites_failed": sum(1 for item in suite_results.values() if item.get("status") == "failed"),
        "suites_skipped": sum(1 for item in suite_results.values() if item.get("status") == "skipped"),
        "tests_total": tests_total,
        "tests_skipped": len(skipped_tests),
        "skipped_tests": skipped_tests,
        "aggregate_manifest": aggregate is not None,
        "aggregate_checksums": bool(report.get("aggregate_checksums", {}).get("exists")),
        "aggregate_checksums_verified": report.get("aggregate_checksums", {}).get("verified"),
        "fixture_version": fixture_payload.get("corpus_version"),
        "fixture_manifest_sha256": fixture_payload.get("manifest_sha256"),
        "fixture_files_verified": fixture_payload.get("files_verified"),
        "fixture_files_listed": fixture_payload.get("files_listed"),
        "git": current_git,
        "recorded_commits": sorted(recorded_commits),
    }
    failures = [item for item in checks if item["status"] == "fail"]
    warnings = [item for item in checks if item["status"] == "warn"]
    report["consistent"] = not failures
    report["provenance_complete"] = not any(
        item["id"] in {"git_provenance", "config_metadata", "deployment_metadata"}
        and item["status"] != "pass"
        for item in checks
    )
    report["status"] = "fail" if failures else ("warn" if warnings else "pass")
    report["summary"]["failures"] = len(failures)
    report["summary"]["warnings"] = len(warnings)
    report["summary"]["checks_total"] = len(checks)
    report["summary"]["checks_passed"] = sum(1 for item in checks if item["status"] == "pass")
    return report


def _current_git(repo_root: Path) -> dict[str, Any]:
    import subprocess

    def git(*args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args], cwd=repo_root, capture_output=True, text=True, check=False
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


def _load_benchmark_report() -> dict[str, Any] | None:
    payload, _ = _read_json(BENCHMARK_LATEST)
    return payload


def _format_release_summary(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        f"{report['release']}: {report['status']} (consistent={report['consistent']}, "
        f"provenance_complete={report['provenance_complete']})",
        f"  suites={summary['suite_manifests']}/7 missing={summary['suites_missing']} "
        f"passed={summary['suites_passed']} failed={summary['suites_failed']} skipped={summary['suites_skipped']}",
        f"  tests={summary['tests_total']} skipped_tests={summary['tests_skipped']}",
        f"  aggregate_manifest={summary['aggregate_manifest']} "
        f"aggregate_checksums_verified={summary['aggregate_checksums_verified']}",
        f"  fixture={summary['fixture_version']} files={summary['fixture_files_verified']}/"
        f"{summary['fixture_files_listed']} manifest_sha256={summary['fixture_manifest_sha256']}",
        f"  git_current={summary['git'].get('commit')} dirty={summary['git'].get('dirty')} "
        f"recorded_commits={summary['recorded_commits']}",
    ]
    for check in report["checks"]:
        if check["status"] != "pass":
            lines.append(f"  [{check['status']}] {check['id']}: {check['detail']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--release",
        action="append",
        default=[],
        help="release directory under evidence/ (repeatable); default: latest release directory",
    )
    parser.add_argument("--all", action="store_true", help="check every v* release directory")
    parser.add_argument("--json", action="store_true", help="print the full JSON report")
    parser.add_argument("--json-out", default=None, help="write the JSON report to this path")
    args = parser.parse_args(argv)

    if args.all:
        releases = sorted(path for path in EVIDENCE_ROOT.glob("v*") if path.is_dir())
    elif args.release:
        releases = [EVIDENCE_ROOT / name for name in args.release]
    else:
        candidates = sorted(path for path in EVIDENCE_ROOT.glob("v*") if path.is_dir())
        releases = candidates[-1:] if candidates else []
    if not releases:
        print("no release evidence directories found", file=sys.stderr)
        return 2
    fixture = check_fixture(CORPUS_ROOT, _load_benchmark_report())
    reports = [check_release(path, fixture=fixture, benchmark_report=_load_benchmark_report()) for path in releases]
    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps({"generated_at": _now(), "releases": reports}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    if args.json:
        print(json.dumps({"generated_at": _now(), "releases": reports}, indent=2, sort_keys=True))
    else:
        for report in reports:
            print(_format_release_summary(report))
    return 1 if any(report["status"] == "fail" for report in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
