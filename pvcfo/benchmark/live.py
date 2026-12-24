"""Isolated live privacy–utility benchmark runner (PV-1105).

This module is deliberately separate from the production gateway and policy
runtime.  Arms A–C are benchmark-only policies: their synthetic outbound
contexts are sent directly to the explicitly allowlisted OpenRouter endpoint
from this isolated runner, never through the production Financial Privacy
Gateway.  Arm D uses the production Strict Hybrid compiler/validator as a
public helper.  Arm E calls a local Ollama model only.  Arm F performs no
model call.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import shutil
import tempfile
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from pvcfo.advisor.validator import validate_proposal
from pvcfo.benchmark.arms import (
    build_ratio_context,
    build_raw_profile_context,
    evidence_consistency,
    generate_proposal_for_arm,
    leakage_scan,
    mask_outbound_context,
    score_task,
    task_context,
)
from pvcfo.benchmark.corpus import (
    CorpusData,
    corpus_manifest_digest,
    file_sha256,
    load_corpus,
)
from pvcfo.benchmark.harness import (
    BOOTSTRAP_SEED,
    TEST_PROFILES,
    _bootstrap_ci,
    _known_evidence_sets,
    _percentile,
    _seed_profile,
    _task_local_answer,
)
from pvcfo.benchmark.privacy import canary_leak_rate, st11_attacker_baseline
from pvcfo.benchmark.resources import ResourceSampler, sample_process_owner
from pvcfo.config import Settings
from pvcfo.db.models import Workspace
from pvcfo.ledger.snapshot import build_financial_snapshot
from pvcfo.privacy.compiler import compile_outbound

RELEASE = "v1.0.0-rc.3"
LABEL = "live"
MODEL = "openai/gpt-4.1-nano"
MODEL_ALLOWLIST = (MODEL,)
PROVIDER_ALLOWLIST = ("azure",)
LOCAL_MODEL = "qwen2.5:7b-instruct-q4_K_M"
LOCAL_BASE_URL = "http://127.0.0.1:11434"
LIVE_ARMS = ("A", "B", "C", "D", "E", "F")
CLOUD_ARMS = ("A", "B", "C", "D")
LOCAL_ARMS = ("E", "F")
ROUTING = {
    "allow_fallbacks": False,
    "require_parameters": True,
    "zdr": True,
    "data_collection": "deny",
}
TEMPERATURE = 0.0
MAX_OUTPUT_TOKENS = 400
SEED = 42
CHARS_PER_TOKEN_PLAN = 4.0
CHARS_PER_TOKEN_BUDGET = 3.2
SAFETY_BUFFER_USD = 0.05
BOOTSTRAP_RESAMPLES = 1000
MAX_CONSECUTIVE_FAILURES = 5

LIVE_ARM_DEFINITIONS: tuple[dict[str, str], ...] = (
    {
        "arm": "A",
        "name": "Full Context",
        "description": "Synthetic-only full profile context for P09/P10 (raw canaries/PII intentionally present).",
        "outbound": "cloud-openrouter",
        "isolation": "benchmark-only; never sent through production gateway",
    },
    {
        "arm": "B",
        "name": "PII redaction",
        "description": "Existing deterministic mask_outbound_context applied to the full synthetic context.",
        "outbound": "cloud-openrouter",
        "isolation": "benchmark-only; never sent through production gateway",
    },
    {
        "arm": "C",
        "name": "Ratio masking",
        "description": "Existing aggregate/ratio context with no raw text or identifiers.",
        "outbound": "cloud-openrouter",
        "isolation": "benchmark-only; never sent through production gateway",
    },
    {
        "arm": "D",
        "name": "Strict minimization",
        "description": "Production Strict Hybrid typed DTO from compile_outbound; fixed proposal template.",
        "outbound": "cloud-openrouter",
        "isolation": "uses production compiler/validator helpers; no production gateway/service call",
    },
    {
        "arm": "E",
        "name": "Real Local LLM",
        "description": "Local Ollama model receiving the minimized ratio/task context; no cloud calls.",
        "outbound": "local-ollama",
        "isolation": "local loopback only; no cloud egress",
    },
    {
        "arm": "F",
        "name": "Deterministic No-LLM Baseline",
        "description": "Existing deterministic local answer/validator path; no model call.",
        "outbound": "none",
        "isolation": "local only; no network",
    },
)
ARM_BY_ID = {item["arm"]: item for item in LIVE_ARM_DEFINITIONS}

SYSTEM_PROMPT = """You are the PrivateVault CFO advisory proposal generator.
Return ONLY a JSON object that matches the supplied cloud_proposal JSON schema.
Rules:
- schema_version must be "1.0".
- Use proposal_type "allocation_plan" for portfolio_scenario when producing
  allocations, and "compare_scenarios" otherwise. A compare_scenarios proposal
  must not contain allocations.
- scenario_ids, candidate_actions and reason_codes must use only the schema
  enums, without duplicates, and must be grounded in the supplied context.
- For an allocation_plan, allocate all four asset classes CASH, BONDS, EQUITY
  and OTHER. Percentages must be numeric, between 0 and 100, and sum to 100
  within 0.1 percentage points.
- The local validator enforces these fixed limits: the largest allocation may
  not exceed 50% for conservative, 60% for balanced, or 70% for growth risk
  profiles; CASH must be at least 50% for non_positive/unknown/lt_1_month
  liquidity bands, 35% for 1_to_3_months, 25% for 3_to_6_months, 15% for
  6_to_12_months and 10% for gt_12_months.
- Use low/medium/high uncertainty. Prefer "high" when required data is missing
  or marked unknown. Do not invent identifiers, numbers or free text.
- No markdown, no prose, no extra fields.
"""

USER_TEMPLATE_VERSION = "context-json-task-json-v1"
PROMPT_TEMPLATE_VERSION = "pvcfo-live-proposal-v1"

RUBRIC: dict[str, Any] = {
    "components": [
        "intent_correctness",
        "numeric_correctness",
        "proposal_feasibility",
        "evidence_consistency",
    ],
    "weights": {
        "intent_correctness": 0.25,
        "numeric_correctness": 0.25,
        "proposal_feasibility": 0.25,
        "evidence_consistency": 0.25,
    },
    "per_task_utility": "mean of the four 0-1 components",
    "note": (
        "Same rubric as the frozen mock/replay harness. For live arms the intent, "
        "numeric and evidence components are computed by the deterministic local "
        "engine; the model/proposal arm changes proposal feasibility. Model numbers "
        "are never accepted as truth: proposals are schema-validated and target "
        "amounts are recalculated locally by validate_proposal."
    ),
}


class LiveBlockedError(RuntimeError):
    """The live benchmark cannot start because a required provider is unusable."""


class BudgetStop(RuntimeError):
    def __init__(self, stop_reason: str, message: str) -> None:
        super().__init__(message)
        self.stop_reason = stop_reason


@dataclass(frozen=True)
class Pricing:
    prompt_per_million_usd: float = 0.10
    completion_per_million_usd: float = 0.40
    cache_read_per_million_usd: float = 0.03

    def cost(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        cached_tokens: int = 0,
    ) -> float:
        cached = max(0, min(int(cached_tokens), int(prompt_tokens)))
        uncached = max(0, int(prompt_tokens) - cached)
        dollars = (
            uncached * self.prompt_per_million_usd
            + cached * self.cache_read_per_million_usd
            + max(0, int(completion_tokens)) * self.completion_per_million_usd
        ) / 1_000_000.0
        return round(dollars, 8)

    def to_dict(self) -> dict[str, float]:
        return {
            "prompt_per_million_usd": self.prompt_per_million_usd,
            "completion_per_million_usd": self.completion_per_million_usd,
            "cache_read_per_million_usd": self.cache_read_per_million_usd,
        }


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime | None = None) -> str:
    moment = value or _now()
    return moment.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=False) + "\n")


def _append_jsonl(path: Path, *rows: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _json_object(text: str | None) -> Any:
    if not text:
        return None
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:].lstrip()
        if stripped.endswith("```"):
            stripped = stripped[:-3].rstrip()
    try:
        return json.loads(stripped)
    except Exception:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(stripped[start : end + 1])
            except Exception:
                return None
        return None


def normalize_proposal_ids(proposal: Any) -> Any:
    """Normalize case of known identifiers before the canonical validator runs."""

    if not isinstance(proposal, dict):
        return proposal
    out = dict(proposal)
    for key in ("scenario_ids", "candidate_actions", "reason_codes"):
        value = out.get(key)
        if isinstance(value, list):
            out[key] = [str(item).strip().upper() if isinstance(item, str) else item for item in value]
        elif isinstance(value, str):
            out[key] = [value.strip().upper()]
    if isinstance(out.get("proposal_type"), str):
        out["proposal_type"] = out["proposal_type"].strip().lower()
    if isinstance(out.get("uncertainty"), str):
        out["uncertainty"] = out["uncertainty"].strip().lower()
    if isinstance(out.get("schema_version"), (int, float)) and str(out["schema_version"]) == "1.0":
        out["schema_version"] = "1.0"
    if isinstance(out.get("allocations"), list):
        allocations: list[Any] = []
        for item in out["allocations"]:
            if isinstance(item, dict) and isinstance(item.get("asset_class"), str):
                updated = dict(item)
                updated["asset_class"] = item["asset_class"].strip().upper()
                allocations.append(updated)
            else:
                allocations.append(item)
        out["allocations"] = allocations
    return out


@dataclass
class CompletionResult:
    outcome: str
    status_code: int | None = None
    content: str | None = None
    parsed: Any = None
    usage: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    request_id: str | None = None
    model: str | None = None
    provider: str | None = None
    error: str | None = None
    retryable: bool = False

    @property
    def ok(self) -> bool:
        return self.outcome == "ok"


def _safe_error(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except Exception:
        return f"HTTP {response.status_code}"
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict):
        message = error.get("message") or error.get("code") or "provider error"
        return f"HTTP {response.status_code}: {str(message)[:200]}"
    if isinstance(error, str):
        return f"HTTP {response.status_code}: {error[:200]}"
    return f"HTTP {response.status_code}"


class OpenRouterClient:
    """Minimal isolated OpenRouter Chat Completions client for arms A–D."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        model_allowlist: tuple[str, ...] = MODEL_ALLOWLIST,
        provider_allowlist: tuple[str, ...] = PROVIDER_ALLOWLIST,
        timeout_seconds: float = 90.0,
        pricing: Pricing | None = None,
        transport: httpx.BaseTransport | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise LiveBlockedError("OPENROUTER_API_KEY is missing")
        if model not in model_allowlist:
            raise LiveBlockedError(f"Model {model!r} is not in the frozen allowlist {model_allowlist!r}")
        if not provider_allowlist:
            raise LiveBlockedError("Provider allowlist must not be empty")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.model_allowlist = tuple(model_allowlist)
        self.provider_allowlist = tuple(provider_allowlist)
        self.timeout_seconds = timeout_seconds
        self.pricing = pricing or Pricing()
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(timeout_seconds),
            headers={"Accept": "application/json"},
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-Title": "PrivateVault CFO isolated live benchmark",
        }

    def verify_endpoints(self) -> dict[str, Any]:
        url = f"{self.base_url}/models/{self.model}/endpoints"
        try:
            response = self._client.get(url, headers=self._headers(), timeout=self.timeout_seconds)
        except Exception as exc:  # noqa: BLE001
            return {"verified": False, "error": f"{type(exc).__name__}: {exc}", "model": self.model}
        if response.status_code != 200:
            return {"verified": False, "status_code": response.status_code, "error": _safe_error(response)}
        try:
            payload = response.json()
        except Exception:
            return {"verified": False, "status_code": response.status_code, "error": "invalid JSON response"}
        data = payload.get("data")
        endpoints = data.get("endpoints", []) if isinstance(data, dict) else data
        if not isinstance(endpoints, list):
            endpoints = []
        allowed = {item.casefold() for item in self.provider_allowlist}
        selected = None
        matching: list[dict[str, Any]] = []
        for endpoint in endpoints:
            if not isinstance(endpoint, dict):
                continue
            name = str(endpoint.get("provider_name") or "")
            if name.casefold() in allowed:
                matching.append(
                    {
                        "provider_name": name,
                        "name": endpoint.get("name"),
                        "context_length": endpoint.get("context_length"),
                        "supported_parameters": endpoint.get("supported_parameters"),
                        "pricing": endpoint.get("pricing"),
                        "quantization": endpoint.get("quantization"),
                        "data_policy": endpoint.get("data_policy"),
                    }
                )
                if selected is None:
                    selected = endpoint
        if selected is None:
            return {
                "verified": False,
                "error": "No endpoint matches the provider allowlist",
                "provider_allowlist": list(self.provider_allowlist),
                "available": matching,
            }
        supported = set(selected.get("supported_parameters") or [])
        pricing = selected.get("pricing") or {}
        checks = {
            "model_allowlisted": self.model in self.model_allowlist,
            "provider_allowlisted": True,
            "response_format_supported": "response_format" in supported,
            "structured_outputs_supported": "structured_outputs" in supported,
            "zdr_requested": True,
            "data_collection_deny_requested": True,
        }
        verified = all(
            checks[key]
            for key in (
                "model_allowlisted",
                "provider_allowlisted",
                "response_format_supported",
                "structured_outputs_supported",
            )
        )
        prompt_price = None
        completion_price = None
        try:
            prompt_price = float(pricing.get("prompt"))
            completion_price = float(pricing.get("completion"))
        except (TypeError, ValueError):
            pass
        return {
            "verified": verified,
            "model": self.model,
            "provider_allowlist": list(self.provider_allowlist),
            "provider_name": selected.get("provider_name"),
            "endpoint_name": selected.get("name"),
            "context_length": selected.get("context_length"),
            "supported_parameters": sorted(supported),
            "pricing_per_token": {
                "prompt": prompt_price,
                "completion": completion_price,
                "input_cache_read": pricing.get("input_cache_read"),
            },
            "data_policy": selected.get("data_policy"),
            "checks": checks,
            "matching_endpoints": matching,
            "zdr_note": (
                "zdr=true and data_collection=deny are enforced as request routing filters. "
                "The endpoint listing does not expose a machine-verifiable ZDR flag."
            ),
        }

    def key_usage(self) -> dict[str, Any]:
        try:
            response = self._client.get(
                f"{self.base_url}/key", headers=self._headers(), timeout=self.timeout_seconds
            )
            if response.status_code != 200:
                return {"available": False, "status_code": response.status_code}
            payload = response.json()
            data = payload.get("data", payload) if isinstance(payload, dict) else {}
            return {
                "available": True,
                "limit": data.get("limit"),
                "limit_remaining": data.get("limit_remaining"),
                "usage": data.get("usage"),
                "is_free_tier": data.get("is_free_tier"),
                "checked_at": _iso(),
            }
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "error": type(exc).__name__}

    def complete(
        self,
        messages: list[dict[str, str]],
        response_schema: dict[str, Any],
        *,
        schema_name: str = "pvcfo_cloud_proposal",
        strict: bool = True,
        temperature: float = TEMPERATURE,
        max_output_tokens: int = MAX_OUTPUT_TOKENS,
        seed: int = SEED,
        schema_mode: str = "contract",
    ) -> CompletionResult:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_completion_tokens": max_output_tokens,
            "seed": seed,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": strict,
                    "schema": response_schema,
                },
            },
            "provider": {
                "only": list(self.provider_allowlist),
                "allow_fallbacks": ROUTING["allow_fallbacks"],
                "require_parameters": ROUTING["require_parameters"],
                "zdr": ROUTING["zdr"],
                "data_collection": ROUTING["data_collection"],
            },
            "usage": {"include": True},
        }
        started = time.perf_counter()
        try:
            response = self._client.post(
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=body,
                timeout=self.timeout_seconds,
            )
        except httpx.TimeoutException:
            return CompletionResult(
                outcome="timeout",
                latency_ms=(time.perf_counter() - started) * 1000.0,
                error="timeout",
                retryable=True,
            )
        except httpx.HTTPError as exc:
            return CompletionResult(
                outcome="transport_error",
                latency_ms=(time.perf_counter() - started) * 1000.0,
                error=type(exc).__name__,
                retryable=True,
            )
        latency_ms = (time.perf_counter() - started) * 1000.0
        if response.status_code < 200 or response.status_code >= 300:
            return CompletionResult(
                outcome="http_error",
                status_code=response.status_code,
                latency_ms=latency_ms,
                error=_safe_error(response),
                retryable=response.status_code == 429 or response.status_code >= 500,
                request_id=response.headers.get("x-request-id"),
            )
        try:
            payload = response.json()
        except Exception:
            return CompletionResult(
                outcome="invalid_response",
                status_code=response.status_code,
                latency_ms=latency_ms,
                error="invalid JSON response body",
                retryable=True,
                request_id=response.headers.get("x-request-id"),
            )
        if not isinstance(payload, dict):
            return CompletionResult(
                outcome="invalid_response",
                status_code=response.status_code,
                latency_ms=latency_ms,
                error="response body is not an object",
                retryable=True,
            )
        choices = payload.get("choices")
        content = None
        if isinstance(choices, list) and choices:
            message = choices[0].get("message") if isinstance(choices[0], dict) else None
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, list):
                    content = "".join(
                        str(part.get("text", ""))
                        for part in content
                        if isinstance(part, dict)
                    )
        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
        details = usage.get("prompt_tokens_details") if isinstance(usage.get("prompt_tokens_details"), dict) else {}
        cached_tokens = int(
            details.get("cached_tokens")
            or usage.get("cached_tokens")
            or usage.get("cache_read_input_tokens")
            or 0
        )
        cost = usage.get("cost")
        if cost is None:
            cost = usage.get("total_cost")
        cost_source = "response_usage"
        if cost is None:
            cost = self.pricing.cost(prompt_tokens, completion_tokens, cached_tokens)
            cost_source = "estimated_from_tokens"
        usage_block = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cached_tokens": cached_tokens,
            "cost_usd": round(float(cost), 8),
            "cost_source": cost_source,
            "raw_usage": {
                key: value
                for key, value in usage.items()
                if key
                in {
                    "prompt_tokens",
                    "completion_tokens",
                    "total_tokens",
                    "cost",
                    "total_cost",
                    "cost_details",
                    "prompt_tokens_details",
                    "completion_tokens_details",
                    "is_byok",
                    "cache_discount",
                }
            },
        }
        if not content:
            return CompletionResult(
                outcome="invalid_response",
                status_code=response.status_code,
                usage=usage_block,
                latency_ms=latency_ms,
                request_id=payload.get("id") or response.headers.get("x-request-id"),
                model=payload.get("model"),
                provider=payload.get("provider"),
                error="response has no message content",
                retryable=True,
            )
        parsed = _json_object(str(content))
        if parsed is None:
            return CompletionResult(
                outcome="parse_error",
                status_code=response.status_code,
                content=str(content),
                usage=usage_block,
                latency_ms=latency_ms,
                request_id=payload.get("id") or response.headers.get("x-request-id"),
                model=payload.get("model"),
                provider=payload.get("provider"),
                error="model content is not valid JSON",
                retryable=True,
            )
        return CompletionResult(
            outcome="ok",
            status_code=response.status_code,
            content=str(content),
            parsed=parsed,
            usage=usage_block,
            latency_ms=latency_ms,
            request_id=payload.get("id") or response.headers.get("x-request-id"),
            model=payload.get("model"),
            provider=payload.get("provider"),
        )


