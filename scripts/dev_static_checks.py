#!/usr/bin/env python3
"""Fast, dependency-light static checks used by CI and local development.

Checks:
* JSON Schemas and policy YAML parse; the policy registry points at real files.
* No obvious real credentials in tracked/untracked project files (``.env`` and
  generated/vendor directories are not scanned).
* n8n workflow exports contain only the allowed node types, disable execution
  payload persistence, contain no literal secrets, and match the generator.
* Egress allowlist defaults stay aligned with the policy destinations.

Usage:
    python scripts/dev_static_checks.py [--schemas] [--secrets] [--workflows] [--policies]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import n8n_workflows  # noqa: E402

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "dist",
    "build",
    "evidence",
    "playwright-report",
    "test-results",
}
SKIP_PATH_PARTS = ("benchmarks/results/", "datasets/synthetic/corpus_v1/")
TEXT_SUFFIXES = {
    ".py",
    ".md",
    ".yml",
    ".yaml",
    ".json",
    ".ts",
    ".tsx",
    ".js",
    ".mjs",
    ".sh",
    ".toml",
    ".txt",
    ".conf",
    ".env",
    ".example",
    ".cfg",
    ".ini",
    ".sql",
    ".html",
    ".css",
}
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("provider API key", re.compile(r"\bsk-[A-Za-z0-9_-]{24,}\b")),
    ("JWT / n8n API key", re.compile(r"\beyJhbGciOi[A-Za-z0-9_-]{12,}")),
    ("GitHub token", re.compile(r"\bghp_[A-Za-z0-9]{30,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
]
SECRET_ALLOWLIST_HINTS = ("change_me", "example", "placeholder", "your-", "xxxx", "<redacted>")


def redact_secret_values(message: str) -> str:
    """Defence in depth: never echo a provider-token-shaped value in CI output."""
    redacted = message
    for _, pattern in SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


class CheckResult:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.passed = 0

    def ok(self, message: str) -> None:
        self.passed += 1
        print(f"PASS {message}")

    def fail(self, message: str) -> None:
        self.failures.append(message)
        print(f"FAIL {redact_secret_values(message)}")


def _project_files() -> list[Path]:
    try:
        proc = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        files = proc.stdout.splitlines() if proc.returncode == 0 and proc.stdout else []
    except OSError:
        files = []
    if not files:
        files = [
            str(path.relative_to(REPO_ROOT))
            for path in REPO_ROOT.rglob("*")
            if path.is_file()
        ]
    result: list[Path] = []
    for rel in files:
        if not rel or rel.endswith(".env") or rel.startswith(".env.") and rel != ".env.example":
            continue
        parts = set(Path(rel).parts)
        if parts & SKIP_DIRS:
            continue
        if any(part in rel for part in SKIP_PATH_PARTS):
            continue
        path = REPO_ROOT / rel
        if not path.is_file():
            continue
        if path.name in {"package-lock.json", "pnpm-lock.yaml", "poetry.lock"}:
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES and not path.name.startswith("Dockerfile"):
            continue
        result.append(path)
    return result


def check_schemas(result: CheckResult) -> None:
    schema_dir = REPO_ROOT / "schemas"
    count = 0
    for path in sorted(schema_dir.glob("*.json")):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            result.fail(f"schema {path.name} is not valid JSON: {exc}")
            continue
        count += 1
    if count:
        result.ok(f"{count} JSON schema file(s) parse")
    else:
        result.fail("no JSON schema files found in schemas/")


def check_policies(result: CheckResult) -> None:
    try:
        import yaml
    except ImportError:
        result.fail("PyYAML is not installed; cannot validate policies")
        return
    policy_dir = REPO_ROOT / "policies"
    registry_path = policy_dir / "registry.yaml"
    try:
        registry = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        result.fail(f"policies/registry.yaml is invalid: {exc}")
        return
    entries = registry.get("policies", []) if isinstance(registry, dict) else []
    if not isinstance(entries, list) or not entries:
        result.fail("policies/registry.yaml has no policies list")
        return
    for item in entries:
        filename = item.get("file") if isinstance(item, dict) else None
        if not filename or not (policy_dir / filename).is_file():
            result.fail(f"registry references missing policy file: {filename!r}")
            continue
        try:
            policy = yaml.safe_load((policy_dir / filename).read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            result.fail(f"policy {filename} is invalid YAML: {exc}")
            continue
        if not isinstance(policy, dict) or "destinations" not in policy:
            result.fail(f"policy {filename} has no destinations section")
        else:
            destinations = policy.get("destinations") or []
            hosts = {str(d.get("host", "")).lower() for d in destinations if isinstance(d, dict)}
            if not hosts:
                result.fail(f"policy {filename} has no destination hosts")
    result.ok(f"policy registry and {len(entries)} policy file(s) parse")


def check_secrets(result: CheckResult) -> None:
    findings = 0
    scanned = 0
    for path in _project_files():
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        scanned += 1
        for line_number, line in enumerate(text.splitlines(), start=1):
            lowered = line.lower()
            if any(hint in lowered for hint in SECRET_ALLOWLIST_HINTS):
                continue
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    findings += 1
                    result.fail(f"possible secret ({label}) in {path.relative_to(REPO_ROOT)}:{line_number}")
    if findings == 0:
        result.ok(f"secret scan clean across {scanned} text file(s)")


def _policy_destination_hosts() -> set[str]:
    try:
        import yaml
    except ImportError:
        return set()
    hosts: set[str] = set()
    policy_dir = REPO_ROOT / "policies"
    for path in sorted(policy_dir.glob("*.yaml")):
        try:
            policy = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        if not isinstance(policy, dict):
            continue
        for destination in policy.get("destinations") or []:
            if not isinstance(destination, dict):
                continue
            if str(destination.get("provider", "")).lower() == "mock":
                continue
            host = str(destination.get("host", "")).strip().lower()
            if host:
                hosts.add(host)
    return hosts


def check_workflows(result: CheckResult) -> None:
    output_dir = REPO_ROOT / "workflows" / "n8n"
    for key in ("a", "c"):
        filename, builder = n8n_workflows.WORKFLOWS[key]
        path = output_dir / filename
        if not path.is_file():
            result.fail(f"missing workflow export workflows/n8n/{filename}")
            continue
        try:
            exported = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            result.fail(f"workflow {filename} is not valid JSON: {exc}")
            continue
        problems = n8n_workflows.validate_workflow(exported)
        if problems:
            result.fail(f"workflow {filename}: {'; '.join(problems)}")
            continue
        if n8n_workflows.dumps(builder()) != path.read_text(encoding="utf-8"):
            result.fail(f"workflow {filename} is stale; run scripts/n8n_workflows.py")
            continue
        result.ok(f"workflow export {filename} is valid, sanitized and up to date")


def check_egress_alignment(result: CheckResult) -> None:
    policy_hosts = _policy_destination_hosts()
    proxy_text = (REPO_ROOT / "infra" / "egress-proxy" / "proxy.py").read_text(encoding="utf-8")
    match = re.search(r'DEFAULT_ALLOWLIST\s*=\s*"([^"]+)"', proxy_text)
    default_hosts = (
        {part.strip().lower() for part in match.group(1).split(",") if part.strip()} if match else set()
    )
    compose_text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    compose_defaults = set(
        re.findall(r"PVC_FO_EGRESS_ALLOWLIST:\s*\$\{PVC_FO_EGRESS_ALLOWLIST:-([^}]+)\}", compose_text)
    )
    example_text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    example_match = re.search(r"^PVC_FO_EGRESS_ALLOWLIST=(.+)$", example_text, re.MULTILINE)
    example_hosts = (
        {part.strip().lower() for part in example_match.group(1).split(",") if part.strip()}
        if example_match
        else set()
    )
    problems: list[str] = []
    if not policy_hosts:
        problems.append("no non-mock policy destination hosts found")
    if default_hosts != policy_hosts:
        problems.append(
            f"egress proxy default allowlist {sorted(default_hosts)} != policy hosts {sorted(policy_hosts)}"
        )
    if compose_defaults != {",".join(sorted(default_hosts))}:
        problems.append(f"compose egress allowlist defaults {sorted(compose_defaults)} are not aligned with policies")
    if example_hosts != policy_hosts:
        problems.append(f".env.example egress allowlist {sorted(example_hosts)} is not aligned with policies")
    if problems:
        for problem in problems:
            result.fail(problem)
        return
    result.ok(f"egress allowlist aligned with policy hosts: {', '.join(sorted(policy_hosts))}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--schemas", action="store_true")
    parser.add_argument("--secrets", action="store_true")
    parser.add_argument("--workflows", action="store_true")
    parser.add_argument("--policies", action="store_true")
    args = parser.parse_args(argv)
    selected = any([args.schemas, args.secrets, args.workflows, args.policies])
    result = CheckResult()
    if not selected or args.schemas:
        check_schemas(result)
    if not selected or args.policies:
        check_policies(result)
        check_egress_alignment(result)
    if not selected or args.secrets:
        check_secrets(result)
    if not selected or args.workflows:
        check_workflows(result)
    print(f"summary: {result.passed} passed, {len(result.failures)} failed")
    return 1 if result.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
