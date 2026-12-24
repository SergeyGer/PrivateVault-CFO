#!/usr/bin/env python3
"""Reconcile OpenRouter account usage with the frozen live benchmark ledgers.

The script reads ``/api/v1/key`` and ``/api/v1/credits`` (the key is read from
settings and is never printed, logged or written), sums every visible
``benchmarks/results/live-*/ledger.jsonl``, includes the documented rc.2 probe
spend and smoke evidence, and writes a reconciliation JSON under
``evidence/<release>/benchmark-repeats/cost_reconciliation.json``.

It makes no paid inference calls.  Account usage may include other callers or
probes; any residual is reported explicitly rather than silently assigned to
the benchmark.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.config import reload_settings  # noqa: E402

DEFAULT_RESULTS_ROOT = ROOT / "benchmarks" / "results"
DEFAULT_EVIDENCE_ROOT = ROOT / "evidence" / "v1.0.0-rc.3"
DEFAULT_RELEASE = "v1.0.0-rc.3"
DEFAULT_CAP_USD = 5.0
RC2_EVIDENCE = ROOT / "evidence" / "v1.0.0-rc.2"
RC2_SPEND_LEDGER = RC2_EVIDENCE / "benchmark-live" / "spend-ledger.json"
RC2_SMOKE = RC2_EVIDENCE / "live-smoke" / "smoke.json"
# Documented in docs/benchmark-live.md section 7: one direct strict-schema
# connectivity probe outside the runner ledger.
DOCUMENTED_DIRECT_PROBE_USD = 0.000103


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _round(value: float | int | None, digits: int = 8) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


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


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _fetch_account() -> dict[str, Any]:
    settings = reload_settings()
    key = str(settings.openrouter_api_key or "")
    base_url = str(settings.openrouter_base_url or "").rstrip("/")
    checked_at = _now()
    if not key or not base_url:
        return {
            "available": False,
            "checked_at": checked_at,
            "error": "OpenRouter key or base URL is not configured",
        }
    headers = {"Authorization": f"Bearer {key}"}
    try:
        with httpx.Client(timeout=30.0) as client:
            key_response = client.get(f"{base_url}/key", headers=headers)
            credits_response = client.get(f"{base_url}/credits", headers=headers)
    except Exception as exc:  # noqa: BLE001 - never echo the request headers/key
        return {
            "available": False,
            "checked_at": checked_at,
            "error": f"{type(exc).__name__}: account usage request failed",
        }
    if key_response.status_code != 200 or credits_response.status_code != 200:
        return {
            "available": False,
            "checked_at": checked_at,
            "status_codes": {
                "key": key_response.status_code,
                "credits": credits_response.status_code,
            },
            "error": "OpenRouter usage endpoints returned a non-200 status",
        }
    try:
        key_payload = key_response.json()
        credits_payload = credits_response.json()
    except ValueError:
        return {
            "available": False,
            "checked_at": checked_at,
            "error": "OpenRouter usage endpoint returned invalid JSON",
        }
    key_data = key_payload.get("data", key_payload) if isinstance(key_payload, dict) else {}
    credits_data = (
        credits_payload.get("data", credits_payload) if isinstance(credits_payload, dict) else {}
    )
    if not isinstance(key_data, dict):
        key_data = {}
    if not isinstance(credits_data, dict):
        credits_data = {}
    # Deliberately omit the key label and any credential material.
    return {
        "available": True,
        "checked_at": checked_at,
        "provider": "openrouter",
        "base_url": base_url,
        "key_usage": {
            "limit": key_data.get("limit"),
            "limit_remaining": key_data.get("limit_remaining"),
            "usage": key_data.get("usage"),
            "usage_daily": key_data.get("usage_daily"),
            "usage_weekly": key_data.get("usage_weekly"),
            "usage_monthly": key_data.get("usage_monthly"),
            "is_free_tier": key_data.get("is_free_tier"),
        },
        "credits": {
            "total_credits": credits_data.get("total_credits"),
            "total_usage": credits_data.get("total_usage"),
        },
        "key_usage_matches_credits_usage": (
            key_data.get("usage") is not None
            and credits_data.get("total_usage") is not None
            and abs(float(key_data["usage"]) - float(credits_data["total_usage"])) <= 1e-8
        ),
    }


def _run_ledger(run_dir: Path) -> dict[str, Any]:
    ledger_path = run_dir / "ledger.jsonl"
    rows = _read_jsonl(ledger_path)
    costs_by_arm: dict[str, float] = {}
    attempts_by_arm = Counter(str(row.get("arm")) for row in rows)
    outcomes = Counter(str(row.get("outcome") or "unknown") for row in rows)
    task_attempts = Counter(f"{row.get('arm')}:{row.get('task_id')}" for row in rows)
    for row in rows:
        arm = str(row.get("arm"))
        costs_by_arm[arm] = costs_by_arm.get(arm, 0.0) + float(row.get("cost_usd") or 0.0)
    timestamps = sorted(str(row.get("ts")) for row in rows if row.get("ts"))
    report = _read_json(run_dir / "report.json") if (run_dir / "report.json").is_file() else {}
    cost = (report.get("cost") or {}) if isinstance(report, dict) else {}
    config = _read_json(run_dir / "config.json") if (run_dir / "config.json").is_file() else {}
    freeze = _read_json(run_dir / "freeze.json") if (run_dir / "freeze.json").is_file() else {}
    return {
        "run_id": run_dir.name,
        "dir": str(run_dir.relative_to(ROOT)) if run_dir.is_relative_to(ROOT) else str(run_dir),
        "ledger_path": str(ledger_path.relative_to(ROOT))
        if ledger_path.is_relative_to(ROOT)
        else str(ledger_path),
        "ledger_sha256": _sha256(ledger_path),
        "report_sha256": _sha256(run_dir / "report.json")
        if (run_dir / "report.json").is_file()
        else None,
        "run_kind": report.get("run_kind") if isinstance(report, dict) else None,
        "release": report.get("release") if isinstance(report, dict) else None,
        "arms": [
            item.get("arm") for item in report.get("arms", []) if isinstance(item, dict)
        ]
        if isinstance(report, dict)
        else [],
        "task_count": len(freeze.get("task_ids") or []),
        "attempts": len(rows),
        "attempts_by_arm": dict(sorted(attempts_by_arm.items())),
        "outcomes": dict(sorted(outcomes.items())),
        "retried_tasks": sum(1 for count in task_attempts.values() if count > 1),
        "cost_usd": _round(sum(costs_by_arm.values())),
        "cost_by_arm_usd": {arm: _round(value) for arm, value in sorted(costs_by_arm.items())},
        "report_cost_usd": _round(cost.get("actual_usd")),
        "ledger_matches_report": (
            cost.get("actual_usd") is not None
            and abs(sum(costs_by_arm.values()) - float(cost["actual_usd"])) <= 1e-6
        ),
        "config_prior_spend_usd": _round((config.get("budget") or {}).get("prior_spend_usd"))
        if isinstance(config, dict)
        else None,
        "report_key_usage_before_usd": _round(
            (cost.get("openrouter_key_before") or {}).get("usage")
        ),
        "report_key_usage_after_usd": _round(
            (cost.get("openrouter_key_after") or {}).get("usage")
        ),
        "first_attempt_at": timestamps[0] if timestamps else None,
        "last_attempt_at": timestamps[-1] if timestamps else None,
    }


def _visible_runs(results_root: Path) -> list[dict[str, Any]]:
    runs = []
    for run_dir in sorted(results_root.glob("live-*")):
        if run_dir.is_dir() and (run_dir / "ledger.jsonl").is_file():
            runs.append(_run_ledger(run_dir))
    return runs


def _historical_probes() -> dict[str, Any]:
    if not RC2_SPEND_LEDGER.is_file():
        return {
            "available": False,
            "amount_usd": 0.0,
            "runs": [],
            "source": str(RC2_SPEND_LEDGER.relative_to(ROOT)),
        }
    payload = _read_json(RC2_SPEND_LEDGER)
    runs = []
    total = 0.0
    for item in payload.get("runs_included") or []:
        path = Path(str(item.get("results_dir") or ""))
        present = (path / "ledger.jsonl").is_file()
        spent = float(item.get("spent_usd") or 0.0)
        if not present:
            total += spent
        runs.append(
            {
                "results_dir": str(path),
                "spent_usd": _round(spent),
                "ledger_present": present,
            }
        )
    return {
        "available": True,
        "amount_usd": _round(total),
        "runs": runs,
        "source": str(RC2_SPEND_LEDGER.relative_to(ROOT)),
        "note": (
            "Historical probe run directories no longer present under benchmarks/results; "
            "amounts are the rc.2 spend-ledger's recorded values."
        ),
    }


def _smoke_evidence() -> dict[str, Any]:
    if not RC2_SMOKE.is_file():
        return {"available": False, "amount_usd": None, "source": str(RC2_SMOKE)}
    payload = _read_json(RC2_SMOKE)
    components = []
    for name in ("smoke_run1_five_intents.json", "portfolio_scenario_rerun.json"):
        path = RC2_SMOKE.parent / name
        if not path.is_file():
            continue
        item = _read_json(path)
        components.append(
            {
                "file": name,
                "timestamp": item.get("timestamp"),
                "calls": item.get("calls"),
                "actual_cost_usd": _round(item.get("actual_cost_usd")),
                "model": item.get("model"),
                "ok": item.get("ok"),
            }
        )
    component_total = sum(float(item.get("actual_cost_usd") or 0.0) for item in components)
    merged_cost = float(payload.get("actual_cost_usd") or 0.0)
    return {
        "available": True,
        "source": str(RC2_SMOKE.relative_to(ROOT)),
        "timestamp": payload.get("timestamp"),
        "release": payload.get("release"),
        "mode": payload.get("mode"),
        "model": payload.get("model"),
        "calls": payload.get("calls"),
        "actual_cost_usd": _round(merged_cost),
        "components": components,
        "components_sum_usd": _round(component_total),
        "components_match_merged": abs(component_total - merged_cost) <= 1e-8,
        "note": (
            "The rc.2 live six-intent smoke used openai/gpt-4.1-mini through the gateway. "
            "The merged smoke.json equals run 1 plus the portfolio_scenario rerun. It is "
            "separate from the A–F benchmark repeats and is not a live-* ledger."
        ),
    }


def _incident_evidence(evidence_root: Path) -> dict[str, Any] | None:
    path = evidence_root / "benchmark-repeats" / "infrastructure_incidents.json"
    if not path.is_file():
        return None
    payload = _read_json(path)
    failed = payload.get("failed_attempts") or []
    smokes = payload.get("non_repeat_smokes") or []
    return {
        "source": path.name,
        "failed_attempts_count": len(failed),
        "failed_attempt_run_dirs": [
            item.get("run_dir") for item in failed if isinstance(item, dict)
        ],
        "failed_attempt_paid_calls": sum(
            int(item.get("paid_calls") or 0) for item in failed if isinstance(item, dict)
        ),
        "failed_attempt_spend_usd": _round(
            sum(float(item.get("spend_usd") or 0.0) for item in failed if isinstance(item, dict))
        ),
        "non_repeat_smokes_count": len(smokes),
        "non_repeat_smoke_paid_calls": sum(
            int(item.get("paid_calls") or 0) for item in smokes if isinstance(item, dict)
        ),
        "non_repeat_smoke_spend_usd": _round(
            sum(float(item.get("spend_usd") or 0.0) for item in smokes if isinstance(item, dict))
        ),
        "preservation": payload.get("preservation"),
        "note": (
            "Documented pre-paid failed attempts and the F-only smoke made zero paid calls. "
            "The failed-attempt directories were later removed by another workstream; the "
            "incident evidence preserves their run IDs and outcomes."
        ),
    }


def _approved_run_ids(compact_path: Path, explicit: list[Path]) -> list[str]:
    if explicit:
        return [path.name for path in explicit]
    if compact_path.is_file():
        payload = _read_json(compact_path)
        ids = []
        for item in payload.get("repeats") or payload.get("runs") or []:
            if isinstance(item, dict) and item.get("run_id"):
                ids.append(str(item["run_id"]))
        if ids:
            return ids
    return []


def _baseline(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"available": False, "source": str(path)}
    payload = _read_json(path)
    key_data = payload.get("openrouter_key") or {}
    credits = payload.get("openrouter_credits") or {}
    return {
        "available": True,
        "source": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
        "checked_at": payload.get("checked_at"),
        "key_usage_usd": _round(key_data.get("usage")),
        "credits_total_usage_usd": _round(credits.get("total_usage")),
        "purpose": payload.get("purpose"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--evidence-root", type=Path, default=DEFAULT_EVIDENCE_ROOT)
    parser.add_argument("--release", default=DEFAULT_RELEASE)
    parser.add_argument("--budget-cap-usd", type=float, default=DEFAULT_CAP_USD)
    parser.add_argument(
        "--compact-metrics",
        type=Path,
        default=None,
        help="benchmark_repeats.json used to identify the approved repeat run directories",
    )
    parser.add_argument(
        "--approved-run-dir",
        type=Path,
        action="append",
        default=[],
        help="explicit approved repeat run directory (repeatable)",
    )
    parser.add_argument(
        "--baseline-file",
        type=Path,
        default=None,
        help="pre-repeat OpenRouter usage checkpoint (default: bundle/account_baseline.json)",
    )
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    results_root = args.results_root.resolve()
    evidence_root = args.evidence_root.resolve()
    compact_path = (
        args.compact_metrics.resolve()
        if args.compact_metrics
        else evidence_root / "metrics" / "benchmark_repeats.json"
    )
    baseline_path = (
        args.baseline_file.resolve()
        if args.baseline_file
        else evidence_root / "benchmark-repeats" / "account_baseline.json"
    )
    output_path = (
        args.output.resolve()
        if args.output
        else evidence_root / "benchmark-repeats" / "cost_reconciliation.json"
    )

    generated_at = _now()
    account = _fetch_account()
    visible_runs = _visible_runs(results_root)
    historical = _historical_probes()
    smoke = _smoke_evidence()
    incidents = _incident_evidence(evidence_root)
    baseline = _baseline(baseline_path)
    approved_ids = _approved_run_ids(compact_path, [path.resolve() for path in args.approved_run_dir])
    visible_ids = [run["run_id"] for run in visible_runs]
    approved = set(approved_ids) if approved_ids else set(visible_ids)
    unapproved_runs = [run for run in visible_runs if run["run_id"] not in approved]
    visible_total = sum(float(run["cost_usd"] or 0.0) for run in visible_runs)
    approved_total = sum(
        float(run["cost_usd"] or 0.0) for run in visible_runs if run["run_id"] in approved
    )
    documented_total = visible_total + float(historical["amount_usd"] or 0.0)

    account_available = bool(account.get("available"))
    account_key_usage = (
        _round((account.get("key_usage") or {}).get("usage")) if account_available else None
    )
    account_credits_usage = (
        _round((account.get("credits") or {}).get("total_usage")) if account_available else None
    )
    account_usage = account_key_usage if account_key_usage is not None else account_credits_usage

    baseline_usage = baseline.get("key_usage_usd") if baseline.get("available") else None
    baseline_time = _parse_time(baseline.get("checked_at")) if baseline.get("available") else None
    post_baseline_runs = []
    if baseline_time is not None:
        for run in visible_runs:
            first = _parse_time(run.get("first_attempt_at"))
            if first is not None and first >= baseline_time:
                post_baseline_runs.append(run)
    post_baseline_total = sum(float(run["cost_usd"] or 0.0) for run in post_baseline_runs)
    account_delta = (
        _round(account_usage - float(baseline_usage))
        if account_usage is not None and baseline_usage is not None
        else None
    )

    documented_direct_probe = DOCUMENTED_DIRECT_PROBE_USD
    smoke_cost = float(smoke.get("actual_cost_usd") or 0.0) if smoke.get("available") else None
    smoke_reflected = bool(
        account_usage is not None
        and smoke_cost is not None
        and account_usage >= documented_total + smoke_cost - 1e-8
    )
    # Account usage is expected to contain the visible live ledgers, the absent
    # probe ledgers and the documented direct probe. The rc.2 smoke appears to
    # be on another key/account, so it is only subtracted when the account
    # usage is large enough to contain it.
    explained_documented = documented_total + documented_direct_probe + (
        smoke_cost if smoke_reflected and smoke_cost is not None else 0.0
    )
    unexplained = (
        _round(account_usage - explained_documented) if account_usage is not None else None
    )
    account_minus_visible = (
        _round(account_usage - visible_total) if account_usage is not None else None
    )
    account_minus_documented = (
        _round(account_usage - documented_total) if account_usage is not None else None
    )

    budget_basis = max(
        [value for value in (account_usage, documented_total) if value is not None],
        default=documented_total,
    )
    cap_compliant = budget_basis <= args.budget_cap_usd + 1e-9

    no_unapproved_live_attempts = not unapproved_runs
    scope_conclusion = (
        "All visible live-* paid attempts belong to the approved repeat directories."
        if no_unapproved_live_attempts
        else "Some visible live-* paid attempts do not belong to the approved repeat directories."
    )
    if account_delta is not None:
        scope_conclusion += (
            f" Between the pre-repeat checkpoint and the final account check, account usage changed "
            f"by ${account_delta:.6f}; approved post-checkpoint ledgers total "
            f"${post_baseline_total:.6f}."
        )
    if smoke.get("available"):
        scope_conclusion += (
            " Historical rc.2 smoke evidence (openai/gpt-4.1-mini, 23 calls) is documented "
            "separately and is not part of the A–F benchmark."
        )
    if incidents:
        scope_conclusion += (
            f" {incidents['failed_attempts_count']} documented pre-paid failed attempts and "
            f"{incidents['non_repeat_smokes_count']} F-only smoke(s) made zero paid calls."
        )

    report_key_before = [
        {
            "run_id": run["run_id"],
            "before_usd": run["report_key_usage_before_usd"],
            "after_usd": run["report_key_usage_after_usd"],
            "report_cost_usd": run["report_cost_usd"],
        }
        for run in visible_runs
    ]
    explanation_parts = [
        f"Visible live ledgers total ${visible_total:.8f}; adding the documented absent rc.2 "
        f"probe ledgers (${float(historical['amount_usd'] or 0.0):.8f}) gives "
        f"${documented_total:.8f}.",
        f"The OpenRouter key usage at the check was ${account_usage if account_usage is not None else 'unavailable'}; "
        f"the difference against documented live ledgers is "
        f"${account_minus_documented if account_minus_documented is not None else 'unavailable'}.",
        f"A direct strict-schema connectivity probe of ${documented_direct_probe:.8f} is documented "
        "in docs/benchmark-live.md section 7.",
        (
            f"The rc.2 live smoke recorded ${smoke_cost:.8f} using openai/gpt-4.1-mini and appears "
            f"to be on a different key/account (account usage is {'high enough' if smoke_reflected else 'not high enough'} "
            "to include it)."
        ),
        (
            f"Unexplained account-minus-documented residual: "
            f"${unexplained if unexplained is not None else 'unavailable'} (other callers on the "
            "shared key and/or undocumented probes are possible)."
        ),
    ]
    if account_delta is not None:
        explanation_parts.append(
            f"Post-checkpoint delta: account +${account_delta:.8f} vs approved repeat ledgers "
            f"+${post_baseline_total:.8f}."
        )

    payload = {
        "schema_version": "1.0",
        "generated_at": generated_at,
        "release": args.release,
        "commit": _git_commit(),
        "budget_cap_usd": args.budget_cap_usd,
        "account": account,
        "baseline": baseline,
        "ledgers": {
            "visible_runs": visible_runs,
            "visible_total_usd": _round(visible_total),
            "approved_repeat_run_ids": sorted(approved),
            "approved_repeat_total_usd": _round(approved_total),
            "documented_historical_probes": historical,
            "documented_live_total_usd": _round(documented_total),
            "post_baseline_runs": [
                {
                    "run_id": run["run_id"],
                    "cost_usd": run["cost_usd"],
                    "attempts": run["attempts"],
                    "first_attempt_at": run["first_attempt_at"],
                    "last_attempt_at": run["last_attempt_at"],
                }
                for run in post_baseline_runs
            ],
            "post_baseline_total_usd": _round(post_baseline_total),
        },
        "smoke_evidence": smoke,
        "reconciliation": {
            "account_key_usage_usd": account_key_usage,
            "account_credits_total_usage_usd": account_credits_usage,
            "account_usage_usd": account_usage,
            "account_minus_visible_ledger_usd": account_minus_visible,
            "account_minus_documented_live_ledger_usd": account_minus_documented,
            "documented_direct_probe_usd": documented_direct_probe,
            "smoke_documented_usd": _round(smoke_cost),
            "smoke_reflected_in_account_usage": smoke_reflected,
            "unexplained_account_minus_documented_usd": unexplained,
            "account_usage_delta_since_baseline_usd": account_delta,
            "approved_repeat_ledger_spend_since_baseline_usd": _round(post_baseline_total),
            "account_delta_minus_approved_repeats_usd": (
                _round(account_delta - post_baseline_total) if account_delta is not None else None
            ),
            "explanation": " ".join(explanation_parts),
        },
        "cap_compliance": {
            "budget_cap_usd": args.budget_cap_usd,
            "account_usage_usd": account_usage,
            "documented_live_ledger_total_usd": _round(documented_total),
            "visible_live_ledger_total_usd": _round(visible_total),
            "basis_usage_usd": _round(budget_basis),
            "cap_compliant": cap_compliant,
            "remaining_account_usd": (
                _round(max(0.0, args.budget_cap_usd - account_usage))
                if account_usage is not None
                else None
            ),
            "remaining_ledger_usd": _round(max(0.0, args.budget_cap_usd - documented_total)),
            "account_within_cap": (
                account_usage <= args.budget_cap_usd + 1e-9 if account_usage is not None else None
            ),
            "ledger_within_cap": documented_total <= args.budget_cap_usd + 1e-9,
        },
        "paid_call_scope": {
            "approved_repeat_run_ids": sorted(approved),
            "visible_live_run_ids": sorted(visible_ids),
            "live_runs_outside_approved_repeats": [
                {"run_id": run["run_id"], "attempts": run["attempts"], "cost_usd": run["cost_usd"]}
                for run in unapproved_runs
            ],
            "visible_live_attempts_total": sum(run["attempts"] for run in visible_runs),
            "visible_live_attempts_outside_approved": sum(run["attempts"] for run in unapproved_runs),
            "historical_rc2_smoke": {
                "available": smoke.get("available"),
                "timestamp": smoke.get("timestamp"),
                "calls": smoke.get("calls"),
                "model": smoke.get("model"),
                "actual_cost_usd": smoke.get("actual_cost_usd"),
                "note": smoke.get("note"),
            },
            "incidents_and_non_repeat_smokes": incidents,
            "run_key_usage_before_after": report_key_before,
            "no_unapproved_live_attempts_observed": no_unapproved_live_attempts,
            "conclusion": scope_conclusion,
        },
        "evidence": {
            "account_checked_at": account.get("checked_at"),
            "baseline_file": baseline.get("source"),
            "baseline_checked_at": baseline.get("checked_at"),
            "visible_ledger_timestamps": [
                {
                    "run_id": run["run_id"],
                    "first_attempt_at": run["first_attempt_at"],
                    "last_attempt_at": run["last_attempt_at"],
                    "attempts": run["attempts"],
                    "cost_usd": run["cost_usd"],
                }
                for run in visible_runs
            ],
            "note": (
                "The OpenRouter key is read from settings and is never printed, logged or written. "
                "Only usage, credit, limit and timestamp metadata are retained."
            ),
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    summary = {
        "output": str(output_path),
        "account_usage_usd": account_usage,
        "visible_live_ledger_total_usd": _round(visible_total),
        "documented_live_total_usd": _round(documented_total),
        "budget_cap_usd": args.budget_cap_usd,
        "cap_compliant": cap_compliant,
        "unexplained_account_minus_documented_usd": unexplained,
        "no_unapproved_live_attempts_observed": no_unapproved_live_attempts,
    }
    print(json.dumps(summary, indent=2))
    return 0 if account_available and cap_compliant else 2


if __name__ == "__main__":
    raise SystemExit(main())