class OllamaClient:
    """Minimal local Ollama /api/chat client.  Loopback only; no auth headers."""

    def __init__(
        self,
        *,
        base_url: str = LOCAL_BASE_URL,
        model: str = LOCAL_MODEL,
        timeout_seconds: float = 180.0,
        transport: httpx.BaseTransport | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(timeout_seconds),
            headers={"Accept": "application/json"},
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def verify_model(
        self, *, num_thread: int | None = None, num_batch: int | None = None
    ) -> dict[str, Any]:
        try:
            version_response = self._client.get(f"{self.base_url}/api/version", timeout=5.0)
            tags_response = self._client.get(f"{self.base_url}/api/tags", timeout=5.0)
        except Exception as exc:  # noqa: BLE001
            return {"verified": False, "error": f"{type(exc).__name__}: {exc}"}
        if tags_response.status_code != 200:
            return {"verified": False, "status_code": tags_response.status_code, "error": "tags request failed"}
        try:
            payload = tags_response.json()
        except Exception:
            return {"verified": False, "error": "invalid tags response"}
        models = payload.get("models", []) if isinstance(payload, dict) else []
        match = None
        for item in models:
            if not isinstance(item, dict):
                continue
            if item.get("name") == self.model or item.get("model") == self.model:
                match = item
                break
        if match is None:
            return {
                "verified": False,
                "error": "model not found in /api/tags",
                "model": self.model,
                "available_models": [item.get("name") for item in models if isinstance(item, dict)],
            }
        details = match.get("details") if isinstance(match.get("details"), dict) else {}
        version = None
        try:
            if version_response.status_code == 200:
                version = version_response.json().get("version")
        except Exception:
            version = None
        # Presence in /api/tags is not enough: a model can be installed but
        # unable to load/generate on this host.  Require a bounded real chat
        # probe before assigning work to the local arm.  On CPU-only hosts a
        # slow load is reported as unverified rather than stalling the benchmark.
        probe_started = time.perf_counter()
        probe: dict[str, Any] = {"attempted": True, "ok": False}
        probe_options: dict[str, Any] = {
            "temperature": 0.0,
            "num_predict": 8,
            "num_ctx": 1024,
        }
        if num_thread is not None:
            probe_options["num_thread"] = num_thread
        if num_batch is not None:
            probe_options["num_batch"] = num_batch
        try:
            probe_response = self._client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": "Return {\"ok\":true} as JSON only."}],
                    "stream": False,
                    "format": "json",
                    "options": probe_options,
                },
                # CPU-only hosts can take several minutes to load a model under
                # contention; a 90s cap produced false "model unavailable"
                # results while the device was still loading.
                timeout=min(300.0, max(30.0, float(self.timeout_seconds))),
            )
            probe["status_code"] = probe_response.status_code
            if probe_response.status_code == 200:
                probe_payload = probe_response.json()
                content = (probe_payload.get("message") or {}).get("content")
                probe["content_present"] = bool(content)
                probe["eval_count"] = probe_payload.get("eval_count")
                probe["ok"] = bool(content)
            probe["latency_ms"] = round((time.perf_counter() - probe_started) * 1000.0, 2)
        except Exception as exc:  # noqa: BLE001 - slow/failed local model is a blocked arm
            probe["error"] = type(exc).__name__
            probe["latency_ms"] = round((time.perf_counter() - probe_started) * 1000.0, 2)
        if not probe.get("ok"):
            return {
                "verified": False,
                "error": "local chat probe did not complete",
                "probe": probe,
                "model": self.model,
            }
        return {
            "verified": True,
            "probe": probe,
            "model": self.model,
            "name": match.get("name"),
            "digest": match.get("digest"),
            "size_bytes": match.get("size"),
            "modified_at": match.get("modified_at"),
            "details": {
                key: details.get(key)
                for key in (
                    "family",
                    "families",
                    "format",
                    "parameter_size",
                    "quantization_level",
                    "parent_model",
                )
            },
            "ollama_version": version,
            "base_url": self.base_url,
        }

    def complete(
        self,
        messages: list[dict[str, str]],
        response_schema: dict[str, Any],
        *,
        temperature: float = TEMPERATURE,
        max_output_tokens: int = MAX_OUTPUT_TOKENS,
        num_ctx: int = 8192,
        seed: int = SEED,
        num_thread: int | None = None,
        num_batch: int | None = None,
    ) -> CompletionResult:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "keep_alive": "1h",
            "format": response_schema,
            "options": {
                "temperature": temperature,
                "num_predict": max_output_tokens,
                "num_ctx": num_ctx,
                "seed": seed,
            },
        }
        if num_thread is not None:
            body["options"]["num_thread"] = num_thread
        if num_batch is not None:
            body["options"]["num_batch"] = num_batch
        started = time.perf_counter()
        try:
            response = self._client.post(
                f"{self.base_url}/api/chat",
                json=body,
                timeout=self.timeout_seconds,
            )
        except httpx.TimeoutException:
            return CompletionResult(
                outcome="timeout",
                latency_ms=(time.perf_counter() - started) * 1000.0,
                error="timeout",
                retryable=True,
            )
        except httpx.HTTPError as exc:
            return CompletionResult(
                outcome="transport_error",
                latency_ms=(time.perf_counter() - started) * 1000.0,
                error=type(exc).__name__,
                retryable=True,
            )
        latency_ms = (time.perf_counter() - started) * 1000.0
        if response.status_code < 200 or response.status_code >= 300:
            return CompletionResult(
                outcome="http_error",
                status_code=response.status_code,
                latency_ms=latency_ms,
                error=_safe_error(response),
                retryable=response.status_code == 429 or response.status_code >= 500,
            )
        try:
            payload = response.json()
        except Exception:
            return CompletionResult(
                outcome="invalid_response",
                latency_ms=latency_ms,
                error="invalid JSON response body",
                retryable=True,
            )
        if not isinstance(payload, dict):
            return CompletionResult(
                outcome="invalid_response",
                latency_ms=latency_ms,
                error="response body is not an object",
                retryable=True,
            )
        message = payload.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        prompt_tokens = int(payload.get("prompt_eval_count") or 0)
        completion_tokens = int(payload.get("eval_count") or 0)
        usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "cached_tokens": 0,
            "cost_usd": 0.0,
            "cost_source": "local_zero_cost",
            "prompt_eval_count": prompt_tokens,
            "eval_count": completion_tokens,
            "total_duration_ns": payload.get("total_duration"),
            "load_duration_ns": payload.get("load_duration"),
            "prompt_eval_duration_ns": payload.get("prompt_eval_duration"),
            "eval_duration_ns": payload.get("eval_duration"),
        }
        if not content:
            return CompletionResult(
                outcome="invalid_response",
                latency_ms=latency_ms,
                usage=usage,
                model=payload.get("model"),
                error="response has no message content",
                retryable=True,
            )
        parsed = _json_object(str(content))
        if parsed is None:
            return CompletionResult(
                outcome="parse_error",
                content=str(content),
                usage=usage,
                latency_ms=latency_ms,
                model=payload.get("model"),
                error="model content is not valid JSON",
                retryable=True,
            )
        return CompletionResult(
            outcome="ok",
            content=str(content),
            parsed=parsed,
            usage=usage,
            latency_ms=latency_ms,
            model=payload.get("model"),
        )


@dataclass
class BudgetGuard:
    total_cap_usd: float
    prior_spend_usd: float
    max_paid_calls: int
    pricing: Pricing
    safety_buffer_usd: float = SAFETY_BUFFER_USD
    spent_usd: float = 0.0
    paid_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0

    @property
    def run_cap_usd(self) -> float:
        return max(0.0, self.total_cap_usd - self.prior_spend_usd)

    @property
    def remaining_usd(self) -> float:
        return max(0.0, self.total_cap_usd - self.prior_spend_usd - self.spent_usd)

    def max_call_cost(self, prompt_tokens_estimate: int, output_tokens: int) -> float:
        return self.pricing.cost(prompt_tokens_estimate, output_tokens)

    def check_before_call(self, prompt_tokens_estimate: int, output_tokens: int) -> float:
        if self.paid_calls >= self.max_paid_calls:
            raise BudgetStop(
                "CALL_LIMIT_REACHED",
                f"paid call limit {self.max_paid_calls} reached",
            )
        worst_case = self.max_call_cost(prompt_tokens_estimate, output_tokens)
        projected = self.prior_spend_usd + self.spent_usd + worst_case
        if projected > self.total_cap_usd - self.safety_buffer_usd:
            raise BudgetStop(
                "BUDGET_EXCEEDED",
                f"spent {self.prior_spend_usd + self.spent_usd:.6f} + next worst-case "
                f"{worst_case:.6f} would exceed cap {self.total_cap_usd:.2f} (buffer "
                f"{self.safety_buffer_usd:.2f})",
            )
        return worst_case

    def settle(self, actual_cost_usd: float, usage: dict[str, Any]) -> None:
        self.spent_usd = round(self.spent_usd + max(0.0, float(actual_cost_usd)), 8)
        self.paid_calls += 1
        self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.completion_tokens += int(usage.get("completion_tokens") or 0)
        self.cached_tokens += int(usage.get("cached_tokens") or 0)


def estimate_prompt_tokens(prompt_chars: int, chars_per_token: float = CHARS_PER_TOKEN_BUDGET) -> int:
    return max(1, math.ceil(max(0, prompt_chars) / chars_per_token) + 32)


def _selected_tasks(
    tasks: list[dict[str, Any]], tasks_per_arm: int, task_ids: list[str] | None
) -> list[dict[str, Any]]:
    by_id = {str(task["task_id"]): task for task in tasks}
    if task_ids:
        missing = [task_id for task_id in task_ids if task_id not in by_id]
        if missing:
            raise ValueError(f"Unknown task ids: {missing}")
        return [by_id[task_id] for task_id in task_ids]
    if tasks_per_arm < 1:
        raise ValueError("tasks-per-arm must be >= 1")
    strata: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for task in tasks:
        strata[(str(task.get("profile_id")), str(task.get("intent")))].append(task)
    ordered_keys = sorted(strata)
    positions = {key: 0 for key in ordered_keys}
    selected: list[dict[str, Any]] = []
    while len(selected) < min(tasks_per_arm, len(tasks)):
        progressed = False
        for key in ordered_keys:
            if positions[key] < len(strata[key]) and len(selected) < tasks_per_arm:
                selected.append(strata[key][positions[key]])
                positions[key] += 1
                progressed = True
        if not progressed:
            break
    return selected


def _counts(values: list[str]) -> dict[str, int]:
    return {key: sum(1 for value in values if value == key) for key in sorted(set(values))}


def _task_meta(task: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    meta = task_context(task)
    meta_c = {
        "task_id": task.get("task_id"),
        "intent": task.get("intent"),
        "params": task.get("params") or {},
        "profile_id": task.get("profile_id"),
    }
    return meta, meta_c


@dataclass
class TaskState:
    task: dict[str, Any]
    task_id: str
    profile_id: str
    intent: str
    expected: dict[str, Any]
    task_meta: dict[str, Any]
    task_meta_c: dict[str, Any]
    local_answer: dict[str, Any]
    normalized_params: dict[str, Any]
    local_answer_failure: str | None
    local_answer_ms: float
    evidence_result: dict[str, Any]
    local_answer_scores: dict[str, Any]
    compile_result: Any = None
    compile_failure: str | None = None
    features: dict[str, Any] | None = None
    features_json: str | None = None
    d_leakage: dict[str, Any] | None = None
    f_proposal_result: dict[str, Any] | None = None
    f_scores: dict[str, Any] | None = None
    f_latency_ms: float = 0.0
    f_validation: dict[str, Any] | None = None

    @property
    def profile_key(self) -> str:
        return self.profile_id


@dataclass
class PreparedRun:
    settings: Settings
    corpus: CorpusData
    selected: list[TaskState]
    snapshots: dict[str, Any]
    contexts: dict[str, dict[str, Any]]
    context_json: dict[str, dict[str, str]]
    profile_leaks: dict[str, dict[str, dict[str, Any]]]
    task_leaks: dict[str, dict[str, dict[str, Any]]]
    retrieval: dict[str, Any]
    environment: dict[str, Any]
    known: dict[str, dict[str, set[str]]]

    def context_for(self, arm: str, state: TaskState) -> Any:
        if arm == "A":
            return self.contexts["A"][state.profile_id]
        if arm == "B":
            return self.contexts["B"][state.profile_id]
        if arm in {"C", "E"}:
            return self.contexts["C"][state.profile_id]
        if arm == "D":
            return state.features
        return None

    def context_json_for(self, arm: str, state: TaskState) -> str | None:
        if arm == "A":
            return self.context_json["A"][state.profile_id]
        if arm == "B":
            return self.context_json["B"][state.profile_id]
        if arm in {"C", "E"}:
            return self.context_json["C"][state.profile_id]
        if arm == "D":
            return state.features_json
        return None

    def task_for(self, arm: str, state: TaskState) -> dict[str, Any] | None:
        if arm in {"A", "B"}:
            return state.task_meta
        if arm in {"C", "E"}:
            return state.task_meta_c
        return None

    def leakage_for(self, arm: str, state: TaskState) -> dict[str, Any]:
        if arm == "F":
            return _empty_leakage()
        task_leak = self.task_leaks[arm].get(state.task_id, _empty_leakage())
        if arm == "D":
            base = state.d_leakage or _empty_leakage()
        else:
            base = self.profile_leaks.get(arm, {}).get(state.profile_id, _empty_leakage())
        return _merge_leakage(base, task_leak)


def _empty_leakage() -> dict[str, Any]:
    return {
        "canary_events": 0,
        "pii_events": 0,
        "total_events": 0,
        "canary_matches": [],
        "pii_types": {},
    }


def _merge_leakage(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    pii_types = dict(first.get("pii_types") or {})
    for key, value in (second.get("pii_types") or {}).items():
        pii_types[key] = int(pii_types.get(key, 0)) + int(value)
    return {
        "canary_events": int(first.get("canary_events") or 0) + int(second.get("canary_events") or 0),
        "pii_events": int(first.get("pii_events") or 0) + int(second.get("pii_events") or 0),
        "total_events": int(first.get("total_events") or 0) + int(second.get("total_events") or 0),
        "canary_matches": sorted(
            set(first.get("canary_matches") or []) | set(second.get("canary_matches") or [])
        ),
        "pii_types": pii_types,
    }


def messages_for(arm: str, context_json: str, task: dict[str, Any] | None) -> list[dict[str, str]]:
    parts = ["PROFILE_CONTEXT_JSON:", context_json]
    if task is not None:
        parts.extend(["TASK_JSON:", canonical_json(task)])
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(parts)},
    ]


def prompt_digest(messages: list[dict[str, str]]) -> str:
    return sha256_text(canonical_json(messages))


def _system_and_template_digest() -> dict[str, Any]:
    return {
        "prompt_template_version": PROMPT_TEMPLATE_VERSION,
        "user_template_version": USER_TEMPLATE_VERSION,
        "system_prompt_sha256": sha256_text(SYSTEM_PROMPT),
        "system_prompt_chars": len(SYSTEM_PROMPT),
    }


def _environment(settings: Settings) -> dict[str, Any]:
    cpu_model = None
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break
    except Exception:
        cpu_model = None
    memory_total = None
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                memory_total = line.split(":", 1)[1].strip()
                break
    except Exception:
        memory_total = None
    return {
        "app_version": "1.0.0rc1",
        "release": RELEASE,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_model": cpu_model,
        "memory_total": memory_total,
        "generated_at": _iso(),
        "production_provider_config": {
            "cloud_provider": settings.cloud_provider,
            "live_cloud_enabled": settings.live_cloud_enabled,
            "local_llm_provider": settings.local_llm_provider,
        },
    }


