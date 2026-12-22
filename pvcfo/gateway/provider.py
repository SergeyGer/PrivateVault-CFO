"""Provider adapters for the Financial Privacy Gateway.

Two adapters exist:

* ``MockProvider`` — deterministic, offline, fixed-template proposals derived
  only from the canonical DTO received in the serialized request body.  Test
  modes force invalid responses / transient failures.
* ``DeepSeekProvider`` — OpenAI-compatible chat completions against the
  allowlisted destination URL derived from policy host/path and
  ``cloud_base_url``.  Fail closed unless live cloud is explicitly enabled.

Both adapters share bounded retry + circuit-breaker behaviour.  The actual
provider body and headers are built and validated by the service; the adapter
never adds metadata such as run id, workspace or user identifiers.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from pvcfo.config import Settings
from pvcfo.core.canonical import canonical_json
from pvcfo.gateway.clock import Clock, SystemClock
from pvcfo.gateway.validation import (
    fixed_headers,
)

MOCK_MODES = {
    "valid",
    "invalid_allocation",
    "invalid_schema",
    "invalid_ids",
    "invalid_response",
    "timeout",
    "unavailable",
    "rate_limit",
    "bad_json",
}


class ProviderConfigurationError(ValueError):
    """Provider/destination configuration is not allowlisted or incomplete."""


@dataclass
class ProviderCall:
    url: str
    headers: dict[str, str]
    body_text: str
    model_id: str
    timeout_seconds: float


@dataclass
class ProviderResult:
    outcome: str = "response"  # response|timeout|unavailable|rate_limited|server_error|http_error|circuit_open
    status_code: int | None = None
    response_body: bytes | None = None
    attempts: int = 0
    retries: int = 0
    latency_ms: int = 0
    circuit_open: bool = False
    reason_code: str | None = None


_TRANSIENT_OUTCOMES = {"timeout", "unavailable", "rate_limited", "server_error"}
_OUTCOME_REASONS = {
    "timeout": "PROVIDER_TIMEOUT",
    "unavailable": "PROVIDER_UNAVAILABLE",
    "rate_limited": "PROVIDER_RATE_LIMITED",
    "server_error": "PROVIDER_5XX",
    "http_error": "PROVIDER_ERROR",
    "circuit_open": "CIRCUIT_OPEN",
}


class BaseProvider(ABC):
    """Common retry + circuit breaker around a single provider send."""

    name = "base"

    def __init__(self, settings: Settings, clock: Clock | None = None) -> None:
        self.settings = settings
        self.clock = clock or SystemClock()
        self._failure_count = 0
        self._open_until: float | None = None

    @abstractmethod
    def build_url(self, destination: dict[str, Any]) -> str:  # pragma: no cover
        raise NotImplementedError

    @abstractmethod
    def build_headers(self) -> dict[str, str]:  # pragma: no cover
        raise NotImplementedError

    @abstractmethod
    def _send_once(self, call: ProviderCall) -> ProviderResult:  # pragma: no cover
        raise NotImplementedError

    # -- circuit breaker -------------------------------------------------
    def is_circuit_open(self) -> bool:
        if self._open_until is None:
            return False
        return self.clock.monotonic() < self._open_until

    def reset_circuit(self) -> None:
        self._failure_count = 0
        self._open_until = None

    def _max_retries(self) -> int:
        try:
            configured = int(getattr(self.settings, "cloud_max_retries", 1))
        except (TypeError, ValueError):
            configured = 1
        return max(0, min(configured, 1))

    def _backoff_seconds(self) -> float:
        try:
            return max(0.0, float(getattr(self.settings, "cloud_backoff_seconds", 0.5)))
        except (TypeError, ValueError):
            return 0.5

    def _failure_threshold(self) -> int:
        try:
            return max(1, int(getattr(self.settings, "circuit_breaker_failures", 3)))
        except (TypeError, ValueError):
            return 3

    def _reset_seconds(self) -> float:
        try:
            return max(0.0, float(getattr(self.settings, "circuit_breaker_reset_seconds", 60.0)))
        except (TypeError, ValueError):
            return 60.0

    def call(self, call: ProviderCall) -> ProviderResult:
        if self.is_circuit_open():
            return ProviderResult(
                outcome="circuit_open",
                attempts=0,
                retries=0,
                latency_ms=0,
                circuit_open=True,
                reason_code="CIRCUIT_OPEN",
            )
        if self._open_until is not None:
            # Reset window elapsed: allow one probe; a failure re-opens it.
            self._open_until = None
        max_retries = self._max_retries()
        backoff = self._backoff_seconds()
        started = self.clock.monotonic()
        attempts = 0
        retries = 0
        result = ProviderResult()
        while True:
            attempts += 1
            result = self._send_once(call)
            result.attempts = attempts
            result.retries = retries
            if result.outcome in _TRANSIENT_OUTCOMES and retries < max_retries:
                retries += 1
                if backoff > 0:
                    self.clock.sleep(backoff)
                continue
            break
        result.latency_ms = int(max(0.0, self.clock.monotonic() - started) * 1000)
        if result.reason_code is None:
            result.reason_code = _OUTCOME_REASONS.get(result.outcome)
        if result.outcome in _TRANSIENT_OUTCOMES:
            self._failure_count += 1
            if self._failure_count >= self._failure_threshold():
                self._open_until = self.clock.monotonic() + self._reset_seconds()
                result.circuit_open = True
            else:
                result.circuit_open = False
        elif result.outcome in {"response", "http_error"}:
            # The provider answered; it is reachable.  Only transport-level
            # failures count toward the circuit.
            self._failure_count = 0
            self._open_until = None
            result.circuit_open = False
        return result


# ---------------------------------------------------------------------------
# Deterministic offline mock provider
# ---------------------------------------------------------------------------


def _mock_allocations(risk_profile: str, liquidity_band: str) -> list[dict[str, Any]]:
    base = {
        "conservative": (40, 35, 20, 5),
        "balanced": (25, 30, 40, 5),
        "growth": (15, 20, 60, 5),
    }.get(risk_profile, (40, 35, 20, 5))
    base_cash, base_bonds, base_equity, base_other = base
    min_cash = {
        "lt_1_month": 50,
        "1_to_3_months": 35,
        "3_to_6_months": 25,
        "6_to_12_months": 15,
        "gt_12_months": 10,
        "non_positive": 50,
        "unknown": 50,
    }.get(liquidity_band, 50)
    cash = max(base_cash, min_cash)
    noncash = 100 - cash
    base_noncash = base_bonds + base_equity + base_other
    if noncash != base_noncash:
        bonds = int(round(noncash * base_bonds / base_noncash))
        equity = int(round(noncash * base_equity / base_noncash))
        other = noncash - bonds - equity
    else:
        bonds, equity, other = base_bonds, base_equity, base_other
    return [
        {"asset_class": "CASH", "pct": cash},
        {"asset_class": "BONDS", "pct": bonds},
        {"asset_class": "EQUITY", "pct": equity},
        {"asset_class": "OTHER", "pct": other},
    ]


def _mock_scenario_ids(dto: dict[str, Any], default: list[str]) -> list[str]:
    supplied = dto.get("scenario_ids")
    if isinstance(supplied, list) and supplied:
        return list(supplied[:4])
    return list(default)


def _mock_reason_codes(dto: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if dto.get("liquidity_runway_band") in {
        "non_positive",
        "lt_1_month",
        "1_to_3_months",
    }:
        reasons.append("LIQUIDITY_RISK")
    if dto.get("goal_share_band") not in {None, "gte_100_pct", "not_applicable", "unknown"}:
        reasons.append("GOAL_OFF_TRACK")
    if dto.get("spending_pace_band") in {"above", "well_above"}:
        reasons.append("SPENDING_DRIFT")
    if dto.get("recurring_share_band") in {"40_to_60_pct", "60_plus_pct"}:
        reasons.append("SUBSCRIPTION_DRIFT")
    if dto.get("fx_exposure_band") not in {None, "none", "unknown"}:
        reasons.append("FX_CONCENTRATION")
    if dto.get("concentration_band") in {"60_to_80_pct", "gte_80_pct"}:
        reasons.append("PORTFOLIO_CONCENTRATION")
    if (dto.get("market_context") or {}).get("rate_regime") == "high":
        reasons.append("RATE_SENSITIVITY")
    if any(
        value == "unknown"
        for value in dto.values()
        if isinstance(value, str)
    ):
        reasons.append("DATA_INSUFFICIENT")
    if not reasons:
        reasons.append("NO_ACTION_NEEDED")
    return reasons[:2]


def generate_mock_proposal(dto: dict[str, Any]) -> dict[str, Any]:
    """Build a deterministic, schema-valid proposal for any supported intent."""
    intent = dto.get("intent")
    risk = str(dto.get("risk_profile") or "conservative")
    band = str(dto.get("liquidity_runway_band") or "unknown")
    if intent == "portfolio_scenario":
        proposal_type = "allocation_plan"
        scenarios = _mock_scenario_ids(dto, ["BASE", "STRESS"])
        actions = ["REBALANCE_PORTFOLIO"]
    else:
        proposal_type = "compare_scenarios"
        defaults = {
            "spending_summary": ["BASE", "EXPENSE_SHOCK"],
            "recurring_payments": ["BASE", "EXPENSE_SHOCK"],
            "liquidity_forecast": ["BASE", "INCOME_SHOCK"],
            "goal_feasibility": ["BASE", "INCOME_SHOCK"],
            "fx_exposure": ["BASE", "FX_SHOCK"],
        }.get(str(intent), ["BASE"])
        scenarios = _mock_scenario_ids(dto, defaults)

    if intent == "spending_summary":
        if dto.get("spending_pace_band") in {"above", "well_above"} or dto.get(
            "net_savings_band"
        ) in {"negative", "near_zero"}:
            actions = ["REDUCE_DISCRETIONARY"]
        else:
            actions = ["MAINTAIN_PLAN"]
    elif intent == "recurring_payments":
        if dto.get("recurring_share_band") in {"25_to_40_pct", "40_to_60_pct", "60_plus_pct"}:
            actions = ["REVIEW_SUBSCRIPTIONS"]
        else:
            actions = ["MAINTAIN_PLAN"]
    elif intent == "liquidity_forecast":
        if band in {"non_positive", "lt_1_month", "1_to_3_months"}:
            actions = ["INCREASE_RESERVE"]
        elif dto.get("net_savings_band") in {"negative", "near_zero"}:
            actions = ["REDUCE_DISCRETIONARY"]
        else:
            actions = ["MAINTAIN_PLAN"]
    elif intent == "goal_feasibility":
        if dto.get("goal_share_band") == "gte_100_pct":
            actions = ["MAINTAIN_PLAN"]
        elif band in {"non_positive", "lt_1_month"}:
            actions = ["INCREASE_RESERVE", "SET_GOAL_CONTRIBUTION"]
        else:
            actions = ["SET_GOAL_CONTRIBUTION"]
    elif intent == "fx_exposure":
        if dto.get("fx_exposure_band") not in {"none", "unknown", None}:
            actions = ["HEDGE_FX"]
        else:
            actions = ["MAINTAIN_PLAN"]

    uncertain = any(
        value == "unknown"
        for value in dto.values()
        if isinstance(value, str)
    ) or any(
        value == "unknown"
        for nested in dto.values()
        if isinstance(nested, dict)
        for value in nested.values()
        if isinstance(value, str)
    )
    if uncertain:
        uncertainty = "high"
    elif band in {"non_positive", "lt_1_month", "1_to_3_months"}:
        uncertainty = "medium"
    else:
        uncertainty = "low"

    proposal: dict[str, Any] = {
        "schema_version": "1.0",
        "proposal_type": proposal_type,
        "scenario_ids": scenarios,
        "candidate_actions": actions,
        "reason_codes": _mock_reason_codes(dto),
        "uncertainty": uncertainty,
    }
    if proposal_type == "allocation_plan":
        proposal["allocations"] = _mock_allocations(risk, band)
    return proposal


def _mock_chat_envelope(proposal: dict[str, Any], model_id: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-mock",
        "object": "chat.completion",
        "created": 0,
        "model": model_id,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": canonical_json(proposal)},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def _response_body(payload: Any, model_id: str) -> bytes:
    return canonical_json(_mock_chat_envelope(payload, model_id)).encode("utf-8")


class MockProvider(BaseProvider):
    name = "mock"

    def build_url(self, destination: dict[str, Any]) -> str:
        host = str(destination.get("host") or "")
        path = str(destination.get("path") or "")
        if (
            not host
            or not path.startswith("/")
            or any(token in host for token in ("/", "?", "#", "@", " ", "\\"))
            or ".." in path
            or "?" in path
            or "#" in path
            or "\\" in path
        ):
            raise ProviderConfigurationError("Mock destination is malformed")
        return f"mock://{host}{path}"

    def build_headers(self) -> dict[str, str]:
        return fixed_headers("Bearer mock-replay")

    def _send_once(self, call: ProviderCall) -> ProviderResult:
        mode = str(getattr(self.settings, "mock_provider_mode", "valid") or "valid").strip().lower()
        if mode not in MOCK_MODES:
            mode = "invalid_response"
        if mode == "timeout":
            return ProviderResult(outcome="timeout", reason_code="PROVIDER_TIMEOUT")
        if mode == "unavailable":
            return ProviderResult(outcome="unavailable", reason_code="PROVIDER_UNAVAILABLE")
        if mode == "rate_limit":
            return ProviderResult(
                outcome="rate_limited", status_code=429, reason_code="PROVIDER_RATE_LIMITED"
            )
        if mode == "bad_json":
            return ProviderResult(
                outcome="response", status_code=200, response_body=b"not-json{"
            )
        if mode == "invalid_response":
            return ProviderResult(
                outcome="response",
                status_code=200,
                response_body=canonical_json({"unexpected": "shape"}).encode("utf-8"),
            )
        try:
            request_body = json.loads(call.body_text)
            dto = json.loads(request_body["messages"][1]["content"])
            model_id = str(request_body.get("model") or call.model_id)
        except Exception:  # noqa: BLE001 - malformed template is a server-side failure
            return ProviderResult(outcome="http_error", status_code=400, reason_code="PROVIDER_ERROR")
        if mode == "invalid_schema":
            proposal = {
                "schema_version": "1.0",
                "proposal_type": "compare_scenarios",
                "scenario_ids": ["BASE"],
                "candidate_actions": ["MAINTAIN_PLAN"],
            }
            return ProviderResult(
                outcome="response", status_code=200, response_body=_response_body(proposal, model_id)
            )
        if mode == "invalid_ids":
            proposal = {
                "schema_version": "1.0",
                "proposal_type": "compare_scenarios",
                "scenario_ids": ["BASE", "NOT_A_SCENARIO"],
                "candidate_actions": ["NOT_AN_ACTION"],
                "reason_codes": ["NOT_A_REASON"],
                "uncertainty": "low",
            }
            return ProviderResult(
                outcome="response", status_code=200, response_body=_response_body(proposal, model_id)
            )
        if mode == "invalid_allocation":
            proposal = {
                "schema_version": "1.0",
                "proposal_type": "allocation_plan",
                "scenario_ids": ["BASE"],
                "candidate_actions": ["REBALANCE_PORTFOLIO"],
                "reason_codes": ["PORTFOLIO_CONCENTRATION"],
                "uncertainty": "medium",
                "allocations": [
                    {"asset_class": "CASH", "pct": 0},
                    {"asset_class": "BONDS", "pct": 40},
                    {"asset_class": "EQUITY", "pct": 50},
                ],
            }
            return ProviderResult(
                outcome="response", status_code=200, response_body=_response_body(proposal, model_id)
            )
        proposal = generate_mock_proposal(dto)
        return ProviderResult(
            outcome="response", status_code=200, response_body=_response_body(proposal, model_id)
        )


# ---------------------------------------------------------------------------
# Live DeepSeek (OpenAI-compatible) provider
# ---------------------------------------------------------------------------


class DeepSeekProvider(BaseProvider):
    name = "deepseek"

    def is_enabled(self) -> bool:
        settings = self.settings
        return bool(
            settings.cloud_provider == "deepseek"
            and settings.live_cloud_enabled
            and settings.deepseek_api_key
        )

    def build_url(self, destination: dict[str, Any]) -> str:
        configured_host = str(destination.get("host") or "")
        configured_path = str(destination.get("path") or "")
        if (
            not configured_host
            or not configured_path.startswith("/")
            or ".." in configured_path
            or any(token in configured_path for token in ("?", "#", "\\", " "))
            or any(token in configured_host for token in ("/", "@", " ", "\\"))
        ):
            raise ProviderConfigurationError("DeepSeek destination is malformed")
        base = str(getattr(self.settings, "cloud_base_url", "") or "").strip()
        try:
            parsed = urlsplit(base)
        except ValueError as exc:
            raise ProviderConfigurationError("cloud_base_url is invalid") from exc
        if parsed.scheme != "https":
            raise ProviderConfigurationError("cloud_base_url must use https")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ProviderConfigurationError("cloud_base_url must be a bare allowlisted origin")
        if parsed.path not in {"", "/"}:
            raise ProviderConfigurationError("cloud_base_url must not include a path prefix")
        if (parsed.hostname or "").lower() != configured_host.lower():
            raise ProviderConfigurationError("cloud_base_url host is not allowlisted")
        if parsed.port not in {None, 443}:
            raise ProviderConfigurationError("cloud_base_url port is not allowlisted")
        return f"https://{configured_host}{configured_path}"

    def build_headers(self) -> dict[str, str]:
        key = str(getattr(self.settings, "deepseek_api_key", "") or "")
        if not key:
            raise ProviderConfigurationError("DeepSeek API key is not configured")
        return fixed_headers(f"Bearer {key}")

    def _send_once(self, call: ProviderCall) -> ProviderResult:
        if not self.is_enabled():
            return ProviderResult(outcome="unavailable", reason_code="PROVIDER_UNAVAILABLE")
        proxy = str(
            getattr(self.settings, "egress_proxy_url", "")
            or getattr(self.settings, "provider_http_proxy", "")
            or ""
        )
        client_kwargs: dict[str, Any] = {
            "timeout": float(call.timeout_seconds),
            "follow_redirects": False,
        }
        if proxy:
            client_kwargs["proxy"] = proxy
        try:
            with httpx.Client(**client_kwargs) as client:
                response = client.post(
                    call.url,
                    headers=call.headers,
                    content=call.body_text.encode("utf-8"),
                )
        except httpx.TimeoutException:
            return ProviderResult(outcome="timeout", reason_code="PROVIDER_TIMEOUT")
        except (httpx.TransportError, OSError):
            return ProviderResult(outcome="unavailable", reason_code="PROVIDER_UNAVAILABLE")
        except httpx.HTTPError:
            return ProviderResult(outcome="unavailable", reason_code="PROVIDER_UNAVAILABLE")
        body = response.content
        if response.status_code == 429:
            return ProviderResult(
                outcome="rate_limited",
                status_code=429,
                reason_code="PROVIDER_RATE_LIMITED",
            )
        if 500 <= response.status_code <= 599:
            return ProviderResult(
                outcome="server_error", status_code=response.status_code, reason_code="PROVIDER_5XX"
            )
        if 200 <= response.status_code <= 299:
            return ProviderResult(outcome="response", status_code=response.status_code, response_body=body)
        return ProviderResult(
            outcome="http_error", status_code=response.status_code, reason_code="PROVIDER_ERROR"
        )


def default_providers(settings: Settings, clock: Clock | None = None) -> dict[str, BaseProvider]:
    return {
        "mock": MockProvider(settings, clock),
        "deepseek": DeepSeekProvider(settings, clock),
    }
