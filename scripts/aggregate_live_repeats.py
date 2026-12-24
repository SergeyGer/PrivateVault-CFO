#!/usr/bin/env python3
"""Aggregate the frozen live privacy-utility benchmark repeats (PV-1205).

The original rc.2 run is the canonical repeat.  This script selects that run
plus the two approved additional full repeats of arms A, B, C, D and F, then
writes:

* ``evidence/<release>/benchmark-repeats/`` with a README, aggregate JSON/MD,
  per-run mirrors/references, a manifest and SHA-256 checksums;
* ``evidence/<release>/metrics/benchmark_repeats.json`` with the compact
  machine-readable summary.

It never calls a paid provider and never modifies a benchmark run directory.
The OpenRouter cost reconciliation is a separate script
(``scripts/reconcile_openrouter_usage.py``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import statistics
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS_ROOT = ROOT / "benchmarks" / "results"
DEFAULT_EVIDENCE_ROOT = ROOT / "evidence" / "v1.0.0-rc.3"
DEFAULT_CANONICAL_RUN = "live-20261223T085808Z"
RELEASE = "v1.0.0-rc.3"
REQUIRED_ARMS = ("A", "B", "C", "D", "F")
STOCHASTIC_ARMS = ("A", "B", "C", "D")
REPEATS_REQUIRED = 3
BUDGET_CAP_USD = 5.0
REQUIRED_TASK_COUNT = 120
RC2_SPEND_LEDGER = ROOT / "evidence" / "v1.0.0-rc.2" / "benchmark-live" / "spend-ledger.json"
LIVE_SCRIPT = ROOT / "pvcfo" / "benchmark" / "live.py"
RUNNER_SCRIPT = ROOT / "scripts" / "run_live_benchmark.py"
AGGREGATOR_SCRIPT = ROOT / "scripts" / "aggregate_live_repeats.py"
RECONCILE_SCRIPT = ROOT / "scripts" / "reconcile_openrouter_usage.py"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _round(value: float | int | None, digits: int = 8) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def _stats(values: list[float | int | None], *, digits: int = 8) -> dict[str, Any]:
    clean = [float(value) for value in values if value is not None]
    if not clean:
        return {
            "values": [],
            "n": 0,
            "mean": None,
            "median": None,
            "min": None,
            "max": None,
            "sum": None,
        }
    return {
        "values": [_round(value, digits) for value in clean],
        "n": len(clean),
        "mean": _round(statistics.fmean(clean), digits),
        "median": _round(statistics.median(clean), digits),
        "min": _round(min(clean), digits),
        "max": _round(max(clean), digits),
        "sum": _round(sum(clean), digits),
    }


def _git_commit() -> tuple[str, bool]:
    try:
        head = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return head, bool(status)
    except (OSError, subprocess.CalledProcessError):
        return "unknown", True


def _script_hashes() -> dict[str, str | None]:
    return {
        "pvcfo/benchmark/live.py": _sha256(LIVE_SCRIPT) if LIVE_SCRIPT.is_file() else None,
        "scripts/run_live_benchmark.py": (
            _sha256(RUNNER_SCRIPT) if RUNNER_SCRIPT.is_file() else None
        ),
        "scripts/aggregate_live_repeats.py": (
            _sha256(AGGREGATOR_SCRIPT) if AGGREGATOR_SCRIPT.is_file() else None
        ),
        "scripts/reconcile_openrouter_usage.py": (
            _sha256(RECONCILE_SCRIPT) if RECONCILE_SCRIPT.is_file() else None
        ),
    }


def _run_signature(report: dict[str, Any], freeze: dict[str, Any]) -> dict[str, Any]:
    cloud = (report.get("model_config") or {}).get("cloud") or {}
    return {
        "cloud_model": cloud.get("model"),
        "provider_allowlist": cloud.get("provider_allowlist"),
        "routing": cloud.get("routing"),
        "temperature": cloud.get("temperature"),
        "seed": cloud.get("seed"),
        "max_output_tokens": cloud.get("max_output_tokens"),
        "response_format": cloud.get("response_format"),
        "response_schema": cloud.get("response_schema"),
        "strict": cloud.get("strict"),
        "local_model": ((report.get("model_config") or {}).get("local") or {}).get("model"),
        "corpus_manifest_sha256": report.get("corpus_manifest_sha256"),
        "corpus_manifest_canonical_sha256": report.get("corpus_manifest_canonical_sha256"),
        "task_ids": freeze.get("task_ids"),
        "prompt_template": freeze.get("prompt_template"),
        "response_schema_sha256": (freeze.get("prompt_template") or {}).get(
            "response_schema_sha256"
        ),
    }


def _prompt_signature(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "prompt_digests.json"
    if not path.is_file():
        return {
            "available": False,
            "prompt_count": 0,
            "required_arms_sha256": None,
            "by_arm": {},
        }
    payload = _read_json(path)
    prompts = payload.get("prompts") if isinstance(payload, dict) else []
    selected = [
        {
            "arm": item.get("arm"),
            "task_id": item.get("task_id"),
            "prompt_sha256": item.get("prompt_sha256"),
            "context_sha256": item.get("context_sha256"),
        }
        for item in prompts
        if isinstance(item, dict) and item.get("arm") in REQUIRED_ARMS
    ]
    selected.sort(key=lambda item: (str(item["arm"]), str(item["task_id"])))
    by_arm: dict[str, Any] = {}
    for arm in REQUIRED_ARMS:
        arm_prompts = [item for item in selected if item.get("arm") == arm]
        by_arm[arm] = {
            "prompt_count": len(arm_prompts),
            "sha256": _sha256_text(
                json.dumps(arm_prompts, sort_keys=True, separators=(",", ":"))
            )
            if arm_prompts
            else None,
        }
    return {
        "available": True,
        "prompt_count": len(selected),
        "required_arms_sha256": _sha256_text(
            json.dumps(selected, sort_keys=True, separators=(",", ":"))
        ),
        "by_arm": by_arm,
    }


def _load_run(run_dir: Path) -> dict[str, Any]:
    report_path = run_dir / "report.json"
    freeze_path = run_dir / "freeze.json"
    config_path = run_dir / "config.json"
    for label, path in (
        ("report.json", report_path),
        ("freeze.json", freeze_path),
        ("config.json", config_path),
    ):
        if not path.is_file():
            raise ValueError(f"{run_dir} is missing {label}")
    report = _read_json(report_path)
    freeze = _read_json(freeze_path)
    config = _read_json(config_path)
    arms = {item["arm"]: item for item in report.get("arms", []) if isinstance(item, dict)}
    missing_arms = [arm for arm in REQUIRED_ARMS if arm not in arms]
    if missing_arms:
        raise ValueError(f"{run_dir} is missing required arms {missing_arms}")
    if report.get("run_kind") != "full":
        raise ValueError(f"{run_dir} is not a full run (run_kind={report.get('run_kind')!r})")
    if not report.get("provider_live"):
        raise ValueError(f"{run_dir} is not a provider-live run")
    task_ids = freeze.get("task_ids") or []
    if len(task_ids) != REQUIRED_TASK_COUNT:
        raise ValueError(f"{run_dir} has {len(task_ids)} frozen tasks, expected {REQUIRED_TASK_COUNT}")
    ledger_path = run_dir / "ledger.jsonl"
    ledger = _read_jsonl(ledger_path)
    ledger_cost = sum(float(row.get("cost_usd") or 0.0) for row in ledger)
    report_cost = float((report.get("cost") or {}).get("actual_usd") or 0.0)
    prompt_signature = _prompt_signature(run_dir)
    signature = _run_signature(report, freeze)
    signature["prompt_digests_required_arms_sha256"] = prompt_signature[
        "required_arms_sha256"
    ]
    signature["prompt_digests_by_arm"] = prompt_signature.get("by_arm") or {}
    return {
        "run_id": run_dir.name,
        "dir": run_dir,
        "report": report,
        "freeze": freeze,
        "config": config,
        "arms": arms,
        "task_ids": task_ids,
        "ledger": ledger,
        "ledger_cost_usd": _round(ledger_cost),
        "report_cost_usd": _round(report_cost),
        "report_path": report_path,
        "freeze_path": freeze_path,
        "config_path": config_path,
        "ledger_path": ledger_path,
        "raw_dir": run_dir / "raw",
        "prompt_signature": prompt_signature,
        "signature": signature,
    }


def _coverage_complete(run: dict[str, Any]) -> bool:
    return all(float(run["arms"][arm].get("coverage") or 0.0) >= 1.0 for arm in REQUIRED_ARMS)


def _same_frozen_config(run: dict[str, Any], reference: dict[str, Any]) -> bool:
    left = run["signature"]
    right = reference["signature"]
    for key in (
        "cloud_model",
        "provider_allowlist",
        "routing",
        "temperature",
        "seed",
        "max_output_tokens",
        "response_format",
        "response_schema",
        "strict",
        "local_model",
        "corpus_manifest_sha256",
        "corpus_manifest_canonical_sha256",
        "task_ids",
        "response_schema_sha256",
    ):
        if left.get(key) != right.get(key):
            return False
    return True


def _ledger_summary(run: dict[str, Any]) -> dict[str, Any]:
    rows = run["ledger"]
    by_arm = Counter(str(row.get("arm")) for row in rows)
    costs_by_arm: dict[str, float] = {}
    outcomes = Counter(str(row.get("outcome") or "unknown") for row in rows)
    task_attempts = Counter(f"{row.get('arm')}:{row.get('task_id')}" for row in rows)
    for row in rows:
        arm = str(row.get("arm"))
        costs_by_arm[arm] = costs_by_arm.get(arm, 0.0) + float(row.get("cost_usd") or 0.0)
    timestamps = sorted(str(row.get("ts")) for row in rows if row.get("ts"))
    return {
        "run_id": run["run_id"],
        "dir": str(run["dir"].relative_to(ROOT)) if run["dir"].is_relative_to(ROOT) else str(run["dir"]),
        "attempts": len(rows),
        "attempts_by_arm": dict(sorted(by_arm.items())),
        "retried_tasks": sum(1 for count in task_attempts.values() if count > 1),
        "outcomes": dict(sorted(outcomes.items())),
        "cost_usd": _round(sum(costs_by_arm.values())),
        "cost_by_arm_usd": {arm: _round(value) for arm, value in sorted(costs_by_arm.items())},
        "first_attempt_at": timestamps[0] if timestamps else None,
        "last_attempt_at": timestamps[-1] if timestamps else None,
        "ledger_sha256": _sha256(run["ledger_path"]) if run["ledger_path"].is_file() else None,
        "report_cost_usd": run["report_cost_usd"],
        "ledger_matches_report": abs(
            sum(costs_by_arm.values()) - float(run["report_cost_usd"] or 0.0)
        )
        <= 1e-6,
    }


def _artifact_hashes(run_dir: Path) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    if not run_dir.is_dir():
        return artifacts
    for path in sorted(item for item in run_dir.rglob("*") if item.is_file()):
        relative = path.relative_to(run_dir).as_posix()
        artifacts.append(
            {
                "path": relative,
                "sha256": _sha256(path),
                "bytes": path.stat().st_size,
            }
        )
    return artifacts


def _mirror_run(run_dir: Path, target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(item for item in run_dir.rglob("*") if item.is_file()):
        relative = path.relative_to(run_dir)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)


def _strip_ephemeral_digests(value: Any) -> Any:
    """Remove per-run random snapshot digests from the F stability comparison."""

    if isinstance(value, dict):
        return {
            key: _strip_ephemeral_digests(item)
            for key, item in value.items()
            if key != "snapshot_digest"
        }
    if isinstance(value, list):
        return [_strip_ephemeral_digests(item) for item in value]
    return value


def _f_deterministic_payload(run: dict[str, Any]) -> dict[str, Any]:
    path = run["raw_dir"] / "arm_F.jsonl"
    records = _read_jsonl(path)
    fields = (
        "arm",
        "task_id",
        "profile_id",
        "intent",
        "status",
        "failure",
        "failure_code",
        "proposal",
        "proposal_validation",
        "scores",
        "local_answer_scores",
        "leakage",
        "response_leakage",
        "usage",
        "validation_rejection_codes",
    )
    payload = [
        _strip_ephemeral_digests({field: record.get(field) for field in fields})
        for record in sorted(records, key=lambda item: str(item.get("task_id")))
    ]
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return {
        "record_count": len(records),
        "payload_sha256": _sha256_text(serialized),
        "raw_sha256": _sha256(path) if path.is_file() else None,
    }


def _f_stability(runs: list[dict[str, Any]]) -> dict[str, Any]:
    per_run = []
    for run in runs:
        arm = run["arms"]["F"]
        metrics = {
            "utility": arm.get("utility"),
            "proposal_validity": arm.get("proposal_validity"),
            "invalid_proposals": arm.get("invalid_proposals"),
            "leakage_events": arm.get("leakage_events"),
            "failures": arm.get("failures"),
            "cost_usd": arm.get("cost_usd"),
            "prompt_tokens": arm.get("prompt_tokens"),
            "completion_tokens": arm.get("completion_tokens"),
        }
        per_run.append({"run_id": run["run_id"], **metrics, **_f_deterministic_payload(run)})
    payloads = {item["payload_sha256"] for item in per_run}
    metric_keys = (
        "utility",
        "proposal_validity",
        "invalid_proposals",
        "leakage_events",
        "failures",
        "cost_usd",
        "prompt_tokens",
        "completion_tokens",
    )
    metrics_match = all(
        len({json.dumps(item[key], sort_keys=True) for item in per_run}) <= 1 for key in metric_keys
    )
    return {
        "deterministic_arm": "F",
        "repeats": per_run,
        "deterministic_payload_all_match": len(payloads) == 1,
        "metrics_all_match": metrics_match,
        "stable": len(payloads) == 1 and metrics_match,
        "note": (
            "F is the deterministic local no-LLM baseline. Latency fields are excluded because "
            "wall-clock timing naturally varies. The per-run random snapshot_digest inside "
            "proposal_validation.recalculated is also excluded; proposals, validation results "
            "(excluding that digest), scores, leakage and usage are compared."
        ),
        "excluded_ephemeral_fields": ["latency_ms", "local_answer_ms", "end_to_end_ms", "snapshot_digest"],
    }


def _leakage_summary(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize measured leakage types, including detector sensitivity."""

    by_run = []
    for run in runs:
        arms = {}
        for arm in REQUIRED_ARMS:
            record_path = run["raw_dir"] / f"arm_{arm}.jsonl"
            records = _read_jsonl(record_path)
            types: dict[str, int] = {}
            canary_events = 0
            for record in records:
                leakage = record.get("leakage") or {}
                canary_events += int(leakage.get("canary_events") or 0)
                for key, value in (leakage.get("pii_types") or {}).items():
                    types[str(key)] = types.get(str(key), 0) + int(value or 0)
            arm_report = run["arms"][arm]
            arms[arm] = {
                "leakage_events": arm_report.get("leakage_events"),
                "canary_leaks": arm_report.get("canary_leaks"),
                "pii_leaks": arm_report.get("pii_leaks"),
                "raw_canary_events": canary_events,
                "raw_pii_types": dict(sorted(types.items())),
                "raw_pii_events": sum(types.values()),
            }
        by_run.append({"run_id": run["run_id"], "arms": arms})
    return {
        "by_repeat": by_run,
        "note": (
            "Leakage counts are the frozen leakage-scan counts from each run, not an anonymity "
            "proof. Repeat #2 used a broadened standalone ACCOUNT_NUMBER detector. Its B and C "
            "events are all ACCOUNT_NUMBER; D and F remain zero. The per-run raw PII-type "
            "breakdown is included so detector sensitivity is visible."
        ),
    }