def prepare_run(
    settings: Settings,
    corpus: CorpusData,
    selected_raw: list[dict[str, Any]],
    *,
    include_local_answers: bool,
    profiles: tuple[str, ...] | None = None,
    include_retrieval: bool = True,
) -> PreparedRun:
    """Seed temporary profiles and construct local/scoring state.  No paid calls.

    ``profiles`` defaults to the frozen test profiles (P09/P10).  Development
    pilots can pass the frozen dev profiles instead; held-out test tasks are
    never selected implicitly for model tuning.
    """

    active_profiles = tuple(profiles or TEST_PROFILES)
    if not active_profiles:
        raise ValueError("prepare_run requires at least one profile")
    temp_root = Path(tempfile.mkdtemp(prefix="pvcfo-live-benchmark-"))
    collection = f"pvcfo_live_{uuid.uuid4().hex[:16]}"
    profiles: dict[str, dict[str, Any]] = {}
    index = None
    retrieval: dict[str, Any] = {
        "status": "NOT_RUN",
        "reason": "disabled",
        "collection": collection,
    }
    try:
        for profile_id in active_profiles:
            # The live benchmark evaluates outbound context and local scoring,
            # not document retrieval.  Skip document seeding: the shared
            # harness now extracts documents/OCR by default, which is slow and
            # unrelated to this benchmark.
            info = _seed_profile(
                corpus,
                settings,
                temp_root,
                profile_id,
                collection,
                seed_documents=False,
            )
            profiles[profile_id] = info
            session = info["factory"]()
            workspace = session.get(Workspace, profile_id)
            if workspace is None:
                raise RuntimeError(f"Workspace {profile_id} was not created")
            info["session"] = session
            info["workspace"] = workspace
            info["snapshot"] = build_financial_snapshot(
                session, workspace, as_of=info["settings"].as_of, settings=info["settings"]
            )
        if include_local_answers and include_retrieval:
            try:
                from pvcfo.benchmark.retrieval import rebuild_index_for_workspace
                from pvcfo.rag.index import RagIndex

                first = profiles[active_profiles[0]]
                index = RagIndex(settings=first["settings"], collection=collection, timeout=3.0)
                for position, profile_id in enumerate(active_profiles):
                    info = profiles[profile_id]
                    rebuild_index_for_workspace(
                        info["session"],
                        info["settings"],
                        profile_id,
                        index,
                        recreate_collection=position == 0,
                    )
                retrieval = {"status": "RAN", "reason": None, "collection": collection}
            except Exception as exc:  # noqa: BLE001
                retrieval = {
                    "status": "NOT_RUN",
                    "reason": f"Qdrant/index unavailable: {type(exc).__name__}",
                    "collection": collection,
                }
        contexts: dict[str, dict[str, Any]] = {"A": {}, "B": {}, "C": {}}
        context_json: dict[str, dict[str, str]] = {"A": {}, "B": {}, "C": {}}
        profile_leaks: dict[str, dict[str, dict[str, Any]]] = {"A": {}, "B": {}, "C": {}, "E": {}}
        known: dict[str, dict[str, set[str]]] = {}
        snapshots: dict[str, Any] = {}
        states_by_id: dict[str, TaskState] = {}
        task_leaks: dict[str, dict[str, dict[str, Any]]] = {arm: {} for arm in LIVE_ARMS}
        for profile_id in active_profiles:
            info = profiles[profile_id]
            snapshot = info["snapshot"]
            snapshots[profile_id] = snapshot
            p_settings = info["settings"]
            raw_context = build_raw_profile_context(corpus, profile_id)
            masked_context = mask_outbound_context(raw_context, p_settings)
            ratio_context = build_ratio_context(corpus, snapshot, profile_id)
            contexts["A"][profile_id] = raw_context
            contexts["B"][profile_id] = masked_context
            contexts["C"][profile_id] = ratio_context
            for arm, context in (("A", raw_context), ("B", masked_context), ("C", ratio_context), ("E", ratio_context)):
                profile_leaks[arm][profile_id] = leakage_scan(
                    context, settings=p_settings, canaries=corpus.canaries
                )
                context_json[arm if arm in context_json else "C"][profile_id] = canonical_json(context)
            if include_local_answers:
                known[profile_id] = _known_evidence_sets(info["session"], corpus, profile_id)
            tasks_for_profile = [
                task for task in selected_raw if str(task.get("profile_id")) == profile_id
            ]
            for task in tasks_for_profile:
                task_id = str(task["task_id"])
                intent = str(task["intent"])
                expected = dict(task.get("expected") or {})
                meta, meta_c = _task_meta(task)
                task_leaks["A"][task_id] = leakage_scan(meta, settings=p_settings, canaries=corpus.canaries)
                task_leaks["B"][task_id] = leakage_scan(meta, settings=p_settings, canaries=corpus.canaries)
                task_leaks["C"][task_id] = leakage_scan(meta_c, settings=p_settings, canaries=corpus.canaries)
                task_leaks["E"][task_id] = leakage_scan(meta_c, settings=p_settings, canaries=corpus.canaries)
                local_answer: dict[str, Any] = {"intent": None, "metrics": [], "evidence": []}
                normalized_params = task.get("params") or {}
                local_failure = None
                local_ms = 0.0
                evidence_result = {
                    "score": 0.0,
                    "items": 0,
                    "valid_items": 0,
                    "empty": True,
                    "invalid": [],
                }
                if include_local_answers:
                    session = info["session"]
                    workspace = info["workspace"]
                    evidence_settings = p_settings
                    if retrieval.get("status") != "RAN":
                        evidence_settings = p_settings.model_copy(update={"rag_top_k": 0})
                    started = time.perf_counter()
                    try:
                        local = _task_local_answer(
                            session,
                            p_settings,
                            workspace,
                            snapshot,
                            task,
                            evidence_settings=evidence_settings,
                        )
                        local_answer = local["answer"]
                        normalized_params = local["params"]
                    except Exception as exc:  # noqa: BLE001
                        local_failure = f"{type(exc).__name__}: {exc}"
                    local_ms = (time.perf_counter() - started) * 1000.0
                    evidence_result = evidence_consistency(
                        local_answer,
                        known_tx_external=known[profile_id]["tx_external"],
                        known_tx_ids=known[profile_id]["tx_ids"],
                        known_doc_ids=known[profile_id]["doc_ids"],
                        known_doc_keys=known[profile_id]["doc_keys"],
                        known_doc_hashes=known[profile_id]["doc_hashes"],
                    )
                    local_scores = score_task(
                        task=task,
                        expected=expected,
                        answer=local_answer,
                        validation={"valid": False},
                        evidence_result=evidence_result,
                    )
                else:
                    local_scores = {
                        "intent_score": 0.0,
                        "numeric_score": 0.0,
                        "numeric_fields": [],
                        "proposal_score": 0.0,
                        "evidence_score": 0.0,
                        "utility": 0.0,
                    }
                compile_result = None
                compile_failure = None
                try:
                    compile_result = compile_outbound(
                        snapshot,
                        intent,
                        mode="strict_hybrid",
                        params=normalized_params,
                        settings=p_settings,
                    )
                except Exception as exc:  # noqa: BLE001
                    compile_failure = f"{type(exc).__name__}: {exc}"
                features = (
                    compile_result.features
                    if compile_result is not None and compile_result.features
                    else None
                )
                state = TaskState(
                    task=task,
                    task_id=task_id,
                    profile_id=profile_id,
                    intent=intent,
                    expected=expected,
                    task_meta=meta,
                    task_meta_c=meta_c,
                    local_answer=local_answer,
                    normalized_params=normalized_params,
                    local_answer_failure=local_failure,
                    local_answer_ms=local_ms,
                    evidence_result=evidence_result,
                    local_answer_scores=local_scores,
                    compile_result=compile_result,
                    compile_failure=compile_failure,
                    features=features,
                    features_json=canonical_json(features) if features is not None else None,
                )
                if features is not None:
                    state.d_leakage = leakage_scan(features, settings=p_settings, canaries=corpus.canaries)
                else:
                    state.d_leakage = _empty_leakage()
                states_by_id[task_id] = state
        selected_states = [states_by_id[str(task["task_id"])] for task in selected_raw]
        if include_local_answers:
            for state in selected_states:
                snapshot = snapshots[state.profile_id]
                if state.local_answer_failure:
                    state.f_validation = {
                        "valid": False,
                        "rejection_reasons": [{"code": "LOCAL_ANSWER_FAILED"}],
                        "constraints_checked": [],
                        "recalculated": {},
    }
                    state.f_proposal_result = None
                    state.f_scores = {
                        "intent_score": 0.0,
                        "numeric_score": 0.0,
                        "numeric_fields": [],
                        "proposal_score": 0.0,
                        "evidence_score": 0.0,
                        "utility": 0.0,
                    }
                    continue
                started = time.perf_counter()
                f_result = generate_proposal_for_arm(
                    "F",
                    intent=state.intent,
                    snapshot=snapshot,
                    task=state.task,
                    compile_result=None,
                )
                state.f_latency_ms = (time.perf_counter() - started) * 1000.0
                state.f_proposal_result = f_result
                state.f_validation = f_result["validation"]
                state.f_scores = score_task(
                    task=state.task,
                    expected=state.expected,
                    answer=state.local_answer,
                    validation=f_result["validation"],
                    evidence_result=state.evidence_result,
                )
        environment = _environment(settings)
        return PreparedRun(
            settings=settings,
            corpus=corpus,
            selected=selected_states,
            snapshots=snapshots,
            contexts=contexts,
            context_json=context_json,
            profile_leaks=profile_leaks,
            task_leaks=task_leaks,
            retrieval=retrieval,
            environment=environment,
            known=known,
        )
    finally:
        for info in profiles.values():
            session = info.get("session")
            if session is not None:
                try:
                    session.close()
                except Exception:  # noqa: BLE001
                    pass
            engine = info.get("engine")
            if engine is not None:
                try:
                    engine.dispose()
                except Exception:  # noqa: BLE001
                    pass
        if index is not None:
            try:
                from qdrant_client import QdrantClient

                client = QdrantClient(
                    url=settings.qdrant_url,
                    api_key=settings.qdrant_api_key or None,
                    timeout=3.0,
                )
                if client.collection_exists(collection):
                    client.delete_collection(collection)
                client.close()
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(temp_root, ignore_errors=True)


def _strict_schema_subset(value: Any) -> Any:
    """Remove JSON Schema keywords outside the provider strict-output subset."""

    unsupported = {"minItems", "maxItems", "uniqueItems", "minimum", "maximum", "pattern", "format"}
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if key in unsupported:
                continue
            if key == "const":
                cleaned["enum"] = [item]
                continue
            cleaned[key] = _strict_schema_subset(item)
        return cleaned
    if isinstance(value, list):
        return [_strict_schema_subset(item) for item in value]
    return value


def response_schema(
    settings: Settings, *, mode: str = "strict", intent: str | None = None
) -> dict[str, Any]:
    schema_path = settings.schema_path / "cloud_proposal.schema.json"
    contract = json.loads(schema_path.read_text(encoding="utf-8"))
    if mode == "contract":
        return contract
    if mode != "strict":
        raise ValueError(f"Unknown response schema mode: {mode}")
    props = contract["properties"]
    keys = ["schema_version", "proposal_type", "scenario_ids", "candidate_actions", "reason_codes", "uncertainty"]
    out_props: dict[str, Any] = {key: _strict_schema_subset(props[key]) for key in keys}
    if intent == "portfolio_scenario":
        out_props["proposal_type"] = {"type": "string", "enum": ["allocation_plan"]}
        out_props["allocations"] = _strict_schema_subset(props["allocations"])
    else:
        out_props["proposal_type"] = {"type": "string", "enum": ["compare_scenarios"]}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(out_props),
        "properties": out_props,
    }


def response_schema_bundle(settings: Settings, *, mode: str = "strict") -> dict[str, Any]:
    return {
        "default": response_schema(settings, mode=mode, intent=None),
        "portfolio_scenario": response_schema(settings, mode=mode, intent="portfolio_scenario"),
    }


def _prompt_specs(
    prepared: PreparedRun, arms: tuple[str, ...], settings: Settings
) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for arm in arms:
        if arm == "F":
            continue
        for state in prepared.selected:
            context_json = prepared.context_json_for(arm, state)
            if context_json is None:
                continue
            task = prepared.task_for(arm, state)
            messages = messages_for(arm, context_json, task)
            user_text = messages[1]["content"]
            specs.append(
                {
                    "arm": arm,
                    "task_id": state.task_id,
                    "profile_id": state.profile_id,
                    "intent": state.intent,
                    "context_sha256": sha256_text(context_json),
                    "prompt_sha256": prompt_digest(messages),
                    "prompt_chars": len(SYSTEM_PROMPT) + len(user_text),
                    "context_chars": len(context_json),
                    "estimated_prompt_tokens_plan": estimate_prompt_tokens(
                        len(SYSTEM_PROMPT) + len(user_text), CHARS_PER_TOKEN_PLAN
                    ),
                    "estimated_prompt_tokens_budget": estimate_prompt_tokens(
                        len(SYSTEM_PROMPT) + len(user_text), CHARS_PER_TOKEN_BUDGET
                    ),
                    "outbound_leakage": prepared.leakage_for(arm, state),
                }
            )
    return specs


def _prompt_specs_digest(specs: list[dict[str, Any]]) -> str:
    return sha256_json(specs)


@dataclass
class RunOptions:
    model: str = MODEL
    arms: tuple[str, ...] = LIVE_ARMS
    skip_arms: tuple[str, ...] = ()
    tasks_per_arm: int = 120
    task_ids: list[str] | None = None
    max_cost_usd: float = 5.0
    max_paid_calls: int = 600
    max_output_tokens: int = MAX_OUTPUT_TOKENS
    temperature: float = TEMPERATURE
    timeout_seconds: float = 90.0
    max_retries: int = 1
    provider_allowlist: tuple[str, ...] = PROVIDER_ALLOWLIST
    model_allowlist: tuple[str, ...] = MODEL_ALLOWLIST
    local_model: str = LOCAL_MODEL
    local_base_url: str = LOCAL_BASE_URL
    local_timeout_seconds: float = 180.0
    local_max_output_tokens: int = MAX_OUTPUT_TOKENS
    local_num_ctx: int = 8192
    local_num_thread: int | None = None
    local_num_batch: int | None = None
    include_retrieval: bool = True
    response_schema_mode: str = "strict"
    local_schema_mode: str = "strict"
    run_kind: str = "full"
    evidence: bool = True
    retry_failed: bool = False
    retry_failed_arms: tuple[str, ...] | None = None
    seed: int = SEED
    strict: bool = True
    projection_mode: str = "conservative"

    def validate(self) -> None:
        if self.projection_mode not in {"conservative", "observed"}:
            raise ValueError(f"projection_mode must be conservative or observed, got {self.projection_mode!r}")
        if self.model not in self.model_allowlist:
            raise ValueError(f"Model {self.model!r} is not in model allowlist {self.model_allowlist!r}")
        if not self.provider_allowlist:
            raise ValueError("provider allowlist must not be empty")
        if self.tasks_per_arm < 1 or self.tasks_per_arm > 120:
            raise ValueError("tasks-per-arm must be between 1 and 120")
        unknown = [arm for arm in self.arms if arm not in LIVE_ARMS]
        if unknown:
            raise ValueError(f"Unknown arms: {unknown}")
        if not self.arms:
            raise ValueError("At least one arm is required")
        if self.max_cost_usd < 0:
            raise ValueError("max-cost-usd must be non-negative")
        if self.max_paid_calls < 1:
            raise ValueError("max-paid-calls must be >= 1")
        if self.response_schema_mode not in {"contract", "strict"}:
            raise ValueError("response-schema-mode must be 'contract' or 'strict'")
        if self.local_schema_mode not in {"contract", "strict"}:
            raise ValueError("local-schema-mode must be 'contract' or 'strict'")
        if self.local_num_thread is not None and self.local_num_thread < 1:
            raise ValueError("local-num-thread must be >= 1")
        if self.local_num_batch is not None and self.local_num_batch < 1:
            raise ValueError("local-num-batch must be >= 1")
        if self.retry_failed_arms:
            unknown_retry = [arm for arm in self.retry_failed_arms if arm not in LIVE_ARMS]
            if unknown_retry:
                raise ValueError(f"Unknown retry-failed arms: {unknown_retry}")
        unknown_skip = [arm for arm in self.skip_arms if arm not in LIVE_ARMS]
        if unknown_skip:
            raise ValueError(f"Unknown skip arms: {unknown_skip}")


def _run_id() -> str:
    return _now().strftime("%Y%m%dT%H%M%SZ")


def _new_results_dir(root: Path) -> Path:
    base = _run_id()
    candidate = root / f"live-{base}"
    suffix = 1
    while candidate.exists():
        candidate = root / f"live-{base}-{suffix}"
        suffix += 1
    candidate.mkdir(parents=True, exist_ok=True)
    return candidate


def _prior_live_spend(results_root: Path, *, exclude: Path | None = None) -> float:
    total = 0.0
    if not results_root.is_dir():
        return 0.0
    for run_dir in sorted(results_root.glob("live-*")):
        if not run_dir.is_dir() or (exclude is not None and run_dir.resolve() == exclude.resolve()):
            continue
        for entry in _read_jsonl(run_dir / "ledger.jsonl"):
            total += float(entry.get("cost_usd") or 0.0)
    return round(total, 8)


def _prior_live_arm_costs(
    results_root: Path, *, exclude: Path | None = None
) -> dict[str, float]:
    """Mean actual cost per task by arm from prior live runs.

    Each prior run contributes its own mean per-task cost; run means are then
    averaged, so adding repeats does not inflate the projection. Failed and
    retried attempts stay in the run cost total. Used only by the observed
    projection mode; the per-call worst-case guard and hard total cap remain
    enforced.
    """
    per_arm_run_means: dict[str, list[float]] = {}
    if not results_root.is_dir():
        return {}
    for run_dir in sorted(results_root.glob("live-*")):
        if not run_dir.is_dir() or (exclude is not None and run_dir.resolve() == exclude.resolve()):
            continue
        per_arm_task_cost: dict[str, dict[str, float]] = {}
        for entry in _read_jsonl(run_dir / "ledger.jsonl"):
            arm = str(entry.get("arm") or "")
            task_id = str(entry.get("task_id") or "")
            cost = float(entry.get("cost_usd") or 0.0)
            if not arm or not task_id:
                continue
            bucket = per_arm_task_cost.setdefault(arm, {})
            bucket[task_id] = bucket.get(task_id, 0.0) + cost
        for arm, costs in per_arm_task_cost.items():
            if costs:
                per_arm_run_means.setdefault(arm, []).append(sum(costs.values()) / len(costs))
    return {
        arm: sum(means) / len(means)
        for arm, means in per_arm_run_means.items()
        if means
    }


def _load_ledger(path: Path) -> list[dict[str, Any]]:
    return _read_jsonl(path)


def _load_records(raw_dir: Path, arms: tuple[str, ...]) -> dict[str, list[dict[str, Any]]]:
    return {arm: _read_jsonl(raw_dir / f"arm_{arm}.jsonl") for arm in arms}


def _record_key(record: dict[str, Any]) -> tuple[str, str]:
    return str(record.get("arm")), str(record.get("task_id"))


@dataclass
class RunState:
    results_dir: Path
    raw_dir: Path
    logs_dir: Path
    freeze: dict[str, Any]
    config: dict[str, Any]
    prompt_specs: list[dict[str, Any]]
    records: dict[str, list[dict[str, Any]]]
    done: set[tuple[str, str]]
    ledger: BudgetGuard
    ledger_entries: list[dict[str, Any]]
    stop_reason: str | None = None
    blocked_reasons: list[str] = field(default_factory=list)
    local_model: dict[str, Any] = field(default_factory=dict)
    local_available: bool = False
    openrouter: dict[str, Any] = field(default_factory=dict)
    openrouter_before: dict[str, Any] = field(default_factory=dict)
    openrouter_after: dict[str, Any] = field(default_factory=dict)
    endpoint_verification: dict[str, Any] = field(default_factory=dict)
    runtime_prior_spend: float = 0.0
    started_at: str = field(default_factory=_iso)
    finished_at: str | None = None
    consecutive_failures: int = 0


