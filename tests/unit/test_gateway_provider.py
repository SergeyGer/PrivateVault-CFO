"""Provider adapter, fixed template, retry and circuit-breaker tests."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from test_gateway_support import Harness, base_dto, dto

from pvcfo.core.canonical import canonical_json
from pvcfo.gateway.provider import (
    BaseProvider,
    DeepSeekProvider,
    MockProvider,
    ProviderCall,
    ProviderConfigurationError,
    ProviderResult,
    _mock_chat_envelope,
    generate_mock_proposal,
)
from pvcfo.gateway.validation import (
    MAX_PROVIDER_BODY_BYTES,
    ProviderBodyError,
    build_provider_body,
    fixed_headers,
    load_cloud_proposal_schema,
    validate_cloud_proposal,
    validate_outbound_headers,
    validate_provider_body,
)


def test_mock_provider_generates_schema_valid_proposals_for_all_intents(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        schema = load_cloud_proposal_schema(h.settings)
        for intent in (
            "spending_summary",
            "recurring_payments",
            "liquidity_forecast",
            "goal_feasibility",
            "fx_exposure",
            "portfolio_scenario",
        ):
            value = base_dto(intent)
            proposal = generate_mock_proposal(value)
            assert proposal == generate_mock_proposal(value)
            assert validate_cloud_proposal(proposal, value, schema) == []
            if intent == "portfolio_scenario":
                assert proposal["proposal_type"] == "allocation_plan"
                allocations = proposal["allocations"]
                assert sum(item["pct"] for item in allocations) == 100
                risk = value["risk_profile"]
                max_conc = {"conservative": 50, "balanced": 60, "growth": 70}[risk]
                assert max(item["pct"] for item in allocations) <= max_conc
            else:
                assert proposal["proposal_type"] == "compare_scenarios"
                assert "allocations" not in proposal


def test_mock_provider_invalid_modes_are_schema_or_semantics_invalid(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        schema = load_cloud_proposal_schema(h.settings)
        provider = MockProvider(h.settings, h.clock)
        value = dto("portfolio_scenario")
        body = build_provider_body(value, model_id="mock-advisor-v1")
        call = ProviderCall(
            url="mock://mock-provider.local/v1/chat/completions",
            headers=provider.build_headers(),
            body_text=body,
            model_id="mock-advisor-v1",
            timeout_seconds=30,
        )
        for mode in ("invalid_schema", "invalid_ids", "invalid_allocation"):
            h.settings.mock_provider_mode = mode
            result = provider.call(call)
            assert result.outcome == "response"
            envelope = __import__("json").loads(result.response_body)
            content = __import__("json").loads(envelope["choices"][0]["message"]["content"])
            assert validate_cloud_proposal(content, value, schema) == ["INVALID_RESPONSE"]
        h.settings.mock_provider_mode = "valid"
        valid_result = provider.call(call)
        envelope = __import__("json").loads(valid_result.response_body)
        content = __import__("json").loads(envelope["choices"][0]["message"]["content"])
        assert validate_cloud_proposal(content, value, schema) == []


def test_fixed_provider_body_validation(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path):
        value = dto("goal_feasibility")
        body = build_provider_body(value, model_id="mock-advisor-v1")
        validate_provider_body(
            body, dto=value, model_id="mock-advisor-v1", allowed_models=["mock-advisor-v1"]
        )
        parsed = __import__("json").loads(body)
        assert parsed["messages"][1]["content"] == canonical_json(value)
        assert parsed["messages"][1]["content"].count(canonical_json(value)) == 1
        assert "run-" not in body
        assert "default" not in body

        with pytest.raises(ProviderBodyError):
            validate_provider_body(
                body, dto=value, model_id="mock-advisor-v1", allowed_models=["other-model"]
            )
        tampered = dict(parsed)
        tampered["extra"] = "field"
        with pytest.raises(ProviderBodyError):
            validate_provider_body(
                canonical_json(tampered),
                dto=value,
                model_id="mock-advisor-v1",
                allowed_models=["mock-advisor-v1"],
            )
        doubled = __import__("json").loads(body)
        doubled["messages"][1]["content"] = canonical_json(value) + canonical_json(value)
        with pytest.raises(ProviderBodyError):
            validate_provider_body(
                canonical_json(doubled),
                dto=value,
                model_id="mock-advisor-v1",
                allowed_models=["mock-advisor-v1"],
            )
        with pytest.raises(ProviderBodyError):
            validate_provider_body(
                body + " " * MAX_PROVIDER_BODY_BYTES,
                dto=value,
                model_id="mock-advisor-v1",
                allowed_models=["mock-advisor-v1"],
            )

        headers = fixed_headers("Bearer sk-secret")
        validate_outbound_headers(headers, forbidden_values=("run-abc",))
        bad_headers = {**headers, "X-Run-Id": "run-abc"}
        with pytest.raises(ProviderBodyError):
            validate_outbound_headers(bad_headers)
        with pytest.raises(ProviderBodyError):
            validate_outbound_headers(
                fixed_headers("Bearer sk-secret"), forbidden_values=("sk-secret",)
            )


def test_deepseek_fail_closed_without_live_or_key(monkeypatch, tmp_path):
    with Harness(
        monkeypatch,
        tmp_path,
        env={
            "PVC_FO_CLOUD_PROVIDER": "deepseek",
            "PVC_FO_LIVE_CLOUD_ENABLED": "false",
            "PVC_FO_DEEPSEEK_API_KEY": "sk-present-but-not-live",
        },
    ) as h:
        from pvcfo.privacy.policy import effective_provider

        assert effective_provider(h.settings) == "mock"
        provider = DeepSeekProvider(h.settings, h.clock)

        def _no_network(*args, **kwargs):
            raise AssertionError("DeepSeek must not open a network connection when disabled")

        monkeypatch.setattr("pvcfo.gateway.provider.httpx.Client", _no_network)
        call = ProviderCall(
            url="https://api.deepseek.com/chat/completions",
            headers=fixed_headers("Bearer sk-present-but-not-live"),
            body_text=build_provider_body(dto("goal_feasibility"), model_id="deepseek-chat"),
            model_id="deepseek-chat",
            timeout_seconds=30,
        )
        result = provider.call(call)
        assert result.outcome == "unavailable"
        assert result.reason_code == "PROVIDER_UNAVAILABLE"
        assert result.attempts == 2  # bounded retry for a transient failure
        assert result.retries == 1
        assert h.clock.sleeps == [0.5]


def test_deepseek_allowlisted_url_and_headers(monkeypatch, tmp_path):
    with Harness(
        monkeypatch,
        tmp_path,
        env={
            "PVC_FO_CLOUD_PROVIDER": "deepseek",
            "PVC_FO_LIVE_CLOUD_ENABLED": "true",
            "PVC_FO_DEEPSEEK_API_KEY": "sk-live-unit-test",
            "PVC_FO_CLOUD_BASE_URL": "https://api.deepseek.com",
        },
    ) as h:
        destination = h.bundle("strict_hybrid").destination("deepseek")
        assert destination is not None
        provider = DeepSeekProvider(h.settings, h.clock)
        assert provider.is_enabled() is True
        assert provider.build_url(destination) == "https://api.deepseek.com/chat/completions"
        headers = provider.build_headers()
        assert headers["Authorization"] == "Bearer sk-live-unit-test"
        assert set(headers.keys()) == {"Content-Type", "Accept", "User-Agent", "Authorization"}
        validate_outbound_headers(headers)

        original = h.settings.cloud_base_url
        for bad in (
            "https://evil.example",
            "http://api.deepseek.com",
            "https://api.deepseek.com/v1",
            "https://user:pass@api.deepseek.com",
            "https://api.deepseek.com?x=1",
        ):
            h.settings.cloud_base_url = bad
            with pytest.raises(ProviderConfigurationError):
                provider.build_url(destination)
        h.settings.cloud_base_url = original

        with pytest.raises(ProviderConfigurationError):
            provider.build_url({**destination, "path": "/../admin"})
        with pytest.raises(ProviderConfigurationError):
            provider.build_url({**destination, "host": "evil.example"})


class _FakeResponse:
    def __init__(self, status_code: int, content: bytes = b"") -> None:
        self.status_code = status_code
        self.content = content


class _FakeClient:
    def __init__(self, responses, kwargs, clients, calls) -> None:
        self.responses = responses
        self.kwargs = kwargs
        self.clients = clients
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def post(self, url, headers=None, content=None):
        self.calls.append({"url": url, "headers": headers, "content": content})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _install_fake_http(monkeypatch, responses):
    clients: list[_FakeClient] = []
    calls: list[dict] = []
    queue = list(responses)

    def factory(**kwargs):
        client = _FakeClient(queue, kwargs, clients, calls)
        clients.append(client)
        return client

    monkeypatch.setattr("pvcfo.gateway.provider.httpx.Client", factory)
    return clients, calls


def test_deepseek_http_mapping_retry_redirect_and_no_target_metadata(monkeypatch, tmp_path):
    with Harness(
        monkeypatch,
        tmp_path,
        env={
            "PVC_FO_CLOUD_PROVIDER": "deepseek",
            "PVC_FO_LIVE_CLOUD_ENABLED": "true",
            "PVC_FO_DEEPSEEK_API_KEY": "sk-live-unit-test",
            "PVC_FO_EGRESS_PROXY_URL": "http://127.0.0.1:8888",
        },
    ) as h:
        value = dto("goal_feasibility")
        body = build_provider_body(value, model_id="deepseek-chat")
        headers = fixed_headers("Bearer sk-live-unit-test")
        call = ProviderCall(
            url="https://api.deepseek.com/chat/completions",
            headers=headers,
            body_text=body,
            model_id="deepseek-chat",
            timeout_seconds=30,
        )

        clients, calls = _install_fake_http(
            monkeypatch,
            [_FakeResponse(429, b"slow down"), _FakeResponse(200, b'{"choices":[]}')],
        )
        provider = DeepSeekProvider(h.settings, h.clock)
        result = provider.call(call)
        assert result.outcome == "response"
        assert result.attempts == 2
        assert result.retries == 1
        assert h.clock.sleeps == [0.5]
        assert len(calls) == 2
        assert calls[0]["url"] == "https://api.deepseek.com/chat/completions"
        assert calls[0]["content"] == body.encode("utf-8")
        assert calls[0]["headers"] == headers
        assert clients[0].kwargs["follow_redirects"] is False
        assert clients[0].kwargs["timeout"] == 30.0
        assert clients[0].kwargs["proxy"] == "http://127.0.0.1:8888"
        for forbidden in (
            "run_id",
            "workspace_id",
            "profile_key",
            h.settings.gateway_service_token,
        ):
            assert forbidden not in calls[0]["content"].decode("utf-8")
            assert all(forbidden not in str(v) for v in calls[0]["headers"].values())

        h.clock.sleeps.clear()
        provider = DeepSeekProvider(h.settings, h.clock)
        _install_fake_http(
            monkeypatch, [_FakeResponse(500), _FakeResponse(500)]
        )
        result = provider.call(call)
        assert result.outcome == "server_error"
        assert result.reason_code == "PROVIDER_5XX"
        assert result.attempts == 2
        assert result.retries == 1

        h.clock.sleeps.clear()
        provider = DeepSeekProvider(h.settings, h.clock)
        _install_fake_http(monkeypatch, [_FakeResponse(400)])
        result = provider.call(call)
        assert result.outcome == "http_error"
        assert result.reason_code == "PROVIDER_ERROR"
        assert result.attempts == 1
        assert result.retries == 0
        assert h.clock.sleeps == []

        provider = DeepSeekProvider(h.settings, h.clock)
        _install_fake_http(monkeypatch, [_FakeResponse(302)])
        result = provider.call(call)
        assert result.outcome == "http_error"
        assert result.attempts == 1

        h.clock.sleeps.clear()
        provider = DeepSeekProvider(h.settings, h.clock)
        _install_fake_http(monkeypatch, [httpx.ReadTimeout("timeout"), httpx.ReadTimeout("timeout")])
        result = provider.call(call)
        assert result.outcome == "timeout"
        assert result.reason_code == "PROVIDER_TIMEOUT"
        assert result.attempts == 2
        assert result.retries == 1


class _FlakyProvider(BaseProvider):
    """Injected fake provider: deterministic outcome script, no network."""

    name = "mock"

    def __init__(self, settings, clock, outcomes, response_body: bytes):
        super().__init__(settings, clock)
        self.outcomes = list(outcomes)
        self.response_body = response_body
        self.sent = 0

    def build_url(self, destination):
        return "mock://mock-provider.local/v1/chat/completions"

    def build_headers(self):
        return fixed_headers("Bearer injected-fake")

    def _send_once(self, call):
        self.sent += 1
        outcome = self.outcomes.pop(0) if self.outcomes else "unavailable"
        if outcome == "response":
            return ProviderResult(outcome="response", status_code=200, response_body=self.response_body)
        return ProviderResult(outcome=outcome)


def test_injected_fake_provider_and_clock_retry_circuit_recovery(monkeypatch, tmp_path):
    value = dto("goal_feasibility")
    proposal = generate_mock_proposal(value)
    response_body = canonical_json(
        _mock_chat_envelope(proposal, "mock-advisor-v1")
    ).encode("utf-8")
    flaky = _FlakyProvider(
        settings=None,
        clock=None,
        outcomes=["timeout"] * 6 + ["response", "response"],
        response_body=response_body,
    )
    with Harness(monkeypatch, tmp_path, providers={"mock": flaky}) as h:
        flaky.settings = h.settings
        flaky.clock = h.clock
        prepared = h.prepare(value)
        base = prepared["request"]
        for index in range(3):
            body = h.post_execute({**base, "run_id": f"run-flaky-{index}"}).json()
            assert body["state"] == "DEGRADED_LOCAL"
            assert body["reasons"] == ["PROVIDER_TIMEOUT"]
            assert body["provider_attempts"] == 2
            assert body["retries"] == 1
            if index == 2:
                assert body["circuit_open"] is True
        assert h.clock.sleeps == [0.5, 0.5, 0.5]
        sent_before_open = flaky.sent
        open_body = h.post_execute({**base, "run_id": "run-flaky-open"}).json()
        assert open_body["state"] == "DEGRADED_LOCAL"
        assert open_body["reasons"] == ["CIRCUIT_OPEN"]
        assert open_body["provider_attempts"] == 0
        assert flaky.sent == sent_before_open

        h.clock.advance(timedelta(seconds=61))
        recovered = h.post_execute({**base, "run_id": "run-flaky-recovered"}).json()
        assert recovered["state"] == "RESPONSE_VALIDATED", recovered
        assert recovered["circuit_open"] is False
        assert recovered["proposal"] == proposal
        assert flaky.sent == sent_before_open + 1
        again = h.post_execute({**base, "run_id": "run-flaky-again"}).json()
        assert again["state"] == "RESPONSE_VALIDATED"
        assert again["disclosure"]["reused"] is True
