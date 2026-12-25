#!/usr/bin/env python3
"""Aggregate per-suite evidence manifests into one release manifest.

``scripts/verify_release.py`` writes ``evidence/<release>/<suite>/`` bundles and
then writes an aggregate ``manifest.json`` for the suites selected in *that*
invocation.  When suites are recorded in separate invocations (for example a
long unit run and a browser E2E run), this helper merges the genuine per-suite
manifests into one release manifest and recomputes the aggregate checksum list.

It never invents results: each suite entry is copied from that suite's own
``manifest.json`` (command, timestamps, status, exit code, duration).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_ROOT = REPO_ROOT / "evidence"
SUITE_ORDER = ("lint", "static", "unit", "integration", "security", "e2e", "benchmark")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default="v1.0.0-rc.1")
    args = parser.parse_args(argv)
    root = EVIDENCE_ROOT / args.release
    if not root.is_dir():
        raise SystemExit(f"evidence directory not found: {root}")
    suites = []
    started: list[datetime] = []
    finished: list[datetime] = []
    git: dict | None = None
    for name in SUITE_ORDER:
        manifest_path = root / name / "manifest.json"
        if not manifest_path.is_file():
            continue
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        entry = {
            "duration_seconds": payload.get("duration_seconds"),
            "exit_code": payload.get("exit_code"),
            "skip_reason": payload.get("skip_reason"),
            "status": payload.get("status"),
            "suite": payload.get("suite", name),
        }
        suites.append(entry)
        if (ts := _parse_time(payload.get("started_at"))) is not None:
            started.append(ts)
        if (ts := _parse_time(payload.get("finished_at"))) is not None:
            finished.append(ts)
        if git is None and isinstance(payload.get("git"), dict):
            git = payload["git"]
    if not suites:
        raise SystemExit(f"no suite manifests found under {root}")
    failed = sum(1 for item in suites if item["status"] == "failed")
    skipped = sum(1 for item in suites if item["status"] == "skipped")
    passed = sum(1 for item in suites if item["status"] == "passed")
    now = datetime.now(UTC)
    aggregate = {
        "failed": failed,
        "finished_at": (max(finished) if finished else now).isoformat(),
        "git": git or {},
        "passed": passed,
        "release": args.release,
        "skipped": skipped,
        "started_at": (min(started) if started else now).isoformat(),
        "status": "passed" if failed == 0 and skipped == 0 else "failed",
        "strict": False,
        "suites": suites,
        "note": "Aggregated from per-suite manifests by scripts/assemble_evidence.py; suites were recorded in separate verify_release invocations.",
    }
    acceptance_path = root / "acceptance" / "acceptance-matrix.json"
    if acceptance_path.is_file():
        try:
            acceptance = json.loads(acceptance_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            acceptance = {}
        if acceptance:
            aggregate["acceptance_summary"] = {
                "generated_at": acceptance.get("generated_at"),
                "counts": acceptance.get("counts"),
                "statuses": {item.get("id"): item.get("status") for item in acceptance.get("criteria") or []},
                "path": str(acceptance_path.relative_to(REPO_ROOT)),
            }
            aggregate["mandatory_release_gates"] = acceptance.get("mandatory_release_gates") or []
            aggregate["release_decision"] = acceptance.get("release_decision") or {}
            aggregate["owner_approvals_required"] = acceptance.get("owner_approvals_required") or []
            aggregate["note"] = (
                "Aggregated from per-suite manifests by scripts/assemble_evidence.py; acceptance summary, mandatory "
                "release gates and release decision are copied from acceptance/acceptance-matrix.json when present. "
                "AC-01..AC-12 and mandatory release gates are reported separately; v1.0.0 is not authorized by rc.4."
            )
    (root / "manifest.json").write_text(json.dumps(aggregate, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    files = sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and path.name != "checksums.sha256"
    )
    lines = [f"{_sha256(path)}  {path.relative_to(root).as_posix()}" for path in files]
    (root / "checksums.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"assembled {len(suites)} suites: {passed} passed, {failed} failed, {skipped} skipped -> {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
