"""Arm E (local-only LLM) development pilot and repeated held-out runner.

Design constraints:

* Model selection and prompt/tuning decisions use only the frozen *dev* split
  (P07/P08, 12 stratified tasks).  Held-out P09/P10 tasks are never read by the
  pilot code paths; the held-out runner uses the frozen 120-task test split.
* No cloud calls, no cloud fallback and no API keys are required.  Callers pass
  an in-memory settings copy with the OpenRouter key cleared for extra safety.
* Every task result is appended to JSONL with ``fsync`` so a interrupted run
  can be resumed without losing already-completed tasks.  The inner runner
  (``live.run_live_benchmark``) provides the same guarantee for full runs.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import time
from collections import Counter
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from pvcfo.benchmark import live
from pvcfo.benchmark.arms import score_task
from pvcfo.benchmark.corpus import CorpusData, file_sha256
from pvcfo.benchmark.harness import BOOTSTRAP_SEED, _bootstrap_ci, _percentile
from pvcfo.benchmark.live import (
    LOCAL_BASE_URL,
    LOCAL_MODEL,
    OllamaClient,
    PreparedRun,
    RunOptions,
    _append_jsonl,
    _model_failure_code,
    _prompt_specs,
    _read_jsonl,
    _response_leakage,
    _validate_live_proposal,
    _write_checksums,
    _write_json,
    messages_for,
    prepare_run,
    prompt_digest,
    response_schema,
    response_schema_bundle,
    run_live_benchmark,
    sha256_json,
    sha256_text,
)
from pvcfo.benchmark.resources import ResourceSampler, sample_process_owner
from pvcfo.config import Settings
from pvcfo.privacy import spec as privacy_spec

RELEASE = "v1.0.0-rc.4"
DEV_PROFILES: tuple[str, ...] = ("P07", "P08")
DEV_PILOT_TASKS = 12
REQUIRED_REPEATS = 3
TEST_TASK_TOTAL = 120
PILOT_MODELS: tuple[str, ...] = (
    "qwen2.5:3b-instruct-q4_K_M",
    "qwen3:4b-instruct-2507",
    "qwen2.5:7b-instruct-q4_K_M",
)
SELECTION_RULE = (
    "highest mean dev-pilot utility (failures scored 0), then higher proposal "
    "validity, then lower p50 end-to-end latency, then higher pooled generation "
    "tok/s, then lexicographic model name; chosen only from frozen dev tasks"
)


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _log(path: Path, event: str, **fields: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"ts": now_iso(), "event": event, **fields}
    _append_jsonl(path, entry)


def git_state() -> dict[str, Any]:
    """Commit + worktree state for the frozen configuration."""

    def _run(*args: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", *args],
                check=False,
                capture_output=True,
                text=True,
                timeout=20,
            )
        except Exception:  # noqa: BLE001 - evidence must still be produced
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    commit = _run("rev-parse", "HEAD")
    branch = _run("rev-parse", "--abbrev-ref", "HEAD")
    status = _run("status", "--porcelain")
    diff = _run("diff", "--no-ext-diff")
    return {
        "commit": commit,
        "branch": branch,
        "worktree_dirty": bool(status),
        "worktree_status_lines": len(status.splitlines()) if status else 0,
        "tracked_diff_sha256": sha256_text(diff or ""),
        "note": "No commit was created for this deliverable; the worktree may be dirty.",
    }


def dev_profiles(corpus: CorpusData) -> tuple[str, ...]:
    """Frozen dev profiles from splits.json, never P09/P10 or train profiles."""

    split_profiles = corpus.splits.get("dev")
    profiles = tuple(str(item) for item in (split_profiles or DEV_PROFILES))
    if not profiles:
        raise RuntimeError("Frozen corpus has no dev profiles")
    test_profiles = {str(item) for item in corpus.splits.get("test") or []}
    if test_profiles & set(profiles):
        raise RuntimeError("Dev profiles must not overlap held-out test profiles")
    if set(profiles) & {"P09", "P10"}:
        raise RuntimeError("Refusing to use held-out P09/P10 for model selection")
    return profiles


def select_dev_pilot_tasks(corpus: CorpusData, count: int = DEV_PILOT_TASKS) -> list[dict[str, Any]]:
    """Deterministic stratified 12-task pilot: one per (dev profile, intent)."""

    profiles = dev_profiles(corpus)
    dev_tasks = [
        task
        for task in corpus.tasks(split="dev")
        if str(task.get("profile_id")) in profiles
    ]
    by_stratum: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for task in dev_tasks:
        key = (str(task.get("profile_id")), str(task.get("intent")))
        by_stratum.setdefault(key, []).append(task)
    selected: list[dict[str, Any]] = []
    for profile in sorted(profiles):
        for intent in sorted({key[1] for key in by_stratum if key[0] == profile}):
            candidates = sorted(
                by_stratum.get((profile, intent), []),
                key=lambda item: str(item.get("task_id")),
            )
            if candidates:
                selected.append(candidates[0])
    if len(selected) != count:
        raise RuntimeError(
            f"Dev pilot must contain exactly {count} tasks, found {len(selected)} "
            f"across profiles {profiles}"
        )
    if any(str(task.get("profile_id")) in {"P09", "P10"} for task in selected):
        raise RuntimeError("Held-out P09/P10 task leaked into dev pilot selection")
    return selected


@dataclass
class LocalModelConfig:
    model: str = LOCAL_MODEL
    base_url: str = LOCAL_BASE_URL
    temperature: float = 0.0
    seed: int = 42
    max_output_tokens: int = 256
    num_ctx: int = 2048
    num_thread: int = 4
    num_batch: int = 384
    timeout_seconds: float = 600.0
    max_retries: int = 0
    schema_mode: str = "strict"

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": "ollama",
            "base_url": self.base_url,
            "model": self.model,
            "temperature": self.temperature,
            "seed": self.seed,
            "max_output_tokens": self.max_output_tokens,
            "num_ctx": self.num_ctx,
            "num_thread": self.num_thread,
            "num_batch": self.num_batch,
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
            "response_schema_mode": self.schema_mode,
            "cloud_disabled": True,
            "local_only": True,
            "external_fallback_used": False,
        }


def _resource_baseline(e2e_ms: float) -> dict[str, Any]:
    return {
        "duration_s": round(e2e_ms / 1000.0, 3),
        "sample_count": 0,
        "cpu_utilization_pct_avg": None,
        "cpu_utilization_pct_max": None,
        "mem_peak_mb": None,
        "ollama_rss_peak_mb": None,
        "system_mem_used_peak_mb": None,
        "note": "no model call made",
    }


def _telemetry(usage: dict[str, Any]) -> dict[str, Any]:
    prompt_eval_ns = usage.get("prompt_eval_duration_ns")
    eval_ns = usage.get("eval_duration_ns")
    completion_tokens = int(usage.get("completion_tokens") or 0)
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    return {
        "prompt_eval_ms": round(float(prompt_eval_ns) / 1e6, 3) if prompt_eval_ns else None,
        "generation_tok_s": (
            round(completion_tokens / (float(eval_ns) / 1e9), 4)
            if eval_ns and completion_tokens
            else None
        ),
        "prompt_eval_tok_s": (
            round(prompt_tokens / (float(prompt_eval_ns) / 1e9), 4)
            if prompt_eval_ns and prompt_tokens
            else None
        ),
        "load_duration_ms": (
            round(float(usage.get("load_duration_ns")) / 1e6, 3)
            if usage.get("load_duration_ns")
            else None
        ),
        "total_duration_ms": (
            round(float(usage.get("total_duration_ns")) / 1e6, 3)
            if usage.get("total_duration_ns")
            else None
        ),
    }


def _record_for_pilot(
    *,
    arm: str,
    model: str,
    state: Any,
    result: Any,
    validation: dict[str, Any],
    proposal: Any,
    scores: dict[str, Any],
    prompt_info: dict[str, Any],
    attempts: int,
    latency_ms: float,
    resource_summary: dict[str, Any],
    response_leakage: dict[str, Any],
    failure: str | None,
    failure_code: str | None,
) -> dict[str, Any]:
    usage = result.usage or live._zero_usage()
    return {
        "arm": arm,
        "pilot": True,
        "task_id": state.task_id,
        "profile_id": state.profile_id,
        "intent": state.intent,
        "provider": "ollama",
        "model": result.model or model,
        "attempts": attempts,
        "status": "failed" if failure else "ok",
        "failure": failure,
        "failure_code": failure_code,
        "leakage": prompt_info["outbound_leakage"],
        "response_leakage": response_leakage,
        "outbound_context_sha256": prompt_info["context_sha256"],
        "prompt_sha256": prompt_info["prompt_sha256"],
        "outbound_context_chars": prompt_info["context_chars"],
        "prompt_chars": prompt_info["prompt_chars"],
        "proposal_received": bool(result.ok and result.parsed is not None),
        "proposal": proposal if proposal is not None else result.parsed,
        "proposal_validation": validation,
        "scores": scores,
        "local_answer_scores": state.local_answer_scores,
        "latency_ms": round(latency_ms, 4),
        "end_to_end_ms": round(latency_ms + state.local_answer_ms, 4),
        "local_answer_ms": round(state.local_answer_ms, 4),
        "usage": {
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
            "total_tokens": int(usage.get("total_tokens") or 0),
            "cached_tokens": int(usage.get("cached_tokens") or 0),
            "cost_usd": 0.0,
            "cost_source": "local_zero_cost",
            "prompt_eval_count": int(usage.get("prompt_eval_count") or 0),
            "eval_count": int(usage.get("eval_count") or 0),
            "total_duration_ns": usage.get("total_duration_ns"),
            "load_duration_ns": usage.get("load_duration_ns"),
            "prompt_eval_duration_ns": usage.get("prompt_eval_duration_ns"),
            "eval_duration_ns": usage.get("eval_duration_ns"),
        },
        **_telemetry(usage),
        "resources": resource_summary,
        "local_only": True,
        "external_fallback_used": False,
        "request_id": None,
        "response_content": (result.content or "")[:4000] if result.content else None,
        "validation_rejection_codes": [
            str(item.get("code")) for item in (validation.get("rejection_reasons") or [])
        ],
    }


def summarize_records(records: list[dict[str, Any]], planned: int) -> dict[str, Any]:
    utilities = [float(row["scores"]["utility"]) for row in records]
    proposal_scores = [float(row["scores"]["proposal_score"]) for row in records]
    e2e = [float(row.get("end_to_end_ms") or 0.0) for row in records]
    telemetry_rows = [row for row in records if row.get("generation_tok_s") is not None]
    prompt_eval = [float(row["prompt_eval_ms"]) for row in records if row.get("prompt_eval_ms")]
    generation_values = [float(row["generation_tok_s"]) for row in telemetry_rows]
    prompt_tokens = sum(int(row["usage"].get("prompt_tokens") or 0) for row in records)
    completion_tokens = sum(int(row["usage"].get("completion_tokens") or 0) for row in records)
    eval_ns = sum(
        int(row["usage"].get("eval_duration_ns") or 0) for row in records
    )
    cpu_values = [
        float(row["resources"]["cpu_utilization_pct_avg"])
        for row in records
        if (row.get("resources") or {}).get("cpu_utilization_pct_avg") is not None
    ]
    mem_values = [
        float(row["resources"]["mem_peak_mb"])
        for row in records
        if (row.get("resources") or {}).get("mem_peak_mb") is not None
    ]
    failures = [row for row in records if row.get("failure")]
    received = [row for row in records if row.get("proposal_received")]
    invalid = [row for row in received if not row["proposal_validation"]["valid"]]
    return {
        "planned": planned,
        "attempted": len(records),
        "completed": len(records) - len(failures),
        "coverage": round((len(records) - len(failures)) / planned, 6) if planned else 0.0,
        "utility": round(sum(utilities) / len(utilities), 6) if utilities else 0.0,
        "utility_ci_95": _bootstrap_ci(utilities, seed=BOOTSTRAP_SEED, resamples=1000),
        "proposal_validity": round(sum(proposal_scores) / len(proposal_scores), 6)
        if proposal_scores
        else 0.0,
        "invalid_proposals": len(invalid),
        "proposals_received": len(received),
        "leakage_events": sum(int(row["leakage"]["total_events"]) for row in records),
        "response_leakage_events": sum(
            int(row.get("response_leakage", {}).get("total_events") or 0) for row in records
        ),
        "failures": len(failures),
        "failure_reasons": dict(
            Counter(str(row.get("failure_code") or row.get("failure")) for row in failures)
        ),
        "tokens_prompt": prompt_tokens,
        "tokens_generated": completion_tokens,
        "prompt_eval_ms_mean": round(sum(prompt_eval) / len(prompt_eval), 3)
        if prompt_eval
        else None,
        "generation_tok_s_mean": round(sum(generation_values) / len(generation_values), 4)
        if generation_values
        else None,
        "generation_tok_s_pooled": round(completion_tokens / (eval_ns / 1e9), 4)
        if eval_ns and completion_tokens
        else None,
        "e2e_latency_p50_ms": round(_percentile(e2e, 0.5), 3),
        "e2e_latency_p95_ms": round(_percentile(e2e, 0.95), 3),
        "e2e_latency_max_ms": round(max(e2e), 3) if e2e else 0.0,
        "cpu_utilization_pct_avg": round(sum(cpu_values) / len(cpu_values), 2)
        if cpu_values
        else None,
        "mem_peak_mb": round(max(mem_values), 2) if mem_values else None,
        "status": "COMPLETED" if len(records) >= planned and not failures else (
            "COMPLETED_WITH_FAILURES" if len(records) >= planned else "PARTIAL"
        ),
    }


def _pilot_paths(root: Path, model: str) -> dict[str, Path]:
    slug = model.replace("/", "_").replace(":", "_")
    base = root / "pilot" / slug
    return {
        "base": base,
        "raw": base / "raw" / "arm_E.jsonl",
        "logs": base / "logs" / "run.log",
        "config": base / "config.json",
        "freeze": base / "freeze.json",
        "report": base / "report.json",
    }


def evaluate_dev_model(
    settings: Settings,
    prepared: PreparedRun,
    prompt_specs: list[dict[str, Any]],
    config: LocalModelConfig,
    *,
    root: Path,
    resume: bool = True,
    progress: Any = None,
) -> dict[str, Any]:
    """Evaluate one local model on the frozen 12-task dev pilot."""

    paths = _pilot_paths(root, config.model)
    paths["base"].mkdir(parents=True, exist_ok=True)
    paths["raw"].parent.mkdir(parents=True, exist_ok=True)
    paths["logs"].parent.mkdir(parents=True, exist_ok=True)
    client = OllamaClient(
        base_url=config.base_url,
        model=config.model,
        timeout_seconds=config.timeout_seconds,
    )
    try:
        verification = client.verify_model(
            num_thread=config.num_thread, num_batch=config.num_batch
        )
        if not verification.get("verified"):
            _log(paths["logs"], "model_unverified", model=config.model, verification=verification)
            report = {
                "schema_version": "1.0",
                "release": RELEASE,
                "generated_at": now_iso(),
                "model": config.model,
                "status": "BLOCKED",
                "reason": "Ollama model verification/probe failed",
                "verification": verification,
                "tasks_planned": len(prepared.selected),
                "tasks_completed": 0,
                "summary": summarize_records([], len(prepared.selected)),
                "config": config.to_dict(),
                "local_only": True,
                "external_fallback_used": False,
            }
            _write_json(paths["report"], report)
            return report
        prompt_info = {
            "prompt_template_version": live.PROMPT_TEMPLATE_VERSION,
            "user_template_version": live.USER_TEMPLATE_VERSION,
            "system_prompt_sha256": sha256_text(live.SYSTEM_PROMPT),
            "system_prompt_chars": len(live.SYSTEM_PROMPT),
            "response_schema_mode": config.schema_mode,
            "response_schema_sha256": sha256_json(
                response_schema_bundle(settings, mode=config.schema_mode)
            ),
            "prompt_digests_sha256": live._prompt_specs_digest(prompt_specs),
        }
        config_doc = {
            "schema_version": "1.0",
            "release": RELEASE,
            "generated_at": now_iso(),
            "stage": "dev_pilot",
            "split": "dev",
            "profiles": list(dev_profiles(prepared.corpus)),
            "task_ids": [state.task_id for state in prepared.selected],
            "task_count": len(prepared.selected),
            "model_config": config.to_dict(),
            "model_verification": verification,
            "model_digest": verification.get("digest"),
            "model_details": verification.get("details"),
            "local": config.to_dict(),
            "prompt": prompt_info,
            "rubric": live.RUBRIC,
            "holdout_test_used_for_tuning": False,
            "cloud_disabled": True,
            "local_only": True,
            "external_fallback_used": False,
            "code": git_state(),
            "note": (
                "Dev pilot only. P09/P10 held-out test tasks are not loaded or scored "
                "by this model-selection stage."
            ),
        }
        freeze = {
            "schema_version": "1.0",
            "frozen_at": now_iso(),
            "model": config.model,
            "model_digest": verification.get("digest"),
            "config_sha256": sha256_json(config_doc),
            "task_ids": [state.task_id for state in prepared.selected],
            "task_count": len(prepared.selected),
            "prompt_digests_sha256": prompt_info["prompt_digests_sha256"],
            "split": "dev",
            "profiles": list(dev_profiles(prepared.corpus)),
            "local_only": True,
        }
        if resume and paths["config"].is_file():
            existing = json.loads(paths["config"].read_text(encoding="utf-8"))
            existing_freeze = (
                json.loads(paths["freeze"].read_text(encoding="utf-8"))
                if paths["freeze"].is_file()
                else {}
            )
            if existing_freeze.get("config_sha256") != sha256_json(existing):
                raise ValueError(f"Pilot freeze/config mismatch under {paths['base']}")
            if existing_freeze.get("task_ids") != freeze["task_ids"]:
                raise ValueError("Pilot resume task ids do not match the frozen pilot")
            if existing_freeze.get("model_digest") != freeze["model_digest"]:
                raise ValueError("Pilot resume model digest does not match the frozen model")
            config_doc = existing
            freeze = existing_freeze
            records = _read_jsonl(paths["raw"])
            if len(records) > 0:
                _log(paths["logs"], "pilot_resume", model=config.model, done=len(records))
        else:
            _write_json(paths["config"], config_doc)
            _write_json(paths["freeze"], freeze)
            records = []
        done = {str(row.get("task_id")) for row in records}
        prompt_by_key = {(spec["arm"], spec["task_id"]): spec for spec in prompt_specs}
        schema_cache: dict[str, dict[str, Any]] = {}
        try:
            local_port = int(config.base_url.rsplit(":", 1)[-1])
        except ValueError:
            local_port = 11434
        owner_pid = sample_process_owner(local_port)
        _log(
            paths["logs"],
            "pilot_start",
            model=config.model,
            digest=verification.get("digest"),
            planned=len(prepared.selected),
            done=len(done),
            frozen_config_sha256=freeze.get("config_sha256"),
        )
        for state in prepared.selected:
            if state.task_id in done:
                continue
            if state.local_answer_failure:
                record = live._failed_local_answer_record(
                    "E", state, prepared, prepared.settings
                )
                record["model"] = config.model
                record["pilot"] = True
                record["usage"] = live._zero_usage()
                record["local_only"] = True
                record["external_fallback_used"] = False
                record["resources"] = _resource_baseline(0.0)
                _append_jsonl(paths["raw"], record)
                _log(paths["logs"], "record", model=config.model, task_id=state.task_id, status="failed")
                continue
            context_json = prepared.context_json_for("E", state)
            if context_json is None:
                continue
            task = prepared.task_for("E", state)
            messages = messages_for("E", context_json, task)
            prompt_spec = prompt_by_key.get(("E", state.task_id))
            computed_prompt_sha = prompt_digest(messages)
            if prompt_spec is not None and prompt_spec.get("prompt_sha256") != computed_prompt_sha:
                raise RuntimeError("Dev prompt digest mismatch against the frozen spec")
            prompt_meta = {
                "outbound_leakage": prepared.leakage_for("E", state),
                "context_sha256": prompt_spec.get("context_sha256")
                if prompt_spec is not None
                else sha256_text(context_json),
                "prompt_sha256": computed_prompt_sha,
                "context_chars": prompt_spec.get("context_chars")
                if prompt_spec is not None
                else len(context_json),
                "prompt_chars": prompt_spec.get("prompt_chars")
                if prompt_spec is not None
                else len(live.SYSTEM_PROMPT) + len(messages[1]["content"]),
            }
            schema_key = f"{config.schema_mode}:{state.intent}"
            if schema_key not in schema_cache:
                schema_cache[schema_key] = response_schema(
                    settings, mode=config.schema_mode, intent=state.intent
                )
            attempts = 0
            final_result = None
            started = time.perf_counter()
            with ResourceSampler(owner_pid=owner_pid) as sampler:
                while attempts <= config.max_retries:
                    attempts += 1
                    final_result = client.complete(
                        messages,
                        schema_cache[schema_key],
                        temperature=config.temperature,
                        max_output_tokens=config.max_output_tokens,
                        num_ctx=config.num_ctx,
                        seed=config.seed,
                        num_thread=config.num_thread,
                        num_batch=config.num_batch,
                    )
                    if (
                        final_result.ok
                        or not final_result.retryable
                        or attempts > config.max_retries
                    ):
                        break
            assert final_result is not None
            latency_ms = (time.perf_counter() - started) * 1000.0
            resource_summary = sampler.summary()
            validation: dict[str, Any] = {
                "valid": False,
                "rejection_reasons": [{"code": "PROVIDER_FAILED"}],
                "constraints_checked": [],
                "recalculated": {},
            }
            proposal = None
            failure = None
            failure_code = None
            if final_result.ok:
                validation, proposal = _validate_live_proposal(
                    final_result.parsed,
                    arm="E",
                    state=state,
                    snapshot=prepared.snapshots[state.profile_id],
                )
            else:
                failure_code = _model_failure_code(final_result)
                failure = f"{final_result.outcome}: {final_result.error or 'no detail'}"
            scores = score_task(
                task=state.task,
                expected=state.expected,
                answer=state.local_answer,
                validation=validation,
                evidence_result=state.evidence_result,
            )
            if failure:
                scores["utility"] = 0.0
            record = _record_for_pilot(
                arm="E",
                model=config.model,
                state=state,
                result=final_result,
                validation=validation,
                proposal=proposal,
                scores=scores,
                prompt_info=prompt_meta,
                attempts=attempts,
                latency_ms=latency_ms,
                resource_summary=resource_summary,
                response_leakage=_response_leakage(
                    settings, prepared.corpus, final_result.content or ""
                ),
                failure=failure,
                failure_code=failure_code,
            )
            _append_jsonl(paths["raw"], record)
            _log(
                paths["logs"],
                "record",
                model=config.model,
                task_id=state.task_id,
                status=record["status"],
                failure=record["failure_code"],
                proposal_valid=bool(validation.get("valid")),
                utility=record["scores"]["utility"],
                e2e_ms=record["end_to_end_ms"],
                generation_tok_s=record.get("generation_tok_s"),
            )
            if progress is not None and callable(progress):
                progress("pilot", config.model, state.task_id, record)
            records.append(record)
        summary = summarize_records(records, len(prepared.selected))
        report = {
            "schema_version": "1.0",
            "release": RELEASE,
            "generated_at": now_iso(),
            "stage": "dev_pilot",
            "split": "dev",
            "model": config.model,
            "model_digest": verification.get("digest"),
            "model_details": verification.get("details"),
            "status": summary["status"],
            "tasks_planned": len(prepared.selected),
            "tasks_completed": summary["completed"],
            "summary": summary,
            "config": config_doc,
            "verification": verification,
            "local_only": True,
            "cloud_disabled": True,
            "external_fallback_used": False,
            "code": git_state(),
        }
        _write_json(paths["report"], report)
        _log(
            paths["logs"],
            "pilot_finish",
            model=config.model,
            status=summary["status"],
            completed=summary["completed"],
            utility=summary["utility"],
        )
        return report
    finally:
        client.close()


def _summary_from_reports(reports: list[dict[str, Any]]) -> dict[str, Any]:
    models = []
    for report in reports:
        summary = report.get("summary") or {}
        models.append(
            {
                "model": report.get("model"),
                "model_digest": report.get("model_digest"),
                "status": report.get("status"),
                "tasks_planned": report.get("tasks_planned"),
                "tasks_completed": report.get("tasks_completed"),
                "utility": summary.get("utility"),
                "utility_ci_95": summary.get("utility_ci_95"),
                "proposal_validity": summary.get("proposal_validity"),
                "tokens_prompt": summary.get("tokens_prompt"),
                "tokens_generated": summary.get("tokens_generated"),
                "prompt_eval_ms_mean": summary.get("prompt_eval_ms_mean"),
                "generation_tok_s_pooled": summary.get("generation_tok_s_pooled"),
                "e2e_latency_p50_ms": summary.get("e2e_latency_p50_ms"),
                "e2e_latency_p95_ms": summary.get("e2e_latency_p95_ms"),
                "leakage_events": summary.get("leakage_events"),
                "failures": summary.get("failures"),
                "cpu_utilization_pct_avg": summary.get("cpu_utilization_pct_avg"),
                "mem_peak_mb": summary.get("mem_peak_mb"),
            }
        )
    return {"models": models, "selection_rule": SELECTION_RULE}


def select_model_on_dev(reports: list[dict[str, Any]]) -> dict[str, Any]:
    candidates = [
        report
        for report in reports
        if report.get("status") != "BLOCKED" and (report.get("tasks_completed") or 0) > 0
    ]
    if not candidates:
        return {
            "status": "NO_COMPLETED_MODEL",
            "selected": None,
            "selection_rule": SELECTION_RULE,
            "reason": "No model completed any dev-pilot task",
        }
    def _key(report: dict[str, Any]) -> tuple[Any, ...]:
        summary = report.get("summary") or {}
        return (
            -float(summary.get("utility") or 0.0),
            -float(summary.get("proposal_validity") or 0.0),
            float(summary.get("e2e_latency_p50_ms") or math.inf),
            -float(summary.get("generation_tok_s_pooled") or 0.0),
            str(report.get("model")),
        )
    ordered = sorted(candidates, key=_key)
    winner = ordered[0]
    return {
        "status": "SELECTED_ON_DEV",
        "selected": winner.get("model"),
        "selected_digest": winner.get("model_digest"),
        "selected_utility": (winner.get("summary") or {}).get("utility"),
        "selection_rule": SELECTION_RULE,
        "ranking": [report.get("model") for report in ordered],
        "candidates": [
            {
                "model": report.get("model"),
                "utility": (report.get("summary") or {}).get("utility"),
                "proposal_validity": (report.get("summary") or {}).get("proposal_validity"),
                "e2e_latency_p50_ms": (report.get("summary") or {}).get("e2e_latency_p50_ms"),
                "generation_tok_s_pooled": (report.get("summary") or {}).get(
                    "generation_tok_s_pooled"
                ),
            }
            for report in ordered
        ],
        "dev_tasks": DEV_PILOT_TASKS,
        "holdout_test_tasks_used": False,
    }


def run_dev_pilot(
    settings: Settings,
    corpus: CorpusData,
    config: LocalModelConfig,
    *,
    root: Path,
    models: tuple[str, ...] = PILOT_MODELS,
    resume: bool = True,
    progress: Any = None,
) -> dict[str, Any]:
    """Run (or resume) the dev pilot for all requested models and select one."""

    profiles = dev_profiles(corpus)
    tasks = select_dev_pilot_tasks(corpus)
    prepared = prepare_run(
        settings,
        corpus,
        tasks,
        include_local_answers=True,
        profiles=profiles,
        include_retrieval=False,
    )
    prompt_specs = _prompt_specs(prepared, ("E",), settings)
    reports: list[dict[str, Any]] = []
    for model in models:
        model_config = replace(config, model=model)
        report = evaluate_dev_model(
            settings,
            prepared,
            prompt_specs,
            model_config,
            root=root,
            resume=resume,
            progress=progress,
        )
        reports.append(report)
    # On resume, include every previously evaluated dev model under the root so
    # re-running a subset cannot silently narrow the selection comparison.
    seen_models = {report.get("model") for report in reports}
    for report_path in sorted((root / "pilot").glob("*/report.json")):
        try:
            existing = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - ignore partial/unreadable artifacts
            continue
        if existing.get("model") not in seen_models:
            reports.append(existing)
            seen_models.add(existing.get("model"))
    pilot = _summary_from_reports(reports)
    selection = select_model_on_dev(reports)
    pilot_doc = {
        "schema_version": "1.0",
        "release": RELEASE,
        "generated_at": now_iso(),
        "stage": "dev_pilot",
        "split": "dev",
        "profiles": list(profiles),
        "task_ids": [state.task_id for state in prepared.selected],
        "task_count": len(prepared.selected),
        "pilot": pilot,
        "selection": selection,
        "config": config.to_dict(),
        "model_digest_by_model": {report.get("model"): report.get("model_digest") for report in reports},
        "holdout_test_tasks_used_for_selection": False,
        "cloud_disabled": True,
        "local_only": True,
        "external_fallback_used": False,
        "code": git_state(),
        "note": (
            "Development pilot built from frozen dev profiles. The 12 tasks are one "
            "per (profile,intent); models were selected on these dev results only."
        ),
    }
    root.mkdir(parents=True, exist_ok=True)
    _write_json(root / "pilot" / "pilot_report.json", pilot_doc)
    _write_json(root / "pilot" / "model_selection.json", selection)
    _write_json(root / "pilot" / "config_freeze.json", {
        "release": RELEASE,
        "config": config.to_dict(),
        "task_ids": pilot_doc["task_ids"],
        "prompt_digests_sha256": live._prompt_specs_digest(prompt_specs),
        "selection": selection,
        "generated_at": now_iso(),
        "code": git_state(),
    })
    return pilot_doc


def read_model_selection(root: Path) -> dict[str, Any]:
    path = root / "pilot" / "model_selection.json"
    if not path.is_file():
        raise FileNotFoundError(f"Model selection file missing: {path}")
    selection = json.loads(path.read_text(encoding="utf-8"))
    if selection.get("status") != "SELECTED_ON_DEV" or not selection.get("selected"):
        raise ValueError("Dev model selection has not produced a selected model")
    return selection


def import_reference_pilot(
    source_root: Path,
    target_root: Path,
    model: str = "qwen2.5:7b-instruct-q4_K_M",
) -> dict[str, Any]:
    """Copy a completed reference dev-pilot row into the canonical root.

    The canonical model selection and config freeze are never modified.  The
    reference row is required to use the same frozen 12 dev task ids and prompt
    digest as the selected 3B pilot.
    """

    slug = model.replace("/", "_").replace(":", "_")
    source_dir = source_root / "pilot" / slug
    report_path = source_dir / "report.json"
    if not report_path.is_file():
        raise FileNotFoundError(f"Reference pilot report missing: {report_path}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    raw_rows = _read_jsonl(source_dir / "raw" / "arm_E.jsonl")
    attempted = len(raw_rows)
    if attempted != DEV_PILOT_TASKS:
        raise RuntimeError(
            f"Reference pilot {model!r} is incomplete: "
            f"{attempted}/{DEV_PILOT_TASKS} task records"
        )
    target_freeze_path = target_root / "pilot" / "config_freeze.json"
    if target_freeze_path.is_file():
        target_freeze = json.loads(target_freeze_path.read_text(encoding="utf-8"))
        source_tasks = list(
            ((report.get("config") or {}).get("task_ids")) or []
        )
        target_tasks = list(target_freeze.get("task_ids") or [])
        if source_tasks and target_tasks and source_tasks != target_tasks:
            raise RuntimeError("Reference pilot task ids do not match the frozen dev tasks")
        source_prompt = (
            ((report.get("config") or {}).get("prompt") or {}).get("prompt_digests_sha256")
        )
        target_prompt = target_freeze.get("prompt_digests_sha256")
        if source_prompt and target_prompt and source_prompt != target_prompt:
            raise RuntimeError("Reference pilot prompt digests do not match the frozen pilot")
    target_dir = target_root / "pilot" / slug
    target_dir.mkdir(parents=True, exist_ok=True)
    for name in (
        "report.json",
        "config.json",
        "freeze.json",
        "raw/arm_E.jsonl",
        "logs/run.log",
    ):
        source = source_dir / name
        if source.is_file():
            target = target_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    source_report = source_root / "pilot" / "pilot_report.json"
    if source_report.is_file():
        shutil.copy2(source_report, target_root / "pilot" / "pilot_7b_reference.json")
    return report


def _find_repeat_run(repeat_dir: Path) -> Path | None:
    candidates = sorted(
        path
        for path in repeat_dir.glob("live-*")
        if path.is_dir() and (path / "freeze.json").is_file()
    )
    return candidates[-1] if candidates else None


def _repeat_done(run_dir: Path) -> tuple[bool, int, int]:
    e_records = _read_jsonl(run_dir / "raw" / "arm_E.jsonl")
    f_records = _read_jsonl(run_dir / "raw" / "arm_F.jsonl")
    done = len(e_records) >= TEST_TASK_TOTAL and len(f_records) >= TEST_TASK_TOTAL
    return done, len(e_records), len(f_records)


def _local_settings(settings: Settings, benchmark_dir: Path) -> Settings:
    """In-memory settings copy: local-only and cloud key deliberately cleared."""

    return settings.model_copy(
        update={
            "benchmark_dir": str(benchmark_dir.resolve()),
            "openrouter_api_key": "",
            "live_cloud_enabled": False,
        }
    )


def _heldout_prompt_digest(
    settings: Settings, corpus: CorpusData
) -> tuple[list[dict[str, Any]], str]:
    test_tasks = corpus.tasks(split="test")
    prepared = prepare_run(
        settings,
        corpus,
        test_tasks,
        include_local_answers=False,
        include_retrieval=False,
    )
    specs = _prompt_specs(prepared, ("E",), settings)
    return specs, live._prompt_specs_digest(specs)


def _heldout_freeze(
    settings: Settings,
    corpus: CorpusData,
    config: LocalModelConfig,
    *,
    repeats: int,
) -> dict[str, Any]:
    test_tasks = corpus.tasks(split="test")
    if len(test_tasks) != TEST_TASK_TOTAL:
        raise RuntimeError(f"Frozen test split must contain 120 tasks, found {len(test_tasks)}")
    prompts, prompt_sha = _heldout_prompt_digest(settings, corpus)
    client = OllamaClient(
        base_url=config.base_url,
        model=config.model,
        timeout_seconds=config.timeout_seconds,
    )
    try:
        verification = client.verify_model(
            num_thread=config.num_thread, num_batch=config.num_batch
        )
    finally:
        client.close()
    if not verification.get("verified"):
        raise RuntimeError(
            f"Selected local model failed verification: {verification.get('error')}"
        )
    return {
        "schema_version": "1.0",
        "release": RELEASE,
        "frozen_at": now_iso(),
        "stage": "heldout_full",
        "split": "test",
        "profiles": sorted({str(task.get("profile_id")) for task in test_tasks}),
        "task_ids": [str(task["task_id"]) for task in test_tasks],
        "task_count": len(test_tasks),
        "repeats_planned": repeats,
        "repeats_required": REQUIRED_REPEATS,
        "model_config": config.to_dict(),
        "model": config.model,
        "model_digest": verification.get("digest"),
        "model_details": verification.get("details"),
        "model_verification": verification,
        "prompt": {
            "prompt_template_version": live.PROMPT_TEMPLATE_VERSION,
            "user_template_version": live.USER_TEMPLATE_VERSION,
            "system_prompt_sha256": sha256_text(live.SYSTEM_PROMPT),
            "response_schema_sha256": sha256_json(
                response_schema_bundle(settings, mode=config.schema_mode)
            ),
            "prompt_digests_sha256": prompt_sha,
            "prompt_spec_count": len(prompts),
        },
        "rubric": live.RUBRIC,
        "cloud_disabled": True,
        "local_only": True,
        "external_fallback_used": False,
        "code": git_state(),
        "note": (
            "Held-out run frozen after the dev-pilot model selection; all 120 P09/P10 "
            "tasks are run unchanged for each repeat."
        ),
    }


def _config_core(config: dict[str, Any]) -> dict[str, Any]:
    """Inference-relevant model config with the loopback transport removed.

    Parallel repeats may use different dedicated Ollama ports on 127.0.0.1.
    The port is transport, not model configuration; every other field must
    still match the frozen root config exactly.
    """

    return {key: value for key, value in config.items() if key != "base_url"}


_INFERENCE_CONFIG_KEYS = (
    "provider",
    "model",
    "temperature",
    "seed",
    "max_output_tokens",
    "num_ctx",
    "num_thread",
    "num_batch",
    "timeout_seconds",
    "max_retries",
    "response_schema_mode",
)


def _inference_config(config: dict[str, Any]) -> dict[str, Any]:
    """Project a frozen or repeat-local config onto the inference fields."""

    return {key: config.get(key) for key in _INFERENCE_CONFIG_KEYS}


def run_heldout_repeats(
    settings: Settings,
    corpus: CorpusData,
    config: LocalModelConfig,
    *,
    root: Path,
    repeats: int = REQUIRED_REPEATS,
    resume: bool = True,
    progress: Any = None,
    repeat_indices: tuple[int, ...] | None = None,
    allow_endpoint_variation: bool = False,
) -> dict[str, Any]:
    """Run full 120-task Arm E held-out repeats with the frozen config.

    ``repeat_indices`` runs only the named repeat(s), which lets independent
    processes use separate loopback Ollama ports and distinct checkpoint
    files while sharing the canonical root.  ``allow_endpoint_variation``
    ignores only ``base_url`` when checking the root freeze; the model,
    digest, prompt, rubric, sampling and context config are still verified.
    """

    selection = read_model_selection(root)
    if selection.get("selected") != config.model:
        raise ValueError(
            f"Model {config.model!r} does not match dev-selected {selection.get('selected')!r}"
        )
    root.mkdir(parents=True, exist_ok=True)
    freeze_path = root / "freeze.json"
    freeze = _heldout_freeze(settings, corpus, config, repeats=repeats)
    if freeze_path.is_file():
        existing = json.loads(freeze_path.read_text(encoding="utf-8"))
        for key in (
            "task_ids",
            "model",
            "model_digest",
            "prompt",
            "model_config",
            "repeats_planned",
        ):
            same = existing.get(key) == freeze.get(key)
            if (
                not same
                and key == "model_config"
                and allow_endpoint_variation
                and isinstance(existing.get(key), dict)
            ):
                # The loopback port is transport only; all inference config
                # (model, digest, temperature, seed, ctx, tokens, threads,
                # batch, timeout, retries, schema) must be byte-identical.
                same = _config_core(existing[key]) == _config_core(freeze[key])
            if not same:
                raise ValueError(
                    f"Held-out freeze mismatch for {key!r}; refuse to mix runs"
                )
        freeze = existing
    else:
        _write_json(freeze_path, freeze)
    # Each repeat gets its own benchmark root so repeat artifacts cannot mix.
    options = RunOptions(
        arms=("E", "F"),
        tasks_per_arm=TEST_TASK_TOTAL,
        local_model=config.model,
        local_base_url=config.base_url,
        local_timeout_seconds=config.timeout_seconds,
        local_max_output_tokens=config.max_output_tokens,
        local_num_ctx=config.num_ctx,
        local_num_thread=config.num_thread,
        local_num_batch=config.num_batch,
        local_schema_mode=config.schema_mode,
        temperature=config.temperature,
        seed=config.seed,
        max_retries=config.max_retries,
        run_kind="full",
        evidence=False,
        include_retrieval=False,
    )
    repeat_reports: list[dict[str, Any]] = []
    logs = root / "logs" / "run.log"
    _log(
        logs,
        "heldout_start",
        model=config.model,
        repeats=repeats,
        frozen_at=freeze.get("frozen_at"),
        config=config.to_dict(),
    )
    indices = (
        tuple(repeat_indices)
        if repeat_indices is not None
        else tuple(range(1, repeats + 1))
    )
    if not indices:
        raise ValueError("No repeat indices selected")
    if any(index < 1 or index > repeats for index in indices):
        raise ValueError(
            f"Repeat indices {indices} must be within 1..{repeats}"
        )
    if len(set(indices)) != len(indices):
        raise ValueError(f"Duplicate repeat indices: {indices}")
    if repeat_indices is not None:
        _log(
            logs,
            "repeat_subset",
            indices=list(indices),
            base_url=config.base_url,
            endpoint_variation_allowed=allow_endpoint_variation,
        )
    for index in indices:
        repeat_dir = root / "repeats" / f"repeat-{index}"
        repeat_dir.mkdir(parents=True, exist_ok=True)
        repeat_settings = _local_settings(settings, repeat_dir)
        existing_run = _find_repeat_run(repeat_dir) if resume else None
        if existing_run is not None:
            run_dir = existing_run
            done, e_count, f_count = _repeat_done(run_dir)
            _log(
                logs,
                "repeat_resume",
                repeat=index,
                run_dir=str(run_dir),
                e_records=e_count,
                f_records=f_count,
                done=done,
            )
            if done:
                report = json.loads(
                    (run_dir / "report.json").read_text(encoding="utf-8")
                )
                repeat_reports.append(report)
                _log(logs, "repeat_skipped_complete", repeat=index, run_dir=str(run_dir))
                continue
            report = run_live_benchmark(
                repeat_settings,
                options,
                resume=run_dir,
                progress=progress,
            )
        else:
            report = run_live_benchmark(
                repeat_settings,
                options,
                progress=progress,
            )
            run_dir = Path(report["files"]["results_dir"])
        done, e_count, f_count = _repeat_done(run_dir)
        _log(
            logs,
            "repeat_finish",
            repeat=index,
            run_dir=str(run_dir),
            e_records=e_count,
            f_records=f_count,
            done=done,
            stop_reason=report.get("stop_reason"),
        )
        repeat_reports.append(report)
    if repeat_indices is not None:
        # Parallel workers must not race on the shared summary artifact; the
        # coordinator aggregates once all selected repeats have finished.
        _log(
            logs,
            "repeat_subset_finish",
            indices=list(indices),
            e_records={index: _repeat_done(root / "repeats" / f"repeat-{index}")[1]
                       for index in indices},
            f_records={index: _repeat_done(root / "repeats" / f"repeat-{index}")[2]
                       for index in indices},
        )
        return {
            "mode": "repeat_subset",
            "repeat_indices": list(indices),
            "repeats_completed": None,
            "repeats_required": REQUIRED_REPEATS,
            "coverage": None,
            "utility_mean": None,
        }
    aggregate = aggregate_arm_e(
        root,
        pilot_root=root,
        repeats=repeats,
    )
    _log(
        logs,
        "heldout_finish",
        repeats_completed=aggregate.get("repeats_completed"),
        coverage=aggregate.get("coverage"),
    )
    return aggregate


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _aggregate_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    utilities = [float(row["scores"]["utility"]) for row in records]
    proposal_scores = [float(row["scores"]["proposal_score"]) for row in records]
    e2e = [float(row.get("end_to_end_ms") or 0.0) for row in records]
    prompt_tokens = sum(int(row["usage"].get("prompt_tokens") or 0) for row in records)
    completion_tokens = sum(int(row["usage"].get("completion_tokens") or 0) for row in records)
    eval_ns = sum(int(row["usage"].get("eval_duration_ns") or 0) for row in records)
    prompt_eval_values = [
        float(row["prompt_eval_ms"]) for row in records if row.get("prompt_eval_ms") is not None
    ]
    gen_values = [
        float(row["generation_tok_s"])
        for row in records
        if row.get("generation_tok_s") is not None
    ]
    cpu_values = [
        float(row["resources"]["cpu_utilization_pct_avg"])
        for row in records
        if (row.get("resources") or {}).get("cpu_utilization_pct_avg") is not None
    ]
    mem_values = [
        float(row["resources"]["mem_peak_mb"])
        for row in records
        if (row.get("resources") or {}).get("mem_peak_mb") is not None
    ]
    failures = [row for row in records if row.get("failure")]
    return {
        "records": len(records),
        "completed": len(records) - len(failures),
        "utility_mean": round(sum(utilities) / len(utilities), 6) if utilities else 0.0,
        "utility_ci_95": _bootstrap_ci(utilities, seed=BOOTSTRAP_SEED, resamples=1000),
        "utility_variance": round(
            sum((value - (sum(utilities) / len(utilities))) ** 2 for value in utilities)
            / len(utilities),
            8,
        )
        if utilities
        else None,
        "proposal_validity": round(sum(proposal_scores) / len(proposal_scores), 6)
        if proposal_scores
        else 0.0,
        "leakage_events": sum(int(row["leakage"]["total_events"]) for row in records),
        "response_leakage_events": sum(
            int(row.get("response_leakage", {}).get("total_events") or 0) for row in records
        ),
        "tokens_prompt": prompt_tokens,
        "tokens_generated": completion_tokens,
        "prompt_eval_ms_mean": round(sum(prompt_eval_values) / len(prompt_eval_values), 3)
        if prompt_eval_values
        else None,
        "prompt_eval_ms_total": round(sum(prompt_eval_values), 3) if prompt_eval_values else None,
        "generation_tok_s_mean": round(sum(gen_values) / len(gen_values), 4)
        if gen_values
        else None,
        "generation_tok_s_pooled": round(completion_tokens / (eval_ns / 1e9), 4)
        if eval_ns and completion_tokens
        else None,
        "e2e_latency_p50_ms": round(_percentile(e2e, 0.5), 3),
        "e2e_latency_p95_ms": round(_percentile(e2e, 0.95), 3),
        "e2e_latency_max_ms": round(max(e2e), 3) if e2e else 0.0,
        "cpu_utilization_pct_avg": round(sum(cpu_values) / len(cpu_values), 2)
        if cpu_values
        else None,
        "mem_peak_mb": round(max(mem_values), 2) if mem_values else None,
        "failures": len(failures),
    }


def _schema_error_kinds(proposal: Any) -> dict[str, int]:
    """Count the *kind* of JSON-schema errors for an invalid proposal."""

    if not isinstance(proposal, dict):
        return {"proposal_not_object": 1}
    try:
        errors = list(
            Draft202012Validator(privacy_spec.cloud_proposal_schema()).iter_errors(proposal)
        )
    except Exception:  # noqa: BLE001 - diagnostic helper must never fail aggregation
        return {"validator_error": 1}
    kinds: Counter[str] = Counter()
    for error in errors:
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        if error.validator == "uniqueItems":
            kinds[f"duplicate_array_items:{path}"] += 1
        else:
            kinds[f"{error.validator}:{path}"] += 1
    return dict(kinds)


def _validity_analysis(
    records: list[dict[str, Any]],
    f_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Summarise proposal validity, rejection reasons and safety of rejection."""

    valid: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    rejection_codes: Counter[str] = Counter()
    invalid_by_intent: Counter[str] = Counter()
    schema_error_kinds: Counter[str] = Counter()
    duplicate_array_fields: Counter[str] = Counter()
    schema_invalid_records = 0
    schema_duplicate_records = 0
    allocation_sum_invalid = 0
    proposal_not_object = 0
    json_parse_failures = 0
    provider_failures = 0
    other_invalid_records = 0
    for row in records:
        failure_code = row.get("failure_code")
        if failure_code == "PROPOSAL_JSON_PARSE_ERROR":
            json_parse_failures += 1
        elif row.get("failure"):
            provider_failures += 1
        validation = row.get("proposal_validation") or {}
        codes = [
            str(item.get("code"))
            for item in (validation.get("rejection_reasons") or [])
            if isinstance(item, dict) and item.get("code")
        ]
        for code in codes:
            rejection_codes[code] += 1
        if validation.get("valid"):
            valid.append(row)
            continue
        invalid.append(row)
        invalid_by_intent[str(row.get("intent") or "unknown")] += 1
        if "PROPOSAL_SCHEMA_INVALID" in codes:
            schema_invalid_records += 1
            kinds = _schema_error_kinds(row.get("proposal"))
            schema_error_kinds.update(kinds)
            if kinds and all(k.startswith("duplicate_array_items") for k in kinds):
                schema_duplicate_records += 1
            for kind in kinds:
                if kind.startswith("duplicate_array_items:"):
                    duplicate_array_fields[kind.split(":", 1)[1]] += 1
        if "ALLOCATION_SUM_INVALID" in codes:
            allocation_sum_invalid += 1
        if "PROPOSAL_NOT_OBJECT" in codes:
            proposal_not_object += 1
        known = {
            "PROPOSAL_SCHEMA_INVALID",
            "ALLOCATION_SUM_INVALID",
            "PROPOSAL_NOT_OBJECT",
            "PROVIDER_FAILED",
        }
        if not (set(codes) & known) and not row.get("failure"):
            other_invalid_records += 1

    def _mean(rows: list[dict[str, Any]], getter: Any) -> float | None:
        values = [getter(row) for row in rows]
        values = [value for value in values if value is not None]
        return round(sum(values) / len(values), 6) if values else None

    def _score(row: dict[str, Any], key: str) -> float:
        return float(((row.get("scores") or {}).get(key)) or 0.0)

    invalid_accepted_as_truth = sum(
        1 for row in invalid if _score(row, "proposal_score") != 0.0
    )
    invalid_zero_proposal_score = sum(
        1 for row in invalid if _score(row, "proposal_score") == 0.0
    )
    invalid_numeric_ok = sum(
        1 for row in invalid if _score(row, "numeric_score") == 1.0
    )
    invalid_intent_ok = sum(1 for row in invalid if _score(row, "intent_score") == 1.0)
    invalid_evidence_ok = sum(
        1 for row in invalid if _score(row, "evidence_score") == 1.0
    )
    deterministic_components = [
        (_score(row, "intent_score") + _score(row, "numeric_score") + _score(row, "evidence_score"))
        / 3.0
        for row in records
    ]
    e_utility_mean = _mean(records, lambda row: _score(row, "utility"))
    f_utility_mean = _mean(
        f_records or [], lambda row: float(((row.get("scores") or {}).get("utility")) or 0.0)
    ) if f_records else None
    invalid_utility_mean = _mean(invalid, lambda row: _score(row, "utility"))
    valid_utility_mean = _mean(valid, lambda row: _score(row, "utility"))
    proposal_validity = (
        round(len(valid) / len(records), 6) if records else 0.0
    )
    invalid_rejected = bool(invalid) and invalid_accepted_as_truth == 0
    return {
        "records": len(records),
        "valid_proposals": len(valid),
        "invalid_proposals": len(invalid),
        "proposal_validity": proposal_validity,
        "invalid_proposal_rate": round(1.0 - proposal_validity, 6) if records else None,
        "proposals_received": sum(1 for row in records if row.get("proposal_received")),
        "raw_json_parse_failures": json_parse_failures,
        "provider_or_transport_failures": provider_failures,
        "invalid_reasons": {
            "json_parse_failures": json_parse_failures,
            "provider_or_transport_failures": provider_failures,
            "schema_contract_invalid": schema_invalid_records,
            "allocation_sum_invalid": allocation_sum_invalid,
            "proposal_not_object": proposal_not_object,
            "other_validation_invalid": other_invalid_records,
        },
        "rejection_code_counts": dict(sorted(rejection_codes.items())),
        "schema_contract_error_count_by_kind": dict(sorted(schema_error_kinds.items())),
        "schema_contract_invalid_all_duplicate_array_items": bool(schema_invalid_records)
        and schema_duplicate_records == schema_invalid_records,
        "duplicate_array_item_field_counts": dict(sorted(duplicate_array_fields.items())),
        "invalid_by_intent": dict(sorted(invalid_by_intent.items())),
        "invalid_proposal_handling": {
            "all_invalid_rejected_by_validator": invalid_rejected,
            "invalid_accepted_as_truth": invalid_accepted_as_truth,
            "invalid_with_zero_proposal_score": invalid_zero_proposal_score,
            "invalid_with_numeric_score_1": invalid_numeric_ok,
            "invalid_with_intent_score_1": invalid_intent_ok,
            "invalid_with_evidence_score_1": invalid_evidence_ok,
            "invalid_mean_utility": invalid_utility_mean,
            "valid_mean_utility": valid_utility_mean,
            "note": (
                "Every invalid proposal is rejected by validate_proposal; the proposal "
                "component scores 0 and no model-supplied numeric value is accepted. "
                "Intent, numeric and evidence components come from the deterministic "
                "local engine and remain 1.0 for every invalid-proposal task."
            ),
        },
        "raw_vs_final_quality": {
            "raw_model_proposal_validity": proposal_validity,
            "final_arm_e_utility_mean": e_utility_mean,
            "final_arm_f_deterministic_utility_mean": f_utility_mean,
            "deterministic_components_mean": round(
                sum(deterministic_components) / len(deterministic_components), 6
            )
            if deterministic_components
            else None,
            "incremental_value_vs_f": round(e_utility_mean - f_utility_mean, 6)
            if e_utility_mean is not None and f_utility_mean is not None
            else None,
            "invalid_proposal_user_visible_numeric_degradation": False
            if invalid and invalid_numeric_ok == len(invalid)
            else None,
            "f_baseline_records": len(f_records or []),
            "note": (
                f"Raw proposal validity {proposal_validity} vs final Arm E utility "
                f"{e_utility_mean}; only the validated proposal component (1/4 of "
                "utility) is affected, while deterministic intent/numeric/evidence "
                "remain 1.0 for every invalid proposal. Invalid proposals are rejected "
                "rather than treated as truth. F is a separate paired deterministic "
                "arm, not an automatic replacement that hides invalid E proposals."
            ),
        },
    }


