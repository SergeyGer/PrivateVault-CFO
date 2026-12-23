"""Provider adapters for the Financial Privacy Gateway.

Three adapters exist:

* ``MockProvider`` — deterministic, offline, fixed-template proposals derived
  only from the canonical DTO received in the serialized request body.  Test
  modes force invalid responses / transient failures.
* ``DeepSeekProvider`` — OpenAI-compatible chat completions against the
  allowlisted destination URL derived from policy host/path and
  ``cloud_base_url``.  Fail closed unless live cloud is explicitly enabled.
* ``OpenRouterProvider`` — the same fixed chat-completions message template
  sent to ``openrouter.ai`` with explicit model/provider allowlists, ZDR
  routing, ``data_collection=deny``, no fallbacks and optional native
  ``json_schema`` structured outputs.  Fail closed unless live cloud, a key
  and a valid OpenRouter configuration are all present.

All adapters share bounded retry + circuit-breaker behaviour.  The actual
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


# OpenRouter provider slugs are explicit request-level routing targets.  The
# list is intentionally conservative: unknown slugs fail closed until reviewed.
OPENROUTER_KNOWN_PROVIDERS = frozenset(
    {
        "ai21",
        "aion-labs",
        "alibaba",
        "amazon",
        "amazon-bedrock",
        "anthropic",
        "arcee-ai",
        "atoma",
        "azure",
        "baidu",
        "bedrock",
        "bytedance",
        "bytedance-seed",
        "cerebras",
        "chutes",
        "cloudflare",
        "cohere",
        "crusoe",
        "databricks",
        "deepinfra",
        "deepseek",
        "featherless",
        "fireworks",
        "google",
        "google-ai-studio",
        "google-vertex",
        "groq",
        "hyperbolic",
        "ibm",
        "inception",
        "infermatic",
        "kluster",
        "lambda",
        "liquid",
        "mancer",
        "meta",
        "meta-llama",
        "microsoft",
        "minimax",
        "mistral",
        "mistralai",
        "moonshot",
        "moonshotai",
        "morph",
        "nebulous",
        "nebius",
        "neversleep",
        "nousresearch",
        "novita",
        "nvidia",
        "openai",
        "openrouter",
        "oracle",
        "parasail",
        "perplexity",
        "poolside",
        "relace",
        "sambanova",
        "snowflake",
        "stepfun",
        "stepfun-ai",
        "switchpoint",
        "targon",
        "tencent",
        "together",
        "undi95",
        "vertex",
        "x-ai",
        "xai",
        "xiaomi",
        "z-ai",
        "zhipu",
        "zhipuai",
    }
)

# OpenRouter's Safety Retention tiers exist for Google models (including
# Vertex endpoints) and "all other models".  These slugs are rejected
# unconditionally: the deployment must use ZDR-only routing and must not rely
# on account-level "allow Safety Retention" behaviour.
OPENROUTER_SAFETY_RETENTION_PROVIDERS = frozenset(
    {
        "google",
        "google-ai-studio",
        "google-vertex",
        "google-vertex-ai",
        "vertex",
    }
)

# Models verified to support OpenRouter's native Chat Completions
# ``response_format: json_schema`` structured outputs.  When structured outputs
# are enabled, anything outside this list fails closed; operators can disable
# ``openrouter_structured_outputs`` to fall back to ``json_object``.
OPENROUTER_STRUCTURED_OUTPUT_MODELS = frozenset(
    {
        "openai/gpt-4.1",
        "openai/gpt-4.1-mini",
        "openai/gpt-4o",
        "openai/gpt-4o-mini",
    }
)


@dataclass(frozen=True)
class OpenRouterConfig:
    """Validated, secret-free OpenRouter routing configuration."""

    base_url: str
    model: str
    model_allowlist: tuple[str, ...]
    provider_allowlist: tuple[str, ...]
    zdr: bool
    data_collection: str
    prompt_logging: bool
    safety_retention: bool
    structured_outputs: bool

    def audit_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "model_allowlist": list(self.model_allowlist),
            "provider_allowlist": list(self.provider_allowlist),
            "provider_routing": {
                "only": list(self.provider_allowlist),
                "zdr": self.zdr,
                "data_collection": self.data_collection,
                "allow_fallbacks": False,
                "require_parameters": True,
            },
            "structured_outputs": self.structured_outputs,
            "structured_output_mode": "json_schema" if self.structured_outputs else "json_object",
            "prompt_logging": self.prompt_logging,
            "safety_retention": self.safety_retention,
            "base_url": self.base_url,
        }


def _parse_allowlist(value: Any, *, field: str) -> tuple[str, ...]:
    if not isinstance(value, str) or not value.strip():
        raise ProviderConfigurationError(f"{field} must not be empty")
    parts = [part.strip() for part in value.split(",")]
    if any(not part for part in parts):
        raise ProviderConfigurationError(f"{field} contains an empty entry")
    if len(set(parts)) != len(parts):
        raise ProviderConfigurationError(f"{field} contains duplicate entries")
    return tuple(parts)


def _validate_openrouter_base_url(value: Any) -> str:
    base = str(value or "").strip()
    try:
        parsed = urlsplit(base)
    except ValueError as exc:
        raise ProviderConfigurationError("openrouter_base_url is invalid") from exc
    if parsed.scheme != "https":
        raise ProviderConfigurationError("openrouter_base_url must use https")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ProviderConfigurationError("openrouter_base_url must be a bare allowlisted origin")
    if (parsed.hostname or "").lower() != "openrouter.ai":
        raise ProviderConfigurationError("openrouter_base_url host is not allowlisted")
    if parsed.port not in {None, 443}:
        raise ProviderConfigurationError("openrouter_base_url port is not allowlisted")
    if parsed.path.rstrip("/") != "/api/v1":
        raise ProviderConfigurationError("openrouter_base_url path must be /api/v1")
    return "https://openrouter.ai/api/v1"


def is_openrouter_safety_retention_provider(slug: str) -> bool:
    normalized = str(slug or "").strip().lower()
    return (
        normalized in OPENROUTER_SAFETY_RETENTION_PROVIDERS
        or "google" in normalized
        or "vertex" in normalized
    )


def resolve_openrouter_config(settings: Settings) -> OpenRouterConfig:
    """Validate OpenRouter settings or raise ``ProviderConfigurationError``.

    This is pure/offline and is safe to call at request time.  It rejects
    empty/invalid allowlists, unknown or Safety-Retention providers, unknown
    models, disabled ZDR, non-deny data collection and any configuration that
    enables Safety Retention.  It never exposes or logs the API key.
    """
    if bool(getattr(settings, "openrouter_safety_retention", False)):
        raise ProviderConfigurationError("OpenRouter Safety Retention must be disabled")
    if not bool(getattr(settings, "openrouter_zdr", False)):
        raise ProviderConfigurationError("OpenRouter ZDR routing must be enabled")
    if str(getattr(settings, "openrouter_data_collection", "") or "").strip().lower() != "deny":
        raise ProviderConfigurationError("OpenRouter data_collection must be deny")

    models = _parse_allowlist(
        getattr(settings, "openrouter_model_allowlist", ""),
        field="openrouter_model_allowlist",
    )
    for model in models:
        if "/" not in model:
            raise ProviderConfigurationError("OpenRouter model allowlist contains an invalid model id")
    configured_model = str(getattr(settings, "cloud_model", "") or "").strip()
    if not configured_model:
        raise ProviderConfigurationError("cloud_model is required for OpenRouter")
    if configured_model not in models:
        raise ProviderConfigurationError("cloud_model is not in openrouter_model_allowlist")

    structured_outputs = bool(getattr(settings, "openrouter_structured_outputs", False))
    if structured_outputs and configured_model not in OPENROUTER_STRUCTURED_OUTPUT_MODELS:
        raise ProviderConfigurationError(
            "cloud_model is not verified for OpenRouter structured outputs"
        )

    providers = tuple(
        part.lower()
        for part in _parse_allowlist(
            getattr(settings, "openrouter_provider_allowlist", ""),
            field="openrouter_provider_allowlist",
        )
    )
    for provider_slug in providers:
        if provider_slug not in OPENROUTER_KNOWN_PROVIDERS:
            raise ProviderConfigurationError(
                f"OpenRouter provider allowlist contains an unknown provider: {provider_slug}"
            )
        if is_openrouter_safety_retention_provider(provider_slug):
            raise ProviderConfigurationError(
                "OpenRouter provider allowlist may use Safety Retention endpoints"
            )

    base_url = _validate_openrouter_base_url(getattr(settings, "openrouter_base_url", ""))
    return OpenRouterConfig(
        base_url=base_url,
        model=configured_model,
        model_allowlist=models,
        provider_allowlist=providers,
        zdr=True,
        data_collection="deny",
        prompt_logging=bool(getattr(settings, "openrouter_prompt_logging", False)),
        safety_retention=False,
        structured_outputs=structured_outputs,
    )


def openrouter_preflight(
    settings: Settings,
    *,
    timeout_seconds: float = 10.0,
    transport: Any = None,
) -> dict[str, Any]:
    """Optional operator-invoked check against OpenRouter's public metadata.

    It verifies that each configured model exposes an endpoint for at least one
    allowlisted provider and that those endpoints advertise structured-output
    support when required.  This function is never called at import time or by
    the request pipeline; importing ``provider`` performs no network I/O.
    """
    config = resolve_openrouter_config(settings)
    report: dict[str, Any] = {
        "ok": True,
        "models": {},
        "problems": [],
        "structured_outputs": config.structured_outputs,
        "provider_allowlist": list(config.provider_allowlist),
    }
    client_kwargs: dict[str, Any] = {
        "timeout": float(timeout_seconds),
        "follow_redirects": False,
    }
    if transport is not None:
        client_kwargs["transport"] = transport
    try:
        with httpx.Client(**client_kwargs) as client:
            for model in config.model_allowlist:
                model_report: dict[str, Any] = {
                    "available": False,
                    "providers": [],
                    "structured_outputs_supported": False,
                }
                report["models"][model] = model_report
                url = f"{config.base_url}/models/{model}/endpoints"
                try:
                    response = client.get(url)
                    payload = response.json() if response.status_code == 200 else None
                except (httpx.HTTPError, ValueError):
                    payload = None
                if not isinstance(payload, dict):
                    report["ok"] = False
                    report["problems"].append(f"{model}: endpoint metadata unavailable")
                    continue
                data = payload.get("data")
                endpoints = data.get("endpoints") if isinstance(data, dict) else None
                if not isinstance(endpoints, list):
                    report["ok"] = False
                    report["problems"].append(f"{model}: endpoint metadata malformed")
                    continue
                matched: list[dict[str, Any]] = []
                for endpoint in endpoints:
                    if not isinstance(endpoint, dict):
                        continue
                    names: set[str] = set()
                    for key in ("provider_name", "provider", "tag"):
                        value = endpoint.get(key)
                        if isinstance(value, str) and value.strip():
                            normalized = value.strip().lower()
                            names.add(normalized)
                            names.add(normalized.split("/", 1)[0])
                    if not names.intersection(config.provider_allowlist):
                        continue
                    supported = endpoint.get("supported_parameters")
                    supported_set = (
                        {str(item).lower() for item in supported}
                        if isinstance(supported, list)
                        else set()
                    )
                    structured = bool(
                        {"structured_outputs", "response_format"} & supported_set
                    )
                    matched.append(
                        {
                            "provider_name": endpoint.get("provider_name"),
                            "tag": endpoint.get("tag"),
                            "structured_outputs": structured,
                        }
                    )
                model_report["providers"] = matched
                model_report["available"] = bool(matched)
                if not matched:
                    report["ok"] = False
                    report["problems"].append(
                        f"{model}: no endpoint for an allowlisted provider"
                    )
                    continue
                if config.structured_outputs:
                    structured_any = any(item["structured_outputs"] for item in matched)
                    model_report["structured_outputs_supported"] = structured_any
                    if not structured_any:
                        report["ok"] = False
                        report["problems"].append(
                            f"{model}: no allowlisted endpoint advertises structured outputs"
                        )
    except httpx.HTTPError:
        report["ok"] = False
        report["problems"].append("preflight transport failure")
    return report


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

    def __init__(
        self,
        settings: Settings,
        clock: Clock | None = None,
        *,
        transport: Any = None,
    ) -> None:
        self.settings = settings
        self.clock = clock or SystemClock()
        self._transport = transport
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

    def _http_post(self, call: ProviderCall) -> ProviderResult:
        """POST once and map transport/HTTP status to a provider outcome.

        Non-2xx and malformed 2xx responses are mapped without retrying here;
        only transient outcomes are retried by :meth:`call`.  Redirects are
        never followed.
        """
        proxy = str(
            getattr(self.settings, "egress_proxy_url", "")
            or getattr(self.settings, "provider_http_proxy", "")
            or ""
        )
        client_kwargs: dict[str, Any] = {
            "timeout": float(call.timeout_seconds),
            "follow_redirects": False,
        }
        if self._transport is not None:
            # Injected transports (unit tests) must not be combined with a proxy.
            client_kwargs["transport"] = self._transport
        elif proxy:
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
        return self._http_post(call)


# ---------------------------------------------------------------------------
# Live OpenRouter (OpenAI-compatible, allowlisted/ZDR-only) provider
# ---------------------------------------------------------------------------


class OpenRouterProvider(BaseProvider):
    name = "openrouter"

    def is_enabled(self) -> bool:
        settings = self.settings
        if not (
            settings.cloud_provider == "openrouter"
            and settings.live_cloud_enabled
            and bool(settings.openrouter_api_key)
        ):
            return False
        try:
            resolve_openrouter_config(settings)
        except ProviderConfigurationError:
            return False
        return True

    def build_url(self, destination: dict[str, Any]) -> str:
        config = resolve_openrouter_config(self.settings)
        configured_host = str(destination.get("host") or "")
        configured_path = str(destination.get("path") or "")
        if (
            not configured_host
            or configured_host.lower() != "openrouter.ai"
            or not configured_path.startswith("/")
            or ".." in configured_path
            or any(token in configured_path for token in ("?", "#", "\\", " "))
            or any(token in configured_host for token in ("/", "@", " ", "\\"))
        ):
            raise ProviderConfigurationError("OpenRouter destination is malformed")
        parsed = urlsplit(config.base_url)
        if (parsed.hostname or "").lower() != configured_host.lower():
            raise ProviderConfigurationError("OpenRouter base URL host is not allowlisted")
        return f"https://{configured_host}/api/v1{configured_path}"

    def build_headers(self) -> dict[str, str]:
        key = str(getattr(self.settings, "openrouter_api_key", "") or "")
        if not key:
            raise ProviderConfigurationError("OpenRouter API key is not configured")
        return fixed_headers(f"Bearer {key}")

    def _send_once(self, call: ProviderCall) -> ProviderResult:
        if not self.is_enabled():
            return ProviderResult(outcome="unavailable", reason_code="PROVIDER_UNAVAILABLE")
        return self._http_post(call)


def default_providers(settings: Settings, clock: Clock | None = None) -> dict[str, BaseProvider]:
    return {
        "mock": MockProvider(settings, clock),
        "deepseek": DeepSeekProvider(settings, clock),
        "openrouter": OpenRouterProvider(settings, clock),
    }
