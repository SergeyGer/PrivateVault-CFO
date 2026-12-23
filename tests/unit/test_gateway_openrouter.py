"""OpenRouter adapter tests: routing, ZDR, structured outputs and fail-closed."""

from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select
from test_gateway_support import FakeClock, Harness, dto

from pvcfo.config import Settings
from pvcfo.core.canonical import canonical_json
from pvcfo.gateway import store
from pvcfo.gateway.provider import (
    OpenRouterProvider,
    ProviderCall,
    ProviderConfigurationError,
    generate_mock_proposal,
    openrouter_preflight,
    resolve_openrouter_config,
)
from pvcfo.gateway.store import PolicyEvent
from pvcfo.gateway.validation import (
    SYSTEM_PROMPT,
    build_provider_body,
    load_cloud_proposal_schema,
    strict_cloud_proposal_schema,
)


def _openrouter_settings(**overrides):
    values = {
        "cloud_provider": "openrouter",
        "live_cloud_enabled": True,
        "openrouter_api_key": "sk-or-unit-test",
        "cloud_model": "openai/gpt-4.1-mini",
        "openrouter_model_allowlist": "openai/gpt-4.1-mini",
        "openrouter_provider_allowlist": "azure",
        "openrouter_zdr": True,
        "openrouter_data_collection": "deny",
        "openrouter_safety_retention": False,
        "openrouter_structured_outputs": True,
        "openrouter_base_url": "https://openrouter.ai/api/v1",
    }
    values.update(overrides)
    return Settings(**values)


def _openrouter_env(**overrides):
    values = {
        "PVC_FO_CLOUD_PROVIDER": "openrouter",
        "PVC_FO_LIVE_CLOUD_ENABLED": "true",
        "PVC_FO_OPENROUTER_API_KEY": "sk-or-unit-secret",
        "PVC_FO_CLOUD_MODEL": "openai/gpt-4.1-mini",
        "PVC_FO_OPENROUTER_MODEL_ALLOWLIST": "openai/gpt-4.1-mini",
        "PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST": "azure",
        "PVC_FO_OPENROUTER_ZDR": "true",
        "PVC_FO_OPENROUTER_DATA_COLLECTION": "deny",
        "PVC_FO_OPENROUTER_SAFETY_RETENTION": "false",
        "PVC_FO_OPENROUTER_STRUCTURED_OUTPUTS": "true",
        "PVC_FO_OPENROUTER_BASE_URL": "https://openrouter.ai/api/v1",
        "PVC_FO_OPENROUTER_PRICING": json.dumps(
            {"openai/gpt-4.1-mini": {"prompt": 0.4, "completion": 1.6}}
        ),
    }
    values.update(overrides)
    return values


def _response_body(value: dict, *, reported_cost: float | None = 0.00123) -> dict:
    proposal = generate_mock_proposal(value)
    usage = {"prompt_tokens": 123, "completion_tokens": 45, "total_tokens": 168}
    if reported_cost is not None:
        usage["cost"] = reported_cost
    return {
        "id": "chatcmpl-openrouter-test",
        "object": "chat.completion",
        "created": 0,
        "model": "openai/gpt-4.1-mini",
        "provider": "Azure",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": canonical_json(proposal)},
                "finish_reason": "stop",
            }
        ],
        "usage": usage,
    }


def _inject_openrouter_provider(h: Harness, handler) -> list[httpx.Request]:
    captured: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return handler(request)

    h.app.state.service.providers["openrouter"] = OpenRouterProvider(
        h.settings, h.clock, transport=httpx.MockTransport(wrapped)
    )
    return captured


