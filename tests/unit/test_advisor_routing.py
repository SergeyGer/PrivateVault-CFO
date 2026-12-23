"""Advisor routing integration: preview, run persistence, audit and API (PV-1106)."""

from __future__ import annotations

from pvcfo.advisor.service import preview_advice, run_advice
from pvcfo.audit.service import list_audit_events
from pvcfo.db.models import AdviceRun, Workspace
from tests.fixtures.ledger.helpers import temp_env


def test_local_preview_and_run_expose_and_persist_routing(tmp_path):
    with temp_env(tmp_path) as env, env.session() as session:
        workspace = session.get(Workspace, env.workspace_id)
        assert workspace is not None
        preview = preview_advice(
            session,
            env.settings,
            workspace,
            intent="spending_summary",
            params={"months": 3},
            question="What were my total expenses over the trailing 3 months?",
            mode="local_only",
        )
        assert preview["routing"]["route"] == "sql"
        assert preview["routing"]["intent"] == "spending_summary"
        assert preview["routing"]["deterministic"] is True
        assert preview["routing"]["cloud_allowed"] is False
        assert preview["routing"]["cloud_required"] is False
        session.commit()

        run = run_advice(
            session,
            env.settings,
            workspace,
            intent="liquidity_forecast",
            params={"horizon_months": 6},
            question="What is my liquidity runway and projected cash after 6 months?",
            mode="local_only",
        )
        assert run["routing"]["route"] == "engine"
        assert run["routing"]["intent"] == "liquidity_forecast"
        session.commit()

        row = session.get(AdviceRun, run["id"])
        assert row is not None
        assert row.gateway_meta["routing"]["route"] == "engine"
        events = list_audit_events(
            session,
            workspace.id,
            event_type="advice.run_completed",
            limit=10,
        )
        payloads = [item["payload"] for item in events["items"]]
        assert any(
            payload.get("routing", {}).get("route") == "engine" for payload in payloads
        )
        previews = list_audit_events(
            session,
            workspace.id,
            event_type="advice.preview",
            limit=10,
        )
        assert any(
            item["payload"].get("routing", {}).get("route") == "sql"
            for item in previews["items"]
        )


def test_routing_api_and_policy_endpoints(settings, client):
    headers = {"Authorization": f"Bearer {settings.api_token}"}
    policy = client.get("/v1/advisor/routing", headers=headers)
    assert policy.status_code == 200
    body = policy.json()
    assert body["deterministic"] is True
    assert body["intent_routes"]["portfolio_scenario"] == "engine"
    assert any(item["intent"] == "evidence_retrieval" for item in body["examples"])

    routed = client.post(
        "/v1/advisor/route",
        json={
            "question": "What is my liquidity runway and projected cash after 6 months?",
            "mode": "local_only",
        },
        headers=headers,
    )
    assert routed.status_code == 200
    payload = routed.json()
    assert payload["routing"]["intent"] == "liquidity_forecast"
    assert payload["routing"]["route"] == "engine"
    assert payload["routing"]["cloud_allowed"] is False

    preview = client.post(
        "/v1/advice/preview",
        json={
            "intent": "fx_exposure",
            "question": "How exposed am I to foreign currencies?",
            "params": {},
            "mode": "local_only",
        },
        headers=headers,
    )
    assert preview.status_code == 200
    assert preview.json()["routing"]["route"] == "engine"
