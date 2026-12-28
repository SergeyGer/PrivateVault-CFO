#!/usr/bin/env python3
"""Collect release provenance for a target commit/release.

The tool records:

* git commit, branch, worktree status and the target commit;
* SHA-256 of the tested runtime/tooling/fixture files and a comparison with
  the committed blobs (git blob SHA-1 and content SHA-256);
* clean-checkout report (optionally invoked with ``--run-clean-checkout``);
* Docker container/image IDs, repo tags/digests and the package version of
  the running API services;
* Ollama model names/digests, including the four models used by Arm E/RAG;
* policy, schema, prompt, risk-threshold and benchmark/live configuration
  hashes (``.env.example`` keys only, never values);
* preserved rc.3 live-cloud evidence hashes and an equivalence check against
  the rc.3 release commit, so rc.3 A-D/F repeats can be reused for rc.4 only
  when the reviewed source/policy/fixture equivalence holds;
* skipped-test explanations (rc.3 baseline: unit 1, integration 3; any rc.4
  skips are compared against that baseline).

The report is written under ``evidence/<release>/provenance/`` by default.
It never initiates a paid cloud call or modifies frozen evidence.

Examples::

    # Final run after the rc.4 commit, after rebuilding the rc.4 images:
    .venv/bin/python scripts/collect_release_provenance.py \
        --release v1.0.0-rc.4 --run-clean-checkout --strict

    # Dry run to a temporary directory (does not create a release report):
    .venv/bin/python scripts/collect_release_provenance.py \
        --release v1.0.0-rc.4 --output-dir /tmp/pvcfo-provenance --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RELEASE = "v1.0.0-rc.4"
SUITE_ORDER = ("lint", "static", "unit", "integration", "security", "e2e", "benchmark")
EVIDENCE_SUITES = (*SUITE_ORDER, "acceptance", "arm-e", "reasoning", "benchmark-repeats", "rag-hard")
SCOPE_PREFIXES = (
    "pvcfo/",
    "services/",
    "apps/web/src/",
    "apps/web/public/",
    "workflows/",
    "policies/",
    "schemas/",
    "datasets/synthetic/",
    "scripts/",
    "infra/",
    "tests/",
    ".github/workflows/",
)
SCOPE_EXACT = {
    "apps/web/package.json",
    "apps/web/package-lock.json",
    "apps/web/index.html",
    "apps/web/tsconfig.json",
    "apps/web/vite.config.ts",
    "docker-compose.yml",
    "docker-compose.demo.yml",
    "docker-compose.hybrid.yml",
    "docker-compose.test.yml",
    "pyproject.toml",
    ".env.example",
    ".dockerignore",
    "Makefile",
}
LIVE_ADF_PREFIXES = (
    "pvcfo/",
    "datasets/synthetic/corpus_v1/",
)
LIVE_ADF_EXACT = {
    "policies/strict_hybrid.yaml",
    "policies/controlled_hybrid.yaml",
    "policies/registry.yaml",
    "schemas/outbound_strict_hybrid.schema.json",
    "schemas/outbound_controlled_hybrid.schema.json",
    "schemas/cloud_proposal.schema.json",
    "scripts/run_live_benchmark.py",
    "scripts/aggregate_live_repeats.py",
    "scripts/reconcile_openrouter_usage.py",
}
LIVE_ADF_EXCLUDES = {"pvcfo/benchmark/arm_e.py"}
REASONING_PREFIXES = ("pvcfo/benchmark/reasoning.py", "scripts/run_reasoning_benchmark.py", "datasets/synthetic/reasoning_v1/")
ARM_E_FILES = ("pvcfo/benchmark/arm_e.py", "scripts/run_arm_e.py")
REVIEWED_RELEASE_CHANGES = {
    "pvcfo/rag/retrieval.py": {
        "sha256": "e265f4d9825ec9c8aab4821ac13b3a3d3959f2e72f7bde67bb99c1ff8ab56248",
        "reviewed_at": "2026-12-24",
        "reason": (
            "rc.4 adds optional query_vector/source fields to search_hybrid_reranked; "
            "the default live A-D/F path does not pass query_vector and proposal/evidence "
            "scoring does not consume source. Reviewed by the benchmark-methodology/"
            "provenance workstream; no change to the default request, prompt or scoring path."
        ),
    },
    "pvcfo/rag/gate.py": {
        "sha256": "d2d31a4fbb4ce8197483274b4f1124e6f71b53d7717737774c9de002819612c5",
        "reviewed_at": "2026-12-24",
        "reason": (
            "RAG-HARD-01 deterministic evidence gate added in rc.4. It is invoked only for "
            "questions classified as evidence_retrieval; all 120 frozen advisory questions "
            "classify to their six typed intents, so the live A-D/F typed-answer path does "
            "not enter this module. Reviewed by the benchmark-methodology/provenance "
            "workstream; hash pinned so later edits require review."
        ),
    },
    "pvcfo/advisor/service.py": {
        "sha256": "6779c3102f2e29dfd3ba951da3f49d5d114b35ec3f71aea0a55ea6c26205e53f",
        "reviewed_at": "2026-12-24",
        "reason": (
            "rc.4 splits retrieve_evidence into the legacy typed-advisory path and a "
            "deterministic evidence gate for evidence_retrieval questions. The six typed "
            "advisory intents (all 120 test tasks) take the legacy path; numeric answer and "
            "legacy evidence collection are unchanged. Reviewed by the benchmark-methodology/"
            "provenance workstream; hash pinned so later edits require review."
        ),
    },
    "pvcfo/api/routes/rag.py": {
        "sha256": "d70e15a68e906493669c817d78c1dfd49de5af5fb021996ca9e3405512c17425",
        "reviewed_at": "2026-12-24",
        "reason": (
            "rc.4 adds /v1/rag/answer using the deterministic gate. The isolated live A-D/F "
            "runner does not call the API route. Reviewed by the benchmark-methodology/"
            "provenance workstream; hash pinned so later edits require review."
        ),
    },
    "pvcfo/benchmark/rag_hard.py": {
        "sha256": "63d7b47f954217d14758f1da93ec427762dbc30acc23580df2ecb2971681a8ef",
        "reviewed_at": "2026-12-24",
        "reason": (
            "New RAG-HARD-01 held-out evaluation helper added in rc.4. It imports live "
            "helpers but live.py/harness.py do not import it, so its presence does not alter "
            "the A-D/F run path. Reviewed by the benchmark-methodology/provenance workstream; "
            "hash pinned so later edits require review."
        ),
    },
}
REQUIRED_MODELS = {
    "qwen2.5:3b-instruct-q4_K_M": {
        "role": "Arm E dev-selected/held-out model and rc.3 reasoning run",
        "digest": "357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b",
    },
    "qwen3:4b-instruct-2507": {
        "role": "Arm E dev-pilot candidate",
        "digest": "835c4e71a3ac9703263e9209e1a3484824acda01e6882257ac90409ea3d0b829",
    },
    "qwen2.5:7b-instruct-q4_K_M": {
        "role": "Arm E 7B dev pilot",
        "digest": "eb180556ed65346a0245c93a23fccc0e772d0631ad1e252cae6cb06196ca8538",
    },
    "bge-m3:latest": {
        "role": "RAG extended retrieval embeddings",
        "digest": "7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab",
    },
}
PROMPT_CODE = r'''
import hashlib
import json

from pvcfo.benchmark import live, reasoning
from pvcfo.gateway import validation

def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

print(json.dumps({
    "live": {
        "model": live.MODEL,
        "model_allowlist": list(live.MODEL_ALLOWLIST),
        "provider_allowlist": list(live.PROVIDER_ALLOWLIST),
        "local_model": live.LOCAL_MODEL,
        "local_base_url": live.LOCAL_BASE_URL,
        "routing": live.ROUTING,
        "temperature": live.TEMPERATURE,
        "seed": live.SEED,
        "max_output_tokens": live.MAX_OUTPUT_TOKENS,
        "prompt_template_version": live.PROMPT_TEMPLATE_VERSION,
        "user_template_version": live.USER_TEMPLATE_VERSION,
        "system_prompt_sha256": digest(live.SYSTEM_PROMPT),
        "system_prompt_chars": len(live.SYSTEM_PROMPT),
    },
    "reasoning": {
        "system_prompt_sha256": digest(reasoning.SYSTEM_PROMPT),
        "system_prompt_chars": len(reasoning.SYSTEM_PROMPT),
    },
    "gateway_validation": {
        "system_prompt_sha256": digest(validation.SYSTEM_PROMPT),
        "system_prompt_chars": len(validation.SYSTEM_PROMPT),
    },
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


def _canonical_json_sha256(payload: Any) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return _sha256_bytes(text.encode("utf-8"))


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


def _expected_version(release: str) -> str:
    match = re.fullmatch(r"v?(\d+\.\d+\.\d+)-rc\.(\d+)", release.strip())
    if match:
        return f"{match.group(1)}rc{match.group(2)}"
    match = re.fullmatch(r"v?(\d+\.\d+\.\d+)", release.strip())
    return match.group(1) if match else release.strip().removeprefix("v")


def _release_forms(release: str) -> tuple[str, str]:
    version = _expected_version(release)
    label = f"v{release.strip().lstrip('v')}"
    if re.fullmatch(r"\d+\.\d+\.\d+rc\d+", version):
        base, rc = version.rsplit("rc", 1)
        label = f"v{base}-rc.{rc}"
    return label, version


def _normalize_release_text(data: bytes, current_release: str, reference_release: str) -> bytes | None:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    current_label, current_version = _release_forms(current_release)
    reference_label, reference_version = _release_forms(reference_release)
    text = text.replace(current_label, reference_label).replace(current_version, reference_version)
    return text.encode("utf-8")


def _is_scope_path(path: str) -> bool:
    return path in SCOPE_EXACT or path.startswith(SCOPE_PREFIXES)


def _category(path: str) -> str:
    if path.startswith("pvcfo/"):
        return "runtime_pkg"
    if path.startswith("services/"):
        return "runtime_services"
    if path.startswith("apps/web/"):
        return "runtime_web"
    if path.startswith("workflows/"):
        return "workflow"
    if path.startswith(("policies/", "schemas/")):
        return "policy_schema"
    if path.startswith("datasets/"):
        return "fixture"
    if path.startswith("tests/"):
        return "tests"
    if path.startswith(("scripts/", "infra/")):
        return "tooling"
    if path.startswith(".github/"):
        return "ci"
    return "build_config"


def _is_live_adf_path(path: str) -> bool:
    if path in LIVE_ADF_EXCLUDES:
        return False
    return path in LIVE_ADF_EXACT or path.startswith(LIVE_ADF_PREFIXES)


def _is_reasoning_path(path: str) -> bool:
    return path in REASONING_PREFIXES or path.startswith(REASONING_PREFIXES)


def _git_ls_tree_entries(repo: Path, commit: str) -> dict[str, dict[str, str]]:
    proc = subprocess.run(
        ["git", "ls-tree", "-r", "-z", "--full-tree", commit],
        cwd=repo,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git ls-tree {commit} failed: {proc.stderr.decode(errors='replace')}")
    entries: dict[str, dict[str, str]] = {}
    for chunk in proc.stdout.split(b"\0"):
        if not chunk:
            continue
        try:
            meta, raw_path = chunk.split(b"\t", 1)
            mode, kind, sha = meta.decode("ascii").split()
        except ValueError:
            continue
        if kind != "blob":
            continue
        entries[raw_path.decode("utf-8", errors="replace")] = {"mode": mode, "sha1": sha}
    return entries


def _git_blob_sha256_map(repo: Path, sha1s: set[str]) -> dict[str, str | None]:
    unique = sorted(sha1s)
    if not unique:
        return {}
    payload = "".join(f"{sha}\n" for sha in unique).encode("ascii")
    proc = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=repo,
        input=payload,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git cat-file --batch failed: {proc.stderr.decode(errors='replace')}")
    reader = io.BytesIO(proc.stdout)
    result: dict[str, str | None] = {}
    for sha in unique:
        header = reader.readline().decode("ascii", errors="replace").strip()
        parts = header.split()
        if len(parts) != 3 or parts[1] != "blob":
            result[sha] = None
            continue
        try:
            size = int(parts[2])
        except ValueError:
            result[sha] = None
            continue
        content = reader.read(size)
        reader.read(1)
        result[sha] = _sha256_bytes(content)
    return result


def _git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def _read_worktree_bytes(repo: Path, relative: str, mode: str | None = None) -> bytes | None:
    path = repo / relative
    try:
        if mode == "120000":
            return os.readlink(path).encode("utf-8")
        return path.read_bytes()
    except OSError:
        return None


def _git_path_set(repo: Path, *args: str) -> set[str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return set()
    return {
        item.decode("utf-8", errors="replace")
        for item in proc.stdout.split(b"\0")
        if item
    }


def _current_scope_paths(repo: Path, target_commit: str) -> tuple[set[str], set[str], set[str]]:
    tracked = _git_path_set(repo, "ls-files", "-z")
    untracked = _git_path_set(repo, "ls-files", "--others", "--exclude-standard", "-z")
    target_entries = _git_ls_tree_entries(repo, target_commit)
    target_scope = {path for path in target_entries if _is_scope_path(path)}
    current_scope = {path for path in tracked | untracked if _is_scope_path(path)}
    return current_scope, untracked, target_scope


def _collect_tested_files(
    repo: Path,
    target_commit: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    target_entries = _git_ls_tree_entries(repo, target_commit)
    target_scope = {path: entry for path, entry in target_entries.items() if _is_scope_path(path)}
    tracked = _git_path_set(repo, "ls-files", "-z")
    untracked_all = _git_path_set(repo, "ls-files", "--others", "--exclude-standard", "-z")
    current_scope = {path for path in tracked | untracked_all if _is_scope_path(path)}
    current_untracked_scope = {path for path in untracked_all if _is_scope_path(path)}
    committed_sha = _git_blob_sha256_map(repo, {entry["sha1"] for entry in target_scope.values()})
    records: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    modified: list[str] = []
    missing: list[str] = []
    extra: list[str] = []
    for path in sorted(current_scope | set(target_scope)):
        target_entry = target_scope.get(path)
        current_bytes = _read_worktree_bytes(repo, path, target_entry["mode"] if target_entry else None)
        record: dict[str, Any] = {
            "path": path,
            "category": _category(path),
            "target_commit": target_commit,
            "target_mode": target_entry["mode"] if target_entry else None,
            "target_blob_sha1": target_entry["sha1"] if target_entry else None,
            "target_sha256": committed_sha.get(target_entry["sha1"]) if target_entry else None,
            "worktree_sha256": _sha256_bytes(current_bytes) if current_bytes is not None else None,
            "worktree_blob_sha1": _git_blob_sha1(current_bytes)
            if current_bytes is not None
            else None,
            "in_target": target_entry is not None,
            "in_worktree": current_bytes is not None,
        }
        if target_entry is None:
            if current_bytes is None:
                continue
            record["status"] = "extra"
            extra.append(path)
            mismatches.append(record)
        elif current_bytes is None:
            record["status"] = "missing"
            missing.append(path)
            mismatches.append(record)
        elif (
            record["worktree_blob_sha1"] == record["target_blob_sha1"]
            and record["worktree_sha256"] == record["target_sha256"]
        ):
            record["status"] = "match"
        else:
            record["status"] = "modified"
            modified.append(path)
            mismatches.append(record)
        records.append(record)
    counts = Counter(record["status"] for record in records)
    by_category: dict[str, dict[str, int]] = {}
    for record in records:
        bucket = by_category.setdefault(record["category"], Counter())
        bucket[record["status"]] += 1
    payload = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "target_commit": target_commit,
        "scope": {
            "prefixes": list(SCOPE_PREFIXES),
            "exact": sorted(SCOPE_EXACT),
        },
        "counts": {
            "total": len(records),
            "match": counts.get("match", 0),
            "modified": len(modified),
            "missing": len(missing),
            "extra": len(extra),
            "untracked_runtime": len(current_untracked_scope - set(target_scope)),
            "by_category": {key: dict(value) for key, value in sorted(by_category.items())},
        },
        "tested_equals_committed": not (modified or missing or extra),
        "mismatches": mismatches,
        "modified_paths": modified,
        "missing_paths": missing,
        "extra_paths": extra,
        "untracked_runtime_paths": sorted(current_untracked_scope - set(target_scope)),
        "files": records,
    }
    summary = {
        "total": len(records),
        "match": counts.get("match", 0),
        "modified": len(modified),
        "missing": len(missing),
        "extra": len(extra),
        "untracked_runtime": len(current_untracked_scope - set(target_scope)),
        "by_category": {key: dict(value) for key, value in sorted(by_category.items())},
    }
    return payload, summary


def _parse_porcelain_z(data: bytes) -> list[dict[str, str]]:
    tokens = data.split(b"\0")
    entries: list[dict[str, str]] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        text = token.decode("utf-8", errors="replace")
        if len(text) < 4:
            continue
        status = text[:2]
        path = text[3:]
        entry = {"status": status, "path": path}
        if "R" in status or "C" in status:
            if index < len(tokens) and tokens[index]:
                entry["orig_path"] = tokens[index].decode("utf-8", errors="replace")
                index += 1
        entries.append(entry)
    return entries


def _collect_git_and_clean(
    repo: Path,
    target_commit: str,
    *,
    output_dir: Path,
    allowed_extra: list[str],
) -> dict[str, Any]:
    head = _git(repo, "rev-parse", "HEAD").stdout.strip()
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    show = _git(repo, "show", "-s", "--format=%H%x00%an%x00%ae%x00%aI%x00%s", target_commit)
    fields = show.stdout.rstrip("\n").split("\x00")
    commit_meta = {
        "commit": fields[0] if fields else target_commit,
        "author_name": fields[1] if len(fields) > 1 else None,
        "author_email": fields[2] if len(fields) > 2 else None,
        "author_date": fields[3] if len(fields) > 3 else None,
        "subject": fields[4] if len(fields) > 4 else None,
    }
    status_proc = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        cwd=repo,
        capture_output=True,
        check=False,
    )
    entries = _parse_porcelain_z(status_proc.stdout)
    relative_output = None
    if output_dir.resolve().is_relative_to(repo.resolve()):
        relative_output = output_dir.resolve().relative_to(repo.resolve()).as_posix().rstrip("/") + "/"
    allowed = []
    for item in allowed_extra:
        cleaned = item.strip().rstrip("/")
        if cleaned:
            allowed.append(cleaned + "/")
    if relative_output:
        allowed.append(relative_output)
    allowed = sorted(set(allowed))
    dirty: list[dict[str, Any]] = []
    for entry in entries:
        paths = [entry.get("path", ""), entry.get("orig_path", "")]
        is_allowed = any(
            any(path == prefix.rstrip("/") or path.startswith(prefix) for path in paths)
            for prefix in allowed
        )
        dirty.append({**entry, "allowed": is_allowed})
    unallowed = [entry for entry in dirty if not entry["allowed"]]
    return {
        "schema_version": "1.0",
        "generated_at": _now(),
        "repo_root": str(repo),
        "head": head,
        "target_commit": target_commit,
        "target_is_head": head == target_commit,
        "branch": branch,
        "target": commit_meta,
        "status": {
            "worktree_clean": not unallowed,
            "dirty_entries": dirty,
            "unallowed_dirty_paths": [entry["path"] for entry in unallowed],
            "allowed_dirty_paths": allowed,
            "tracked_dirty_count": sum(1 for entry in dirty if entry["status"] != "??"),
            "untracked_count": sum(1 for entry in dirty if entry["status"] == "??"),
        },
    }


def _docker_capture(command: list[str], timeout: float = 20.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", f"{type(exc).__name__}: {exc}"
    return proc.returncode, proc.stdout, proc.stderr


def _collect_docker(release: str, *, enabled: bool) -> dict[str, Any]:
    expected_version = _expected_version(release)
    result: dict[str, Any] = {
        "status": "SKIPPED" if not enabled else "BLOCKED",
        "docker_available": False,
        "expected_version": expected_version,
        "containers": [],
        "images": [],
        "version_mismatches": [],
        "unverified_services": [],
        "missing_core_services": [],
        "compose_projects": [],
        "services_seen": [],
        "other_running_containers": [],
        "notes": [],
    }
    if not enabled:
        result["reason"] = "collection disabled by --skip-docker"
        return result
    if shutil.which("docker") is None:
        result["reason"] = "docker CLI not found"
        return result
    code, stdout, stderr = _docker_capture(["docker", "version", "--format", "{{.Server.Version}}"])
    if code != 0:
        result["reason"] = f"docker daemon unavailable: {stderr.strip() or stdout.strip()}"
        return result
    result["docker_available"] = True
    result["docker_server_version"] = stdout.strip()
    code, stdout, stderr = _docker_capture(["docker", "ps", "-q"])
    if code != 0:
        result["reason"] = f"docker ps failed: {stderr.strip()}"
        return result
    container_ids = [line.strip() for line in stdout.splitlines() if line.strip()]
    result["all_running_container_count"] = len(container_ids)
    related: list[dict[str, Any]] = []
    other_names: list[str] = []
    image_ids: set[str] = set()
    for container_id in container_ids:
        code, inspect_stdout, inspect_stderr = _docker_capture(["docker", "inspect", container_id])
        if code != 0:
            result["notes"].append(f"docker inspect {container_id} failed: {inspect_stderr.strip()}")
            continue
        try:
            payload = json.loads(inspect_stdout)[0]
        except (json.JSONDecodeError, IndexError, TypeError):
            result["notes"].append(f"docker inspect {container_id} returned unexpected data")
            continue
        labels = (payload.get("Config") or {}).get("Labels") or {}
        name = str(payload.get("Name") or "").lstrip("/")
        project = str(labels.get("com.docker.compose.project") or "")
        service = str(labels.get("com.docker.compose.service") or "")
        is_pvcfo = (
            name.lower().startswith("pvcfo")
            or "pvcfo" in project.lower()
            or "privatevault" in project.lower()
        )
        if not is_pvcfo:
            other_names.append(name)
            continue
        config = payload.get("Config") or {}
        state = payload.get("State") or {}
        keep_labels = {
            key: value
            for key, value in labels.items()
            if key.startswith("com.docker.compose.")
            or key.startswith("org.opencontainers.image.")
        }
        detail = {
            "name": name,
            "container_id": payload.get("Id"),
            "image_id": payload.get("Image"),
            "image": config.get("Image"),
            "compose_project": project,
            "compose_service": service,
            "compose_version": labels.get("com.docker.compose.version"),
            "compose_config_files": [
                item.strip()
                for item in str(labels.get("com.docker.compose.project.config_files") or "").split(",")
                if item.strip()
            ],
            "compose_working_dir": labels.get("com.docker.compose.project.working_dir"),
            "status": state.get("Status"),
            "running": bool(state.get("Running")),
            "health": ((state.get("Health") or {}).get("Status") if state.get("Health") else None),
            "started_at": state.get("StartedAt"),
            "created": payload.get("Created"),
            "labels": keep_labels,
        }
        image_ids.add(str(payload.get("Image") or ""))
        related.append(detail)
    image_details: dict[str, dict[str, Any]] = {}
    for image_id in sorted(image_ids):
        if not image_id:
            continue
        code, image_stdout, image_stderr = _docker_capture(["docker", "image", "inspect", image_id])
        if code != 0:
            result["notes"].append(f"docker image inspect {image_id} failed: {image_stderr.strip()}")
            image_details[image_id] = {
                "id": image_id,
                "repo_tags": [],
                "repo_digests": [],
                "error": image_stderr.strip(),
            }
            continue
        try:
            image_payload = json.loads(image_stdout)[0]
        except (json.JSONDecodeError, IndexError, TypeError):
            result["notes"].append(f"docker image inspect {image_id} returned unexpected data")
            image_details[image_id] = {
                "id": image_id,
                "repo_tags": [],
                "repo_digests": [],
                "error": "unexpected inspect output",
            }
            continue
        image_details[image_id] = {
            "id": image_payload.get("Id"),
            "repo_tags": image_payload.get("RepoTags") or [],
            "repo_digests": image_payload.get("RepoDigests") or [],
            "created": image_payload.get("Created"),
            "size": image_payload.get("Size"),
            "architecture": image_payload.get("Architecture"),
            "os": image_payload.get("Os"),
            "labels": {
                key: value
                for key, value in ((image_payload.get("Config") or {}).get("Labels") or {}).items()
                if key.startswith("org.opencontainers.image.")
            },
        }
    for detail in related:
        info = image_details.get(str(detail["image_id"]), {})
        detail["image_id"] = detail["image_id"]
        detail["repo_tags"] = info.get("repo_tags", [])
        detail["repo_digests"] = info.get("repo_digests", [])
        detail["image_created"] = info.get("created")
        detail["image_size"] = info.get("size")
        service = str(detail.get("compose_service") or "")
        if service in {"api", "masking-api", "privacy-gateway"}:
            code, version_stdout, version_stderr = _docker_capture(
                ["docker", "exec", str(detail["container_id"]), "python", "-c", "import pvcfo; print(pvcfo.__version__)"],
                timeout=15.0,
            )
            if code == 0:
                detail["runtime_version"] = version_stdout.strip().splitlines()[-1] if version_stdout.strip() else None
                detail["runtime_version_error"] = None
            else:
                detail["runtime_version"] = None
                detail["runtime_version_error"] = (
                    version_stderr.strip() or version_stdout.strip() or "docker exec failed"
                )
            detail["version_matches_release"] = (
                detail.get("runtime_version") == expected_version
                if detail.get("runtime_version") is not None
                else None
            )
    result["containers"] = related
    result["images"] = [image_details[key] for key in sorted(image_details)]
    result["other_running_containers"] = sorted(other_names)
    result["compose_projects"] = sorted(
        {str(item.get("compose_project") or "") for item in related if item.get("compose_project")}
    )
    result["services_seen"] = sorted(
        {str(item.get("compose_service") or "") for item in related if item.get("compose_service")}
    )
    core_services = {"api", "masking-api", "privacy-gateway"}
    result["missing_core_services"] = sorted(core_services - set(result["services_seen"]))
    for item in related:
        if item.get("version_matches_release") is False:
            result["version_mismatches"].append(
                {
                    "name": item["name"],
                    "service": item.get("compose_service"),
                    "runtime_version": item.get("runtime_version"),
                    "expected_version": expected_version,
                }
            )
        if item.get("compose_service") in core_services and item.get("runtime_version") is None:
            result["unverified_services"].append(
                {
                    "name": item["name"],
                    "service": item.get("compose_service"),
                    "error": item.get("runtime_version_error"),
                }
            )
    if not related:
        result["reason"] = "no running pvcfo-related containers found"
    elif result["missing_core_services"]:
        result["reason"] = (
            "core running services not found: " + ", ".join(result["missing_core_services"])
        )
    elif result["version_mismatches"]:
        result["reason"] = "running pvcfo container version does not match the release"
    elif result["unverified_services"]:
        result["reason"] = "could not verify pvcfo version in one or more core containers"
    else:
        result["status"] = "PASS"
        result["reason"] = "all running pvcfo core containers report the expected package version"
    result["containers"] = related
    result["image_count"] = len(result["images"])
    result["pvcfo_container_count"] = len(related)
    return result


def _http_json(url: str, timeout: float = 5.0) -> Any:
    parsed = urlparse(url)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError(f"refusing non-loopback Ollama URL: {url}")
    with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 - loopback only
        return json.loads(response.read().decode("utf-8"))


def _collect_models(options: dict[str, Any], *, enabled: bool) -> dict[str, Any]:
    base_url = str(options["base_url"]).rstrip("/")
    result: dict[str, Any] = {
        "status": "SKIPPED" if not enabled else "BLOCKED",
        "ollama_available": False,
        "required": [],
        "missing": [],
        "digest_mismatches": [],
        "all_models": [],
    }
    if not enabled:
        result["reason"] = "collection disabled by --skip-ollama"
        return result
    try:
        version = _http_json(f"{base_url}/api/version")
        tags = _http_json(f"{base_url}/api/tags")
    except Exception as exc:  # noqa: BLE001 - local network probe
        result["reason"] = f"Ollama unavailable: {type(exc).__name__}: {exc}"
        return result
    result["ollama_available"] = True
    result["ollama_version"] = version.get("version") if isinstance(version, dict) else None
    models = tags.get("models") if isinstance(tags, dict) else []
    all_models: list[dict[str, Any]] = []
    by_name: dict[str, dict[str, Any]] = {}
    by_digest: dict[str, dict[str, Any]] = {}
    for item in models or []:
        if not isinstance(item, dict):
            continue
        entry = {
            "name": item.get("name"),
            "model": item.get("model"),
            "digest": item.get("digest"),
            "size": item.get("size"),
            "modified_at": item.get("modified_at"),
            "details": item.get("details"),
        }
        all_models.append(entry)
        if entry.get("name"):
            by_name[str(entry["name"])] = entry
        if entry.get("digest"):
            by_digest[str(entry["digest"])] = entry
    result["all_models"] = sorted(all_models, key=lambda item: str(item.get("name")))
    for name, definition in REQUIRED_MODELS.items():
        found = by_name.get(name)
        alias = None
        if found is None:
            found = by_digest.get(definition["digest"])
            alias = found.get("name") if found else None
        item = {
            "name": name,
            "role": definition["role"],
            "expected_digest": definition["digest"],
            "present": found is not None,
            "matched_via_alias": alias,
            "digest": found.get("digest") if found else None,
            "size": found.get("size") if found else None,
            "modified_at": found.get("modified_at") if found else None,
            "digest_matches_expected": bool(found and found.get("digest") == definition["digest"]),
        }
        result["required"].append(item)
        if not item["present"]:
            result["missing"].append(name)
        elif not item["digest_matches_expected"]:
            result["digest_mismatches"].append(name)
    if result["missing"]:
        result["reason"] = "required model(s) missing: " + ", ".join(result["missing"])
    elif result["digest_mismatches"]:
        result["reason"] = "required model digest mismatch: " + ", ".join(result["digest_mismatches"])
    else:
        result["status"] = "PASS"
        result["reason"] = "all required Ollama models are present with the expected digests"
    return result


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _parse_env_keys(text: str) -> list[str]:
    keys: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key = line.split("=", 1)[0].strip()
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            keys.add(key)
    return sorted(keys)


def _parse_policy(path: Path) -> dict[str, Any]:
    payload: dict[str, Any] = {"sha256": _sha256_file(path)}
    try:
        import yaml  # type: ignore[import-not-found]
    except ImportError:
        payload["parse_error"] = "PyYAML is not installed"
        return payload
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - record the parse error
        payload["parse_error"] = f"{type(exc).__name__}: {exc}"
        return payload
    if isinstance(loaded, dict):
        for key in (
            "policy_id",
            "policy_version",
            "mode",
            "purpose",
            "schema_version",
            "schema_file",
            "title",
        ):
            if key in loaded:
                payload[key] = loaded[key]
    return payload


def _parse_schema(path: Path) -> dict[str, Any]:
    payload: dict[str, Any] = {"sha256": _sha256_file(path)}
    loaded = _load_json(path)
    if isinstance(loaded, dict):
        for key in ("$id", "title", "type", "schema_version"):
            if key in loaded:
                payload[key] = loaded[key]
    return payload


def _prompt_hashes(repo: Path, python: str) -> dict[str, Any]:
    proc = subprocess.run(
        [python, "-c", PROMPT_CODE],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return {"error": (proc.stderr or proc.stdout)[-2000:]}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return {"error": f"invalid prompt JSON: {exc}"}


def _collect_config(
    repo: Path,
    python: str,
    release: str,
    *,
    rc3_root: Path | None,
) -> dict[str, Any]:
    policies = {
        path.relative_to(repo).as_posix(): _parse_policy(path)
        for path in sorted((repo / "policies").glob("*.y*ml"))
        if path.is_file()
    }
    schemas = {
        path.relative_to(repo).as_posix(): _parse_schema(path)
        for path in sorted((repo / "schemas").glob("*.json"))
        if path.is_file()
    }
    risk_path = repo / "pvcfo" / "privacy" / "risk_thresholds.json"
    risk_payload = _load_json(risk_path) if risk_path.is_file() else None
    risk: dict[str, Any] = {
        "path": "pvcfo/privacy/risk_thresholds.json",
        "sha256": _sha256_file(risk_path) if risk_path.is_file() else None,
    }
    if isinstance(risk_payload, dict):
        risk["version"] = risk_payload.get("version")
        freeze = risk_payload.get("freeze") or {}
        risk["config_sha256"] = freeze.get("config_sha256")
        risk["frozen_at"] = freeze.get("frozen_at")
    if rc3_root is not None:
        frozen = rc3_root / "risk" / "thresholds.frozen.json"
        if frozen.is_file():
            risk["rc3_frozen_file_sha256"] = _sha256_file(frozen)
            risk["matches_rc3_frozen_file"] = risk.get("sha256") == _sha256_file(frozen)
    prompts = _prompt_hashes(repo, python)
    env_example = repo / ".env.example"
    env_keys: list[str] = []
    if env_example.is_file():
        env_keys = _parse_env_keys(env_example.read_text(encoding="utf-8"))
    env_payload = {
        "path": ".env.example",
        "sha256": _sha256_file(env_example) if env_example.is_file() else None,
        "key_count": len(env_keys),
        "keys_sha256": _canonical_json_sha256(env_keys),
        "keys": env_keys,
    }
    aggregate_path = rc3_root / "benchmark-repeats" / "aggregate.json" if rc3_root else None
    aggregate = _load_json(aggregate_path) if aggregate_path and aggregate_path.is_file() else None
    frozen_config = aggregate.get("frozen_config") if isinstance(aggregate, dict) else None
    benchmark_live: dict[str, Any] = {
        "source": "evidence/v1.0.0-rc.3/benchmark-repeats/aggregate.json",
        "source_sha256": _sha256_file(aggregate_path) if aggregate_path and aggregate_path.is_file() else None,
        "frozen_config": frozen_config,
        "frozen_config_sha256": _canonical_json_sha256(frozen_config) if frozen_config else None,
    }
    prompt_equivalence: dict[str, Any] = {"checks": {}}
    if rc3_root is not None:
        freeze_paths = sorted((rc3_root / "benchmark-repeats" / "runs").glob("*/freeze.json"))
        live_hashes = []
        for freeze_path in freeze_paths:
            payload = _load_json(freeze_path)
            if isinstance(payload, dict):
                template = payload.get("prompt_template") or {}
                if template.get("system_prompt_sha256"):
                    live_hashes.append(template["system_prompt_sha256"])
        if isinstance(prompts.get("live"), dict):
            live_current = prompts["live"].get("system_prompt_sha256")
            prompt_equivalence["checks"]["live_system_prompt"] = {
                "current": live_current,
                "rc3_values": sorted(set(live_hashes)),
                "matches": bool(live_hashes) and all(value == live_current for value in live_hashes),
            }
            if freeze_paths:
                first = _load_json(freeze_paths[0]) or {}
                template = first.get("prompt_template") or {}
                prompt_equivalence["checks"]["live_template_version"] = {
                    "current": prompts["live"].get("prompt_template_version"),
                    "rc3": template.get("prompt_template_version"),
                    "matches": prompts["live"].get("prompt_template_version")
                    == template.get("prompt_template_version"),
                }
                prompt_equivalence["checks"]["live_user_template_version"] = {
                    "current": prompts["live"].get("user_template_version"),
                    "rc3": template.get("user_template_version"),
                    "matches": prompts["live"].get("user_template_version")
                    == template.get("user_template_version"),
                }
        if isinstance(frozen_config, dict):
            if isinstance(prompts.get("live"), dict):
                live_current = prompts["live"]
                checks = {
                    "cloud_model": live_current.get("model") == frozen_config.get("cloud_model"),
                    "provider_allowlist": live_current.get("provider_allowlist")
                    == frozen_config.get("provider_allowlist"),
                    "temperature": live_current.get("temperature") == frozen_config.get("temperature"),
                    "seed": live_current.get("seed") == frozen_config.get("seed"),
                    "max_output_tokens": live_current.get("max_output_tokens")
                    == frozen_config.get("max_output_tokens"),
                }
                routing = frozen_config.get("routing") or {}
                current_routing = live_current.get("routing") or {}
                for key in ("allow_fallbacks", "require_parameters", "zdr", "data_collection"):
                    if key in routing and key in current_routing:
                        checks[f"routing.{key}"] = current_routing.get(key) == routing.get(key)
                prompt_equivalence["checks"]["live_frozen_config"] = checks
        reasoning_config = _load_json(rc3_root / "reasoning" / "config.json")
        if isinstance(reasoning_config, dict) and isinstance(prompts.get("reasoning"), dict):
            current = prompts["reasoning"].get("system_prompt_sha256")
            reference = reasoning_config.get("system_prompt_sha256")
            prompt_equivalence["checks"]["reasoning_system_prompt"] = {
                "current": current,
                "rc3": reference,
                "matches": current == reference,
            }
    prompt_equivalence["matches_rc3"] = bool(prompt_equivalence["checks"]) and all(
        value.get("matches", True) if isinstance(value, dict) and "matches" in value else
        all(bool(item) for item in value.values())
        for value in prompt_equivalence["checks"].values()
    )
    # For the nested live_frozen_config dict the value has no "matches" key.
    frozen_check = prompt_equivalence["checks"].get("live_frozen_config")
    if isinstance(frozen_check, dict):
        prompt_equivalence["matches_rc3"] = prompt_equivalence["matches_rc3"] and all(
            bool(item) for item in frozen_check.values()
        )
    config = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "release": release,
        "policies": policies,
        "schemas": schemas,
        "risk_thresholds": risk,
        "prompts": prompts,
        "prompt_equivalence": prompt_equivalence,
        "benchmark_live": benchmark_live,
        "env_example": env_payload,
        "env_file_present": (repo / ".env").is_file(),
    }
    config["combined_sha256"] = _canonical_json_sha256(
        {
            key: value
            for key, value in config.items()
            if key
            not in {
                "schema_version",
                "generated_at",
                "release",
                "combined_sha256",
                "env_file_present",
            }
        }
    )
    return config


def _hash_tree(root: Path) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    digest = hashlib.sha256()
    total_bytes = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        sha256 = _sha256_file(path)
        size = path.stat().st_size
        files.append({"path": relative, "sha256": sha256, "bytes": size})
        total_bytes += size
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256.encode("ascii"))
        digest.update(b"\n")
    return {
        "path": root.as_posix(),
        "tree_sha256": digest.hexdigest(),
        "file_count": len(files),
        "bytes": total_bytes,
        "files": files,
    }


def _verify_checksum_file(base: Path, checksum_path: Path) -> dict[str, Any]:
    result: dict[str, Any] = {
        "path": checksum_path.as_posix(),
        "exists": checksum_path.is_file(),
        "verified": 0,
        "mismatches": [],
        "missing": [],
        "parse_errors": [],
    }
    if not checksum_path.is_file():
        return result
    for line_number, raw in enumerate(
        checksum_path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
    ):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            result["parse_errors"].append({"line": line_number, "value": line[:200]})
            continue
        expected, relative = parts
        relative = relative.lstrip("*").strip()
        target = (base / relative).resolve()
        if not target.is_relative_to(base.resolve()):
            result["parse_errors"].append(
                {"line": line_number, "value": f"path outside base: {relative}"}
            )
            continue
        if not target.is_file():
            result["missing"].append(relative)
            continue
        if _sha256_file(target) == expected:
            result["verified"] += 1
        else:
            result["mismatches"].append(relative)
    return result


def _compare_reference_paths(
    repo: Path,
    reference_commit: str,
    current_paths: set[str],
    *,
    predicate: Any,
    reviewed: dict[str, dict[str, str]] | None = None,
    current_release: str = "v1.0.0-rc.4",
    reference_release: str = "v1.0.0-rc.3",
) -> dict[str, Any]:
    reference_entries = _git_ls_tree_entries(repo, reference_commit)
    reference_scope = {path: entry for path, entry in reference_entries.items() if predicate(path)}
    current_scope = {path for path in current_paths if predicate(path)}
    reference_sha = _git_blob_sha256_map(
        repo, {entry["sha1"] for entry in reference_scope.values()}
    )
    changed: list[dict[str, Any]] = []
    review_required: list[str] = []
    reviewed_changes: list[dict[str, Any]] = []
    missing: list[str] = []
    added: list[str] = []
    label_only: list[str] = []
    identical = 0
    for path in sorted(current_scope | set(reference_scope)):
        reference_entry = reference_scope.get(path)
        current_bytes = _read_worktree_bytes(
            repo, path, reference_entry["mode"] if reference_entry else None
        )
        if current_bytes is None:
            missing.append(path)
            changed.append(
                {
                    "path": path,
                    "status": "removed",
                    "reference_sha256": reference_sha.get(reference_entry["sha1"])
                    if reference_entry
                    else None,
                }
            )
            continue
        current_sha = _sha256_bytes(current_bytes)
        current_blob = _git_blob_sha1(current_bytes)
        if reference_entry is None:
            added.append(path)
            accepted = False
            if reviewed and path in reviewed:
                accepted = reviewed[path].get("sha256") == current_sha
                if accepted:
                    reviewed_changes.append(
                        {
                            "path": path,
                            "status": "added_reviewed",
                            "sha256": current_sha,
                            "reason": reviewed[path].get("reason"),
                            "reviewed_at": reviewed[path].get("reviewed_at"),
                        }
                    )
            if not accepted:
                review_required.append(path)
            changed.append(
                {
                    "path": path,
                    "status": "added_reviewed" if accepted else "added",
                    "current_sha256": current_sha,
                }
            )
            continue
        reference_sha256 = reference_sha.get(reference_entry["sha1"])
        if current_blob == reference_entry["sha1"] and current_sha == reference_sha256:
            identical += 1
            continue
        normalized = _normalize_release_text(current_bytes, current_release, reference_release)
        normalized_sha = _sha256_bytes(normalized) if normalized is not None else None
        if normalized_sha == reference_sha256:
            label_only.append(path)
            changed.append(
                {
                    "path": path,
                    "status": "release_label_only",
                    "current_sha256": current_sha,
                    "reference_sha256": reference_sha256,
                }
            )
            continue
        accepted = False
        if reviewed and path in reviewed:
            accepted = reviewed[path].get("sha256") == current_sha
            if accepted:
                reviewed_changes.append(
                    {
                        "path": path,
                        "status": "changed_reviewed",
                        "sha256": current_sha,
                        "reference_sha256": reference_sha256,
                        "reason": reviewed[path].get("reason"),
                        "reviewed_at": reviewed[path].get("reviewed_at"),
                    }
                )
        if not accepted:
            review_required.append(path)
        changed.append(
            {
                "path": path,
                "status": "changed_reviewed" if accepted else "changed",
                "current_sha256": current_sha,
                "reference_sha256": reference_sha256,
                "mode": reference_entry["mode"],
            }
        )
    return {
        "checked": len(current_scope | set(reference_scope)),
        "identical": identical,
        "label_only": label_only,
        "reviewed_changes": reviewed_changes,
        "review_required": review_required,
        "missing": missing,
        "added": [path for path in added if path not in {item["path"] for item in reviewed_changes}],
        "changed": changed,
    }


def _verify_corpus(repo: Path, rc3_root: Path | None) -> dict[str, Any]:
    corpus_root = repo / "datasets" / "synthetic" / "corpus_v1"
    manifest_path = corpus_root / "manifest.json"
    result: dict[str, Any] = {"path": "datasets/synthetic/corpus_v1", "available": manifest_path.is_file()}
    if not manifest_path.is_file():
        result["status"] = "FAIL"
        result["reason"] = "corpus manifest is missing"
        return result
    manifest = _load_json(manifest_path)
    if not isinstance(manifest, dict):
        result["status"] = "FAIL"
        result["reason"] = "corpus manifest is not valid JSON"
        return result
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    result["manifest_sha256"] = _sha256_file(manifest_path)
    result["canonical_manifest_sha256"] = _sha256_bytes(canonical)
    files_verified = 0
    missing: list[str] = []
    mismatched: list[str] = []
    for item in manifest.get("files") or []:
        if not isinstance(item, dict):
            continue
        relative = str(item.get("path") or "")
        target = (corpus_root / relative).resolve()
        if not target.is_relative_to(corpus_root.resolve()) or not target.is_file():
            missing.append(relative)
            continue
        if _sha256_file(target) == item.get("sha256"):
            files_verified += 1
        else:
            mismatched.append(relative)
    result["files_listed"] = len(manifest.get("files") or [])
    result["files_verified"] = files_verified
    result["files_missing"] = missing
    result["files_mismatched"] = mismatched
    advisory = corpus_root / "advisory_tasks.jsonl"
    result["advisory_tasks_sha256"] = _sha256_file(advisory) if advisory.is_file() else None
    tasks: list[dict[str, Any]] = []
    if advisory.is_file():
        for line in advisory.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    tasks.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    test_tasks = [task for task in tasks if task.get("split") == "test"]
    def sort_key(task: dict[str, Any]) -> tuple[int, str, str]:
        match = re.search(r"-(\d+)$", str(task.get("task_id") or ""))
        return (
            int(match.group(1)) if match else 0,
            str(task.get("profile_id") or ""),
            str(task.get("intent") or ""),
        )
    task_ids = [str(task["task_id"]) for task in sorted(test_tasks, key=sort_key)]
    result["test_task_count"] = len(task_ids)
    result["task_ids_sha256"] = _sha256_bytes(
        json.dumps(task_ids, separators=(",", ":")).encode("utf-8")
    )
    result["advisory_task_count"] = len(tasks)
    if rc3_root is not None:
        aggregate = _load_json(rc3_root / "benchmark-repeats" / "aggregate.json")
        frozen = (aggregate or {}).get("frozen_config") or {}
        result["rc3_reference"] = {
            "corpus_manifest_sha256": frozen.get("corpus_manifest_sha256"),
            "corpus_manifest_canonical_sha256": frozen.get("corpus_manifest_canonical_sha256"),
            "task_ids_sha256": frozen.get("task_ids_sha256"),
            "task_count": frozen.get("task_count"),
        }
        result["manifest_matches_rc3"] = (
            result["manifest_sha256"] == frozen.get("corpus_manifest_sha256")
        )
        result["canonical_manifest_matches_rc3"] = (
            result["canonical_manifest_sha256"] == frozen.get("corpus_manifest_canonical_sha256")
        )
        result["task_ids_match_rc3"] = result["task_ids_sha256"] == frozen.get("task_ids_sha256")
        result["task_count_matches_rc3"] = result["test_task_count"] == frozen.get("task_count")
    result["status"] = (
        "PASS"
        if files_verified == result["files_listed"]
        and not missing
        and not mismatched
        and result.get("manifest_matches_rc3", True)
        and result.get("canonical_manifest_matches_rc3", True)
        and result.get("task_ids_match_rc3", True)
        and result.get("task_count_matches_rc3", True)
        else "FAIL"
    )
    return result


def _verify_reasoning_dataset(repo: Path) -> dict[str, Any]:
    root = repo / "datasets" / "synthetic" / "reasoning_v1"
    manifest_path = root / "manifest.json"
    result: dict[str, Any] = {"path": "datasets/synthetic/reasoning_v1", "available": manifest_path.is_file()}
    if not manifest_path.is_file():
        result["status"] = "FAIL"
        return result
    manifest = _load_json(manifest_path)
    if not isinstance(manifest, dict):
        result["status"] = "FAIL"
        return result
    verified = 0
    mismatched: list[str] = []
    for relative, expected in (manifest.get("files") or {}).items():
        target = (root / relative).resolve()
        if not target.is_file() or _sha256_file(target) != expected:
            mismatched.append(str(relative))
        else:
            verified += 1
    result["manifest_sha256"] = _sha256_file(manifest_path)
    result["manifest_sha_file"] = (
        _sha256_file(root / "manifest.sha256") if (root / "manifest.sha256").is_file() else None
    )
    result["files_verified"] = verified
    result["files_listed"] = len(manifest.get("files") or {})
    result["files_mismatched"] = mismatched
    result["expected_answer_source"] = manifest.get("expected_answer_source")
    result["status"] = "PASS" if not mismatched and verified == result["files_listed"] else "FAIL"
    return result


def _collect_preserved_rc3(
    repo: Path,
    *,
    release: str,
    reference_commit: str | None,
    rc3_root: Path,
    current_paths: set[str],
    reviewed_changes: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "status": "UNAVAILABLE",
        "release": release,
        "reference_commit": None,
        "reference_commit_source": None,
    }
    if not rc3_root.is_dir():
        result["reason"] = f"rc.3 evidence directory not found: {rc3_root}"
        return result
    tree = _hash_tree(rc3_root)
    result["evidence_tree"] = {
        "path": "evidence/v1.0.0-rc.3",
        "tree_sha256": tree["tree_sha256"],
        "file_count": tree["file_count"],
        "bytes": tree["bytes"],
    }
    checksum_targets = [
        rc3_root,
        rc3_root / "benchmark-repeats",
        rc3_root / "arm-e",
        rc3_root / "reasoning",
        rc3_root / "benchmark",
    ]
    checksums: dict[str, Any] = {}
    for target in checksum_targets:
        checksum_path = target / "checksums.sha256"
        if checksum_path.is_file():
            checksums[target.relative_to(repo).as_posix() if target.is_relative_to(repo) else target.as_posix()] = (
                _verify_checksum_file(target, checksum_path)
            )
    result["checksum_files"] = checksums
    if reference_commit is None:
        reference_commit = (
            _git(
                repo,
                "log",
                "--all",
                "--format=%H",
                "--grep=^release: v1.0.0-rc.3",
                "-n",
                "1",
            ).stdout.strip()
            or None
        )
        result["reference_commit_source"] = "git log (release: v1.0.0-rc.3)"
    else:
        result["reference_commit_source"] = "explicit --reference-commit"
    if reference_commit is None:
        result["reason"] = "could not identify the rc.3 release commit"
        return result
    result["reference_commit"] = reference_commit
    result["reference_subject"] = _git(repo, "show", "-s", "--format=%s", reference_commit).stdout.strip()
    reviewed = {**REVIEWED_RELEASE_CHANGES, **(reviewed_changes or {})}
    live_comparison = _compare_reference_paths(
        repo,
        reference_commit,
        current_paths,
        predicate=_is_live_adf_path,
        reviewed=reviewed,
        current_release=release,
        reference_release="v1.0.0-rc.3",
    )
    reasoning_comparison = _compare_reference_paths(
        repo,
        reference_commit,
        current_paths,
        predicate=_is_reasoning_path,
        current_release=release,
        reference_release="v1.0.0-rc.3",
    )
    arm_e_comparison = _compare_reference_paths(
        repo,
        reference_commit,
        current_paths,
        predicate=lambda path: path in ARM_E_FILES,
        current_release=release,
        reference_release="v1.0.0-rc.3",
    )
    corpus = _verify_corpus(repo, rc3_root)
    reasoning_dataset = _verify_reasoning_dataset(repo)
    aggregate = _load_json(rc3_root / "benchmark-repeats" / "aggregate.json") or {}
    session = _load_json(rc3_root / "benchmark-repeats" / "run_methodology.json") or {}
    evidence_hashes = {
        "aggregate_script_hashes": aggregate.get("script_hashes") or {},
        "run_methodology_final_script_hashes": session.get("final_script_hashes") or {},
        "run_methodology_note": session.get("script_hash_note"),
    }
    live_evidence_checksums = checksums.get(
        "evidence/v1.0.0-rc.3/benchmark-repeats", {}
    )
    live_evidence_ok = bool(
        live_evidence_checksums.get("exists")
        and not live_evidence_checksums.get("mismatches")
        and not live_evidence_checksums.get("missing")
        and not live_evidence_checksums.get("parse_errors")
    )
    evidence_all_ok = all(
        bool(item.get("exists"))
        and not item.get("mismatches")
        and not item.get("missing")
        and not item.get("parse_errors")
        for item in checksums.values()
    )
    live_files_ok = not (
        live_comparison["missing"]
        or live_comparison["review_required"]
        or live_comparison["added"]
    )
    result["live_adf_equivalence"] = live_comparison
    result["reasoning_equivalence"] = reasoning_comparison
    result["arm_e_equivalence"] = arm_e_comparison
    result["fixtures"] = {
        "corpus": corpus,
        "reasoning_dataset": reasoning_dataset,
    }
    result["evidence_hashes"] = evidence_hashes
    result["delta_from_rc3"] = _git_diff_scope(repo, reference_commit)
    result["live_cloud_evidence"] = {
        "path": "evidence/v1.0.0-rc.3/benchmark-repeats",
        "checksum_verification": live_evidence_checksums,
        "checksums_verified": live_evidence_ok,
    }
    result["reasoning_evidence"] = {
        "path": "evidence/v1.0.0-rc.3/reasoning",
        "checksum_verification": checksums.get("evidence/v1.0.0-rc.3/reasoning", {}),
    }
    result["arm_e_evidence"] = {
        "path": "evidence/v1.0.0-rc.3/arm-e",
        "checksum_verification": checksums.get("evidence/v1.0.0-rc.3/arm-e", {}),
    }
    result["notes"] = []
    if "live.py" in (evidence_hashes.get("run_methodology_final_script_hashes") or {}):
        result["notes"].append(
            "run_methodology.json final_script_hashes records an intermediate live.py hash "
            "(89aba81c...); it predates the rc.3 release commit and is not the release "
            "reference. The rc.3 release commit and benchmark-repeats aggregate script_hashes "
            "are the canonical equivalence reference."
        )
    if live_comparison["label_only"]:
        result["notes"].append(
            "Release-label-only changes since rc.3: " + ", ".join(live_comparison["label_only"])
        )
    if live_comparison["reviewed_changes"]:
        result["notes"].append(
            "Reviewed changes accepted: "
            + ", ".join(item["path"] for item in live_comparison["reviewed_changes"])
        )
    if not evidence_all_ok:
        result["reason"] = "one or more rc.3 evidence checksum files failed verification"
    elif not live_files_ok:
        result["reason"] = (
            "A-D/F live dependency equivalence requires review: "
            + ", ".join(live_comparison["review_required"] + live_comparison["missing"] + live_comparison["added"])
        )
    elif corpus.get("status") != "PASS":
        result["reason"] = "frozen corpus fixtures do not match the rc.3 reference"
    elif reasoning_dataset.get("status") != "PASS":
        result["reason"] = "reasoning fixture files do not match their manifest"
    elif live_comparison["review_required"]:
        result["reason"] = "reviewed changes no longer match the pinned hashes"
    else:
        result["status"] = "PASS"
        result["reason"] = (
            "rc.3 live-cloud evidence checksums pass and A-D/F runtime, policies, prompts "
            "and frozen fixtures are equivalent to the rc.3 release commit after release-label "
            "normalisation and the explicitly reviewed change list."
        )
    result["reasoning_status"] = reasoning_comparison["review_required"] and "REVIEW_REQUIRED" or (
        "PASS" if not reasoning_comparison["missing"] and not reasoning_comparison["added"] else "FAIL"
    )
    result["arm_e_status"] = "CHANGED_FOR_RC4" if arm_e_comparison["changed"] else "UNCHANGED"
    return result


def _git_diff_scope(repo: Path, reference_commit: str) -> dict[str, Any]:
    proc = _git(repo, "diff", "--name-status", "--no-renames", reference_commit, "--")
    entries: list[dict[str, str]] = []
    counts = Counter()
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0].strip()
        path = parts[1].strip()
        if not _is_scope_path(path):
            continue
        counts[status[:1]] += 1
        entries.append({"status": status, "path": path})
    return {
        "reference_commit": reference_commit,
        "counts": dict(counts),
        "files": entries,
        "note": "Tracked working-tree diff against the rc.3 commit, filtered to repository/runtime scope.",
    }


def _parse_junit_skips(path: Path) -> tuple[dict[str, int], list[dict[str, str]]]:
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
                "nodeid": f"{case.attrib.get('classname', '')}::{case.attrib.get('name', '')}",
                "message": (skip.attrib.get("message") or (skip.text or "")).strip()[:400],
            }
        )
    return counts, skipped


def _release_skips(release_dir: Path) -> dict[str, Any]:
    result: dict[str, Any] = {"available": release_dir.is_dir(), "suites": {}, "suite_skips": []}
    manifest = _load_json(release_dir / "manifest.json")
    if isinstance(manifest, dict):
        result["suite_skips"] = [
            {
                "suite": item.get("suite"),
                "status": item.get("status"),
                "skip_reason": item.get("skip_reason"),
            }
            for item in manifest.get("suites") or []
            if isinstance(item, dict) and (item.get("status") == "skipped" or item.get("skip_reason"))
        ]
    total = 0
    for name in (*SUITE_ORDER, "acceptance"):
        junit = release_dir / name / "junit.xml"
        metrics = _load_json(release_dir / name / "metrics.json")
        counts, skipped = _parse_junit_skips(junit)
        if not junit.is_file() and not isinstance(metrics, dict):
            continue
        total += len(skipped)
        result["suites"][name] = {
            "status": metrics.get("status") if isinstance(metrics, dict) else None,
            "tests": metrics.get("tests") if isinstance(metrics, dict) else counts,
            "junit_skipped": counts.get("skipped", 0),
            "skipped_tests": skipped,
        }
    result["skipped_test_count"] = total
    return result


def _clean_checkout_skips(report: dict[str, Any] | None) -> dict[str, Any]:
    if not report:
        return {"available": False}
    suites: dict[str, Any] = {}
    total = 0
    for suite in report.get("suites") or []:
        if not isinstance(suite, dict):
            continue
        skips = suite.get("skipped_tests") or []
        total += len(skips)
        suites[str(suite.get("name"))] = {
            "status": suite.get("status"),
            "tests": suite.get("tests"),
            "skipped_tests": skips,
        }
    return {"available": True, "suites": suites, "skipped_test_count": total}


def _collect_skipped_tests(
    repo: Path,
    release: str,
    rc3_root: Path,
    clean_report: dict[str, Any] | None,
) -> dict[str, Any]:
    baseline = _release_skips(rc3_root)
    rc4_evidence = _release_skips(repo / "evidence" / release)
    clean = _clean_checkout_skips(clean_report)
    baseline_nodeids: set[str] = set()
    baseline_by_suite: dict[str, set[str]] = {}
    explanations: list[dict[str, Any]] = []
    for suite, payload in baseline.get("suites", {}).items():
        for item in payload.get("skipped_tests") or []:
            nodeid = str(item.get("nodeid") or f"{item.get('classname')}::{item.get('name')}")
            baseline_nodeids.add(nodeid)
            baseline_by_suite.setdefault(suite, set()).add(nodeid)
            explanations.append(
                {
                    "suite": suite,
                    "nodeid": nodeid,
                    "message": item.get("message"),
                }
            )
    source = None
    observed: dict[str, Any] | None = None
    if rc4_evidence.get("available") and rc4_evidence.get("suites"):
        source = "evidence/" + release
        observed = rc4_evidence
    elif clean.get("available"):
        source = "clean-checkout"
        observed = clean
    explained: list[dict[str, Any]] = []
    unexplained: list[dict[str, Any]] = []
    observed_nodeids: set[str] = set()
    if observed:
        for suite, payload in observed.get("suites", {}).items():
            for item in payload.get("skipped_tests") or []:
                nodeid = str(item.get("nodeid") or f"{item.get('classname')}::{item.get('name')}")
                observed_nodeids.add(nodeid)
                entry = {"suite": suite, "nodeid": nodeid, "message": item.get("message")}
                if nodeid in baseline_nodeids:
                    explained.append(entry)
                else:
                    unexplained.append(entry)
    suite_skips = []
    if observed:
        for item in observed.get("suite_skips") or []:
            suite_skips.append(item)
            if item.get("status") == "skipped" and not item.get("skip_reason"):
                unexplained.append({"suite": item.get("suite"), "nodeid": "<suite>", "message": "suite skipped"})
    observed_suite_names = set(observed.get("suites", {})) if observed else set()
    resolved = sorted(
        nodeid
        for suite, nodeids in baseline_by_suite.items()
        if suite in observed_suite_names
        for nodeid in nodeids - observed_nodeids
    )
    expected_counts = {
        suite: len(payload.get("skipped_tests") or [])
        for suite, payload in baseline.get("suites", {}).items()
        if payload.get("skipped_tests")
    }
    explanation_text = (
        "rc.3 baseline skips are environment/optional-integration skips: "
        + "; ".join(f"{item['suite']}:{item['nodeid']} ({item['message']})" for item in explanations)
        + ". "
    )
    if observed:
        explanation_text += (
            f"Compared against {source}: {len(explained)} baseline skip(s) reproduced, "
            f"{len(unexplained)} new/unexplained skip(s)."
        )
    else:
        explanation_text += "No rc.4 evidence or clean-checkout skip list is available yet."
    return {
        "baseline_rc3": {
            "available": baseline.get("available"),
            "skipped_test_count": baseline.get("skipped_test_count"),
            "expected_counts": expected_counts,
            "explanations": explanations,
            "suite_skips": baseline.get("suite_skips") or [],
        },
        "rc4_evidence": {
            "available": rc4_evidence.get("available"),
            "skipped_test_count": rc4_evidence.get("skipped_test_count"),
            "suite_skips": rc4_evidence.get("suite_skips") or [],
        },
        "clean_checkout": {
            "available": clean.get("available"),
            "skipped_test_count": clean.get("skipped_test_count"),
        },
        "comparison_source": source,
        "comparison_suites": sorted(observed_suite_names),
        "explained_skips": explained,
        "unexplained": unexplained,
        "resolved_baseline_skips": resolved,
        "explanation": explanation_text,
    }


def _clean_checkout_merge(
    repo: Path,
    report_dir: Path,
    target_commit: str,
    release: str,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    path = report_dir / "clean-checkout.json"
    payload = _load_json(path)
    if not isinstance(payload, dict):
        return (
            {
                "status": "NOT_RUN",
                "commit": target_commit,
                "reason": "clean-checkout.json is missing; run verify_clean_checkout.py or pass --run-clean-checkout",
            },
            None,
        )
    if payload.get("commit") != target_commit:
        return (
            {
                "status": "STALE",
                "commit": target_commit,
                "recorded_commit": payload.get("commit"),
                "reason": "clean-checkout report was generated for a different commit",
                "report": "clean-checkout.json",
            },
            payload,
        )
    if payload.get("release") != release:
        return (
            {
                "status": "STALE",
                "commit": target_commit,
                "recorded_release": payload.get("release"),
                "reason": "clean-checkout report was generated for a different release",
                "report": "clean-checkout.json",
            },
            payload,
        )
    clean = payload.get("clean_checkout")
    if not isinstance(clean, dict):
        clean = {"status": "INVALID", "reason": "clean-checkout.json has no clean_checkout object"}
    clean = {**clean, "report": "clean-checkout.json", "report_sha256": _sha256_file(path)}
    return clean, payload


def _run_clean_checkout(
    repo: Path,
    *,
    release: str,
    commit: str,
    report_dir: Path,
    args: argparse.Namespace,
) -> dict[str, Any]:
    script = repo / "scripts" / "verify_clean_checkout.py"
    if not script.is_file():
        return {"ran": False, "error": f"missing {script}"}
    command = [
        sys.executable,
        str(script),
        "--release",
        release,
        "--commit",
        commit,
        "--report-dir",
        str(report_dir),
    ]
    if args.clean_checkout_e2e:
        command.append("--include-e2e")
    if args.clean_checkout_benchmark:
        command.append("--include-benchmark-mock")
    for suite in args.clean_checkout_suite or []:
        command.extend(["--suite", suite])
    if args.keep_clean_checkout:
        command.append("--keep-checkout")
    started = datetime.now(UTC)
    proc = subprocess.run(
        command,
        cwd=repo,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    log_path = report_dir / "clean-checkout-invocation.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        "$ " + " ".join(command) + "\n" + (proc.stdout or "") + (proc.stderr or ""),
        encoding="utf-8",
    )
    return {
        "ran": True,
        "command": command,
        "exit_code": proc.returncode,
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": _now(),
        "log": log_path.name,
    }


def _render_report(provenance: dict[str, Any]) -> str:
    images = provenance.get("images") or {}
    models = provenance.get("models") or {}
    clean = provenance.get("clean_checkout") or {}
    preserved = provenance.get("preserved_rc3_cloud_evidence") or {}
    skipped = provenance.get("skipped_tests") or {}
    lines = [
        f"# Release provenance — {provenance['release']}",
        "",
        f"- Commit: `{provenance['commit']}`",
        f"- Branch: `{provenance.get('branch')}`",
        f"- Generated: {provenance['generated_at']}",
        f"- Mode: **{provenance.get('mode')}**",
        f"- Status: **{provenance.get('status')}**",
        f"- Tested runtime == commit: **{provenance.get('tested_equals_committed')}**",
        f"- Worktree clean (excluding allowed provenance outputs): **{provenance.get('worktree_clean')}**",
        "",
        "## Clean checkout",
        "",
        f"- Status: **{clean.get('status')}**",
        f"- Commit: `{clean.get('commit')}`",
        f"- Package version: {clean.get('version_actual')} (expected {clean.get('version_expected')})",
        f"- Isolation verified: {clean.get('isolation_verified')}",
        f"- Required suites: {', '.join(clean.get('required_suites') or [])}",
        f"- Suite statuses: {json.dumps(clean.get('suite_statuses') or {}, sort_keys=True)}",
        "",
        "## Runtime images and models",
        "",
        f"- Docker status: **{images.get('status')}**; running pvcfo containers: "
        f"{images.get('pvcfo_container_count', 0)}; images: {images.get('image_count', 0)}",
        f"- Container version mismatches: {len(images.get('version_mismatches') or [])}",
        f"- Ollama status: **{models.get('status')}**; version: {models.get('ollama_version')}",
        f"- Required model issues: missing={models.get('missing')} digest_mismatches={models.get('digest_mismatches')}",
        "",
        "## Preserved rc.3 evidence",
        "",
        f"- Status: **{preserved.get('status')}**",
        f"- Reference commit: `{preserved.get('reference_commit')}`",
        f"- Live-cloud checksum verification: {preserved.get('live_cloud_evidence', {}).get('checksums_verified')}",
        f"- A-D/F equivalence checked: {preserved.get('live_adf_equivalence', {}).get('checked')}",
        f"- A-D/F review required: {preserved.get('live_adf_equivalence', {}).get('review_required')}",
        f"- A-D/F reviewed changes: "
        f"{[item.get('path') for item in preserved.get('live_adf_equivalence', {}).get('reviewed_changes') or []]}",
        "",
        "## Skipped tests",
        "",
        f"- Comparison source: {skipped.get('comparison_source')}",
        f"- Unexplained skips: {len(skipped.get('unexplained') or [])}",
        f"- {skipped.get('explanation')}",
        "",
        "## Blockers",
        "",
    ]
    blockers = provenance.get("blockers") or []
    lines.extend(f"- {item}" for item in blockers) if blockers else lines.append("- none")
    lines += [
        "",
        "## Artifacts",
        "",
        "- `release_provenance.json` — machine-readable report used by the acceptance matrix",
        "- `tested-files.json` — per-file worktree vs target-commit hashes",
        "- `preserved-rc3-evidence.json` — rc.3 evidence tree and equivalence detail",
        "- `docker-images.json`, `models.json`, `config-hashes.json`, `skipped-tests.json`",
        "- `manifest.json` + `checksums.sha256` — artifacts and checksums",
        "- `clean-checkout.json` + `clean-checkout/` — clean-checkout suites/logs/JUnit",
        "",
        "Method and limitations: `docs/release-provenance.md`.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", default=DEFAULT_RELEASE)
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--repo-root", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--reference-commit", default=None)
    parser.add_argument(
        "--accept-reviewed-change",
        action="append",
        default=[],
        metavar="PATH",
        help="explicitly accept a current worktree change for rc.3 A-D/F equivalence (recorded with its current SHA-256)",
    )
    parser.add_argument(
        "--reviewed-change-reason",
        default="explicitly accepted after review via --accept-reviewed-change",
    )
    parser.add_argument("--allow-dirty-path", action="append", default=[])
    parser.add_argument("--run-clean-checkout", action="store_true")
    parser.add_argument("--clean-checkout-e2e", action="store_true")
    parser.add_argument("--clean-checkout-benchmark", action="store_true")
    parser.add_argument("--clean-checkout-suite", action="append", default=[])
    parser.add_argument("--keep-clean-checkout", action="store_true")
    parser.add_argument("--skip-docker", action="store_true")
    parser.add_argument("--skip-ollama", action="store_true")
    parser.add_argument("--skip-rc3", action="store_true")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve() if args.repo_root else REPO_ROOT
    release = re.sub(r"[^A-Za-z0-9._+-]", "_", args.release.strip()) or "dev"
    output_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else (repo_root / "evidence" / release / "provenance").resolve()
    )
    if args.dry_run and output_dir == (repo_root / "evidence" / release / "provenance").resolve():
        raise SystemExit(
            "refusing to write a --dry-run report into evidence/; pass --output-dir /tmp/..."
        )
    target_commit = _resolve_commit(repo_root, args.commit)
    release_dir = repo_root / "evidence" / release
    release_evidence_present = any((release_dir / name).is_dir() for name in EVIDENCE_SUITES)
    reference_commit = (
        _resolve_commit(repo_root, args.reference_commit) if args.reference_commit else None
    )
    rc3_root = repo_root / "evidence" / "v1.0.0-rc.3"

    output_dir.mkdir(parents=True, exist_ok=True)
    clean_run: dict[str, Any] = {"ran": False}
    if args.run_clean_checkout:
        clean_run = _run_clean_checkout(
            repo_root,
            release=release,
            commit=target_commit,
            report_dir=output_dir,
            args=args,
        )
        print(
            f"clean-checkout invocation: exit={clean_run.get('exit_code', clean_run.get('error'))}",
            flush=True,
        )

    git_payload = _collect_git_and_clean(
        repo_root,
        target_commit,
        output_dir=output_dir,
        allowed_extra=[
            *args.allow_dirty_path,
            f"evidence/{release}/provenance",
        ],
    )
    tested_files, tested_summary = _collect_tested_files(repo_root, target_commit)
    current_scope_paths = {
        record["path"] for record in tested_files["files"] if record["in_worktree"]
    }
    clean_merged, clean_report = _clean_checkout_merge(
        repo_root, output_dir, target_commit, release
    )

    if args.skip_docker:
        images = _collect_docker(release, enabled=False)
    else:
        images = _collect_docker(release, enabled=True)
    models = _collect_models({"base_url": args.ollama_url}, enabled=not args.skip_ollama)
    config = _collect_config(repo_root, sys.executable, release, rc3_root=rc3_root)
    reviewed_overrides: dict[str, dict[str, str]] = {}
    for path in args.accept_reviewed_change:
        requested = Path(path)
        file_path = requested if requested.is_absolute() else repo_root / requested
        if not file_path.is_file():
            raise SystemExit(f"--accept-reviewed-change path not found: {path}")
        try:
            normalized_path = file_path.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError as exc:
            raise SystemExit(
                f"--accept-reviewed-change must be inside the repository: {path}"
            ) from exc
        reviewed_overrides[normalized_path] = {
            "sha256": _sha256_file(file_path),
            "reviewed_at": _now(),
            "reason": str(args.reviewed_change_reason),
            "source": "cli",
        }
    if args.skip_rc3:
        preserved = {
            "schema_version": "1.0",
            "generated_at": _now(),
            "status": "SKIPPED",
            "reason": "collection disabled by --skip-rc3",
        }
        preserved_full = preserved
    else:
        preserved = _collect_preserved_rc3(
            repo_root,
            release=release,
            reference_commit=reference_commit,
            rc3_root=rc3_root,
            current_paths=current_scope_paths,
            reviewed_changes=reviewed_overrides,
        )
        preserved_full = preserved
    skipped = _collect_skipped_tests(repo_root, release, rc3_root, clean_report)

    # Compact config/prompt summary for the acceptance matrix.
    config_compact = {
        "policies": {path: item.get("sha256") for path, item in config["policies"].items()},
        "policy_metadata": {
            path: {
                key: item.get(key)
                for key in ("policy_id", "policy_version", "mode", "schema_version", "schema_file")
                if key in item
            }
            for path, item in config["policies"].items()
        },
        "schemas": {path: item.get("sha256") for path, item in config["schemas"].items()},
        "risk_thresholds": config["risk_thresholds"],
        "prompts": config["prompts"],
        "prompt_equivalence": config["prompt_equivalence"],
        "benchmark_live": config["benchmark_live"],
        "env_example": config["env_example"],
        "env_file_present": config["env_file_present"],
        "combined_sha256": config["combined_sha256"],
        "report": "config-hashes.json",
    }

    blockers: list[str] = []
    if not git_payload["status"]["worktree_clean"]:
        blockers.append(
            "worktree has dirty paths outside allowed provenance outputs: "
            + ", ".join(git_payload["status"]["unallowed_dirty_paths"][:10])
        )
    if not tested_files["tested_equals_committed"]:
        blockers.append(
            "tested runtime/tooling/fixture files differ from the target commit: "
            + ", ".join(
                [*tested_files["modified_paths"], *tested_files["missing_paths"], *tested_files["extra_paths"]][:10]
            )
        )
    if clean_merged.get("status") != "PASS":
        blockers.append(
            f"clean-checkout status is {clean_merged.get('status')}: {clean_merged.get('reason', '')}".strip()
        )
    if images.get("status") != "PASS":
        blockers.append(f"docker provenance is {images.get('status')}: {images.get('reason', '')}".strip())
    if models.get("status") != "PASS":
        blockers.append(f"model provenance is {models.get('status')}: {models.get('reason', '')}".strip())
    if preserved.get("status") != "PASS":
        blockers.append(
            f"preserved rc.3 cloud evidence is {preserved.get('status')}: {preserved.get('reason', '')}".strip()
        )
    if skipped.get("unexplained"):
        blockers.append(
            "unexplained skipped tests: "
            + ", ".join(f"{item.get('suite')}:{item.get('nodeid')}" for item in skipped["unexplained"][:10])
        )
    if not release_evidence_present and not args.dry_run:
        blockers.append(
            f"evidence/{release} contains no suite evidence yet; final provenance must run after the release evidence is committed"
        )
    if not args.dry_run:
        for flag, label in (
            (args.skip_docker, "docker"),
            (args.skip_ollama, "ollama"),
            (args.skip_rc3, "rc3 evidence"),
        ):
            if flag:
                blockers.append(f"final run skipped {label} collection")

    if not tested_files["tested_equals_committed"] or clean_merged.get("status") in {"FAIL", "STALE"}:
        computed_status = "FAIL"
    elif blockers:
        computed_status = "BLOCKED"
    else:
        computed_status = "PASS"
    status = "DRY_RUN" if args.dry_run else computed_status

    provenance = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "release": release,
        "mode": "dry_run" if args.dry_run else "final",
        "status": status,
        "computed_status": computed_status,
        "commit": target_commit,
        "branch": git_payload.get("branch"),
        "head": git_payload.get("head"),
        "target_is_head": git_payload.get("target_is_head"),
        "commit_subject": (git_payload.get("target") or {}).get("subject"),
        "repo_root": str(repo_root),
        "worktree_clean": git_payload["status"]["worktree_clean"],
        "worktree": git_payload["status"],
        "tested_equals_committed": tested_files["tested_equals_committed"],
        "tested_file_hash_mismatches": [
            *tested_files["modified_paths"],
            *tested_files["missing_paths"],
            *tested_files["extra_paths"],
        ],
        "tested_files_summary": tested_summary,
        "tested_files_report": "tested-files.json",
        "clean_checkout": clean_merged,
        "clean_checkout_run": clean_run,
        "clean_checkout_report": "clean-checkout.json",
        "images": images,
        "models": models,
        "config_hashes": config_compact,
        "preserved_rc3_cloud_evidence": {
            "status": preserved.get("status"),
            "reference_commit": preserved.get("reference_commit"),
            "reference_subject": preserved.get("reference_subject"),
            "evidence_tree": preserved.get("evidence_tree"),
            "live_cloud_evidence": preserved.get("live_cloud_evidence"),
            "live_adf_equivalence": {
                key: (preserved.get("live_adf_equivalence") or {}).get(key)
                for key in (
                    "checked",
                    "identical",
                    "label_only",
                    "reviewed_changes",
                    "review_required",
                    "missing",
                    "added",
                )
            },
            "reasoning_equivalence": {
                key: (preserved.get("reasoning_equivalence") or {}).get(key)
                for key in ("checked", "identical", "label_only", "review_required", "missing", "added")
            },
            "arm_e_equivalence": {
                key: (preserved.get("arm_e_equivalence") or {}).get(key)
                for key in ("checked", "identical", "review_required", "missing", "added")
            },
            "fixtures": preserved.get("fixtures"),
            "notes": preserved.get("notes"),
            "reason": preserved.get("reason"),
            "report": "preserved-rc3-evidence.json",
        },
        "skipped_tests": skipped,
        "reviewed_change_overrides": reviewed_overrides,
        "blockers": blockers,
        "release_evidence_present": release_evidence_present,
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "python_executable": "omitted (local interpreter path)",
            "cpu_count": os.cpu_count(),
            "hostname": "omitted (local host)",
            "generated_at": _now(),
        },
        "artifacts": {
            "tested_files": "tested-files.json",
            "preserved_rc3_evidence": "preserved-rc3-evidence.json",
            "docker_images": "docker-images.json",
            "models": "models.json",
            "config_hashes": "config-hashes.json",
            "skipped_tests": "skipped-tests.json",
            "report": "provenance-report.md",
            "manifest": "manifest.json",
            "checksums": "checksums.sha256",
        },
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "tested-files.json": tested_files,
        "preserved-rc3-evidence.json": preserved_full,
        "docker-images.json": images,
        "models.json": models,
        "config-hashes.json": config,
        "skipped-tests.json": skipped,
        "release_provenance.json": provenance,
        "provenance-report.md": _render_report(provenance),
    }
    for name, payload in files.items():
        if isinstance(payload, str):
            (output_dir / name).write_text(payload, encoding="utf-8")
        else:
            (output_dir / name).write_text(
                json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
    artifact_paths = sorted(
        path
        for path in output_dir.rglob("*")
        if path.is_file() and path.name not in {"manifest.json", "checksums.sha256"}
    )
    manifest = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "release": release,
        "commit": target_commit,
        "files": [
            {
                "path": path.relative_to(output_dir).as_posix(),
                "sha256": _sha256_file(path),
                "bytes": path.stat().st_size,
            }
            for path in artifact_paths
        ],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    checksum_paths = sorted(
        path
        for path in output_dir.rglob("*")
        if path.is_file() and path.name != "checksums.sha256"
    )
    checksum_lines = [
        f"{_sha256_file(path)}  {path.relative_to(output_dir).as_posix()}" for path in checksum_paths
    ]
    (output_dir / "checksums.sha256").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    print(
        f"provenance {status}: release={release} commit={target_commit} "
        f"tested_equals_committed={provenance['tested_equals_committed']} "
        f"worktree_clean={provenance['worktree_clean']} clean_checkout={clean_merged.get('status')} "
        f"images={images.get('status')} models={models.get('status')} "
        f"rc3={preserved.get('status')} blockers={len(blockers)} -> {output_dir}"
    )
    if args.strict and (status != "PASS" or blockers):
        print("blockers:", "; ".join(blockers), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
