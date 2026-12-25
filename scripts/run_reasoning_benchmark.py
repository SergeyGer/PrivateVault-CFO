#!/usr/bin/env python3
"""Run the separate PV-1206 advanced financial-reasoning benchmark.

Example (local Ollama only, resumable):

  .venv/bin/python scripts/run_reasoning_benchmark.py \
    --model qwen3:4b-instruct-2507 \
    --output-dir evidence/v1.0.0-rc.4/reasoning \
    --metrics-output evidence/v1.0.0-rc.4/metrics/reasoning_benchmark.json \
    --resume

No cloud provider is used.  The script refuses non-loopback Ollama URLs and has
no external fallback.  Raw local outputs, failures and timeouts are preserved.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.benchmark.corpus import load_corpus  # noqa: E402
from pvcfo.benchmark.reasoning import (  # noqa: E402
    DEFAULT_LOCAL_BASE_URL,
    DEFAULT_LOCAL_MODEL,
    DEFAULT_LOCAL_OPTIONS,
    FAMILIES,
    SYSTEM_PROMPT,
    LocalOllamaClient,
    aggregate_scores,
    build_hybrid_response,
    compact_metrics,
    compute_task_answer,
    file_sha256,
    known_evidence_refs,
    load_profile_states,
    load_tasks,
    paired_incremental,
    render_messages,
    response_schema,
    score_response,
    utc_now_iso,
    write_jsonl,
)
from pvcfo.config import Settings  # noqa: E402
from pvcfo.core.canonical import canonical_json, sha256_hex  # noqa: E402

DEFAULT_TASKS = ROOT / "datasets" / "synthetic" / "reasoning_v1" / "tasks.jsonl"
DEFAULT_OUTPUT = ROOT / "evidence" / "v1.0.0-rc.4" / "reasoning"
DEFAULT_METRICS = ROOT / "evidence" / "v1.0.0-rc.4" / "metrics" / "reasoning_benchmark.json"
CORPUS_DIR = ROOT / "datasets" / "synthetic" / "corpus_v1"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(canonical_json(record) + "\n")


def _git_info() -> dict[str, Any]:
    import subprocess

    def run(*args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args], cwd=str(ROOT), capture_output=True, text=True, timeout=5, check=False
            )
            return proc.stdout.strip() if proc.returncode == 0 else None
        except Exception:  # noqa: BLE001
            return None

    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain")
    return {"commit": commit, "dirty": bool(status)}


def _failure_category(outcome: str) -> str:
    if outcome == "timeout":
        return "timeout"
    if outcome in {"parse_error", "invalid_response"}:
        return "parse_error"
    if outcome in {"http_error", "transport_error"}:
        return "provider_error"
    return "provider_error"


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _record_score_summary(scored: dict[str, Any]) -> dict[str, Any]:
    return {
        "score": scored["score"],
        "max_score": scored["max_score"],
        "earned": scored["earned"],
        "failure_categories": scored["failure_categories"],
        "evidence": scored["evidence"],
        "schema_valid": scored["schema_valid"],
        "status": scored["status"],
    }


def _freeze_payload(
    *,
    args: argparse.Namespace,
    tasks_path: Path,
    manifest_path: Path,
    tasks: list[dict[str, Any]],
) -> dict[str, Any]:
    schemas = {
        str(task["id"]): task.get("expected_answer_schema") for task in tasks
    }
    return {
        "benchmark": "reasoning_v1",
        "release": "v1.0.0-rc.4",
        "created_at": utc_now_iso(),
        "tasks_path": str(tasks_path),
        "tasks_file_sha256": file_sha256(tasks_path),
        "dataset_manifest_path": str(manifest_path),
        "dataset_manifest_sha256": file_sha256(manifest_path),
        "task_count": len(tasks),
        "response_schema_bundle_sha256": sha256_hex(canonical_json(schemas)),
        "system_prompt_sha256": sha256_hex(SYSTEM_PROMPT),
        "model": args.model,
        "base_url": args.base_url,
        "options": {
            "temperature": args.temperature,
            "seed": args.seed,
            "num_predict": args.num_predict,
            "num_ctx": args.num_ctx,
            "num_thread": args.num_thread,
            "num_batch": args.num_batch,
        },
        "timeout_seconds": args.timeout_seconds,
        "keep_alive": args.keep_alive,
        "local_only": True,
        "external_fallback_used": False,
    }


def _check_freeze(freeze: dict[str, Any], payload: dict[str, Any]) -> None:
    keys = (
        "tasks_file_sha256",
        "dataset_manifest_sha256",
        "response_schema_bundle_sha256",
        "system_prompt_sha256",
        "model",
        "base_url",
        "options",
    )
    mismatches = [key for key in keys if freeze.get(key) != payload.get(key)]
    if mismatches:
        raise SystemExit(
            "Frozen configuration mismatch for existing run: " + ", ".join(mismatches)
        )


def _render_evidence_readme(report: dict[str, Any]) -> str:
    arms = report["arms"]
    coverage = report["coverage"]
    lines = [
        "# PV-1206 advanced financial-reasoning benchmark evidence",
        "",
        "> **Separate research benchmark.** This is **not** the frozen acceptance benchmark",
        "> and it does **not** alter AC-09/AC-10 or any release gate. Synthetic data only.",
        "> Local Ollama only; no cloud or paid calls; no external fallback.",
        "",
        f"- Generated: `{report['generated_at']}`",
        f"- Tasks: **{report['tasks_total']}** ({report['tasks_dev']} dev, {report['tasks_heldout']} heldout)",
        f"- Run status: **{'COMPLETE' if coverage['local_llm_coverage'] >= 1.0 else 'PARTIAL'}** "
        f"(local LLM completed {coverage['local_llm_completed']}/{coverage['tasks_total']})",
        f"- Model: `{report['model']['model']}` (digest `{report['model'].get('digest')}`)",
        f"- Local-only: `{report['local_only']}`; external fallback used: `{report['external_fallback_used']}`",
        "",
        "## Scores",
        "",
        "| Arm | Mean score | Coverage | Evidence precision | Evidence recall |",
        "|---|---:|---:|---:|---:|",
    ]
    for name in ("deterministic_baseline", "local_llm", "hybrid"):
        arm = arms[name]
        lines.append(
            f"| {name} | {arm['mean_score']:.4f} | {arm['coverage']:.4f} | "
            f"{arm['evidence_precision']:.4f} | {arm['evidence_recall']:.4f} |"
        )
    lines.extend(
        [
            "",
            f"- Local-LLM requests: {coverage['local_llm_attempted']}; completed: "
            f"{coverage['local_llm_completed']}; timeouts: {coverage['local_llm_timeouts']}; "
            f"failures: {coverage['local_llm_failed']}.",
            f"- Local-LLM coverage: **{coverage['local_llm_coverage']:.4f}**",
            "",
            "## Incremental value",
            "",
        ]
    )
    for key, value in report["incremental_value"].items():
        lines.append(
            f"- `{key}`: paired tasks {value['paired_tasks']}, delta {value['delta']}, "
            f"wins {value['wins']}, losses {value['losses']}, ties {value['ties']}."
        )
    lines.extend(
        [
            "",
            "## Files",
            "",
            "- `raw/deterministic_baseline.jsonl` - deterministic engine responses and scores",
            "- `raw/local_llm.jsonl` - raw local model responses, failures and timeouts",
            "- `raw/hybrid.jsonl` - deterministic+LLM hybrid responses and scores",
            "- `scores.json` - per-task atomic criteria results",
            "- `task_manifest.json`, `task_rubric.json`, `tasks.sha256` - frozen dataset snapshot",
            "- `config.json`, `freeze.json` - frozen model/run configuration",
            "- `report.json` - full detailed report",
            "- `checksums.sha256` - SHA-256 of evidence files",
            "",
            "## Limitations",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.append("")
    return "\n".join(lines)


def _write_checksums(output_dir: Path) -> None:
    rows: list[str] = []
    for path in sorted(output_dir.rglob("*")):
        if not path.is_file() or path.name == "checksums.sha256":
            continue
        rows.append(f"{file_sha256(path)}  {path.relative_to(output_dir).as_posix()}")
    (output_dir / "checksums.sha256").write_text("\n".join(rows) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--metrics-output", default=str(DEFAULT_METRICS))
    parser.add_argument("--model", default=DEFAULT_LOCAL_MODEL)
    parser.add_argument("--base-url", default=DEFAULT_LOCAL_BASE_URL)
    parser.add_argument("--temperature", type=float, default=DEFAULT_LOCAL_OPTIONS["temperature"])
    parser.add_argument("--seed", type=int, default=DEFAULT_LOCAL_OPTIONS["seed"])
    parser.add_argument("--num-predict", type=int, default=DEFAULT_LOCAL_OPTIONS["num_predict"])
    parser.add_argument("--num-ctx", type=int, default=DEFAULT_LOCAL_OPTIONS["num_ctx"])
    parser.add_argument("--num-thread", type=int, default=DEFAULT_LOCAL_OPTIONS["num_thread"])
    parser.add_argument("--num-batch", type=int, default=DEFAULT_LOCAL_OPTIONS["num_batch"])
    parser.add_argument("--timeout-seconds", type=float, default=300.0)
    parser.add_argument("--keep-alive", default="1h")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--skip-llm", action="store_true", help="run deterministic baseline only")
    parser.add_argument("--max-tasks", type=int, default=None)
    parser.add_argument("--task-ids", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    tasks_path = Path(args.tasks).resolve()
    manifest_path = tasks_path.parent / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"Dataset manifest missing: {manifest_path}")
    all_tasks = load_tasks(tasks_path)
    selected_ids = {item.strip() for item in str(args.task_ids).split(",") if item.strip()} if args.task_ids else None
    tasks = [
        task
        for task in all_tasks
        if (selected_ids is None or str(task["id"]) in selected_ids)
    ]
    if args.max_tasks:
        tasks = tasks[: args.max_tasks]
    if not tasks:
        raise SystemExit("No tasks selected")
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = output_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    freeze_path = output_dir / "freeze.json"
    if freeze_path.is_file() and not args.resume:
        raise SystemExit(
            f"{output_dir} already contains a frozen run; use --resume or a different --output-dir"
        )
    payload = _freeze_payload(
        args=args, tasks_path=tasks_path, manifest_path=manifest_path, tasks=all_tasks
    )
    if freeze_path.is_file():
        existing_freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
        _check_freeze(existing_freeze, payload)
        freeze = existing_freeze
    else:
        freeze = payload
        _write_json(freeze_path, freeze)
    config = {
        **freeze,
        "generated_at": utc_now_iso(),
        "git": _git_info(),
        "model_prompt": "pvcfo-reasoning-v1",
        "message_template": "system+user with canonical JSON context",
        "llm_receives_typed_reference": False,
    }
    _write_json(output_dir / "config.json", config)
    # Copy frozen dataset metadata into the evidence directory.
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    _write_json(output_dir / "task_manifest.json", manifest)
    rubric_path = tasks_path.parent / "rubric.json"
    if rubric_path.is_file():
        _write_json(output_dir / "task_rubric.json", json.loads(rubric_path.read_text(encoding="utf-8")))
    (output_dir / "tasks.sha256").write_text(
        f"{file_sha256(tasks_path)}  {tasks_path.name}\n", encoding="utf-8"
    )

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
    profile_ids = sorted({str(task["profile_id"]) for task in tasks})
    temp_root = Path(tempfile.mkdtemp(prefix="pvcfo-reasoning-run-"))
    client = LocalOllamaClient(
        base_url=args.base_url,
        model=args.model,
        timeout_seconds=args.timeout_seconds,
        options={
            "temperature": args.temperature,
            "seed": args.seed,
            "num_predict": args.num_predict,
            "num_ctx": args.num_ctx,
            "num_thread": args.num_thread,
            "num_batch": args.num_batch,
        },
        keep_alive=args.keep_alive,
    )
    model_info = client.verify_model()
    config["model_verification"] = model_info
    _write_json(output_dir / "config.json", config)
    _write_json(output_dir / "freeze.json", {**freeze, "model_verification": model_info})
    if not model_info.get("verified"):
        print(json.dumps({"model_verification": model_info}, indent=2), file=sys.stderr)
        if not args.skip_llm:
            shutil.rmtree(temp_root, ignore_errors=True)
            raise SystemExit("Local model is not available; refusing to run a non-local fallback")
    try:
        states = load_profile_states(corpus, settings, profile_ids, temp_root)
        known = {profile_id: known_evidence_refs(state) for profile_id, state in states.items()}
        baseline_path = raw_dir / "deterministic_baseline.jsonl"
        existing_baseline = _read_jsonl(baseline_path) if args.resume else []
        baseline_by_id = {str(record["task_id"]): record for record in existing_baseline}
        baseline_records: list[dict[str, Any]] = []
        for task in tasks:
            state = states[str(task["profile_id"])]
            started = time.perf_counter()
            error = None
            try:
                response = compute_task_answer(task, state)
                latency_ms = (time.perf_counter() - started) * 1000.0
                scored = score_response(
                    task, response, known_refs=known[str(task["profile_id"])]
                )
            except Exception as exc:  # noqa: BLE001 - preserve baseline failures honestly
                latency_ms = (time.perf_counter() - started) * 1000.0
                error = f"{type(exc).__name__}: {exc}"
                response = None
                scored = score_response(
                    task,
                    None,
                    known_refs=known[str(task["profile_id"])],
                    record_error="provider_error",
                )
            record = {
                "arm": "deterministic_baseline",
                "task_id": str(task["id"]),
                "family": str(task["family"]),
                "split": str(task["split"]),
                "profile_id": str(task["profile_id"]),
                "outcome": "error" if error else "ok",
                "error": error,
                "latency_ms": round(latency_ms, 2),
                "response": response,
                "scoring": scored,
                **_record_score_summary(scored),
            }
            baseline_by_id[str(task["id"])] = record
        baseline_records = [
            baseline_by_id[str(task["id"])]
            for task in all_tasks
            if str(task["id"]) in baseline_by_id
        ]
        write_jsonl(baseline_path, baseline_records)
        selected_task_ids = {str(task["id"]) for task in tasks}
        baseline_report_records = [
            record
            for record in baseline_records
            if str(record["task_id"]) in selected_task_ids
        ]

        llm_path = raw_dir / "local_llm.jsonl"
        existing_llm = _read_jsonl(llm_path) if args.resume else []
        all_llm_records = list(existing_llm)
        last_llm = {str(record["task_id"]): record for record in all_llm_records}
        hybrid_path = raw_dir / "hybrid.jsonl"
        existing_hybrid = _read_jsonl(hybrid_path) if args.resume else []
        last_hybrid = {str(record["task_id"]): record for record in existing_hybrid}
        if not args.skip_llm:
            for task in tasks:
                task_id = str(task["id"])
                previous = last_llm.get(task_id)
                retry = bool(args.retry_failed and previous and previous.get("outcome") != "ok")
                if previous is not None and not retry:
                    continue
                state = states[str(task["profile_id"])]
                context = task["context"]
                messages = render_messages(task, context)
                schema = response_schema(task)
                completion = client.complete(messages, schema)
                prompt_sha = sha256_hex(
                    canonical_json({"system": SYSTEM_PROMPT, "messages": messages})
                )
                record: dict[str, Any] = {
                    "arm": "local_llm",
                    "task_id": task_id,
                    "family": str(task["family"]),
                    "split": str(task["split"]),
                    "profile_id": str(task["profile_id"]),
                    "outcome": completion.outcome,
                    "error": completion.error,
                    "latency_ms": round(completion.latency_ms, 2),
                    "model": completion.model or args.model,
                    "prompt_sha256": prompt_sha,
                    "response_schema_sha256": sha256_hex(canonical_json(schema)),
                    "raw_content": completion.content,
                    "usage": completion.usage,
                }
                if completion.outcome == "ok" and isinstance(completion.parsed, dict):
                    scored = score_response(
                        task,
                        completion.parsed,
                        known_refs=known[str(task["profile_id"])],
                    )
                    record.update(
                        {
                            "parsed": completion.parsed,
                            "response": completion.parsed,
                            "scoring": scored,
                            **_record_score_summary(scored),
                        }
                    )
                    hybrid_response = build_hybrid_response(
                        task,
                        baseline_by_id[task_id]["response"] or {},
                        completion.parsed,
                        known[str(task["profile_id"])],
                    )
                    hybrid_scored = score_response(
                        task,
                        hybrid_response,
                        known_refs=known[str(task["profile_id"])],
                    )
                    hybrid_record = {
                        "arm": "hybrid",
                        "task_id": task_id,
                        "family": str(task["family"]),
                        "split": str(task["split"]),
                        "profile_id": str(task["profile_id"]),
                        "outcome": "ok",
                        "latency_ms": 0.0,
                        "response": hybrid_response,
                        "scoring": hybrid_scored,
                        **_record_score_summary(hybrid_scored),
                    }
                    last_hybrid[task_id] = hybrid_record
                else:
                    if completion.outcome == "ok":
                        record["outcome"] = "parse_error"
                        record["error"] = "model JSON was not an object"
                    category = _failure_category(record["outcome"])
                    scored = score_response(
                        task,
                        None,
                        known_refs=known[str(task["profile_id"])],
                        record_error=category,
                    )
                    record["scoring"] = scored
                    record.update(_record_score_summary(scored))
                all_llm_records.append(record)
                last_llm[task_id] = record
                _append_jsonl(llm_path, record)
                if task_id in last_hybrid:
                    _append_jsonl(hybrid_path, last_hybrid[task_id])
                print(
                    f"[reasoning] task={task_id} outcome={record['outcome']} "
                    f"score={record.get('score')} latency_ms={record.get('latency_ms')}",
                    file=sys.stderr,
                )
        if last_hybrid:
            # Retried runs may append; keep the latest record per task across
            # the full task file so chunked/resumed runs do not drop evidence.
            write_jsonl(
                hybrid_path,
                [
                    last_hybrid[str(task["id"])]
                    for task in all_tasks
                    if str(task["id"]) in last_hybrid
                ],
            )
        llm_records = [last_llm[str(task["id"])] for task in tasks if str(task["id"]) in last_llm]
        hybrid_records = [last_hybrid[str(task["id"])] for task in tasks if str(task["id"]) in last_hybrid]
        llm_completed = [
            record
            for record in llm_records
            if record.get("outcome") == "ok" and isinstance(record.get("response"), dict)
        ]
        hybrid_completed = [
            record for record in hybrid_records if record.get("outcome") == "ok"
        ]
        baseline_scored = [
            record
            for record in baseline_report_records
            if isinstance(record.get("score"), (int, float))
        ]
        arms = {
            "deterministic_baseline": aggregate_scores(
                baseline_scored, tasks, arm="deterministic_baseline"
            ),
            "local_llm": aggregate_scores(llm_completed, tasks, arm="local_llm"),
            "hybrid": aggregate_scores(hybrid_completed, tasks, arm="hybrid"),
        }
        incremental = {
            "local_llm_vs_deterministic": paired_incremental(
                tasks, baseline_scored, llm_completed
            ),
            "hybrid_vs_deterministic": paired_incremental(
                tasks, baseline_scored, hybrid_completed
            ),
        }
        per_family: dict[str, Any] = {}
        for family in FAMILIES:
            family_tasks = [task for task in tasks if task["family"] == family]
            if not family_tasks:
                continue
            baseline_family = [
                record
                for record in baseline_scored
                if str(record.get("family")) == family and str(record["task_id"]) in {str(t["id"]) for t in family_tasks}
            ]
            llm_family = [
                record
                for record in llm_completed
                if str(record.get("family")) == family
            ]
            hybrid_family = [
                record
                for record in hybrid_completed
                if str(record.get("family")) == family
            ]
            per_family[family] = {
                "tasks": len(family_tasks),
                "deterministic_baseline_score": round(
                    _mean([float(record["score"]) for record in baseline_family]), 6
                ),
                "local_llm_score": round(
                    _mean([float(record["score"]) for record in llm_family]), 6
                ),
                "hybrid_score": round(
                    _mean([float(record["score"]) for record in hybrid_family]), 6
                ),
                "local_llm_coverage": round(len(llm_family) / len(family_tasks), 6),
                "incremental_local_llm_vs_baseline": paired_incremental(
                    family_tasks, baseline_family, llm_family
                ),
                "incremental_hybrid_vs_baseline": paired_incremental(
                    family_tasks, baseline_family, hybrid_family
                ),
            }
        failures = [
            {
                "task_id": record["task_id"],
                "arm": record.get("arm"),
                "outcome": record.get("outcome"),
                "error": record.get("error"),
                "latency_ms": record.get("latency_ms"),
                "failure_categories": record.get("failure_categories", []),
            }
            for record in llm_records
            if record.get("outcome") != "ok"
        ]
        timeouts = [record["task_id"] for record in llm_records if record.get("outcome") == "timeout"]
        completed_by_split = {
            split: sum(1 for record in llm_completed if record.get("split") == split)
            for split in ("dev", "heldout")
        }
        split_totals = {
            split: sum(1 for task in tasks if task["split"] == split)
            for split in ("dev", "heldout")
        }
        coverage = {
            "tasks_total": len(tasks),
            "tasks_dev": split_totals["dev"],
            "tasks_heldout": split_totals["heldout"],
            "local_llm_completed_dev": completed_by_split["dev"],
            "local_llm_completed_heldout": completed_by_split["heldout"],
            "local_llm_coverage_dev": round(completed_by_split["dev"] / split_totals["dev"], 6)
            if split_totals["dev"]
            else 0.0,
            "local_llm_coverage_heldout": round(
                completed_by_split["heldout"] / split_totals["heldout"], 6
            )
            if split_totals["heldout"]
            else 0.0,
            "deterministic_baseline_scored": len(baseline_scored),
            "local_llm_attempted": len(llm_records),
            "local_llm_completed": len(llm_completed),
            "local_llm_failed": len(failures),
            "local_llm_timeouts": len(timeouts),
            "local_llm_coverage": round(len(llm_completed) / len(tasks), 6),
            "hybrid_completed": len(hybrid_completed),
            "hybrid_coverage": round(len(hybrid_completed) / len(tasks), 6),
        }
        model = {
            "model": args.model,
            "base_url": args.base_url,
            "loopback_only": True,
            "options": {
                "temperature": args.temperature,
                "seed": args.seed,
                "num_predict": args.num_predict,
                "num_ctx": args.num_ctx,
                "num_thread": args.num_thread,
                "num_batch": args.num_batch,
            },
            "digest": model_info.get("digest"),
            "details": model_info.get("details"),
            "ollama_version": model_info.get("ollama_version"),
            "verification": model_info,
        }
        generated_at = utc_now_iso()
        limitations = [
            "Separate research benchmark; NOT a replacement for the frozen acceptance benchmark and not used to alter AC-09/AC-10.",
            "The deterministic baseline receives the typed task reference and uses the local engine; the local LLM receives only the natural-language prompt plus a minimized evidence context. This tests incremental analytical value, not NLU parity.",
            "The local LLM is a small quantized model running on CPU; latency, truncation and short-answer quality reflect that constraint and shared CPU contention.",
            "Scoring is deterministic and rubric-based; explanation quality uses keyword heuristics, not an LLM judge or semantic evaluation.",
            "Expected answers and the rubric were authored on dev; held-out expected answers were computed programmatically from the frozen corpus without tuning prompts on held-out LLM results.",
            "Synthetic data only; no cloud or paid calls; no external fallback provider.",
            "No statistical significance, calibrated confidence or production-quality claim is made from this research benchmark.",
        ]
        if coverage["local_llm_coverage"] < 1.0:
            unattempted = (
                coverage["tasks_total"]
                - coverage["local_llm_completed"]
                - coverage["local_llm_failed"]
            )
            limitations.append(
                f"Local-LLM coverage is partial: {coverage['local_llm_completed']}/{coverage['tasks_total']} completed, "
                f"{coverage['local_llm_failed']} failed, {max(0, unattempted)} not attempted, "
                f"{coverage['local_llm_timeouts']} timeout(s). Coverage is {coverage['local_llm_coverage']:.4f}; "
                "scores use completed tasks only and must not be read as full-set results."
            )
        report = {
            "benchmark": "reasoning_v1",
            "release": "v1.0.0-rc.4",
            "label": "local-only research benchmark",
            "generated_at": generated_at,
            "commit": _git_info().get("commit"),
            "git": _git_info(),
            "tasks_total": len(tasks),
            "tasks_dev": coverage["tasks_dev"],
            "tasks_heldout": coverage["tasks_heldout"],
            "families": {
                family: sum(1 for task in tasks if task["family"] == family)
                for family in FAMILIES
            },
            "model": model,
            "arms": arms,
            "per_family": per_family,
            "incremental_value": incremental,
            "coverage": coverage,
            "failures": failures,
            "timeouts": timeouts,
            "local_only": True,
            "external_fallback_used": False,
            "limitations": limitations,
            "config": config,
            "dataset": {
                "tasks_file_sha256": file_sha256(tasks_path),
                "dataset_manifest_sha256": file_sha256(manifest_path),
                "task_manifest": manifest,
            },
        }
        _write_json(output_dir / "report.json", report)
        _write_json(output_dir / "metrics.json", compact_metrics(report))
        scores_path = output_dir / "scores.json"
        _write_json(
            scores_path,
            {
                "baseline": [
                    {
                        "task_id": record["task_id"],
                        "score": record.get("score"),
                        "scoring": record.get("scoring"),
                    }
                    for record in baseline_records
                ],
                "local_llm": [
                    {
                        "task_id": record["task_id"],
                        "outcome": record.get("outcome"),
                        "score": record.get("score"),
                        "scoring": record.get("scoring"),
                    }
                    for record in llm_records
                ],
                "hybrid": [
                    {
                        "task_id": record["task_id"],
                        "score": record.get("score"),
                        "scoring": record.get("scoring"),
                    }
                    for record in hybrid_records
                ],
            },
        )
        metrics_path = Path(args.metrics_output).resolve()
        _write_json(metrics_path, compact_metrics(report))
        (output_dir / "README.md").write_text(_render_evidence_readme(report), encoding="utf-8")
        _write_checksums(output_dir)
        summary = {
            "tasks_total": report["tasks_total"],
            "coverage": coverage,
            "deterministic_baseline_score": arms["deterministic_baseline"]["mean_score"],
            "local_llm_score": arms["local_llm"]["mean_score"],
            "hybrid_score": arms["hybrid"]["mean_score"],
            "incremental_value": incremental,
            "timeouts": timeouts,
            "metrics": str(metrics_path),
            "output_dir": str(output_dir),
        }
        print(json.dumps(summary, indent=2))
        return 2 if coverage["local_llm_coverage"] < 1.0 and not args.skip_llm else 0
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