def test_openrouter_config_rejects_unsafe_or_incomplete_settings():
    config = resolve_openrouter_config(_openrouter_settings())
    assert config.model == "openai/gpt-4.1-mini"
    assert config.provider_allowlist == ("azure",)
    assert config.zdr is True
    assert config.data_collection == "deny"
    assert config.safety_retention is False
    assert config.audit_dict()["provider_routing"] == {
        "only": ["azure"],
        "zdr": True,
        "data_collection": "deny",
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    assert resolve_openrouter_config(
        _openrouter_settings(openrouter_prompt_logging=True)
    ).audit_dict()["prompt_logging"] is True

    invalid = [
        {"openrouter_safety_retention": True},
        {"openrouter_zdr": False},
        {"openrouter_data_collection": "allow"},
        {"openrouter_model_allowlist": ""},
        {"openrouter_model_allowlist": "openai/gpt-4.1-mini,"},
        {"openrouter_provider_allowlist": ""},
        {"openrouter_provider_allowlist": "not-a-provider"},
        {"openrouter_provider_allowlist": "google"},
        {"openrouter_provider_allowlist": "google-vertex"},
        {"openrouter_provider_allowlist": "google,azure"},
        {"openrouter_provider_allowlist": "vertex"},
        {"cloud_model": "openai/gpt-4.1"},
        {"cloud_model": "deepseek/deepseek-chat"},
        {"openrouter_model_allowlist": "deepseek/deepseek-chat"},
        {"openrouter_base_url": "http://openrouter.ai/api/v1"},
        {"openrouter_base_url": "https://evil.example/api/v1"},
        {"openrouter_base_url": "https://openrouter.ai/v1"},
    ]
    for overrides in invalid:
        with pytest.raises(ProviderConfigurationError):
            resolve_openrouter_config(_openrouter_settings(**overrides))


def test_openrouter_preflight_uses_public_metadata_only_when_called():
    settings = _openrouter_settings()
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "data": {
                    "id": "openai/gpt-4.1-mini",
                    "endpoints": [
                        {
                            "provider_name": "Azure",
                            "tag": "azure",
                            "supported_parameters": [
                                "response_format",
                                "structured_outputs",
                            ],
                        }
                    ],
                }
            },
        )

    report = openrouter_preflight(
        settings, transport=httpx.MockTransport(handler)
    )
    assert report["ok"] is True
    assert report["models"]["openai/gpt-4.1-mini"]["available"] is True
    assert report["models"]["openai/gpt-4.1-mini"]["structured_outputs_supported"] is True
    assert requested == [
        "https://openrouter.ai/api/v1/models/openai/gpt-4.1-mini/endpoints"
    ]