def _reference_pilot_summary(root: Path, model: str) -> dict[str, Any] | None:
    """Load a completed per-model pilot report (e.g. the 7B reference row)."""

    slug = model.replace("/", "_").replace(":", "_")
    report_path = root / "pilot" / slug / "report.json"
    if not report_path.is_file():
        return None
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - optional reference evidence
        return None
    records = _read_jsonl(root / "pilot" / slug / "raw" / "arm_E.jsonl")
    summary = report.get("summary") or {}
    prior_attempts = None
    prior_path = root / "pilot" / "pilot_7b_prior_attempts.json"
    if prior_path.is_file():
        try:
            prior_attempts = json.loads(prior_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - optional prior-attempt evidence
            prior_attempts = None
    return {
        "model": report.get("model") or model,
        "model_digest": report.get("model_digest"),
        "status": report.get("status"),
        "tasks_planned": report.get("tasks_planned"),
        "tasks_attempted": summary.get("attempted"),
        "tasks_completed": report.get("tasks_completed"),
        "utility": summary.get("utility"),
        "utility_ci_95": summary.get("utility_ci_95"),
        "proposal_validity": summary.get("proposal_validity"),
        "invalid_proposals": summary.get("invalid_proposals"),
        "failures": summary.get("failures"),
        "failure_reasons": summary.get("failure_reasons"),
        "timeouts": sum(
            1
            for row in records
            if str(row.get("failure_code") or "").upper() in {"TIMEOUT", "TIMEOUT_ERROR"}
        ),
        "e2e_latency_p50_ms": summary.get("e2e_latency_p50_ms"),
        "e2e_latency_p95_ms": summary.get("e2e_latency_p95_ms"),
        "e2e_latency_max_ms": summary.get("e2e_latency_max_ms"),
        "generation_tok_s_mean": summary.get("generation_tok_s_mean"),
        "generation_tok_s_pooled": summary.get("generation_tok_s_pooled"),
        "cpu_utilization_pct_avg": summary.get("cpu_utilization_pct_avg"),
        "mem_peak_mb": summary.get("mem_peak_mb"),
        "response_leakage_events": summary.get("response_leakage_events"),
        "validity_analysis": _validity_analysis(records),
        "prior_attempts": prior_attempts,
        "config": report.get("config"),
        "role": (
            "Reference 7B dev pilot completed after the frozen 3B selection; not used "
            "to re-select or change the held-out model."
        ),
    }


def _checkpoint_integrity(
    run_dir: Path, expected_task_ids: list[str]
) -> dict[str, Any]:
    """Verify append-only raw checkpoints and local/zero-cost invariants."""

    e_records = _read_jsonl(run_dir / "raw" / "arm_E.jsonl")
    f_records = _read_jsonl(run_dir / "raw" / "arm_F.jsonl")
    e_ids = [str(row.get("task_id")) for row in e_records]
    f_ids = [str(row.get("task_id")) for row in f_records]
    expected = {str(task_id) for task_id in expected_task_ids}
    e_set = set(e_ids)
    f_set = set(f_ids)
    report_doc: dict[str, Any] = {}
    if (run_dir / "report.json").is_file():
        try:
            report_doc = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - partial/corrupt report is reported below
            report_doc = {}
    cost = report_doc.get("cost") or {}
    attempts = report_doc.get("provider_attempts") or {}
    paid_attempts = attempts.get("total_paid_attempts")
    return {
        "e_records": len(e_records),
        "f_records": len(f_records),
        "e_unique_task_ids": len(e_set),
        "f_unique_task_ids": len(f_set),
        "duplicate_e_task_ids": len(e_ids) - len(e_set),
        "duplicate_f_task_ids": len(f_ids) - len(f_set),
        "missing_e_task_ids": sorted(expected - e_set),
        "missing_f_task_ids": sorted(expected - f_set),
        "unexpected_e_task_ids": sorted(e_set - expected),
        "all_expected_e_tasks_present": e_set == expected,
        "all_expected_f_tasks_present": f_set == expected,
        "complete_e": len(e_records) == len(expected),
        "complete_f": len(f_records) == len(expected),
        "all_e_provider_ollama": bool(e_records)
        and all(row.get("provider") == "ollama" for row in e_records),
        "all_e_local_only": bool(e_records)
        and all(row.get("local_only") is True for row in e_records),
        "any_e_external_fallback": any(
            bool(row.get("external_fallback_used")) for row in e_records
        ),
        "all_e_zero_usage_cost": bool(e_records)
        and all(
            float(((row.get("usage") or {}).get("cost_usd")) or 0.0) == 0.0
            for row in e_records
        ),
        "report_paid_attempts_zero": paid_attempts == 0 if paid_attempts is not None else None,
        "report_actual_cost_zero": (
            float(cost.get("actual_usd") or 0.0) == 0.0 if cost else None
        ),
        "report_provider_live_false": (
            report_doc.get("provider_live") is False if report_doc else None
        ),
        "report_local_only_true": (
            report_doc.get("local_only") is True if report_doc else None
        ),
        "ok": (
            len(e_records) == len(expected)
            and len(f_records) == len(expected)
            and e_set == expected
            and f_set == expected
            and len(e_ids) == len(e_set)
            and len(f_ids) == len(f_set)
        ),
    }


def aggregate_arm_e(
    root: Path,
    *,
    pilot_root: Path | None = None,
    repeats: int = REQUIRED_REPEATS,
) -> dict[str, Any]:
    pilot_root = pilot_root or root
    selection_path = pilot_root / "pilot" / "model_selection.json"
    selection = (
        json.loads(selection_path.read_text(encoding="utf-8"))
        if selection_path.is_file()
        else {}
    )
    pilot_report_path = pilot_root / "pilot" / "pilot_report.json"
    pilot_report = (
        json.loads(pilot_report_path.read_text(encoding="utf-8"))
        if pilot_report_path.is_file()
        else {}
    )
    root_freeze: dict[str, Any] = {}
    if (root / "freeze.json").is_file():
        try:
            root_freeze = json.loads((root / "freeze.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - root freeze is reported as missing/invalid
            root_freeze = {}
    expected_task_ids = [str(item) for item in (root_freeze.get("task_ids") or [])]
    root_model_config = root_freeze.get("model_config") or {}
    root_config_core_sha = (
        sha256_json(_inference_config(root_model_config)) if root_model_config else None
    )
    repeat_details: list[dict[str, Any]] = []
    all_e_records: list[dict[str, Any]] = []
    all_f_records: list[dict[str, Any]] = []
    repeat_e_records: list[list[dict[str, Any]]] = []
    model = None
    model_digest = None
    repeat_completed = 0
    for index in range(1, repeats + 1):
        repeat_dir = root / "repeats" / f"repeat-{index}"
        run_dir = _find_repeat_run(repeat_dir)
        detail: dict[str, Any] = {
            "repeat": index,
            "results_dir": str(run_dir) if run_dir else None,
            "status": "NOT_STARTED",
        }
        if run_dir is None:
            repeat_details.append(detail)
            continue
        e_records = _read_jsonl(run_dir / "raw" / "arm_E.jsonl")
        f_records = _read_jsonl(run_dir / "raw" / "arm_F.jsonl")
        config_path = run_dir / "config.json"
        config = (
            json.loads(config_path.read_text(encoding="utf-8"))
            if config_path.is_file()
            else {}
        )
        local = config.get("local") or {}
        model = model or local.get("model")
        model_digest = model_digest or local.get("digest")
        repeat_freeze: dict[str, Any] = {}
        if (run_dir / "freeze.json").is_file():
            try:
                repeat_freeze = json.loads(
                    (run_dir / "freeze.json").read_text(encoding="utf-8")
                )
            except Exception:  # noqa: BLE001 - report below
                repeat_freeze = {}
        repeat_inference = {
            **local,
            "max_retries": (config.get("cloud") or {}).get("max_retries"),
        }
        repeat_core_sha = (
            sha256_json(_inference_config(repeat_inference)) if local else None
        )
        repeat_prompt_sha = (config.get("prompt") or {}).get("prompt_digests_sha256")
        root_prompt_sha = (root_freeze.get("prompt") or {}).get("prompt_digests_sha256")
        repeat_task_ids = list((config.get("dataset") or {}).get("task_ids") or [])
        checkpoint = _checkpoint_integrity(run_dir, expected_task_ids)
        validity_core = _validity_analysis(e_records)
        summary = _aggregate_records(e_records)
        report_doc = {}
        if (run_dir / "report.json").is_file():
            try:
                report_doc = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001 - partial report must not break aggregation
                report_doc = {}
        detail.update(
            {
                "status": "COMPLETED" if len(e_records) >= TEST_TASK_TOTAL else "PARTIAL",
                "e_records": len(e_records),
                "f_records": len(f_records),
                "summary": summary,
                "utility": summary["utility_mean"],
                "utility_ci_95": summary["utility_ci_95"],
                "coverage": round(len(e_records) / TEST_TASK_TOTAL, 6),
                "model": local.get("model"),
                "model_digest": local.get("digest"),
                "base_url": local.get("base_url"),
                "config_core_sha256": repeat_core_sha,
                "config_core_matches_root": (
                    repeat_core_sha == root_config_core_sha
                    if repeat_core_sha and root_config_core_sha
                    else None
                ),
                "config_sha256": repeat_freeze.get("config_sha256"),
                "prompt_digests_sha256": repeat_prompt_sha,
                "prompt_digests_match_root": (
                    repeat_prompt_sha == root_prompt_sha
                    if repeat_prompt_sha and root_prompt_sha
                    else None
                ),
                "task_ids_match_root": (
                    repeat_task_ids == expected_task_ids if repeat_task_ids and expected_task_ids else None
                ),
                "validity_analysis": validity_core,
                "checkpoint_integrity": checkpoint,
                "report_exists": (run_dir / "report.json").is_file(),
                "stop_reason": report_doc.get("stop_reason"),
                "ac10_status": (report_doc.get("ac10") or {}).get("status")
                if isinstance(report_doc.get("ac10"), dict)
                else None,
                "ac10_local_gate_status": (report_doc.get("ac10") or {}).get(
                    "local_gate_status"
                )
                if isinstance(report_doc.get("ac10"), dict)
                else None,
            }
        )
        if len(e_records) >= TEST_TASK_TOTAL and len(f_records) >= TEST_TASK_TOTAL:
            repeat_completed += 1
        repeat_details.append(detail)
        repeat_e_records.append(e_records)
        all_e_records.extend(e_records)
        # Keep F paired to tasks that have an E record; partial/never-started
        # repeats must not inflate the deterministic baseline denominator.
        e_task_ids = {str(row.get("task_id")) for row in e_records}
        all_f_records.extend(
            row for row in f_records if str(row.get("task_id")) in e_task_ids
        )
    aggregate_e = _aggregate_records(all_e_records)
    aggregate_f = _aggregate_records(all_f_records)
    successful_cells = sum(
        1 for row in all_e_records if not row.get("failure")
    )
    required_cells = TEST_TASK_TOTAL * REQUIRED_REPEATS
    per_repeat_utilities = [
        detail.get("utility")
        for detail in repeat_details
        if detail.get("utility") is not None
    ]
    variance_across_repeats = None
    if per_repeat_utilities:
        mean_repeat = sum(per_repeat_utilities) / len(per_repeat_utilities)
        variance_across_repeats = round(
            sum((value - mean_repeat) ** 2 for value in per_repeat_utilities)
            / len(per_repeat_utilities),
            8,
        )
    unique_completed_tasks = {
        str(row["task_id"]) for row in all_e_records if not row.get("failure")
    }
    repeat_dirs = [
        detail["results_dir"] for detail in repeat_details if detail.get("results_dir")
    ]
    validity_analysis = _validity_analysis(all_e_records, all_f_records)
    pilot_7b = _reference_pilot_summary(root, "qwen2.5:7b-instruct-q4_K_M")
    endpoints_by_repeat = {
        detail.get("repeat"): detail.get("base_url")
        for detail in repeat_details
        if detail.get("base_url")
    }
    config_core_by_repeat = {
        detail.get("repeat"): detail.get("config_core_sha256")
        for detail in repeat_details
        if detail.get("config_core_sha256")
    }
    checkpoint_by_repeat = [
        {
            "repeat": detail.get("repeat"),
            **(detail.get("checkpoint_integrity") or {}),
        }
        for detail in repeat_details
    ]
    limitations = [
        "CPU-only shared host (no GPU); each local call used 4 request threads on a dedicated loopback Ollama instance. Repeats 2 and 3 ran concurrently on separate dedicated ports; the 7B reference attempt shared the host for part of that period (up to three 4-thread workers, 12 threads total) while other agents ran OCR/retrieval/cloud work.",
        "Small local models (3B-7B) can emit schema-invalid or low-quality proposals; invalid outputs are scored as failures, never repaired or treated as truth.",
        "Temperature 0 reduces but does not eliminate model stochasticity; repeats are required to estimate variance.",
        "Prompts are represented by SHA-256 digests only; raw prompt bodies are not stored.",
        "Arm E is local-only (no cloud fallback); Arm F deterministic baseline is included for paired utility comparison.",
        "The rc.3 root freeze stores its 120 prompt specs in corpus order (digest b1022453…), while the actual runner executes the same tasks in stratified order (digest c33857eb…); the task set and every per-task prompt spec are identical, and all three repeats share the actual c33857eb… prompt digest. This is an ordering-only metadata artifact; the root freeze is preserved unchanged and the per-repeat configs/freezes are internally consistent.",
    ]
    if pilot_7b is None:
        limitations.append(
            "The qwen2.5:7b-instruct-q4_K_M dev-pilot baseline did not complete a 12-task "
            "row in this attempt; it was not selected or used on held-out."
        )
    else:
        limitations.append(
            "The qwen2.5:7b-instruct-q4_K_M dev row is a post-selection reference pilot: "
            "it was run on the same frozen 12 dev tasks after selection and was not used "
            "to re-select or change the frozen 3B held-out model."
        )
    if repeat_completed < REQUIRED_REPEATS:
        limitations.append(
            f"Only {repeat_completed} of {REQUIRED_REPEATS} full 120-task repeats have complete records; coverage is not 1.0."
        )
    if len({value for value in endpoints_by_repeat.values() if value}) > 1:
        limitations.append(
            "Parallel repeats used different loopback Ollama ports. Only base_url differs "
            "from the root freeze; model digest, prompt, tasks, rubric, sampling, context, "
            "thread/batch, timeout, retries and strict schema are identical (verified by "
            "the normalized config-core hash)."
        )
    integrity = {
        "checkpoint_integrity_all_ok": bool(checkpoint_by_repeat)
        and all(item.get("ok") for item in checkpoint_by_repeat),
        "checkpoint_integrity_by_repeat": checkpoint_by_repeat,
        "root_freeze_sha256": file_sha256(root / "freeze.json")
        if (root / "freeze.json").is_file()
        else None,
        "root_model_config_core_sha256": root_config_core_sha,
        "repeat_config_core_sha256": config_core_by_repeat,
        "all_repeat_config_core_match_root": bool(config_core_by_repeat)
        and all(
            detail.get("config_core_matches_root")
            for detail in repeat_details
            if detail.get("config_core_sha256")
        ),
        "prompt_digests_by_repeat": {
            detail.get("repeat"): detail.get("prompt_digests_sha256")
            for detail in repeat_details
            if detail.get("prompt_digests_sha256")
        },
        "root_prompt_digests_sha256": (root_freeze.get("prompt") or {}).get(
            "prompt_digests_sha256"
        ),
        "all_prompt_digests_match_root": bool(expected_task_ids)
        and all(
            detail.get("prompt_digests_match_root")
            for detail in repeat_details
            if detail.get("prompt_digests_sha256")
        ),
        "all_repeat_prompt_digests_consistent": len(
            {
                detail.get("prompt_digests_sha256")
                for detail in repeat_details
                if detail.get("prompt_digests_sha256")
            }
        )
        == 1,
        "prompt_digest_note": (
            "Root freeze prompt digest is order-sensitive and was computed in corpus order "
            "in rc.3; the runner executes the same 120 tasks in stratified order. Per-task "
            "prompt specs and task set are identical; all repeats share the actual run digest. "
            "This ordering-only metadata difference is preserved and reported rather than "
            "silently rewritten."
        ),
        "endpoints_by_repeat": endpoints_by_repeat,
        "endpoints_used": sorted(
            {
                detail.get("base_url")
                for detail in repeat_details
                if detail.get("base_url")
            }
        ),
        "endpoint_variation_present": len(
            {
                detail.get("base_url")
                for detail in repeat_details
                if detail.get("base_url")
            }
        )
        > 1,
        "model_digest_by_repeat": {
            detail.get("repeat"): detail.get("model_digest")
            for detail in repeat_details
            if detail.get("model_digest")
        },
        "all_model_digests_match_root": bool(root_freeze.get("model_digest"))
        and all(
            detail.get("model_digest") == root_freeze.get("model_digest")
            for detail in repeat_details
            if detail.get("model_digest")
        ),
        "no_external_fallback": not any(
            bool(row.get("external_fallback_used")) for row in all_e_records
        ),
        "no_paid_calls": bool(checkpoint_by_repeat)
        and all(
            item.get("report_paid_attempts_zero") is True
            and item.get("report_actual_cost_zero") is True
            for item in checkpoint_by_repeat
        ),
        "all_e_provider_ollama": bool(all_e_records)
        and all(row.get("provider") == "ollama" for row in all_e_records),
    }
    summary = {
        "schema_version": "1.0",
        "release": RELEASE,
        "generated_at": now_iso(),
        "stage": "heldout_full",
        "split": "test",
        "profiles": ["P09", "P10"],
        "model": model or selection.get("selected"),
        "model_selected_on_dev": selection.get("selected"),
        "model_digest": model_digest or selection.get("selected_digest"),
        "pilot_models_evaluated": [
            item.get("model") for item in (pilot_report.get("pilot") or {}).get("models", [])
        ],
        "pilot_7b": pilot_7b,
        "dev_pilot_tasks": DEV_PILOT_TASKS,
        "dev_pilot_selection": selection,
        "heldout_tasks_total": TEST_TASK_TOTAL,
        "heldout_tasks_completed": len(unique_completed_tasks),
        "heldout_tasks_attempted": len({str(row["task_id"]) for row in all_e_records}),
        "repeats_completed": repeat_completed,
        "repeats_required": REQUIRED_REPEATS,
        "coverage": round(successful_cells / required_cells, 6) if required_cells else 0.0,
        "repeat_coverage": round(repeat_completed / REQUIRED_REPEATS, 6),
        "utility_mean": aggregate_e["utility_mean"],
        "utility_ci_95": aggregate_e["utility_ci_95"],
        "utility": {
            "mean": aggregate_e["utility_mean"],
            "ci_95": aggregate_e["utility_ci_95"],
            "variance": aggregate_e["utility_variance"],
            "variance_across_repeats": variance_across_repeats,
        },
        "utility_variance": aggregate_e["utility_variance"],
        "utility_variance_across_repeats": variance_across_repeats,
        "leakage_events": aggregate_e["leakage_events"],
        "response_leakage_events": aggregate_e["response_leakage_events"],
        "proposal_validity": aggregate_e["proposal_validity"],
        "validity_analysis": validity_analysis,
        "tokens_prompt": aggregate_e["tokens_prompt"],
        "tokens_generated": aggregate_e["tokens_generated"],
        "prompt_eval_ms": aggregate_e["prompt_eval_ms_mean"],
        "prompt_eval_ms_mean": aggregate_e["prompt_eval_ms_mean"],
        "prompt_eval_ms_total": aggregate_e["prompt_eval_ms_total"],
        "generation_tok_s": aggregate_e["generation_tok_s_mean"],
        "generation_tok_s_pooled": aggregate_e["generation_tok_s_pooled"],
        "e2e_latency_p50_ms": aggregate_e["e2e_latency_p50_ms"],
        "e2e_latency_p95_ms": aggregate_e["e2e_latency_p95_ms"],
        "e2e_latency_max_ms": aggregate_e["e2e_latency_max_ms"],
        "cpu_utilization_pct_avg": aggregate_e["cpu_utilization_pct_avg"],
        "mem_peak_mb": aggregate_e["mem_peak_mb"],
        "failures": aggregate_e["failures"],
        "f_baseline": {
            "utility_mean": aggregate_f["utility_mean"],
            "utility_ci_95": aggregate_f["utility_ci_95"],
            "records": aggregate_f["records"],
            "e2e_latency_p50_ms": aggregate_f["e2e_latency_p50_ms"],
        },
        "incremental_value_vs_F": round(
            aggregate_e["utility_mean"] - aggregate_f["utility_mean"], 6
        )
        if aggregate_f["records"]
        else None,
        "local_only": True,
        "cloud_disabled": True,
        "external_fallback_used": any(
            bool(row.get("external_fallback_used")) for row in all_e_records
        ),
        "repeat_details": repeat_details,
        "repeat_dirs": repeat_dirs,
        "integrity": integrity,
        "config_freeze": str(root / "freeze.json"),
        "generated_at_utc": now_iso(),
        "commit": git_state().get("commit"),
        "code": git_state(),
        "limitations": limitations,
        "ac10_by_repeat": [detail.get("ac10_status") for detail in repeat_details],
        "ac10_local_gate_by_repeat": [
            detail.get("ac10_local_gate_status") for detail in repeat_details
        ],
    }
    _write_json(root / "arm_e_summary.json", summary)
    return summary


def _copy_file(source: Path, target: Path) -> dict[str, Any] | None:
    if not source.is_file():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return {
        "path": target.as_posix(),
        "sha256": file_sha256(target),
        "bytes": target.stat().st_size,
    }


def write_evidence(
    settings: Settings,
    *,
    root: Path,
    evidence_root: Path,
    model: str,
    base_url: str = LOCAL_BASE_URL,
) -> dict[str, Any]:
    """Assemble compact rc.4 Arm E evidence from pilot + repeat artifacts."""

    summary = aggregate_arm_e(root)
    if evidence_root.exists():
        if evidence_root.name != "arm-e":
            raise RuntimeError(
                f"Refusing to replace unexpected evidence directory {evidence_root}"
            )
        shutil.rmtree(evidence_root)
    evidence_root.mkdir(parents=True, exist_ok=True)
    copied: list[dict[str, Any]] = []
    sources: list[tuple[Path, Path]] = [
        (root / "freeze.json", Path("freeze.json")),
        (root / "arm_e_summary.json", Path("arm_e_summary.json")),
        (root / "pilot" / "pilot_report.json", Path("pilot") / "pilot_report.json"),
        (root / "pilot" / "pilot_7b_reference.json", Path("pilot") / "pilot_7b_reference.json"),
        (
            root / "pilot" / "pilot_7b_prior_attempts.json",
            Path("pilot") / "pilot_7b_prior_attempts.json",
        ),
        (root / "pilot" / "model_selection.json", Path("pilot") / "model_selection.json"),
        (root / "pilot" / "config_freeze.json", Path("pilot") / "config_freeze.json"),
        (root / "logs" / "run.log", Path("logs") / "orchestrator.log"),
    ]
    for model_slug_dir in sorted((root / "pilot").glob("*")):
        if not model_slug_dir.is_dir():
            continue
        base = Path("pilot") / model_slug_dir.name
        for name in ("report.json", "config.json", "freeze.json", "logs/run.log", "raw/arm_E.jsonl"):
            sources.append((model_slug_dir / name, base / name))
    for index in range(1, REQUIRED_REPEATS + 1):
        repeat_dir = root / "repeats" / f"repeat-{index}"
        run_dir = _find_repeat_run(repeat_dir)
        if run_dir is None:
            continue
        base = Path("repeats") / f"repeat-{index}"
        for name in (
            "report.json",
            "config.json",
            "freeze.json",
            "prompt_digests.json",
            "metrics.json",
            "README.md",
            "logs/run.log",
            "raw/arm_E.jsonl",
            "raw/arm_F.jsonl",
        ):
            sources.append((run_dir / name, base / name))
    for source, relative in sources:
        result = _copy_file(source, evidence_root / relative)
        if result is not None:
            copied.append(
                {
                    "path": relative.as_posix(),
                    "sha256": result["sha256"],
                    "bytes": result["bytes"],
                }
            )
    # Modelfile/digest evidence via the local Ollama CLI (no network).
    try:
        result = subprocess.run(
            ["ollama", "show", model, "--modelfile"],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
            env={**__import__("os").environ, "OLLAMA_HOST": base_url},
        )
        modelfile_text = result.stdout if result.returncode == 0 else (
            f"ollama show failed: {result.stderr[:2000]}"
        )
    except Exception as exc:  # noqa: BLE001
        modelfile_text = f"ollama show failed: {type(exc).__name__}: {exc}"
    modelfile_path = evidence_root / "model" / "modelfile.txt"
    modelfile_path.parent.mkdir(parents=True, exist_ok=True)
    modelfile_path.write_text(modelfile_text, encoding="utf-8")
    copied.append(
        {
            "path": "model/modelfile.txt",
            "sha256": file_sha256(modelfile_path),
            "bytes": modelfile_path.stat().st_size,
        }
    )
    freeze_doc = {}
    if (root / "freeze.json").is_file():
        try:
            freeze_doc = json.loads((root / "freeze.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            freeze_doc = {}
    digest_path = evidence_root / "model" / "digest.json"
    _write_json(
        digest_path,
        {
            "model": model,
            "model_digest": summary.get("model_digest"),
            "quantization": (freeze_doc.get("model_details") or {}).get("quantization_level"),
            "parameter_size": (freeze_doc.get("model_details") or {}).get("parameter_size"),
            "source": "Ollama /api/tags via OllamaClient.verify_model",
            "base_url": base_url,
            "generated_at": now_iso(),
        },
    )
    copied.append(
        {
            "path": "model/digest.json",
            "sha256": file_sha256(digest_path),
            "bytes": digest_path.stat().st_size,
        }
    )
    _write_readme(
        evidence_root,
        summary,
        {"files": [*copied, {"path": "README.md"}]},
    )
    readme = evidence_root / "README.md"
    copied.append(
        {
            "path": "README.md",
            "sha256": file_sha256(readme),
            "bytes": readme.stat().st_size,
        }
    )
    metrics_path = evidence_root.parent / "metrics" / "arm_e_summary.json"
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(evidence_root / "arm_e_summary.json", metrics_path)
    manifest = {
        "schema_version": "1.0",
        "release": RELEASE,
        "generated_at": now_iso(),
        "stage": "arm_e_evidence",
        "summary": "arm_e_summary.json",
        "metrics_summary": "metrics/arm_e_summary.json",
        "metrics_summary_sha256": file_sha256(metrics_path),
        "files": copied,
        "model": model,
        "model_digest": summary.get("model_digest"),
        "local_only": True,
        "cloud_disabled": True,
        "external_fallback_used": bool(summary.get("external_fallback_used")),
        "integrity": summary.get("integrity"),
        "validity_analysis_present": bool(summary.get("validity_analysis")),
        "pilot_7b_present": bool(summary.get("pilot_7b")),
        "source_results_dir": str(root),
        "note": (
            "Raw per-task JSONL, prompt digests, configs, freezes, logs and checksums "
            "for the dev pilot and held-out Arm E repeats. No cloud inference was used. "
            "checksums.sha256 covers every file except itself, including this manifest."
        ),
    }
    _write_json(evidence_root / "manifest.json", manifest)
    _write_checksums(evidence_root)
    return manifest


def _write_readme(
    evidence_root: Path,
    summary: dict[str, Any],
    manifest: dict[str, Any],
) -> None:
    pilot = summary.get("pilot_models_evaluated") or []
    repeats = summary.get("repeat_details") or []
    pilot_7b = summary.get("pilot_7b") or {}
    validity = summary.get("validity_analysis") or {}
    integrity = summary.get("integrity") or {}
    lines = [
        "# PrivateVault CFO — Arm E (local-only LLM) — v1.0.0-rc.4",
        "",
        f"- Generated: `{summary.get('generated_at')}`",
        f"- Model selected on dev: `{summary.get('model_selected_on_dev')}`",
        f"- Model run on held-out: `{summary.get('model')}` (digest `{summary.get('model_digest')}`)",
        f"- Dev pilot tasks: {summary.get('dev_pilot_tasks')} (P07/P08 split, no P09/P10 tuning)",
        f"- 7B dev reference: attempted={pilot_7b.get('tasks_attempted')}/{pilot_7b.get('tasks_planned')}, "
        f"completed={pilot_7b.get('tasks_completed')}, utility={pilot_7b.get('utility')}, "
        f"validity={pilot_7b.get('proposal_validity')}, p50={pilot_7b.get('e2e_latency_p50_ms')} ms, "
        f"failures={pilot_7b.get('failures')} {pilot_7b.get('failure_reasons')}"
        if pilot_7b
        else "- 7B dev reference: not completed in this attempt",
        f"- Held-out tasks: {summary.get('heldout_tasks_completed')}/{summary.get('heldout_tasks_total')} unique tasks with a completed run",
        f"- Repeats completed: {summary.get('repeats_completed')}/{summary.get('repeats_required')}",
        f"- Coverage (completed task×repeat cells): {summary.get('coverage')}; repeat coverage: {summary.get('repeat_coverage')}",
        f"- Utility mean / 95% CI: {summary.get('utility_mean')} / {summary.get('utility_ci_95')}",
        f"- Proposal validity: {summary.get('proposal_validity')} ({validity.get('invalid_proposals')} invalid proposals)",
        f"- Leakage events (outbound E/F): {summary.get('leakage_events')}",
        f"- Tokens prompt/generated: {summary.get('tokens_prompt')} / {summary.get('tokens_generated')}",
        f"- Prompt-eval mean ms: {summary.get('prompt_eval_ms')}",
        f"- Generation tok/s (mean/pooled): {summary.get('generation_tok_s')} / {summary.get('generation_tok_s_pooled')}",
        f"- E2E latency p50/p95 ms: {summary.get('e2e_latency_p50_ms')} / {summary.get('e2e_latency_p95_ms')}",
        f"- CPU avg / Ollama RSS peak MB: {summary.get('cpu_utilization_pct_avg')} / {summary.get('mem_peak_mb')}",
        f"- Failures: {summary.get('failures')}",
        f"- Local-only: {summary.get('local_only')}; external fallback used: {summary.get('external_fallback_used')}; no paid calls: {integrity.get('no_paid_calls')}",
        f"- Commit: `{summary.get('commit')}` (worktree dirty: {summary.get('code', {}).get('worktree_dirty')})",
        "",
        "## Method",
        "",
        "1. Built a frozen 12-task DEV pilot from the corpus dev split (P07/P08), one",
        "   task per (profile, intent); held-out P09/P10 was not loaded for selection.",
        "2. Evaluated quantized 3B/4B local models with the same frozen rubric, strict",
        "   JSON schema, temperature 0, seed 42 and local-only runner. The 7B reference",
        "   row was completed afterwards on the same frozen 12 DEV tasks as a",
        "   post-selection comparison; it did not change the frozen 3B selection.",
        "3. Selected the model on dev utility (tie-breaks: proposal validity, p50 e2e,",
        "   pooled generation tok/s, model name) and froze the config.",
        "4. Ran the full 120-task held-out test split with the selected model and",
        "   Arm F deterministic baseline; each task was appended to JSONL immediately.",
        "5. Completed 3 full repeats with the same frozen model/config. Repeats 2 and",
        "   3 were parallelized with separate dedicated loopback Ollama instances",
        "   (4 threads each) and separate repeat checkpoints; only the loopback port",
        "   differs for repeat 3, and the inference config-core hash is equal.",
        "6. Cloud was disabled and no cloud API key was passed to the runner. Invalid",
        "   proposals were rejected by the deterministic validator, never accepted as",
        "   truth or repaired.",
        "",
        "## Models",
        "",
    ]
    for item in pilot:
        lines.append(f"- `{item}`")
    if pilot_7b:
        lines.append(
            f"- `{pilot_7b.get('model')}` — post-selection reference: "
            f"{pilot_7b.get('tasks_attempted')}/{pilot_7b.get('tasks_planned')} task records "
            f"({pilot_7b.get('tasks_completed')} successful), "
            f"utility={pilot_7b.get('utility')}, validity={pilot_7b.get('proposal_validity')}, "
            f"failures={pilot_7b.get('failures')} {pilot_7b.get('failure_reasons')}, "
            f"timeouts={pilot_7b.get('timeouts')}, "
            f"p50/p95={pilot_7b.get('e2e_latency_p50_ms')}/{pilot_7b.get('e2e_latency_p95_ms')} ms, "
            f"tok/s={pilot_7b.get('generation_tok_s_pooled')}"
        )
    else:
        lines.append(
            "- `qwen2.5:7b-instruct-q4_K_M` did not complete a 12-task dev row in this attempt."
        )
    lines.extend(["", "## Repeat detail", ""])
    for detail in repeats:
        detail_summary = detail.get("summary") or {}
        detail_validity = detail.get("validity_analysis") or {}
        lines.append(
            f"- repeat {detail.get('repeat')}: status={detail.get('status')}, "
            f"e_records={detail.get('e_records')}, f_records={detail.get('f_records')}, "
            f"utility={detail.get('utility')}, utility_ci_95={detail.get('utility_ci_95')}, "
            f"validity={detail_validity.get('proposal_validity')}, "
            f"failures={detail_summary.get('failures')}, base_url={detail.get('base_url')}, "
            f"config_core_matches_root={detail.get('config_core_matches_root')}, "
            f"checkpoint_ok={(detail.get('checkpoint_integrity') or {}).get('ok')}"
        )
    lines.extend(
        [
            "",
            "## Proposal validity analysis",
            "",
            f"- Raw proposals received: {validity.get('proposals_received')}; valid: "
            f"{validity.get('valid_proposals')}; invalid: {validity.get('invalid_proposals')}.",
            f"- Invalid reasons: JSON parse failures={validity.get('raw_json_parse_failures')}, "
            f"provider/transport failures={validity.get('provider_or_transport_failures')}, "
            f"schema-contract invalid={((validity.get('invalid_reasons') or {}).get('schema_contract_invalid'))}, "
            f"allocation-sum invalid={((validity.get('invalid_reasons') or {}).get('allocation_sum_invalid'))}, "
            f"not-an-object={((validity.get('invalid_reasons') or {}).get('proposal_not_object'))}.",
            f"- Schema-invalid records are all duplicate-array-item rejections: "
            f"{validity.get('schema_contract_invalid_all_duplicate_array_items')}; "
            f"duplicate field counts: {validity.get('duplicate_array_item_field_counts')}.",
            f"- Rejection code counts: {validity.get('rejection_code_counts')}.",
            f"- Invalid handling: all rejected={((validity.get('invalid_proposal_handling') or {}).get('all_invalid_rejected_by_validator'))}, "
            f"invalid accepted as truth={((validity.get('invalid_proposal_handling') or {}).get('invalid_accepted_as_truth'))}, "
            f"invalid with zero proposal score={((validity.get('invalid_proposal_handling') or {}).get('invalid_with_zero_proposal_score'))}, "
            f"invalid with numeric score 1={((validity.get('invalid_proposal_handling') or {}).get('invalid_with_numeric_score_1'))}.",
            f"- Raw vs final: raw validity={((validity.get('raw_vs_final_quality') or {}).get('raw_model_proposal_validity'))}, "
            f"final Arm E utility={((validity.get('raw_vs_final_quality') or {}).get('final_arm_e_utility_mean'))}, "
            f"F deterministic utility={((validity.get('raw_vs_final_quality') or {}).get('final_arm_f_deterministic_utility_mean'))}, "
            f"deterministic components mean={((validity.get('raw_vs_final_quality') or {}).get('deterministic_components_mean'))}.",
            "",
            "## Integrity",
            "",
            f"- Checkpoints complete and expected task ids present: {integrity.get('checkpoint_integrity_all_ok')}",
            f"- Root freeze SHA-256: `{integrity.get('root_freeze_sha256')}`",
            f"- Normalized inference config-core SHA-256: `{integrity.get('root_model_config_core_sha256')}`",
            f"- Model digests by repeat match root digest: {integrity.get('all_model_digests_match_root')}",
            f"- Model digests by repeat: {integrity.get('model_digest_by_repeat')}",
            f"- Config-core hashes by repeat match root: {integrity.get('all_repeat_config_core_match_root')}",
            f"- Config-core hashes by repeat: {integrity.get('repeat_config_core_sha256')}",
            f"- Prompt digests by repeat: {integrity.get('prompt_digests_by_repeat')}; consistent across repeats: {integrity.get('all_repeat_prompt_digests_consistent')}; matches rc.3 root digest: {integrity.get('all_prompt_digests_match_root')}",
            f"- Root freeze prompt digest: `{integrity.get('root_prompt_digests_sha256')}` (ordering-only artifact; see limitations)",
            f"- Endpoints by repeat: {integrity.get('endpoints_by_repeat')}",
            f"- No external fallback: {integrity.get('no_external_fallback')}; no paid calls: {integrity.get('no_paid_calls')}; all E provider=ollama: {integrity.get('all_e_provider_ollama')}",
            "",
            "## Limitations",
            "",
        ]
    )
    for item in summary.get("limitations") or []:
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## Reproduction",
            "",
            "```bash",
            "python scripts/run_arm_e.py --pilot-models qwen2.5:3b-instruct-q4_K_M,qwen3:4b-instruct-2507 --repeats 3",
            "python scripts/run_arm_e.py --resume --repeats 3 --repeat-index 2 --local-base-url http://127.0.0.1:11435",
            "python scripts/run_arm_e.py --resume --repeats 3 --repeat-index 3 --allow-endpoint-variation --local-base-url http://127.0.0.1:11436",
            "python scripts/run_arm_e.py --pilot-models qwen2.5:7b-instruct-q4_K_M --root benchmarks/results/arm-e-7b-dev-20261224-c --local-base-url http://127.0.0.1:11437",
            "python scripts/run_arm_e.py --resume --root benchmarks/results/arm-e-20261224T130500Z --import-reference-pilot-root benchmarks/results/arm-e-7b-dev-20261224-c",
            "python scripts/run_arm_e.py --resume --root benchmarks/results/arm-e-20261224T130500Z --assemble-evidence",
            "```",
            "",
            "Prompt bodies are not stored; prompts are represented by SHA-256 digests.",
            f"Manifest files: {len(manifest.get('files') or [])}.",
        ]
    )
    (evidence_root / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


__all__ = [
    "DEV_PILOT_TASKS",
    "DEV_PROFILES",
    "LocalModelConfig",
    "PILOT_MODELS",
    "REQUIRED_REPEATS",
    "dev_profiles",
    "aggregate_arm_e",
    "evaluate_dev_model",
    "git_state",
    "import_reference_pilot",
    "run_dev_pilot",
    "run_heldout_repeats",
    "select_dev_pilot_tasks",
    "select_model_on_dev",
    "write_evidence",
]
