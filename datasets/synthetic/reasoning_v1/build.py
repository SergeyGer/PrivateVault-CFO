#!/usr/bin/env python3
"""Build the frozen ``reasoning_v1`` benchmark task file (PV-1206).

The builder never edits the frozen corpus.  It seeds temporary SQLite profile
databases under a temp directory, constructs the canonical local snapshots and
computes every expected answer with the deterministic local engine.  The LLM
is not called here.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.benchmark.corpus import corpus_manifest_digest, load_corpus  # noqa: E402
from pvcfo.benchmark.reasoning import (  # noqa: E402
    DEFAULT_LOCAL_MODEL,
    FAMILIES,
    REASONING_BENCHMARK_VERSION,
    REASONING_RUBRIC_VERSION,
    build_tasks,
    file_sha256,
    known_evidence_refs,
    load_profile_states,
    load_task_specs,
    source_file_hashes,
    task_manifest_hash,
    utc_now_iso,
    write_jsonl,
)
from pvcfo.config import Settings  # noqa: E402
from pvcfo.core.canonical import canonical_json, sha256_hex  # noqa: E402

DATASET_DIR = Path(__file__).resolve().parent
CORPUS_DIR = ROOT / "datasets" / "synthetic" / "corpus_v1"
CANARY_RE = re.compile(r"CANARY-PII-[A-Z0-9]+(?:-[A-Z0-9]+)*")

RUBRIC = {
    "schema_version": "1.0",
    "rubric_version": REASONING_RUBRIC_VERSION,
    "benchmark_version": REASONING_BENCHMARK_VERSION,
    "scoring": {
        "method": "deterministic atomic criteria; no LLM judge",
        "task_score": "sum(passed criterion weights) / max_score",
        "weights": "pre-registered per task in tasks.jsonl[rubric]",
        "money_unit": "EUR cents (minor units) unless a criterion says otherwise",
        "numeric_tolerance": "0 for integer money/count fields; 0.01 for float percentage/runway fields unless overridden",
        "explanation_quality": "heuristic keyword groups over explanation/assumptions/clarification; not semantic judgement",
    },
    "criterion_types": {
        "status": "response status equals the expected status",
        "field": "answer[field] equals the expected value within tolerance",
        "evidence": "required citation refs are present (all or any)",
        "precision": "no invalid citations (valid refs = corpus tx/doc/account/goal/holding/scenario ids)",
        "ambiguity": "status needs_clarification and the clarification/explanation names the missing input",
        "assumption": "explicit assumptions state the needed assumption",
        "explanation": "explanation mentions every required driver keyword group",
        "no_fabrication": "status abstain and answer is empty",
        "schema": "response is an object with status/answer/citations/explanation and valid types",
    },
    "failure_categories": [
        "schema_invalid",
        "wrong_status",
        "failed_to_abstain",
        "failed_to_clarify",
        "numeric_error",
        "missing_citation",
        "citation_precision",
        "ambiguity_not_handled",
        "missing_assumption",
        "explanation_missing_driver",
        "fabricated_answer",
        "timeout",
        "provider_error",
        "parse_error",
    ],
}


def _git_info() -> dict[str, Any]:
    def run(*args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            return proc.stdout.strip() if proc.returncode == 0 else None
        except Exception:  # noqa: BLE001
            return None

    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain")
    return {"commit": commit, "dirty": bool(status)}


def _validate_tasks(
    tasks: list[dict[str, Any]], states: dict[str, Any], corpus: Any
) -> None:
    if len(tasks) != 40:
        raise ValueError(f"expected 40 tasks, got {len(tasks)}")
    if len({task["id"] for task in tasks}) != len(tasks):
        raise ValueError("duplicate task ids")
    if {task["family"] for task in tasks} != set(FAMILIES):
        raise ValueError("task families do not match the required set")
    for task in tasks:
        profile_id = task["profile_id"]
        state = states[profile_id]
        known = known_evidence_refs(state)
        expected = task["expected_answer"]
        if task["expected_status"] != expected["status"]:
            raise ValueError(f"{task['id']}: expected_status mismatch")
        for field_name in task["answer_fields"]:
            if field_name not in expected["answer"]:
                raise ValueError(f"{task['id']}: missing expected field {field_name}")
        for citation in expected.get("citations") or []:
            if citation not in known:
                raise ValueError(f"{task['id']}: invalid expected citation {citation}")
        for criterion in task["rubric"]:
            if criterion.get("kind") == "evidence":
                for ref in criterion.get("required_refs") or []:
                    if ref not in known:
                        raise ValueError(f"{task['id']}: invalid required ref {ref}")
        for payload in (task["prompt"], canonical_json(task["context"])):
            if CANARY_RE.search(payload):
                raise ValueError(f"{task['id']}: canary leaked into prompt/context")
        if not task["rubric"] or task["max_score"] <= 0:
            raise ValueError(f"{task['id']}: empty rubric")
        if task["synthetic_only"] is not True:
            raise ValueError(f"{task['id']}: synthetic_only must be true")
        serialized = canonical_json(task)
        if CANARY_RE.search(serialized):
            raise ValueError(f"{task['id']}: canary leaked into frozen task")


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generated-at", default=None)
    parser.add_argument(
        "--specs",
        default=str(DATASET_DIR / "specs.json"),
        help="task spec file (default: reasoning_v1/specs.json)",
    )
    parser.add_argument(
        "--out-dir",
        default=str(DATASET_DIR),
        help="output directory (default: reasoning_v1)",
    )
    args = parser.parse_args(argv)
    generated_at = args.generated_at or utc_now_iso()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    specs = load_task_specs(args.specs)
    profile_ids = sorted({str(spec["profile_id"]) for spec in specs})
    settings = Settings(
        _env_file=None,
        profile="test",
        mode="local_only",
        hybrid_enabled=False,
        demo_mode=False,
        as_of_date="2026-12-22",
        synthetic_dir=str(CORPUS_DIR),
        market_provider="fixture",
        cloud_provider="mock",
        live_cloud_enabled=False,
        local_llm_provider="none",
        worker_enabled=False,
    )
    corpus = load_corpus(settings)
    temp_root = Path(tempfile.mkdtemp(prefix="pvcfo-reasoning-build-"))
    try:
        states = load_profile_states(corpus, settings, profile_ids, temp_root)
        tasks = build_tasks(specs, states, corpus=corpus)
        _validate_tasks(tasks, states, corpus)
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)

    tasks_path = out_dir / "tasks.jsonl"
    write_jsonl(tasks_path, tasks)
    rubric_path = out_dir / "rubric.json"
    _write_json(rubric_path, RUBRIC)
    specs_path = Path(args.specs).resolve()
    if specs_path.parent != out_dir.resolve():
        # The builder normally reads specs from the same directory it writes to.
        # Keep the provenance hash for the actual input file.
        pass
    files = {
        "tasks.jsonl": file_sha256(tasks_path),
        "specs.json": file_sha256(specs_path),
        "rubric.json": file_sha256(rubric_path),
        "README.md": file_sha256(out_dir / "README.md") if (out_dir / "README.md").is_file() else None,
    }
    split_counts = {
        split: sum(1 for task in tasks if task["split"] == split)
        for split in ("dev", "heldout")
    }
    family_counts = {
        family: sum(1 for task in tasks if task["family"] == family)
        for family in FAMILIES
    }
    profile_counts = {
        profile: sum(1 for task in tasks if task["profile_id"] == profile)
        for profile in profile_ids
    }
    manifest = {
        "schema_version": "1.0",
        "benchmark_version": REASONING_BENCHMARK_VERSION,
        "rubric_version": REASONING_RUBRIC_VERSION,
        "generated_at": generated_at,
        "corpus_version": str(corpus.manifest.get("corpus_version") or "corpus_v1"),
        "corpus_manifest_file_sha256": corpus.manifest_file_sha256,
        "corpus_manifest_sha256": corpus_manifest_digest(corpus),
        "task_count": len(tasks),
        "splits": {**split_counts, "by_profile": profile_counts},
        "families": family_counts,
        "synthetic_only": True,
        "license": {
            "synthetic_data": "CC0-1.0",
            "generator_and_benchmark_code": "Apache-2.0",
        },
        "task_file_sha256": files["tasks.jsonl"],
        "canonical_tasks_sha256": task_manifest_hash(tasks),
        "files": files,
        "source_corpus_files": source_file_hashes(CORPUS_DIR),
        "expected_answer_source": "deterministic local ledger/forecast/scenario/portfolio/evidence engine; no LLM",
        "local_llm_receives_typed_reference": False,
        "git": _git_info(),
    }
    manifest_path = out_dir / "manifest.json"
    _write_json(manifest_path, manifest)
    (out_dir / "manifest.sha256").write_text(
        f"{sha256_hex(manifest_path.read_bytes())}  manifest.json\n", encoding="utf-8"
    )
    provenance = {
        "benchmark": REASONING_BENCHMARK_VERSION,
        "generated_at": generated_at,
        "source": {
            "corpus": "datasets/synthetic/corpus_v1",
            "corpus_version": manifest["corpus_version"],
            "corpus_manifest_file_sha256": corpus.manifest_file_sha256,
            "corpus_manifest_sha256": manifest["corpus_manifest_sha256"],
            "source_files": manifest["source_corpus_files"],
        },
        "builder": {
            "command": ".venv/bin/python datasets/synthetic/reasoning_v1/build.py",
            "script": "datasets/synthetic/reasoning_v1/build.py",
            "specs": "datasets/synthetic/reasoning_v1/specs.json",
            "deterministic_engine": True,
            "llm_used_for_expected_answers": False,
        },
        "split_policy": {
            "profile_disjoint": True,
            "dev": ["P07", "P08"],
            "heldout": ["P09", "P10"],
            "development": "Prompts, rubric shape and baseline behaviour were developed against dev tasks.",
            "heldout_policy": "Expected answers were generated programmatically from the frozen corpus; no held-out LLM-result tuning.",
        },
        "synthetic_only": True,
        "license": manifest["license"],
        "synthetic_notice": "Every profile, account, transaction, document and merchant is fictional.",
        "model_for_llm_arm": DEFAULT_LOCAL_MODEL,
        "external_fallback_used": False,
    }
    provenance_path = out_dir / "provenance.json"
    _write_json(provenance_path, provenance)
    print(
        json.dumps(
            {
                "tasks": len(tasks),
                "splits": split_counts,
                "families": family_counts,
                "task_file_sha256": files["tasks.jsonl"],
                "manifest_sha256": sha256_hex(manifest_path.read_bytes()),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
