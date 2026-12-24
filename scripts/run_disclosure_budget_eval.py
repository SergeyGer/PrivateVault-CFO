#!/usr/bin/env python3
"""PV-1203 disclosure-budget concurrency and restart evidence (AC-10).

Runs the real production compiler + ``GatewayService`` + gateway SQLAlchemy
store against isolated temporary SQLite databases.  No network provider is
called (the mock provider is used), no ``.env`` file is read and no secrets are
printed.

Modes: ``concurrency``, ``restart``, ``all``.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from run_reidentification_eval import (  # noqa: E402
    FixedClock,
    _git_info,
    _goal,
    _settings,
    _snapshot,
    _utcnow_iso,
    _write_json,
)

from pvcfo.gateway import store as gateway_store  # noqa: E402
from pvcfo.gateway.clock import iso_utc, to_naive_utc  # noqa: E402
from pvcfo.gateway.service import GatewayService  # noqa: E402
from pvcfo.privacy.compiler import compile_outbound  # noqa: E402
from pvcfo.privacy.consent import issue_consent_token  # noqa: E402
from pvcfo.privacy.policy import load_policy  # noqa: E402

RISK_DIR = ROOT / "evidence" / "v1.0.0-rc.3" / "risk"
PURPOSE = "financial_advisory"
WORKSPACE = "budget-eval"
DISTINCT_LIMIT = 5
WINDOW_HOURS = 24
REQUEST_LIMIT = 30


def _budget_entries(settings: Any, workspace: str, count: int) -> list[dict[str, Any]]:
    factors = [0.8, 2.0, 4.5, 9.0, 18.0]
    entries: list[dict[str, Any]] = []
    for index in range(count):
        income = 450_000 + index * 2_000
        expenses = 280_000 + index * 1_000
        liquid = int(expenses * factors[index % len(factors)])
        target = 1_000_000 + index * 20_000
        snapshot = _snapshot(
            f"{workspace}-profile-{index}",
            income=income,
            expenses=expenses,
            liquid=liquid,
            holdings_equity=600_000,
            holdings_bonds=400_000,
            risk_profile=("conservative", "balanced", "growth")[index % 3],
            goal=_goal(f"goal-budget-{index}", target, int(target * 0.68)),
            recurring_monthly=int(expenses * 0.4),
        )
        compiled = compile_outbound(
            snapshot,
            "goal_feasibility",
            mode="strict_hybrid",
            params={"horizon_months": 6 if index % 2 == 0 else 12},
            settings=settings,
        )
        if compiled.local_only_required or not compiled.features:
            raise RuntimeError(f"Budget fixture {index} unexpectedly local-only: {compiled.reasons}")
        entries.append(
            {
                "index": index,
                "snapshot": snapshot,
                "compiled": compiled,
            }
        )
    digests = {entry["compiled"].feature_digest for entry in entries}
    if len(digests) != count:
        raise RuntimeError("Budget DTOs are not all distinct")
    return entries


def _prepare_request(
    service: GatewayService,
    settings: Any,
    clock: FixedClock,
    entry: dict[str, Any],
    *,
    run_id: str,
) -> dict[str, Any]:
    compiled = entry["compiled"]
    snapshot = entry["snapshot"]
    now = to_naive_utc(clock.now())
    bundle = load_policy("strict_hybrid", settings)
    jti = f"jti-{run_id}-{uuid.uuid4().hex[:8]}"
    claims = {
        "jti": jti,
        "workspace_id": WORKSPACE,
        "policy_id": bundle.policy_id,
        "policy_version": bundle.policy_version,
        "policy_digest": bundle.digest,
        "mode": bundle.mode,
        "purpose": bundle.purpose,
        "destination_id": "mock",
        "intent": "goal_feasibility",
        "dto_digest": compiled.feature_digest,
        "snapshot_digest": snapshot.digest,
    }
    service.register_consent(
        {
            **claims,
            "expires_at": iso_utc(now + timedelta(seconds=600)),
            "scope": {"fields": compiled.feature_fields},
        },
        now=now,
    )
    token = issue_consent_token(claims, settings, now=now)
    envelope = {
        "run_id": run_id,
        "workspace_id": WORKSPACE,
        "profile_key": WORKSPACE,
        "purpose": bundle.purpose,
        "policy_id": bundle.policy_id,
        "policy_version": bundle.policy_version,
        "policy_digest": bundle.digest,
        "consent_token": token,
        "destination_id": "mock",
        "dto": compiled.features,
        "dto_digest": compiled.feature_digest,
        "snapshot_digest": snapshot.digest,
        "requested_at": iso_utc(now),
    }
    if compiled.risk_context is not None:
        envelope["risk_context"] = compiled.risk_context
    return envelope


def _summary(settings: Any, clock: FixedClock) -> dict[str, Any]:
    snapshot = gateway_store.disclosure_snapshot(
        settings,
        workspace_id=WORKSPACE,
        purpose=PURPOSE,
        now=to_naive_utc(clock.now()),
        max_distinct=DISTINCT_LIMIT,
        window_hours=WINDOW_HOURS,
    )
    return {
        "distinct_used": snapshot["distinct_used"],
        "limit": snapshot["limit"],
        "window_hours": snapshot["window_hours"],
        "request_count": snapshot["request_count"],
    }


def _concurrency() -> dict[str, Any]:
    clock = FixedClock(datetime(2026, 12, 24, 14, 0, 0))
    with tempfile.TemporaryDirectory(prefix="pvcfo-budget-concurrency-") as scratch:
        settings = _settings(Path(scratch))
        gateway_store.reset_gateway_engines()
        service = GatewayService(settings, clock=clock)
        entries = _budget_entries(settings, WORKSPACE, 10)
        envelopes = [
            _prepare_request(service, settings, clock, entry, run_id=f"budget-concurrent-{index}")
            for index, entry in enumerate(entries)
        ]

        def execute(envelope: dict[str, Any]) -> dict[str, Any]:
            response = service.execute(envelope)
            return {
                "run_id": envelope["run_id"],
                "state": response.get("state"),
                "reasons": list(response.get("reasons") or []),
                "provider_attempts": int(response.get("provider_attempts") or 0),
                "disclosure": dict(response.get("disclosure") or {}),
            }

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(execute, envelopes))
        budget = _summary(settings, clock)
        audit = service.verify_audit()
        allowed = [item for item in results if item["state"] == "RESPONSE_VALIDATED"]
        denied = [item for item in results if item["state"] == "DENIED"]
        overspend = max(0, int(budget["distinct_used"]) - DISTINCT_LIMIT) + max(
            0, len(allowed) - DISTINCT_LIMIT
        )
        payload = {
            "generated_at": _utcnow_iso(),
            "method": (
                "10 distinct compiled DTOs were pre-registered with valid consents and submitted "
                "concurrently by 10 threads to the real GatewayService. The gateway store uses "
                "one atomic reserve_disclosure transaction per request (row lock + unique "
                "constraint + in-process write lock) and only successful reservations consume "
                "budget."
            ),
            "concurrent_requests": len(results),
            "concurrent_allowed": len(allowed),
            "concurrent_denied": len(denied),
            "distinct_limit": DISTINCT_LIMIT,
            "window_hours": WINDOW_HOURS,
            "overspend": overspend,
            "budget_after": budget,
            "denied_reasons": sorted({reason for item in denied for reason in item["reasons"]}),
            "denied_provider_attempts": sum(item["provider_attempts"] for item in denied),
            "allowed_disclosure_distinct_used": [
                item["disclosure"].get("distinct_used") for item in sorted(allowed, key=lambda x: x["disclosure"].get("distinct_used") or 0)
            ],
            "audit_chain_valid": bool(audit.get("valid")),
            "results": results,
            "git": _git_info(),
        }
        gateway_store.reset_gateway_engines()
    _write_json(RISK_DIR / "budget_concurrency.json", payload)
    return payload


def _restart() -> dict[str, Any]:
    clock = FixedClock(datetime(2026, 12, 24, 15, 0, 0))
    with tempfile.TemporaryDirectory(prefix="pvcfo-budget-restart-") as scratch:
        settings = _settings(Path(scratch))
        gateway_store.reset_gateway_engines()
        first_service = GatewayService(settings, clock=clock)
        entries = _budget_entries(settings, WORKSPACE, 6)
        before_results: list[dict[str, Any]] = []
        record_ids: list[str | None] = []
        for index in range(5):
            envelope = _prepare_request(
                first_service, settings, clock, entries[index], run_id=f"budget-restart-before-{index}"
            )
            response = first_service.execute(envelope)
            before_results.append(
                {
                    "run_id": envelope["run_id"],
                    "state": response.get("state"),
                    "reasons": list(response.get("reasons") or []),
                    "disclosure": dict(response.get("disclosure") or {}),
                }
            )
            record_ids.append((response.get("disclosure") or {}).get("record_id"))
        before_budget = _summary(settings, clock)
        first_audit = first_service.verify_audit()

        # Simulate a restart: dispose cached SQLAlchemy engines and construct a
        # fresh service/app object over the same persisted SQLite database.
        gateway_store.reset_gateway_engines()
        second_service = GatewayService(settings, clock=clock)
        after_restart_budget = _summary(settings, clock)
        repeat_envelope = _prepare_request(
            second_service,
            settings,
            clock,
            entries[0],
            run_id="budget-restart-repeat-identical",
        )
        repeat = second_service.execute(repeat_envelope)
        new_envelope = _prepare_request(
            second_service,
            settings,
            clock,
            entries[5],
            run_id="budget-restart-new-distinct",
        )
        new_distinct = second_service.execute(new_envelope)
        final_budget = _summary(settings, clock)
        second_audit = second_service.verify_audit()
        payload = {
            "generated_at": _utcnow_iso(),
            "method": (
                "Five distinct compiled DTOs were approved, then the cached SQLAlchemy engine "
                "was disposed and a brand-new GatewayService instance was constructed over the "
                "same persisted SQLite gateway database. The original disclosure record was "
                "reused by an identical DTO after restart while a sixth distinct DTO was still "
                "denied by the surviving distinct limit."
            ),
            "restart_count": 1,
            "new_service_instance": True,
            "same_database_persisted": True,
            "distinct_limit": DISTINCT_LIMIT,
            "window_hours": WINDOW_HOURS,
            "before_restart": {
                "results": before_results,
                "budget": before_budget,
                "audit_chain_valid": bool(first_audit.get("valid")),
            },
            "after_restart_before_new_requests": after_restart_budget,
            "repeated_identical_after_restart": {
                "state": repeat.get("state"),
                "reasons": list(repeat.get("reasons") or []),
                "allowed": repeat.get("state") != "DENIED",
                "reused": bool((repeat.get("disclosure") or {}).get("reused")),
                "record_id": (repeat.get("disclosure") or {}).get("record_id"),
                "same_record_as_before_restart": (
                    (repeat.get("disclosure") or {}).get("record_id") == record_ids[0]
                ),
                "distinct_used": (repeat.get("disclosure") or {}).get("distinct_used"),
            },
            "new_distinct_after_restart": {
                "state": new_distinct.get("state"),
                "reasons": list(new_distinct.get("reasons") or []),
                "denied": new_distinct.get("state") == "DENIED",
                "provider_attempts": int(new_distinct.get("provider_attempts") or 0),
                "distinct_used": (new_distinct.get("disclosure") or {}).get("distinct_used"),
            },
            "final_budget": final_budget,
            "restart_budget_preserved": bool(
                after_restart_budget["distinct_used"] == DISTINCT_LIMIT
                and final_budget["distinct_used"] == DISTINCT_LIMIT
                and (repeat.get("disclosure") or {}).get("reused") is True
                and new_distinct.get("state") == "DENIED"
            ),
            "audit_chain_valid_after_restart": bool(second_audit.get("valid")),
            "git": _git_info(),
        }
        gateway_store.reset_gateway_engines()
    _write_json(RISK_DIR / "budget_restart.json", payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("concurrency", "restart", "all"))
    args = parser.parse_args(argv)
    if args.mode in ("concurrency", "all"):
        result = _concurrency()
        print(
            json.dumps(
                {
                    "concurrency_allowed": result["concurrent_allowed"],
                    "concurrency_denied": result["concurrent_denied"],
                    "overspend": result["overspend"],
                    "denied_reasons": result["denied_reasons"],
                },
                indent=2,
            )
        )
    if args.mode in ("restart", "all"):
        result = _restart()
        print(
            json.dumps(
                {
                    "restart_budget_preserved": result["restart_budget_preserved"],
                    "repeated_identical": result["repeated_identical_after_restart"],
                    "new_distinct": result["new_distinct_after_restart"],
                },
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
