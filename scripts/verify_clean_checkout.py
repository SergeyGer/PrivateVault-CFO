#!/usr/bin/env python3
"""Run the deterministic release-gate suites from a clean checkout of a commit.

The script never runs tests from the working tree.  For a target commit it:

1. clones the repository (committed objects only) into a temporary directory,
2. checks out the target commit detached and verifies the clone is clean,
3. proves that ``pvcfo`` is imported from the clone (not the working tree) with
   the existing virtual environment and a clean ``PYTHONPATH``,
4. runs the selected release-gate suites from that clone (the worktree ``.env``
   may be loaded into the test subprocess for service credentials; it is never
   copied into the clone and its values are never recorded),
5. writes JUnit/log artifacts and ``clean-checkout.json`` under the report
   directory (default ``evidence/<release>/provenance/``).

The working tree is not modified.  The only repository writes are the report
artifacts below the report directory.

Examples::

    .venv/bin/python scripts/verify_clean_checkout.py \
        --release v1.0.0-rc.4 --commit HEAD

    .venv/bin/python scripts/verify_clean_checkout.py \
        --release v1.0.0-rc.4 --commit HEAD \
        --suite lint --suite static --suite unit --suite integration
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RELEASE = "v1.0.0-rc.4"
DEFAULT_REQUIRED_SUITES = (
    "lint",
    "static",
    "web_build",
    "unit",
    "integration",
    "security",
    "acceptance",
    "benchmark_tests",
    "rag",
)
OPTIONAL_SUITES = ("e2e", "benchmark_mock")
ALL_SUITES = (*DEFAULT_REQUIRED_SUITES, *OPTIONAL_SUITES)
SUITE_DESCRIPTIONS = {
    "lint": "ruff check . + python -m compileall",
    "static": "scripts/dev_static_checks.py",
    "web_build": "npm --prefix apps/web run build (needed by security ST-07)",
    "unit": "pytest tests/unit",
    "integration": "pytest tests/integration",
    "security": "pytest tests/security",
    "acceptance": "pytest tests/acceptance",
    "benchmark_tests": "pytest tests/benchmark (deterministic harness tests)",
    "rag": "RAG gate pytest tests and/or evidence/<release>/metrics/rag_hard_gate.json",
    "e2e": "Playwright E2E against the running demo stack (optional)",
    "benchmark_mock": "scripts/run_benchmark.py --no-retrieval (optional mock run)",
}
PYTEST_SUITES = {
    "unit": "tests/unit",
    "integration": "tests/integration",
    "security": "tests/security",
    "acceptance": "tests/acceptance",
    "benchmark_tests": "tests/benchmark",
}
RAG_TEST_PATTERNS = (
    "tests/**/test_*rag*gate*.py",
    "tests/**/test_*rag*hard*.py",
    "tests/**/test_*retrieval*gate*.py",
    "tests/**/test_*retrieval*hard*.py",
)
RAG_GATE_CODE = r'''
import importlib.util
import json
import sys
from pathlib import Path

release = sys.argv[1]
path = Path("evidence") / release / "metrics" / "rag_hard_gate.json"
spec = importlib.util.spec_from_file_location("pvcfo_acceptance_matrix", "scripts/acceptance_matrix.py")
if spec is None or spec.loader is None:
    raise SystemExit("could not load scripts/acceptance_matrix.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
payload = json.loads(path.read_text(encoding="utf-8"))
result = module._rag_hard_evaluate(payload)
print(json.dumps(result, indent=2, sort_keys=True))
raise SystemExit(0 if result.get("status") == "PASS" else 1)
'''
PREFLIGHT_CODE = r'''
import json
import os
import sys

import pvcfo
import pvcfo.benchmark.live  # noqa: F401
import pvcfo.benchmark.reasoning  # noqa: F401
import pvcfo.privacy.compiler  # noqa: F401

clean_root = os.path.realpath(sys.argv[1])
worktree_root = os.path.realpath(sys.argv[2])
modules = []
for name, module in sorted(sys.modules.items()):
    if name != "pvcfo" and not name.startswith("pvcfo."):
        continue
    path = getattr(module, "__file__", None)
    if path:
        modules.append([name, os.path.realpath(path)])
violations = [
    [name, path]
    for name, path in modules
    if path.startswith(worktree_root + os.sep) and not path.startswith(clean_root + os.sep)
]
print(json.dumps({
    "version": pvcfo.__version__,
    "pvcfo_file": os.path.realpath(pvcfo.__file__),
    "clean_root": clean_root,
    "worktree_root": worktree_root,
    "module_count": len(modules),
    "worktree_source_modules": violations,
    "sys_path_prefix": sys.path[:8],
}, indent=2, sort_keys=True))
'''


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_release(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._+-]", "_", value.strip())
    return cleaned or "dev"


def _expected_version(release: str) -> str:
    match = re.fullmatch(r"v?(\d+\.\d+\.\d+)-rc\.(\d+)", release.strip())
    if match:
        return f"{match.group(1)}rc{match.group(2)}"
    match = re.fullmatch(r"v?(\d+\.\d+\.\d+)", release.strip())
    if match:
        return match.group(1)
    return release.strip().removeprefix("v")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def _resolve_commit(repo: Path, ref: str) -> str:
    proc = _git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
    if proc.returncode != 0:
        raise SystemExit(f"cannot resolve commit {ref!r}: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _tool_version(command: list[str], cwd: Path) -> str | None:
    try:
        proc = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    output = (proc.stdout or proc.stderr).strip().splitlines()
    return output[0] if output else None


def _find_ruff(python: str, explicit: str | None) -> str | None:
    if explicit:
        return explicit if Path(explicit).is_file() else shutil.which(explicit)
    candidate = Path(python).with_name("ruff")
    if candidate.is_file():
        return str(candidate)
    return shutil.which("ruff")


def _parse_junit(path: Path) -> tuple[dict[str, int], list[dict[str, str]]]:
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    skipped: list[dict[str, str]] = []
    if not path.is_file():
        return counts, skipped
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return counts, skipped
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    for suite in suites:
        for key in counts:
            try:
                counts[key] += int(float(suite.attrib.get(key, "0")))
            except ValueError:
                continue
    for case in root.iter("testcase"):
        skip = case.find("skipped")
        if skip is None:
            continue
        skipped.append(
            {
                "classname": case.attrib.get("classname", ""),
                "name": case.attrib.get("name", ""),
                "message": (skip.attrib.get("message") or (skip.text or "")).strip()[:400],
            }
        )
    return counts, skipped


def _clean_env(checkout: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(checkout)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _load_env_file(path: Path) -> dict[str, str]:
    """Load non-source runtime configuration for the test subprocess.

    Values are never logged or written to the report.  ``.env`` is gitignored
    configuration, not clean-checkout source, and is not copied into the clone.
    """
    try:
        from dotenv import dotenv_values  # type: ignore[import-not-found]

        values = dotenv_values(path)
        return {
            str(key): str(value)
            for key, value in values.items()
            if key and value is not None
        }
    except Exception:  # noqa: BLE001 - fall back to a minimal KEY=VALUE parser
        values: dict[str, str] = {}
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :].strip()
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                values[key] = value
        return values


def _redact(text: str, values: list[str]) -> str:
    if not text:
        return text
    for value in sorted(set(values), key=len, reverse=True):
        if value:
            text = text.replace(value, "<redacted>")
    return text


def _test_environment(
    checkout: Path,
    temp_root: Path,
    repo_root: Path,
    *,
    env_file: str | None,
    no_env_file: bool,
) -> tuple[dict[str, str], dict[str, Any]]:
    env = _clean_env(checkout)
    path: Path | None = None
    if env_file:
        path = Path(env_file)
        if not path.is_absolute():
            path = repo_root / path
    elif not no_env_file and (repo_root / ".env").is_file():
        path = repo_root / ".env"
    loaded = False
    keys_loaded = 0
    if path is not None and path.is_file():
        values = _load_env_file(path)
        for key, value in values.items():
            # The caller's environment takes precedence, matching normal
            # pydantic-settings precedence (environment > .env).
            env.setdefault(key, value)
        keys_loaded = len(values)
        loaded = True
    data_dir = temp_root / "clean-data"
    data_dir.mkdir(parents=True, exist_ok=True)
    overrides = {
        "PVC_FO_PROFILE": "test",
        "PVC_FO_AS_OF_DATE": "2026-12-22",
        "PVC_FO_WORKER_ENABLED": "false",
        "PVC_FO_LIVE_CLOUD_ENABLED": "false",
        "PVC_FO_CLOUD_PROVIDER": "mock",
        "PVC_FO_DATA_DIR": str(data_dir),
        "PVC_FO_DATABASE_URL": f"sqlite:///{data_dir / 'pvcfo.db'}",
        "PVC_FO_GATEWAY_DATABASE_URL": f"sqlite:///{data_dir / 'gateway.db'}",
        "PVC_FO_MASKING_DATABASE_URL": f"sqlite:///{data_dir / 'masking.db'}",
    }
    env.update(overrides)
    secret_markers = ("KEY", "TOKEN", "SECRET", "PASSWORD", "SALT")
    redact_values = sorted(
        {
            value
            for key, value in env.items()
            if any(marker in key.upper() for marker in secret_markers) and len(value) >= 8
        },
        key=len,
        reverse=True,
    )
    paid_provider_keys = (
        "OPENROUTER_API_KEY",
        "OPENROUTER_MANAGEMENT_KEY",
        "DEEPSEEK_API_KEY",
        "PVC_FO_DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
    )
    removed_paid_keys = [key for key in paid_provider_keys if key in env]
    for key in paid_provider_keys:
        env.pop(key, None)
    metadata = {
        "env_file_used": loaded,
        "env_file": str(path) if loaded and path is not None else None,
        "env_keys_loaded": keys_loaded,
        "overrides": sorted(overrides),
        "removed_paid_provider_keys": removed_paid_keys,
        "redacted_secret_count": len(redact_values),
        "values_recorded": False,
        "note": (
            "The worktree .env, when present, is loaded into the test subprocess "
            "for service credentials; it is not copied into the clone and its values "
            "are not recorded. Test profile/data-directory and paid-cloud flags are "
            "overridden, and real paid LLM provider keys are removed, so the clean "
            "run cannot make a paid cloud call."
        ),
    }
    return env, metadata, redact_values


@dataclass
class CommandSpec:
    command: list[str]
    cwd: Path | None = None
    env: dict[str, str] = field(default_factory=dict)
    produce_junit: bool = False


@dataclass
class SuitePlan:
    name: str
    required: bool
    description: str
    commands: list[CommandSpec] = field(default_factory=list)
    skip_reason: str | None = None
    notes: list[str] = field(default_factory=list)


def _pytest_command(
    python: str,
    target: str,
    junit_path: Path,
) -> CommandSpec:
    return CommandSpec(
        command=[
            python,
            "-m",
            "pytest",
            target,
            "-q",
            f"--junitxml={junit_path}",
        ],
        produce_junit=True,
    )


def _discover_rag_tests(checkout: Path) -> list[Path]:
    files: set[Path] = set()
    for pattern in RAG_TEST_PATTERNS:
        for path in checkout.glob(pattern):
            if path.is_file() and "node_modules" not in path.parts:
                files.add(path)
    return sorted(files)


def _build_plans(
    checkout: Path,
    *,
    repo_root: Path,
    release: str,
    python: str,
    selected: list[str],
    args: argparse.Namespace,
    suite_report_root: Path,
) -> list[SuitePlan]:
    plans: list[SuitePlan] = []
    for name in ALL_SUITES:
        if name not in selected:
            continue
        required = name in DEFAULT_REQUIRED_SUITES
        junit_path = suite_report_root / name / "junit.xml"
        plan = SuitePlan(
            name=name,
            required=required,
            description=SUITE_DESCRIPTIONS[name],
        )
        if name == "lint":
            ruff = _find_ruff(python, args.ruff)
            if ruff is None:
                plan.skip_reason = "ruff is not available"
            else:
                plan.commands = [
                    CommandSpec(command=[ruff, "check", "."]),
                    CommandSpec(
                        command=[
                            python,
                            "-m",
                            "compileall",
                            "-q",
                            "pvcfo",
                            "services",
                            "scripts",
                            "tests",
                        ]
                    ),
                ]
        elif name == "static":
            if not (checkout / "scripts" / "dev_static_checks.py").is_file():
                plan.skip_reason = "scripts/dev_static_checks.py is missing"
            else:
                plan.commands = [CommandSpec(command=[python, "scripts/dev_static_checks.py"])]
        elif name == "web_build":
            web_dir = checkout / "apps" / "web"
            source_node_modules = repo_root / "apps" / "web" / "node_modules"
            npm = shutil.which("npm")
            if not (web_dir / "package.json").is_file():
                plan.skip_reason = "apps/web/package.json is missing"
            elif npm is None:
                plan.skip_reason = "npm is not available"
            elif not source_node_modules.is_dir():
                plan.skip_reason = (
                    "apps/web/node_modules is not available; refusing to install dependencies "
                    "from the network in the clean-checkout gate"
                )
            else:
                link = web_dir / "node_modules"
                if not link.exists():
                    try:
                        link.symlink_to(source_node_modules, target_is_directory=True)
                    except OSError as exc:
                        plan.skip_reason = f"could not link web node_modules: {exc}"
                if plan.skip_reason is None:
                    plan.commands = [CommandSpec(command=[npm, "run", "build"], cwd=web_dir)]
                    plan.notes.append(
                        "Web dependencies reused from the main worktree node_modules; "
                        "web source comes from the clean checkout"
                    )
        elif name in PYTEST_SUITES:
            target = PYTEST_SUITES[name]
            if not (checkout / target).is_dir() or not any((checkout / target).rglob("test_*.py")):
                plan.skip_reason = f"no pytest tests under {target}"
            else:
                plan.commands = [_pytest_command(python, target, junit_path)]
        elif name == "rag":
            rag_tests = _discover_rag_tests(checkout)
            gate_path = checkout / "evidence" / release / "metrics" / "rag_hard_gate.json"
            if rag_tests:
                relative = [str(path.relative_to(checkout)) for path in rag_tests]
                plan.commands.append(
                    CommandSpec(
                        command=[python, "-m", "pytest", *relative, "-q", f"--junitxml={junit_path}"],
                        produce_junit=True,
                    )
                )
                plan.notes.append("RAG gate pytest files: " + ", ".join(relative))
            if gate_path.is_file():
                plan.commands.append(
                    CommandSpec(
                        command=[python, "-c", RAG_GATE_CODE, release],
                    )
                )
                plan.notes.append(
                    f"RAG-HARD gate evidence present: evidence/{release}/metrics/rag_hard_gate.json"
                )
            if not plan.commands:
                plan.skip_reason = (
                    "no RAG gate pytest files and no "
                    f"evidence/{release}/metrics/rag_hard_gate.json in the target commit"
                )
        elif name == "e2e":
            specs = checkout / "tests" / "e2e" / "specs"
            npm = shutil.which("npm")
            node_modules = (
                (
                    Path(args.e2e_node_modules)
                    if Path(args.e2e_node_modules).is_absolute()
                    else repo_root / args.e2e_node_modules
                )
                if args.e2e_node_modules
                else repo_root / "tests" / "e2e" / "node_modules"
            )
            base_url = args.e2e_base_url or os.environ.get("E2E_BASE_URL") or "http://127.0.0.1:28000"
            username = args.e2e_username or os.environ.get("E2E_USERNAME") or os.environ.get(
                "PVC_FO_UI_USERNAME"
            )
            password = args.e2e_password or os.environ.get("E2E_PASSWORD") or os.environ.get(
                "PVC_FO_UI_PASSWORD"
            )
            if not specs.is_dir():
                plan.skip_reason = "tests/e2e/specs is missing"
            elif npm is None:
                plan.skip_reason = "npm is not available"
            elif not node_modules.is_dir():
                plan.skip_reason = f"Playwright node_modules not found at {node_modules}"
            elif not username or not password:
                plan.skip_reason = (
                    "E2E_USERNAME/E2E_PASSWORD are not set; the tool does not read .env"
                )
            else:
                link = checkout / "tests" / "e2e" / "node_modules"
                if not link.exists():
                    try:
                        link.symlink_to(node_modules, target_is_directory=True)
                    except OSError as exc:
                        plan.skip_reason = f"could not link Playwright node_modules: {exc}"
                if plan.skip_reason is None:
                    plan.commands = [
                        CommandSpec(
                            command=[npm, "test"],
                            cwd=checkout / "tests" / "e2e",
                            env={
                                "E2E_BASE_URL": base_url,
                                "E2E_USERNAME": username,
                                "E2E_PASSWORD": password,
                            },
                        )
                    ]
                    plan.notes.append(
                        "Playwright dependencies reused from the main worktree node_modules; "
                        "specs come from the clean checkout"
                    )
        elif name == "benchmark_mock":
            if not (checkout / "scripts" / "run_benchmark.py").is_file():
                plan.skip_reason = "scripts/run_benchmark.py is missing"
            else:
                plan.commands = [
                    CommandSpec(
                        command=[python, "scripts/run_benchmark.py", "--no-retrieval"],
                        env={
                            "PVC_FO_PROFILE": "test",
                            "PVC_FO_AS_OF_DATE": "2026-12-22",
                            "PVC_FO_CLOUD_PROVIDER": "mock",
                            "PVC_FO_LIVE_CLOUD_ENABLED": "false",
                            "PVC_FO_LOCAL_LLM_PROVIDER": "none",
                            "PVC_FO_EMBEDDING_PROVIDER": "hashing",
                            "PVC_FO_MARKET_PROVIDER": "fixture",
                        },
                    )
                ]
        if plan.commands and plan.skip_reason:
            plan.commands = []
        plans.append(plan)
    return plans


def _run_suite(
    plan: SuitePlan,
    *,
    checkout: Path,
    env: dict[str, str],
    report_dir: Path,
    suite_report_root: Path,
    timeout: float | None,
    redact_values: list[str],
) -> dict[str, Any]:
    suite_dir = suite_report_root / plan.name
    logs_dir = suite_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    started_at = _now()
    started = time.monotonic()
    status = "passed"
    exit_code: int | None = 0
    skip_reason = plan.skip_reason
    command_records: list[dict[str, Any]] = []
    combined_stdout: list[str] = []
    if skip_reason:
        status = "skipped"
        exit_code = None
        _write_text(logs_dir / "stdout.log", "")
        _write_text(logs_dir / "stderr.log", f"SKIPPED: {skip_reason}\n")
        combined_stdout.append(f"SKIPPED: {skip_reason}")
    else:
        for index, spec in enumerate(plan.commands):
            command = list(spec.command)
            command_env = env.copy()
            command_env.update(spec.env)
            command_cwd = spec.cwd or checkout
            stdout_path = logs_dir / f"stdout.{index}.log"
            stderr_path = logs_dir / f"stderr.{index}.log"
            command_started = time.monotonic()
            header = "$ " + " ".join(shlex.quote(part) for part in command) + "\n"
            try:
                completed = subprocess.run(
                    command,
                    cwd=command_cwd,
                    env=command_env,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    check=False,
                    timeout=timeout,
                )
                stdout, stderr, code = completed.stdout, completed.stderr, completed.returncode
            except subprocess.TimeoutExpired as exc:
                stdout = exc.stdout if isinstance(exc.stdout, str) else ""
                stderr = exc.stderr if isinstance(exc.stderr, str) else ""
                stderr = (stderr or "") + f"\nTIMEOUT after {timeout}s\n"
                code = 124
            except OSError as exc:
                stdout, stderr, code = "", f"{type(exc).__name__}: {exc}", 127
            duration = round(time.monotonic() - command_started, 3)
            stdout = _redact(stdout or "", redact_values)
            stderr = _redact(stderr or "", redact_values)
            _write_text(stdout_path, header + stdout)
            _write_text(stderr_path, stderr)
            if stdout:
                combined_stdout.append(stdout)
            command_records.append(
                {
                    "command": command,
                    "cwd": str(command_cwd),
                    "duration_seconds": duration,
                    "exit_code": code,
                    "stdout": str(stdout_path.relative_to(report_dir)),
                    "stderr": str(stderr_path.relative_to(report_dir)),
                }
            )
            if code != 0:
                status = "failed"
                exit_code = code
                break
        if status == "passed":
            exit_code = 0
        _write_text(
            logs_dir / "combined.log",
            "\n".join(part for part in combined_stdout if part),
        )
    duration = round(time.monotonic() - started, 3)
    counts, skipped = _parse_junit(suite_dir / "junit.xml")
    # The combined log above is used for non-pytest suites; keep a stable
    # stdout.log/stderr.log pair that readers of verify_release already expect.
    if not (logs_dir / "stdout.log").exists():
        _write_text(
            logs_dir / "stdout.log",
            "\n".join(
                (Path(report_dir) / record["stdout"]).read_text(encoding="utf-8")
                if (Path(report_dir) / record["stdout"]).is_file()
                else ""
                for record in command_records
            ),
        )
    if not (logs_dir / "stderr.log").exists():
        _write_text(
            logs_dir / "stderr.log",
            "\n".join(
                (Path(report_dir) / record["stderr"]).read_text(encoding="utf-8")
                if (Path(report_dir) / record["stderr"]).is_file()
                else ""
                for record in command_records
            ),
        )
    metrics = {
        "suite": plan.name,
        "description": plan.description,
        "status": status,
        "required": plan.required,
        "exit_code": exit_code,
        "skip_reason": skip_reason,
        "duration_seconds": duration,
        "tests": counts,
        "skipped_tests": skipped,
        "commands": [record["command"] for record in command_records],
        "notes": plan.notes,
        "started_at": started_at,
        "finished_at": _now(),
    }
    _write_text(suite_dir / "metrics.json", json.dumps(metrics, indent=2, sort_keys=True) + "\n")
    return {
        **metrics,
        "name": plan.name,
        "command_records": command_records,
        "junit": str((suite_dir / "junit.xml").relative_to(report_dir))
        if (suite_dir / "junit.xml").is_file()
        else None,
        "logs": {
            "combined": str((logs_dir / "combined.log").relative_to(report_dir))
            if (logs_dir / "combined.log").is_file()
            else None,
            "stdout": str((logs_dir / "stdout.log").relative_to(report_dir))
            if (logs_dir / "stdout.log").is_file()
            else None,
            "stderr": str((logs_dir / "stderr.log").relative_to(report_dir))
            if (logs_dir / "stderr.log").is_file()
            else None,
        },
        "artifacts": sorted(
            str(path.relative_to(report_dir))
            for path in suite_dir.rglob("*")
            if path.is_file()
        ),
    }


def _reset_clean_report(report_dir: Path) -> None:
    if report_dir.resolve() == Path("/"):
        raise SystemExit("refusing to use / as report directory")
    target = report_dir / "clean-checkout"
    if target.is_dir():
        shutil.rmtree(target)
    for name in ("clean-checkout.json", "clean-checkout.md"):
        path = report_dir / name
        if path.is_file():
            path.unlink()


def _render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    clean = report["clean_checkout"]
    lines = [
        f"# Clean-checkout release gate — {report['release']}",
        "",
        f"- Commit: `{report['commit']}` ({report.get('commit_subject') or ''})",
        f"- Generated: {report['generated_at']}",
        f"- Status: **{clean['status']}**",
        f"- Required suites: {', '.join(clean['required_suites'])}",
        f"- Selected suites: {', '.join(clean['selected_suites'])}",
        f"- Isolation verified: {clean['isolation_verified']}",
        f"- Package version: {clean['version_actual']} "
        f"(expected {clean['version_expected']}, match={clean['version_matches_release']})",
        "",
        "## Suites",
        "",
        "| Suite | Required | Status | Tests | Failures | Errors | Skipped | Duration (s) |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    for suite in report["suites"]:
        tests = suite.get("tests") or {}
        lines.append(
            "| {name} | {required} | {status} | {tests} | {failures} | {errors} | {skipped} | {duration} |".format(
                name=suite["name"],
                required="yes" if suite["required"] else "no",
                status=suite["status"],
                tests=tests.get("tests", ""),
                failures=tests.get("failures", ""),
                errors=tests.get("errors", ""),
                skipped=tests.get("skipped", ""),
                duration=suite.get("duration_seconds", ""),
            )
        )
    lines += [
        "",
        f"- Passed: {summary['passed']}",
        f"- Failed: {summary['failed']}",
        f"- Skipped: {summary['skipped']}",
        f"- Required skipped: {', '.join(clean['skipped_required']) or 'none'}",
        "",
        "## Isolation",
        "",
        f"- Clone path: `{report['checkout']['path']}`",
        f"- Removed after run: {report['checkout']['removed']}",
        f"- `pvcfo` imported from: `{report['isolation'].get('pvcfo_file')}`",
        f"- Worktree source modules loaded: {len(report['isolation'].get('worktree_source_modules') or [])}",
        f"- Pre-test untracked runtime files: {report['pre_test']['untracked_files']}",
        f"- Worktree .env used for service credentials: "
        f"{report.get('test_environment', {}).get('env_file_used')} "
        f"(keys={report.get('test_environment', {}).get('env_keys_loaded')}, values not recorded)",
        "",
        "## Notes",
        "",
    ]
    lines.extend(f"- {note}" for note in report.get("notes") or [])
    if report["skipped_tests"]:
        lines.append("")
        lines.append("## Skipped tests")
        for item in report["skipped_tests"]:
            lines.append(
                f"- {item.get('suite')}:{item.get('classname')}::{item.get('name')} — "
                f"{item.get('message')}"
            )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", default=DEFAULT_RELEASE)
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--report-dir", default=None)
    parser.add_argument("--repo-root", default=None)
    parser.add_argument(
        "--suite",
        action="append",
        choices=list(ALL_SUITES),
        help="suite to run (repeatable); default: deterministic release-gate suites",
    )
    parser.add_argument("--include-e2e", action="store_true")
    parser.add_argument("--include-benchmark-mock", action="store_true")
    parser.add_argument("--e2e-base-url", default=None)
    parser.add_argument("--e2e-username", default=None)
    parser.add_argument("--e2e-password", default=None)
    parser.add_argument("--e2e-node-modules", default=None)
    parser.add_argument("--env-file", default=None)
    parser.add_argument("--no-env-file", action="store_true")
    parser.add_argument("--ruff", default=None)
    parser.add_argument("--checkout-parent", default=None)
    parser.add_argument("--keep-checkout", action="store_true")
    parser.add_argument("--timeout", type=float, default=0.0)
    parser.add_argument(
        "--allow-version-mismatch",
        action="store_true",
        help="record but do not fail when pvcfo.__version__ differs from --release",
    )
    args = parser.parse_args(argv)
    if args.env_file and args.no_env_file:
        parser.error("--env-file and --no-env-file are mutually exclusive")

    repo_root = Path(args.repo_root).resolve() if args.repo_root else REPO_ROOT
    release = _safe_release(args.release)
    report_dir = (
        Path(args.report_dir).resolve()
        if args.report_dir
        else (repo_root / "evidence" / release / "provenance").resolve()
    )
    selected = list(args.suite) if args.suite else list(DEFAULT_REQUIRED_SUITES)
    if args.include_e2e and "e2e" not in selected:
        selected.append("e2e")
    if args.include_benchmark_mock and "benchmark_mock" not in selected:
        selected.append("benchmark_mock")
    selected = [name for name in ALL_SUITES if name in selected]
    if not selected:
        print("error: no suites selected", file=sys.stderr)
        return 2

    commit = _resolve_commit(repo_root, args.commit)
    commit_subject = _git(repo_root, "show", "-s", "--format=%s", commit).stdout.strip()
    python = sys.executable
    timeout = args.timeout if args.timeout > 0 else None

    _reset_clean_report(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    suite_report_root = report_dir / "clean-checkout" / "suites"
    suite_report_root.mkdir(parents=True, exist_ok=True)

    parent = Path(args.checkout_parent).resolve() if args.checkout_parent else None
    if parent is not None:
        parent.mkdir(parents=True, exist_ok=True)
    temp_root = Path(
        tempfile.mkdtemp(
            prefix=f"pvcfo-clean-{release}-",
            dir=str(parent) if parent is not None else None,
        )
    )
    checkout = temp_root / "repo"
    notes: list[str] = []
    result: dict[str, Any] = {}
    try:
        clone = subprocess.run(
            [
                "git",
                "clone",
                "--no-hardlinks",
                "--no-tags",
                "--quiet",
                str(repo_root),
                str(checkout),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if clone.returncode != 0:
            raise SystemExit(f"git clone failed: {clone.stderr.strip()}")
        checkout_proc = _git(checkout, "checkout", "--quiet", "--detach", commit)
        if checkout_proc.returncode != 0:
            raise SystemExit(f"git checkout {commit} failed: {checkout_proc.stderr.strip()}")
        head = _git(checkout, "rev-parse", "HEAD").stdout.strip()
        tree = _git(checkout, "rev-parse", "HEAD^{tree}").stdout.strip()
        status = _git(checkout, "status", "--porcelain=v1", "--untracked-files=all")
        status_lines = [line for line in status.stdout.splitlines() if line.strip()]
        untracked = _git(checkout, "ls-files", "--others", "--exclude-standard")
        untracked_lines = [line for line in untracked.stdout.splitlines() if line.strip()]
        diff_worktree = _git(checkout, "diff", "--exit-code")
        diff_index = _git(checkout, "diff", "--cached", "--exit-code")
        pre_test = {
            "head": head,
            "head_matches_target": head == commit,
            "tree": tree,
            "git_status_lines": len(status_lines),
            "git_status": status_lines,
            "untracked_files": len(untracked_lines),
            "untracked_file_list": untracked_lines,
            "working_tree_diff_clean": diff_worktree.returncode == 0,
            "index_diff_clean": diff_index.returncode == 0,
        }

        env = _clean_env(checkout)
        preflight = subprocess.run(
            [
                python,
                "-c",
                PREFLIGHT_CODE,
                str(checkout),
                str(repo_root),
            ],
            cwd=checkout,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        isolation: dict[str, Any] = {
            "method": "git clone --no-hardlinks of the target commit into a temporary directory; "
            "tests run with cwd=clone and PYTHONPATH=clone using the existing .venv",
            "verified": False,
            "error": None,
        }
        if preflight.returncode != 0:
            isolation["error"] = (preflight.stderr or preflight.stdout)[-2000:]
        else:
            try:
                payload = json.loads(preflight.stdout)
            except json.JSONDecodeError as exc:
                isolation["error"] = f"preflight returned invalid JSON: {exc}"
            else:
                isolation.update(payload)
                isolation["verified"] = (
                    payload.get("worktree_source_modules") == []
                    and str(payload.get("pvcfo_file", "")).startswith(
                        str(checkout.resolve()) + os.sep
                    )
                )
                isolation["clean_root"] = str(checkout.resolve())
                isolation["worktree_root"] = str(repo_root.resolve())
        test_env, test_env_metadata, redact_values = _test_environment(
            checkout,
            temp_root,
            repo_root,
            env_file=args.env_file,
            no_env_file=args.no_env_file,
        )
        expected_version = _expected_version(release)
        actual_version = isolation.get("version")
        version_matches = actual_version == expected_version
        if not version_matches:
            isolation["version_mismatch"] = {
                "expected": expected_version,
                "actual": actual_version,
            }

        runner_path = Path(__file__).resolve()
        runner_hash = _sha256_file(runner_path)
        runner_relative = Path("scripts") / runner_path.name
        in_commit = _git(checkout, "cat-file", "-e", f"{commit}:{runner_relative.as_posix()}").returncode == 0
        target_runner_hash = None
        if in_commit:
            cat = subprocess.run(
                ["git", "show", f"{commit}:{runner_relative.as_posix()}"],
                cwd=repo_root,
                capture_output=True,
                check=False,
            )
            if cat.returncode == 0:
                target_runner_hash = _sha256_bytes(cat.stdout)

        plans = _build_plans(
            checkout,
            repo_root=repo_root,
            release=release,
            python=python,
            selected=selected,
            args=args,
            suite_report_root=suite_report_root,
        )
        suite_results: list[dict[str, Any]] = []
        for plan in plans:
            print(f"== {plan.name} ==", flush=True)
            suite_result = _run_suite(
                plan,
                checkout=checkout,
                env=test_env,
                report_dir=report_dir,
                suite_report_root=suite_report_root,
                timeout=timeout,
                redact_values=redact_values,
            )
            print(
                f"{plan.name}: {suite_result['status']} ({suite_result['duration_seconds']}s)",
                flush=True,
            )
            suite_results.append(suite_result)

        post_status = _git(checkout, "status", "--porcelain=v1", "--untracked-files=all")
        post_lines = [line for line in post_status.stdout.splitlines() if line.strip()]
        skipped_tests: list[dict[str, Any]] = []
        for suite in suite_results:
            for item in suite.get("skipped_tests") or []:
                skipped_tests.append({"suite": suite["name"], **item})
        failed = [item["name"] for item in suite_results if item["status"] == "failed"]
        skipped = [item["name"] for item in suite_results if item["status"] == "skipped"]
        passed = [item["name"] for item in suite_results if item["status"] == "passed"]
        required_skipped = [
            item["name"] for item in suite_results if item["required"] and item["status"] == "skipped"
        ]
        optional_skipped = [
            item["name"] for item in suite_results if not item["required"] and item["status"] == "skipped"
        ]
        if failed:
            clean_status = "FAIL"
        elif required_skipped:
            clean_status = "INCOMPLETE"
        elif (
            isolation.get("verified")
            and (version_matches or args.allow_version_mismatch)
            and pre_test["head_matches_target"]
            and pre_test["working_tree_diff_clean"]
            and pre_test["index_diff_clean"]
            and pre_test["untracked_files"] == 0
            and pre_test["git_status_lines"] == 0
        ):
            clean_status = "PASS"
        else:
            clean_status = "FAIL"
        if not in_commit:
            notes.append(
                "scripts/verify_clean_checkout.py is not present in the target commit; the "
                "clean-checkout runner itself comes from the working tree. Commit the tooling "
                "before the final provenance run."
            )
        elif target_runner_hash != runner_hash:
            notes.append(
                "The running verify_clean_checkout.py differs from the copy in the target commit."
            )
        if optional_skipped:
            notes.append(
                "Optional suites skipped (not required for clean-checkout PASS): "
                + ", ".join(optional_skipped)
            )
        if suite_results:
            notes.append(
                "The clean clone is removed after the run unless --keep-checkout is used; "
                "suite logs and JUnit files remain under the report directory."
            )
        if args.allow_version_mismatch and not version_matches:
            notes.append(
                f"Version mismatch recorded but allowed: expected {expected_version}, got {actual_version}"
            )

        result = {
            "schema_version": "1.0",
            "generated_at": _now(),
            "release": release,
            "commit": commit,
            "commit_subject": commit_subject,
            "checkout": {
                "path": str(checkout),
                "commit": head,
                "removed": False,
            },
            "isolation": isolation,
            "pre_test": pre_test,
            "post_test": {
                "git_status_lines": len(post_lines),
                "git_status": post_lines[:100],
                "note": "Test-generated files are expected in the temporary clone; they are not release source files.",
            },
            "runner": {
                "script": str(runner_path),
                "sha256": runner_hash,
                "present_in_target_commit": in_commit,
                "target_commit_sha256": target_runner_hash,
                "matches_target_commit": target_runner_hash == runner_hash,
            },
            "test_environment": test_env_metadata,
            "tool": {
                "python": python,
                "python_version": platform.python_version(),
                "platform": platform.platform(),
                "git_version": _tool_version(["git", "--version"], repo_root),
                "ruff_version": _tool_version(
                    [_find_ruff(python, args.ruff) or "ruff", "--version"], repo_root
                ),
                "node_version": _tool_version(["node", "--version"], repo_root),
                "npm_version": _tool_version(["npm", "--version"], repo_root),
            },
            "selected_suites": selected,
            "required_suites": [name for name in selected if name in DEFAULT_REQUIRED_SUITES],
            "suites": suite_results,
            "summary": {
                "passed": len(passed),
                "failed": len(failed),
                "skipped": len(skipped),
                "passed_suites": passed,
                "failed_suites": failed,
                "skipped_suites": skipped,
                "required_skipped_suites": required_skipped,
                "optional_skipped_suites": optional_skipped,
            },
            "skipped_tests": skipped_tests,
            "notes": notes,
            "clean_checkout": {
                "status": clean_status,
                "commit": commit,
                "release": release,
                "isolation_verified": bool(isolation.get("verified")),
                "pre_test_clean": bool(
                    pre_test["head_matches_target"]
                    and pre_test["working_tree_diff_clean"]
                    and pre_test["index_diff_clean"]
                    and pre_test["untracked_files"] == 0
                ),
                "version_expected": expected_version,
                "version_actual": actual_version,
                "version_matches_release": version_matches,
                "required_suites": [name for name in selected if name in DEFAULT_REQUIRED_SUITES],
                "selected_suites": selected,
                "suite_statuses": {item["name"]: item["status"] for item in suite_results},
                "skipped_required": required_skipped,
                "optional_skipped": optional_skipped,
                "isolation": {
                    "method": isolation.get("method"),
                    "pvcfo_file": isolation.get("pvcfo_file"),
                    "worktree_source_modules": isolation.get("worktree_source_modules", []),
                    "test_environment": test_env_metadata,
                },
            },
        }
    finally:
        if not args.keep_checkout:
            resolved = temp_root.resolve()
            allowed_parent = (parent or Path(tempfile.gettempdir())).resolve()
            if not (
                resolved.is_relative_to(allowed_parent)
                and resolved.name.startswith("pvcfo-clean-")
            ):
                raise RuntimeError(f"refusing to remove unexpected path: {resolved}")
            shutil.rmtree(temp_root, ignore_errors=True)
        else:
            notes.append(f"Clean checkout kept at {checkout}")
            if result:
                result["checkout"]["removed"] = False

    if result:
        if not args.keep_checkout:
            result["checkout"]["removed"] = True
        # Rebuild notes after the cleanup decision.
        if args.keep_checkout and not any(note.startswith("Clean checkout kept") for note in result["notes"]):
            result["notes"].append(f"Clean checkout kept at {checkout}")
        if not args.keep_checkout:
            result["checkout"]["removed"] = True
        report_path = report_dir / "clean-checkout.json"
        _write_text(report_path, json.dumps(result, indent=2, sort_keys=True) + "\n")
        _write_text(report_dir / "clean-checkout.md", _render_markdown(result))
        print(
            f"clean checkout {result['clean_checkout']['status']}: "
            f"{result['summary']['passed']} passed, {result['summary']['failed']} failed, "
            f"{result['summary']['skipped']} skipped -> {report_path}"
        )
        return 0 if result["clean_checkout"]["status"] == "PASS" else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