def test_openrouter_body_structured_and_json_object_variants():
    value = dto("goal_feasibility")
    structured = json.loads(
        build_provider_body(
            value,
            model_id="openai/gpt-4.1-mini",
            provider="openrouter",
            openrouter_provider_allowlist=("azure",),
            structured_outputs=True,
            proposal_schema=load_cloud_proposal_schema(_openrouter_settings()),
        )
    )
    assert structured["response_format"]["type"] == "json_schema"
    assert structured["response_format"]["json_schema"]["strict"] is True
    assert structured["response_format"]["json_schema"]["name"] == "pvcfo_cloud_proposal"
    assert structured["provider"] == {
        "only": ["azure"],
        "zdr": True,
        "data_collection": "deny",
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    assert "models" not in structured
    assert "prompt_logging" not in structured

    simple = json.loads(
        build_provider_body(
            value,
            model_id="openai/gpt-4.1-mini",
            provider="openrouter",
            openrouter_provider_allowlist=("azure",),
            structured_outputs=False,
        )
    )
    assert simple["response_format"] == {"type": "json_object"}


def test_openrouter_service_sends_fixed_body_and_audits_response(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path, env=_openrouter_env()) as h:
        value = dto("goal_feasibility")
        captured = _inject_openrouter_provider(
            h, lambda _request: httpx.Response(200, json=_response_body(value))
        )
        prepared = h.prepare(value, claims_overrides={"destination_id": "openrouter"})
        response = h.post_execute(prepared["request"])
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["state"] == "RESPONSE_VALIDATED", body
        assert body["provider"] == "openrouter"
        assert body["model_id"] == "openai/gpt-4.1-mini"
        assert body["actual_provider"] == "Azure"
        assert body["actual_model"] == "openai/gpt-4.1-mini"

        assert len(captured) == 1
        request = captured[0]
        assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer sk-or-unit-secret"
        outbound = json.loads(request.content)
        assert outbound["model"] == "openai/gpt-4.1-mini"
        assert outbound["messages"][0] == {"role": "system", "content": SYSTEM_PROMPT}
        assert outbound["messages"][1] == {"role": "user", "content": canonical_json(value)}
        assert outbound["provider"] == {
            "only": ["azure"],
            "zdr": True,
            "data_collection": "deny",
            "allow_fallbacks": False,
            "require_parameters": True,
        }
        assert "models" not in outbound
        assert "models" not in outbound["provider"]
        schema = strict_cloud_proposal_schema(load_cloud_proposal_schema(h.settings))
        assert outbound["response_format"] == {
            "type": "json_schema",
            "json_schema": {
                "name": "pvcfo_cloud_proposal",
                "strict": True,
                "schema": schema,
            },
        }
        serialized = json.dumps(outbound["response_format"]["json_schema"]["schema"])
        for unsupported in (
            "minItems",
            "maxItems",
            "uniqueItems",
            "if",
            "then",
            "else",
            "allOf",
            "minimum",
            "maximum",
        ):
            assert unsupported not in serialized
        assert schema["type"] == "object"
        assert "anyOf" not in schema
        assert "allocations" not in schema["properties"]
        portfolio_schema = strict_cloud_proposal_schema(
            load_cloud_proposal_schema(h.settings), intent="portfolio_scenario"
        )
        assert portfolio_schema["type"] == "object"
        assert "allocations" in portfolio_schema["properties"]
        body_text = request.content.decode("utf-8")
        for forbidden in (
            prepared["request"]["run_id"],
            prepared["request"]["workspace_id"],
            "profile_key",
            h.settings.gateway_service_token,
            h.settings.consent_secret,
            "sk-or-unit-secret",
        ):
            assert forbidden not in body_text

        usage = body["usage"]
        assert usage["prompt_tokens"] == 123
        assert usage["completion_tokens"] == 45
        assert usage["total_tokens"] == 168
        assert usage["cost_reported_usd"] == pytest.approx(0.00123)
        assert usage["cost_computed_usd"] == pytest.approx(
            (123 * 0.4 + 45 * 1.6) / 1_000_000
        )
        assert body["cost"]["source"] == "usage.cost"
        assert body["cost"]["reported_usd"] == pytest.approx(0.00123)
        assert body["cost"]["computed_usd"] == pytest.approx(
            (123 * 0.4 + 45 * 1.6) / 1_000_000
        )
        assert body["usage"]["cost_usd"] == pytest.approx(0.00123)
        model_config = body["model_config"]
        assert model_config["provider_routing"]["only"] == ["azure"]
        assert model_config["provider_routing"]["zdr"] is True
        assert model_config["provider_routing"]["data_collection"] == "deny"
        assert model_config["safety_retention"] is False
        assert model_config["prompt_logging"] is False
        assert body["request_body_sha256"]

        # Persisted in gateway decision, audit chain and list/detail API views.
        run_id = prepared["request"]["run_id"]
        detail = h.get_decision(run_id).json()
        assert detail["decision"]["provider_audit"]["usage"]["total_tokens"] == 168
        items = h.list_decisions().json()["items"]
        assert items[0]["provider_audit"]["actual_provider"] == "Azure"
        with store.gateway_session_scope(h.settings) as session:
            events = list(
                session.scalars(
                    select(PolicyEvent).where(PolicyEvent.event_type == "decision")
                ).all()
            )
            assert events[-1].payload["provider_audit"]["cost"]["total_usd"] == pytest.approx(
                0.00123
            )

        # Capture is redacted and contains no credential or request metadata.
        capture_text = (h.settings.capture_path / f"{run_id}.json").read_text(
            encoding="utf-8"
        )
        capture = json.loads(capture_text)
        assert capture["headers"]["Authorization"] == "***REDACTED***"
        assert "sk-or-unit-secret" not in capture_text
        assert run_id not in capture["body_raw"]
        assert "workspace_id" not in capture["body_raw"]


def test_openrouter_invalid_2xx_is_not_retried(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path, env=_openrouter_env()) as h:
        value = dto("goal_feasibility")
        captured = _inject_openrouter_provider(
            h, lambda _request: httpx.Response(200, json={"choices": []})
        )
        prepared = h.prepare(value, claims_overrides={"destination_id": "openrouter"})
        body = h.post_execute(prepared["request"]).json()
        assert body["state"] == "REJECTED_RESPONSE"
        assert body["provider_attempts"] == 1
        assert body["retries"] == 0
        assert len(captured) == 1


def test_openrouter_retry_and_circuit_breaker_on_transport_failures():
    settings = _openrouter_settings(
        cloud_max_retries=1,
        cloud_backoff_seconds=0.5,
        circuit_breaker_failures=2,
        circuit_breaker_reset_seconds=60,
    )
    transport = httpx.MockTransport(
        lambda _request: (_ for _ in ()).throw(httpx.ConnectError("transport failure"))
    )
    provider = OpenRouterProvider(settings, FakeClock(), transport=transport)
    value = dto("goal_feasibility")
    call = ProviderCall(
        url="https://openrouter.ai/api/v1/chat/completions",
        headers=provider.build_headers(),
        body_text=build_provider_body(
            value,
            model_id="openai/gpt-4.1-mini",
            provider="openrouter",
            openrouter_provider_allowlist=("azure",),
            structured_outputs=True,
        ),
        model_id="openai/gpt-4.1-mini",
        timeout_seconds=30,
    )
    first = provider.call(call)
    assert first.outcome == "unavailable"
    assert first.attempts == 2
    assert first.retries == 1
    assert first.circuit_open is False

    second = provider.call(call)
    assert second.outcome == "unavailable"
    assert second.circuit_open is True

    third = provider.call(call)
    assert third.outcome == "circuit_open"
    assert third.attempts == 0
    assert third.circuit_open is True


@pytest.mark.parametrize(
    ("env_overrides", "expected_reason"),
    [
        ({"PVC_FO_OPENROUTER_API_KEY": ""}, "DESTINATION_NOT_CONFIGURED"),
        ({"PVC_FO_LIVE_CLOUD_ENABLED": "false"}, "DESTINATION_NOT_CONFIGURED"),
        ({"PVC_FO_OPENROUTER_SAFETY_RETENTION": "true"}, "PROVIDER_CONFIG_INVALID"),
        (
            {
                "PVC_FO_CLOUD_MODEL": "openai/gpt-4.1",
                "PVC_FO_OPENROUTER_MODEL_ALLOWLIST": "openai/gpt-4.1-mini",
            },
            "PROVIDER_CONFIG_INVALID",
        ),
        (
            {"PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST": "google"},
            "PROVIDER_CONFIG_INVALID",
        ),
        (
            {"PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST": "not-a-provider"},
            "PROVIDER_CONFIG_INVALID",
        ),
    ],
)
def test_openrouter_fail_closed_without_http(monkeypatch, tmp_path, env_overrides, expected_reason):
    with Harness(monkeypatch, tmp_path, env=_openrouter_env(**env_overrides)) as h:
        value = dto("goal_feasibility")
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            raise AssertionError("OpenRouter must not be called when fail-closed")

        h.app.state.service.providers["openrouter"] = OpenRouterProvider(
            h.settings, h.clock, transport=httpx.MockTransport(handler)
        )
        prepared = h.prepare(value, claims_overrides={"destination_id": "openrouter"})
        body = h.post_execute(prepared["request"]).json()
        assert body["state"] == "DENIED"
        assert expected_reason in body["reasons"]
        assert body["provider_attempts"] == 0
        assert captured == []
