#!/usr/bin/env python3
"""Run release verification suites and write evidence bundles.

For every suite this script writes::

    evidence/<release>/<suite>/
        manifest.json      suite, command, timestamps, status, artifacts+sha256
        junit.xml          pytest JUnit (or a minimal equivalent for non-pytest suites)
        metrics.json       duration, exit code, test counts, environment
        logs/stdout.log    captured stdout
        logs/stderr.log    captured stderr
        checksums.sha256   sha256 of the suite artifacts (manifest, junit, metrics, logs)
    evidence/<release>/manifest.json + checksums.sha256 (aggregate summary)

Suites: lint, static, unit, integration, security, e2e, benchmark.
A suite whose tests/prerequisites are missing is recorded as SKIPPED.  With
``--strict`` a skipped suite is treated as a failure (release gate).

Examples::

    .venv/bin/python scripts/verify_release.py --release 1.0.0rc1 --suite all
    .venv/bin/python scripts/verify_release.py --suite unit --suite security

This is intentionally a skeleton: suite commands are simple and can be
extended as domain modules land.  It never edits source files and never writes
outside ``evidence/``.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_ROOT = REPO_ROOT / "evidence"
SUITE_ORDER = ("lint", "static", "unit", "integration", "security", "e2e", "benchmark")
PYTEST_SUITES = {"unit", "integration", "security", "benchmark"}
SUITE_DESCRIPTIONS = {
    "lint": "ruff check + python -m compileall",
    "static": "JSON schema/policy parse, secret scan, workflow and egress checks",
    "unit": "pytest tests/unit",
    "integration": "pytest tests/integration",
    "security": "pytest tests/security",
    "e2e": "Playwright E2E (tests/e2e, requires a running stack)",
    "benchmark": "scripts/run_benchmark.py (deterministic A-F benchmark report)",
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _tool(name: str) -> str:
    candidate = Path(sys.executable).parent / name
    if candidate.is_file():
        return str(candidate)
    found = shutil.which(name)
    return found or name


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sanitize_release(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._+-]", "_", value.strip())
    return cleaned or "dev"


@dataclass
class SuiteSpec:
    name: str
    command: list[str]
    prerequisites: list[Path] = field(default_factory=list)
    produce_junit: bool = False
    skip_reason: str | None = None


def _suite_specs(selected: list[str]) -> list[SuiteSpec]:
    specs: list[SuiteSpec] = []
    for name in SUITE_ORDER:
        if name not in selected:
            continue
        if name == "lint":
            specs.append(
                SuiteSpec(
                    name,
                    [[_tool("ruff"), "check", "."], [sys.executable, "-m", "compileall", "-q", "pvcfo", "services", "scripts", "tests"]],
                )
            )
        elif name == "static":
            specs.append(SuiteSpec(name, [[sys.executable, "scripts/dev_static_checks.py"]]))
        elif name in {"unit", "integration", "security"}:
            test_dir = REPO_ROOT / "tests" / name
            specs.append(
                SuiteSpec(
                    name,
                    [[sys.executable, "-m", "pytest", str(test_dir), "-q"]],
                    prerequisites=[test_dir],
                    produce_junit=True,
                    skip_reason=None if any(test_dir.glob("test_*.py")) else f"no pytest tests in tests/{name}",
                )
            )
        elif name == "benchmark":
            specs.append(
                SuiteSpec(
                    name,
                    [[sys.executable, "scripts/run_benchmark.py"]],
                    prerequisites=[REPO_ROOT / "scripts" / "run_benchmark.py"],
                )
            )
        elif name == "e2e":
            specs.append(
                SuiteSpec(
                    name,
                    [["npm", "--prefix", "tests/e2e", "test"]],
                    prerequisites=[REPO_ROOT / "tests" / "e2e" / "specs"],
                    skip_reason=None if (REPO_ROOT / "tests" / "e2e" / "specs").is_dir() else "tests/e2e/specs is missing",
                )
            )
    return specs


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _minimal_junit(name: str, status: str, duration: float, output: str) -> str:
    failures = 1 if status == "failed" else 0
    skipped = 1 if status == "skipped" else 0
    failure_xml = ""
    if status == "failed":
        safe = output[-4000:].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        failure_xml = f'<failure message="suite failed">{safe}</failure>'
    elif status == "skipped":
        failure_xml = "<skipped/>"
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<testsuites><testsuite name="{name}" tests="1" failures="{failures}" errors="0" '
        f'skipped="{skipped}" time="{duration:.3f}">'
        f'<testcase classname="verify_release" name="{name}">{failure_xml}</testcase>'
        "</testsuite></testsuites>\n"
    )


def _suite_counts(junit_path: Path) -> dict[str, int]:
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    if not junit_path.is_file():
        return counts
    try:
        root = ET.parse(junit_path).getroot()
    except ET.ParseError:
        return counts
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    for suite in suites:
        for key in counts:
            with contextlib.suppress(ValueError):
                counts[key] += int(float(suite.attrib.get(key, "0")))
    return counts


def _git_info() -> dict[str, object]:
    def git(*args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False
            )
        except OSError:
            return None
        return proc.stdout.strip() if proc.returncode == 0 else None

    commit = git("rev-parse", "HEAD")
    status = git("status", "--porcelain")
    return {"commit": commit, "dirty": bool(status) if status is not None else None}


def _run_and_record(suite: SuiteSpec, release_dir: Path) -> dict:
    suite_dir = release_dir / suite.name
    logs_dir = suite_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    started_at = _now()
    start = time.monotonic()

    status = "passed"
    exit_code: int | None = 0
    combined_parts: list[str] = []
    junit_path = suite_dir / "junit.xml"
    skipped_reason = suite.skip_reason
    if skipped_reason is None and any(not p.exists() for p in suite.prerequisites):
        skipped_reason = "missing prerequisite: " + ", ".join(
            str(p.relative_to(REPO_ROOT)) for p in suite.prerequisites if not p.exists()
        )

    if skipped_reason:
        status = "skipped"
        _write_text(logs_dir / "stdout.log", "")
        _write_text(logs_dir / "stderr.log", f"SKIPPED: {skipped_reason}\n")
        combined_parts.append(f"SKIPPED: {skipped_reason}")
    else:
        commands = suite.command if isinstance(suite.command[0], list) else [suite.command]
        for command in commands:  # type: ignore[union-attr]
            junit_args: list[str] = []
            if suite.produce_junit:
                junit_args = [f"--junitxml={junit_path}"]
            full_command = [*command, *junit_args]
            combined_parts.append("$ " + " ".join(full_command))
            try:
                completed = subprocess.run(
                    full_command,
                    cwd=REPO_ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                stdout, stderr, code = completed.stdout, completed.stderr, completed.returncode
            except OSError as exc:
                stdout, stderr, code = "", f"{type(exc).__name__}: {exc}", 127
            _append_log(logs_dir / "stdout.log", stdout)
            _append_log(logs_dir / "stderr.log", stderr)
            combined_parts.append(stdout)
            combined_parts.append(stderr)
            if code != 0:
                # pytest exit code 5 means "no tests collected": record as skipped.
                if suite.produce_junit and code == 5:
                    skipped_reason = "no tests collected"
                else:
                    status = "failed"
                    exit_code = code
                    break
        if status == "passed" and skipped_reason is not None:
            status = "skipped"
        elif status == "passed":
            exit_code = 0

    duration = time.monotonic() - start
    combined_output = "\n".join(part for part in combined_parts if part)
    if not suite.produce_junit or not junit_path.is_file():
        _write_text(junit_path, _minimal_junit(suite.name, status, duration, combined_output))
    counts = _suite_counts(junit_path)
    if status == "skipped":
        exit_code = None
    metrics = {
        "suite": suite.name,
        "description": SUITE_DESCRIPTIONS.get(suite.name, ""),
        "status": status,
        "exit_code": exit_code,
        "duration_seconds": round(duration, 3),
        "tests": counts,
        "skip_reason": skipped_reason,
        "command": suite.command,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
    }
    _write_text(suite_dir / "metrics.json", json.dumps(metrics, indent=2, sort_keys=True) + "\n")

    artifacts = ["junit.xml", "metrics.json", "logs/stdout.log", "logs/stderr.log"]
    manifest = {
        "release": release_dir.name,
        "suite": suite.name,
        "status": status,
        "started_at": started_at,
        "finished_at": _now(),
        "duration_seconds": round(duration, 3),
        "exit_code": exit_code,
        "skip_reason": skipped_reason,
        "command": suite.command,
        "artifacts": [
            {"path": rel, "sha256": _sha256_file(suite_dir / rel), "bytes": (suite_dir / rel).stat().st_size}
            for rel in artifacts
            if (suite_dir / rel).is_file()
        ],
    }
    _write_text(suite_dir / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    checksum_targets = [*artifacts, "manifest.json"]
    checksum_lines = [
        f"{_sha256_file(suite_dir / rel)}  {rel}"
        for rel in checksum_targets
        if (suite_dir / rel).is_file()
    ]
    _write_text(suite_dir / "checksums.sha256", "\n".join(checksum_lines) + "\n")
    return manifest


def _append_log(path: Path, text: str) -> None:
    if not text:
        if not path.exists():
            _write_text(path, "")
        return
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)
        if not text.endswith("\n"):
            handle.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", default="dev", help="release identifier (directory under evidence/)")
    parser.add_argument(
        "--suite",
        action="append",
        choices=[*SUITE_ORDER, "all"],
        help="suite to run (repeatable); default all",
    )
    parser.add_argument("--strict", action="store_true", help="treat skipped suites as failures")
    args = parser.parse_args(argv)

    selected = args.suite or ["all"]
    if "all" in selected:
        names = list(SUITE_ORDER)
    else:
        names = [name for name in SUITE_ORDER if name in selected]
    if not names:
        print("error: no suites selected", file=sys.stderr)
        return 2

    release = _sanitize_release(args.release)
    release_dir = EVIDENCE_ROOT / release
    release_dir.mkdir(parents=True, exist_ok=True)
    started_at = _now()
    results: list[dict] = []
    for spec in _suite_specs(names):
        print(f"== suite {spec.name} ==", flush=True)
        manifest = _run_and_record(spec, release_dir)
        results.append(manifest)
        print(f"{spec.name}: {manifest['status']} ({manifest['duration_seconds']}s)", flush=True)

    failures = [r for r in results if r["status"] == "failed"]
    skipped = [r for r in results if r["status"] == "skipped"]
    summary = {
        "release": release,
        "started_at": started_at,
        "finished_at": _now(),
        "strict": args.strict,
        "git": _git_info(),
        "suites": [
            {key: r.get(key) for key in ("suite", "status", "duration_seconds", "exit_code", "skip_reason")}
            for r in results
        ],
        "failed": len(failures),
        "skipped": len(skipped),
        "passed": len([r for r in results if r["status"] == "passed"]),
        "status": "failed" if failures or (args.strict and skipped) else "passed",
    }
    _write_text(release_dir / "manifest.json", json.dumps(summary, indent=2, sort_keys=True) + "\n")
    _write_text(
        release_dir / "checksums.sha256",
        "".join(
            f"{_sha256_file(path)}  {path.relative_to(release_dir)}\n"
            for path in sorted(release_dir.rglob("*"))
            if path.is_file() and path.name not in {"checksums.sha256"}
        ),
    )
    print(
        f"release {release}: {summary['passed']} passed, {summary['failed']} failed, "
        f"{summary['skipped']} skipped -> evidence/{release}/"
    )
    if failures:
        print("failed suites: " + ", ".join(r["suite"] for r in failures), file=sys.stderr)
        return 1
    if args.strict and skipped:
        print("skipped suites (strict): " + ", ".join(r["suite"] for r in skipped), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
