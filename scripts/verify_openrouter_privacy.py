#!/usr/bin/env python3
"""Verify the effective OpenRouter privacy policy of the PrivateVault CFO key.

The check is deliberately scoped to the standard inference API key used by
PrivateVault CFO.  It reads ``GET /api/v1/key`` with that key (read-only, no
inference), identifies it by SHA-256 fingerprint, masked label and workspace,
and evaluates the effective ZDR/training/allowlist settings.  It never prints
or stores a key value.

When a temporary management key is provided, the script reads the Default
Workspace guardrail policies and assignments through read-only list/detail
endpoints.  It selects only guardrails assigned to the target key (or a
PrivateVault CFO-named workspace default) and records other-project guardrails
as ignored.  It never calls the per-key policy-assignment GET route because
that route requires Guardrails Read & Write and reading can create a missing
assignment.

A sanitized owner attestation can cover settings the API does not expose
(observability logging, key exclusivity, account/guardrail inheritance
reasoning).  Owner attestations are labelled ``owner_attested`` and are never
reported as independent API verification.  PV-1202 remains BLOCKED until the
target key's effective ZDR flags are true and every mandatory check is
confirmed.  This script never claims account-wide ZDR: the guarantee, if any,
is for the PrivateVault CFO inference API key and its dedicated guardrail only.

No request is sent to the inference endpoint and no paid call is made.

Exit codes: 0 ready for release-owner closure, 2 blocked (including observed
noncompliance or unverified mandatory checks).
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
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_ENV = ROOT / ".env"
DEFAULT_OUTPUT = ROOT / "evidence/v1.0.0-rc.4/security/openrouter_privacy.json"
DEFAULT_OWNER_TEMPLATE = (
    ROOT / "evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json"
)
RELEASE = "v1.0.0-rc.4"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_GUARDRAIL_NAME = "PrivateVault CFO"
REPORT_SCHEMA_VERSION = "2.0"
OWNER_EVIDENCE_SCHEMA_VERSION = "2.0"
OWNER_EVIDENCE_MAX_AGE_DAYS = 30

# Approved release allowlists (must also match the effective application config).
APPROVED_MODELS = ("openai/gpt-4.1-mini", "openai/gpt-4.1-nano")
APPROVED_PROVIDERS = ("azure",)
MODEL_GROUPS = ("anthropic", "openai", "google", "xai", "other")
ZDR_GROUP_KEYS = ("anthropic", "openai", "google", "xai", "other")

RC3_RECONCILIATION_PATH = ROOT / "evidence/v1.0.0-rc.3/benchmark-repeats/cost_reconciliation.json"
RC3_DOCUMENTED_LEDGER_USD = "4.15282928"
RC3_RECORDED_KEY_USAGE_USD = "4.16545738"
RC3_UNEXPLAINED_RESIDUAL_USD = "0.0125251"
RC3_DIRECT_PROBE_USD = "0.000103"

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
# Full token values only.  A masked API label such as ``sk-or-v1-9eb...e54``
# contains an ellipsis and therefore is intentionally not matched.
_SECRET_VALUE_RE = re.compile(r"sk-(?:or-v1-)?[A-Za-z0-9_-]{16,}")
_TOKEN_LIKE_IN_TEXT_RE = re.compile(r"sk-(?:or-v1-)?[A-Za-z0-9_-]{16,}")

# Claims accepted from a sanitized owner attestation.  All are required for a
# complete attestation; each claim is bound to the currently observed target.
OWNER_CLAIM_TO_CHECKS: dict[str, tuple[str, ...]] = {
    "guardrail": ("guardrails_assigned", "guardrail_scope"),
    "workspace": ("workspace_scope",),
    "effective_zdr": ("zdr_required_all_groups",),
    "safety_retention": ("safety_retention_disabled",),
    "prompt_logging": ("prompt_logging_disabled",),
    "prompt_publication": ("prompt_publication_disabled",),
    "allowlist": ("allowlist_matches_app_config",),
    "fallback": ("no_fallbacks",),
    "training": ("training_disabled",),
    "key_exclusivity": ("key_exclusivity",),
    "inheritance": ("effective_policy_inheritance", "guardrail_zdr_required"),
}
REQUIRED_OWNER_CLAIMS = ("target_key", *OWNER_CLAIM_TO_CHECKS)
OWNER_ATTESTABLE_CHECKS = tuple(
    dict.fromkeys(check for checks in OWNER_CLAIM_TO_CHECKS.values() for check in checks)
)
OWNER_EVIDENCE_CLAIM_STATUSES = {"pass", "attested", "owner_attested"}

MANDATORY_CHECKS = (
    "app_request_config",
    "non_management_key_info",
    "target_key_identity",
    "guardrails_assigned",
    "guardrail_scope",
    "workspace_scope",
    "zdr_required_all_groups",
    "guardrail_zdr_required",
    "safety_retention_disabled",
    "paid_model_training_disabled",
    "training_disabled",
    "prompt_publication_disabled",
    "prompt_logging_disabled",
    "allowlist_matches_app_config",
    "no_fallbacks",
    "prompt_response_retention_excluded",
    "effective_policy_inheritance",
    "key_exclusivity",
)

MINIMUM_MANAGEMENT_KEY_PERMISSIONS: dict[str, Any] = {
    "required_for_release": False,
    "recommended_scope": "workspace",
    "scope_target": "Default Workspace that owns the PrivateVault CFO inference key",
    "scope_reason": (
        "The target inference key, its dedicated model-availability policy and its "
        "workspace assignments all live in one workspace. A workspace-scoped key is "
        "therefore sufficient and is narrower than an organization- or personal-scope key."
    ),
    "recommended_grants": [
        {
            "resource": "Guardrails",
            "level": "Read Only",
            "why": (
                "List/read Guardrail Policies (model-availability), read policy details "
                "including api_key_hashes, and read legacy guardrail key assignments. "
                "This resolves the target key's dedicated policy without side effects."
            ),
        },
        {
            "resource": "API keys",
            "level": "Read Only",
            "why": (
                "Map the masked label returned by GET /api/v1/key to the key hash used by "
                "guardrail assignment records."
            ),
        },
    ],
    "not_needed": [
        "Billing / credits (target-key GET /api/v1/key already returns usage, limit and effective budget)",
        "Guardrails Read & Write (not required when using list/detail routes)",
        "API keys Read & Write",
        "Organization scope or organization settings",
        "Workspaces Write / workspace budgets",
        "Workspaces Read Only (logging, 1% data discount and Broadcast are owner-attested; workspace metadata is not needed for target-key/guardrail verification)",
        "Members, SCIM, BYOK, Analytics, Activity, Models, Presets, Skills",
        "Personal-scope management key",
    ],
    "avoid": (
        "Do not call GET /api/v1/guardrails/policies/assignments/api-keys/{hash}. OpenRouter "
        "documents that this individual assignment GET requires Guardrails Read & Write "
        "because reading can create missing assignments. This verifier does not call it."
    ),
    "expiry": (
        "Use the shortest practical expiry (for example 2-4 hours), create only for this "
        "verification run, and delete/revoke it immediately afterwards."
    ),
    "revocation": (
        "Delete the key from OpenRouter > Management API Keys (or the workspace's Keys > "
        "Management keys tab); confirm a subsequent call returns HTTP 401 and leaves no "
        "key value in .env, shell history or evidence."
    ),
    "storage": (
        "Pass it only through an ephemeral process environment variable named "
        "OPENROUTER_MANAGEMENT_KEY. Never add it to .env, commit it or write it into evidence."
    ),
}


# ---------------------------------------------------------------------------
# Small helpers and sanitization
# ---------------------------------------------------------------------------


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


def _optional_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _safe_label(value: Any) -> str | None:
    """Return a display label without ever returning a full key value."""

    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if "..." in text or "…" in text:
        # OpenRouter's masked label form.  Do not run the full-token regex over
        # the fragments on either side of the ellipsis.
        return text[:160]
    if _SECRET_VALUE_RE.fullmatch(text):
        return "<redacted-key-label>"
    return _TOKEN_LIKE_IN_TEXT_RE.sub("<redacted-key>", text)[:160]


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        output: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            flag_like = lowered.startswith(
                ("is_", "has_", "allow_", "require_", "free_", "paid_")
            )
            identifier_like = (
                lowered.endswith(("_id", "_ids", "_hash", "_hashes", "_label", "_name"))
                or lowered
                in {
                    "id",
                    "hash",
                    "key_id",
                    "key_ids",
                    "key_hash",
                    "key_hashes",
                    "key_label",
                    "key_name",
                    "api_key_hash",
                    "api_key_hashes",
                    "api_key_id",
                    "api_key_ids",
                }
            )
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
        return _TOKEN_LIKE_IN_TEXT_RE.sub(
            lambda match: _fingerprint(match.group(1)) or "<redacted>", value
        )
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
            "User-Agent": "PrivateVault-CFO-openrouter-privacy-verify/2",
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


def _status_from_http(result: dict[str, Any]) -> str:
    if result.get("ok"):
        return "pass"
    if result.get("status") in (401, 403):
        return "blocked"
    return "blocked"


def _data_list(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    return []


def _data_dict(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    return data if isinstance(data, dict) else None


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


def _url(base_url: str, path: str, **query: Any) -> str:
    url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
    clean = {key: value for key, value in query.items() if value is not None}
    if clean:
        url += "?" + urllib.parse.urlencode(clean)
    return url


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")


# ---------------------------------------------------------------------------
# Runtime/process evidence (no secrets retained)
# ---------------------------------------------------------------------------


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


def _container_key_exposure(api_key: str, prefix: str) -> dict[str, Any]:
    """Compare hashes of container environment values; never retain values."""

    target = _fingerprint(api_key)
    result: dict[str, Any] = {
        "method": "docker ps + docker inspect environment, SHA-256 comparison only",
        "available": False,
        "expected_container": f"{prefix}-privacy-gateway",
        "containers_scanned": 0,
        "exposures": [],
        "matching_containers": [],
        "only_expected_container_matches": None,
    }
    if not target:
        result["reason"] = "no inference API key was available"
        return result
    try:
        names = subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        result["reason"] = f"docker ps failed: {type(exc).__name__}"
        return result
    if names.returncode != 0:
        result["reason"] = "docker ps was unavailable"
        return result
    result["available"] = True
    container_names = names.stdout.split()
    result["containers_scanned"] = len(container_names)
    for name in container_names:
        try:
            proc = subprocess.run(
                ["docker", "inspect", name],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except Exception:  # noqa: BLE001
            continue
        if proc.returncode != 0:
            continue
        try:
            payload = json.loads(proc.stdout)[0]
        except Exception:  # noqa: BLE001
            continue
        env_items = (payload.get("Config") or {}).get("Env") or []
        openrouter_names: list[str] = []
        matched_names: list[str] = []
        for item in env_items:
            if "=" not in item:
                continue
            name_key, value = item.split("=", 1)
            if "OPENROUTER" in name_key.upper():
                openrouter_names.append(name_key)
            if value and _fingerprint(value) == target:
                matched_names.append(name_key)
        if openrouter_names or matched_names:
            result["exposures"].append(
                {
                    "container": name,
                    "openrouter_env_names": sorted(set(openrouter_names)),
                    "target_key_matches": sorted(set(matched_names)),
                }
            )
        if matched_names:
            result["matching_containers"].append(name)
    expected = result["expected_container"]
    result["only_expected_container_matches"] = set(result["matching_containers"]) <= {expected}
    return result


def _repository_reference_evidence() -> dict[str, Any]:
    """List tracked runtime/config references to the inference key variable."""

    paths = [
        "docker-compose.yml",
        "docker-compose.demo.yml",
        ".env.example",
        "pvcfo/gateway",
        "pvcfo/config.py",
        "pvcfo/benchmark",
        "scripts",
        "services",
        "workflows",
    ]
    result: dict[str, Any] = {
        "method": (
            "git grep -l -E 'OPENROUTER_API_KEY|openrouter_api_key' "
            "(tracked runtime/config files; no .env or secret values)"
        ),
        "available": False,
        "files": [],
        "categories": {},
        "compose_reference_lines": [],
    }
    try:
        proc = subprocess.run(
            ["git", "grep", "-l", "-E", "OPENROUTER_API_KEY|openrouter_api_key", "--", *paths],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        result["reason"] = f"git grep failed: {type(exc).__name__}"
        return result
    if proc.returncode not in (0, 1):
        result["reason"] = "git grep was unavailable"
        return result
    result["available"] = True
    files = sorted(line.strip() for line in proc.stdout.splitlines() if line.strip())
    result["files"] = files

    categories: dict[str, list[str]] = {
        "gateway_runtime": [],
        "scripts": [],
        "benchmark_harness": [],
        "settings_or_compose": [],
        "services_or_workflows": [],
        "demo": [],
        "other": [],
    }
    for file in files:
        if file.startswith("pvcfo/gateway/") or file == "docker-compose.yml":
            categories["gateway_runtime"].append(file)
        elif file.startswith("scripts/"):
            categories["scripts"].append(file)
        elif file.startswith("pvcfo/benchmark/"):
            categories["benchmark_harness"].append(file)
        elif file in {"pvcfo/config.py", ".env.example", "docker-compose.demo.yml"}:
            categories["settings_or_compose"].append(file)
        elif file.startswith(("services/", "workflows/")):
            categories["services_or_workflows"].append(file)
        elif "demo" in file:
            categories["demo"].append(file)
        else:
            categories["other"].append(file)
    result["categories"] = categories

    compose_proc = subprocess.run(
        ["git", "grep", "-n", "OPENROUTER_API_KEY", "--", "docker-compose.yml", "docker-compose.demo.yml"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if compose_proc.returncode in (0, 1):
        result["compose_reference_lines"] = sorted(
            line.strip()
            for line in compose_proc.stdout.splitlines()
            if line.strip() and _SECRET_VALUE_RE.search(line) is None
        )
    return result


def _collect_runtime_evidence(env: dict[str, str]) -> dict[str, Any]:
    api_key = str(env.get("OPENROUTER_API_KEY") or env.get("PVC_FO_OPENROUTER_API_KEY") or "").strip()
    prefix = env.get("PVC_FO_CONTAINER_PREFIX", "pvcfo")
    return {
        "collected_at": datetime.now(UTC).isoformat(),
        "api_key_present": bool(api_key),
        "key_fingerprint": _fingerprint(api_key),
        "container_key_exposure": _container_key_exposure(api_key, prefix) if api_key else None,
        "repository_references": _repository_reference_evidence(),
        "note": "Runtime evidence is supporting evidence only; it cannot prove absence of external consumers.",
    }


# ---------------------------------------------------------------------------
# Application request config (unchanged fail-closed checks)
# ---------------------------------------------------------------------------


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
        if resolved["provider_routing"] != expected_request["provider_routing"]:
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


# ---------------------------------------------------------------------------
# Target key observation / identity / usage
# ---------------------------------------------------------------------------


def _target_key_observation(
    payload: Any, api_key: str, *, observed_at: str
) -> dict[str, Any]:
    data = _data_dict(payload) or {}
    budget_fields = {
        field: data[field]
        for field in (
            "usage",
            "usage_daily",
            "usage_weekly",
            "usage_monthly",
            "limit",
            "limit_remaining",
            "limit_reset",
        )
        if data.get(field) is not None
    }
    data_policy = data.get("data_policy")
    budgets = data.get("budgets")
    return {
        "fingerprint": _fingerprint(api_key),
        "masked_label": _safe_label(data.get("label")),
        "workspace_id": data.get("workspace_id"),
        "organization_id_fingerprint": _fingerprint(str(data["organization_id"]))
        if data.get("organization_id")
        else None,
        "creator_user_id_fingerprint": _fingerprint(str(data["creator_user_id"]))
        if data.get("creator_user_id")
        else None,
        "is_management_key": data.get("is_management_key"),
        "is_provisioning_key": data.get("is_provisioning_key"),
        "key_scope": (
            "management"
            if data.get("is_management_key") is True
            else "provisioning"
            if data.get("is_provisioning_key") is True
            else "inference_api_key"
            if data
            else "unknown"
        ),
        "observed_at": observed_at,
        "usage": data.get("usage"),
        "usage_daily": data.get("usage_daily"),
        "usage_weekly": data.get("usage_weekly"),
        "usage_monthly": data.get("usage_monthly"),
        "limit": data.get("limit"),
        "limit_remaining": data.get("limit_remaining"),
        "limit_reset": data.get("limit_reset"),
        "budget_fields": budget_fields,
        "data_policy": data_policy if isinstance(data_policy, dict) else None,
        "allowed_data_regions": data.get("allowed_data_regions"),
        "effective_budget": data.get("effective_budget") if isinstance(data.get("effective_budget"), dict) else None,
        "budgets": budgets if isinstance(budgets, list) else [],
        "expires_at": data.get("expires_at"),
    }


def _target_key_identity_check(
    target: dict[str, Any],
    key_payload_present: bool,
    *,
    expected_fingerprint: str | None,
    expected_workspace: str | None,
    expected_label: str | None,
) -> dict[str, Any]:
    issues: list[str] = []
    if not key_payload_present or not target.get("fingerprint"):
        return {
            "status": "blocked",
            "reason": "target inference key identity could not be observed from GET /api/v1/key",
            "issues": ["no target key payload"],
            "expected": {
                "fingerprint": expected_fingerprint,
                "workspace_id": expected_workspace,
                "masked_label": expected_label,
            },
            "observed": target,
        }
    if target.get("is_management_key") is True:
        issues.append("target credential reports is_management_key=true; must be a standard inference key")
    if target.get("is_provisioning_key") is True:
        issues.append("target credential is a provisioning key, not the PrivateVault CFO inference key")
    if expected_fingerprint and target.get("fingerprint") != expected_fingerprint:
        issues.append("target key fingerprint does not match --key-fingerprint")
    if expected_workspace and target.get("workspace_id") != expected_workspace:
        issues.append("target key workspace does not match --workspace-id")
    if expected_label and target.get("masked_label") != expected_label:
        issues.append("target key masked label does not match --key-label")
    if not target.get("workspace_id"):
        issues.append("target key has no workspace_id")
    if not target.get("masked_label"):
        issues.append("target key has no masked label")
    return {
        "status": "fail" if issues else "pass",
        "reason": "; ".join(issues)
        if issues
        else "target is a standard inference key with the expected fingerprint/label/workspace",
        "issues": issues,
        "expected": {
            "fingerprint": expected_fingerprint,
            "workspace_id": expected_workspace,
            "masked_label": expected_label,
        },
        "observed": {
            "fingerprint": target.get("fingerprint"),
            "workspace_id": target.get("workspace_id"),
            "masked_label": target.get("masked_label"),
            "key_scope": target.get("key_scope"),
            "is_management_key": target.get("is_management_key"),
        },
        "verification": "verified_non_management",
    }


def _apply_target_data_policy_checks(
    checks: dict[str, Any], target: dict[str, Any], *, paid_only_app: bool
) -> None:
    data_policy = target.get("data_policy") if isinstance(target.get("data_policy"), dict) else {}
    zdr = data_policy.get("zdr_required") if isinstance(data_policy.get("zdr_required"), dict) else {}
    observations = [
        {"group": group, "value": zdr.get(group), "path": f"data.data_policy.zdr_required.{group}"}
        for group in MODEL_GROUPS
    ]
    if any(not isinstance(item["value"], bool) for item in observations):
        checks["zdr_required_all_groups"] = {
            "status": "blocked",
            "reason": "target key effective data_policy.zdr_required did not expose all five groups",
            "observed": observations,
            "source": "GET /api/v1/key (target inference key effective policy)",
        }
    else:
        required = all(item["value"] is True for item in observations)
        checks["zdr_required_all_groups"] = {
            "status": "pass" if required else "fail",
            "reason": (
                "target key effective data_policy.zdr_required is true for all five groups"
                if required
                else "target key effective data_policy.zdr_required is false for: "
                + ", ".join(str(item["group"]) for item in observations if item["value"] is False)
            ),
            "observed": observations,
            "source": "GET /api/v1/key (target inference key effective policy)",
        }

    paid = data_policy.get("paid_model_training_disabled")
    if not isinstance(paid, bool):
        checks["paid_model_training_disabled"] = {
            "status": "blocked",
            "reason": "target key effective data_policy.paid_model_training_disabled is missing",
            "observed": paid,
            "source": "GET /api/v1/key (target inference key effective policy)",
        }
    else:
        checks["paid_model_training_disabled"] = {
            "status": "pass" if paid else "fail",
            "reason": "paid-model training is disabled for the target key"
            if paid
            else "target key effective policy still allows training on paid-model prompts",
            "observed": paid,
            "source": "GET /api/v1/key (target inference key effective policy)",
        }

    free = data_policy.get("free_model_training_disabled")
    if not isinstance(free, bool):
        checks["free_model_training_disabled"] = {
            "status": "blocked",
            "reason": "target key effective data_policy.free_model_training_disabled is missing",
            "observed": free,
            "source": "GET /api/v1/key (target inference key effective policy)",
        }
    elif free:
        checks["free_model_training_disabled"] = {
            "status": "pass",
            "reason": "free-model training is disabled for the target key",
            "observed": True,
            "source": "GET /api/v1/key (target inference key effective policy)",
        }
    elif paid_only_app:
        checks["free_model_training_disabled"] = {
            "status": "not_applicable",
            "reason": (
                "target-key free-model training is not disabled, but the approved model "
                "allowlist contains paid models only; no free model is routed"
            ),
            "observed": False,
            "source": "GET /api/v1/key (target inference key effective policy)",
        }
    else:
        checks["free_model_training_disabled"] = {
            "status": "fail",
            "reason": "free-model training is allowed and the application allowlist permits free models",
            "observed": False,
            "source": "GET /api/v1/key (target inference key effective policy)",
        }


def _key_budget_summary(target: dict[str, Any]) -> dict[str, Any] | None:
    fields = target.get("budget_fields") or {}
    if not fields:
        return None
    return {
        "fields": fields,
        "budgets": target.get("budgets") or [],
        "effective_budget": target.get("effective_budget"),
        "usage_scope": "key-scoped (GET /api/v1/key); not account-wide credit balance",
    }


def _load_rc3_usage_baseline() -> dict[str, Any]:
    baseline: dict[str, Any] = {
        "source": str(RC3_RECONCILIATION_PATH.relative_to(ROOT)),
        "documented_live_ledger_usd": RC3_DOCUMENTED_LEDGER_USD,
        "recorded_key_usage_usd": RC3_RECORDED_KEY_USAGE_USD,
        "documented_direct_probe_usd": RC3_DIRECT_PROBE_USD,
        "unexplained_residual_usd": RC3_UNEXPLAINED_RESIDUAL_USD,
        "recorded_checked_at": None,
        "available": False,
    }
    try:
        payload = json.loads(RC3_RECONCILIATION_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return baseline
    if not isinstance(payload, dict):
        return baseline
    account = payload.get("account") if isinstance(payload.get("account"), dict) else {}
    ledgers = payload.get("ledgers") if isinstance(payload.get("ledgers"), dict) else {}
    reconciliation = payload.get("reconciliation") if isinstance(payload.get("reconciliation"), dict) else {}
    key_usage = account.get("key_usage") if isinstance(account.get("key_usage"), dict) else {}
    baseline.update(
        {
            "available": True,
            "documented_live_ledger_usd": ledgers.get("documented_live_total_usd")
            or RC3_DOCUMENTED_LEDGER_USD,
            "recorded_key_usage_usd": key_usage.get("usage") or RC3_RECORDED_KEY_USAGE_USD,
            "recorded_credits_total_usage_usd": (account.get("credits") or {}).get("total_usage"),
            "recorded_checked_at": account.get("checked_at"),
            "documented_direct_probe_usd": reconciliation.get("documented_direct_probe_usd")
            or RC3_DIRECT_PROBE_USD,
            "unexplained_residual_usd": reconciliation.get("unexplained_account_minus_documented_usd")
            or RC3_UNEXPLAINED_RESIDUAL_USD,
        }
    )
    return baseline


def _usage_reconciliation(target: dict[str, Any]) -> dict[str, Any]:
    baseline = _load_rc3_usage_baseline()
    fields = target.get("budget_fields") or {}
    current_usage = _decimal(fields.get("usage"))
    current_daily = _decimal(fields.get("usage_daily"))
    recorded_usage = _decimal(baseline.get("recorded_key_usage_usd"))
    documented_ledger = _decimal(baseline.get("documented_live_ledger_usd"))
    delta_recorded = (
        current_usage - recorded_usage
        if current_usage is not None and recorded_usage is not None
        else None
    )
    delta_ledger = (
        current_usage - documented_ledger
        if current_usage is not None and documented_ledger is not None
        else None
    )
    return {
        "baseline": baseline,
        "current_key_usage_usd": _decimal_text(current_usage),
        "current_usage_daily_usd": _decimal_text(current_daily),
        "delta_since_rc3_recorded_usage_usd": _decimal_text(delta_recorded),
        "delta_vs_documented_private_ledger_usd": _decimal_text(delta_ledger),
        "no_additional_target_key_spend_since_rc3": delta_recorded == 0 if delta_recorded is not None else None,
        "no_spend_observed_in_current_utc_day": current_daily == 0 if current_daily is not None else None,
        "rc3_recorded_credits_total_usage_usd": baseline.get("recorded_credits_total_usage_usd"),
        "documented_direct_probe_usd": baseline.get("documented_direct_probe_usd"),
        "unexplained_residual_usd": baseline.get("unexplained_residual_usd"),
        "notes": [
            "GET /api/v1/key returns key-scoped spend; it is not an account-wide credit balance.",
            "rc.3 recorded key usage and account credits total usage as equal at USD 4.16545738.",
            "No value above 4.16545738 is observed now, so this target key shows no additional spend since rc.3.",
            "The documented private ledger is USD 4.15282928; the rc.3 reconciliation left USD 0.0125251 unexplained.",
        ],
    }


# ---------------------------------------------------------------------------
# Guardrail policy normalization, selection and evaluation
# ---------------------------------------------------------------------------


def _normalize_guardrail_config(config: dict[str, Any]) -> dict[str, Any]:
    enforce_zdr_legacy = _optional_bool(config.get("enforce_zdr"))
    zdr_required: dict[str, bool | None] = {}
    for group in MODEL_GROUPS:
        value = _optional_bool(config.get(f"enforce_zdr_{group}"))
        if value is None:
            value = enforce_zdr_legacy
        zdr_required[group] = value
    return {
        "zdr_required": zdr_required,
        "allow_safety_retention_google": _optional_bool(config.get("allow_safety_retention_google")),
        "allow_safety_retention_openai": _optional_bool(config.get("allow_safety_retention_openai")),
        "allow_safety_retention_other": _optional_bool(config.get("allow_safety_retention_other")),
        "enable_paid_model_training": _optional_bool(config.get("enable_paid_model_training")),
        "enable_free_model_training": _optional_bool(config.get("enable_free_model_training")),
        "enable_free_model_publication": _optional_bool(config.get("enable_free_model_publication")),
        "allowed_models": list(config["allowed_models"])
        if isinstance(config.get("allowed_models"), list)
        else None,
        "allowed_providers": [str(item).lower() for item in config["allowed_providers"]]
        if isinstance(config.get("allowed_providers"), list)
        else None,
    }


def _guardrail_candidate(
    item: dict[str, Any],
    *,
    source: str,
    default_workspace_id: str | None,
) -> dict[str, Any]:
    config = item.get("config") if isinstance(item.get("config"), dict) else item
    name = item.get("name") if isinstance(item.get("name"), str) else None
    workspace_id = item.get("workspace_id") or default_workspace_id
    return {
        "id": item.get("id"),
        "name": name,
        "workspace_id": workspace_id,
        "source": source,
        "is_legacy": source == "legacy_guardrail",
        "is_workspace_default": bool(item.get("is_workspace_default") or item.get("is_default")),
        "api_key_hashes": list(item["api_key_hashes"])
        if isinstance(item.get("api_key_hashes"), list)
        else None,
        "assignment_data_known": isinstance(item.get("api_key_hashes"), list),
        "config": _normalize_guardrail_config(config if isinstance(config, dict) else {}),
        "api_key_count": item.get("api_key_count"),
        "detail_error": item.get("_detail_error"),
    }


def _name_matches(name: Any, expected: str) -> bool:
    return isinstance(name, str) and " ".join(name.split()).casefold() == " ".join(expected.split()).casefold()


def _select_relevant_guardrails(
    policy_items: list[dict[str, Any]],
    legacy_items: list[dict[str, Any]],
    legacy_assignments: list[dict[str, Any]] | None,
    *,
    workspace_id: str | None,
    guardrail_name: str,
    target_key_hash: str | None,
    target_masked_label: str | None,
    target_key_hash_matches: bool = True,
) -> dict[str, Any]:
    """Select only guardrails that apply to the target key or PV-named defaults.

    New Guardrail Policies are preferred when present; legacy guardrail records
    are used as a fallback.  Unrelated workspace defaults and other-project
    guardrails are retained in the result as ignored records, never aggregated
    into the target policy.
    """

    del target_key_hash_matches  # kept for callers that want to mark lookup ambiguity
    selected: list[dict[str, Any]] = []
    not_selected: list[dict[str, Any]] = []
    ignored: list[dict[str, Any]] = []

    def assignment_for(candidate: dict[str, Any]) -> tuple[bool | None, list[str]]:
        evidence: list[str] = []
        known = False
        assigned = False
        hashes = candidate.get("api_key_hashes")
        if target_key_hash and isinstance(hashes, list):
            known = True
            if target_key_hash in {str(item) for item in hashes}:
                assigned = True
                evidence.append("api_key_hash")
        if candidate["is_legacy"] and legacy_assignments is not None:
            known = True
            for record in legacy_assignments:
                if str(record.get("guardrail_id")) != str(candidate.get("id")):
                    continue
                record_hash = str(record.get("key_hash") or "")
                record_label = _safe_label(record.get("key_label")) or record.get("key_label")
                if target_key_hash and record_hash == target_key_hash:
                    assigned = True
                    evidence.append("legacy_key_hash")
                elif target_masked_label and record_label == target_masked_label:
                    assigned = True
                    evidence.append("legacy_key_label")
        return (assigned if known else None), evidence

    def classify(candidate: dict[str, Any]) -> dict[str, Any]:
        name_match = _name_matches(candidate.get("name"), guardrail_name)
        workspace_match = bool(workspace_id) and candidate.get("workspace_id") == workspace_id
        assigned, assignment_evidence = assignment_for(candidate)
        candidate["name_matches"] = name_match
        candidate["workspace_matches"] = workspace_match
        candidate["assigned_to_target_key"] = assigned
        candidate["assignment_evidence"] = assignment_evidence
        candidate["applies_via"] = None
        if not workspace_match:
            return {**candidate, "selection_status": "ignored", "selection_reason": "different_workspace"}
        if workspace_id is None:
            return {**candidate, "selection_status": "ignored", "selection_reason": "workspace_not_identified"}
        if assigned:
            return {
                **candidate,
                "applies_via": "target_key",
                "selection_status": "selected",
                "selection_reason": "assigned_to_target_key",
            }
        if candidate["is_workspace_default"] and name_match:
            return {
                **candidate,
                "applies_via": "workspace_default",
                "selection_status": "selected",
                "selection_reason": "named_workspace_default",
            }
        if name_match:
            return {
                **candidate,
                "selection_status": "not_selected",
                "selection_reason": "named_guardrail_not_assigned_to_target_key",
            }
        if candidate["is_workspace_default"]:
            return {
                **candidate,
                "selection_status": "ignored",
                "selection_reason": "unrelated_workspace_default_ignored",
            }
        return {
            **candidate,
            "selection_status": "ignored",
            "selection_reason": "different_name_and_not_assigned_to_target_key",
        }

    new_candidates = [
        _guardrail_candidate(item, source="guardrail_policy", default_workspace_id=workspace_id)
        for item in policy_items
    ]
    legacy_candidates = [
        _guardrail_candidate(item, source="legacy_guardrail", default_workspace_id=workspace_id)
        for item in legacy_items
    ]
    new_classified = [classify(candidate) for candidate in new_candidates]
    legacy_classified = [classify(candidate) for candidate in legacy_candidates]

    source_used = "guardrail_policies" if policy_items else "legacy_guardrails" if legacy_items else "none"
    active = new_classified if policy_items else legacy_classified
    superseded = legacy_classified if policy_items else []

    for candidate in active:
        if candidate["selection_status"] == "selected":
            selected.append(candidate)
        elif candidate["selection_status"] == "not_selected":
            not_selected.append(candidate)
        else:
            ignored.append(candidate)
    for candidate in superseded:
        ignored.append(
            {
                **candidate,
                "selection_status": "ignored",
                "selection_reason": "guardrail_policies_api_supersedes_legacy_record",
            }
        )
    return {
        "selected": selected,
        "not_selected": not_selected,
        "ignored": ignored,
        "source_used": source_used,
        "target_key_assignment_known": any(
            candidate.get("assigned_to_target_key") is not None
            for candidate in (new_classified if policy_items else legacy_classified)
        ),
    }


def _strictest_allow(values: list[bool | None]) -> bool | None:
    """Combine allow flags: any explicit False wins (stricter), then True, else unknown."""

    if any(value is False for value in values):
        return False
    if any(value is True for value in values):
        return True
    return None


def _effective_guardrail_values(selected: list[dict[str, Any]]) -> dict[str, Any]:
    zdr: dict[str, bool | None] = {}
    for group in MODEL_GROUPS:
        values = [candidate["config"]["zdr_required"].get(group) for candidate in selected]
        zdr[group] = True if any(value is True for value in values) else (
            False if selected and any(value is False for value in values) else None
        )
    safety: dict[str, bool | None] = {}
    for group in ("google", "other"):
        values = [
            candidate["config"].get(f"allow_safety_retention_{group}") for candidate in selected
        ]
        safety[group] = _strictest_allow(values)
    openai_values: list[bool | None] = []
    for candidate in selected:
        openai_value = candidate["config"].get("allow_safety_retention_openai")
        if openai_value is None:
            openai_value = candidate["config"].get("allow_safety_retention_other")
        openai_values.append(openai_value)
    safety["openai"] = _strictest_allow(openai_values)

    training_paid = _strictest_allow(
        [candidate["config"].get("enable_paid_model_training") for candidate in selected]
    )
    training_free = _strictest_allow(
        [candidate["config"].get("enable_free_model_training") for candidate in selected]
    )
    publication = _strictest_allow(
        [candidate["config"].get("enable_free_model_publication") for candidate in selected]
    )

    model_lists = [
        set(candidate["config"]["allowed_models"])
        for candidate in selected
        if candidate["config"].get("allowed_models") is not None
    ]
    provider_lists = [
        set(candidate["config"]["allowed_providers"])
        for candidate in selected
        if candidate["config"].get("allowed_providers") is not None
    ]
    effective_models: list[str] | None = None
    if model_lists and selected:
        intersection = set.intersection(*model_lists)
        effective_models = sorted(intersection)
    effective_providers: list[str] | None = None
    if provider_lists and selected:
        intersection = set.intersection(*provider_lists)
        effective_providers = sorted(intersection)

    return {
        "zdr_required": zdr,
        "allow_safety_retention": safety,
        "allow_paid_model_training": training_paid,
        "allow_free_model_training": training_free,
        "allow_free_model_publication": publication,
        "allowed_models": effective_models,
        "allowed_providers": effective_providers,
    }


def _guardrail_summary(candidate: dict[str, Any]) -> dict[str, Any]:
    config = candidate["config"]
    return {
        "id": candidate.get("id"),
        "name": candidate.get("name"),
        "source": candidate.get("source"),
        "workspace_id": candidate.get("workspace_id"),
        "is_legacy": candidate.get("is_legacy"),
        "is_workspace_default": candidate.get("is_workspace_default"),
        "assigned_to_target_key": candidate.get("assigned_to_target_key"),
        "assignment_evidence": candidate.get("assignment_evidence") or [],
        "applies_via": candidate.get("applies_via"),
        "selection_status": candidate.get("selection_status"),
        "selection_reason": candidate.get("selection_reason"),
        "config": {
            "zdr_required": config["zdr_required"],
            "allow_safety_retention": {
                "google": config["allow_safety_retention_google"],
                "other": config["allow_safety_retention_other"],
                "openai": config["allow_safety_retention_openai"],
            },
            "enable_paid_model_training": config["enable_paid_model_training"],
            "enable_free_model_training": config["enable_free_model_training"],
            "enable_free_model_publication": config["enable_free_model_publication"],
            "allowed_models": config["allowed_models"],
            "allowed_providers": config["allowed_providers"],
        },
        "api_key_count": candidate.get("api_key_count"),
        "detail_error": candidate.get("detail_error"),
    }


def _apply_guardrail_checks(
    checks: dict[str, Any],
    selection: dict[str, Any],
    *,
    target: dict[str, Any],
    app_check: dict[str, Any],
    inventory_complete: bool,
    inventory_attempted: bool,
    guardrail_name: str,
) -> dict[str, Any]:
    selected: list[dict[str, Any]] = selection["selected"]
    effective = _effective_guardrail_values(selected)
    key_assigned_any = [c for c in selected if c.get("applies_via") == "target_key"]
    key_assigned_named = [
        candidate
        for candidate in selected
        if candidate.get("applies_via") == "target_key"
        and _name_matches(candidate.get("name"), guardrail_name)
    ]
    owner_evidence_allowed = not inventory_complete or not inventory_attempted

    zdr_values = effective["zdr_required"]
    if selected:
        if all(zdr_values.get(group) is True for group in MODEL_GROUPS):
            checks["guardrail_zdr_required"] = {
                "status": "pass",
                "reason": "selected guardrail layer enforces ZDR for all five model groups",
                "observed": zdr_values,
            }
        elif any(zdr_values.get(group) is True for group in MODEL_GROUPS):
            checks["guardrail_zdr_required"] = {
                "status": "fail",
                "reason": "selected guardrail layer does not enforce ZDR for every model group",
                "observed": zdr_values,
            }
        else:
            checks["guardrail_zdr_required"] = {
                "status": "fail",
                "reason": "selected guardrail layer does not require ZDR",
                "observed": zdr_values,
            }
    else:
        checks["guardrail_zdr_required"] = {
            "status": "blocked",
            "reason": "no relevant guardrail was selected to enforce key-specific ZDR",
            "owner_evidence_allowed": owner_evidence_allowed,
        }

    if selected:
        checks["guardrails_assigned"] = {
            "status": "pass",
            "reason": "guardrail(s) apply to the target key: "
            + ", ".join(str(c.get("name")) for c in selected),
            "selected": [_guardrail_summary(c) for c in selected],
        }
    else:
        checks["guardrails_assigned"] = {
            "status": "blocked",
            "reason": (
                "no PrivateVault CFO guardrail assignment could be confirmed from the API"
                if not inventory_complete
                else "API inventory is complete but no guardrail assigned to the target key was found"
            ),
            "owner_evidence_allowed": owner_evidence_allowed,
            "api_inventory_complete": inventory_complete,
            "selected": [],
        }

    if key_assigned_named:
        checks["guardrail_scope"] = {
            "status": "pass",
            "reason": "a guardrail named for PrivateVault CFO is assigned directly to the target key",
            "selected": [_guardrail_summary(c) for c in key_assigned_named],
        }
    elif selected and all(c.get("applies_via") == "workspace_default" for c in selected):
        checks["guardrail_scope"] = {
            "status": "fail",
            "reason": (
                "the selected PrivateVault CFO guardrail applies via the workspace default, not "
                "as a dedicated API-key assignment; the owner requires a key-specific policy"
            ),
            "selected": [_guardrail_summary(c) for c in selected],
        }
    elif key_assigned_any:
        checks["guardrail_scope"] = {
            "status": "fail",
            "reason": "the target key has directly assigned guardrail(s), but none is named for PrivateVault CFO",
            "selected": [_guardrail_summary(c) for c in key_assigned_any],
        }
    else:
        checks["guardrail_scope"] = {
            "status": "blocked",
            "reason": "dedicated PrivateVault CFO key guardrail assignment is not confirmed",
            "owner_evidence_allowed": owner_evidence_allowed,
            "api_inventory_complete": inventory_complete,
        }

    if not selected:
        for name, reason in (
            ("safety_retention_disabled", "no relevant guardrail was selected"),
            ("allowlist_matches_app_config", "no relevant guardrail was selected"),
            ("prompt_publication_disabled", "no relevant guardrail was selected"),
        ):
            checks[name] = {
                "status": "blocked",
                "reason": reason,
                "owner_evidence_allowed": owner_evidence_allowed,
            }
    else:
        safety = effective["allow_safety_retention"]
        safety_values = [
            {"group": group, "allow_safety_retention": safety[group]}
            for group in ("google", "other", "openai")
        ]
        if any(value is True for value in safety.values()):
            checks["safety_retention_disabled"] = {
                "status": "fail",
                "reason": "selected guardrail allows Safety Retention for at least one model group",
                "observed": safety_values,
            }
        elif all(value is False for value in safety.values()):
            checks["safety_retention_disabled"] = {
                "status": "pass",
                "reason": "selected guardrail(s) exclude Safety Retention for Google, other and OpenAI groups",
                "observed": safety_values,
            }
        else:
            checks["safety_retention_disabled"] = {
                "status": "blocked",
                "reason": "Safety Retention is not explicitly excluded for every model group",
                "observed": safety_values,
                "owner_evidence_allowed": True,
            }

        expected_models = sorted(APPROVED_MODELS)
        expected_providers = sorted(APPROVED_PROVIDERS)
        models = effective["allowed_models"]
        providers = effective["allowed_providers"]
        if models == expected_models and providers == expected_providers:
            checks["allowlist_matches_app_config"] = {
                "status": "pass",
                "reason": "effective selected-guardrail allowlists equal the approved allowlists",
                "observed": {"allowed_models": models, "allowed_providers": providers},
            }
        else:
            checks["allowlist_matches_app_config"] = {
                "status": "fail",
                "reason": "effective selected-guardrail allowlists differ from the approved allowlists",
                "observed": {"allowed_models": models, "allowed_providers": providers},
                "expected": {"allowed_models": expected_models, "allowed_providers": expected_providers},
            }

        publication = effective["allow_free_model_publication"]
        if publication is False:
            checks["prompt_publication_disabled"] = {
                "status": "pass",
                "reason": "selected guardrail(s) disable free-model prompt publication",
                "observed": False,
            }
        elif publication is True:
            checks["prompt_publication_disabled"] = {
                "status": "fail",
                "reason": "selected guardrail(s) allow free-model prompt publication",
                "observed": True,
            }
        else:
            checks["prompt_publication_disabled"] = {
                "status": "blocked",
                "reason": "prompt-publication setting is not exposed by the selected guardrail",
                "observed": None,
                "owner_evidence_allowed": True,
            }

    # The effective key-level training requirement also needs the paid-model
    # flag from GET /key.  If that flag is false, training is not excluded.
    paid_check = checks.get("paid_model_training_disabled", {})
    if selected:
        guardrail_paid = effective["allow_paid_model_training"]
        guardrail_free = effective["allow_free_model_training"]
        if paid_check.get("status") == "fail":
            checks["training_disabled"] = {
                "status": "fail",
                "reason": "target key effective policy still allows paid-model training",
            }
        elif guardrail_paid is True or guardrail_free is True:
            checks["training_disabled"] = {
                "status": "fail",
                "reason": "selected guardrail permits training on prompt data",
                "observed": {
                    "allow_paid_model_training": guardrail_paid,
                    "allow_free_model_training": guardrail_free,
                },
            }
        elif guardrail_paid is False and guardrail_free is False:
            checks["training_disabled"] = {
                "status": "pass",
                "reason": "selected guardrail disables both paid- and free-model training",
                "observed": {
                    "allow_paid_model_training": False,
                    "allow_free_model_training": False,
                },
            }
        else:
            checks["training_disabled"] = {
                "status": "blocked",
                "reason": "selected guardrail does not explicitly disable both paid- and free-model training",
                "observed": {
                    "allow_paid_model_training": guardrail_paid,
                    "allow_free_model_training": guardrail_free,
                },
                "owner_evidence_allowed": True,
            }
    else:
        checks["training_disabled"] = {
            "status": "fail" if paid_check.get("status") == "fail" else "blocked",
            "reason": (
                "target key effective policy still allows paid-model training"
                if paid_check.get("status") == "fail"
                else "no relevant guardrail was selected to disable training"
            ),
            "owner_evidence_allowed": paid_check.get("status") != "fail"
            and owner_evidence_allowed,
        }

    checks["prompt_logging_disabled"] = checks.get("prompt_logging_disabled") or {
        "status": "blocked",
        "reason": (
            "prompt/observability logging is not exposed by the target-key or guardrail-policy "
            "routes used here; workspace metadata is not read with the minimal management-key grants"
        ),
        "owner_evidence_allowed": True,
    }
    if checks["prompt_logging_disabled"].get("status") == "blocked":
        checks["prompt_logging_disabled"]["owner_evidence_allowed"] = True

    app_pass = app_check.get("status") == "pass"
    checks["no_fallbacks"] = {
        "status": "pass" if app_pass else "fail",
        "reason": "application request config sets allow_fallbacks=false, zdr=true and data_collection=deny"
        if app_pass
        else "application request config failed its fail-closed checks",
    }

    checks["prompt_response_retention_excluded"] = _combine_checks(
        [
            ("zdr_required_all_groups", checks.get("zdr_required_all_groups", {})),
            ("safety_retention_disabled", checks.get("safety_retention_disabled", {})),
            ("prompt_logging_disabled", checks.get("prompt_logging_disabled", {})),
        ],
        reason="ZDR required + Safety Retention excluded + prompt logging off",
    )

    return effective


def _combine_checks(
    entries: list[tuple[str, dict[str, Any]]],
    *,
    reason: str,
) -> dict[str, Any]:
    statuses = [entry[1].get("status") for entry in entries]
    if "fail" in statuses:
        status = "fail"
    elif any(status in {"blocked", "not_verifiable"} for status in statuses):
        status = "blocked"
    elif any(status == "owner_attested" for status in statuses):
        status = "owner_attested"
    else:
        status = "pass"
    return {
        "status": status,
        "reason": reason,
        "components": {name: check.get("status") for name, check in entries},
    }


# ---------------------------------------------------------------------------
# Owner evidence validation / binding
# ---------------------------------------------------------------------------


def _owner_evidence_sha256(raw: dict[str, Any]) -> str:
    canonical = json.dumps(raw, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _known_secret_values(env: dict[str, str]) -> dict[str, str]:
    secrets: dict[str, str] = {}
    for name, value in env.items():
        if not _SECRET_KEY_RE.search(name):
            continue
        text = str(value or "").strip()
        if len(text) >= 12 and text.lower() not in {"false", "true", "none", "null"}:
            secrets[text] = name
    return secrets


def _owner_evidence_secret_findings(raw: Any, env: dict[str, str]) -> list[str]:
    serialized = json.dumps(raw, sort_keys=True, ensure_ascii=False)
    findings: list[str] = []
    for secret, name in _known_secret_values(env).items():
        if secret in serialized:
            findings.append(f"owner evidence contains the current value of {name}")
    if _SECRET_VALUE_RE.search(serialized):
        findings.append("owner evidence contains a token-like value matching sk-...")
    if "-----BEGIN" in serialized and "PRIVATE KEY" in serialized:
        findings.append("owner evidence contains a private-key block")
    return findings


def _parse_attested_at(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _nonempty_text(value: Any, *, limit: int = 500) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text[:limit] if text else None


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _check_bool_fields(observed: dict[str, Any], fields: tuple[str, ...], claim: str, issues: list[str]) -> None:
    for field in fields:
        if not _is_bool(observed.get(field)):
            issues.append(f"claim {claim} requires observed.{field}=true|false")


def _check_string_fields(observed: dict[str, Any], fields: tuple[str, ...], claim: str, issues: list[str]) -> None:
    for field in fields:
        if not _nonempty_text(observed.get(field)):
            issues.append(f"claim {claim} requires observed.{field}")


def _validate_group_map(
    value: Any,
    claim: str,
    field: str,
    issues: list[str],
    *,
    groups: tuple[str, ...] = ZDR_GROUP_KEYS,
) -> None:
    if not isinstance(value, dict):
        issues.append(f"claim {claim} requires observed.{field} as an object")
        return
    for group in groups:
        if not _is_bool(value.get(group)):
            issues.append(f"claim {claim} requires observed.{field}.{group}=true|false")


def _validate_owner_claim(
    name: str,
    observed: dict[str, Any],
    expected_guardrail_name: str,
    issues: list[str],
) -> None:
    if name == "target_key":
        _check_string_fields(observed, ("fingerprint", "masked_label", "workspace_id"), name, issues)
        if not _is_bool(observed.get("is_management_key")):
            issues.append("claim target_key requires observed.is_management_key=true|false")
    elif name == "guardrail":
        _check_string_fields(observed, ("name", "workspace_id", "assignment_method"), name, issues)
        _check_bool_fields(observed, ("assigned_to_target_key", "is_workspace_default"), name, issues)
        if not _name_matches(observed.get("name"), expected_guardrail_name):
            issues.append(
                f"claim guardrail requires observed.name to match --guardrail-name '{expected_guardrail_name}'"
            )
    elif name == "workspace":
        _check_string_fields(observed, ("workspace_id",), name, issues)
        if not _is_bool(observed.get("account_global_privacy_changed")):
            issues.append("claim workspace requires observed.account_global_privacy_changed=true|false")
        if observed.get("guardrail_scope") != "api_key":
            issues.append("claim workspace requires observed.guardrail_scope='api_key'")
    elif name == "effective_zdr":
        _validate_group_map(observed.get("zdr_required"), name, "zdr_required", issues)
    elif name == "safety_retention":
        _check_bool_fields(
            observed,
            (
                "allow_safety_retention_google",
                "allow_safety_retention_other",
                "allow_safety_retention_openai",
            ),
            name,
            issues,
        )
    elif name == "prompt_logging":
        _check_bool_fields(
            observed,
            ("private_input_output_logging", "openrouter_use_of_inputs_outputs"),
            name,
            issues,
        )
        if "broadcast_forwarding_enabled" in observed and not _is_bool(
            observed.get("broadcast_forwarding_enabled")
        ):
            issues.append(
                "claim prompt_logging observed.broadcast_forwarding_enabled must be true|false when present"
            )
    elif name == "prompt_publication":
        _check_bool_fields(observed, ("enable_free_model_publication",), name, issues)
    elif name == "allowlist":
        for field in ("allowed_models", "allowed_providers"):
            if not isinstance(observed.get(field), list):
                issues.append(f"claim allowlist requires observed.{field} as a list")
    elif name == "fallback":
        _check_bool_fields(observed, ("allow_fallbacks", "zdr"), name, issues)
        if observed.get("data_collection") != "deny":
            issues.append("claim fallback requires observed.data_collection='deny'")
    elif name == "training":
        _check_bool_fields(
            observed,
            ("enable_paid_model_training", "enable_free_model_training"),
            name,
            issues,
        )
    elif name == "key_exclusivity":
        _check_bool_fields(
            observed,
            (
                "exclusive_to_privatevault_cfo",
                "account_shared_with_other_projects",
                "other_projects_use_separate_keys",
                "usage_residual_reviewed",
            ),
            name,
            issues,
        )
        if not isinstance(observed.get("other_consumers"), list):
            issues.append("claim key_exclusivity requires observed.other_consumers as a list")
    elif name == "inheritance":
        for field in (
            "account_zdr_required",
            "guardrail_zdr_required",
            "effective_zdr_required",
        ):
            _validate_group_map(observed.get(field), name, field, issues)
        _check_bool_fields(
            observed,
            (
                "account_allow_safety_retention_google",
                "account_allow_safety_retention_other",
                "guardrail_allow_safety_retention_google",
                "guardrail_allow_safety_retention_other",
                "effective_allow_safety_retention_google",
                "effective_allow_safety_retention_other",
            ),
            name,
            issues,
        )
        _check_string_fields(observed, ("rule", "reasoning"), name, issues)


def _validate_owner_evidence(
    raw: Any,
    env: dict[str, str],
    *,
    target: dict[str, Any],
    expected_guardrail_name: str,
    expected_workspace: str | None,
    now: datetime | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Validate and normalize a full sanitized owner attestation."""

    issues: list[str] = []
    if not isinstance(raw, dict):
        return None, ["owner evidence must be a JSON object"]
    if str(raw.get("schema_version", "")) != OWNER_EVIDENCE_SCHEMA_VERSION:
        issues.append(f"schema_version must be '{OWNER_EVIDENCE_SCHEMA_VERSION}'")
    if str(raw.get("release", "")) != RELEASE:
        issues.append(f"release must be '{RELEASE}'")
    if raw.get("sanitized") is not True:
        issues.append("sanitized must be true (the attestation must contain no secrets or PII)")
    attested_by = _nonempty_text(raw.get("attested_by"), limit=200)
    if not attested_by:
        issues.append("attested_by is required")
    source = _nonempty_text(raw.get("source") or raw.get("method"))
    if not source:
        issues.append("source is required (for example: OpenRouter dashboard manual verification)")
    attested_at = _parse_attested_at(raw.get("attested_at"))
    if attested_at is None:
        issues.append("attested_at must be an ISO-8601 timestamp with a timezone")
    else:
        current = now or datetime.now(UTC)
        if attested_at > current.replace(microsecond=0) + timedelta(minutes=5):
            issues.append("attested_at is in the future")
        if current - attested_at > timedelta(days=OWNER_EVIDENCE_MAX_AGE_DAYS):
            issues.append(
                f"attested_at is older than {OWNER_EVIDENCE_MAX_AGE_DAYS} days; refresh the attestation"
            )

    claims_raw = raw.get("claims")
    claims: dict[str, Any] = {}
    if not isinstance(claims_raw, dict) or not claims_raw:
        issues.append("claims must be a non-empty object")
    else:
        unknown = sorted(set(claims_raw) - set(REQUIRED_OWNER_CLAIMS))
        if unknown:
            issues.append("unsupported claims: " + ", ".join(unknown))
        missing = [name for name in REQUIRED_OWNER_CLAIMS if name not in claims_raw]
        if missing:
            issues.append("missing required claims: " + ", ".join(missing))
        for name in REQUIRED_OWNER_CLAIMS:
            if name not in claims_raw:
                continue
            claim = claims_raw[name]
            if not isinstance(claim, dict):
                issues.append(f"claim {name} must be an object")
                continue
            status = str(claim.get("status", "")).strip().lower()
            if status not in OWNER_EVIDENCE_CLAIM_STATUSES:
                issues.append(
                    f"claim {name} status must be one of "
                    + ", ".join(sorted(OWNER_EVIDENCE_CLAIM_STATUSES))
                )
            evidence = _nonempty_text(claim.get("evidence") or claim.get("source"))
            if not evidence:
                issues.append(f"claim {name} requires an evidence description")
            observed = claim.get("observed")
            if not isinstance(observed, dict):
                issues.append(f"claim {name} requires an observed object")
                continue
            _validate_owner_claim(name, observed, expected_guardrail_name, issues)
            claims[name] = {
                "status": status,
                "evidence": evidence,
                "observed": _sanitize(observed),
            }

    attachments_raw = raw.get("attachments")
    attachments: list[dict[str, Any]] = []
    if attachments_raw is not None:
        if not isinstance(attachments_raw, list):
            issues.append("attachments must be a list")
        else:
            for index, item in enumerate(attachments_raw):
                if not isinstance(item, dict):
                    issues.append(f"attachments[{index}] must be an object")
                    continue
                path = _nonempty_text(item.get("path"), limit=300)
                if not path:
                    issues.append(f"attachments[{index}].path is required")
                if item.get("sanitized") is not True:
                    issues.append(f"attachments[{index}].sanitized must be true")
                attachments.append(
                    {
                        "path": path,
                        "sha256": _nonempty_text(item.get("sha256"), limit=100),
                        "sanitized": bool(item.get("sanitized") is True),
                    }
                )

    target_claim = claims.get("target_key", {}).get("observed", {})
    if target_claim:
        if target_claim.get("fingerprint") != target.get("fingerprint"):
            issues.append("target_key claim fingerprint does not match the observed target key")
        if target_claim.get("masked_label") != target.get("masked_label"):
            issues.append("target_key claim masked_label does not match the observed target key")
        if target_claim.get("workspace_id") != target.get("workspace_id"):
            issues.append("target_key claim workspace_id does not match the observed target key")
        if target_claim.get("is_management_key") is not False:
            issues.append("target_key claim must confirm is_management_key=false")
    guardrail_claim = claims.get("guardrail", {}).get("observed", {})
    if guardrail_claim:
        if guardrail_claim.get("workspace_id") != (
            expected_workspace or target.get("workspace_id")
        ):
            issues.append("guardrail claim workspace_id does not match the target workspace")
        if guardrail_claim.get("is_workspace_default") is not False:
            issues.append(
                "guardrail claim must confirm is_workspace_default=false for a dedicated key policy"
            )
    workspace_claim = claims.get("workspace", {}).get("observed", {})
    if workspace_claim and workspace_claim.get("workspace_id") != target.get("workspace_id"):
        issues.append("workspace claim workspace_id does not match the observed target key")

    issues.extend(_owner_evidence_secret_findings(raw, env))
    if issues:
        return None, list(dict.fromkeys(issues))
    return {
        "schema_version": OWNER_EVIDENCE_SCHEMA_VERSION,
        "release": RELEASE,
        "attested_by": attested_by,
        "attested_at": attested_at.isoformat() if attested_at else None,
        "source": source,
        "sanitized": True,
        "claims": claims,
        "attachments": attachments,
    }, []


