#!/usr/bin/env python3
"""Verify OpenRouter account privacy settings against the application config.

Checks the management API (guardrails, key info, credits) when
``OPENROUTER_MANAGEMENT_KEY`` is available, always records fingerprint-only
key metadata, and never prints or stores API keys.  With no management key the
report is marked ``blocked`` and the process exits non-zero.

The application side of the check validates the request routing configuration
(``zdr=true``, ``data_collection=deny``, ``allow_fallbacks=false``,
``provider.only``) and the allowlists from the running privacy-gateway
container when available, otherwise from ``.env`` plus the release hybrid
override.  No request is sent to the OpenRouter inference endpoint.

Exit codes: 0 pass/pass_with_limitations, 1 fail, 2 blocked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_ENV = ROOT / ".env"
DEFAULT_OUTPUT = ROOT / "evidence/v1.0.0-rc.3/security/openrouter_privacy.json"
RELEASE = "v1.0.0-rc.3"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"

# Approved release allowlists (must also match the effective application config).
APPROVED_MODELS = ("openai/gpt-4.1-mini", "openai/gpt-4.1-nano")
APPROVED_PROVIDERS = ("azure",)

APP_ENV_KEYS = (
    "PVC_FO_CLOUD_PROVIDER",
    "PVC_FO_CLOUD_MODEL",
    "PVC_FO_HYBRID_CLOUD_PROVIDER",
    "PVC_FO_HYBRID_CLOUD_MODEL",
    "PVC_FO_HYBRID_ENABLED",
    "PVC_FO_LIVE_CLOUD_ENABLED",
    "PVC_FO_OPENROUTER_BASE_URL",
    "PVC_FO_OPENROUTER_MODEL_ALLOWLIST",
    "PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST",
    "PVC_FO_OPENROUTER_ZDR",
    "PVC_FO_OPENROUTER_DATA_COLLECTION",
    "PVC_FO_OPENROUTER_PROMPT_LOGGING",
    "PVC_FO_OPENROUTER_SAFETY_RETENTION",
    "PVC_FO_OPENROUTER_STRUCTURED_OUTPUTS",
)

_SECRET_KEY_RE = re.compile(r"key|secret|token|password|credential|authorization|cookie", re.I)
_SECRET_VALUE_RE = re.compile(r"(sk-(?:or-v1-)?[A-Za-z0-9._-]{8,})")


def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name.startswith("export "):
            name = name[7:].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[name] = value
    return values


def _fingerprint(value: str | None) -> str | None:
    if not value:
        return None
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _parse_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        output: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            flag_like = lowered.startswith(
                ("is_", "has_", "allow_", "require_", "free_", "paid_")
            )
            identifier_like = lowered.endswith(("_id", "_ids")) or lowered in {"id", "key_id", "key_ids"}
            if (
                _SECRET_KEY_RE.search(lowered)
                and not flag_like
                and not identifier_like
                and isinstance(item, (str, list, dict))
            ):
                output[str(key)] = "<redacted>"
            else:
                output[str(key)] = _sanitize(item)
        return output
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, str):
        return _SECRET_VALUE_RE.sub(lambda match: _fingerprint(match.group(1)) or "<redacted>", value)
    return value


def _request_json(
    url: str, key: str, *, timeout: float = 20.0, opener: Callable[..., Any] | None = None
) -> dict[str, Any]:
    """GET a JSON endpoint with Bearer auth; never return or log the key."""

    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "User-Agent": "PrivateVault-CFO-openrouter-privacy-verify/1",
        },
        method="GET",
    )
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            status = int(getattr(response, "status", 200))
    except urllib.error.HTTPError as exc:
        return {
            "ok": False,
            "status": int(exc.code),
            "payload": None,
            "error": f"HTTP {exc.code}",
        }
    except Exception as exc:  # noqa: BLE001 - report transport failures, never the key
        return {
            "ok": False,
            "status": None,
            "payload": None,
            "error": f"{type(exc).__name__}: {str(exc)[:160]}",
        }
    try:
        payload = json.loads(body) if body.strip() else None
    except json.JSONDecodeError:
        return {
            "ok": False,
            "status": status,
            "payload": None,
            "error": "response was not valid JSON",
        }
    return {"ok": 200 <= status < 300, "status": status, "payload": _sanitize(payload), "error": None}


def _docker_container_env(prefix: str) -> dict[str, str] | None:
    """Read only the allowlisted non-secret app settings from the gateway."""

    name = f"{prefix}-privacy-gateway"
    try:
        proc = subprocess.run(
            ["docker", "inspect", name],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except Exception:  # noqa: BLE001
        return None
    if proc.returncode != 0:
        return None
    try:
        payload = json.loads(proc.stdout)
        env_items = (payload[0].get("Config") or {}).get("Env") or []
    except Exception:  # noqa: BLE001
        return None
    selected: dict[str, str] = {}
    for item in env_items:
        if "=" not in item:
            continue
        key, value = item.split("=", 1)
        if key in APP_ENV_KEYS:
            selected[key] = value
    return selected or None


def _walk(obj: Any, path: str = "") -> list[tuple[str, str, Any]]:
    items: list[tuple[str, str, Any]] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            child = f"{path}.{key}" if path else str(key)
            items.append((child, str(key), value))
            items.extend(_walk(value, child))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            items.extend(_walk(value, f"{path}[{index}]"))
    return items


def _find_values(payload: Any, predicate: Callable[[str], bool]) -> list[tuple[str, Any]]:
    return [(path, value) for path, key, value in _walk(payload) if predicate(key.lower())]


def _split_allowlist(value: str | None) -> list[str]:
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def _effective_app_config(
    env: dict[str, str], app_env: dict[str, str], source: str
) -> dict[str, Any]:
    provider = str(app_env.get("PVC_FO_CLOUD_PROVIDER", "")).strip().lower()
    model = str(app_env.get("PVC_FO_CLOUD_MODEL", "")).strip()
    if source != "docker":
        hybrid_provider = str(app_env.get("PVC_FO_HYBRID_CLOUD_PROVIDER", "")).strip().lower()
        hybrid_model = str(app_env.get("PVC_FO_HYBRID_CLOUD_MODEL", "")).strip()
        provider = hybrid_provider or provider or "mock"
        model = hybrid_model or model
    models = _split_allowlist(
        app_env.get("PVC_FO_OPENROUTER_MODEL_ALLOWLIST")
        or env.get("PVC_FO_OPENROUTER_MODEL_ALLOWLIST")
        or ",".join(APPROVED_MODELS)
    )
    providers = [
        item.lower()
        for item in _split_allowlist(
            app_env.get("PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST")
            or env.get("PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST")
            or ",".join(APPROVED_PROVIDERS)
        )
    ]
    return {
        "source": source,
        "cloud_provider": provider,
        "cloud_model": model,
        "openrouter_model_allowlist": models,
        "openrouter_provider_allowlist": providers,
        "openrouter_zdr": _parse_bool(app_env.get("PVC_FO_OPENROUTER_ZDR"), True),
        "openrouter_data_collection": str(
            app_env.get("PVC_FO_OPENROUTER_DATA_COLLECTION", "deny")
        ).strip().lower(),
        "openrouter_prompt_logging": _parse_bool(
            app_env.get("PVC_FO_OPENROUTER_PROMPT_LOGGING"), False
        ),
        "openrouter_safety_retention": _parse_bool(
            app_env.get("PVC_FO_OPENROUTER_SAFETY_RETENTION"), False
        ),
        "openrouter_structured_outputs": _parse_bool(
            app_env.get("PVC_FO_OPENROUTER_STRUCTURED_OUTPUTS"), True
        ),
        "openrouter_base_url": str(
            app_env.get("PVC_FO_OPENROUTER_BASE_URL")
            or env.get("PVC_FO_OPENROUTER_BASE_URL")
            or env.get("PVC_FO_BASE_URL")
            or DEFAULT_BASE_URL
        ),
    }


def _app_request_checks(app_config: dict[str, Any]) -> dict[str, Any]:
    models = sorted(app_config["openrouter_model_allowlist"])
    providers = sorted(app_config["openrouter_provider_allowlist"])
    approved_models = sorted(APPROVED_MODELS)
    approved_providers = sorted(APPROVED_PROVIDERS)
    expected_allowlists = models == approved_models and providers == approved_providers
    expected_request = {
        "provider": "openrouter",
        "model": app_config["cloud_model"],
        "provider_routing": {
            "only": providers,
            "zdr": True,
            "data_collection": "deny",
            "allow_fallbacks": False,
            "require_parameters": True,
        },
        "prompt_logging": False,
        "safety_retention": False,
    }
    observed_request = {
        "provider": app_config["cloud_provider"],
        "model": app_config["cloud_model"],
        "provider_routing": {
            "only": providers,
            "zdr": app_config["openrouter_zdr"],
            "data_collection": app_config["openrouter_data_collection"],
            "allow_fallbacks": False,
            "require_parameters": True,
        },
        "prompt_logging": app_config["openrouter_prompt_logging"],
        "safety_retention": app_config["openrouter_safety_retention"],
    }
    raw_ok = (
        app_config["cloud_provider"] == "openrouter"
        and app_config["cloud_model"] in app_config["openrouter_model_allowlist"]
        and expected_allowlists
        and observed_request == expected_request
    )
    resolved: dict[str, Any] = {}
    resolve_status = "pass"
    resolve_error = None
    try:  # Validate with the same fail-closed resolver used by the gateway.
        from pvcfo.config import Settings
        from pvcfo.gateway.provider import resolve_openrouter_config

        settings = Settings(
            _env_file=None,
            cloud_provider=app_config["cloud_provider"],
            cloud_model=app_config["cloud_model"],
            openrouter_model_allowlist=",".join(app_config["openrouter_model_allowlist"]),
            openrouter_provider_allowlist=",".join(app_config["openrouter_provider_allowlist"]),
            openrouter_zdr=app_config["openrouter_zdr"],
            openrouter_data_collection=app_config["openrouter_data_collection"],
            openrouter_prompt_logging=app_config["openrouter_prompt_logging"],
            openrouter_safety_retention=app_config["openrouter_safety_retention"],
            openrouter_structured_outputs=app_config["openrouter_structured_outputs"],
            openrouter_base_url=app_config["openrouter_base_url"],
        )
        config = resolve_openrouter_config(settings)
        resolved = config.audit_dict()
        route = resolved["provider_routing"]
        if route != expected_request["provider_routing"]:
            resolve_status = "fail"
            resolve_error = "resolved provider routing differs from required values"
    except Exception as exc:  # noqa: BLE001 - configuration error is a finding, not a crash
        resolve_status = "fail"
        resolve_error = f"{type(exc).__name__}: {str(exc)[:200]}"
    return {
        "status": "pass" if (raw_ok and resolve_status == "pass") else "fail",
        "approved_allowlists": expected_allowlists,
        "expected_request": expected_request,
        "observed_request": observed_request,
        "resolved_config": resolved,
        "resolve_status": resolve_status,
        "resolve_error": resolve_error,
    }


def _guardrail_assignment(key_payloads: list[Any], guardrail_payload: Any) -> dict[str, Any]:
    references: list[dict[str, Any]] = []
    for payload in key_payloads:
        for _path, value in _find_values(payload, lambda key: "guardrail" in key):
            references.append({"path": _path, "value": value})
    truthy = [
        item
        for item in references
        if item["value"] not in (None, False, "", [], {}) and item["value"] != "none"
    ]
    if references:
        return {
            "status": "pass" if truthy else "fail",
            "reason": "key/account payload references guardrails"
            if truthy
            else "key/account payload explicitly has no guardrail assignment",
            "references": references,
        }
    key_identifiers: set[str] = set()
    for payload in key_payloads:
        for _path, key, value in _walk(payload):
            if isinstance(value, (str, int)) and any(
                token in key.lower() for token in ("label", "hash", "key_id", "workspace", "name")
            ):
                key_identifiers.add(str(value))
    guardrail_keys: list[dict[str, Any]] = []
    for path, key, value in _walk(guardrail_payload):
        if any(
            token in key.lower()
            for token in ("key_id", "key_ids", "keys", "workspace_id", "workspace_ids", "workspaces")
        ):
            guardrail_keys.append({"path": path, "value": value})
    matched = []
    for item in guardrail_keys:
        values = item["value"] if isinstance(item["value"], list) else [item["value"]]
        if any(str(value) in key_identifiers for value in values):
            matched.append(item)
    if matched:
        return {
            "status": "pass",
            "reason": "guardrail assignment matches a key/workspace identifier",
            "references": matched,
        }
    return {
        "status": "blocked",
        "reason": "guardrail assignment to this key/workspace could not be established from the API responses",
        "references": references,
    }


def _status_from_http(result: dict[str, Any]) -> str:
    if result.get("ok"):
        return "pass"
    status = result.get("status")
    if status in (401, 403):
        return "fail"
    return "blocked"


def _zdr_observations(payloads: list[Any]) -> list[dict[str, Any]]:
    """Collect ZDR flags, expanding group maps such as ``zdr_required``."""

    observations: list[dict[str, Any]] = []
    for payload in payloads:
        for path, key, value in _walk(payload):
            lowered = key.lower()
            if "zdr" not in lowered and "zero_data_retention" not in lowered:
                continue
            if isinstance(value, dict):
                for group, flag in value.items():
                    if isinstance(flag, bool):
                        observations.append(
                            {"path": f"{path}.{group}", "group": str(group), "value": flag}
                        )
            elif isinstance(value, bool):
                observations.append({"path": path, "value": value})
    return observations


def _apply_policy_checks(checks: dict[str, Any], payloads: list[Any]) -> None:
    """Evaluate ZDR, Safety Retention and prompt-logging data from API payloads."""

    combined = [{"data": payloads}]
    zdr_values = _zdr_observations(payloads)
    if not zdr_values:
        checks["zdr_required_all_groups"] = {
            "status": "blocked",
            "reason": "no ZDR setting was exposed by the API responses",
            "observed": [],
        }
    else:
        required = all(item["value"] is True for item in zdr_values)
        checks["zdr_required_all_groups"] = {
            "status": "pass" if required else "fail",
            "reason": "all observed ZDR flags are true"
            if required
            else "at least one account/guardrail ZDR flag is not required",
            "observed": zdr_values,
        }

    google = _find_values(
        combined, lambda key: "safety_retention" in key and "google" in key
    )
    other = _find_values(
        combined, lambda key: "safety_retention" in key and "other" in key
    )
    missing = []
    if not google:
        missing.append("allow_safety_retention_google")
    if not other:
        missing.append("allow_safety_retention_other")
    safety_values = google + other
    safety_truthy = [
        {"path": path, "value": value}
        for path, value in safety_values
        if isinstance(value, bool) and value
    ]
    if missing:
        checks["safety_retention_disabled"] = {
            "status": "blocked",
            "reason": "missing safety-retention fields: " + ", ".join(missing),
            "observed": safety_values,
        }
    elif safety_truthy:
        checks["safety_retention_disabled"] = {
            "status": "fail",
            "reason": "a Safety Retention exception is enabled",
            "observed": safety_values,
        }
    else:
        checks["safety_retention_disabled"] = {
            "status": "pass",
            "reason": "both Safety Retention exception flags are false",
            "observed": safety_values,
        }

    training_policy = [
        {"path": path, "value": value}
        for path, value in _find_values(combined, lambda key: "training_disabled" in key)
    ]
    prompt_values = [
        {"path": path, "value": value}
        for path, value in _find_values(
            combined, lambda key: "prompt_log" in key or "log_prompt" in key or "prompt_logging" in key
        )
    ]
    if prompt_values:
        enabled = any(isinstance(item["value"], bool) and item["value"] for item in prompt_values)
        checks["prompt_logging_disabled"] = {
            "status": "fail" if enabled else "pass",
            "reason": "prompt logging is enabled" if enabled else "prompt logging is disabled",
            "observed": prompt_values,
            "observed_training_policy": training_policy,
        }
    else:
        checks["prompt_logging_disabled"] = {
            "status": "not_verifiable",
            "reason": "the API responses do not expose a prompt-logging setting; no separate observability API was supplied",
            "observed": [],
            "observed_training_policy": training_policy,
        }


def verify(
    env: dict[str, str],
    *,
    fetch: Callable[..., dict[str, Any]] = _request_json,
    app_env: dict[str, str] | None = None,
    app_env_source: str | None = None,
    base_url: str | None = None,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Produce the privacy verification report without printing any secrets."""

    if app_env is None:
        app_env = {key: env[key] for key in APP_ENV_KEYS if key in env}
        app_env_source = app_env_source or "dotenv+hybrid-overrides"
    source = app_env_source or "explicit-app-env"
    api_key = str(env.get("OPENROUTER_API_KEY") or env.get("PVC_FO_OPENROUTER_API_KEY") or "").strip()
    management_key = str(
        env.get("OPENROUTER_MANAGEMENT_KEY") or env.get("PVC_FO_OPENROUTER_MANAGEMENT_KEY") or ""
    ).strip()
    resolved_base = str(
        base_url
        or app_env.get("PVC_FO_OPENROUTER_BASE_URL")
        or env.get("PVC_FO_OPENROUTER_BASE_URL")
        or DEFAULT_BASE_URL
    ).rstrip("/")

    app_config = _effective_app_config(env, app_env, source)
    app_check = _app_request_checks(app_config)

    checks: dict[str, Any] = {
        "app_request_config": app_check,
        "non_management_key_info": {
            "status": "blocked",
            "present": bool(api_key),
            "http_status": None,
            "error": "OPENROUTER_API_KEY is absent",
        },
        "management_key": {"status": "blocked", "present": bool(management_key)},
        "guardrails_assigned": {"status": "blocked"},
        "zdr_required_all_groups": {"status": "blocked"},
        "safety_retention_disabled": {"status": "blocked"},
        "allowlist_matches_app_config": {"status": "blocked"},
        "prompt_logging_disabled": {"status": "blocked"},
        "management_credits": {"status": "blocked"},
    }
    observed: dict[str, Any] = {"key_info": None, "management_key_info": None, "guardrails": None, "credits": None}
    limitations: list[str] = []
    reasons: list[str] = []

    non_management_result: dict[str, Any] | None = None
    if api_key:
        non_management_result = fetch(f"{resolved_base}/key", api_key, timeout=timeout)
        checks["non_management_key_info"] = {
            "status": _status_from_http(non_management_result),
            "present": True,
            "http_status": non_management_result.get("status"),
            "error": non_management_result.get("error"),
        }
        if non_management_result.get("ok"):
            observed["key_info"] = non_management_result.get("payload")
        else:
            reasons.append(
                f"non-management key info request failed: {non_management_result.get('error')}"
            )

    key_payloads: list[Any] = []
    if observed.get("key_info") is not None:
        key_payloads.append(observed["key_info"])
    if key_payloads:
        # The non-management key endpoint already exposes account data-policy
        # flags.  Evaluate them even when the management key is unavailable so
        # an observed noncompliance is reported as FAIL, not hidden as BLOCKED.
        _apply_policy_checks(checks, key_payloads)
    guardrails_payload: Any = None
    management_key_info_payload: Any = None
    if management_key:
        checks["management_key"] = {"status": "pass", "present": True}
        guardrails_result = fetch(f"{resolved_base}/guardrails", management_key, timeout=timeout)
        credits_result = fetch(f"{resolved_base}/credits", management_key, timeout=timeout)
        key_result = fetch(f"{resolved_base}/key", management_key, timeout=timeout)
        for _name, result, key in (
            ("guardrails", guardrails_result, "guardrails"),
            ("credits", credits_result, "credits"),
            ("management_key_info", key_result, "management_key_info"),
        ):
            observed[key] = result.get("payload") if result.get("ok") else None
        if observed.get("management_key_info") is not None:
            management_key_info_payload = observed["management_key_info"]
            key_payloads.append(management_key_info_payload)
        guardrails_payload = observed.get("guardrails")
        checks["management_credits"]["status"] = _status_from_http(credits_result)
        checks["management_credits"]["http_status"] = credits_result.get("status")
        if not guardrails_result.get("ok"):
            checks["guardrails_assigned"]["status"] = _status_from_http(guardrails_result)
            checks["guardrails_assigned"]["error"] = guardrails_result.get("error")
            reasons.append(f"guardrails request failed: {guardrails_result.get('error')}")
        else:
            assignment = _guardrail_assignment(key_payloads, guardrails_payload)
            checks["guardrails_assigned"] = assignment
            combined = [guardrails_payload, *key_payloads]
            _apply_policy_checks(checks, combined)

            model_values = [
                value
                for payload in combined
                for _, value in _find_values(
                    payload,
                    lambda key: "model" in key
                    and ("allow" in key or "allowlist" in key or key in {"models", "allowedmodels"}),
                )
                if isinstance(value, list)
            ]
            provider_values = [
                value
                for payload in combined
                for _, value in _find_values(
                    payload,
                    lambda key: "provider" in key
                    and ("allow" in key or "allowlist" in key or key in {"providers", "allowedproviders"}),
                )
                if isinstance(value, list)
            ]
            if not model_values or not provider_values:
                checks["allowlist_matches_app_config"] = {
                    "status": "blocked",
                    "reason": "model/provider allowlists were not exposed by the API responses",
                    "observed": {
                        "models": [str(item) for item in model_values],
                        "providers": [str(item) for item in provider_values],
                    },
                }
            else:
                expected_models = sorted(APPROVED_MODELS)
                expected_providers = sorted(APPROVED_PROVIDERS)
                model_sets = [sorted({str(item) for item in value}) for value in model_values]
                provider_sets = [
                    sorted({str(item).lower() for item in value}) for value in provider_values
                ]
                matches = all(item == expected_models for item in model_sets) and all(
                    item == expected_providers for item in provider_sets
                )
                checks["allowlist_matches_app_config"] = {
                    "status": "pass" if matches else "fail",
                    "reason": "guardrail allowlists equal the approved/app allowlists"
                    if matches
                    else "guardrail allowlists differ from the approved/app allowlists",
                    "observed": {
                        "models": model_sets,
                        "providers": provider_sets,
                    },
                    "expected": {"models": expected_models, "providers": expected_providers},
                }

    else:
        reasons.append(
            "OPENROUTER_MANAGEMENT_KEY is absent from .env and the process environment; guardrail, ZDR, Safety Retention, allowlist, credits and prompt-logging settings could not be verified."
        )
        for check_name in (
            "guardrails_assigned",
            "zdr_required_all_groups",
            "safety_retention_disabled",
            "allowlist_matches_app_config",
            "prompt_logging_disabled",
            "management_credits",
        ):
            if checks[check_name].get("status") == "blocked" and not checks[check_name].get("reason"):
                checks[check_name]["reason"] = "management key absent"

    if checks["prompt_logging_disabled"].get("status") == "not_verifiable":
        limitations.append(
            "Prompt logging could not be verified through the management API. The application sends no prompt-logging field, sets prompt_logging=false in its config, and still requires an owner attestation that account-level prompt logging/observability is disabled."
        )

    for check_name, check in checks.items():
        if check.get("status") == "fail" and check.get("reason"):
            reasons.append(f"{check_name}: {check['reason']}")
    reasons = list(dict.fromkeys(reasons))
    statuses = [check.get("status") for check in checks.values()]
    if "fail" in statuses:
        verdict = "fail"
    elif not management_key or "blocked" in statuses:
        verdict = "blocked"
    elif checks["prompt_logging_disabled"]["status"] == "not_verifiable":
        verdict = "pass_with_limitations"
    else:
        verdict = "pass"
    if verdict == "blocked" and not reasons:
        reasons.append("one or more required management API observations were unavailable")
    if verdict == "pass_with_limitations":
        reasons.append("required checks passed; prompt logging remains an owner attestation")
    owner_actions: list[str] = []
    if not management_key:
        owner_actions.append(
            "Add OPENROUTER_MANAGEMENT_KEY to .env (empty placeholder exists in .env.example) and rerun this script."
        )
    if checks["zdr_required_all_groups"].get("status") == "fail":
        false_groups = [
            item.get("group") or item.get("path")
            for item in checks["zdr_required_all_groups"].get("observed", [])
            if item.get("value") is False
        ]
        owner_actions.append(
            "Set OpenRouter account/guardrail privacy to ZDR required for all groups; currently not required for: "
            + ", ".join(str(group) for group in false_groups)
            + "."
        )
    if checks["safety_retention_disabled"].get("status") != "pass":
        owner_actions.append(
            "Confirm the guardrail assigned to the key/workspace has allow_safety_retention_google=false and allow_safety_retention_other=false, with no Safety Retention exceptions."
        )
    if checks["allowlist_matches_app_config"].get("status") != "pass":
        owner_actions.append(
            "Confirm the guardrail/key/workspace allowlist is exactly models "
            + ", ".join(APPROVED_MODELS)
            + " and provider "
            + ", ".join(APPROVED_PROVIDERS)
            + "."
        )
    if checks["prompt_logging_disabled"].get("status") == "not_verifiable":
        owner_actions.append(
            "Provide an owner attestation and/or observability export showing account-level prompt logging/observability is disabled."
        )
    training_policy = checks["prompt_logging_disabled"].get("observed_training_policy") or []
    if any(
        "training_disabled" in str(item.get("path", ""))
        and item.get("value") is False
        for item in training_policy
    ):
        owner_actions.append(
            "Account data policy still reports a training-disabled flag as false (observed in the key info response); disable model training for prompt data or document why paid-only routing makes it inapplicable."
        )
    payload = {
        "schema_version": "1.0",
        "release": RELEASE,
        "generated_at": datetime.now(UTC).isoformat(),
        "verdict": verdict,
        "verdict_reasons": reasons,
        "checks": checks,
        "app_config": app_config,
        "app_request_config": app_check,
        "keys": {
            "non_management": {
                "present": bool(api_key),
                "fingerprint": _fingerprint(api_key),
            },
            "management": {
                "present": bool(management_key),
                "fingerprint": _fingerprint(management_key),
            },
        },
        "observed_api_fields": observed,
        "management_api_base": resolved_base,
        "owner_actions": owner_actions,
        "limitations": limitations,
        "owner_attestations": {
            "openrouter_account_zdr_only": "not supplied",
            "prompt_logging_disabled": "not supplied",
            "safety_retention_excluded": "not supplied",
        },
        "notes": [
            "No API key is stored or printed; key fields are SHA-256 fingerprints only.",
            "The app-side check mirrors the request-level fields enforced by privacy-gateway.",
            "A missing management key is reported as BLOCKED, never as a pass.",
        ],
    }
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=str(DEFAULT_ENV))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--base-url", default=None)
    parser.add_argument(
        "--app-env-source",
        choices=("auto", "docker", "dotenv"),
        default="auto",
        help="Where to read the effective application OpenRouter configuration.",
    )
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args(argv)
    env = _load_env_file(Path(args.env_file))
    for name in (
        "OPENROUTER_API_KEY",
        "OPENROUTER_MANAGEMENT_KEY",
        "PVC_FO_OPENROUTER_API_KEY",
        "PVC_FO_OPENROUTER_MANAGEMENT_KEY",
        "PVC_FO_CONTAINER_PREFIX",
    ):
        if os.environ.get(name):
            env[name] = os.environ[name]

    app_env: dict[str, str] | None = None
    source = "dotenv+hybrid-overrides"
    if args.app_env_source in {"auto", "docker"}:
        prefix = env.get("PVC_FO_CONTAINER_PREFIX", "pvcfo")
        docker_env = _docker_container_env(prefix)
        if docker_env:
            app_env = docker_env
            source = "docker:pvcfo-privacy-gateway"
        elif args.app_env_source == "docker":
            source = "dotenv+hybrid-overrides (docker inspection unavailable)"
    if app_env is None:
        app_env = {key: env[key] for key in APP_ENV_KEYS if key in env}
        for key in APP_ENV_KEYS:
            if os.environ.get(key):
                app_env[key] = os.environ[key]

    report = verify(
        env,
        app_env=app_env,
        app_env_source=source,
        base_url=args.base_url,
        timeout=args.timeout,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        "verdict": report["verdict"],
        "management_key_present": report["keys"]["management"]["present"],
        "app_request_config": report["checks"]["app_request_config"]["status"],
        "evidence": str(output),
        "verdict_reasons": report["verdict_reasons"],
    }
    print(json.dumps(summary, indent=2))
    if report["verdict"] == "fail":
        return 1
    if report["verdict"] == "blocked":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
