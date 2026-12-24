"""Shared real-gateway helpers for PV-1203 risk tests."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from pvcfo.gateway import store as gateway_store
from pvcfo.gateway.clock import Clock, iso_utc, to_naive_utc
from pvcfo.gateway.service import GatewayService
from pvcfo.ledger.types import GoalView
from pvcfo.privacy.compiler import compile_outbound
from pvcfo.privacy.consent import issue_consent_token
from pvcfo.privacy.policy import load_policy
from tests.helpers import make_snapshot


class FixedClock(Clock):
    def __init__(self, start: datetime) -> None:
        self._now = start
        self._monotonic = 1000.0

    def now(self) -> datetime:
        return self._now

    def monotonic(self) -> float:
        return self._monotonic

    def sleep(self, seconds: float) -> None:
        self._monotonic += float(seconds)

    def advance(self, delta: timedelta) -> None:
        self._now = self._now + delta
        self._monotonic += delta.total_seconds()


def goal(target: int = 1_000_000, share: float = 0.68, goal_id: str = "goal-risk") -> GoalView:
    saved = int(target * share)
    return GoalView(
        goal_id=goal_id,
        name="Risk test goal",
        target_amount_minor=target,
        currency="EUR",
        target_date="2028-06-30",
        current_saved_minor=saved,
        monthly_contribution_minor=50_000,
        target_base_minor=target,
        current_saved_base_minor=saved,
        share=round(saved / target, 6),
        months_remaining=18,
        required_monthly_minor=0,
    )


def compile_entry(
    settings: Any,
    snapshot: Any,
    intent: str,
    *,
    mode: str = "strict_hybrid",
    params: dict[str, Any] | None = None,
    workspace_id: str = "default",
) -> dict[str, Any]:
    compiled = compile_outbound(
        snapshot,
        intent,
        mode=mode,
        params=dict(params or {}),
        settings=settings,
    )
    if compiled.local_only_required or not compiled.features:
        raise AssertionError(f"Expected compiled DTO, got local-only: {compiled.reasons}")
    return {
        "snapshot": snapshot,
        "compiled": compiled,
        "workspace_id": workspace_id,
        "intent": intent,
        "mode": mode,
    }


def _service(settings: Any, clock: FixedClock) -> GatewayService:
    gateway_store.reset_gateway_engines()
    return GatewayService(settings, clock=clock)


def execute_entry(
    settings: Any,
    clock: FixedClock,
    entry: dict[str, Any],
    *,
    run_id: str,
    service: GatewayService | None = None,
    risk_context_override: Any = None,
    omit_risk_context: bool = False,
) -> dict[str, Any]:
    service = service or _service(settings, clock)
    compiled = entry["compiled"]
    snapshot = entry["snapshot"]
    request = entry
    workspace_id = request["workspace_id"]
    policy = load_policy(str(request["mode"]), settings)
    now = to_naive_utc(clock.now())
    jti = f"jti-{run_id}-{uuid.uuid4().hex[:8]}"
    claims = {
        "jti": jti,
        "workspace_id": workspace_id,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_digest": policy.digest,
        "mode": policy.mode,
        "purpose": policy.purpose,
        "destination_id": "mock",
        "intent": str(request["intent"]),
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
        "workspace_id": workspace_id,
        "profile_key": workspace_id,
        "purpose": policy.purpose,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_digest": policy.digest,
        "consent_token": token,
        "destination_id": "mock",
        "dto": compiled.features,
        "dto_digest": compiled.feature_digest,
        "snapshot_digest": snapshot.digest,
        "requested_at": iso_utc(now),
    }
    if not omit_risk_context:
        envelope["risk_context"] = (
            compiled.risk_context if risk_context_override is None else risk_context_override
        )
    response = service.execute(envelope)
    stored = gateway_store.get_decision(settings, run_id) or {}
    return {
        "response": response,
        "stored": stored,
        "compiled": compiled,
        "envelope": envelope,
        "service": service,
    }


def budget_entries(settings: Any, count: int, *, workspace_id: str = "budget-eval") -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    factors = [0.8, 2.0, 4.5, 9.0, 18.0]
    for index in range(count):
        expenses = 280_000
        income = 450_000
        liquid = int(expenses * factors[index % len(factors)])
        snapshot = make_snapshot(
            income_minor=income,
            expenses_minor=expenses,
            liquid_minor=liquid,
            holdings_minor=1_000_000,
            risk_profile=("conservative", "balanced", "growth")[index % 3],
            goals=[goal(1_000_000 + index * 20_000, 0.68)],
            recurring=[],
        )
        entries.append(
            compile_entry(
                settings,
                snapshot,
                "goal_feasibility",
                params={"horizon_months": 6 if index % 2 == 0 else 12},
                workspace_id=workspace_id,
            )
        )
    digests = {entry["compiled"].feature_digest for entry in entries}
    assert len(digests) == count, "budget test DTOs must be distinct"
    return entries