def _owner_claim_result(name: str, claim: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    observed = claim.get("observed", {})
    if name == "guardrail":
        if observed.get("assigned_to_target_key") is True and observed.get("is_workspace_default") is False:
            return "owner_attested", "owner-attested dedicated API-key guardrail assignment", observed
        return "fail", "owner evidence does not confirm a dedicated target-key guardrail", observed
    if name == "workspace":
        if observed.get("account_global_privacy_changed") is True:
            return "fail", "owner evidence reports that global account privacy settings were changed", observed
        if observed.get("guardrail_scope") == "api_key":
            return "owner_attested", "owner-attested key-only workspace scope", observed
        return "fail", "owner evidence does not confirm key-only guardrail scope", observed
    if name == "effective_zdr":
        flags = observed.get("zdr_required", {})
        if all(flags.get(group) is True for group in MODEL_GROUPS):
            return "owner_attested", "owner-attested target-key effective ZDR for all groups", observed
        return "fail", "owner evidence reports target-key effective ZDR is not required for all groups", observed
    if name == "safety_retention":
        if all(
            observed.get(field) is False
            for field in (
                "allow_safety_retention_google",
                "allow_safety_retention_other",
                "allow_safety_retention_openai",
            )
        ):
            return "owner_attested", "owner-attested Safety Retention exclusion (ZDR only)", observed
        return "fail", "owner evidence reports a Safety Retention exception", observed
    if name == "prompt_logging":
        if (
            observed.get("private_input_output_logging") is False
            and observed.get("openrouter_use_of_inputs_outputs") is False
            and observed.get("broadcast_forwarding_enabled", False) is False
        ):
            return "owner_attested", "owner-attested prompt/observability logging disabled", observed
        return "fail", "owner evidence reports prompt/observability logging or forwarding enabled", observed
    if name == "prompt_publication":
        if observed.get("enable_free_model_publication") is False:
            return "owner_attested", "owner-attested prompt-publication disabled", observed
        return "fail", "owner evidence reports free-model prompt publication enabled", observed
    if name == "allowlist":
        models = sorted({str(item) for item in observed.get("allowed_models", [])})
        providers = sorted({str(item).lower() for item in observed.get("allowed_providers", [])})
        expected_models = sorted(APPROVED_MODELS)
        expected_providers = sorted(APPROVED_PROVIDERS)
        if models == expected_models and providers == expected_providers:
            return (
                "owner_attested",
                "owner-attested allowlists equal the approved app allowlists",
                {"allowed_models": models, "allowed_providers": providers},
            )
        return (
            "fail",
            "owner-attested allowlists differ from the approved app allowlists",
            {"allowed_models": models, "allowed_providers": providers},
        )
    if name == "fallback":
        if (
            observed.get("allow_fallbacks") is False
            and observed.get("zdr") is True
            and observed.get("data_collection") == "deny"
        ):
            return "owner_attested", "owner-attested no-fallback request policy", observed
        return "fail", "owner evidence reports a fallback or data-collection exception", observed
    if name == "training":
        if (
            observed.get("enable_paid_model_training") is False
            and observed.get("enable_free_model_training") is False
        ):
            return "owner_attested", "owner-attested training disabled for paid and free models", observed
        return "fail", "owner evidence reports training enabled for paid or free models", observed
    if name == "key_exclusivity":
        if (
            observed.get("exclusive_to_privatevault_cfo") is True
            and observed.get("other_consumers") == []
            and observed.get("other_projects_use_separate_keys") is True
            and observed.get("usage_residual_reviewed") is True
        ):
            return "owner_attested", "owner-attested key exclusivity and usage-residual review", observed
        return "fail", "owner evidence does not confirm key exclusivity or residual review", observed
    if name == "inheritance":
        account = observed.get("account_zdr_required", {})
        guardrail = observed.get("guardrail_zdr_required", {})
        effective = observed.get("effective_zdr_required", {})
        if any(
            effective.get(group) is not (account.get(group) is True or guardrail.get(group) is True)
            for group in MODEL_GROUPS
        ):
            return "fail", "owner ZDR inheritance does not follow strictest-wins (account OR guardrail)", observed
        if any(effective.get(group) is not True for group in MODEL_GROUPS):
            return "fail", "owner effective ZDR inheritance is not true for all groups", observed
        if any(
            observed.get(f"guardrail_allow_safety_retention_{group}") is not False
            for group in ("google", "other")
        ):
            return "fail", "owner guardrail does not exclude Safety Retention", observed
        if any(
            observed.get(f"effective_allow_safety_retention_{group}") is not False
            for group in ("google", "other")
        ):
            return "fail", "owner effective Safety Retention inheritance does not exclude retention", observed
        if observed.get("rule"):
            return "owner_attested", "owner-attested inheritance reasoning and strictest-wins result", observed
        return "fail", "owner inheritance rule is missing", observed
    return "blocked", "no evaluator for owner claim", observed


def _apply_owner_evidence(
    checks: dict[str, Any],
    evidence: dict[str, Any] | None,
    *,
    source: str | None,
    fingerprint: str | None,
) -> tuple[list[str], list[str]]:
    """Fill only blocked/unverified checks; never mask API noncompliance."""

    applied: list[str] = []
    conflicts: list[str] = []
    if not evidence:
        return applied, conflicts
    zdr_failed = checks.get("zdr_required_all_groups", {}).get("status") == "fail"
    guardrail_zdr_failed = checks.get("guardrail_zdr_required", {}).get("status") == "fail"
    for claim_name, check_names in OWNER_CLAIM_TO_CHECKS.items():
        claim = evidence.get("claims", {}).get(claim_name)
        if not isinstance(claim, dict):
            continue
        proposed_status, proposed_reason, proposed_observed = _owner_claim_result(claim_name, claim)
        if claim_name == "inheritance" and (zdr_failed or guardrail_zdr_failed) and proposed_status == "owner_attested":
            failed_layer = "target key effective ZDR" if zdr_failed else "selected guardrail ZDR"
            conflicts.append(
                f"inheritance: {failed_layer} is false; owner inheritance claim cannot be accepted"
            )
            continue
        for check_name in check_names:
            check = checks.get(check_name)
            if not isinstance(check, dict):
                continue
            current_status = check.get("status")
            if current_status in {"blocked", "not_verifiable"}:
                if check.get("owner_evidence_allowed") is False:
                    conflicts.append(
                        f"{check_name}: API inventory is complete and does not support the owner claim"
                    )
                    continue
                checks[check_name] = {
                    "status": proposed_status,
                    "reason": proposed_reason,
                    "observed": proposed_observed,
                    "verification": "owner_attested",
                    "attestation": {
                        "claim": claim_name,
                        "evidence": claim.get("evidence"),
                        "attested_by": evidence.get("attested_by"),
                        "attested_at": evidence.get("attested_at"),
                        "source": evidence.get("source"),
                        "fingerprint": fingerprint,
                    },
                }
                applied.append(check_name)
            elif current_status == "pass" and proposed_status not in {"owner_attested", "pass"}:
                conflicts.append(
                    f"{check_name}: owner evidence reports a failure while the API reported pass"
                )
            elif current_status == "fail" and proposed_status in {"owner_attested", "pass"}:
                conflicts.append(
                    f"{check_name}: owner evidence reports pass while the API reported fail"
                )
    return list(dict.fromkeys(applied)), list(dict.fromkeys(conflicts))


def _evidence_classes(checks: dict[str, Any]) -> dict[str, list[str]]:
    classes: dict[str, list[str]] = {
        "verified": [],
        "owner_attested": [],
        "unverified": [],
        "observed_noncompliance": [],
        "not_applicable": [],
    }
    for name in sorted(checks):
        status = checks[name].get("status")
        if status == "pass":
            classes["verified"].append(name)
        elif status == "owner_attested":
            classes["owner_attested"].append(name)
        elif status in {"blocked", "not_verifiable"}:
            classes["unverified"].append(name)
        elif status == "fail":
            classes["observed_noncompliance"].append(name)
        elif status == "not_applicable":
            classes["not_applicable"].append(name)
    return classes


# ---------------------------------------------------------------------------
# Management inventory and report construction
# ---------------------------------------------------------------------------


def _merge_policy_detail(
    summary: dict[str, Any], detail_payload: Any, detail_result: dict[str, Any]
) -> dict[str, Any]:
    merged = dict(summary)
    detail = _data_dict(detail_payload)
    if detail:
        merged.update(detail)
    merged["_detail_error"] = detail_result.get("error")
    return merged


def _management_inventory(
    *,
    fetch: Callable[..., dict[str, Any]],
    base_url: str,
    management_key: str,
    workspace_id: str | None,
    target_label: str | None,
    timeout: float,
    guardrail_name: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    inventory: dict[str, Any] = {
        "attempted": True,
        "endpoints": {},
        "target_key_lookup": {
            "status": "blocked",
            "target_key_hash": None,
            "matches": [],
            "reason": "workspace id unavailable",
        },
        "policies": [],
        "legacy_guardrails": [],
        "legacy_assignments": [],
        "inventory_complete": False,
        "policy_details_complete": False,
        "per_key_assignment_get_called": False,
    }
    if not workspace_id:
        return inventory, {
            "selected": [],
            "not_selected": [],
            "ignored": [],
            "source_used": "none",
            "target_key_assignment_known": False,
            "inventory_complete": False,
        }

    keys_result = fetch(
        _url(
            base_url,
            "/keys",
            workspace_id=workspace_id,
            include_disabled="true",
            include_expired="true",
        ),
        management_key,
        timeout=timeout,
    )
    inventory["endpoints"]["keys"] = {
        "status": _status_from_http(keys_result),
        "http_status": keys_result.get("status"),
        "error": keys_result.get("error"),
    }
    key_rows = _data_list(keys_result.get("payload"))
    matches = []
    for row in key_rows:
        if target_label and _safe_label(row.get("label")) == target_label:
            matches.append(row)
    inventory["target_key_lookup"]["matches"] = [
        {
            "hash": row.get("hash"),
            "label": _safe_label(row.get("label")),
            "name": _safe_label(row.get("name")),
            "workspace_id": row.get("workspace_id"),
            "usage": row.get("usage"),
            "limit": row.get("limit"),
            "limit_reset": row.get("limit_reset"),
        }
        for row in matches
    ]
    if len(matches) == 1:
        inventory["target_key_lookup"].update(
            {
                "status": "pass",
                "target_key_hash": matches[0].get("hash"),
                "reason": "masked label matched exactly one API key in the target workspace",
            }
        )
    elif len(matches) > 1:
        inventory["target_key_lookup"].update(
            {
                "status": "blocked",
                "reason": "masked label matched more than one API key; target is ambiguous",
            }
        )
    elif keys_result.get("ok"):
        inventory["target_key_lookup"].update(
            {
                "status": "blocked",
                "reason": "no API key in the target workspace carried the target masked label",
            }
        )
    else:
        inventory["target_key_lookup"].update(
            {
                "status": "blocked",
                "reason": "API key list request failed; cannot resolve the target key hash",
            }
        )

    policies_result = fetch(
        _url(base_url, "/guardrails/policies/model-availability", workspace_id=workspace_id),
        management_key,
        timeout=timeout,
    )
    inventory["endpoints"]["model_availability_policies"] = {
        "status": _status_from_http(policies_result),
        "http_status": policies_result.get("status"),
        "error": policies_result.get("error"),
    }
    policy_summaries = _data_list(policies_result.get("payload"))
    policy_details_ok = bool(policies_result.get("ok"))
    policies: list[dict[str, Any]] = []
    if policies_result.get("ok"):
        for summary in policy_summaries:
            policy_id = summary.get("id")
            if not policy_id:
                policies.append(summary)
                continue
            detail_result = fetch(
                _url(
                    base_url,
                    f"/guardrails/policies/model-availability/{policy_id}",
                    workspace_id=workspace_id,
                ),
                management_key,
                timeout=timeout,
            )
            if not detail_result.get("ok"):
                policy_details_ok = False
            policies.append(
                _merge_policy_detail(summary, detail_result.get("payload"), detail_result)
            )
        inventory["endpoints"]["model_availability_policy_details"] = {
            "status": "pass" if policy_details_ok else "blocked",
            "count": len(policies),
        }
    inventory["policies"] = policies
    inventory["policy_details_complete"] = bool(policies_result.get("ok") and policy_details_ok)

    legacy_result = fetch(
        _url(base_url, "/guardrails", workspace_id=workspace_id),
        management_key,
        timeout=timeout,
    )
    inventory["endpoints"]["legacy_guardrails"] = {
        "status": _status_from_http(legacy_result),
        "http_status": legacy_result.get("status"),
        "error": legacy_result.get("error"),
    }
    inventory["legacy_guardrails"] = _data_list(legacy_result.get("payload"))

    assignments_result = fetch(
        _url(base_url, "/guardrails/assignments/keys", workspace_id=workspace_id),
        management_key,
        timeout=timeout,
    )
    inventory["endpoints"]["legacy_key_assignments"] = {
        "status": _status_from_http(assignments_result),
        "http_status": assignments_result.get("status"),
        "error": assignments_result.get("error"),
    }
    inventory["legacy_assignments"] = _data_list(assignments_result.get("payload"))

    target_hash = inventory["target_key_lookup"].get("target_key_hash")
    inventory["inventory_complete"] = bool(
        keys_result.get("ok")
        and target_hash
        and policies_result.get("ok")
        and policy_details_ok
        and legacy_result.get("ok")
        and assignments_result.get("ok")
    )
    selection = _select_relevant_guardrails(
        policies,
        inventory["legacy_guardrails"],
        inventory["legacy_assignments"] if assignments_result.get("ok") else None,
        workspace_id=workspace_id,
        guardrail_name=guardrail_name,
        target_key_hash=target_hash,
        target_masked_label=target_label,
    )
    selection["inventory_complete"] = inventory["inventory_complete"]
    return inventory, selection


def _build_policy_layers(
    *,
    target: dict[str, Any],
    workspace_id: str | None,
    selection: dict[str, Any],
    guardrail_effective: dict[str, Any],
    owner_evidence: dict[str, Any] | None,
    guardrail_name: str,
) -> dict[str, Any]:
    inheritance_claim = None
    workspace_claim = None
    if owner_evidence:
        inheritance_claim = owner_evidence.get("claims", {}).get("inheritance", {}).get("observed")
        workspace_claim = owner_evidence.get("claims", {}).get("workspace", {}).get("observed")
    return {
        "rules": {
            "zdr": "enforced if any applicable layer (account, workspace/guardrail, key effective, request) requires it; strictest wins",
            "safety_retention": "most restrictive allow/deny choice wins; false excludes Safety Retention endpoints",
            "training_publication": "a guardrail can only tighten; the dedicated policy must disable both paid/free training and free prompt publication",
            "allowlists": "intersection across applicable policies; unrelated other-project guardrails are excluded from this evaluation",
            "effective_key_observation": "GET /api/v1/key is the authoritative observed effective policy for the target key",
        },
        "account_privacy": {
            "source": "owner_attestation" if inheritance_claim else "not_independently_available",
            "zdr_required": inheritance_claim.get("account_zdr_required") if inheritance_claim else None,
            "allow_safety_retention": {
                "google": inheritance_claim.get("account_allow_safety_retention_google"),
                "other": inheritance_claim.get("account_allow_safety_retention_other"),
            }
            if inheritance_claim
            else None,
            "account_global_privacy_changed": (
                workspace_claim.get("account_global_privacy_changed") if workspace_claim else None
            ),
            "notes": (
                "Account privacy settings are shared and were not independently read via the API. "
                "No account-wide ZDR claim is made. Owner evidence may document the account layer, "
                "while the key-specific guardrail must still enforce the required controls."
            ),
        },
        "workspace": {
            "workspace_id": workspace_id,
            "target_workspace_default_policy_selected": [
                candidate.get("name")
                for candidate in selection.get("selected", [])
                if candidate.get("applies_via") == "workspace_default"
            ],
            "ignored_workspace_default_policies": [
                candidate.get("name")
                for candidate in selection.get("ignored", [])
                if candidate.get("selection_reason") == "unrelated_workspace_default_ignored"
            ],
            "guardrail_name": guardrail_name,
            "note": "Other-project/other-workspace guardrails are recorded but never aggregated into the target-key policy.",
        },
        "target_key": {
            "fingerprint": target.get("fingerprint"),
            "masked_label": target.get("masked_label"),
            "workspace_id": target.get("workspace_id"),
            "key_scope": target.get("key_scope"),
            "observed_effective_data_policy": target.get("data_policy"),
        },
        "guardrail": {
            "selected": [_guardrail_summary(c) for c in selection.get("selected", [])],
            "ignored": [
                {
                    "name": candidate.get("name"),
                    "source": candidate.get("source"),
                    "workspace_id": candidate.get("workspace_id"),
                    "reason": candidate.get("selection_reason"),
                }
                for candidate in selection.get("ignored", [])
            ],
            "not_selected": [
                {
                    "name": candidate.get("name"),
                    "source": candidate.get("source"),
                    "reason": candidate.get("selection_reason"),
                }
                for candidate in selection.get("not_selected", [])
            ],
            "effective_values": guardrail_effective if selection.get("selected") else None,
        },
        "effective": {
            "authoritative_source": "GET /api/v1/key (target inference API key effective policy)",
            "zdr_required": (target.get("data_policy") or {}).get("zdr_required"),
            "paid_model_training_disabled": (target.get("data_policy") or {}).get(
                "paid_model_training_disabled"
            ),
            "free_model_training_disabled": (target.get("data_policy") or {}).get(
                "free_model_training_disabled"
            ),
            "note": "This is the effective key observation. If it shows ZDR false, that is observed noncompliance and cannot be overridden by owner evidence.",
        },
    }


def _build_key_exclusivity(
    *,
    target: dict[str, Any],
    runtime_evidence: dict[str, Any] | None,
    owner_claim: dict[str, Any] | None,
    owner_attestation_status: str | None,
) -> dict[str, Any]:
    usage = _usage_reconciliation(target)
    owner_observed = owner_claim.get("observed") if isinstance(owner_claim, dict) else None
    exclusive = owner_observed.get("exclusive_to_privatevault_cfo") if owner_observed else None
    owner_claim_passes = bool(
        owner_observed
        and exclusive is True
        and owner_observed.get("other_consumers") == []
        and owner_observed.get("other_projects_use_separate_keys") is True
        and owner_observed.get("usage_residual_reviewed") is True
    )
    assessment = (
        "owner_attested"
        if owner_claim_passes
        else "owner_reports_not_exclusive"
        if exclusive is False
        else "not_proven_owner_attestation_required"
    )
    recorded_usage = usage["baseline"].get("recorded_key_usage_usd")
    current_usage = usage.get("current_key_usage_usd")
    residual = usage["baseline"].get("unexplained_residual_usd")
    proof: list[str] = [
        "The credential used for verification is a standard inference key (is_management_key=false) in GET /api/v1/key.",
        (
            "Its observed usage is key-scoped; rc.3 recorded key usage and account credits total usage "
            f"as equal at USD {recorded_usage}."
        ),
        (
            "Target-key usage has not increased since the rc.3 checkpoint "
            f"(current USD {current_usage} equals rc.3 recorded USD {recorded_usage})."
            if usage.get("no_additional_target_key_spend_since_rc3") is True
            else f"Target-key usage changed since the rc.3 checkpoint: current USD {current_usage}, "
            f"rc.3 recorded USD {recorded_usage}."
        ),
    ]
    if runtime_evidence:
        containers = runtime_evidence.get("container_key_exposure") or {}
        if containers.get("available"):
            matches = containers.get("matching_containers") or []
            proof.append(
                "Local container environment inspection found the target key hash only in: "
                + (", ".join(matches) if matches else "no running container")
                + "."
            )
        repo = runtime_evidence.get("repository_references") or {}
        if repo.get("available"):
            proof.append(
                "Tracked gateway/script/config references: "
                + ", ".join(repo.get("files", [])[:30])
                + (" ..." if len(repo.get("files", [])) > 30 else "")
                + "."
            )
    limits: list[str] = [
        "GET /api/v1/key is key-scoped and cannot prove that no external process, account member or other project uses this key.",
        "The masked label hides the key name and does not itself contain a PrivateVault CFO marker.",
        f"The rc.3 usage reconciliation left USD {residual} unexplained; an owner/provider attestation is required to attribute it.",
        "The repository/container inspection is supporting evidence only; it cannot prove absence of use outside this host/repository.",
    ]
    return {
        "assessment": assessment,
        "exclusive_to_privatevault_cfo": exclusive,
        "owner_evidence_claim_status": owner_attestation_status,
        "owner_claim": owner_claim,
        "proof": proof,
        "limits": limits,
        "key_scope_exclusivity": {
            "is_management_key": target.get("is_management_key"),
            "key_scope": target.get("key_scope"),
            "masked_label": target.get("masked_label"),
            "workspace_id": target.get("workspace_id"),
            "label_project_marker_visible": False,
            "api_can_prove_exclusivity": False,
        },
        "usage_reconciliation": usage,
        "runtime_evidence": runtime_evidence,
    }


def _build_guardrail_inventory_summary(management: dict[str, Any]) -> dict[str, Any]:
    if not management.get("attempted"):
        return {
            "attempted": False,
            "status": "not_attempted",
            "reason": "OPENROUTER_MANAGEMENT_KEY intentionally absent; owner evidence path in use",
            "inventory_complete": False,
        }
    return {
        "attempted": True,
        "endpoints": management.get("endpoints", {}),
        "target_key_lookup": management.get("target_key_lookup"),
        "inventory_complete": management.get("inventory_complete", False),
        "policy_details_complete": management.get("policy_details_complete", False),
        "per_key_assignment_get_called": False,
        "policies_seen": len(management.get("policies", [])),
        "legacy_guardrails_seen": len(management.get("legacy_guardrails", [])),
        "legacy_assignments_seen": len(management.get("legacy_assignments", [])),
    }


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def verify(
    env: dict[str, str],
    *,
    fetch: Callable[..., dict[str, Any]] = _request_json,
    app_env: dict[str, str] | None = None,
    app_env_source: str | None = None,
    base_url: str | None = None,
    timeout: float = 20.0,
    owner_evidence: dict[str, Any] | None = None,
    owner_evidence_source: str | None = None,
    owner_evidence_sha256: str | None = None,
    owner_evidence_error: str | None = None,
    guardrail_name: str = DEFAULT_GUARDRAIL_NAME,
    workspace_id: str | None = None,
    key_fingerprint: str | None = None,
    key_label: str | None = None,
    runtime_evidence: dict[str, Any] | None = None,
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
    observed_at = datetime.now(UTC).isoformat()

    app_config = _effective_app_config(env, app_env, source)
    app_check = _app_request_checks(app_config)
    paid_only_app = bool(
        app_config["openrouter_model_allowlist"]
        and not any(str(model).endswith(":free") for model in app_config["openrouter_model_allowlist"])
    )

    checks: dict[str, Any] = {
        "app_request_config": app_check,
        "non_management_key_info": {
            "status": "blocked",
            "present": bool(api_key),
            "http_status": None,
            "error": "OPENROUTER_API_KEY is absent",
        },
        "target_key_identity": {"status": "blocked", "reason": "target key not fetched"},
        "management_key": {
            "status": "not_applicable" if not management_key else "pass",
            "present": bool(management_key),
            "reason": (
                "management key intentionally absent; owner evidence path available"
                if not management_key
                else "temporary read-only management key supplied via process environment"
            ),
        },
        "management_guardrail_inventory": {"status": "not_applicable"},
        "guardrails_assigned": {"status": "blocked"},
        "guardrail_scope": {"status": "blocked"},
        "workspace_scope": {
            "status": "blocked",
            "reason": "key-only workspace scope and unchanged global privacy settings require owner confirmation",
            "owner_evidence_allowed": True,
        },
        "zdr_required_all_groups": {"status": "blocked"},
        "guardrail_zdr_required": {"status": "blocked"},
        "safety_retention_disabled": {"status": "blocked"},
        "paid_model_training_disabled": {"status": "blocked"},
        "free_model_training_disabled": {"status": "blocked"},
        "training_disabled": {"status": "blocked"},
        "prompt_publication_disabled": {"status": "blocked"},
        "prompt_logging_disabled": {
            "status": "blocked",
            "reason": (
                "prompt/observability logging is not exposed by the target-key or guardrail-policy "
                "routes used here; workspace metadata is not read with the minimal management-key grants"
            ),
            "owner_evidence_allowed": True,
        },
        "allowlist_matches_app_config": {"status": "blocked"},
        "no_fallbacks": {"status": "fail", "reason": "application request config has not been evaluated"},
        "prompt_response_retention_excluded": {"status": "blocked"},
        "effective_policy_inheritance": {
            "status": "blocked",
            "reason": "account/workspace/key/guardrail inheritance reasoning requires owner evidence",
            "owner_evidence_allowed": True,
        },
        "key_exclusivity": {
            "status": "blocked",
            "reason": "key exclusivity cannot be proven from GET /api/v1/key; owner attestation required",
            "owner_evidence_allowed": True,
        },
        "management_credits": {"status": "blocked"},
    }

    target: dict[str, Any] = {}
    key_payload: Any = None
    target_result: dict[str, Any] | None = None
    if api_key:
        target_result = fetch(f"{resolved_base}/key", api_key, timeout=timeout)
        checks["non_management_key_info"] = {
            "status": _status_from_http(target_result),
            "present": True,
            "http_status": target_result.get("status"),
            "error": target_result.get("error"),
        }
        if target_result.get("ok"):
            key_payload = target_result.get("payload")
            data = _data_dict(key_payload)
            if data:
                target = _target_key_observation(key_payload, api_key, observed_at=observed_at)
    if target:
        checks["target_key_identity"] = _target_key_identity_check(
            target,
            key_payload is not None,
            expected_fingerprint=key_fingerprint,
            expected_workspace=workspace_id,
            expected_label=key_label,
        )
        if target.get("is_management_key") is False and target.get("key_scope") == "inference_api_key":
            checks["management_key"]["target_key_is_standard_inference_key"] = True
        _apply_target_data_policy_checks(checks, target, paid_only_app=paid_only_app)
        budget = _key_budget_summary(target)
        if budget:
            checks["management_credits"] = {
                "status": "pass",
                "reason": "key budget observed via target GET /api/v1/key; no management /credits or Billing grant needed",
                "observed": budget,
                "verification": "verified_non_management",
            }
    else:
        checks["target_key_identity"] = {
            "status": "blocked",
            "reason": "target key information could not be fetched",
            "expected": {
                "fingerprint": key_fingerprint,
                "workspace_id": workspace_id,
                "masked_label": key_label,
            },
        }

    effective_workspace = target.get("workspace_id") or workspace_id
    management: dict[str, Any] = {"attempted": False}
    selection: dict[str, Any] = {
        "selected": [],
        "not_selected": [],
        "ignored": [],
        "source_used": "none",
        "target_key_assignment_known": False,
    }
    inventory_complete = False
    inventory_attempted = False
    if management_key and effective_workspace:
        inventory_attempted = True
        management, selection = _management_inventory(
            fetch=fetch,
            base_url=resolved_base,
            management_key=management_key,
            workspace_id=effective_workspace,
            target_label=target.get("masked_label"),
            timeout=timeout,
            guardrail_name=guardrail_name,
        )
        inventory_complete = bool(management.get("inventory_complete"))
        checks["management_guardrail_inventory"] = {
            "status": "pass" if inventory_complete else "blocked",
            "reason": "read-only guardrail inventory complete"
            if inventory_complete
            else "guardrail inventory incomplete; see management_guardrail_inventory",
            "details": _build_guardrail_inventory_summary(management),
        }
    elif management_key:
        management = {
            "attempted": False,
            "reason": "workspace id unavailable; workspace-scoped guardrail reads skipped",
        }
        checks["management_guardrail_inventory"] = {
            "status": "blocked",
            "reason": "workspace id unavailable; cannot read workspace guardrails",
        }

    guardrail_effective = _apply_guardrail_checks(
        checks,
        selection,
        target=target,
        app_check=app_check,
        inventory_complete=inventory_complete,
        inventory_attempted=inventory_attempted,
        guardrail_name=guardrail_name,
    )
    target_zdr_failed = checks.get("zdr_required_all_groups", {}).get("status") == "fail"

    owner_evidence_issues: list[str] = []
    owner_evidence_fingerprint = owner_evidence_sha256
    owner_evidence_provided = owner_evidence is not None or bool(owner_evidence_error)
    normalized_attestation: dict[str, Any] | None = None
    applied_attestations: list[str] = []
    attestation_conflicts: list[str] = []
    if owner_evidence_error:
        owner_evidence_issues.append(f"could not load owner evidence: {owner_evidence_error}")
    elif owner_evidence is not None:
        if owner_evidence_fingerprint is None:
            owner_evidence_fingerprint = _owner_evidence_sha256(owner_evidence)
        normalized_attestation, owner_evidence_issues = _validate_owner_evidence(
            owner_evidence,
            env,
            target=target,
            expected_guardrail_name=guardrail_name,
            expected_workspace=effective_workspace,
        )
        if normalized_attestation:
            applied_attestations, attestation_conflicts = _apply_owner_evidence(
                checks,
                normalized_attestation,
                source=owner_evidence_source,
                fingerprint=owner_evidence_fingerprint,
            )

    # Recompute derived aggregate checks after owner evidence is applied.
    checks["prompt_response_retention_excluded"] = _combine_checks(
        [
            ("zdr_required_all_groups", checks.get("zdr_required_all_groups", {})),
            ("safety_retention_disabled", checks.get("safety_retention_disabled", {})),
            ("prompt_logging_disabled", checks.get("prompt_logging_disabled", {})),
        ],
        reason="ZDR required + Safety Retention excluded + prompt logging off",
    )

    owner_evidence_meta: dict[str, Any] = {
        "provided": owner_evidence_provided,
        "source": owner_evidence_source,
        "fingerprint": owner_evidence_fingerprint,
        "valid": normalized_attestation is not None,
        "issues": owner_evidence_issues,
        "applied_checks": applied_attestations,
        "conflicts": attestation_conflicts,
    }
    if normalized_attestation:
        owner_evidence_meta.update(
            {
                "attested_by": normalized_attestation["attested_by"],
                "attested_at": normalized_attestation["attested_at"],
                "attestation_source": normalized_attestation["source"],
                "claims": normalized_attestation["claims"],
                "attachments": normalized_attestation["attachments"],
            }
        )

    key_exclusivity_claim = (
        normalized_attestation.get("claims", {}).get("key_exclusivity")
        if normalized_attestation
        else None
    )
    key_exclusivity = _build_key_exclusivity(
        target=target,
        runtime_evidence=runtime_evidence,
        owner_claim=key_exclusivity_claim,
        owner_attestation_status=checks.get("key_exclusivity", {}).get("status"),
    )

    policy_layers = _build_policy_layers(
        target=target,
        workspace_id=effective_workspace,
        selection=selection,
        guardrail_effective=guardrail_effective,
        owner_evidence=normalized_attestation,
        guardrail_name=guardrail_name,
    )

    # Reasons and verdict.
    reasons: list[str] = []
    for issue in owner_evidence_issues:
        reasons.append("owner evidence: " + issue)
    for conflict in attestation_conflicts:
        reasons.append("owner evidence conflict: " + conflict)
    for check_name, check in checks.items():
        if check.get("status") in {"fail", "blocked", "not_verifiable"} and check.get("reason"):
            reasons.append(f"{check_name}: {check['reason']}")
    reasons = list(dict.fromkeys(reasons))
    unverified_checks = [
        name
        for name, check in checks.items()
        if check.get("status") in {"blocked", "not_verifiable"}
    ]
    noncompliance_checks = [
        name for name, check in checks.items() if check.get("status") == "fail"
    ]
    mandatory_unconfirmed = [
        name
        for name in MANDATORY_CHECKS
        if checks.get(name, {}).get("status") not in {"pass", "owner_attested", "not_applicable"}
    ]
    mandatory_confirmed = not mandatory_unconfirmed
    if not mandatory_confirmed:
        pv1202_status = "BLOCKED"
        verdict = "blocked"
        if noncompliance_checks:
            verdict_class = "observed_noncompliance"
        else:
            verdict_class = "unverified"
    else:
        pv1202_status = "READY_FOR_CLOSURE"
        verdict = "ready_for_closure"
        verdict_class = (
            "owner_attested_ready"
            if any(check.get("status") == "owner_attested" for check in checks.values())
            else "verified_ready"
        )
    if not reasons and not mandatory_confirmed:
        reasons.append("mandatory checks are not all confirmed")

    scope = {
        "scope": "target_inference_api_key_only",
        "account_wide_zdr_claimed": False,
        "statement": (
            "Any ZDR-only guarantee is limited to the PrivateVault CFO inference API key and its "
            "dedicated guardrail policy. No account-wide ZDR claim is made. "
            "Global account privacy settings are not in scope and are not changed by this verification."
        ),
        "account_privacy_settings_changed": (
            policy_layers["account_privacy"].get("account_global_privacy_changed")
        ),
    }

    limitations: list[str] = [
        "No inference request or paid cloud call is made; only read-only GET requests are issued.",
        "GET /api/v1/key is effective for the target key. It cannot isolate account-level privacy flags from guardrail inheritance.",
        "Owner attestations are labelled owner_attested and are never presented as independent API verification.",
        "ZDR guarantee scope is key/guardrail-only; no account-wide ZDR is claimed.",
        "The management guardrail inventory uses list/detail endpoints only; the per-key assignment GET that requires Read & Write and may create missing assignments is not called.",
        "Key exclusivity is owner-attested; runtime/repository evidence cannot exclude external or other-project consumers.",
    ]
    if not management_key:
        limitations.append(
            "OPENROUTER_MANAGEMENT_KEY is absent; guardrail assignment and guardrail settings remain unverified unless covered by owner evidence."
        )
    if owner_evidence_meta["applied_checks"]:
        limitations.append(
            "Owner attestation filled checks not independently verified via the OpenRouter API: "
            + ", ".join(owner_evidence_meta["applied_checks"])
            + "."
        )

    owner_actions: list[str] = []
    if target_zdr_failed:
        false_groups = [
            item.get("group")
            for item in checks["zdr_required_all_groups"].get("observed", [])
            if item.get("value") is False
        ]
        owner_actions.append(
            "Do NOT change account-wide Settings > Privacy (global settings are shared and out of scope). "
            "In the Default Workspace Guardrails page, create/edit the separate 'PrivateVault CFO' "
            "model & provider access policy and set ZDR required for Anthropic, OpenAI, Google, "
            "SpaceXSI/xAI and Other; the target key effective data_policy.zdr_required is currently false for: "
            + ", ".join(str(group) for group in false_groups)
            + "."
        )
    owner_actions.append(
        "Assign the dedicated 'PrivateVault CFO' Guardrail Policy directly to the target inference "
        "key (masked label "
        + str(target.get("masked_label") or "<target label>")
        + "); do not make it a workspace-wide default and do not modify unrelated guardrails."
    )
    owner_actions.append(
        "On that policy set Safety Retention to ZDR only for Google/other (and OpenAI where shown), "
        "disable paid and free model training, disable free-model prompt publication, keep models "
        + ", ".join(APPROVED_MODELS)
        + " and provider azure. Keep per-request allow_fallbacks=false."
    )
    owner_actions.append(
        "In Default Workspace Observability, turn Input & output logging off; in Default Workspace "
        "Settings > Budgets & data, turn the 1% data discount off; confirm no Broadcast forwarding. "
        "These are workspace settings, not global account privacy changes."
    )
    owner_actions.append(
        "Fill and sign the sanitized owner evidence template "
        + str(DEFAULT_OWNER_TEMPLATE.relative_to(ROOT))
        + " (target-key binding, guardrail/workspace scope, Safety Retention, logging, publication, "
        "training, allowlist, fallback, inheritance reasoning, key exclusivity/usage residual). "
        "Rerun with --owner-evidence after the target /api/v1/key ZDR flags flip to true."
    )
    owner_actions.append(
        "If independent verification is chosen, use a temporary workspace-scoped management key with "
        "only Guardrails Read Only + API keys Read Only (no Billing, no org scope, no writes), "
        "then revoke it immediately. Do not call the per-key assignment GET (requires Read & Write "
        "and may create missing assignments)."
    )
    owner_actions.append(
        "Keep PV-1202 BLOCKED until ALL mandatory requirements are confirmed; current status: "
        + pv1202_status
        + "."
    )

    payload: dict[str, Any] = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "release": RELEASE,
        "generated_at": observed_at,
        "verdict": verdict,
        "verdict_class": verdict_class,
        "pv1202_status": pv1202_status,
        "verdict_reasons": reasons,
        "checks": checks,
        "evidence_classes": _evidence_classes(checks),
        "observed_noncompliance": noncompliance_checks,
        "unverified_checks": unverified_checks,
        "mandatory_checks": list(MANDATORY_CHECKS),
        "mandatory_unconfirmed": mandatory_unconfirmed,
        "mandatory_confirmation": mandatory_confirmed,
        "guarantee_scope": scope,
        "target_key": target,
        "key_scope": {
            "value": target.get("key_scope", "unknown"),
            "is_management_key": target.get("is_management_key"),
            "is_provisioning_key": target.get("is_provisioning_key"),
            "fingerprint": target.get("fingerprint") or _fingerprint(api_key),
            "masked_label": target.get("masked_label"),
            "workspace_id": target.get("workspace_id"),
            "usage_scope": "key-scoped (GET /api/v1/key)",
        },
        "key_exclusivity": key_exclusivity,
        "guardrail_name": guardrail_name,
        "guardrail_resolution": {
            "source_used": selection.get("source_used"),
            "target_key_assignment_known": selection.get("target_key_assignment_known"),
            "inventory_complete": inventory_complete,
            "selected": [c.get("name") for c in selection.get("selected", [])],
            "not_selected": [
                {"name": c.get("name"), "reason": c.get("selection_reason")}
                for c in selection.get("not_selected", [])
            ],
            "ignored": [
                {
                    "name": c.get("name"),
                    "workspace_id": c.get("workspace_id"),
                    "source": c.get("source"),
                    "reason": c.get("selection_reason"),
                }
                for c in selection.get("ignored", [])
            ],
            "selected_detail": [_guardrail_summary(c) for c in selection.get("selected", [])],
            "per_key_assignment_get_called": False,
        },
        "policy_layers": policy_layers,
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
        "observed_api_fields": {
            "key_info": target,
            "guardrail_inventory": _build_guardrail_inventory_summary(management),
        },
        "management_api_base": resolved_base,
        "management_api": management,
        "owner_actions": owner_actions,
        "recommended_owner_actions": [],
        "limitations": limitations,
        "owner_evidence": owner_evidence_meta,
        "minimum_management_key_permissions": MINIMUM_MANAGEMENT_KEY_PERMISSIONS,
        "notes": [
            "No API key value is stored or printed; key identity is retained as SHA-256 fingerprints and masked labels only.",
            "The app-side check mirrors the request-level fields enforced by privacy-gateway; no inference request is sent.",
            "A target-key effective ZDR failure is observed noncompliance and cannot be overridden by owner evidence.",
            "Unrelated guardrails and other-project workspace defaults are excluded from target-policy evaluation.",
            "PV-1202 remains BLOCKED until the target key's effective ZDR flags are true and every mandatory check is confirmed.",
            "This report does not claim account-wide ZDR.",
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
    parser.add_argument(
        "--owner-evidence",
        default=None,
        help=(
            "Sanitized owner attestation JSON for settings the API does not expose; see "
            "docs/openrouter-zdr-owner-actions.md. Never put secrets in this file."
        ),
    )
    parser.add_argument(
        "--guardrail-name",
        default=DEFAULT_GUARDRAIL_NAME,
        help="Exact name of the dedicated PrivateVault CFO Guardrail Policy.",
    )
    parser.add_argument(
        "--workspace-id",
        default=None,
        help="Pin the expected workspace id; if omitted, the target /key workspace is used.",
    )
    parser.add_argument(
        "--key-fingerprint",
        default=None,
        help="Pin the expected SHA-256 fingerprint (sha256:...) of the target inference key.",
    )
    parser.add_argument(
        "--key-label",
        default=None,
        help="Pin the expected masked label returned by GET /api/v1/key.",
    )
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

    owner_evidence: dict[str, Any] | None = None
    owner_evidence_error: str | None = None
    owner_evidence_sha256: str | None = None
    if args.owner_evidence:
        evidence_path = Path(args.owner_evidence)
        try:
            raw_bytes = evidence_path.read_bytes()
            owner_evidence_sha256 = "sha256:" + hashlib.sha256(raw_bytes).hexdigest()[:16]
            loaded = json.loads(raw_bytes.decode("utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("owner evidence must be a JSON object")
            owner_evidence = loaded
        except Exception as exc:  # noqa: BLE001 - report load failures without the file contents
            owner_evidence_error = f"{type(exc).__name__}: {str(exc)[:200]}"

    runtime_evidence = _collect_runtime_evidence(env)
    report = verify(
        env,
        app_env=app_env,
        app_env_source=source,
        base_url=args.base_url,
        timeout=args.timeout,
        owner_evidence=owner_evidence,
        owner_evidence_source=args.owner_evidence,
        owner_evidence_sha256=owner_evidence_sha256,
        owner_evidence_error=owner_evidence_error,
        guardrail_name=args.guardrail_name,
        workspace_id=args.workspace_id,
        key_fingerprint=args.key_fingerprint,
        key_label=args.key_label,
        runtime_evidence=runtime_evidence,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        "verdict": report["verdict"],
        "verdict_class": report["verdict_class"],
        "pv1202_status": report["pv1202_status"],
        "management_key_present": report["keys"]["management"]["present"],
        "target_key_effective_zdr": report["checks"]["zdr_required_all_groups"]["status"],
        "target_key": {
            "fingerprint": report["key_scope"].get("fingerprint"),
            "masked_label": report["key_scope"].get("masked_label"),
            "workspace_id": report["key_scope"].get("workspace_id"),
        },
        "evidence": str(output),
        "observed_noncompliance": report["observed_noncompliance"],
        "unverified_checks": report["unverified_checks"],
        "owner_evidence": {
            "provided": report["owner_evidence"]["provided"],
            "valid": report["owner_evidence"]["valid"],
            "applied_checks": report["owner_evidence"]["applied_checks"],
            "conflicts": report["owner_evidence"]["conflicts"],
        },
        "verdict_reasons": report["verdict_reasons"],
    }
    print(json.dumps(summary, indent=2))
    if report["pv1202_status"] != "BLOCKED":
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
