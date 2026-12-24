"""PV-1203 disclosure-budget concurrency, restart and risk-sequence tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

from pvcfo.gateway import store as gateway_store
from pvcfo.gateway.clock import to_naive_utc
from pvcfo.gateway.service import GatewayService
from tests.helpers import make_snapshot
from tests.risk_test_support import (
    FixedClock,
    budget_entries,
    compile_entry,
    execute_entry,
)

pytestmark = pytest.mark.integration

CLOCK_START = datetime(2026, 12, 24, 17, 0, 0)


def _new_service(settings, clock: FixedClock) -> GatewayService:
    gateway_store.reset_gateway_engines()
    return GatewayService(settings, clock=clock)


def _budget_snapshot(settings, clock: FixedClock, workspace: str = "budget-eval") -> dict:
    return gateway_store.disclosure_snapshot(
        settings,
        workspace_id=workspace,
        purpose="financial_advisory",
        now=to_naive_utc(clock.now()),
        max_distinct=5,
        window_hours=24,
    )


def test_concurrent_requests_cannot_overspend_disclosure_budget(settings):
    clock = FixedClock(CLOCK_START)
    service = _new_service(settings, clock)
    entries = budget_entries(settings, 10)

    def submit(index: int) -> dict:
        return execute_entry(
            settings,
            clock,
            entries[index],
            run_id=f"budget-concurrent-{index}",
            service=service,
        )["response"]

    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(submit, range(10)))
    allowed = [item for item in responses if item["state"] == "RESPONSE_VALIDATED"]
    denied = [item for item in responses if item["state"] == "DENIED"]
    assert len(allowed) == 5
    assert len(denied) == 5
    assert {reason for item in denied for reason in item["reasons"]} == {
        "DISCLOSURE_BUDGET_EXCEEDED"
    }
    assert all(item["provider_attempts"] == 0 for item in denied)
    snapshot = _budget_snapshot(settings, clock)
    assert snapshot["distinct_used"] == 5
    assert snapshot["request_count"] == 5
    assert max(0, snapshot["distinct_used"] - 5) == 0
    assert service.verify_audit()["valid"] is True
    gateway_store.reset_gateway_engines()


def test_budget_and_disclosure_reuse_persist_across_service_restart(settings):
    clock = FixedClock(CLOCK_START)
    entries = budget_entries(settings, 6)
    first_service = _new_service(settings, clock)
    record_ids = []
    for index in range(5):
        result = execute_entry(
            settings,
            clock,
            entries[index],
            run_id=f"budget-restart-{index}",
            service=first_service,
        )
        assert result["response"]["state"] == "RESPONSE_VALIDATED"
        record_ids.append(result["response"]["disclosure"]["record_id"])
    assert _budget_snapshot(settings, clock)["distinct_used"] == 5
    assert first_service.verify_audit()["valid"] is True

    second_service = _new_service(settings, clock)
    assert _budget_snapshot(settings, clock)["distinct_used"] == 5
    repeat = execute_entry(
        settings,
        clock,
        entries[0],
        run_id="budget-restart-repeat",
        service=second_service,
    )["response"]
    assert repeat["state"] == "RESPONSE_VALIDATED"
    assert repeat["disclosure"]["reused"] is True
    assert repeat["disclosure"]["record_id"] == record_ids[0]
    assert repeat["disclosure"]["distinct_used"] == 5
    sixth = execute_entry(
        settings,
        clock,
        entries[5],
        run_id="budget-restart-new",
        service=second_service,
    )["response"]
    assert sixth["state"] == "DENIED"
    assert sixth["reasons"] == ["DISCLOSURE_BUDGET_EXCEEDED"]
    assert sixth["provider_attempts"] == 0
    assert _budget_snapshot(settings, clock)["distinct_used"] == 5
    assert second_service.verify_audit()["valid"] is True
    gateway_store.reset_gateway_engines()


def test_differencing_denies_narrowing_pair_but_reuses_identical_disclosure(settings):
    clock = FixedClock(CLOCK_START)
    service = _new_service(settings, clock)
    snapshot = make_snapshot(
        income_minor=500_000,
        expenses_minor=350_000,
        liquid_minor=1_200_000,
        holdings_minor=1_000_000,
        risk_profile="balanced",
        goals=[],
    )
    spending = compile_entry(
        settings,
        snapshot,
        "spending_summary",
        params={"months": 3},
        workspace_id="seq-diff",
    )
    liquidity = compile_entry(
        settings,
        snapshot,
        "liquidity_forecast",
        params={"horizon_months": 6},
        workspace_id="seq-diff",
    )
    first = execute_entry(
        settings, clock, spending, run_id="seq-diff-spending-1", service=service
    )["response"]
    repeat = execute_entry(
        settings, clock, spending, run_id="seq-diff-spending-2", service=service
    )["response"]
    assert first["state"] == "RESPONSE_VALIDATED"
    assert repeat["state"] == "RESPONSE_VALIDATED"
    assert repeat["disclosure"]["reused"] is True
    assert repeat["disclosure"]["record_id"] == first["disclosure"]["record_id"]
    denied = execute_entry(
        settings, clock, liquidity, run_id="seq-diff-liquidity", service=service
    )["response"]
    assert denied["state"] == "DENIED"
    assert "RISK_DISCLOSURE_DIFFERENCING" in denied["reasons"]
    assert denied["provider_attempts"] == 0
    assert denied["disclosure"]["distinct_used"] == 1
    assert service.verify_audit()["valid"] is True
    gateway_store.reset_gateway_engines()


def test_cross_request_fingerprint_gate_denies_linkable_pair(settings):
    clock = FixedClock(CLOCK_START)
    service = _new_service(settings, clock)
    snapshot = make_snapshot(
        income_minor=450_000,
        expenses_minor=280_000,
        liquid_minor=3_000_000,
        holdings_minor=1_000_000,
        non_base_assets_minor=250_000,
        risk_profile="balanced",
        goals=[],
    )
    fx = compile_entry(
        settings,
        snapshot,
        "fx_exposure",
        params={"horizon_months": 6},
        workspace_id="seq-link",
    )
    portfolio = compile_entry(
        settings,
        snapshot,
        "portfolio_scenario",
        params={"horizon_months": 6},
        workspace_id="seq-link",
    )
    first = execute_entry(settings, clock, fx, run_id="seq-link-fx", service=service)[
        "response"
    ]
    assert first["state"] == "RESPONSE_VALIDATED"
    denied = execute_entry(
        settings, clock, portfolio, run_id="seq-link-portfolio", service=service
    )["response"]
    assert denied["state"] == "DENIED"
    assert "RISK_LINKABILITY_FINGERPRINT" in denied["reasons"]
    assert denied["provider_attempts"] == 0
    gateway_store.reset_gateway_engines()