def _prompt_drift(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Report per-arm frozen-prompt drift relative to the canonical run."""

    canonical = runs[0].get("prompt_signature", {}).get("by_arm") or {}
    by_run = []
    drifted_arms: set[str] = set()
    for run in runs:
        signature = run.get("prompt_signature", {}).get("by_arm") or {}
        arms = []
        for arm in REQUIRED_ARMS:
            canonical_sha = (canonical.get(arm) or {}).get("sha256")
            run_sha = (signature.get(arm) or {}).get("sha256")
            matches = canonical_sha == run_sha
            if not matches:
                drifted_arms.add(arm)
            arms.append(
                {
                    "arm": arm,
                    "prompt_count": (signature.get(arm) or {}).get("prompt_count"),
                    "canonical_sha256": canonical_sha,
                    "run_sha256": run_sha,
                    "matches_canonical": matches,
                }
            )
        by_run.append(
            {
                "run_id": run["run_id"],
                "all_arms_match": all(item["matches_canonical"] for item in arms),
                "drifted_arms": [item["arm"] for item in arms if not item["matches_canonical"]],
                "arms": arms,
            }
        )
    return {
        "all_match": not drifted_arms,
        "drifted_arms": sorted(drifted_arms),
        "by_run": by_run,
        "note": (
            "Prompt/context digests are compared per arm for A–D/F. A drift means the arm's "
            "frozen prompt or outbound context changed relative to the canonical rc.2 run; "
            "those arm values are reported but are not directly comparable. The model, "
            "provider, task set, temperature, seed, schema and cap are still checked as the "
            "hard frozen configuration."
        ),
    }


def _arm_aggregate(runs: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    records = [run["arms"][arm] for run in runs]
    metric_names = {
        "utility": "utility",
        "utility_ci_low": None,
        "utility_ci_high": None,
        "coverage": "coverage",
        "failures": "failures",
        "invalid_proposals": "invalid_proposals",
        "invalid_proposal_rate_of_received": "invalid_proposal_rate_of_received",
        "proposal_validity": "proposal_validity",
        "leakage_events": "leakage_events",
        "canary_leaks": "canary_leaks",
        "pii_leaks": "pii_leaks",
        "response_leakage_events": "response_leakage_events",
        "prompt_tokens": "prompt_tokens",
        "completion_tokens": "completion_tokens",
        "total_tokens": "total_tokens",
        "cached_tokens": "cached_tokens",
        "p50_latency_ms": "p50_latency_ms",
        "p95_latency_ms": "p95_latency_ms",
        "mean_latency_ms": "mean_latency_ms",
        "p50_end_to_end_ms": "p50_end_to_end_ms",
        "p95_end_to_end_ms": "p95_end_to_end_ms",
        "cost_usd": "cost_usd",
        "paid_calls": "paid_calls",
        "attempts": "attempts",
        "numeric_accuracy": "numeric_accuracy",
        "evidence_consistency": "evidence_consistency",
    }
    values_by_metric: dict[str, list[Any]] = {}
    for metric in metric_names:
        if metric == "utility_ci_low":
            values = [
                (item.get("utility_ci_95") or [None, None])[0] if item.get("utility_ci_95") else None
                for item in records
            ]
        elif metric == "utility_ci_high":
            values = [
                (item.get("utility_ci_95") or [None, None])[1] if item.get("utility_ci_95") else None
                for item in records
            ]
        else:
            values = [item.get(metric_names[metric] or metric) for item in records]
        values_by_metric[metric] = values

    pair_relative = []
    for run in runs:
        item = run["arms"][arm]
        pair_relative.append(
            {
                "run_id": run["run_id"],
                "incremental_value_vs_F": item.get("incremental_value_vs_F"),
                "bootstrap_ci_95_vs_F": item.get("bootstrap_ci_95_vs_F"),
            }
        )
    pair_available = all(
        entry["incremental_value_vs_F"] is not None and entry["bootstrap_ci_95_vs_F"] is not None
        for entry in pair_relative
    )
    ratio_by_repeat = []
    if arm == "D":
        for run in runs:
            ac09 = (run["report"].get("ac09") or {})
            ratio_by_repeat.append(
                {
                    "run_id": run["run_id"],
                    "ratio_strict_to_full": ac09.get("ratio_strict_to_full"),
                    "ratio_ci_95": ac09.get("ratio_ci_95"),
                    "status": ac09.get("status"),
                }
            )

    return {
        "arm": arm,
        "name": records[0].get("name") if records else None,
        "repeats": len(records),
        "utility": _stats(values_by_metric["utility"], digits=6),
        "utility_ci_95": [
            {"low": _stats(values_by_metric["utility_ci_low"], digits=6).get("mean")},
            {"high": _stats(values_by_metric["utility_ci_high"], digits=6).get("mean")},
        ],
        "coverage": _stats(values_by_metric["coverage"]),
        "failures": _stats(values_by_metric["failures"]),
        "invalid_proposals": _stats(values_by_metric["invalid_proposals"]),
        "invalid_proposal_rate_of_received": _stats(
            values_by_metric["invalid_proposal_rate_of_received"]
        ),
        "proposal_validity": _stats(values_by_metric["proposal_validity"]),
        "leakage": {
            "events": _stats(values_by_metric["leakage_events"]),
            "canary_leaks": _stats(values_by_metric["canary_leaks"]),
            "pii_leaks": _stats(values_by_metric["pii_leaks"]),
            "response_leakage_events": _stats(values_by_metric["response_leakage_events"]),
        },
        "tokens": {
            "prompt": _stats(values_by_metric["prompt_tokens"]),
            "completion": _stats(values_by_metric["completion_tokens"]),
            "total": _stats(values_by_metric["total_tokens"]),
            "cached": _stats(values_by_metric["cached_tokens"]),
        },
        "latency": {
            "p50_ms": _stats(values_by_metric["p50_latency_ms"]),
            "p95_ms": _stats(values_by_metric["p95_latency_ms"]),
            "mean_ms": _stats(values_by_metric["mean_latency_ms"]),
            "p50_end_to_end_ms": _stats(values_by_metric["p50_end_to_end_ms"]),
            "p95_end_to_end_ms": _stats(values_by_metric["p95_end_to_end_ms"]),
        },
        "cost_usd": _stats(values_by_metric["cost_usd"]),
        "paid_calls": _stats(values_by_metric["paid_calls"]),
        "attempts": _stats(values_by_metric["attempts"]),
        "numeric_accuracy": _stats(values_by_metric["numeric_accuracy"]),
        "evidence_consistency": _stats(values_by_metric["evidence_consistency"]),
        "pair_relative": {
            "base": "F",
            "available": pair_available,
            "by_repeat": pair_relative,
        },
        "d_vs_a_ratio_by_repeat": ratio_by_repeat,
        "status_by_repeat": [
            {"run_id": run["run_id"], "status": run["arms"][arm].get("status")} for run in runs
        ],
    }


def _prompt_variants(runs: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group runs by per-arm prompt/context digest to expose drifted variants."""

    canonical_by_arm = (runs[0].get("prompt_signature") or {}).get("by_arm") or {}
    variants: dict[str, list[dict[str, Any]]] = {}
    for arm in REQUIRED_ARMS:
        groups: dict[str | None, list[dict[str, Any]]] = {}
        for run in runs:
            sha = ((run.get("prompt_signature") or {}).get("by_arm") or {}).get(arm, {}).get(
                "sha256"
            )
            groups.setdefault(sha, []).append(run)
        arm_variants = []
        canonical_sha = (canonical_by_arm.get(arm) or {}).get("sha256")
        for sha, group in groups.items():
            if arm == "B" and sha != canonical_sha:
                label = "B/masked-string-v2 (recursive string-only masking)"
            elif arm == "B":
                label = "B (canonical whole-JSON masking)"
            else:
                label = f"{arm} (canonical prompt variant)"
            stats = _arm_aggregate(group, arm)
            summary_keys = (
                "utility",
                "coverage",
                "failures",
                "invalid_proposals",
                "leakage",
                "tokens",
                "latency",
                "cost_usd",
                "pair_relative",
                "status_by_repeat",
            )
            arm_variants.append(
                {
                    "label": label,
                    "prompt_sha256": sha,
                    "run_ids": [run["run_id"] for run in group],
                    "repeats": len(group),
                    "aggregate": {key: stats[key] for key in summary_keys},
                }
            )
        arm_variants.sort(key=lambda item: (-item["repeats"], item["label"]))
        variants[arm] = arm_variants
    return {
        arm: items
        for arm, items in variants.items()
        if len(items) > 1 or arm == "B"
    }


def _ac09_by_repeat(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output = []
    for run in runs:
        ac09 = run["report"].get("ac09") or {}
        ratio = ac09.get("ratio_strict_to_full")
        strict_utility = ac09.get("strict_utility")
        full_utility = ac09.get("full_context_utility")
        ratio_available = ratio is not None
        ci_available = bool(ac09.get("ratio_ci_95"))
        passed = ac09.get("passed")
        status = ac09.get("status")
        if status is None:
            if passed is True:
                status = "PASS"
            elif ac09.get("blocked"):
                status = "BLOCKED"
            elif passed is False:
                status = "FAIL"
            else:
                status = "UNKNOWN"
        output.append(
            {
                "run_id": run["run_id"],
                "status": status,
                "passed": passed,
                "gate": ac09.get("gate"),
                "full_context_utility": full_utility,
                "strict_utility": strict_utility,
                "ratio_strict_to_full": ratio,
                "ratio_ci_95": ac09.get("ratio_ci_95"),
                "ratio_available": ratio_available,
                "ci_available": ci_available,
                "ratio_ge_90pct": ratio is not None and float(ratio) >= 0.9,
                "full_coverage": ac09.get("full_coverage"),
                "strict_coverage": ac09.get("strict_coverage"),
                "coverage_complete": bool(ac09.get("full_coverage"))
                and bool(ac09.get("strict_coverage")),
                "n_paired_tasks": ac09.get("n_paired_tasks"),
                "reason": ac09.get("reason"),
                "recomputed_ratio": (
                    _round(float(strict_utility) / float(full_utility), 6)
                    if full_utility not in (None, 0) and strict_utility is not None
                    else None
                ),
            }
        )
    return output


def _ac09_aggregate(by_repeat: list[dict[str, Any]]) -> dict[str, Any]:
    ratios = [item["ratio_strict_to_full"] for item in by_repeat if item["ratio_strict_to_full"] is not None]
    ratio_stats = _stats(ratios, digits=6)
    passed_flags = [item.get("passed") for item in by_repeat]
    statuses = [str(item.get("status")) for item in by_repeat]
    coverage_complete = all(
        bool(item.get("full_coverage")) and bool(item.get("strict_coverage"))
        for item in by_repeat
    )
    ratio_ge_90 = [item.get("ratio_ge_90pct") for item in by_repeat]
    all_ratio_ge_90 = all(flag is True for flag in ratio_ge_90)
    if all(flag is True for flag in passed_flags) and coverage_complete and all_ratio_ge_90:
        status = "PASS"
    elif any(flag is False for flag in ratio_ge_90):
        status = "FAIL"
    elif not coverage_complete or any(value == "BLOCKED" for value in statuses):
        status = "BLOCKED"
    else:
        status = "MIXED"
    return {
        "status": status,
        "all_repeats_pass": all(flag is True for flag in passed_flags),
        "all_repeats_full_coverage": coverage_complete,
        "all_repeats_ratio_ge_90pct": all_ratio_ge_90,
        "coverage_incomplete_repeats": [
            item["run_id"] for item in by_repeat if not item.get("coverage_complete")
        ],
        "ratio_below_90pct_repeats": [
            item["run_id"] for item in by_repeat if item.get("ratio_ge_90pct") is False
        ],
        "statuses_by_repeat": statuses,
        "ratio_stats": ratio_stats,
        "n_repeats": len(by_repeat),
        "gate": "arm D utility >= 90% of arm A utility (A > 0) and full A/D coverage",
        "note": (
            "Each ratio is the frozen repeat's own strict-D/full-A utility ratio; "
            "confidence intervals are repeat-level bootstrap intervals, not pooled. "
            "A repeat with incomplete A/D coverage cannot supply a PASS even when its "
            "observed ratio is at least 0.9."
        ),
    }


def _historical_prior_probe_spend() -> dict[str, Any]:
    if not RC2_SPEND_LEDGER.is_file():
        return {"available": False, "amount_usd": 0.0, "absent_runs": []}
    payload = _read_json(RC2_SPEND_LEDGER)
    absent = []
    for item in payload.get("runs_included") or []:
        path = Path(str(item.get("results_dir") or ""))
        if not (path / "ledger.jsonl").is_file():
            absent.append(
                {
                    "results_dir": str(path),
                    "spent_usd": _round(item.get("spent_usd") or 0.0),
                }
            )
    return {
        "available": True,
        "amount_usd": _round(sum(float(item["spent_usd"] or 0.0) for item in absent)),
        "absent_runs": absent,
        "source": str(RC2_SPEND_LEDGER.relative_to(ROOT)),
    }


def _spend_summary(
    runs: list[dict[str, Any]], results_root: Path, cap_usd: float
) -> dict[str, Any]:
    selected_ids = {run["run_id"] for run in runs}
    visible_runs = []
    for run_dir in sorted(results_root.glob("live-*")):
        ledger = run_dir / "ledger.jsonl"
        if not run_dir.is_dir() or not ledger.is_file():
            continue
        rows = _read_jsonl(ledger)
        visible_runs.append(
            {
                "run_id": run_dir.name,
                "selected_repeat": run_dir.name in selected_ids,
                "attempts": len(rows),
                "cost_usd": _round(sum(float(row.get("cost_usd") or 0.0) for row in rows)),
                "ledger_sha256": _sha256(ledger),
            }
        )
    visible_total = sum(float(item["cost_usd"] or 0.0) for item in visible_runs)
    selected_total = sum(
        float(item["cost_usd"] or 0.0) for item in visible_runs if item["selected_repeat"]
    )
    historical = _historical_prior_probe_spend()
    documented_total = visible_total + float(historical["amount_usd"] or 0.0)
    return {
        "budget_cap_usd": cap_usd,
        "visible_live_runs": visible_runs,
        "visible_live_spend_usd": _round(visible_total),
        "selected_repeats_spend_usd": _round(selected_total),
        "documented_historical_probe_spend_usd": historical,
        "total_spend_usd": _round(documented_total),
        "remaining_budget_usd": _round(max(0.0, cap_usd - documented_total)),
        "cap_compliant": documented_total <= cap_usd + 1e-9,
        "basis": (
            "Sum of every visible benchmarks/results/live-*/ledger.jsonl plus documented rc.2 "
            "probe ledgers whose run directories are no longer present (rc.2 spend-ledger.json). "
            "The OpenRouter account basis is reconciled separately."
        ),
    }


def _reconciliation_summary(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        payload = _read_json(path)
    except (OSError, ValueError):
        return None
    reconciliation = payload.get("reconciliation") or {}
    compliance = payload.get("cap_compliance") or {}
    scope = payload.get("paid_call_scope") or {}
    return {
        "source": path.name,
        "generated_at": payload.get("generated_at"),
        "account_usage_usd": reconciliation.get("account_usage_usd"),
        "documented_live_ledger_total_usd": compliance.get(
            "documented_live_ledger_total_usd"
        ),
        "cap_compliant": compliance.get("cap_compliant"),
        "remaining_account_usd": compliance.get("remaining_account_usd"),
        "unexplained_account_minus_documented_usd": reconciliation.get(
            "unexplained_account_minus_documented_usd"
        ),
        "no_unapproved_live_attempts_observed": scope.get(
            "no_unapproved_live_attempts_observed"
        ),
        "historical_rc2_smoke": scope.get("historical_rc2_smoke"),
    }


def _per_run_reference(
    run: dict[str, Any], mirror_dir: Path, artifacts: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "run_id": run["run_id"],
        "source_dir": str(run["dir"].relative_to(ROOT)) if run["dir"].is_relative_to(ROOT) else str(run["dir"]),
        "mirror_dir": str(mirror_dir.relative_to(ROOT)) if mirror_dir.is_relative_to(ROOT) else str(mirror_dir),
        "release": run["report"].get("release"),
        "run_kind": run["report"].get("run_kind"),
        "stop_reason": run["report"].get("stop_reason"),
        "generated_at": run["report"].get("generated_at"),
        "task_count": len(run["task_ids"]),
        "arms": list(REQUIRED_ARMS),
        "prompt_digests": run["prompt_signature"],
        "freeze_sha256": _sha256(run["freeze_path"]),
        "config_sha256": _sha256(run["config_path"]),
        "report_sha256": _sha256(run["report_path"]),
        "ledger_sha256": _sha256(run["ledger_path"]),
        "artifacts": artifacts,
    }


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _aggregate_markdown(aggregate: dict[str, Any]) -> str:
    lines = [
        "# Live benchmark repeats — aggregate (PV-1205)",
        "",
        f"- Generated: `{aggregate['generated_at']}`",
        f"- Release: `{aggregate['release']}`",
        f"- Commit: `{aggregate['commit']}`",
        f"- Repeats: **{aggregate['repeats_total']}** (required: {aggregate['repeats_required']})",
        f"- Frozen tasks per repeat: {aggregate['frozen_config']['task_count']}",
        f"- Budget cap: ${aggregate['spend']['budget_cap_usd']:.2f}",
        f"- Documented live spend: ${aggregate['spend']['total_spend_usd']:.6f}",
        f"- Remaining budget: ${aggregate['spend']['remaining_budget_usd']:.6f}",
        f"- AC-09: **{aggregate['ac09']['status']}**",
        f"- F deterministic stability: **{aggregate['f_stability']['stable']}**",
        "",
        "## Repeats",
        "",
        "| Repeat | Run directory | Stop reason | Min A–D coverage | Paid attempts | Ledger USD | Report USD | AC-09 |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    reconciliation = aggregate.get("cost_reconciliation") or {}
    if reconciliation:
        heading = lines.index("## Repeats")
        lines[heading:heading] = [
            f"- OpenRouter account usage at reconciliation: "
            f"${float(reconciliation.get('account_usage_usd') or 0.0):.6f}",
            f"- Account reconciliation cap compliant: "
            f"**{reconciliation.get('cap_compliant')}**; unexplained account-minus-documented "
            f"usage: ${float(reconciliation.get('unexplained_account_minus_documented_usd') or 0.0):.6f}",
            "",
        ]
    ac09_map = {item["run_id"]: item for item in aggregate["ac09_by_repeat"]}
    for run in aggregate["repeats"]:
        ac09 = ac09_map.get(run["run_id"], {})
        stochastic_coverage = [
            float((run.get("coverage") or {}).get(arm) or 0.0) for arm in STOCHASTIC_ARMS
        ]
        min_coverage = min(stochastic_coverage) if stochastic_coverage else 0.0
        lines.append(
            f"| {run['run_id']} | `{run['dir']}` | {run['stop_reason']} | "
            f"{min_coverage:.3f} | {run['ledger']['attempts']} | "
            f"{run['ledger']['cost_usd']:.6f} | {run['report_cost_usd']:.6f} | "
            f"{ac09.get('status')} |"
        )
    lines += [
        "",
        "## Per-arm aggregate",
        "",
        "Utility stats are across the three repeat-level arm means; median/min/max are computed "
        "over those three values. Tokens and cost are per repeat.",
        "",
        "| Arm | Utility mean (median; min–max) | Coverage | Failures | Invalid | Leakage | "
        "Prompt tokens (mean) | p50 ms (mean) | p95 ms (mean) | Cost USD (mean) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in REQUIRED_ARMS:
        item = aggregate["arms"][arm]
        utility = item["utility"]
        lines.append(
            f"| {arm} | {utility['mean']:.6f} ({utility['median']:.6f}; "
            f"{utility['min']:.6f}–{utility['max']:.6f}) | {item['coverage']['mean']:.3f} | "
            f"{item['failures']['sum']:.0f} | {item['invalid_proposals']['sum']:.0f} | "
            f"{item['leakage']['events']['sum']:.0f} | "
            f"{item['tokens']['prompt']['mean']:.0f} | {item['latency']['p50_ms']['mean']:.1f} | "
            f"{item['latency']['p95_ms']['mean']:.1f} | {item['cost_usd']['mean']:.6f} |"
        )
    lines += [
        "",
        "## AC-09 by repeat",
        "",
        "| Repeat | Status | Full A utility | Strict D utility | D/A ratio | 95% CI | Paired tasks |",
        "|---|---|---:|---:|---:|---|---:|",
    ]
    for item in aggregate["ac09_by_repeat"]:
        ci = item.get("ratio_ci_95")
        ci_text = f"{ci[0]:.6f}–{ci[1]:.6f}" if isinstance(ci, list) and len(ci) == 2 else "n/a"
        ratio = item.get("ratio_strict_to_full")
        lines.append(
            f"| {item['run_id']} | {item['status']} | "
            f"{item.get('full_context_utility')} | {item.get('strict_utility')} | "
            f"{ratio if ratio is not None else 'n/a'} | {ci_text} | {item.get('n_paired_tasks')} |"
        )
    lines += [
        "",
        "## Frozen prompt/context digest drift",
        "",
        "Per-arm prompt/context digests are compared with the canonical rc.2 run. Any drifted "
        "arm is reported but is not directly comparable to the canonical prompts.",
        "",
        "| Repeat | Drifted arms |",
        "|---|---|",
    ]
    for item in (aggregate.get("prompt_drift") or {}).get("by_run") or []:
        drifted = ", ".join(item.get("drifted_arms") or []) or "none"
        lines.append(f"| {item['run_id']} | {drifted} |")
    lines += [
        "",
        "### Prompt/context variants",
        "",
        "Drifted arms are split into variants so the canonical-prompt measurements remain "
        "visible alongside the changed variant.",
        "",
        "| Arm | Variant | Repeats | Run IDs | Utility mean (median; min–max) | Coverage mean | Cost mean USD |",
        "|---|---|---:|---|---|---:|---:|",
    ]
    for arm, variants in sorted((aggregate.get("prompt_variants") or {}).items()):
        for variant in variants:
            utility = variant["aggregate"]["utility"]
            coverage = variant["aggregate"]["coverage"]
            cost = variant["aggregate"]["cost_usd"]
            lines.append(
                f"| {arm} | {variant['label']} | {variant['repeats']} | "
                f"{', '.join(variant['run_ids'])} | "
                f"{utility['mean']:.6f} ({utility['median']:.6f}; "
                f"{utility['min']:.6f}–{utility['max']:.6f}) | "
                f"{coverage['mean']:.3f} | {cost['mean']:.6f} |"
            )
    lines += [
        "",
        "## Pair-relative availability",
        "",
        "| Arm | Incremental value vs F and 95% CI available in all repeats |",
        "|---|---|",
    ]
    for arm in REQUIRED_ARMS:
        lines.append(f"| {arm} | {aggregate['arms'][arm]['pair_relative']['available']} |")
    lines += [
        "",
        "## Leakage measurements",
        "",
        "These are the frozen leakage-scan counts. Repeat #2's broadened standalone "
        "ACCOUNT_NUMBER detector is visible in the raw PII-type breakdown; the counts are "
        "reported as measured.",
        "",
        "| Repeat | Arm | Events | Canary | PII | Raw PII types |",
        "|---|---|---:|---:|---:|---|",
    ]
    for run_leakage in (aggregate.get("leakage_summary") or {}).get("by_repeat") or []:
        for arm in REQUIRED_ARMS:
            item = (run_leakage.get("arms") or {}).get(arm) or {}
            types = ", ".join(
                f"{key}={value}" for key, value in (item.get("raw_pii_types") or {}).items()
            )
            lines.append(
                f"| {run_leakage['run_id']} | {arm} | {item.get('leakage_events')} | "
                f"{item.get('canary_leaks')} | {item.get('pii_leaks')} | {types or 'none'} |"
            )
    requirement = aggregate["repeat_requirement"]
    lines += [
        "",
        "## Repeat requirement",
        "",
        f"- Stochastic arms A–D: {requirement['stochastic_arms']}",
        f"- Repeats required: {aggregate['repeats_required']}; observed: {aggregate['repeats_total']}",
        f"- Run-count requirement satisfied: **{requirement['satisfied']}**",
        f"- Complete repeats (A–D/F): **{requirement['complete_repeats']}** of "
        f"{aggregate['repeats_total']}",
        f"- Complete stochastic A–D repeats: **{requirement['complete_stochastic_repeats']}** of "
        f"{aggregate['repeats_total']}",
        f"- F deterministic baseline stable: **{aggregate['f_stability']['stable']}**",
        "",
        "## Unselected live-* directories",
        "",
    ]
    excluded = (aggregate.get("selection") or {}).get("excluded_candidates") or []
    if not excluded:
        lines.append("None.")
    else:
        lines += [
            "| Directory | Reason |",
            "|---|---|",
        ]
        for item in excluded:
            lines.append(f"| `{item.get('dir')}` | {item.get('reason')} |")
    lines += [
        "",
        "## Files",
        "",
        "- `aggregate.json` — full repeat-level and aggregate data.",
        "- `runs/<run_id>.json` and `runs/<run_id>/` — per-run references and mirrored raw artifacts.",
        "- `manifest.json` / `checksums.sha256` — artifact hashes.",
        "- `../metrics/benchmark_repeats.json` — compact machine-readable summary.",
        "",
    ]
    return "\n".join(lines)


def _readme(aggregate: dict[str, Any]) -> str:
    requirement = aggregate["repeat_requirement"]
    return f"""# Live benchmark repeats (v1.0.0-rc.3 / PV-1205)

This directory aggregates the canonical rc.2 live run and the two approved
additional full repeats of arms A, B, C, D and F (arm E remains skipped).

- Generated: `{aggregate['generated_at']}`
- Commit: `{aggregate['commit']}`
- Repeat directories:
{''.join(f"  - `{run['dir']}`" for run in aggregate['repeats'])}
- Repeats: {aggregate['repeats_total']} (required: {aggregate['repeats_required']}); complete
  A–D/F repeats: {requirement['complete_repeats']} of {aggregate['repeats_total']}
- AC-09 aggregate status: **{aggregate['ac09']['status']}**
- Frozen prompt/context drift arms: {', '.join(aggregate['prompt_drift']['drifted_arms']) or 'none'}
- Leakage note: measured leakage includes repeat #2's broadened ACCOUNT_NUMBER detector; see
  `aggregate.md` and `aggregate.json` for per-repeat counts and PII types.
- F deterministic stability: **{aggregate['f_stability']['stable']}**
- Documented live spend: **${aggregate['spend']['total_spend_usd']:.6f}** of the ${aggregate['spend']['budget_cap_usd']:.2f} cap; remaining **${aggregate['spend']['remaining_budget_usd']:.6f}**.
- OpenRouter account usage: **{f'${float(aggregate["cost_reconciliation"]["account_usage_usd"]):.6f}' if aggregate.get("cost_reconciliation") else 'pending reconciliation'}**.
- OpenRouter account reconciliation: `cost_reconciliation.json` in this directory.

The raw per-run artifacts are mirrored under `runs/<run_id>/`; the original run
directories under `benchmarks/results/` are unchanged. Prompts are represented
by hashes only. The frozen configuration (model `openai/gpt-4.1-nano`, provider
allowlist `azure`, 120 tasks, temperature 0, seed 42, max output 400, strict
schema, cap $5) is recorded per run and enforced by the runner. Failures,
unselected live-* directories and any repeat with incomplete coverage are
reported in `aggregate.json`/`aggregate.md` rather than hidden. Where an arm's
frozen prompt/context digest drifted, the aggregate reports all repeats and
also splits the arm into prompt variants (for example, repeat #2's arm B is
labelled `B/masked-string-v2`).

`aggregate.json` contains all repeat-level values and the per-arm summary;
`aggregate.md` is the readable table. `manifest.json` and `checksums.sha256`
cover the evidence files. The compact summary is
`../metrics/benchmark_repeats.json`.

Reproduce this aggregation (no paid calls):

```bash
.venv/bin/python scripts/aggregate_live_repeats.py
.venv/bin/python scripts/reconcile_openrouter_usage.py
```
"""


def _audit_unselected_live_dirs(
    results_root: Path, selected: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Describe every live-* directory not included in the aggregate."""

    selected_ids = {run["run_id"] for run in selected}
    audit: list[dict[str, Any]] = []
    for path in sorted(results_root.glob("live-*")):
        if not path.is_dir() or path.name in selected_ids:
            continue
        files = sorted(path.rglob("*"))
        file_list = [item for item in files if item.is_file()]
        entry: dict[str, Any] = {
            "run_id": path.name,
            "dir": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
            "file_count": len(file_list),
            "files": [item.relative_to(path).as_posix() for item in file_list[:20]],
        }
        report_path = path / "report.json"
        if not file_list:
            entry["reason"] = (
                "empty directory: the run failed before writing freeze/config/ledger; "
                "no paid calls were recorded"
            )
        elif report_path.is_file():
            try:
                report = _read_json(report_path)
            except (OSError, ValueError):
                report = {}
            entry["run_kind"] = report.get("run_kind")
            entry["stop_reason"] = report.get("stop_reason")
            entry["arms"] = [
                item.get("arm") for item in report.get("arms", []) if isinstance(item, dict)
            ]
            if report.get("run_kind") == "smoke":
                entry["reason"] = "smoke run, not a full repeat"
            elif report.get("run_kind") != "full":
                entry["reason"] = f"run_kind={report.get('run_kind')!r} is not a full repeat"
            else:
                missing = [
                    arm
                    for arm in REQUIRED_ARMS
                    if arm not in {item.get("arm") for item in report.get("arms", [])}
                ]
                entry["reason"] = (
                    f"full run but missing arms {missing}" if missing else "not selected"
                )
        elif not (path / "ledger.jsonl").is_file():
            entry["reason"] = (
                "partial setup artifacts without a report or ledger; no paid calls were recorded"
            )
        else:
            entry["reason"] = "incomplete run without report.json"
        audit.append(entry)
    return audit


def _select_runs(
    results_root: Path,
    canonical_dir: Path,
    explicit_dirs: list[Path],
    expected_repeats: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    canonical = _load_run(canonical_dir)
    if canonical["run_id"] != canonical_dir.name:
        raise ValueError("canonical run id mismatch")
    selected = [canonical]
    if explicit_dirs:
        for path in explicit_dirs:
            if path.resolve() == canonical_dir.resolve():
                continue
            run = _load_run(path)
            if not _same_frozen_config(run, canonical):
                raise ValueError(f"{path} does not match the frozen canonical configuration")
            selected.append(run)
        excluded: list[dict[str, Any]] = []
    else:
        candidates: list[dict[str, Any]] = []
        excluded = []
        for path in sorted(results_root.glob("live-*")):
            if not path.is_dir() or path.resolve() == canonical_dir.resolve():
                continue
            try:
                run = _load_run(path)
            except ValueError:
                continue
            if not _same_frozen_config(run, canonical):
                continue
            if not _coverage_complete(run):
                excluded.append(
                    {
                        "dir": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
                        "reason": "incomplete A/B/C/D/F coverage",
                    }
                )
                continue
            candidates.append(run)
        candidates.sort(key=lambda item: item["run_id"])
        for run in candidates[: max(0, expected_repeats - 1)]:
            selected.append(run)
        for run in candidates[max(0, expected_repeats - 1) :]:
            excluded.append(
                {
                    "dir": str(run["dir"].relative_to(ROOT))
                    if run["dir"].is_relative_to(ROOT)
                    else str(run["dir"]),
                    "reason": "not selected (expected repeat count already reached)",
                }
            )
    if len(selected) != expected_repeats:
        raise SystemExit(
            f"selected {len(selected)} repeat(s) but expected {expected_repeats}; "
            "provide --run-dir for each additional repeat"
        )
    return selected, excluded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--evidence-root", type=Path, default=DEFAULT_EVIDENCE_ROOT)
    parser.add_argument("--canonical-dir", type=Path, default=None)
    parser.add_argument(
        "--run-dir",
        type=Path,
        action="append",
        default=[],
        help="explicit additional repeat directory (repeatable); overrides auto-discovery",
    )
    parser.add_argument("--expected-repeats", type=int, default=REPEATS_REQUIRED)
    parser.add_argument("--release", default=RELEASE)
    parser.add_argument("--budget-cap-usd", type=float, default=BUDGET_CAP_USD)
    args = parser.parse_args(argv)

    results_root = args.results_root.resolve()
    evidence_root = args.evidence_root.resolve()
    canonical_dir = (
        args.canonical_dir.resolve()
        if args.canonical_dir
        else results_root / DEFAULT_CANONICAL_RUN
    )
    explicit = [path.resolve() for path in args.run_dir]
    runs, excluded = _select_runs(results_root, canonical_dir, explicit, args.expected_repeats)
    unselected_audit = _audit_unselected_live_dirs(results_root, runs)
    if unselected_audit:
        excluded = unselected_audit

    generated_at = _now()
    commit, git_dirty = _git_commit()
    scripts = _script_hashes()

    prompt_drift = _prompt_drift(runs)
    prompt_variants = _prompt_variants(runs)
    leakage_summary = _leakage_summary(runs)
    arm_aggregates = {arm: _arm_aggregate(runs, arm) for arm in REQUIRED_ARMS}
    for arm, arm_aggregate in arm_aggregates.items():
        arm_aggregate["prompt_comparable_across_all_repeats"] = (
            arm not in prompt_drift["drifted_arms"]
        )
        if arm in prompt_variants:
            arm_aggregate["prompt_variants"] = prompt_variants[arm]
    ac09_by_repeat = _ac09_by_repeat(runs)
    ac09_aggregate = _ac09_aggregate(ac09_by_repeat)
    f_stability = _f_stability(runs)
    spend = _spend_summary(runs, results_root, args.budget_cap_usd)
    cost_reconciliation = _reconciliation_summary(
        evidence_root / "benchmark-repeats" / "cost_reconciliation.json"
    )
    ledger_summaries = [_ledger_summary(run) for run in runs]

    complete_repeat_displays = [
        {
            "run_id": run["run_id"],
            "stochastic_arms_complete": all(
                float(run["arms"][arm].get("coverage") or 0.0) >= 1.0 for arm in STOCHASTIC_ARMS
            ),
            "required_arms_complete": _coverage_complete(run),
        }
        for run in runs
    ]
    complete_repeats = sum(1 for item in complete_repeat_displays if item["required_arms_complete"])
    complete_stochastic_repeats = sum(
        1 for item in complete_repeat_displays if item["stochastic_arms_complete"]
    )
    repeat_requirement = {
        "required": args.expected_repeats,
        "observed": len(runs),
        "stochastic_arms": list(STOCHASTIC_ARMS),
        "satisfied": len(runs) >= args.expected_repeats,
        "complete_repeats": complete_repeats,
        "complete_stochastic_repeats": complete_stochastic_repeats,
        "all_repeats_complete": complete_repeats == len(runs),
        "per_repeat_completeness": complete_repeat_displays,
        "note": (
            "At least three repeat runs of the stochastic model arms A–D are required for the "
            "rc.3 stochastic-repetition evidence. The run-count requirement is satisfied when "
            "three repeat directories exist, but a repeat with incomplete A–D coverage is "
            "reported separately and cannot supply an AC-09 PASS. F is deterministic and is "
            "checked for content stability instead of repetition sampling."
        ),
    }
    frozen_config = {
        "cloud_model": runs[0]["signature"]["cloud_model"],
        "provider_allowlist": runs[0]["signature"]["provider_allowlist"],
        "routing": runs[0]["signature"]["routing"],
        "temperature": runs[0]["signature"]["temperature"],
        "seed": runs[0]["signature"]["seed"],
        "max_output_tokens": runs[0]["signature"]["max_output_tokens"],
        "response_format": runs[0]["signature"]["response_format"],
        "response_schema": runs[0]["signature"]["response_schema"],
        "task_count": len(runs[0]["task_ids"]),
        "task_ids_sha256": _sha256_text(json.dumps(runs[0]["task_ids"], separators=(",", ":"))),
        "corpus_manifest_sha256": runs[0]["signature"]["corpus_manifest_sha256"],
        "corpus_manifest_canonical_sha256": runs[0]["signature"][
            "corpus_manifest_canonical_sha256"
        ],
        "prompt_digests_required_arms_sha256": runs[0]["signature"][
            "prompt_digests_required_arms_sha256"
        ],
        "prompt_digests_by_arm": runs[0]["prompt_signature"].get("by_arm") or {},
        "budget_cap_usd": args.budget_cap_usd,
    }

    aggregate: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": generated_at,
        "release": args.release,
        "label": "live",
        "commit": commit,
        "git_tracked_dirty": git_dirty,
        "script_hashes": scripts,
        "repeats_total": len(runs),
        "repeats_required": args.expected_repeats,
        "repeat_requirement": repeat_requirement,
        "frozen_config": frozen_config,
        "selection": {
            "canonical_run": canonical_dir.name,
            "additional_runs": [run["run_id"] for run in runs[1:]],
            "excluded_candidates": excluded,
            "criteria": (
                "Full provider-live runs with 120 frozen tasks, arms A/B/C/D/F, and the same "
                "model/provider/temperature/seed/output/schema/corpus/task-set configuration "
                "as the canonical rc.2 run. Per-arm prompt/context digests are compared and "
                "any drift is reported explicitly rather than silently dropped."
            ),
        },
        "repeats": [
            {
                "run_id": run["run_id"],
                "dir": (
                    str(run["dir"].relative_to(ROOT))
                    if run["dir"].is_relative_to(ROOT)
                    else str(run["dir"])
                ),
                "release": run["report"].get("release"),
                "generated_at": run["report"].get("generated_at"),
                "run_kind": run["report"].get("run_kind"),
                "stop_reason": run["report"].get("stop_reason"),
                "report_cost_usd": run["report_cost_usd"],
                "report_sha256": _sha256(run["report_path"]),
                "freeze_sha256": _sha256(run["freeze_path"]),
                "config_sha256": _sha256(run["config_path"]),
                "ledger_sha256": _sha256(run["ledger_path"]),
                "ledger": ledger_summaries[index],
                "prompt_digests": run["prompt_signature"],
                "coverage": {
                    arm: run["arms"][arm].get("coverage") for arm in REQUIRED_ARMS
                },
            }
            for index, run in enumerate(runs)
        ],
        "arms": arm_aggregates,
        "ac09": {**ac09_aggregate, "by_repeat": ac09_by_repeat},
        "ac09_by_repeat": ac09_by_repeat,
        "prompt_drift": prompt_drift,
        "prompt_variants": prompt_variants,
        "leakage_summary": leakage_summary,
        "f_stability": f_stability,
        "spend": spend,
        "cost_reconciliation": cost_reconciliation,
        "frozen_config_note": (
            "The original rc.2 run included arm E in its frozen arms list; E was blocked and is "
            "excluded from this rc.3 repeat aggregate. The two new repeats freeze A/B/C/D/F."
        ),
    }

    compact = {
        "schema_version": "1.0",
        "generated_at": generated_at,
        "release": args.release,
        "commit": commit,
        "git_tracked_dirty": git_dirty,
        "script_hashes": scripts,
        "repeats_total": len(runs),
        "repeats_required": args.expected_repeats,
        "arms": arm_aggregates,
        "repeats": [
            {
                "run_id": run["run_id"],
                "dir": (
                    str(run["dir"].relative_to(ROOT))
                    if run["dir"].is_relative_to(ROOT)
                    else str(run["dir"])
                ),
                "report_sha256": _sha256(run["report_path"]),
                "freeze_sha256": _sha256(run["freeze_path"]),
                "config_sha256": _sha256(run["config_path"]),
                "ledger_sha256": _sha256(run["ledger_path"]),
            }
            for run in runs
        ],
        "aggregate": {
            "arm_ids": list(REQUIRED_ARMS),
            "arms": arm_aggregates,
            "ac09": ac09_aggregate,
            "prompt_drift": prompt_drift,
            "prompt_variants": prompt_variants,
            "leakage_summary": leakage_summary,
            "f_stability": f_stability,
            "frozen_config": frozen_config,
            "repeat_requirement": repeat_requirement,
            "spend": spend,
            "cost_reconciliation": cost_reconciliation,
        },
        "ac09_by_repeat": ac09_by_repeat,
        "prompt_drift": prompt_drift,
        "prompt_variants": prompt_variants,
        "leakage_summary": leakage_summary,
        "budget_cap_usd": args.budget_cap_usd,
        "total_spend_usd": spend["total_spend_usd"],
        "remaining_budget_usd": spend["remaining_budget_usd"],
        "cost_reconciliation": cost_reconciliation,
    }

    bundle_dir = evidence_root / "benchmark-repeats"
    runs_dir = bundle_dir / "runs"
    if runs_dir.exists():
        shutil.rmtree(runs_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)

    mirrored: list[dict[str, Any]] = []
    for run in runs:
        mirror_dir = runs_dir / run["run_id"]
        _mirror_run(run["dir"], mirror_dir)
        artifacts = _artifact_hashes(run["dir"])
        reference = _per_run_reference(run, mirror_dir, artifacts)
        _write_json(runs_dir / f"{run['run_id']}.json", reference)
        mirrored.append(reference)

    _write_json(bundle_dir / "aggregate.json", aggregate)
    _write_text(bundle_dir / "aggregate.md", _aggregate_markdown(aggregate))
    _write_text(bundle_dir / "README.md", _readme(aggregate))
    metrics_path = evidence_root / "metrics" / "benchmark_repeats.json"
    _write_json(metrics_path, compact)

    manifest_files = []
    for path in sorted(item for item in bundle_dir.rglob("*") if item.is_file()):
        if path.name in {"manifest.json", "checksums.sha256"}:
            continue
        manifest_files.append(
            {
                "path": path.relative_to(bundle_dir).as_posix(),
                "sha256": _sha256(path),
                "bytes": path.stat().st_size,
            }
        )
    manifest = {
        "schema_version": "1.0",
        "generated_at": generated_at,
        "release": args.release,
        "suite": "benchmark-repeats",
        "status": "passed" if repeat_requirement["satisfied"] else "failed",
        "commit": commit,
        "git_tracked_dirty": git_dirty,
        "script_hashes": scripts,
        "source_runs": mirrored,
        "files": manifest_files,
        "derived_files": [
            {
                "path": "../metrics/benchmark_repeats.json",
                "sha256": _sha256(metrics_path),
                "bytes": metrics_path.stat().st_size,
            }
        ],
        "notes": [
            "Prompt bodies are not stored in the benchmark runs; prompts are represented by hashes.",
            "Raw per-run artifacts are mirrored for traceability; original benchmark directories are unchanged.",
            "No paid calls were made by this aggregation script.",
        ],
    }
    _write_json(bundle_dir / "manifest.json", manifest)
    checksum_lines = []
    for path in sorted(item for item in bundle_dir.rglob("*") if item.is_file()):
        if path.name == "checksums.sha256":
            continue
        checksum_lines.append(
            f"{_sha256(path)}  {path.relative_to(bundle_dir).as_posix()}"
        )
    _write_text(bundle_dir / "checksums.sha256", "\n".join(checksum_lines) + "\n")

    summary = {
        "evidence_dir": str(bundle_dir),
        "compact_metrics": str(metrics_path),
        "repeats": [run["run_id"] for run in runs],
        "repeats_total": aggregate["repeats_total"],
        "ac09_status": aggregate["ac09"]["status"],
        "f_stable": aggregate["f_stability"]["stable"],
        "total_spend_usd": aggregate["spend"]["total_spend_usd"],
        "remaining_budget_usd": aggregate["spend"]["remaining_budget_usd"],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