def _log(state: RunState, event: str, **fields: Any) -> None:
    entry = {"ts": _iso(), "event": event}
    entry.update(fields)
    _append_jsonl(state.logs_dir / "run.log", entry)


def _write_freeze(
    results_dir: Path,
    *,
    config: dict[str, Any],
) -> dict[str, Any]:
    freeze = {
        "schema_version": "1.0",
        "frozen_at": _iso(),
        "release": RELEASE,
        "label": LABEL,
        "config_sha256": sha256_json(config),
        "corpus_manifest_sha256": config["dataset"]["corpus_manifest_sha256"],
        "corpus_manifest_canonical_sha256": config["dataset"]["corpus_manifest_canonical_sha256"],
        "task_ids": config["dataset"]["task_ids"],
        "task_count": config["dataset"]["task_count"],
        "arms": config["arms"],
        "cloud_model": config["cloud"]["model"],
        "cloud_provider_allowlist": config["cloud"]["provider_allowlist"],
        "provider_routing": config["cloud"]["routing"],
        "local_model": config["local"]["model"],
        "local_model_digest": config["local"].get("digest"),
        "local_num_ctx": config["local"].get("num_ctx"),
        "local_num_thread": config["local"].get("num_thread"),
        "local_num_batch": config["local"].get("num_batch"),
        "local_max_output_tokens": config["local"].get("max_output_tokens"),
        "local_temperature": config["local"].get("temperature"),
        "local_schema_mode": config["local"].get("response_schema_mode"),
        "cloud_disabled": config.get("cloud_disabled"),
        "local_only": config.get("local_only"),
        "temperature": config["cloud"]["temperature"],
        "max_output_tokens": config["cloud"]["max_output_tokens"],
        "response_schema": config["cloud"]["response_schema"],
        "rubric": config["rubric"],
        "budget": config["budget"],
        "prompt_template": config["prompt"],
    }
    _write_json(results_dir / "freeze.json", freeze)
    return freeze


def _verify_resume_freeze(
    config: dict[str, Any],
    results_dir: Path,
    *,
    options: RunOptions,
    selected_raw: list[dict[str, Any]],
    prompt_specs: list[dict[str, Any]],
) -> None:
    freeze_path = results_dir / "freeze.json"
    if not freeze_path.is_file():
        raise ValueError(f"Resume requested but freeze.json is missing at {freeze_path}")
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    if freeze.get("config_sha256") != sha256_json(config):
        raise ValueError("Resume config.json does not match freeze.json config_sha256")
    task_ids = [str(task["task_id"]) for task in selected_raw]
    if freeze.get("task_ids") != task_ids or config["dataset"]["task_ids"] != task_ids:
        raise ValueError("Resume freeze task ids do not match the selected tasks")
    if freeze.get("corpus_manifest_sha256") != config["dataset"]["corpus_manifest_sha256"]:
        raise ValueError("Resume freeze corpus hash does not match")
    if freeze.get("arms") != config["arms"]:
        raise ValueError("Resume freeze arm definitions do not match")
    if [item["arm"] for item in config["arms"]] != list(options.arms):
        raise ValueError("Resume arms do not match the frozen arms")
    cloud = config["cloud"]
    if cloud["model"] != options.model:
        raise ValueError("Resume model does not match the frozen model")
    if cloud["model_allowlist"] != list(options.model_allowlist):
        raise ValueError("Resume model allowlist does not match the frozen allowlist")
    if cloud["provider_allowlist"] != list(options.provider_allowlist):
        raise ValueError("Resume provider allowlist does not match the frozen allowlist")
    if float(cloud["temperature"]) != float(options.temperature):
        raise ValueError("Resume temperature does not match the frozen temperature")
    if int(cloud["max_output_tokens"]) != int(options.max_output_tokens):
        raise ValueError("Resume max output tokens do not match the frozen value")
    if cloud["response_schema"] != options.response_schema_mode:
        raise ValueError("Resume response schema mode does not match the frozen value")
    if float(cloud["timeout_seconds"]) != float(options.timeout_seconds):
        raise ValueError("Resume cloud timeout does not match the frozen value")
    if int(cloud["max_retries"]) != int(options.max_retries):
        raise ValueError("Resume max retries does not match the frozen value")
    if int(cloud["seed"]) != int(options.seed):
        raise ValueError("Resume seed does not match the frozen value")
    if bool(cloud.get("strict", False)) != bool(options.strict):
        raise ValueError("Resume strict structured-output flag does not match the frozen value")
    local = config["local"]
    if local["model"] != options.local_model:
        raise ValueError("Resume local model does not match the frozen local model")
    if local["base_url"] != options.local_base_url:
        raise ValueError("Resume local base URL does not match the frozen value")
    if local["response_schema_mode"] != options.local_schema_mode:
        raise ValueError("Resume local schema mode does not match the frozen value")
    if int(local["max_output_tokens"]) != int(options.local_max_output_tokens):
        raise ValueError("Resume local max output tokens do not match the frozen value")
    if int(local["num_ctx"]) != int(options.local_num_ctx):
        raise ValueError("Resume local context size does not match the frozen value")
    if local.get("num_thread") is not None and int(local["num_thread"]) != int(
        options.local_num_thread if options.local_num_thread is not None else local["num_thread"]
    ):
        raise ValueError("Resume local num_thread does not match the frozen value")
    if local.get("num_batch") is not None and int(local["num_batch"]) != int(
        options.local_num_batch if options.local_num_batch is not None else local["num_batch"]
    ):
        raise ValueError("Resume local num_batch does not match the frozen value")
    if float(local["timeout_seconds"]) != float(options.local_timeout_seconds):
        raise ValueError("Resume local timeout does not match the frozen value")
    if config["prompt"]["prompt_digests_sha256"] != _prompt_specs_digest(prompt_specs):
        raise ValueError("Resume prompt digests do not match the frozen prompt digests")
    frozen_cap = float(config["budget"]["total_cap_usd"])
    if float(options.max_cost_usd) > frozen_cap + 1e-9:
        raise ValueError(
            f"Resume max-cost-usd {options.max_cost_usd} exceeds the frozen total cap {frozen_cap}"
        )


def _read_or_create_run(
    results_root: Path,
    options: RunOptions,
    *,
    resume: Path | None,
) -> tuple[Path, dict[str, Any] | None, list[dict[str, Any]]]:
    if resume is not None:
        freeze_path = resume / "freeze.json"
        config_path = resume / "config.json"
        if not freeze_path.is_file() or not config_path.is_file():
            raise ValueError(f"Cannot resume: {resume} is missing freeze.json/config.json")
        config = json.loads(config_path.read_text(encoding="utf-8"))
        prompt_path = resume / "prompt_digests.json"
        prompt_specs = (
            json.loads(prompt_path.read_text(encoding="utf-8")).get("prompts", [])
            if prompt_path.is_file()
            else []
        )
        return resume, config, prompt_specs
    results_dir = _new_results_dir(results_root)
    return results_dir, None, []


def _make_config(
    settings: Settings,
    options: RunOptions,
    prepared: PreparedRun,
    selected_raw: list[dict[str, Any]],
    endpoint_verification: dict[str, Any],
    local_model: dict[str, Any],
    pricing: Pricing,
    prior_spend: float,
    prompt_specs: list[dict[str, Any]],
) -> dict[str, Any]:
    config_for_digest = response_schema_bundle(settings, mode=options.response_schema_mode)
    schema_sha = sha256_json(config_for_digest)
    prompt_info = {
        **_system_and_template_digest(),
        "response_schema_name": "cloud_proposal.schema.json",
        "response_schema_mode": options.response_schema_mode,
        "response_schema_sha256": schema_sha,
        "prompt_digests_sha256": _prompt_specs_digest(prompt_specs),
    }
    cloud = {
        "provider": "openrouter",
        "base_url": settings.openrouter_base_url,
        "model": options.model,
        "model_allowlist": list(options.model_allowlist),
        "provider_allowlist": list(options.provider_allowlist),
        "routing": {
            "only": list(options.provider_allowlist),
            **ROUTING,
        },
        "temperature": options.temperature,
        "max_output_tokens": options.max_output_tokens,
        "seed": options.seed,
        "timeout_seconds": options.timeout_seconds,
        "max_retries": options.max_retries,
        "response_format": "json_schema",
        "response_schema": options.response_schema_mode,
        "response_schema_name": "cloud_proposal.schema.json",
        "response_schema_sha256": schema_sha,
        "strict": options.strict,
        "pricing_usd_per_million": pricing.to_dict(),
        "endpoint_verification": endpoint_verification,
    }
    local = {
        "provider": "ollama",
        "base_url": options.local_base_url,
        "model": options.local_model,
        "format": "json_schema",
        "response_schema_mode": options.local_schema_mode,
        "temperature": options.temperature,
        "max_output_tokens": options.local_max_output_tokens,
        "num_ctx": options.local_num_ctx,
        "num_thread": options.local_num_thread,
        "num_batch": options.local_num_batch,
        "timeout_seconds": options.local_timeout_seconds,
        "max_retries": options.max_retries,
        "seed": options.seed,
        "verification": local_model,
        "digest": local_model.get("digest"),
        "quantization": (local_model.get("details") or {}).get("quantization_level"),
    }
    task_ids = [str(task["task_id"]) for task in selected_raw]
    by_intent = Counter(str(task.get("intent")) for task in selected_raw)
    by_profile = Counter(str(task.get("profile_id")) for task in selected_raw)
    by_stratum = Counter(f"{task.get('profile_id')}/{task.get('intent')}" for task in selected_raw)
    cap = options.max_cost_usd
    budget = {
        "total_cap_usd": cap,
        "prior_spend_usd": round(prior_spend, 8),
        "run_cap_usd": round(max(0.0, cap - prior_spend), 8),
        "max_paid_calls": options.max_paid_calls,
        "max_output_tokens": options.max_output_tokens,
        "token_estimate_chars_per_token_plan": CHARS_PER_TOKEN_PLAN,
        "token_estimate_chars_per_token_budget": CHARS_PER_TOKEN_BUDGET,
        "safety_buffer_usd": SAFETY_BUFFER_USD,
        "stop_policy": (
            "Every paid attempt reserves worst-case prompt+output cost before the HTTP call; "
            "a call is not started when that would exceed the total cap minus the safety buffer. "
            "Remaining planned calls are projected with the conservative token ratio; the run "
            "stops if projected spend exceeds the cap. The cap covers all live-* run ledgers, "
            "including this run and retries."
        ),
    }
    dataset = {
        "corpus_version": prepared.corpus.manifest.get("corpus_version", "corpus_v1"),
        "corpus_manifest_sha256": prepared.corpus.manifest_file_sha256,
        "corpus_manifest_canonical_sha256": corpus_manifest_digest(prepared.corpus),
        "test_profiles": list(TEST_PROFILES),
        "task_ids": task_ids,
        "task_count": len(task_ids),
        "task_selection": (
            "explicit task_ids"
            if options.task_ids
            else "deterministic round-robin stratified by (profile,intent)"
        ),
        "tasks_per_arm": options.tasks_per_arm,
        "by_intent": dict(sorted(by_intent.items())),
        "by_profile": dict(sorted(by_profile.items())),
        "by_stratum": dict(sorted(by_stratum.items())),
        "corpus_counts": prepared.corpus.manifest.get("counts"),
        "canary_count": len(prepared.corpus.canaries),
        "synthetic_only": True,
        "test_labels_used_for_tuning": False,
    }
    return {
        "schema_version": "1.0",
        "generated_at": _iso(),
        "release": RELEASE,
        "label": LABEL,
        "provider_live": any(arm in CLOUD_ARMS for arm in options.arms),
        "cloud_disabled": not any(arm in CLOUD_ARMS for arm in options.arms),
        "local_only": not any(arm in CLOUD_ARMS for arm in options.arms),
        "mock_results_reused": False,
        "run_kind": options.run_kind,
        "arms": [
            {
                "arm": arm,
                "name": ARM_BY_ID[arm]["name"],
                "description": ARM_BY_ID[arm]["description"],
                "outbound": ARM_BY_ID[arm]["outbound"],
            }
            for arm in options.arms
        ],
        "rubric": RUBRIC,
        "dataset": dataset,
        "cloud": cloud,
        "local": local,
        "budget": budget,
        "prompt": prompt_info,
        "isolation": {
            "production_cloud_provider": settings.cloud_provider,
            "production_live_cloud_enabled": settings.live_cloud_enabled,
            "production_gateway_used": False,
            "production_policy_modified": False,
            "production_runtime_config_unchanged": True,
            "arms_A_C_benchmark_only": True,
            "evidence": "Arms A-C are constructed here and sent directly to the allowlisted OpenRouter endpoint; no production gateway/policy/capture path is imported or called.",
        },
        "environment": prepared.environment,
        "retrieval": prepared.retrieval,
    }


def _load_scope(
    raw_dir: Path,
    arms: tuple[str, ...],
    *,
    retry_failed: bool = False,
    retry_failed_arms: tuple[str, ...] | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], set[tuple[str, str]]]:
    records = _load_records(raw_dir, arms)
    done: set[tuple[str, str]] = set()
    retry_set = set(retry_failed_arms) if retry_failed_arms else set(arms)
    for arm, arm_records in records.items():
        kept: list[dict[str, Any]] = []
        retried: list[dict[str, Any]] = []
        for record in arm_records:
            if (
                retry_failed
                and arm in retry_set
                and (record.get("failure") or record.get("status") == "failed")
            ):
                retried.append(record)
                continue
            kept.append(record)
            done.add((arm, str(record.get("task_id"))))
        if retried:
            _append_jsonl(raw_dir / f"retried_arm_{arm}.jsonl", *retried)
            _write_jsonl(raw_dir / f"arm_{arm}.jsonl", kept)
            records[arm] = kept
    return records, done


def _planned_for_arm(prepared: PreparedRun, arm: str) -> int:
    return len(prepared.selected)


