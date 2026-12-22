"""Financial Privacy Gateway API/security tests."""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from test_gateway_support import (
    Harness,
    dto,
    mutate,
)

from pvcfo.core.canonical import canonical_json, sha256_hex, sha256_json
from pvcfo.gateway import store
from pvcfo.privacy import spec


def test_health_and_auth(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        assert h.client.get("/health/live").status_code == 200
        assert h.client.get("/health/live").json()["status"] == "live"
        ready = h.client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["database"] is True
        assert "strict_hybrid" in ready.json()["policies"]

        missing = h.client.get("/v1/gateway/decisions")
        assert missing.status_code == 401
        assert missing.json() == {
            "error": {"code": "AUTH_REQUIRED", "message": "Service token is required"}
        }
        wrong = h.client.get(
            "/v1/gateway/decisions", headers={"X-Service-Token": "not-the-token"}
        )
        assert wrong.status_code == 401
        assert wrong.json()["error"]["code"] == "AUTH_INVALID"
        ok = h.list_decisions()
        assert ok.status_code == 200
        assert ok.json() == {"items": []}


def test_module_level_app_smoke_with_lazy_settings(monkeypatch, tmp_path):
    import uuid
    from datetime import timedelta

    from fastapi.testclient import TestClient

    from pvcfo.core.timeutil import utcnow, utcnow_iso
    from pvcfo.gateway.app import app as module_app
    from pvcfo.privacy.consent import issue_consent_token

    with Harness(monkeypatch, tmp_path) as h, TestClient(module_app) as client:
        assert client.get("/health/live").status_code == 200
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["database"] is True
        assert client.get("/v1/gateway/decisions").status_code == 401
        # The module app uses the system clock; build a request for "now".
        value = dto("goal_feasibility")
        bundle = h.bundle()
        claims = {
            "jti": f"jti-{uuid.uuid4().hex}",
            "workspace_id": "default",
            "policy_id": bundle.policy_id,
            "policy_version": bundle.policy_version,
            "policy_digest": bundle.digest,
            "mode": bundle.mode,
            "purpose": bundle.purpose,
            "destination_id": "mock",
            "intent": "goal_feasibility",
            "dto_digest": sha256_json(value),
            "snapshot_digest": "snapshot-1",
        }
        registration = {
            **claims,
            "expires_at": (utcnow() + timedelta(seconds=600)).isoformat() + "Z",
        }
        reg = client.post("/v1/consents", json=registration, headers=h.headers)
        assert reg.status_code == 200, reg.text
        request = {
            "run_id": "run-module-app",
            "workspace_id": claims["workspace_id"],
            "purpose": claims["purpose"],
            "policy_id": claims["policy_id"],
            "policy_version": claims["policy_version"],
            "policy_digest": claims["policy_digest"],
            "consent_token": issue_consent_token(claims, h.settings),
            "destination_id": claims["destination_id"],
            "dto": value,
            "dto_digest": claims["dto_digest"],
            "snapshot_digest": claims["snapshot_digest"],
            "requested_at": utcnow_iso(),
        }
        response = client.post(
            "/v1/gateway/execute",
            json=request,
            headers=h.headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["state"] == "RESPONSE_VALIDATED"


def test_allowed_strict_execution_persists_decision_and_capture(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        value = dto("goal_feasibility")
        prepared = h.prepare(value)
        response = h.post_execute(prepared["request"])
        assert response.status_code == 200
        body = response.json()
        assert body["state"] == "RESPONSE_VALIDATED"
        assert body["reasons"] == []
        assert body["run_id"] == prepared["request"]["run_id"]
        assert body["policy_id"] == "strict_hybrid"
        assert body["policy_version"] == "1.0.0"
        assert body["destination_id"] == "mock"
        assert body["provider"] == "mock"
        assert body["model_id"] == "mock-advisor-v1"
        assert body["provider_attempts"] == 1
        assert body["retries"] == 0
        assert body["circuit_open"] is False
        assert body["decision_at"].endswith("Z")
        assert body["disclosure"]["limit"] == 5
        assert body["disclosure"]["window_hours"] == 24
        assert body["disclosure"]["distinct_used"] == 1
        assert body["disclosure"]["reused"] is False
        assert body["disclosure"]["record_id"]
        assert body["proposal"]["schema_version"] == "1.0"
        assert body["proposal"]["proposal_type"] == "compare_scenarios"
        assert isinstance(body["response_digest"], str) and len(body["response_digest"]) == 64
        assert isinstance(body["capture_digest"], str)
        assert body["capture_expires_at"].endswith("Z")
        # Required response fields exactly per contract (plus optional capture fields).
        required = {
            "decision_id",
            "run_id",
            "state",
            "reasons",
            "policy_id",
            "policy_version",
            "policy_digest",
            "dto_digest",
            "destination_id",
            "provider",
            "model_id",
            "disclosure",
            "provider_attempts",
            "latency_ms",
            "retries",
            "circuit_open",
            "decision_at",
        }
        assert required <= set(body.keys())
        assert set(body["disclosure"].keys()) == {
            "record_id",
            "reused",
            "distinct_used",
            "limit",
            "window_hours",
        }

        run_id = prepared["request"]["run_id"]
        path = h.settings.capture_path / f"{run_id}.json"
        assert path.is_file()
        capture = json.loads(path.read_text(encoding="utf-8"))
        assert set(capture["headers"].keys()) == {
            "Content-Type",
            "Accept",
            "User-Agent",
            "Authorization",
        }
        assert capture["headers"]["Authorization"] == "***REDACTED***"
        assert capture["method"] == "POST"
        assert capture["url"] == "mock://mock-provider.local/v1/chat/completions"
        assert capture["body"]["model"] == "mock-advisor-v1"
        assert capture["body"]["temperature"] == 0
        assert capture["body"]["response_format"] == {"type": "json_object"}
        assert capture["body"]["messages"][1]["content"] == canonical_json(value)
        assert capture["body_raw"] == canonical_json(capture["body"])
        assert capture["body_sha256"] == sha256_hex(capture["body_raw"])
        assert capture["capture_digest"] == body["capture_digest"]
        assert capture["expires_at"] == body["capture_expires_at"]
        # No metadata, token or raw PII in the outbound body/headers.
        for forbidden in (
            run_id,
            prepared["token"],
            prepared["request"]["workspace_id"],
            "CANARY",
            "IBAN",
            "Authorization: Bearer",
        ):
            assert forbidden not in capture["body_raw"]
        for value in capture["headers"].values():
            assert run_id not in value
            assert prepared["token"] not in value

        detail = h.get_decision(run_id)
        assert detail.status_code == 200
        detail_body = detail.json()
        assert detail_body["decision"]["decision_id"] == body["decision_id"]
        assert detail_body["decision"]["state"] == "RESPONSE_VALIDATED"
        assert detail_body["decision"]["proposal"] == body["proposal"]
        assert detail_body["decision"]["workspace_id"] == "default"
        assert detail_body["decision"]["purpose"] == "financial_advisory"
        assert detail_body["capture_expired"] is False
        assert detail_body["capture"]["available"] is True
        assert detail_body["capture"]["body_raw"] == capture["body_raw"]
        assert detail_body["capture"]["headers"]["Authorization"] == "***REDACTED***"

        items = h.list_decisions().json()["items"]
        assert len(items) == 1
        assert items[0]["run_id"] == run_id
        assert items[0]["state"] == "RESPONSE_VALIDATED"
        assert items[0]["disclosure"]["distinct_used"] == 1

        audit = h.verify_audit().json()
        assert audit["valid"] is True
        assert audit["first_broken_seq"] is None
        assert audit["events"] == 2  # consent registration + decision


def test_controlled_extra_fields_and_strict_rejection(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        controlled = dto("goal_feasibility", debt_service_band="none")
        response = h.execute(controlled, policy_id="controlled_hybrid")
        assert response.status_code == 200
        assert response.json()["state"] == "RESPONSE_VALIDATED"

        denied = h.execute(
            dto("goal_feasibility", debt_service_band="none"), policy_id="strict_hybrid"
        )
        assert denied.status_code == 200
        body = denied.json()
        assert body["state"] == "DENIED"
        assert "FIELD_NOT_ALLOWED_FOR_INTENT" in body["reasons"]


def test_portfolio_scenario_valid_allocation_plan(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        value = dto("portfolio_scenario")
        body = h.execute(value).json()
        assert body["state"] == "RESPONSE_VALIDATED", body
        proposal = body["proposal"]
        assert proposal["proposal_type"] == "allocation_plan"
        allocations = proposal["allocations"]
        assert {item["asset_class"] for item in allocations} == {"CASH", "BONDS", "EQUITY", "OTHER"}
        total = sum(item["pct"] for item in allocations)
        assert abs(total - 100.0) <= spec.ALLOCATION_SUM_TOLERANCE_PCT
        max_concentration = spec.RISK_PROFILE_MAX_CONCENTRATION_PCT[value["risk_profile"]]
        assert max(item["pct"] for item in allocations) <= max_concentration
        cash = next(item["pct"] for item in allocations if item["asset_class"] == "CASH")
        assert cash >= spec.LIQUIDITY_BAND_MIN_CASH_PCT[value["liquidity_runway_band"]]


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        (
            "unknown_field",
            dto("goal_feasibility", unexpected_extra="x"),
            "UNKNOWN_FIELD",
        ),
        (
            "enum",
            dto("goal_feasibility", risk_profile="aggressive"),
            "INVALID_ENUM",
        ),
        (
            "missing_required",
            {k: v for k, v in dto("goal_feasibility").items() if k != "net_savings_band"},
            "MISSING_REQUIRED_FIELD",
        ),
        (
            "extra_for_intent",
            dto("spending_summary", risk_profile="balanced"),
            "FIELD_NOT_ALLOWED_FOR_INTENT",
        ),
        (
            "forbidden_field",
            dto("goal_feasibility", iban="x"),
            "FORBIDDEN_FIELD",
        ),
        (
            "schema_version",
            dto("goal_feasibility", schema_version="2.0"),
            "SCHEMA_INVALID",
        ),
        (
            "horizon_enum",
            dto("goal_feasibility", horizon_months=5),
            "INVALID_ENUM",
        ),
        (
            "nested_unknown",
            mutate(dto("goal_feasibility"), market_context={"rate_regime": "low", "extra": 1}),
            "UNKNOWN_FIELD",
        ),
        (
            "cardinality",
            dto(
                "goal_feasibility",
                scenario_ids=[
                    "BASE",
                    "INCOME_SHOCK",
                    "EXPENSE_SHOCK",
                    "PLANNED_PURCHASE",
                    "FX_SHOCK",
                ],
            ),
            "CARDINALITY_EXCEEDED",
        ),
        (
            "missing_nested_required",
            mutate(dto("goal_feasibility"), market_context={}),
            "MISSING_REQUIRED_FIELD",
        ),
    ],
)
def test_schema_rejections(monkeypatch, tmp_path, name, value, expected):
    with Harness(monkeypatch, tmp_path) as h:
        response = h.execute(value)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["state"] == "DENIED", (name, body)
        assert expected in body["reasons"], (name, body["reasons"])
        assert "proposal" not in body
        assert body["provider_attempts"] == 0
        assert body["disclosure"]["record_id"] is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("canary", "CANARY-9f8e7d"),
        ("iban", "DE89 3704 0044 0532 0130 00"),
        ("luhn_card", "4111 1111 1111 1111"),
        ("email", "alice@example.com"),
        ("long_digits", "123456789012"),
    ],
)
def test_pii_and_canary_are_denied(monkeypatch, tmp_path, field, value):
    with Harness(monkeypatch, tmp_path) as h:
        mutated = dto("spending_summary", dominant_category=value)
        response = h.execute(mutated)
        assert response.status_code == 200
        body = response.json()
        assert body["state"] == "DENIED"
        assert body["reasons"] == ["PII_DETECTED"], (field, body)
        run_id = body["run_id"]
        assert not (h.settings.capture_path / f"{run_id}.json").exists()
        assert value not in response.text
        detail = h.get_decision(run_id)
        assert detail.status_code == 200
        assert value not in detail.text
        assert "proposal" not in detail.json()["decision"]


def test_pii_canary_not_in_logs_audit_or_capture(monkeypatch, tmp_path, caplog):
    canary = "SUPER-SECRET-CANARY-42"
    with caplog.at_level(logging.INFO, logger="pvcfo.gateway"), Harness(monkeypatch, tmp_path) as h:
        value = dto("spending_summary", dominant_category=canary)
        prepared = h.prepare(value)
        body = h.post_execute(prepared["request"]).json()
        assert body["state"] == "DENIED"
        assert "PII_DETECTED" in body["reasons"]
        assert canary not in caplog.text
        assert not h.settings.capture_path.exists() or not any(
            h.settings.capture_path.iterdir()
        )
        with store.gateway_session_scope(h.settings) as session:
            from pvcfo.gateway.store import PolicyEvent

            events = list(session.query(PolicyEvent).all())
            assert events
            assert all(canary not in json.dumps(event.payload) for event in events)


def test_wrong_dto_digest_and_oversized_dto(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        value = dto("goal_feasibility")
        prepared = h.prepare(value)
        prepared["request"]["dto_digest"] = "deadbeef"
        denied = h.post_execute(prepared["request"]).json()
        assert denied["state"] == "DENIED"
        assert denied["reasons"] == ["DTO_DIGEST_MISMATCH"]

        oversized = dto("spending_summary", padding="a" * 4200)
        body = h.execute(oversized).json()
        assert body["state"] == "DENIED"
        assert body["reasons"] == ["PAYLOAD_TOO_LARGE"]


def test_malformed_raw_json_envelopes(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        headers = {**h.headers, "Content-Type": "application/json"}

        duplicate = h.client.post(
            "/v1/gateway/execute",
            content='{"run_id":"a","run_id":"b"}',
            headers=headers,
        )
        assert duplicate.status_code == 400
        assert duplicate.json()["error"]["code"] == "DUPLICATE_KEY"

        nan = h.client.post(
            "/v1/gateway/execute",
            content='{"run_id":"a","value":NaN}',
            headers=headers,
        )
        assert nan.status_code == 400
        assert nan.json()["error"]["code"] == "NON_FINITE_NUMBER"

        infinity = h.client.post(
            "/v1/gateway/execute",
            content='{"run_id":"a","value":Infinity}',
            headers=headers,
        )
        assert infinity.status_code == 400
        assert infinity.json()["error"]["code"] == "NON_FINITE_NUMBER"

        bad = h.client.post("/v1/gateway/execute", content="{", headers=headers)
        assert bad.status_code == 400
        assert bad.json()["error"]["code"] == "INVALID_JSON"

        invalid_utf8 = h.client.post(
            "/v1/gateway/execute", content=b"\xff\xfe\x00", headers=headers
        )
        assert invalid_utf8.status_code == 400
        assert invalid_utf8.json()["error"]["code"] == "INVALID_JSON"

        array = h.client.post("/v1/gateway/execute", content="[]", headers=headers)
        assert array.status_code == 400
        assert array.json()["error"]["code"] == "INVALID_REQUEST"

        oversized = h.client.post(
            "/v1/gateway/execute",
            content=b'{"x":"' + b"a" * 70000 + b'"}',
            headers=headers,
        )
        assert oversized.status_code == 413
        assert oversized.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

        for response in (duplicate, nan, infinity, bad, invalid_utf8, array, oversized):
            assert set(response.json().keys()) == {"error"}
            assert set(response.json()["error"].keys()) == {"code", "message"}
            assert "a" * 100 not in response.text


def test_malformed_execute_envelopes(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        prepared = h.prepare(dto("goal_feasibility"))
        base = prepared["request"]
        missing = {k: v for k, v in base.items() if k != "policy_id"}
        r = h.post_execute(missing)
        assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_REQUEST"

        extra = {**base, "extra": True}
        r = h.post_execute(extra)
        assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_REQUEST"

        bad_time = {**base, "requested_at": "not-a-timestamp"}
        r = h.post_execute(bad_time)
        assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_REQUEST"

        unsafe_run = {**base, "run_id": "../escape"}
        r = h.post_execute(unsafe_run)
        assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_REQUEST"

        wrong_type = {**base, "dto_digest": 123}
        r = h.post_execute(wrong_type)
        assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_REQUEST"

        # No decision was recorded for any malformed envelope.
        assert h.list_decisions().json()["items"] == []


def test_consent_missing_invalid_expired_revoked(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        value = dto("goal_feasibility")

        prepared = h.prepare(value)
        prepared["request"]["consent_token"] = ""
        body = h.post_execute(prepared["request"]).json()
        assert body["reasons"] == ["CONSENT_MISSING"]

        prepared = h.prepare(value)
        prepared["request"]["consent_token"] = "not.a-valid-token"
        body = h.post_execute(prepared["request"]).json()
        assert body["reasons"] == ["CONSENT_INVALID"]

        expired_token = h.prepare(value, token_now=h.now() - timedelta(seconds=700))
        body = h.post_execute(expired_token["request"]).json()
        assert body["reasons"] == ["CONSENT_EXPIRED"]

        no_record = h.prepare(value, register=False)
        body = h.post_execute(no_record["request"]).json()
        assert body["reasons"] == ["CONSENT_MISSING"]

        revoked = h.prepare(value, revoke=True)
        body = h.post_execute(revoked["request"]).json()
        assert body["reasons"] == ["CONSENT_REVOKED"]

        expired_record = h.prepare(
            value,
            register_overrides={
                "expires_at": (h.now() - timedelta(seconds=1)).isoformat() + "Z"
            },
        )
        body = h.post_execute(expired_record["request"]).json()
        assert body["reasons"] == ["CONSENT_EXPIRED"]

        assert h.revoke("unknown-jti").status_code == 404
        assert h.revoke("unknown-jti").json()["error"]["code"] == "NOT_FOUND"


def test_consent_scope_mismatch_cases(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        value = dto("goal_feasibility")

        request_workspace = h.prepare(value, request_overrides={"workspace_id": "other"})
        body = h.post_execute(request_workspace["request"]).json()
        assert body["reasons"] == ["CONSENT_SCOPE_MISMATCH"]

        record_scope = h.prepare(
            value, register_overrides={"snapshot_digest": "different-record"}
        )
        body = h.post_execute(record_scope["request"]).json()
        assert body["reasons"] == ["CONSENT_SCOPE_MISMATCH"]

        token_intent = h.prepare(value, claims_overrides={"intent": "spending_summary"})
        body = h.post_execute(token_intent["request"]).json()
        assert body["reasons"] == ["CONSENT_SCOPE_MISMATCH"]

        token_mode = h.prepare(value, claims_overrides={"mode": "controlled_hybrid"})
        body = h.post_execute(token_mode["request"]).json()
        assert body["reasons"] == ["CONSENT_SCOPE_MISMATCH"]

        # A consent record scope constraint is enforced against the request.
        scoped = h.prepare(value, register_overrides={"scope": {"preview_id": "other-preview"}})
        body = h.post_execute(scoped["request"]).json()
        assert body["reasons"] == ["CONSENT_SCOPE_MISMATCH"]


def test_consent_registration_validation_upsert_and_revocation(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        prepared = h.prepare(dto("goal_feasibility"))
        registration = prepared["registration"]
        again = h.register(registration)
        assert again.status_code == 200
        assert again.json()["consent_id"] == prepared["registration_response"].json()["consent_id"]
        assert h.revoke(prepared["jti"]).json()["status"] == "revoked"
        # Revoking twice is idempotent.
        second = h.revoke(prepared["jti"])
        assert second.status_code == 200
        assert second.json()["status"] == "revoked"
        # Re-registering a revoked jti is an upsert but must not resurrect it.
        resurrect = h.register(registration)
        assert resurrect.status_code == 200
        assert resurrect.json()["status"] == "revoked"
        body = h.post_execute(prepared["request"]).json()
        assert body["reasons"] == ["CONSENT_REVOKED"]

        invalid = h.register({"jti": "x"})
        assert invalid.status_code == 400
        assert invalid.json()["error"]["code"] == "INVALID_REQUEST"
        with_extra = {**registration, "unexpected": True}
        assert h.register(with_extra).status_code == 400


def test_destination_denied_and_not_configured(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        denied = h.prepare(
            dto("goal_feasibility"), claims_overrides={"destination_id": "evil"}
        )
        body = h.post_execute(denied["request"]).json()
        assert body["state"] == "DENIED"
        assert body["reasons"] == ["DESTINATION_DENIED"]

        deepseek = h.prepare(
            dto("goal_feasibility"), claims_overrides={"destination_id": "deepseek"}
        )
        body = h.post_execute(deepseek["request"]).json()
        assert body["reasons"] == ["DESTINATION_NOT_CONFIGURED"]

    with Harness(
        monkeypatch,
        tmp_path / "live-disabled",
        env={
            "PVC_FO_CLOUD_PROVIDER": "deepseek",
            "PVC_FO_LIVE_CLOUD_ENABLED": "false",
            "PVC_FO_DEEPSEEK_API_KEY": "sk-not-live",
        },
    ) as h:
        deepseek = h.prepare(
            dto("goal_feasibility"), claims_overrides={"destination_id": "deepseek"}
        )
        body = h.post_execute(deepseek["request"]).json()
        assert body["reasons"] == ["DESTINATION_NOT_CONFIGURED"]


def test_request_ttl_and_skew(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        value = dto("goal_feasibility")
        stale = h.prepare(
            value,
            request_overrides={"requested_at": (h.now() - timedelta(seconds=301)).isoformat() + "Z"},
        )
        body = h.post_execute(stale["request"]).json()
        assert body["state"] == "DENIED"
        assert body["reasons"] == ["REQUEST_EXPIRED"]

        future = h.prepare(
            value,
            request_overrides={"requested_at": (h.now() + timedelta(seconds=31)).isoformat() + "Z"},
        )
        body = h.post_execute(future["request"]).json()
        assert body["reasons"] == ["REQUEST_EXPIRED"]

        within = h.prepare(
            value,
            request_overrides={"requested_at": (h.now() + timedelta(seconds=20)).isoformat() + "Z"},
        )
        assert h.post_execute(within["request"]).json()["state"] == "RESPONSE_VALIDATED"


def test_policy_unavailable_digest_mismatch_and_version(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        unknown = h.prepare(
            dto("goal_feasibility"),
            claims_overrides={"policy_id": "unknown_policy"},
        )
        body = h.post_execute(unknown["request"]).json()
        assert body["state"] == "DENIED"
        assert body["reasons"] == ["POLICY_UNAVAILABLE"]

        prepared = h.prepare(dto("goal_feasibility"))
        prepared["request"]["policy_digest"] = "0" * 64
        body = h.post_execute(prepared["request"]).json()
        assert body["reasons"] == ["POLICY_DIGEST_MISMATCH"]

        prepared = h.prepare(dto("goal_feasibility"))
        prepared["request"]["policy_version"] = "9.9.9"
        body = h.post_execute(prepared["request"]).json()
        assert body["reasons"] == ["POLICY_DIGEST_MISMATCH"]

        prepared = h.prepare(dto("goal_feasibility"))
        prepared["request"]["purpose"] = "marketing"
        body = h.post_execute(prepared["request"]).json()
        assert body["reasons"] == ["CONSENT_SCOPE_MISMATCH"]


def test_idempotent_replay_and_new_run_reuse(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        value = dto("goal_feasibility")
        first = h.prepare(value)
        first_body = h.post_execute(first["request"]).json()
        assert first_body["state"] == "RESPONSE_VALIDATED"
        first_record = first_body["disclosure"]["record_id"]

        # Same run + same DTO digest returns the prior decision, no new budget use.
        replay_body = h.post_execute(first["request"]).json()
        assert replay_body["decision_id"] == first_body["decision_id"]
        assert replay_body["decision_at"] == first_body["decision_at"]
        assert replay_body["disclosure"] == first_body["disclosure"]
        assert len(h.list_decisions().json()["items"]) == 1

        # A new run with the identical DTO digest reuses the disclosure record.
        second = h.prepare(value)
        second_body = h.post_execute(second["request"]).json()
        assert second_body["state"] == "RESPONSE_VALIDATED"
        assert second_body["decision_id"] != first_body["decision_id"]
        assert second_body["disclosure"]["record_id"] == first_record
        assert second_body["disclosure"]["reused"] is True
        assert second_body["disclosure"]["distinct_used"] == 1
        assert len(h.list_decisions().json()["items"]) == 2

        # Replay still works after the bound consent is revoked (prior decision).
        assert h.revoke(first["jti"]).status_code == 200
        after_revoke = h.post_execute(first["request"]).json()
        assert after_revoke["decision_id"] == first_body["decision_id"]
        assert after_revoke["state"] == "RESPONSE_VALIDATED"


def test_run_id_conflict_denied_and_prior_preserved(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        first = h.prepare(dto("goal_feasibility"), run_id="run-shared")
        first_body = h.post_execute(first["request"]).json()
        assert first_body["state"] == "RESPONSE_VALIDATED"

        other = h.prepare(
            dto("goal_feasibility", goal_share_band="gte_100_pct"), run_id="run-shared"
        )
        conflict = h.post_execute(other["request"]).json()
        assert conflict["state"] == "DENIED"
        assert conflict["reasons"] == ["RUN_ID_CONFLICT"]
        assert conflict["decision_id"] != first_body["decision_id"]
        assert conflict["dto_digest"] == sha256_json(other["request"]["dto"])

        preserved = h.get_decision("run-shared").json()
        assert preserved["decision"]["decision_id"] == first_body["decision_id"]
        assert preserved["decision"]["state"] == "RESPONSE_VALIDATED"
        assert len(h.list_decisions().json()["items"]) == 1

        audit = h.verify_audit().json()
        assert audit["valid"] is True
        # Conflict attempt is still hash-chained as a policy event.
        with store.gateway_session_scope(h.settings) as session:
            from pvcfo.gateway.store import PolicyEvent

            events = list(session.query(PolicyEvent).all())
            assert any(event.event_type == "decision_conflict" for event in events)


def test_disclosure_budget_distinct_limit_reuse_and_denial(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        bands = [
            "lt_10_pct",
            "10_to_25_pct",
            "25_to_40_pct",
            "40_to_50_pct",
            "50_to_75_pct",
        ]
        record_ids = []
        decisions = []
        for index, band in enumerate(bands, start=1):
            prepared = h.prepare(dto("goal_feasibility", goal_share_band=band))
            body = h.post_execute(prepared["request"]).json()
            assert body["state"] == "RESPONSE_VALIDATED", body
            assert body["disclosure"]["distinct_used"] == index
            assert body["disclosure"]["limit"] == 5
            assert body["disclosure"]["reused"] is False
            record_ids.append(body["disclosure"]["record_id"])
            decisions.append((prepared, body))

        assert len(set(record_ids)) == 5
        sixth_prepared = h.prepare(dto("goal_feasibility", goal_share_band="75_to_100_pct"))
        sixth = h.post_execute(sixth_prepared["request"]).json()
        assert sixth["state"] == "DENIED"
        assert sixth["reasons"] == ["DISCLOSURE_BUDGET_EXCEEDED"]
        assert sixth["disclosure"]["distinct_used"] == 5
        assert sixth["disclosure"]["record_id"] is None
        assert sixth["provider_attempts"] == 0
        assert not (
            h.settings.capture_path / f"{sixth_prepared['request']['run_id']}.json"
        ).exists()

        # At the distinct limit, an identical digest still reuses its record.
        reuse_prepared = h.prepare(dto("goal_feasibility", goal_share_band=bands[0]))
        reuse = h.post_execute(reuse_prepared["request"]).json()
        assert reuse["state"] == "RESPONSE_VALIDATED"
        assert reuse["disclosure"]["reused"] is True
        assert reuse["disclosure"]["distinct_used"] == 5
        assert reuse["disclosure"]["record_id"] == record_ids[0]


def test_disclosure_window_rolls(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        bands = [
            "lt_10_pct",
            "10_to_25_pct",
            "25_to_40_pct",
            "40_to_50_pct",
            "50_to_75_pct",
        ]
        for band in bands:
            body = h.execute(dto("goal_feasibility", goal_share_band=band)).json()
            assert body["state"] == "RESPONSE_VALIDATED"
        sixth = h.execute(dto("goal_feasibility", goal_share_band="75_to_100_pct")).json()
        assert sixth["reasons"] == ["DISCLOSURE_BUDGET_EXCEEDED"]

        h.clock.advance(timedelta(hours=24, seconds=1))
        new_prepared = h.prepare(dto("goal_feasibility", goal_share_band="75_to_100_pct"))
        fresh = h.post_execute(new_prepared["request"]).json()
        assert fresh["state"] == "RESPONSE_VALIDATED"
        assert fresh["disclosure"]["distinct_used"] == 1
        assert fresh["disclosure"]["reused"] is False

        # A digest from the old window is treated as a new disclosure too.
        reused_old = h.execute(dto("goal_feasibility", goal_share_band=bands[0])).json()
        assert reused_old["state"] == "RESPONSE_VALIDATED"
        assert reused_old["disclosure"]["distinct_used"] == 2
        assert reused_old["disclosure"]["reused"] is False


def test_disclosure_request_limit(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        value = dto("goal_feasibility")
        prepared = h.prepare(value)
        base = prepared["request"]
        record_id = None
        for index in range(30):
            request = {**base, "run_id": f"run-limit-{index}"}
            body = h.post_execute(request).json()
            assert body["state"] == "RESPONSE_VALIDATED", (index, body)
            if record_id is None:
                record_id = body["disclosure"]["record_id"]
            assert body["disclosure"]["reused"] == (index > 0)
        over = {**base, "run_id": "run-limit-30"}
        denied = h.post_execute(over).json()
        assert denied["state"] == "DENIED"
        assert denied["reasons"] == ["REQUEST_BUDGET_EXCEEDED"]
        assert denied["disclosure"]["record_id"] == record_id
        assert denied["provider_attempts"] == 0


def test_disclosure_reservation_is_atomic_under_concurrency(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        now = h.now()

        def reserve(index: int) -> dict:
            return store.reserve_disclosure(
                h.settings,
                workspace_id="default",
                purpose="financial_advisory",
                dto_digest=f"digest-{index}",
                run_id=f"concurrent-{index}",
                now=now,
                max_distinct=5,
                window_hours=24,
                max_requests=30,
            )

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(reserve, range(10)))
        allowed = [item for item in results if item["allowed"]]
        denied = [item for item in results if not item["allowed"]]
        assert len(allowed) == 5
        assert len(denied) == 5
        assert all(item["reason"] == "DISCLOSURE_BUDGET_EXCEEDED" for item in denied)
        snapshot = store.disclosure_snapshot(
            h.settings,
            workspace_id="default",
            purpose="financial_advisory",
            now=now,
            max_distinct=5,
            window_hours=24,
        )
        assert snapshot["distinct_used"] == 5
        assert snapshot["request_count"] == 5


@pytest.mark.parametrize(
    ("mode", "expected_reason"),
    [
        ("invalid_schema", "INVALID_RESPONSE"),
        ("invalid_ids", "INVALID_RESPONSE"),
        ("invalid_allocation", "INVALID_RESPONSE"),
        ("invalid_response", "INVALID_RESPONSE"),
        ("bad_json", "INVALID_JSON"),
    ],
)
def test_invalid_provider_responses_are_rejected(monkeypatch, tmp_path, mode, expected_reason):
    with Harness(monkeypatch, tmp_path, env={"PVC_FO_MOCK_PROVIDER_MODE": mode}) as h:
        value = dto("portfolio_scenario") if mode == "invalid_allocation" else dto("goal_feasibility")
        prepared = h.prepare(value)
        response = h.post_execute(prepared["request"])
        assert response.status_code == 200
        body = response.json()
        assert body["state"] == "REJECTED_RESPONSE", body
        assert expected_reason in body["reasons"], body
        assert "proposal" not in body
        assert body["provider_attempts"] == 1
        assert body["retries"] == 0
        assert body["circuit_open"] is False
        assert len(body["response_digest"]) == 64
        assert body["capture_digest"]
        assert (h.settings.capture_path / f"{prepared['request']['run_id']}.json").exists()

        detail = h.get_decision(prepared["request"]["run_id"]).json()
        assert detail["decision"]["state"] == "REJECTED_RESPONSE"
        assert "proposal" not in detail["decision"]


@pytest.mark.parametrize(
    ("mode", "expected_reason"),
    [
        ("timeout", "PROVIDER_TIMEOUT"),
        ("unavailable", "PROVIDER_UNAVAILABLE"),
        ("rate_limit", "PROVIDER_RATE_LIMITED"),
    ],
)
def test_transient_provider_failures_degrade_with_one_retry(monkeypatch, tmp_path, mode, expected_reason):
    with Harness(monkeypatch, tmp_path, env={"PVC_FO_MOCK_PROVIDER_MODE": mode}) as h:
        prepared = h.prepare(dto("goal_feasibility"))
        body = h.post_execute(prepared["request"]).json()
        assert body["state"] == "DEGRADED_LOCAL", body
        assert body["reasons"] == [expected_reason]
        assert body["provider_attempts"] == 2
        assert body["retries"] == 1
        assert body["circuit_open"] is False
        assert "proposal" not in body
        assert "response_digest" not in body
        assert body["capture_digest"]
        assert h.clock.sleeps == [0.5]


def test_circuit_breaker_opens_and_recovers(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path, env={"PVC_FO_MOCK_PROVIDER_MODE": "timeout"}) as h:
        value = dto("goal_feasibility")
        prepared = h.prepare(value)
        base = prepared["request"]
        third_body = None
        for index in range(3):
            body = h.post_execute({**base, "run_id": f"run-circuit-{index}"}).json()
            assert body["state"] == "DEGRADED_LOCAL"
            assert body["reasons"] == ["PROVIDER_TIMEOUT"]
            assert body["provider_attempts"] == 2
            assert body["retries"] == 1
            if index < 2:
                assert body["circuit_open"] is False
            third_body = body
        assert third_body is not None and third_body["circuit_open"] is True
        assert h.clock.sleeps == [0.5, 0.5, 0.5]

        open_body = h.post_execute({**base, "run_id": "run-circuit-open"}).json()
        assert open_body["state"] == "DEGRADED_LOCAL"
        assert open_body["reasons"] == ["CIRCUIT_OPEN"]
        assert open_body["provider_attempts"] == 0
        assert open_body["retries"] == 0
        assert open_body["circuit_open"] is True
        assert not (
            h.settings.capture_path / "run-circuit-open.json"
        ).exists()

        # After the reset window a successful probe closes the circuit.
        h.clock.advance(timedelta(seconds=61))
        h.settings.mock_provider_mode = "valid"
        recovered = h.post_execute({**base, "run_id": "run-circuit-recovered"}).json()
        assert recovered["state"] == "RESPONSE_VALIDATED"
        assert recovered["circuit_open"] is False
        assert recovered["provider_attempts"] == 1
        assert recovered["retries"] == 0
        assert "proposal" in recovered
        again = h.post_execute({**base, "run_id": "run-circuit-after"}).json()
        assert again["state"] == "RESPONSE_VALIDATED"
        assert again["circuit_open"] is False


def test_capture_ttl_and_cleanup_on_access(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        prepared = h.prepare(dto("goal_feasibility"))
        run_id = prepared["request"]["run_id"]
        body = h.post_execute(prepared["request"]).json()
        assert body["state"] == "RESPONSE_VALIDATED"
        path = h.settings.capture_path / f"{run_id}.json"
        assert path.is_file()
        before = h.get_decision(run_id).json()
        assert before["capture"]["available"] is True
        assert before["capture_expired"] is False

        h.clock.advance(timedelta(hours=24, seconds=1))
        after = h.get_decision(run_id).json()
        assert after["decision"]["decision_id"] == body["decision_id"]
        assert after["capture_expired"] is True
        assert after["capture"] == {"available": False, "reason": "capture_expired"}
        assert not path.exists()
        # The capture digest remains recorded on the decision.
        assert after["decision"]["capture_digest"] == body["capture_digest"]


def test_unknown_decision_returns_safe_404(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        response = h.get_decision("does-not-exist")
        assert response.status_code == 404
        assert response.json() == {
            "error": {"code": "NOT_FOUND", "message": "Decision not found"}
        }
        bad_limit = h.client.get("/v1/gateway/decisions", params={"limit": 0}, headers=h.headers)
        assert bad_limit.status_code == 400
        assert bad_limit.json()["error"]["code"] == "INVALID_REQUEST"


def test_empty_body_and_content_type_agnostic_json(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        empty = h.client.post("/v1/gateway/execute", content=b"", headers=h.headers)
        assert empty.status_code == 400
        assert empty.json()["error"]["code"] == "INVALID_JSON"
        prepared = h.prepare(dto("goal_feasibility"))
        raw = json.dumps(prepared["request"]).encode("utf-8")
        no_type = h.client.post("/v1/gateway/execute", content=raw, headers=h.headers)
        assert no_type.status_code == 200
        assert no_type.json()["state"] == "RESPONSE_VALIDATED"
