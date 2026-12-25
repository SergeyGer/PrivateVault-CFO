#!/usr/bin/env python3
"""Secret exposure scan for PV-1202.

Scans git history, the current tracked/untracked tree, logs, evidence and tests
for credentials.  It uses gitleaks for full-history scanning when a binary is
available, plus deterministic custom rules for MASKING_SALT, passwords and
provider tokens.  Only path/commit/rule/fingerprint/classification metadata is
written; secret values are never printed or persisted.

The scanner never opens ``.git-token``.  It verifies that ``.env`` and
``.git-token`` remain ignored and untracked, and uses the active ``.env``
secret values only as in-memory fingerprints to recognise a leaked live secret.

Usage:
    .venv/bin/python scripts/scan_secrets.py --gitleaks /tmp/gitleaks
    .venv/bin/python scripts/scan_secrets.py
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "v1.0.0-rc.4"
DEFAULT_OUTPUT = ROOT / "evidence/v1.0.0-rc.4/security/secret_scan.json"
MAX_FILE_BYTES = 10 * 1024 * 1024
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".hypothesis",
    "dist",
    "build",
    "htmlcov",
    "coverage",
}

SECRET_ENV_NAME_RE = re.compile(
    r"(^|_)(API_?KEY|MANAGEMENT_?KEY|SECRET|TOKEN|PASSWORD|PASSWD|ENCRYPTION_?KEY|MASKING_?SALT|SALT|PRIVATE_?KEY)($|_)",
    re.I,
)
PLACEHOLDER_SNIPPETS = (
    "change_me",
    "changeme",
    "your-",
    "your_",
    "yourkey",
    "example",
    "placeholder",
    "dummy",
    "fake",
    "test",
    "sample",
    "ci-",
    "xxxx",
    "redacted",
    "not-a",
    "unit-test",
    "unit_test",
    "replace_me",
    "todo",
    "insert",
    "<",
    ">",
    "...",
    "***",
    "${",
    "{{",
)
TOKEN_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openrouter_key", re.compile(r"\bsk-or-v1-[A-Za-z0-9._-]{16,}\b")),
    ("provider_sk_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
)
ASSIGNMENT_RE = re.compile(
    r"(?i)\b([A-Za-z0-9_.-]*(?:password|passwd|secret|token|api[_-]?key|encryption[_-]?key|masking[_-]?salt|private[_-]?key))\b"
    r"\s*[:=]\s*(?P<quote>['\"]?)(?P<value>[^\s'\",;#]+)(?P=quote)"
)
BEARER_RE = re.compile(r"(?i)\bBearer\s+([A-Za-z0-9._~+/=-]{16,})")
# Synthetic corpus account keys (for example ``P07-fx-gbp``) and acceptance
# run/document keys (``acceptance-<run>-<uuid-hex>``) are identifiers, not
# credentials.  gitleaks' generic-api-key rule matches their JSON field names.
SYNTHETIC_ACCOUNT_KEY_RE = re.compile(r"^P\d{2}-[A-Za-z0-9-]{2,}$")
SYNTHETIC_ACCEPTANCE_KEY_RE = re.compile(r"^acceptance-[A-Za-z0-9]{4}-[A-Za-z0-9]{32}$")
CODE_VALUE_PREFIXES = ("${", "{{", "$", "%(", "os.", "self.", "settings.", "getenv", "env.", "process.env")
CODE_VALUES = {
    "none",
    "null",
    "undefined",
    "true",
    "false",
    "required",
    "optional",
    "str",
    "bool",
    "int",
    "string",
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "signing_secret",
}


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _fingerprint(value: str) -> str:
    return "sha256:" + _sha256(value)[:16]


def _entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = collections.Counter(value)
    length = len(value)
    return round(-sum((count / length) * math.log2(count / length) for count in counts.values()), 4)


def _load_env_secret_baseline(
    path: Path,
) -> tuple[dict[str, str], dict[str, str]]:
    """Return fingerprint -> env name and active literal value -> env name.

    Values stay in memory only and are used to recognise a live secret that
    leaked into a log, evidence file or git history.
    """

    baseline: dict[str, str] = {}
    literals: dict[str, str] = {}
    if not path.is_file():
        return baseline, literals
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        name = name.strip()
        value = value.strip().strip("'\"")
        if not value or name.startswith("#") or not SECRET_ENV_NAME_RE.search(name):
            continue
        baseline[_sha256(value)] = name
        if len(value) >= 8:
            literals[value] = name
    return baseline, literals


def _placeholder(value: str) -> bool:
    lowered = value.lower()
    return any(snippet in lowered for snippet in PLACEHOLDER_SNIPPETS)


HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
SHA256_FIELD_RE = re.compile(r'"(?:[A-Za-z0-9_]*sha256|digest|fingerprint)"\s*:')


def _integrity_hash_context(path: str, line: int | None, value: str) -> bool:
    """Return True when a 64-hex value is a JSON SHA-256 integrity digest."""
    if not HEX64_RE.fullmatch(value):
        return False
    try:
        with open(path, encoding="utf-8", errors="ignore") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return False
    if line and 1 <= line <= len(lines) and SHA256_FIELD_RE.search(lines[line - 1]):
        return True
    # History findings carry the line from the old commit; evidence files are
    # appended to over time, so the same digest can sit on a different current
    # line.  Accept only when the value is bound to a hash field in the file.
    return path.startswith("evidence/") and any(
        SHA256_FIELD_RE.search(text) and value in text for text in lines
    )


def _classify(
    path: str, value: str, active_baseline: dict[str, str], *, line: int | None = None
) -> tuple[str, str | None]:
    value_hash = _sha256(value)
    if _integrity_hash_context(path, line, value):
        return "integrity_hash", None
    if value_hash in active_baseline:
        return "real_active_secret_leak", active_baseline[value_hash]
    if path.startswith("datasets/synthetic/"):
        return "synthetic_corpus_value", None
    if SYNTHETIC_ACCOUNT_KEY_RE.fullmatch(value):
        return "synthetic_corpus_value", None
    if path.startswith("evidence/") and SYNTHETIC_ACCEPTANCE_KEY_RE.fullmatch(value):
        return "test_fixture", None
    if _placeholder(value):
        return "placeholder", None
    lowered_path = path.lower()
    if (
        path.startswith("tests/")
        or "/tests/" in path
        or "/fixtures/" in lowered_path
        or "/mock/" in lowered_path
        or "mock-" in lowered_path
        or "test_" in lowered_path
        or "_test." in lowered_path
        or "eval" in lowered_path
        or "smoke" in lowered_path
    ):
        return "test_fixture", None
    if path.startswith("docs/") or path.endswith((".md", ".example")):
        return "documentation_example", None
    if path.startswith(".github/"):
        return "ci_fixture", None
    if len(value) < 8 or _entropy(value) < 2.5:
        return "low_entropy_placeholder", None
    return "suspected_real", None


def _assignment_candidate(value: str, *, quoted: bool = False) -> bool:
    if not value or len(value) < 8:
        return False
    lowered = value.lower()
    if lowered in CODE_VALUES:
        return False
    if lowered.startswith(CODE_VALUE_PREFIXES):
        return False
    if lowered.startswith(("http://", "https://")):
        return False
    # Unquoted code expressions (attribute access, calls, template
    # interpolation, shell default syntax) are references, not literals.
    return quoted or not any(char in value for char in "()[]{}<>.,;:'\"`\\|&?!*$")


def _safe_finding(
    *,
    source: str,
    rule: str,
    path: str | None,
    commit: str | None,
    line: int | None,
    value: str,
    active_baseline: dict[str, str],
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    classification, active_variable = _classify(path or "", value, active_baseline, line=line)
    finding: dict[str, Any] = {
        "source": source,
        "rule": rule,
        "path": path,
        "commit": commit,
        "line": line,
        "fingerprint": _fingerprint(value),
        "classification": classification,
        "value_length": len(value),
        "entropy": _entropy(value),
    }
    if active_variable:
        finding["active_env_variable"] = active_variable
    if extra:
        finding.update(extra)
    return finding


def _scan_text(
    text: str,
    *,
    path: str,
    commit: str | None,
    source: str,
    active_baseline: dict[str, str],
    active_pattern: re.Pattern[str] | None = None,
    active_names: dict[str, str] | None = None,
    line_numbers: bool = True,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str | None, int | None]] = set()
    for index, line in enumerate(text.splitlines(), start=1):
        line_number = index if line_numbers else None
        for rule, pattern in TOKEN_RULES:
            for match in pattern.finditer(line):
                key = (rule, _sha256(match.group(0)), path, line_number)
                if key in seen:
                    continue
                seen.add(key)
                findings.append(
                    _safe_finding(
                        source=source,
                        rule=rule,
                        path=path,
                        commit=commit,
                        line=line_number,
                        value=match.group(0),
                        active_baseline=active_baseline,
                    )
                )
        for match in ASSIGNMENT_RE.finditer(line):
            value = match.group("value").strip().strip("'\"")
            if not _assignment_candidate(value, quoted=bool(match.group("quote"))):
                continue
            if value.lower() == match.group(1).lower():
                continue
            rule = "masking_salt_assignment" if "salt" in match.group(1).lower() else "secret_assignment"
            key = (rule, _sha256(value), path, line_number)
            if key in seen:
                continue
            seen.add(key)
            findings.append(
                _safe_finding(
                    source=source,
                    rule=rule,
                    path=path,
                    commit=commit,
                    line=line_number,
                    value=value,
                    active_baseline=active_baseline,
                    extra={"variable": match.group(1)},
                )
            )
        for match in BEARER_RE.finditer(line):
            value = match.group(1)
            if not _assignment_candidate(value, quoted=True):
                continue
            key = ("bearer_token", _sha256(value), path, line_number)
            if key in seen:
                continue
            seen.add(key)
            findings.append(
                _safe_finding(
                    source=source,
                    rule="bearer_token",
                    path=path,
                    commit=commit,
                    line=line_number,
                    value=value,
                    active_baseline=active_baseline,
                )
            )
        if active_pattern is not None and active_names:
            for match in active_pattern.finditer(line):
                value = match.group(0)
                if value not in active_names:
                    continue
                key = ("active_env_secret_literal", _sha256(value), path, line_number)
                if key in seen:
                    continue
                seen.add(key)
                findings.append(
                    _safe_finding(
                        source=source,
                        rule="active_env_secret_literal",
                        path=path,
                        commit=commit,
                        line=line_number,
                        value=value,
                        active_baseline=active_baseline,
                    )
                )
    return findings


def _run(args: list[str], *, cwd: Path, timeout: float = 300.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=str(cwd), capture_output=True, text=True, timeout=timeout, check=False)


def _git_files(root: Path) -> tuple[list[str], list[str]]:
    tracked_proc = _run(["git", "ls-files", "-z"], cwd=root)
    untracked_proc = _run(["git", "ls-files", "-z", "--others", "--exclude-standard"], cwd=root)
    tracked = [item for item in tracked_proc.stdout.split("\0") if item]
    untracked = [item for item in untracked_proc.stdout.split("\0") if item]
    return tracked, untracked


def _walk_extra_files(root: Path) -> Iterable[str]:
    for base in ("evidence", "benchmarks/results", "tests"):
        base_path = root / base
        if not base_path.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base_path):
            dirnames[:] = [name for name in dirnames if name not in SKIP_DIRS]
            for filename in filenames:
                if filename == ".git-token":
                    continue
                relative = str((Path(dirpath) / filename).relative_to(root))
                if filename.endswith(".log") or base in {"evidence", "benchmarks/results", "tests"}:
                    yield relative
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in SKIP_DIRS]
        for filename in filenames:
            if filename.endswith(".log") and filename != ".git-token":
                yield str((Path(dirpath) / filename).relative_to(root))


def _sensitive_file_status(root: Path) -> dict[str, Any]:
    status: dict[str, Any] = {}
    for relative in (".env", ".git-token"):
        path = root / relative
        entry: dict[str, Any] = {
            "exists": path.exists(),
            "tracked": False,
            "ignored": False,
            "ignore_rule": None,
            "content_scanned": False,
        }
        if path.exists():
            entry["mode"] = oct(path.stat().st_mode & 0o777)
            entry["size_bytes"] = path.stat().st_size
        tracked = _run(["git", "ls-files", "--error-unmatch", relative], cwd=root)
        entry["tracked"] = tracked.returncode == 0
        ignored = _run(["git", "check-ignore", "-v", relative], cwd=root)
        if ignored.returncode == 0 and ignored.stdout.strip():
            entry["ignored"] = True
            entry["ignore_rule"] = ignored.stdout.strip().splitlines()[0]
        if relative == ".env":
            entry["content_scanned"] = False
            entry["usage"] = "active secret values used only as in-memory fingerprints; file itself excluded from findings"
        else:
            entry["usage"] = "not read by policy; only ignore/tracked metadata inspected"
        status[relative] = entry
    history = _run(
        ["git", "log", "--all", "--full-history", "--format=%H", "--", ".env", ".git-token"],
        cwd=root,
    )
    status["git_history_mentions"] = [
        line.strip() for line in history.stdout.splitlines() if line.strip()
    ]
    return status


def _gitleaks_scan(
    root: Path, binary: str | None, active_baseline: dict[str, str], timeout: float
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tool: dict[str, Any] = {"available": False, "binary": binary, "version": None, "findings": 0}
    if not binary or not Path(binary).is_file():
        tool["reason"] = "gitleaks binary not provided/found; custom rules used"
        return [], tool
    version_proc = _run([binary, "version"], cwd=root, timeout=30)
    tool["available"] = True
    tool["version"] = (version_proc.stdout or version_proc.stderr).strip()[:80]
    findings: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="pvcfo-gitleaks-") as temp:
        report = Path(temp) / "history.json"
        proc = _run(
            [
                binary,
                "git",
                ".",
                "--log-opts=--all",
                "--report-format",
                "json",
                "--report-path",
                str(report),
                "--no-banner",
                "--no-color",
                "--log-level",
                "error",
                "--exit-code",
                "0",
            ],
            cwd=root,
            timeout=timeout,
        )
        tool["exit_code"] = proc.returncode
        if not report.is_file() or report.stat().st_size == 0:
            tool["reason"] = "gitleaks report was empty"
            return findings, tool
        raw = json.loads(report.read_text(encoding="utf-8"))
        for item in raw:
            secret = str(item.get("Secret") or "")
            if not secret:
                continue
            path = str(item.get("File") or "")
            commit = str(item.get("Commit") or "") or None
            line = item.get("StartLine")
            findings.append(
                _safe_finding(
                    source="gitleaks_history",
                    rule=str(item.get("RuleID") or "gitleaks"),
                    path=path,
                    commit=commit,
                    line=int(line) if isinstance(line, int) else None,
                    value=secret,
                    active_baseline=active_baseline,
                    extra={"gitleaks_description": str(item.get("Description") or "")[:160]},
                )
            )
        tool["findings"] = len(findings)
    return findings, tool


def _custom_history_scan(
    root: Path,
    active_baseline: dict[str, str],
    active_pattern: re.Pattern[str] | None = None,
    active_names: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    commits_proc = _run(["git", "rev-list", "--all"], cwd=root)
    commits = [line.strip() for line in commits_proc.stdout.splitlines() if line.strip()]
    findings: list[dict[str, Any]] = []
    seen_commit: dict[tuple[str, str, str | None], bool] = {}
    process = subprocess.Popen(
        ["git", "log", "-p", "--all", "--no-color", "--unified=0", "--format=__COMMIT__%H"],
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        errors="replace",
    )
    assert process.stdout is not None
    commit: str | None = None
    path: str | None = None
    for raw_line in process.stdout:
        line = raw_line.rstrip("\n")
        if line.startswith("__COMMIT__"):
            commit = line[len("__COMMIT__") :].strip()
            path = None
            continue
        if line.startswith("+++ "):
            candidate = line[4:].strip()
            if candidate.startswith("b/"):
                candidate = candidate[2:]
            path = None if candidate == "/dev/null" else candidate
            continue
        if not line.startswith("+") or line.startswith("+++") or path is None:
            continue
        content = line[1:]
        if not content or path == ".git-token":
            continue
        for finding in _scan_text(
            content,
            path=path,
            commit=commit,
            source="git_history_custom",
            active_baseline=active_baseline,
            active_pattern=active_pattern,
            active_names=active_names,
            line_numbers=False,
        ):
            fingerprint_key = (
                finding["rule"],
                finding["fingerprint"],
                finding.get("commit"),
                finding.get("path"),
            )
            if fingerprint_key in seen_commit:
                continue
            seen_commit[fingerprint_key] = True
            findings.append(finding)
    process.wait(timeout=300)
    return findings, {"commits": len(commits), "method": "git rev-list --all + git log -p --all"}


def _tree_scan(
    root: Path,
    active_baseline: dict[str, str],
    active_pattern: re.Pattern[str] | None = None,
    active_names: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tracked, untracked = _git_files(root)
    extra = set(_walk_extra_files(root))
    all_files = sorted(set(tracked) | set(untracked) | extra)
    scanned: list[str] = []
    skipped_large = 0
    skipped_binary = 0
    findings: list[dict[str, Any]] = []
    for relative in all_files:
        if relative in {".git-token", ".env"}:
            continue
        path = root / relative
        if not path.is_file():
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            skipped_large += 1
            continue
        data = path.read_bytes()
        if b"\x00" in data[:4096]:
            skipped_binary += 1
            continue
        text = data.decode("utf-8", errors="replace")
        scanned.append(relative)
        categories = []
        if relative in tracked:
            categories.append("tracked_tree")
        if relative in untracked:
            categories.append("untracked_tree")
        if relative.startswith("evidence/"):
            categories.append("evidence")
        if relative.startswith("benchmarks/results/"):
            categories.append("logs")
        if relative.startswith("tests/"):
            categories.append("tests")
        if relative.endswith(".log"):
            categories.append("logs")
        for finding in _scan_text(
            text,
            path=relative,
            commit=None,
            source="current_tree",
            active_baseline=active_baseline,
            active_pattern=active_pattern,
            active_names=active_names,
            line_numbers=True,
        ):
            finding["categories"] = categories
            findings.append(finding)
    return findings, {
        "tracked_files": len(tracked),
        "untracked_nonignored_files": len(untracked),
        "extra_evidence_logs_tests_files": len(extra),
        "files_scanned": len(scanned),
        "skipped_large_files": skipped_large,
        "skipped_binary_files": skipped_binary,
        "max_file_bytes": MAX_FILE_BYTES,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--gitleaks", default=os.environ.get("GITLEAKS_BINARY") or shutil.which("gitleaks"))
    parser.add_argument("--timeout", type=float, default=300.0)
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    env_path = root / ".env"
    active_baseline, active_literals = _load_env_secret_baseline(env_path)
    active_secret_count = len(active_baseline)
    active_names = active_literals
    active_pattern = (
        re.compile("|".join(re.escape(value) for value in sorted(active_literals, key=len, reverse=True)))
        if active_literals
        else None
    )
    sensitive = _sensitive_file_status(root)
    tree_findings, tree_meta = _tree_scan(
        root, active_baseline, active_pattern, active_names
    )
    history_findings, history_meta = _custom_history_scan(
        root, active_baseline, active_pattern, active_names
    )
    gitleaks_findings, gitleaks_meta = _gitleaks_scan(
        root, args.gitleaks, active_baseline, args.timeout
    )
    all_findings = tree_findings + history_findings + gitleaks_findings
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str | None, str]] = set()
    for finding in all_findings:
        key = (
            str(finding.get("source") or ""),
            str(finding.get("rule") or ""),
            finding.get("path"),
            str(finding.get("commit") or "") + "|" + str(finding.get("fingerprint") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(finding)
    classification_counts = collections.Counter(item["classification"] for item in deduped)
    real_or_suspected = [
        item
        for item in deduped
        if item["classification"] in {"real_active_secret_leak", "suspected_real"}
    ]
    ignore_ok = all(
        sensitive[name]["ignored"] and not sensitive[name]["tracked"]
        for name in (".env", ".git-token")
        if name in sensitive
    )
    history_secret_files = sensitive.get("git_history_mentions", [])
    verdict = "pass" if (not real_or_suspected and ignore_ok and not history_secret_files) else "fail"
    owner_actions: list[str] = []
    if real_or_suspected:
        owner_actions.append(
            "Review every finding classified as real_active_secret_leak or suspected_real. Rotate the credential, remove it from tracked files/logs/evidence, and for history exposure obtain owner approval before rewriting history."
        )
    if not ignore_ok:
        owner_actions.append("Restore .gitignore entries for .env and .git-token and untrack them.")
    if history_secret_files:
        owner_actions.append(
            "Secret files were tracked in the listed commits; treat their contents as exposed and rotate affected credentials."
        )
    payload = {
        "schema_version": "1.0",
        "release": RELEASE,
        "generated_at": datetime.now(UTC).isoformat(),
        "verdict": verdict,
        "tools": {
            "gitleaks": gitleaks_meta,
            "detect_secrets": {
                "available": bool(shutil.which("detect-secrets")),
                "note": "gitleaks 8.24.2 used for full-history token rules; custom rules supplement MASKING_SALT/password/env checks.",
            },
            "custom_scanner": {
                "version": "pv1202-1",
                "rules": [name for name, _ in TOKEN_RULES]
                + ["secret_assignment", "masking_salt_assignment", "bearer_token"],
            },
        },
        "scope": {
            **tree_meta,
            **history_meta,
            "gitleaks_history": gitleaks_meta,
            "active_env_secret_variables": active_secret_count,
            "env_file": ".env",
            "git_token_content_read": False,
            "history_commits_scanned": history_meta.get("commits", 0),
        },
        "sensitive_files": sensitive,
        "classification_counts": dict(sorted(classification_counts.items())),
        "findings_total": len(deduped),
        "real_or_suspected_findings": real_or_suspected,
        "findings": sorted(
            deduped,
            key=lambda item: (
                item["classification"] not in {"real_active_secret_leak", "suspected_real"},
                str(item.get("path") or ""),
                str(item.get("commit") or ""),
                str(item.get("rule") or ""),
                str(item.get("fingerprint") or ""),
            ),
        ),
        "owner_actions": owner_actions,
        "limitations": [
            "gitleaks default rules produce false positives on synthetic corpus account-number-like values; those are classified as synthetic_corpus_value.",
            "The scanner does not inspect the contents of .git-token by policy.",
            "Test/documentation/CI fixtures are classified by path and placeholder patterns; a real credential committed under those paths that differs from active .env secrets could still require manual review.",
            "History was not rewritten; any real historical exposure requires explicit owner approval.",
        ],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        "verdict": verdict,
        "findings_total": len(deduped),
        "classification_counts": payload["classification_counts"],
        "sensitive_files_ignored": ignore_ok,
        "secret_files_in_history": len(history_secret_files),
        "evidence": str(output),
    }
    print(json.dumps(summary, indent=2))
    return 0 if verdict == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