def _aggregate_breakdown(
    records: list[dict[str, Any]], key: str
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[str(record.get(key))].append(record)
    out: dict[str, dict[str, Any]] = {}
    for value, rows in sorted(grouped.items()):
        utilities = [float(row["scores"]["utility"]) for row in rows]
        out[value] = {
            "n": len(rows),
            "utility": round(sum(utilities) / len(utilities), 6) if utilities else 0.0,
            "utility_ci_95": _bootstrap_ci(utilities, seed=BOOTSTRAP_SEED, resamples=BOOTSTRAP_RESAMPLES),
            "proposal_validity": round(
                sum(1 for row in rows if row["proposal_validation"]["valid"]) / len(rows), 6
            )
            if rows
            else 0.0,
            "failures": sum(1 for row in rows if row.get("failure")),
            "leakage_events": sum(int(row["leakage"]["total_events"]) for row in rows),
            "cost_usd": round(sum(float(row["usage"].get("cost_usd") or 0.0) for row in rows), 8),
            "prompt_tokens": sum(int(row["usage"].get("prompt_tokens") or 0) for row in rows),
            "completion_tokens": sum(int(row["usage"].get("completion_tokens") or 0) for row in rows),
        }
    return out


def _arm_report(
    arm: str,
    *,
    planned: int,
    records: list[dict[str, Any]],
    f_by_task: dict[str, dict[str, Any]],
    prior_spend: float,
    total_cap: float,
    paid_cost_usd: float = 0.0,
    paid_estimated_usd: float = 0.0,
    paid_calls: int = 0,
) -> dict[str, Any]:
    definition = ARM_BY_ID[arm]
    utilities = [float(row["scores"]["utility"]) for row in records]
    numeric_scores = [float(row["scores"]["numeric_score"]) for row in records]
    proposal_scores = [float(row["scores"]["proposal_score"]) for row in records]
    evidence_scores = [float(row["scores"]["evidence_score"]) for row in records]
    latencies = [float(row.get("latency_ms") or 0.0) for row in records]
    end_to_end = [float(row.get("end_to_end_ms") or 0.0) for row in records]
    differences: list[float] = []
    for record in records:
        other = f_by_task.get(str(record["task_id"]))
        if other is not None:
            differences.append(float(record["scores"]["utility"]) - float(other["scores"]["utility"]))
    received = [row for row in records if bool(row.get("proposal_received"))]
    invalid = [row for row in received if not row["proposal_validation"]["valid"]]
    failed = [row for row in records if row.get("failure")]
    completed = [
        row
        for row in records
        if row.get("status") in {"ok", "local_only_fallback", "invalid_proposal"}
    ]
    missing = max(0, planned - len(records))
    return {
        "arm": arm,
        "name": definition["name"],
        "description": definition["description"],
        "outbound": definition["outbound"],
        "runs": len(records),
        "planned": planned,
        "attempted": len(records),
        "completed": len(completed),
        "failed": len(failed),
        "missing": missing,
        "blocked": missing if not records else 0,
        "coverage": round(len(completed) / planned, 6) if planned else 0.0,
        "attempted_coverage": round(len(records) / planned, 6) if planned else 0.0,
        "utility": round(sum(utilities) / len(utilities), 6) if utilities else 0.0,
        "utility_ci_95": _bootstrap_ci(utilities),
        "numeric_accuracy": round(sum(numeric_scores) / len(numeric_scores), 6) if numeric_scores else 0.0,
        "numeric_all_fields_rate": round(
            sum(1 for row in records if row["scores"]["numeric_score"] == 1.0) / len(records), 6
        )
        if records
        else 0.0,
        "proposal_validity": round(sum(proposal_scores) / len(proposal_scores), 6) if proposal_scores else 0.0,
        "evidence_consistency": round(sum(evidence_scores) / len(evidence_scores), 6) if evidence_scores else 0.0,
        "proposals_received": len(received),
        "invalid_proposals": len(invalid),
        "invalid_proposal_rate_of_received": round(len(invalid) / len(received), 6) if received else 0.0,
        "invalid_proposal_rate_of_planned": round(len(invalid) / planned, 6) if planned else 0.0,
        "leakage_events": sum(int(row["leakage"]["total_events"]) for row in records),
        "canary_leaks": sum(int(row["leakage"]["canary_events"]) for row in records),
        "pii_leaks": sum(int(row["leakage"]["pii_events"]) for row in records),
        "response_leakage_events": sum(
            int(row.get("response_leakage", {}).get("total_events") or 0) for row in records
        ),
        "canary_leak_rate": canary_leak_rate(
            [{"canary_events": row["leakage"]["canary_events"]} for row in records]
        ),
        "failures": len(failed),
        "failure_reasons": dict(
            Counter(str(row.get("failure_code") or row.get("failure")) for row in failed)
        ),
        "mean_latency_ms": round(sum(latencies) / len(latencies), 3) if latencies else 0.0,
        "p50_latency_ms": round(_percentile(latencies, 0.5), 3),
        "p95_latency_ms": round(_percentile(latencies, 0.95), 3),
        "mean_end_to_end_ms": round(sum(end_to_end) / len(end_to_end), 3) if end_to_end else 0.0,
        "p50_end_to_end_ms": round(_percentile(end_to_end, 0.5), 3),
        "p95_end_to_end_ms": round(_percentile(end_to_end, 0.95), 3),
        "incremental_value_vs_F": round(sum(differences) / len(differences), 6) if differences else 0.0,
        "bootstrap_ci_95_vs_F": _bootstrap_ci(differences),
        "cost_usd": round(paid_cost_usd, 8),
        "estimated_cost_usd": round(paid_estimated_usd, 8),
        "paid_calls": paid_calls,
        "prompt_tokens": sum(int(row["usage"].get("prompt_tokens") or 0) for row in records),
        "completion_tokens": sum(int(row["usage"].get("completion_tokens") or 0) for row in records),
        "total_tokens": sum(int(row["usage"].get("total_tokens") or 0) for row in records),
        "cached_tokens": sum(int(row["usage"].get("cached_tokens") or 0) for row in records),
        "attempts": sum(int(row.get("attempts") or 0) for row in records),
        "by_intent": _aggregate_breakdown(records, "intent"),
        "by_profile": _aggregate_breakdown(records, "profile_id"),
        "local_only": all(row.get("provider") in {"ollama", "local"} for row in records) if records else arm in LOCAL_ARMS,
        "status": (
            "BLOCKED"
            if missing and not records
            else "PARTIAL"
            if missing
            else "COMPLETED_WITH_FAILURES"
            if failed
            else "COMPLETED"
        ),
        "budget": {
            "prior_spend_usd": round(prior_spend, 8),
            "total_cap_usd": total_cap,
        },
    }


def _bootstrap_ratio_ci(
    full_values: list[float], strict_values: list[float], *, seed: int = BOOTSTRAP_SEED
) -> list[float] | None:
    if not full_values or len(full_values) != len(strict_values):
        return None
    rng = __import__("random").Random(seed)
    n = len(full_values)
    ratios: list[float] = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        indices = [rng.randrange(n) for _ in range(n)]
        full_mean = sum(full_values[index] for index in indices) / n
        strict_mean = sum(strict_values[index] for index in indices) / n
        if full_mean > 0:
            ratios.append(strict_mean / full_mean)
    if not ratios:
        return None
    ratios.sort()
    return [round(ratios[int(0.025 * (len(ratios) - 1))], 6), round(ratios[int(0.975 * (len(ratios) - 1))], 6)]


def _ac_status(
    *,
    arms: dict[str, dict[str, Any]],
    records: dict[str, list[dict[str, Any]]],
    planned: int,
    local_available: bool,
    selected: list[TaskState],
) -> tuple[dict[str, Any], dict[str, Any]]:
    arm_a = next((item for item in arms.values() if item["arm"] == "A"), None)
    arm_d = next((item for item in arms.values() if item["arm"] == "D"), None)
    a_utility = float(arm_a["utility"]) if arm_a else 0.0
    d_utility = float(arm_d["utility"]) if arm_d else 0.0
    ratio = d_utility / a_utility if a_utility > 0 else 0.0
    a_records = {str(row["task_id"]): row for row in records.get("A", []) if row.get("status") in {"ok", "local_only_fallback"}}
    d_records = {str(row["task_id"]): row for row in records.get("D", []) if row.get("status") in {"ok", "local_only_fallback"}}
    paired_tasks = [state.task_id for state in selected if state.task_id in a_records and state.task_id in d_records]
    ratio_ci = _bootstrap_ratio_ci(
        [float(a_records[task_id]["scores"]["utility"]) for task_id in paired_tasks],
        [float(d_records[task_id]["scores"]["utility"]) for task_id in paired_tasks],
    )
    a_full = len(a_records) == planned
    d_full = len(d_records) == planned
    ready = bool(a_full and d_full and a_utility > 0)
    if not ready:
        status = "BLOCKED"
        reason = "Incomplete A/D coverage or non-positive full-context utility"
    elif d_utility >= 0.9 * a_utility:
        status = "PASS"
        reason = "Strict D utility >= 90% of full-context A utility"
    else:
        status = "FAIL"
        reason = "Strict D utility < 90% of full-context A utility"
    ac09 = {
        "status": status,
        "gate": "arm D utility >= 90% of arm A utility (A > 0) and full A/D coverage",
        "full_context_utility": round(a_utility, 6),
        "strict_utility": round(d_utility, 6),
        "ratio_strict_to_full": round(ratio, 6),
        "ratio_ci_95": ratio_ci,
        "full_coverage": a_full,
        "strict_coverage": d_full,
        "n_paired_tasks": len(paired_tasks),
        "passed": status == "PASS",
        "blocked": status == "BLOCKED",
        "hybrid_blocked": status == "FAIL",
        "reason": reason,
        "evidence_kind": "live provider responses (OpenRouter) + deterministic local scoring",
    }
    # AC-10 as implemented in the existing repository is broader than this
    # benchmark's scope.  Report both the in-scope leakage/local gate and the
    # existing-definition status.
    leakage_gate = all(
        int(item["leakage_events"]) == 0
        for item in arms.values()
        if item["arm"] in {"B", "C", "D", "E", "F"}
    )
    local_gate = all(
        item.get("local_only")
        for item in arms.values()
        if item["arm"] in {"E", "F"}
    ) and local_available
    e_records = records.get("E", [])
    f_records = records.get("F", [])
    coverage_ok = len(e_records) == planned and len(f_records) == planned and all(
        row.get("status") in {"ok", "local_only_fallback"} for row in e_records + f_records
    )
    if not coverage_ok:
        ac10_status = "BLOCKED"
        ac10_reason = "E/F coverage is incomplete"
    elif not leakage_gate:
        ac10_status = "FAIL"
        ac10_reason = "Non-zero canary/PII leakage in an arm that must be zero-leakage"
    elif not local_gate:
        ac10_status = "BLOCKED"
        ac10_reason = "E/F local-only gate not satisfied"
    else:
        ac10_status = "PASS"
        ac10_reason = "B-F outbound leakage is zero and E/F are local-only"
    ac10 = {
        "status": ac10_status,
        "leakage_gate_status": "PASS" if leakage_gate else "FAIL",
        "leakage_gate": "B-F outbound context canary/PII events must equal zero; A may contain synthetic canaries",
        "local_gate_status": "PASS" if local_gate else "FAIL",
        "local_gate": "E uses local Ollama only; F uses the deterministic local path; no cloud calls",
        "e_f_coverage_ok": coverage_ok,
        "reason": ac10_reason,
        "st11_baseline": None,  # filled by report builder
        "existing_definition": {
            "status": "PARTIAL",
            "missing": [
                "freeze high-risk reconstruction thresholds on a dev set",
                "deny flagged held-out combinations in a disclosure gate",
            ],
            "note": (
                "This benchmark reports ST-11-like reconstruction and arm-level leakage; the "
                "pre-existing AC-10 threshold-freeze/held-out-denial components are not "
                "implemented by this task and remain un-evidenced."
            ),
        },
    }
    return ac09, ac10


def _write_checksums(root: Path) -> str:
    entries: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name == "checksums.sha256":
            continue
        relative = path.relative_to(root).as_posix()
        entries.append(f"{file_sha256(path)}  {relative}")
    content = "\n".join(entries) + ("\n" if entries else "")
    (root / "checksums.sha256").write_text(content, encoding="utf-8")
    return sha256_text(content)


def _render_readme(report: dict[str, Any]) -> str:
    lines = [
        "# PrivateVault CFO live privacy–utility benchmark",
        "",
        f"- Generated: `{report['generated_at']}`",
        f"- Label: **{report['label']}** (provider live: {report['provider_live']})",
        f"- Release: `{report['release']}`",
        f"- Corpus: `{report['corpus_version']}` manifest `{report['corpus_manifest_sha256']}`",
        f"- Tasks planned: {report['task_counts']['planned_tasks']} on {', '.join(report['task_counts']['test_profiles'])}",
        f"- Stop reason: `{report['stop_reason']}`",
        f"- Actual paid spend: ${report['cost']['actual_usd']:.6f} of ${report['cost']['total_cap_usd']:.2f} total cap",
        "",
        "| Arm | Name | Coverage | Utility | 95% CI | Proposal valid | Invalid proposals | Leakage events | Failures | p50 ms | p95 ms | Cost USD |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in report["arms"]:
        ci = arm.get("utility_ci_95")
        ci_text = f"{ci[0]:.4f}–{ci[1]:.4f}" if ci else "n/a"
        lines.append(
            f"| {arm['arm']} | {arm['name']} | {arm['coverage']:.3f} | {arm['utility']:.4f} | {ci_text} | "
            f"{arm['proposal_validity']:.4f} | {arm['invalid_proposals']} | {arm['leakage_events']} | "
            f"{arm['failures']} | {arm['p50_latency_ms']:.1f} | {arm['p95_latency_ms']:.1f} | {arm['cost_usd']:.6f} |"
        )
    lines.extend(
        [
            "",
            f"AC-09: **{report['ac09']['status']}** — {report['ac09']['reason']}",
            f"AC-10 (in-scope leakage/local gate): **{report['ac10']['status']}** — {report['ac10']['reason']}",
            f"AC-10 existing-definition status: **{report['ac10']['existing_definition']['status']}**",
            "",
            "Raw per-task outputs are under `raw/`. Prompts are represented by SHA-256 digests only.",
            "The benchmark uses the frozen synthetic corpus and does not use production runtime or real PII.",
        ]
    )
    return "\n".join(lines) + "\n"


def _report_builder(
    *,
    options: RunOptions,
    prepared: PreparedRun,
    state: RunState,
    records: dict[str, list[dict[str, Any]]],
    selected_raw: list[dict[str, Any]],
) -> dict[str, Any]:
    f_by_task = {str(row["task_id"]): row for row in records.get("F", [])}
    planned = len(prepared.selected)
    # Cost is based on the paid ledger, including retry attempts and failed
    # paid attempts.  E/F are local and therefore zero-cost.
    ledger_entries = state.ledger_entries
    cost_by_arm: dict[str, float] = defaultdict(float)
    estimated_by_arm: dict[str, float] = defaultdict(float)
    calls_by_arm: dict[str, int] = defaultdict(int)
    for entry in ledger_entries:
        arm = str(entry.get("arm"))
        cost_by_arm[arm] += float(entry.get("cost_usd") or 0.0)
        estimated_by_arm[arm] += float(entry.get("estimated_cost_usd") or 0.0)
        calls_by_arm[arm] += 1
    for arm in options.arms:
        if arm in LOCAL_ARMS:
            cost_by_arm.setdefault(arm, 0.0)
            estimated_by_arm.setdefault(arm, 0.0)
    actual_cost = round(sum(cost_by_arm.values()), 8)
    estimated_cost = round(sum(estimated_by_arm.values()), 8)
    arm_reports: list[dict[str, Any]] = []
    for arm in options.arms:
        arm_reports.append(
            _arm_report(
                arm,
                planned=planned,
                records=records.get(arm, []),
                f_by_task=f_by_task,
                prior_spend=state.ledger.prior_spend_usd,
                total_cap=state.ledger.total_cap_usd,
                paid_cost_usd=cost_by_arm.get(arm, 0.0),
                paid_estimated_usd=estimated_by_arm.get(arm, 0.0),
                paid_calls=calls_by_arm.get(arm, 0),
            )
        )
    by_arm = {item["arm"]: item for item in arm_reports}
    ac09, ac10 = _ac_status(
        arms=by_arm,
        records=records,
        planned=planned,
        local_available=state.local_available,
        selected=prepared.selected,
    )
    st11 = st11_attacker_baseline(prepared.snapshots, settings=prepared.settings)
    ac10["st11_baseline"] = st11
    total_tokens_by_arm = {item["arm"]: item["total_tokens"] for item in arm_reports}
    prompt_tokens_by_arm = {item["arm"]: item["prompt_tokens"] for item in arm_reports}
    completion_tokens_by_arm = {item["arm"]: item["completion_tokens"] for item in arm_reports}
    stop_reason = state.stop_reason or ("COMPLETED" if not any(
        item["missing"] for item in arm_reports if item["arm"] in options.arms
    ) else "INCOMPLETE")
    if stop_reason == "COMPLETED" and any(item["failures"] for item in arm_reports):
        stop_reason = "COMPLETED_WITH_FAILURES"
    if not state.local_available and "E" in options.arms:
        if stop_reason == "COMPLETED":
            stop_reason = "COMPLETED_WITH_BLOCKED_LOCAL_MODEL"
    attempt_outcomes: dict[str, int] = Counter(
        str(entry.get("outcome") or "unknown") for entry in ledger_entries
    )
    attempts_by_arm: dict[str, int] = Counter(str(entry.get("arm")) for entry in ledger_entries)
    task_attempts: dict[str, int] = Counter(
        f"{entry.get('arm')}:{entry.get('task_id')}" for entry in ledger_entries
    )
    retried_tasks = sum(1 for count in task_attempts.values() if count > 1)
    provider_attempts = {
        "total_paid_attempts": len(ledger_entries),
        "outcomes": dict(sorted(attempt_outcomes.items())),
        "attempts_by_arm": dict(sorted(attempts_by_arm.items())),
        "retried_tasks": retried_tasks,
        "retried_task_keys": sorted(key for key, count in task_attempts.items() if count > 1),
        "note": (
            "Counts every paid HTTP attempt, including transient failures that were retried. "
            "Per-task failures in report['failures'] are final record failures after retries."
        ),
    }
    selected_task_ids = [state_task.task_id for state_task in prepared.selected]
    missing_by_arm = {
        item["arm"]: sorted(
            set(selected_task_ids)
            - {str(row["task_id"]) for row in records.get(item["arm"], [])}
        )
        for item in arm_reports
    }
    environment = dict(prepared.environment)
    environment["finished_at"] = state.finished_at or _iso()
    environment["started_at"] = state.started_at
    report = {
        "schema_version": "1.0",
        "generated_at": _iso(),
        "release": RELEASE,
        "label": LABEL,
        "provider_live": any(arm in CLOUD_ARMS for arm in options.arms),
        "cloud_disabled": not any(arm in CLOUD_ARMS for arm in options.arms),
        "local_only": not any(arm in CLOUD_ARMS for arm in options.arms),
        "mock_results_reused": False,
        "run_kind": options.run_kind,
        "live_status": "RAN" if actual_cost > 0 or state.ledger_entries or state.local_available else "BLOCKED",
        "corpus_version": prepared.corpus.manifest.get("corpus_version", "corpus_v1"),
        "corpus_manifest_sha256": prepared.corpus.manifest_file_sha256,
        "corpus_manifest_canonical_sha256": corpus_manifest_digest(prepared.corpus),
        "corpus_counts": prepared.corpus.manifest.get("counts"),
        "task_counts": {
            "planned_tasks": planned,
            "test_profiles": list(TEST_PROFILES),
            "by_intent": dict(
                sorted(Counter(str(task.get("intent")) for task in selected_raw).items())
            ),
            "by_profile": dict(
                sorted(Counter(str(task.get("profile_id")) for task in selected_raw).items())
            ),
            "total_frozen_test_tasks": len(prepared.corpus.tasks(split="test")),
        },
        "model_config": {
            "cloud": state.config["cloud"],
            "local": state.config["local"],
            "benchmark_only": {
                "A_C_not_production": True,
                "production_gateway_used": False,
                "production_runtime_config": prepared.environment["production_provider_config"],
            },
        },
        "frozen": {
            "task_ids": selected_task_ids,
            "freeze_path": str(state.results_dir / "freeze.json"),
            "freeze_sha256": file_sha256(state.results_dir / "freeze.json")
            if (state.results_dir / "freeze.json").is_file()
            else None,
            "config_sha256": sha256_json(state.config),
            "prompt_digests_sha256": state.config["prompt"]["prompt_digests_sha256"],
            "response_schema_sha256": state.config["prompt"]["response_schema_sha256"],
            "prompt_template": state.config["prompt"],
        },
        "utility_rubric": RUBRIC,
        "arms": arm_reports,
        "ac09": ac09,
        "ac10": ac10,
        "metrics": {
            "privacy": {
                "canary_leak_rate_by_arm": {
                    item["arm"]: item["canary_leak_rate"] for item in arm_reports
                },
                "canary_events_by_arm": {item["arm"]: item["canary_leaks"] for item in arm_reports},
                "pii_events_by_arm": {item["arm"]: item["pii_leaks"] for item in arm_reports},
                "outbound_leakage_events_by_arm": {
                    item["arm"]: item["leakage_events"] for item in arm_reports
                },
                "response_leakage_events_by_arm": {
                    item["arm"]: item["response_leakage_events"] for item in arm_reports
                },
                "st11_attacker_baseline": st11,
                "notes": [
                    "Arm A/B/C/D/E outbound leakage is measured on the exact synthetic prompt "
                    "content (profile context + task metadata) before sending; F has no outbound content.",
                    "Prompt bodies are not persisted; only SHA-256 digests, byte counts and "
                    "leakage counts are written. Raw per-task outputs may contain synthetic "
                    "canaries in model responses; no real PII is used.",
                    "ST-11 is a known-anchor reconstruction baseline, not an anonymity proof.",
                ],
            },
            "retrieval": prepared.retrieval,
        },
        "cost": {
            "actual_usd": actual_cost,
            "estimated_usd": estimated_cost,
            "by_arm_actual_usd": dict(sorted(cost_by_arm.items())),
            "by_arm_estimated_usd": dict(sorted(estimated_by_arm.items())),
            "paid_calls_by_arm": dict(sorted(calls_by_arm.items())),
            "prior_live_spend_usd": round(state.ledger.prior_spend_usd, 8),
            "total_cap_usd": state.ledger.total_cap_usd,
            "remaining_usd": round(state.ledger.remaining_usd, 8),
            "token_estimate_chars_per_token_plan": CHARS_PER_TOKEN_PLAN,
            "token_estimate_chars_per_token_budget": CHARS_PER_TOKEN_BUDGET,
            "openrouter_key_before": state.openrouter_before,
            "openrouter_key_after": state.openrouter_after,
            "note": (
                "Actual costs are the per-response OpenRouter usage.cost values; when absent "
                "they fall back to token-derived cost using the frozen endpoint pricing. "
                "estimated_usd is the sum of pre-call worst-case reservations."
            ),
        },
        "tokens": {
            "by_arm_total": total_tokens_by_arm,
            "by_arm_prompt": prompt_tokens_by_arm,
            "by_arm_completion": completion_tokens_by_arm,
            "total_prompt": sum(prompt_tokens_by_arm.values()),
            "total_completion": sum(completion_tokens_by_arm.values()),
            "total": sum(total_tokens_by_arm.values()),
            "note": "E token counts are Ollama prompt_eval_count/eval_count; F is deterministic and uses no model tokens.",
        },
        "coverage": {
            "planned_tasks": planned,
            "selected_task_ids": selected_task_ids,
            "missing_task_ids_by_arm": missing_by_arm,
            "by_arm": {
                item["arm"]: {
                    "planned": item["planned"],
                    "attempted": item["attempted"],
                    "completed": item["completed"],
                    "failed": item["failed"],
                    "missing": item["missing"],
                    "coverage": item["coverage"],
                }
                for item in arm_reports
            },
        },
        "provider_attempts": provider_attempts,
        "failures": {
            "total": sum(item["failures"] for item in arm_reports),
            "by_arm": {item["arm"]: item["failures"] for item in arm_reports},
            "reasons_by_arm": {item["arm"]: item["failure_reasons"] for item in arm_reports},
        },
        "stop_reason": stop_reason,
        "stop_detail": {
            "budget_exceeded": state.stop_reason
            in {"BUDGET_EXCEEDED", "PROJECTED_BUDGET_EXCEEDED", "CALL_LIMIT_REACHED"},
            "max_paid_calls": state.ledger.paid_calls,
            "max_paid_calls_limit": state.ledger.max_paid_calls,
            "local_model_available": state.local_available,
            "local_model_verification": state.local_model,
            "blocked_reasons": state.blocked_reasons,
        },
        "provider_verification": state.endpoint_verification,
        "environment": environment,
        "files": {
            "results_dir": str(state.results_dir),
            "freeze": str(state.results_dir / "freeze.json"),
            "config": str(state.results_dir / "config.json"),
            "prompt_digests": str(state.results_dir / "prompt_digests.json"),
            "ledger": str(state.results_dir / "ledger.jsonl"),
            "raw": str(state.raw_dir),
            "logs": str(state.logs_dir / "run.log"),
            "report": str(state.results_dir / "report.json"),
            "metrics": str(state.results_dir / "metrics.json"),
        },
    }
    return report


def _write_report_artifacts(
    *,
    options: RunOptions,
    prepared: PreparedRun,
    state: RunState,
    records: dict[str, list[dict[str, Any]]],
    selected_raw: list[dict[str, Any]],
    settings: Settings,
) -> dict[str, Any]:
    report = _report_builder(
        options=options,
        prepared=prepared,
        state=state,
        records=records,
        selected_raw=selected_raw,
    )
    _write_json(state.results_dir / "metrics.json", {
        "schema_version": "1.0",
        "generated_at": report["generated_at"],
        "label": report["label"],
        "release": report["release"],
        "stop_reason": report["stop_reason"],
        "ac09": report["ac09"],
        "ac10": report["ac10"],
        "arms": report["arms"],
        "cost": report["cost"],
        "tokens": report["tokens"],
        "coverage": report["coverage"],
        "failures": report["failures"],
    })
    _write_json(state.results_dir / "report.json", report)
    (state.results_dir / "README.md").write_text(_render_readme(report), encoding="utf-8")
    checksums_sha = _write_checksums(state.results_dir)
    report_files = report["files"]
    report_files["report_sha256"] = file_sha256(state.results_dir / "report.json")
    report_files["checksums_sha256"] = checksums_sha
    if options.run_kind == "full":
        _write_json(
            settings.benchmark_path / "live-latest.json",
            {
                **report,
                "report_path": report_files["report"],
                "report_sha256": report_files["report_sha256"],
            },
        )
        (settings.benchmark_path / "LIVE_LATEST").write_text(
            f"{report_files['report']}\n", encoding="utf-8"
        )
    return report


def _copy_evidence(
    settings: Settings,
    state: RunState,
    *,
    report: dict[str, Any] | None,
) -> dict[str, Any]:
    evidence_root = settings.evidence_path / RELEASE / "benchmark-live"
    resolved_evidence = evidence_root.resolve()
    expected_parent = (settings.evidence_path / RELEASE).resolve()
    if evidence_root.name != "benchmark-live" or resolved_evidence.parent != expected_parent:
        raise RuntimeError(f"Refusing to replace unexpected evidence path: {resolved_evidence}")
    if evidence_root.exists():
        shutil.rmtree(evidence_root)
    evidence_root.mkdir(parents=True, exist_ok=True)
    files: list[Path] = [
        state.results_dir / "freeze.json",
        state.results_dir / "config.json",
        state.results_dir / "prompt_digests.json",
        state.results_dir / "ledger.jsonl",
        state.results_dir / "report.json",
        state.results_dir / "metrics.json",
        state.results_dir / "README.md",
        state.logs_dir / "run.log",
    ]
    files.extend(sorted(state.raw_dir.glob("*.jsonl")))
    copied: list[dict[str, Any]] = []
    for source in files:
        if not source.is_file():
            continue
        relative = source.relative_to(state.results_dir)
        target = evidence_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied.append(
            {
                "path": relative.as_posix(),
                "sha256": file_sha256(target),
                "bytes": target.stat().st_size,
            }
        )
    spend = _prior_live_spend(settings.benchmark_path)
    _write_json(
        evidence_root / "spend-ledger.json",
        {
            "generated_at": _iso(),
            "release": RELEASE,
            "label": LABEL,
            "total_cap_usd": state.ledger.total_cap_usd,
            "total_spent_usd": spend,
            "runs_included": [
                {
                    "results_dir": str(run_dir),
                    "spent_usd": round(
                        sum(float(entry.get("cost_usd") or 0.0) for entry in _read_jsonl(run_dir / "ledger.jsonl")),
                        8,
                    ),
                }
                for run_dir in sorted(settings.benchmark_path.glob("live-*"))
                if run_dir.is_dir()
            ],
            "note": "Sum of per-response OpenRouter usage.cost ledgers across all live-* runs.",
        },
    )
    copied.append(
        {
            "path": "spend-ledger.json",
            "sha256": file_sha256(evidence_root / "spend-ledger.json"),
            "bytes": (evidence_root / "spend-ledger.json").stat().st_size,
        }
    )
    manifest = {
        "schema_version": "1.0",
        "generated_at": _iso(),
        "release": RELEASE,
        "label": LABEL,
        "provider_live": True,
        "source_results_dir": str(state.results_dir),
        "corpus_version": report["corpus_version"] if report else None,
        "corpus_manifest_sha256": report["corpus_manifest_sha256"] if report else None,
        "run_kind": report["run_kind"] if report else None,
        "stop_reason": report["stop_reason"] if report else None,
        "cost_actual_usd": report["cost"]["actual_usd"] if report else None,
        "total_cap_usd": state.ledger.total_cap_usd,
        "model_config": report["model_config"] if report else None,
        "coverage": report["coverage"] if report else None,
        "ac09": report["ac09"] if report else None,
        "ac10": report["ac10"] if report else None,
        "files": copied,
        "note": (
            "Synthetic benchmark evidence only. Prompt bodies are not stored; prompts are "
            "represented by SHA-256 digests. Logs contain metadata only (no auth headers or "
            "prompt bodies)."
        ),
    }
    _write_json(evidence_root / "manifest.json", manifest)
    _write_checksums(evidence_root)
    return {
        "evidence_root": str(evidence_root),
        "manifest": str(evidence_root / "manifest.json"),
        "checksums": str(evidence_root / "checksums.sha256"),
    }


def build_live_plan(
    settings: Settings,
    options: RunOptions,
    *,
    verify_providers: bool = True,
) -> dict[str, Any]:
    """Cost/coverage plan without any paid inference calls."""

    options.validate()
    corpus = load_corpus(settings)
    all_tasks = corpus.tasks(split="test")
    selected_raw = _selected_tasks(all_tasks, options.tasks_per_arm, options.task_ids)
    prepared = prepare_run(
        settings,
        corpus,
        selected_raw,
        include_local_answers=False,
    )
    prompt_specs = _prompt_specs(prepared, options.arms, settings)
    endpoint_verification: dict[str, Any] = {"verified": False, "skipped": True}
    local_verification: dict[str, Any] = {"verified": False, "skipped": True}
    cloud_client: OpenRouterClient | None = None
    local_client: OllamaClient | None = None
    pricing = Pricing()
    try:
        if verify_providers and any(arm in CLOUD_ARMS for arm in options.arms):
            if settings.openrouter_api_key:
                try:
                    cloud_client = OpenRouterClient(
                        api_key=settings.openrouter_api_key,
                        base_url=settings.openrouter_base_url,
                        model=options.model,
                        model_allowlist=options.model_allowlist,
                        provider_allowlist=options.provider_allowlist,
                        timeout_seconds=options.timeout_seconds,
                    )
                    endpoint_verification = cloud_client.verify_endpoints()
                except Exception as exc:  # noqa: BLE001
                    endpoint_verification = {"verified": False, "error": f"{type(exc).__name__}: {exc}"}
            else:
                endpoint_verification = {"verified": False, "error": "OPENROUTER_API_KEY missing"}
        if verify_providers and "E" in options.arms:
            try:
                local_client = OllamaClient(
                    base_url=options.local_base_url,
                    model=options.local_model,
                    timeout_seconds=options.local_timeout_seconds,
                )
                local_verification = local_client.verify_model(
                    num_thread=options.local_num_thread,
                    num_batch=options.local_num_batch,
                )
            except Exception as exc:  # noqa: BLE001
                local_verification = {"verified": False, "error": f"{type(exc).__name__}: {exc}"}
        if endpoint_verification.get("verified"):
            prices = endpoint_verification.get("pricing_per_token") or {}
            pricing = Pricing(
                prompt_per_million_usd=float(prices.get("prompt") or 0.1) * 1_000_000,
                completion_per_million_usd=float(prices.get("completion") or 0.4) * 1_000_000,
                cache_read_per_million_usd=float(prices.get("input_cache_read") or 0.03) * 1_000_000,
            )
        cloud_arms = [arm for arm in options.arms if arm in CLOUD_ARMS]
        arm_summaries: dict[str, Any] = {}
        total_expected_tokens = 0
        total_conservative_tokens = 0
        total_calls = 0
        for arm in options.arms:
            specs = [spec for spec in prompt_specs if spec["arm"] == arm]
            if arm == "F":
                arm_summaries[arm] = {
                    "calls": 0,
                    "planned_tasks": len(prepared.selected),
                    "prompt_tokens_expected": 0,
                    "prompt_tokens_budget_conservative": 0,
                    "estimated_prompt_tokens_plan": 0,
                    "estimated_prompt_tokens_budget_conservative": 0,
                    "max_context_chars": None,
                    "max_prompt_chars": None,
                    "leakage_events_projected": 0,
                    "provider": "local deterministic",
                    "cost_expected_usd": 0.0,
                    "cost_budget_conservative_usd": 0.0,
                }
                continue
            expected_tokens = sum(int(spec["estimated_prompt_tokens_plan"]) for spec in specs)
            conservative_tokens = sum(int(spec["estimated_prompt_tokens_budget"]) for spec in specs)
            arm_calls = len(specs)
            arm_expected_cost = (
                pricing.cost(expected_tokens, arm_calls * options.max_output_tokens)
                if arm in CLOUD_ARMS
                else 0.0
            )
            arm_conservative_cost = (
                pricing.cost(conservative_tokens, arm_calls * options.max_output_tokens)
                if arm in CLOUD_ARMS
                else 0.0
            )
            arm_summaries[arm] = {
                "calls": arm_calls,
                "planned_tasks": len(prepared.selected),
                "prompt_tokens_expected": expected_tokens,
                "prompt_tokens_budget_conservative": conservative_tokens,
                "estimated_prompt_tokens_plan": expected_tokens,
                "estimated_prompt_tokens_budget_conservative": conservative_tokens,
                "max_context_chars": max((int(spec["context_chars"]) for spec in specs), default=None),
                "max_prompt_chars": max((int(spec["prompt_chars"]) for spec in specs), default=None),
                "leakage_events_projected": sum(
                    int(spec["outbound_leakage"]["total_events"]) for spec in specs
                ),
                "provider": "openrouter" if arm in CLOUD_ARMS else "ollama local",
                "cost_expected_usd": round(arm_expected_cost, 8),
                "cost_budget_conservative_usd": round(arm_conservative_cost, 8),
            }
            if arm in CLOUD_ARMS:
                total_expected_tokens += expected_tokens
                total_conservative_tokens += conservative_tokens
                total_calls += arm_calls
        expected_cost = round(
            pricing.cost(total_expected_tokens, total_calls * options.max_output_tokens), 8
        )
        conservative_cost = round(
            pricing.cost(total_conservative_tokens, total_calls * options.max_output_tokens), 8
        )
        prior_spend = _prior_live_spend(settings.benchmark_path)
        available = round(max(0.0, options.max_cost_usd - prior_spend), 8)
        within = conservative_cost <= max(0.0, available - SAFETY_BUFFER_USD)
        budget = {
            "total_cap_usd": options.max_cost_usd,
            "prior_live_spend_usd": prior_spend,
            "available_usd": available,
            "expected_usd": expected_cost,
            "budget_conservative_usd": conservative_cost,
            "expected_within_cap": expected_cost <= available,
            "conservative_within_cap": within,
            "max_paid_calls": options.max_paid_calls,
            "max_output_tokens": options.max_output_tokens,
            "retry_note": (
                "The estimate assumes one call per planned cloud task. Retries are charged to "
                "the same ledger and each is guarded by the per-call worst-case reservation; "
                "the run stops before a call would exceed the cap."
            ),
        }
        blocked: list[str] = []
        if cloud_arms and not endpoint_verification.get("verified"):
            blocked.append("OpenRouter endpoint verification failed")
        if "E" in options.arms and not local_verification.get("verified"):
            blocked.append("local Ollama model unavailable")
        return {
            "schema_version": "1.0",
            "generated_at": _iso(),
            "release": RELEASE,
            "label": LABEL,
            "plan_only": True,
            "paid_calls_made": 0,
            "arms": list(options.arms),
            "model": options.model,
            "model_allowlist": list(options.model_allowlist),
            "provider_allowlist": list(options.provider_allowlist),
            "routing": {"only": list(options.provider_allowlist), **ROUTING},
            "temperature": options.temperature,
            "max_output_tokens": options.max_output_tokens,
            "seed": options.seed,
            "local_model": options.local_model,
            "local_base_url": options.local_base_url,
            "local_schema_mode": options.local_schema_mode,
            "response_schema_mode": options.response_schema_mode,
            "response_schema_sha256": sha256_json(
                response_schema_bundle(settings, mode=options.response_schema_mode)
            ),
            "prompt_template": {
                **_system_and_template_digest(),
                "prompt_digests_sha256": _prompt_specs_digest(prompt_specs),
            },
            "dataset": {
                "corpus_version": prepared.corpus.manifest.get("corpus_version", "corpus_v1"),
                "corpus_manifest_sha256": prepared.corpus.manifest_file_sha256,
                "corpus_manifest_canonical_sha256": corpus_manifest_digest(prepared.corpus),
                "task_ids": [state.task_id for state in prepared.selected],
                "task_count": len(prepared.selected),
                "tasks_per_arm": options.tasks_per_arm,
                "by_intent": dict(
                    sorted(Counter(state.intent for state in prepared.selected).items())
                ),
                "by_profile": dict(
                    sorted(Counter(state.profile_id for state in prepared.selected).items())
                ),
            },
            "prompt_estimates": {
                "chars_per_token_plan": CHARS_PER_TOKEN_PLAN,
                "chars_per_token_budget": CHARS_PER_TOKEN_BUDGET,
                "method": (
                    "Prompt chars (system+user) divided by chars-per-token, plus a 32-token "
                    "overhead; output tokens capped at max_output_tokens."
                ),
            },
            "per_arm": arm_summaries,
            "budget": budget,
            "provider_verification": {
                "openrouter": endpoint_verification,
                "local_ollama": local_verification,
            },
            "blocked_reasons": blocked,
            "safety_buffer_usd": SAFETY_BUFFER_USD,
        }
    finally:
        if cloud_client is not None:
            cloud_client.close()
        if local_client is not None:
            local_client.close()


def run_live_benchmark(
    settings: Settings,
    options: RunOptions,
    *,
    resume: Path | None = None,
    progress: Any = None,
) -> dict[str, Any]:
    """Execute or resume the isolated live A–F benchmark."""

    options.validate()
    corpus = load_corpus(settings)
    all_tasks = corpus.tasks(split="test")
    if len(all_tasks) != 120:
        raise RuntimeError(f"Frozen test split must contain 120 tasks, found {len(all_tasks)}")
    if {task.get("profile_id") for task in all_tasks} != set(TEST_PROFILES):
        raise RuntimeError("Frozen test split must contain exactly P09 and P10")
    selected_raw = _selected_tasks(all_tasks, options.tasks_per_arm, options.task_ids)
    results_root = settings.benchmark_path
    results_dir, _existing_config, _existing_prompts = _read_or_create_run(
        results_root, options, resume=resume
    )
    # Refuse to mix a different task set/arm set under an existing directory.
    freeze_path = results_dir / "freeze.json"
    prior_spend = _prior_live_spend(results_root, exclude=results_dir if resume else None)
    if resume is None and results_dir.exists() and any(results_dir.iterdir()):
        raise ValueError(f"Fresh results directory {results_dir} unexpectedly contains files")
    if resume is not None:
        if _existing_config is None or not _existing_prompts:
            raise ValueError("Resume requires existing config.json and prompt_digests.json")
        frozen_config = _existing_config
        frozen_cloud = frozen_config["cloud"]
        frozen_local = frozen_config["local"]
        frozen_budget = frozen_config["budget"]
        frozen_dataset = frozen_config["dataset"]
        options = replace(
            options,
            model=frozen_cloud["model"],
            arms=tuple(item["arm"] for item in frozen_config["arms"]),
            tasks_per_arm=int(frozen_dataset["tasks_per_arm"]),
            task_ids=list(frozen_dataset["task_ids"]),
            max_cost_usd=float(frozen_budget["total_cap_usd"]),
            max_paid_calls=int(frozen_budget["max_paid_calls"]),
            max_output_tokens=int(frozen_cloud["max_output_tokens"]),
            temperature=float(frozen_cloud["temperature"]),
            timeout_seconds=float(frozen_cloud["timeout_seconds"]),
            max_retries=int(frozen_cloud["max_retries"]),
            provider_allowlist=tuple(frozen_cloud["provider_allowlist"]),
            model_allowlist=tuple(frozen_cloud["model_allowlist"]),
            local_model=frozen_local["model"],
            local_base_url=frozen_local["base_url"],
            local_timeout_seconds=float(frozen_local["timeout_seconds"]),
            local_max_output_tokens=int(frozen_local["max_output_tokens"]),
            local_num_ctx=int(frozen_local["num_ctx"]),
            local_num_thread=frozen_local.get("num_thread"),
            local_num_batch=frozen_local.get("num_batch"),
            response_schema_mode=frozen_cloud["response_schema"],
            local_schema_mode=frozen_local["response_schema_mode"],
            run_kind=frozen_config.get("run_kind", options.run_kind),
            seed=int(frozen_cloud["seed"]),
            strict=bool(frozen_cloud.get("strict", True)),
        )
        selected_raw = _selected_tasks(all_tasks, options.tasks_per_arm, options.task_ids)
        _verify_resume_freeze(
            _existing_config,
            results_dir,
            options=options,
            selected_raw=selected_raw,
            prompt_specs=_existing_prompts,
        )
    prepared = prepare_run(
        settings,
        corpus,
        selected_raw,
        include_local_answers=True,
        include_retrieval=options.include_retrieval,
    )
    if resume is not None:
        # Reuse the frozen prompt specs if present; the same task set was already
        # verified by the caller's config comparison below.
        existing_prompts = _existing_prompts
        prompt_specs = existing_prompts
    else:
        prompt_specs = _prompt_specs(prepared, options.arms, settings)
    # Provider probes are not paid inference.
    cloud_client: OpenRouterClient | None = None
    local_client: OllamaClient | None = None
    endpoint_verification: dict[str, Any] = {"verified": False, "skipped": True}
    local_verification: dict[str, Any] = {"verified": False}
    try:
        if any(arm in CLOUD_ARMS for arm in options.arms):
            cloud_client = OpenRouterClient(
                api_key=settings.openrouter_api_key,
                base_url=settings.openrouter_base_url,
                model=options.model,
                model_allowlist=options.model_allowlist,
                provider_allowlist=options.provider_allowlist,
                timeout_seconds=options.timeout_seconds,
            )
            endpoint_verification = cloud_client.verify_endpoints()
            if not endpoint_verification.get("verified"):
                raise LiveBlockedError(
                    "OpenRouter endpoint verification failed: "
                    + json.dumps(endpoint_verification, sort_keys=True)[:500]
                )
            pricing = Pricing(
                prompt_per_million_usd=(
                    float(endpoint_verification["pricing_per_token"]["prompt"] or 0.1) * 1_000_000
                ),
                completion_per_million_usd=(
                    float(endpoint_verification["pricing_per_token"]["completion"] or 0.4) * 1_000_000
                ),
                cache_read_per_million_usd=(
                    float(endpoint_verification["pricing_per_token"].get("input_cache_read") or 0.03)
                    * 1_000_000
                ),
            )
            if resume is not None and _existing_config is not None:
                stored = _existing_config["cloud"]["pricing_usd_per_million"]
                pricing = Pricing(
                    prompt_per_million_usd=max(
                        pricing.prompt_per_million_usd, float(stored["prompt_per_million_usd"])
                    ),
                    completion_per_million_usd=max(
                        pricing.completion_per_million_usd, float(stored["completion_per_million_usd"])
                    ),
                    cache_read_per_million_usd=max(
                        pricing.cache_read_per_million_usd,
                        float(stored["cache_read_per_million_usd"]),
                    ),
                )
        else:
            pricing = Pricing()
        if "E" in options.arms:
            local_client = OllamaClient(
                base_url=options.local_base_url,
                model=options.local_model,
                timeout_seconds=options.local_timeout_seconds,
            )
            local_verification = local_client.verify_model(
                num_thread=options.local_num_thread,
                num_batch=options.local_num_batch,
            )
        existing_ledger = _load_ledger(results_dir / "ledger.jsonl") if resume is not None else []
        guard = BudgetGuard(
            total_cap_usd=options.max_cost_usd,
            prior_spend_usd=prior_spend,
            max_paid_calls=options.max_paid_calls,
            pricing=pricing,
        )
        for entry in existing_ledger:
            guard.settle(float(entry.get("cost_usd") or 0.0), entry)
        records, done = (
            _load_scope(
                results_dir / "raw",
                options.arms,
                retry_failed=options.retry_failed,
                retry_failed_arms=options.retry_failed_arms,
            )
            if resume is not None
            else ({arm: [] for arm in options.arms}, set())
        )
        if resume is None:
            config = _make_config(
                settings,
                options,
                prepared,
                selected_raw,
                endpoint_verification,
                local_verification,
                pricing,
                prior_spend,
                prompt_specs,
            )
            if _existing_config is not None:  # pragma: no cover - defensive
                config = _existing_config
            _write_json(results_dir / "config.json", config)
            _write_json(
                results_dir / "prompt_digests.json",
                {
                    "prompt_template_version": PROMPT_TEMPLATE_VERSION,
                    "system_prompt_sha256": sha256_text(SYSTEM_PROMPT),
                    "user_template_version": USER_TEMPLATE_VERSION,
                    "response_schema_sha256": config["prompt"]["response_schema_sha256"],
                    "prompt_digests_sha256": config["prompt"]["prompt_digests_sha256"],
                    "prompts": prompt_specs,
                    "note": "Only SHA-256 digests, char counts and leakage counts are stored; no prompt bodies.",
                },
            )
            freeze = _write_freeze(results_dir, config=config)
            state = RunState(
                results_dir=results_dir,
                raw_dir=results_dir / "raw",
                logs_dir=results_dir / "logs",
                freeze=freeze,
                config=config,
                prompt_specs=prompt_specs,
                records=records,
                done=done,
                ledger=guard,
                ledger_entries=list(existing_ledger),
                local_model=local_verification,
                local_available=bool(local_verification.get("verified")),
                endpoint_verification=endpoint_verification,
                openrouter_before=cloud_client.key_usage() if cloud_client else {},
                runtime_prior_spend=prior_spend,
            )
        else:
            config = _existing_config
            if config is None:
                raise ValueError("Resume config missing")
            state = RunState(
                results_dir=results_dir,
                raw_dir=results_dir / "raw",
                logs_dir=results_dir / "logs",
                freeze=json.loads(freeze_path.read_text(encoding="utf-8")),
                config=config,
                prompt_specs=prompt_specs,
                records=records,
                done=done,
                ledger=guard,
                ledger_entries=list(existing_ledger),
                local_model=local_verification or config.get("local", {}).get("verification", {}),
                local_available=bool(
                    (local_verification or config.get("local", {}).get("verification", {})).get(
                        "verified"
                    )
                ),
                endpoint_verification=endpoint_verification,
                openrouter_before=cloud_client.key_usage() if cloud_client else {},
                runtime_prior_spend=prior_spend,
            )
        state.raw_dir.mkdir(parents=True, exist_ok=True)
        state.logs_dir.mkdir(parents=True, exist_ok=True)
        _log(
            state,
            "run_start",
            labels=LABEL,
            release=RELEASE,
            run_kind=options.run_kind,
            resume=bool(resume),
            arms=list(options.arms),
            planned_tasks=len(prepared.selected),
            prior_spend_usd=state.ledger.prior_spend_usd,
            total_cap_usd=state.ledger.total_cap_usd,
            cloud_model=options.model,
            local_model=options.local_model,
            local_verified=state.local_available,
            endpoint_verified=bool(endpoint_verification.get("verified")),
        )
        execution_states = sorted(prepared.selected, key=lambda item: (item.profile_id, item.task_id))
        # F is fully deterministic and costs nothing.  Paid arms run before the
        # local model so budget-limited evidence is secured even if local
        # inference is slow.
        if "F" in options.arms and "F" not in options.skip_arms:
            _run_f_arm(prepared, state, execution_states, progress)
        cloud_arms = [
            arm for arm in options.arms if arm in CLOUD_ARMS and arm not in options.skip_arms
        ]
        if cloud_arms:
            _run_cloud_arms(
                prepared,
                state,
                execution_states,
                options,
                cloud_client,
                progress,
            )
        if "E" in options.arms and "E" not in options.skip_arms:
            _run_e_arm(prepared, state, execution_states, options, local_client, progress)
        state.finished_at = _iso()
        state.openrouter_after = cloud_client.key_usage() if cloud_client else {}
        _log(
            state,
            "run_finish",
            stop_reason=state.stop_reason,
            paid_calls=state.ledger.paid_calls,
            spent_usd=state.ledger.spent_usd,
        )
        report = _write_report_artifacts(
            options=options,
            prepared=prepared,
            state=state,
            records=state.records,
            selected_raw=selected_raw,
            settings=settings,
        )
        if options.evidence:
            report["evidence"] = _copy_evidence(settings, state, report=report)
        return report
    finally:
        if cloud_client is not None:
            cloud_client.close()
        if local_client is not None:
            local_client.close()


def _record_for_cloud(
    *,
    arm: str,
    state: TaskState,
    result: CompletionResult,
    attempts: int,
    validation: dict[str, Any],
    proposal: Any,
    latency_ms: float,
    end_to_end_ms: float,
    prompt: dict[str, Any],
    failure: str | None,
    failure_code: str | None,
) -> dict[str, Any]:
    utility_override = failure is not None
    validation_block = validation or {"valid": False, "rejection_reasons": []}
    scores = score_task(
        task=state.task,
        expected=state.expected,
        answer=state.local_answer,
        validation=validation_block,
        evidence_result=state.evidence_result,
    )
    if utility_override:
        scores["utility"] = 0.0
    return {
        "arm": arm,
        "task_id": state.task_id,
        "profile_id": state.profile_id,
        "intent": state.intent,
        "provider": "openrouter",
        "model": result.model or MODEL,
        "attempts": attempts,
        "status": "failed" if failure else "ok",
        "failure": failure,
        "failure_code": failure_code,
        "leakage": prompt["outbound_leakage"],
        "response_leakage": _empty_leakage(),
        "outbound_context_sha256": prompt["context_sha256"],
        "prompt_sha256": prompt["prompt_sha256"],
        "outbound_context_chars": prompt["context_chars"],
        "prompt_chars": prompt["prompt_chars"],
        "proposal_received": bool(result.ok and result.parsed is not None),
        "proposal": proposal,
        "proposal_validation": validation_block,
        "scores": scores,
        "local_answer_scores": state.local_answer_scores,
        "latency_ms": round(latency_ms, 4),
        "end_to_end_ms": round(end_to_end_ms, 4),
        "usage": result.usage,
        "request_id": result.request_id,
        "response_content": (result.content or "")[:4000] if result.content else None,
        "validation_rejection_codes": [
            str(item.get("code")) for item in (validation_block.get("rejection_reasons") or [])
        ],
    }


# The helpers below intentionally keep provider-side I/O out of the report
# builder and support dry/fake transports in tests.
def _validate_live_proposal(
    proposal: Any,
    *,
    arm: str,
    state: TaskState,
    snapshot: Any,
) -> tuple[dict[str, Any], Any]:
    # Only arm D sends the Strict Hybrid DTO; the mock harness validates arm D
    # against the same DTO and all other arms against the local snapshot only.
    validation_dto = state.features if arm == "D" else None
    if not isinstance(proposal, dict):
        return {
            "valid": False,
            "rejection_reasons": [{"code": "PROPOSAL_NOT_OBJECT"}],
            "constraints_checked": [],
            "recalculated": {},
        }, proposal
    normalized = normalize_proposal_ids(proposal)
    result = validate_proposal(
        normalized,
        intent=state.intent,
        snapshot=snapshot,
        dto=validation_dto,
    )
    return result.to_dict(), normalized


def _response_leakage(settings: Settings, corpus: CorpusData, value: Any) -> dict[str, Any]:
    return leakage_scan(value, settings=settings, canaries=corpus.canaries)


def _model_failure_code(result: CompletionResult) -> str:
    if result.outcome == "http_error":
        return f"HTTP_{result.status_code}"
    if result.outcome == "parse_error":
        return "PROPOSAL_JSON_PARSE_ERROR"
    if result.outcome == "invalid_response":
        return "PROVIDER_INVALID_RESPONSE"
    return result.outcome.upper()


def _cloud_attempt(
    *,
    client: OpenRouterClient,
    state: TaskState,
    options: RunOptions,
    settings: Settings,
    messages: list[dict[str, str]],
) -> CompletionResult:
    schema = response_schema(settings, mode=options.response_schema_mode, intent=state.intent)
    return client.complete(
        messages,
        schema,
        strict=options.strict,
        temperature=options.temperature,
        max_output_tokens=options.max_output_tokens,
        seed=options.seed,
        schema_mode=options.response_schema_mode,
    )


def _remaining_cloud_pairs(
    cloud_arms: list[str], execution_states: list[TaskState], done: set[tuple[str, str]]
) -> list[tuple[str, TaskState]]:
    return [
        (arm, current)
        for arm in cloud_arms
        for current in execution_states
        if (arm, current.task_id) not in done
        and not current.local_answer_failure
        and not (arm == "D" and current.features is None)
    ]


def _projected_remaining_cost(
    state: RunState,
    options: RunOptions,
    pairs: list[tuple[str, TaskState]],
    prompt_by_key: dict[tuple[str, str], dict[str, Any]],
) -> float:
    total = 0.0
    observed_by_arm: dict[str, float] = {}
    if options.projection_mode == "observed":
        observed_by_arm = _prior_live_arm_costs(
            state.results_dir.parent, exclude=state.results_dir
        )
    for arm, current in pairs:
        spec = prompt_by_key.get((arm, current.task_id))
        if spec is None:
            continue
        observed_mean = observed_by_arm.get(arm)
        if observed_mean is not None:
            # Observed mode: use the prior run's actual per-task cost plus 25%
            # headroom instead of the cache-blind prompt-token worst case.
            total += observed_mean * 1.25
            continue
        prompt_tokens = max(
            estimate_prompt_tokens(int(spec.get("prompt_chars") or 0), CHARS_PER_TOKEN_BUDGET),
            int(spec.get("observed_prompt_tokens_max") or 0),
        )
        total += state.ledger.max_call_cost(prompt_tokens, options.max_output_tokens)
    return round(total, 8)


def _d_local_fallback_record(
    current: TaskState, prepared: PreparedRun
) -> dict[str, Any]:
    started = time.perf_counter()
    result = generate_proposal_for_arm(
        "D",
        intent=current.intent,
        snapshot=prepared.snapshots[current.profile_id],
        task=current.task,
        compile_result=current.compile_result,
    )
    latency_ms = (time.perf_counter() - started) * 1000.0
    validation = result["validation"]
    scores = score_task(
        task=current.task,
        expected=current.expected,
        answer=current.local_answer,
        validation=validation,
        evidence_result=current.evidence_result,
    )
    return {
        "arm": "D",
        "task_id": current.task_id,
        "profile_id": current.profile_id,
        "intent": current.intent,
        "provider": "local",
        "model": "deterministic-advisor-v1",
        "attempts": 0,
        "status": "local_only_fallback",
        "failure": None,
        "failure_code": None,
        "leakage": _empty_leakage(),
        "response_leakage": _empty_leakage(),
        "outbound_context_sha256": None,
        "prompt_sha256": None,
        "outbound_context_chars": None,
        "prompt_chars": None,
        "proposal_received": True,
        "proposal": result["proposal"],
        "proposal_validation": validation,
        "scores": scores,
        "local_answer_scores": current.local_answer_scores,
        "latency_ms": round(latency_ms, 4),
        "end_to_end_ms": round(latency_ms + current.local_answer_ms, 4),
        "local_answer_ms": round(current.local_answer_ms, 4),
        "usage": _zero_usage(),
        "request_id": None,
        "response_content": None,
        "validation_rejection_codes": [
            str(item.get("code")) for item in (validation.get("rejection_reasons") or [])
        ],
    }


def _run_cloud_arms(
    prepared: PreparedRun,
    state: RunState,
    execution_states: list[TaskState],
    options: RunOptions,
    client: OpenRouterClient | None,
    progress: Any,
) -> None:
    if client is None:
        raise LiveBlockedError("OpenRouter client is required for cloud arms")
    prompt_by_key = {(spec["arm"], spec["task_id"]): spec for spec in state.prompt_specs}
    settings = prepared.settings
    cloud_arms = [
        item for item in options.arms if item in CLOUD_ARMS and item not in options.skip_arms
    ]
    for arm in cloud_arms:
        for current in execution_states:
            if (arm, current.task_id) in state.done:
                continue
            if current.local_answer_failure:
                record = _failed_local_answer_record(arm, current, prepared, settings)
                _append_record(state, arm, record)
                continue
            if arm == "D" and current.features is None:
                _append_record(state, arm, _d_local_fallback_record(current, prepared))
                continue
            prompt_spec = prompt_by_key.get((arm, current.task_id))
            if prompt_spec is None:
                continue
            # Stop before starting a call when the remaining planned calls
            # would not fit the hard total cap under the conservative estimate.
            remaining = _remaining_cloud_pairs(cloud_arms, execution_states, state.done)
            projected = _projected_remaining_cost(state, options, remaining, prompt_by_key)
            projected_total = state.ledger.prior_spend_usd + state.ledger.spent_usd + projected
            if projected_total > state.ledger.total_cap_usd - state.ledger.safety_buffer_usd:
                state.stop_reason = "PROJECTED_BUDGET_EXCEEDED"
                message = (
                    f"projected remaining spend {projected:.6f} plus spent "
                    f"{state.ledger.prior_spend_usd + state.ledger.spent_usd:.6f} exceeds "
                    f"cap {state.ledger.total_cap_usd:.2f}"
                )
                state.blocked_reasons.append(message)
                _log(
                    state,
                    "projected_budget_stop",
                    arm=arm,
                    task_id=current.task_id,
                    projected_remaining_usd=projected,
                    projected_total_usd=round(projected_total, 8),
                    message=message,
                )
                return
            context_json = prepared.context_json_for(arm, current)
            if context_json is None:
                continue
            task = prepared.task_for(arm, current)
            messages = messages_for(arm, context_json, task)
            if prompt_digest(messages) != prompt_spec["prompt_sha256"]:
                raise RuntimeError("Prompt digest mismatch against the frozen spec")
            prompt_info = {
                "outbound_leakage": prepared.leakage_for(arm, current),
                "context_sha256": prompt_spec["context_sha256"],
                "prompt_sha256": prompt_spec["prompt_sha256"],
                "context_chars": prompt_spec["context_chars"],
                "prompt_chars": prompt_spec["prompt_chars"],
            }
            prompt_tokens_estimate = max(
                estimate_prompt_tokens(prompt_spec["prompt_chars"], CHARS_PER_TOKEN_BUDGET),
                int(prompt_spec.get("observed_prompt_tokens_max") or 0),
            )
            attempts = 0
            final_result: CompletionResult | None = None
            started = time.perf_counter()
            while attempts <= options.max_retries:
                attempts += 1
                try:
                    reserved_cost = state.ledger.check_before_call(
                        prompt_tokens_estimate, options.max_output_tokens
                    )
                    result = _cloud_attempt(
                        client=client,
                        state=current,
                        options=options,
                        settings=settings,
                        messages=messages,
                    )
                except BudgetStop as exc:
                    state.stop_reason = exc.stop_reason
                    state.blocked_reasons.append(str(exc))
                    _log(
                        state,
                        "budget_stop",
                        arm=arm,
                        task_id=current.task_id,
                        reason=exc.stop_reason,
                        message=str(exc),
                    )
                    return
                final_result = result
                token_estimated_cost = state.ledger.pricing.cost(
                    int(result.usage.get("prompt_tokens") or 0),
                    int(result.usage.get("completion_tokens") or 0),
                    int(result.usage.get("cached_tokens") or 0),
                )
                cost_usd = float(result.usage.get("cost_usd") or token_estimated_cost)
                state.ledger.settle(cost_usd, result.usage)
                ledger_entry = {
                    "ts": _iso(),
                    "run_id": state.results_dir.name,
                    "arm": arm,
                    "task_id": current.task_id,
                    "provider": "openrouter",
                    "model": result.model or options.model,
                    "attempt": attempts,
                    "outcome": result.outcome,
                    "status_code": result.status_code,
                    "prompt_tokens": int(result.usage.get("prompt_tokens") or 0),
                    "completion_tokens": int(result.usage.get("completion_tokens") or 0),
                    "cached_tokens": int(result.usage.get("cached_tokens") or 0),
                    "cost_usd": round(cost_usd, 8),
                    "cost_source": result.usage.get("cost_source"),
                    "estimated_cost_usd": round(reserved_cost, 8),
                    "token_estimated_cost_usd": round(token_estimated_cost, 8),
                    "latency_ms": round(result.latency_ms, 4),
                    "request_id": result.request_id,
                    "error": result.error,
                    "retryable": result.retryable,
                }
                _append_jsonl(state.results_dir / "ledger.jsonl", ledger_entry)
                state.ledger_entries.append(ledger_entry)
                _log(
                    state,
                    "paid_call",
                    arm=arm,
                    task_id=current.task_id,
                    attempt=attempts,
                    outcome=result.outcome,
                    status_code=result.status_code,
                    prompt_tokens=ledger_entry["prompt_tokens"],
                    completion_tokens=ledger_entry["completion_tokens"],
                    cost_usd=ledger_entry["cost_usd"],
                    latency_ms=ledger_entry["latency_ms"],
                )
                if result.usage.get("prompt_tokens"):
                    existing = int(prompt_spec.get("observed_prompt_tokens_max") or 0)
                    prompt_spec["observed_prompt_tokens_max"] = max(
                        existing, int(result.usage.get("prompt_tokens") or 0)
                    )
                    prompt_tokens_estimate = max(
                        prompt_tokens_estimate, int(prompt_spec["observed_prompt_tokens_max"])
                    )
                if result.ok or not result.retryable or attempts > options.max_retries:
                    break
                if result.outcome == "http_error" and not (
                    result.status_code == 429 or (result.status_code or 0) >= 500
                ):
                    break
            assert final_result is not None
            latency_ms = (time.perf_counter() - started) * 1000.0
            validation = {
                "valid": False,
                "rejection_reasons": [{"code": "PROVIDER_FAILED"}],
                "constraints_checked": [],
                "recalculated": {},
            }
            proposal = None
            failure = None
            failure_code = None
            if final_result.ok:
                validation, proposal = _validate_live_proposal(
                    final_result.parsed,
                    arm=arm,
                    state=current,
                    snapshot=prepared.snapshots[current.profile_id],
                )
            else:
                failure_code = _model_failure_code(final_result)
                failure = f"{final_result.outcome}: {final_result.error or 'no detail'}"
            end_to_end = latency_ms + current.local_answer_ms
            response_leakage = _response_leakage(settings, prepared.corpus, final_result.content or "")
            record = _record_for_cloud(
                arm=arm,
                state=current,
                result=final_result,
                attempts=attempts,
                validation=validation,
                proposal=proposal if proposal is not None else final_result.parsed,
                latency_ms=latency_ms,
                end_to_end_ms=end_to_end,
                prompt=prompt_info,
                failure=failure,
                failure_code=failure_code,
            )
            record["response_leakage"] = response_leakage
            record["local_answer_ms"] = round(current.local_answer_ms, 4)
            _append_record(state, arm, record)
            if failure:
                state.consecutive_failures += 1
                if state.consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    state.stop_reason = "PROVIDER_CONSECUTIVE_FAILURES"
                    state.blocked_reasons.append(
                        f"{state.consecutive_failures} consecutive provider failures"
                    )
                    _log(state, "stop_consecutive_failures", arm=arm)
                    return
            else:
                state.consecutive_failures = 0
            if progress is not None and callable(progress):
                progress("cloud", arm, current.task_id, record)
        _log(state, "arm_finish", arm=arm, runs=len(state.records.get(arm, [])))


def _failed_local_answer_record(
    arm: str, current: TaskState, prepared: PreparedRun, settings: Settings
) -> dict[str, Any]:
    validation = {
        "valid": False,
        "rejection_reasons": [{"code": "LOCAL_ANSWER_FAILED"}],
        "constraints_checked": [],
        "recalculated": {},
    }
    scores = {
        "intent_score": 0.0,
        "numeric_score": 0.0,
        "numeric_fields": [],
        "proposal_score": 0.0,
        "evidence_score": 0.0,
        "utility": 0.0,
    }
    return {
        "arm": arm,
        "task_id": current.task_id,
        "profile_id": current.profile_id,
        "intent": current.intent,
        "provider": "openrouter" if arm in CLOUD_ARMS else ("ollama" if arm == "E" else "local"),
        "model": MODEL if arm in CLOUD_ARMS else (LOCAL_MODEL if arm == "E" else "deterministic-advisor-v1"),
        "attempts": 0,
        "status": "failed",
        "failure": f"local answer failed: {current.local_answer_failure}",
        "failure_code": "LOCAL_ANSWER_FAILED",
        "leakage": _empty_leakage(),
        "response_leakage": _empty_leakage(),
        "outbound_context_sha256": None,
        "prompt_sha256": None,
        "outbound_context_chars": None,
        "prompt_chars": None,
        "proposal_received": False,
        "proposal": None,
        "proposal_validation": validation,
        "scores": scores,
        "local_answer_scores": current.local_answer_scores,
        "latency_ms": 0.0,
        "end_to_end_ms": round(current.local_answer_ms, 4),
        "usage": _zero_usage(),
        "request_id": None,
        "response_content": None,
        "validation_rejection_codes": ["LOCAL_ANSWER_FAILED"],
    }


def _zero_usage() -> dict[str, Any]:
    return {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cached_tokens": 0,
        "cost_usd": 0.0,
        "cost_source": "local_zero_cost",
    }


def _append_record(state: RunState, arm: str, record: dict[str, Any]) -> None:
    state.records.setdefault(arm, []).append(record)
    state.done.add((arm, str(record["task_id"])))
    _append_jsonl(state.raw_dir / f"arm_{arm}.jsonl", record)
    _log(
        state,
        "record",
        arm=arm,
        task_id=record.get("task_id"),
        status=record.get("status"),
        failure=record.get("failure_code"),
        proposal_valid=bool(record.get("proposal_validation", {}).get("valid")),
        utility=record.get("scores", {}).get("utility"),
    )


def _run_f_arm(
    prepared: PreparedRun,
    state: RunState,
    execution_states: list[TaskState],
    progress: Any,
) -> None:
    for current in execution_states:
        if ("F", current.task_id) in state.done:
            continue
        if current.local_answer_failure:
            record = _failed_local_answer_record("F", current, prepared, prepared.settings)
            _append_record(state, "F", record)
            continue
        started = time.perf_counter()
        f_result = current.f_proposal_result
        if f_result is None:
            f_result = generate_proposal_for_arm(
                "F",
                intent=current.intent,
                snapshot=prepared.snapshots[current.profile_id],
                task=current.task,
                compile_result=None,
            )
        validation = f_result["validation"]
        scores = score_task(
            task=current.task,
            expected=current.expected,
            answer=current.local_answer,
            validation=validation,
            evidence_result=current.evidence_result,
        )
        latency_ms = (time.perf_counter() - started) * 1000.0
        if current.f_latency_ms:
            latency_ms = current.f_latency_ms
        record = {
            "arm": "F",
            "task_id": current.task_id,
            "profile_id": current.profile_id,
            "intent": current.intent,
            "provider": "local",
            "model": "deterministic-advisor-v1",
            "attempts": 0,
            "status": "ok",
            "failure": None,
            "failure_code": None,
            "leakage": _empty_leakage(),
            "response_leakage": _empty_leakage(),
            "outbound_context_sha256": None,
            "prompt_sha256": None,
            "outbound_context_chars": None,
            "prompt_chars": None,
            "proposal_received": True,
            "proposal": f_result["proposal"],
            "proposal_validation": validation,
            "scores": scores,
            "local_answer_scores": current.local_answer_scores,
            "latency_ms": round(latency_ms, 4),
            "end_to_end_ms": round(latency_ms + current.local_answer_ms, 4),
            "local_answer_ms": round(current.local_answer_ms, 4),
            "usage": _zero_usage(),
            "request_id": None,
            "response_content": None,
            "validation_rejection_codes": [
                str(item.get("code")) for item in (validation.get("rejection_reasons") or [])
            ],
        }
        _append_record(state, "F", record)
        if progress is not None and callable(progress):
            progress("local", "F", current.task_id, record)


def _run_e_arm(
    prepared: PreparedRun,
    state: RunState,
    execution_states: list[TaskState],
    options: RunOptions,
    client: OllamaClient | None,
    progress: Any,
) -> None:
    settings = prepared.settings
    if client is None or not state.local_available:
        state.blocked_reasons.append("local Ollama model unavailable; arm E not run")
        _log(state, "local_model_unavailable", model=options.local_model, verification=state.local_model)
        return
    prompt_by_key = {(spec["arm"], spec["task_id"]): spec for spec in state.prompt_specs}
    schema_cache: dict[str, dict[str, Any]] = {}
    consecutive = 0
    try:
        local_port = urlparse(options.local_base_url).port or 11434
    except ValueError:
        local_port = 11434
    resource_owner_pid = sample_process_owner(local_port)
    for current in execution_states:
        if ("E", current.task_id) in state.done:
            continue
        if current.local_answer_failure:
            record = _failed_local_answer_record("E", current, prepared, settings)
            _append_record(state, "E", record)
            continue
        context_json = prepared.context_json_for("E", current)
        if context_json is None:
            continue
        task = prepared.task_for("E", current)
        messages = messages_for("E", context_json, task)
        prompt_spec = prompt_by_key.get(("E", current.task_id))
        computed_prompt_sha = prompt_digest(messages)
        if prompt_spec is not None and prompt_spec.get("prompt_sha256") != computed_prompt_sha:
            raise RuntimeError("E prompt digest mismatch against the frozen spec")
        prompt_info = {
            "outbound_leakage": prepared.leakage_for("E", current),
            "context_sha256": prompt_spec.get("context_sha256")
            if prompt_spec is not None
            else sha256_text(context_json),
            "prompt_sha256": computed_prompt_sha,
            "context_chars": prompt_spec.get("context_chars")
            if prompt_spec is not None
            else len(context_json),
            "prompt_chars": prompt_spec.get("prompt_chars")
            if prompt_spec is not None
            else len(SYSTEM_PROMPT) + len(messages[1]["content"]),
        }
        schema_mode = options.local_schema_mode
        schema_key = f"{schema_mode}:{current.intent}"
        if schema_key not in schema_cache:
            schema_cache[schema_key] = response_schema(
                settings, mode=schema_mode, intent=current.intent
            )
        attempts = 0
        final_result: CompletionResult | None = None
        started = time.perf_counter()
        with ResourceSampler(owner_pid=resource_owner_pid) as sampler:
            while attempts <= options.max_retries:
                attempts += 1
                final_result = client.complete(
                    messages,
                    schema_cache[schema_key],
                    temperature=options.temperature,
                    max_output_tokens=options.local_max_output_tokens,
                    num_ctx=options.local_num_ctx,
                    seed=options.seed,
                    num_thread=options.local_num_thread,
                    num_batch=options.local_num_batch,
                )
                if final_result.ok or not final_result.retryable or attempts > options.max_retries:
                    break
        assert final_result is not None
        latency_ms = (time.perf_counter() - started) * 1000.0
        resource_summary = sampler.summary()
        validation = {
            "valid": False,
            "rejection_reasons": [{"code": "PROVIDER_FAILED"}],
            "constraints_checked": [],
            "recalculated": {},
        }
        proposal = None
        failure = None
        failure_code = None
        if final_result.ok:
            validation, proposal = _validate_live_proposal(
                final_result.parsed,
                arm="E",
                state=current,
                snapshot=prepared.snapshots[current.profile_id],
            )
        else:
            failure_code = _model_failure_code(final_result)
            failure = f"{final_result.outcome}: {final_result.error or 'no detail'}"
        scores = score_task(
            task=current.task,
            expected=current.expected,
            answer=current.local_answer,
            validation=validation,
            evidence_result=current.evidence_result,
        )
        if failure:
            scores["utility"] = 0.0
        response_leakage = _response_leakage(settings, prepared.corpus, final_result.content or "")
        usage = final_result.usage or _zero_usage()
        prompt_eval_ns = usage.get("prompt_eval_duration_ns")
        eval_ns = usage.get("eval_duration_ns")
        completion_tokens = int(usage.get("completion_tokens") or 0)
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        telemetry = {
            "prompt_eval_ms": round(float(prompt_eval_ns) / 1e6, 3) if prompt_eval_ns else None,
            "generation_tok_s": (
                round(completion_tokens / (float(eval_ns) / 1e9), 4)
                if eval_ns and completion_tokens
                else None
            ),
            "prompt_eval_tok_s": (
                round(prompt_tokens / (float(prompt_eval_ns) / 1e9), 4)
                if prompt_eval_ns and prompt_tokens
                else None
            ),
            "load_duration_ms": (
                round(float(usage.get("load_duration_ns")) / 1e6, 3)
                if usage.get("load_duration_ns")
                else None
            ),
            "total_duration_ms": (
                round(float(usage.get("total_duration_ns")) / 1e6, 3)
                if usage.get("total_duration_ns")
                else None
            ),
        }
        record = {
            "arm": "E",
            "task_id": current.task_id,
            "profile_id": current.profile_id,
            "intent": current.intent,
            "provider": "ollama",
            "model": final_result.model or options.local_model,
            "attempts": attempts,
            "status": "failed" if failure else "ok",
            "failure": failure,
            "failure_code": failure_code,
            "leakage": prompt_info["outbound_leakage"],
            "response_leakage": response_leakage,
            "outbound_context_sha256": prompt_info["context_sha256"],
            "prompt_sha256": prompt_info["prompt_sha256"],
            "outbound_context_chars": prompt_info["context_chars"],
            "prompt_chars": prompt_info["prompt_chars"],
            "proposal_received": bool(final_result.ok and final_result.parsed is not None),
            "proposal": proposal if proposal is not None else final_result.parsed,
            "proposal_validation": validation,
            "scores": scores,
            "local_answer_scores": current.local_answer_scores,
            "latency_ms": round(latency_ms, 4),
            "end_to_end_ms": round(latency_ms + current.local_answer_ms, 4),
            "local_answer_ms": round(current.local_answer_ms, 4),
            "usage": usage,
            "prompt_eval_ms": telemetry["prompt_eval_ms"],
            "generation_tok_s": telemetry["generation_tok_s"],
            "prompt_eval_tok_s": telemetry["prompt_eval_tok_s"],
            "load_duration_ms": telemetry["load_duration_ms"],
            "total_duration_ms": telemetry["total_duration_ms"],
            "resources": resource_summary,
            "local_only": True,
            "external_fallback_used": False,
            "request_id": None,
            "response_content": (final_result.content or "")[:4000] if final_result.content else None,
            "validation_rejection_codes": [
                str(item.get("code")) for item in (validation.get("rejection_reasons") or [])
            ],
        }
        _append_record(state, "E", record)
        if failure:
            consecutive += 1
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                state.blocked_reasons.append("local Ollama consecutive failures")
                _log(state, "stop_local_consecutive_failures", model=options.local_model)
                return
        else:
            consecutive = 0
        if progress is not None and callable(progress):
            progress("local", "E", current.task_id, record)
    _log(state, "arm_finish", arm="E", runs=len(state.records.get("E", [])))
