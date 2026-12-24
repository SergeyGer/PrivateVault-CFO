#!/usr/bin/env python3
"""Run or plan the isolated live privacy-utility benchmark (PV-1105).

Examples:
  .venv/bin/python scripts/run_live_benchmark.py --plan
  .venv/bin/python scripts/run_live_benchmark.py --plan --tasks-per-arm 120 --json
  .venv/bin/python scripts/run_live_benchmark.py --max-cost-usd 5.0 --max-paid-calls 600
  .venv/bin/python scripts/run_live_benchmark.py --resume
  .venv/bin/python scripts/run_live_benchmark.py --tasks-per-arm 1 \
      --task-ids task-test-P09-portfolio_scenario-01 --arms D --run-kind smoke --no-evidence

The OpenRouter key is read from settings/.env and is never printed or logged.
Arms A-C are benchmark-only and never pass through the production gateway.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.benchmark.live import (  # noqa: E402
    LIVE_ARMS,
    LOCAL_BASE_URL,
    LOCAL_MODEL,
    MODEL,
    MODEL_ALLOWLIST,
    PROVIDER_ALLOWLIST,
    RunOptions,
    build_live_plan,
    run_live_benchmark,
)
from pvcfo.config import reload_settings  # noqa: E402


def _csv(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _plan_summary(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "plan_only": True,
        "release": plan["release"],
        "label": plan["label"],
        "model": plan["model"],
        "route": plan["routing"],
        "response_schema_mode": plan["response_schema_mode"],
        "local_model": plan["local_model"],
        "dataset": {
            "corpus_version": plan["dataset"]["corpus_version"],
            "corpus_manifest_sha256": plan["dataset"]["corpus_manifest_sha256"],
            "task_count": plan["dataset"]["task_count"],
            "by_profile": plan["dataset"]["by_profile"],
            "by_intent": plan["dataset"]["by_intent"],
        },
        "per_arm": {
            arm: {
                "calls": item["calls"],
                "max_context_chars": item["max_context_chars"],
                "expected_prompt_tokens": item["prompt_tokens_expected"],
                "conservative_prompt_tokens": item["prompt_tokens_budget_conservative"],
                "expected_cost_usd": item["cost_expected_usd"],
                "conservative_cost_usd": item["cost_budget_conservative_usd"],
                "projected_leakage_events": item["leakage_events_projected"],
            }
            for arm, item in plan["per_arm"].items()
        },
        "budget": plan["budget"],
        "provider_verification": {
            "openrouter_verified": plan["provider_verification"]["openrouter"].get("verified"),
            "openrouter_provider": plan["provider_verification"]["openrouter"].get("provider_name"),
            "openrouter_pricing_per_token": plan["provider_verification"]["openrouter"].get(
                "pricing_per_token"
            ),
            "local_model_verified": plan["provider_verification"]["local_ollama"].get("verified"),
            "local_model_digest": plan["provider_verification"]["local_ollama"].get("digest"),
            "local_quantization": (
                plan["provider_verification"]["local_ollama"].get("details") or {}
            ).get("quantization_level"),
        },
        "blocked_reasons": plan["blocked_reasons"],
        "safety_buffer_usd": plan["safety_buffer_usd"],
        "paid_calls_made": 0,
    }


def _report_summary(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "generated_at": report["generated_at"],
        "release": report["release"],
        "label": report["label"],
        "provider_live": report["provider_live"],
        "run_kind": report["run_kind"],
        "stop_reason": report["stop_reason"],
        "model": report["model_config"]["cloud"]["model"],
        "provider_allowlist": report["model_config"]["cloud"]["provider_allowlist"],
        "routing": report["model_config"]["cloud"]["routing"],
        "response_format": report["model_config"]["cloud"]["response_format"],
        "response_schema": report["model_config"]["cloud"]["response_schema"],
        "local_model": report["model_config"]["local"]["model"],
        "local_model_digest": report["model_config"]["local"].get("digest"),
        "task_counts": report["task_counts"],
        "coverage": report["coverage"]["by_arm"],
        "cost": {
            "actual_usd": report["cost"]["actual_usd"],
            "estimated_usd": report["cost"]["estimated_usd"],
            "total_cap_usd": report["cost"]["total_cap_usd"],
            "remaining_usd": report["cost"]["remaining_usd"],
            "prior_live_spend_usd": report["cost"]["prior_live_spend_usd"],
            "by_arm_actual_usd": report["cost"]["by_arm_actual_usd"],
        },
        "tokens": report["tokens"],
        "arms": [
            {
                "arm": arm["arm"],
                "name": arm["name"],
                "runs": arm["runs"],
                "planned": arm["planned"],
                "coverage": arm["coverage"],
                "utility": arm["utility"],
                "utility_ci_95": arm["utility_ci_95"],
                "incremental_value_vs_F": arm["incremental_value_vs_F"],
                "proposal_validity": arm["proposal_validity"],
                "invalid_proposals": arm["invalid_proposals"],
                "invalid_proposal_rate_of_received": arm["invalid_proposal_rate_of_received"],
                "leakage_events": arm["leakage_events"],
                "canary_leaks": arm["canary_leaks"],
                "failures": arm["failures"],
                "p50_latency_ms": arm["p50_latency_ms"],
                "p95_latency_ms": arm["p95_latency_ms"],
                "cost_usd": arm["cost_usd"],
                "prompt_tokens": arm["prompt_tokens"],
                "completion_tokens": arm["completion_tokens"],
                "local_only": arm["local_only"],
                "status": arm["status"],
            }
            for arm in report["arms"]
        ],
        "ac09": report["ac09"],
        "ac10": {
            "status": report["ac10"]["status"],
            "reason": report["ac10"]["reason"],
            "leakage_gate_status": report["ac10"]["leakage_gate_status"],
            "local_gate_status": report["ac10"]["local_gate_status"],
            "existing_definition": report["ac10"]["existing_definition"],
            "st11_all_bands": (
                report["ac10"]["st11_baseline"]["summary"]["all_bands"]
                if report["ac10"].get("st11_baseline")
                else None
            ),
        },
        "files": report["files"],
        "evidence": report.get("evidence"),
    }


def _resolve_resume(settings, value: str) -> Path:
    if value != "latest":
        return Path(value)
    candidates = sorted(
        path
        for path in settings.benchmark_path.glob("live-*")
        if path.is_dir() and (path / "freeze.json").is_file()
    )
    if not candidates:
        raise ValueError("No live-* run with freeze.json found to resume")
    return candidates[-1]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", action="store_true", help="print cost/coverage plan only; no paid calls")
    parser.add_argument("--max-cost-usd", type=float, default=5.0, help="hard total cap across live-* ledgers (default 5.0)")
    parser.add_argument("--tasks-per-arm", type=int, default=120, help="stratified task sample per arm (default 120)")
    parser.add_argument("--model", default=MODEL, help=f"OpenRouter model (frozen allowlist: {MODEL_ALLOWLIST})")
    parser.add_argument("--arms", default=",".join(LIVE_ARMS), help="comma-separated arms (default A,B,C,D,E,F)")
    parser.add_argument(
        "--skip-arms",
        default="",
        help="comma-separated arms to skip for this invocation (report still includes all selected arms)",
    )
    parser.add_argument("--resume", nargs="?", const="latest", default=None, metavar="RUN_DIR",
                        help="resume an existing live-* run directory (or 'latest' when omitted)")
    parser.add_argument("--json", action="store_true", help="print full plan/report JSON")
    parser.add_argument("--task-ids", default=None, help="explicit comma-separated frozen task ids (for smoke runs)")
    parser.add_argument("--max-paid-calls", type=int, default=600, help="paid call attempt limit (default 600)")
    parser.add_argument(
        "--projection-mode",
        choices=["conservative", "observed"],
        default="conservative",
        help=(
            "pre-run remaining-spend projection: conservative prompt-token worst case (default) "
            "or observed per-task cost from prior live-* ledgers plus 25%% headroom; "
            "the per-call worst-case guard and hard total cap remain enforced"
        ),
    )
    parser.add_argument("--max-output-tokens", type=int, default=400, help="per-call output token cap")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--timeout-seconds", type=float, default=90.0)
    parser.add_argument("--max-retries", type=int, default=1)
    parser.add_argument("--provider-allowlist", default=",".join(PROVIDER_ALLOWLIST))
    parser.add_argument("--local-model", default=LOCAL_MODEL)
    parser.add_argument("--local-base-url", default=None)
    parser.add_argument("--local-timeout-seconds", type=float, default=180.0)
    parser.add_argument("--local-max-output-tokens", type=int, default=400)
    parser.add_argument("--local-num-ctx", type=int, default=8192)
    parser.add_argument("--local-num-thread", type=int, default=None,
                        help="optional Ollama num_thread (CPU-only hosts; default: server default)")
    parser.add_argument("--local-num-batch", type=int, default=None,
                        help="optional Ollama num_batch (CPU-only hosts; default: server default)")
    parser.add_argument("--response-schema-mode", choices=["contract", "strict"], default="strict")
    parser.add_argument("--local-schema-mode", choices=["contract", "strict"], default="strict")
    parser.add_argument("--run-kind", choices=["full", "smoke", "custom"], default="full")
    parser.add_argument("--no-evidence", action="store_true", help="do not update evidence/v1.0.0-rc.3/benchmark-live")
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="on resume, retry records whose final status was failed (old attempts are kept in retried_arm_*.jsonl)",
    )
    parser.add_argument(
        "--retry-failed-arms",
        default=None,
        help="comma-separated arms to retry when --retry-failed is set (default: all selected arms)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = reload_settings()
    arms = tuple(_csv(args.arms))
    model_allowlist = tuple(MODEL_ALLOWLIST)
    provider_allowlist = tuple(_csv(args.provider_allowlist))
    task_ids = _csv(args.task_ids) if args.task_ids else None
    tasks_per_arm = args.tasks_per_arm
    if task_ids:
        tasks_per_arm = len(task_ids)
    options = RunOptions(
        model=args.model,
        arms=arms,
        skip_arms=tuple(_csv(args.skip_arms)) if args.skip_arms else (),
        tasks_per_arm=tasks_per_arm,
        task_ids=task_ids,
        max_cost_usd=args.max_cost_usd,
        max_paid_calls=args.max_paid_calls,
        projection_mode=args.projection_mode,
        max_output_tokens=args.max_output_tokens,
        temperature=args.temperature,
        timeout_seconds=args.timeout_seconds,
        max_retries=args.max_retries,
        provider_allowlist=provider_allowlist,
        model_allowlist=model_allowlist,
        local_model=args.local_model,
        local_base_url=args.local_base_url or LOCAL_BASE_URL,
        local_timeout_seconds=args.local_timeout_seconds,
        local_max_output_tokens=args.local_max_output_tokens,
        local_num_ctx=args.local_num_ctx,
        local_num_thread=args.local_num_thread,
        local_num_batch=args.local_num_batch,
        response_schema_mode=args.response_schema_mode,
        local_schema_mode=args.local_schema_mode,
        run_kind=args.run_kind,
        evidence=not args.no_evidence,
        retry_failed=args.retry_failed,
        retry_failed_arms=tuple(_csv(args.retry_failed_arms)) if args.retry_failed_arms else None,
        seed=args.seed,
    )
    try:
        if args.plan:
            plan = build_live_plan(settings, options)
            print(json.dumps(plan if args.json else _plan_summary(plan), indent=2))
            return 0 if not plan["blocked_reasons"] else 2
        resume = _resolve_resume(settings, args.resume) if args.resume else None
        counts: dict[str, int] = defaultdict(int)

        def progress(kind: str, arm: str, task_id: str, record: dict[str, Any]) -> None:
            counts[arm] += 1
            if counts[arm] == 1 or counts[arm] % 10 == 0:
                utility = record.get("scores", {}).get("utility")
                print(
                    f"[live] arm={arm} n={counts[arm]} task={task_id} status={record.get('status')} "
                    f"utility={utility}",
                    file=sys.stderr,
                )

        report = run_live_benchmark(
            settings,
            options,
            resume=resume,
            progress=progress,
        )
        print(json.dumps(report if args.json else _report_summary(report), indent=2))
        return 0
    except Exception as exc:  # noqa: BLE001 - concise operator-facing failure
        print(f"live benchmark failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
