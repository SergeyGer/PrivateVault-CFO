"""Policy loading, validation and digesting (shared by compiler and gateway).

Policies are versioned YAML in ``policies/`` with their JSON Schemas in
``schemas/``.  The digest binds both documents and is pinned per run and in
consent tokens.  Unknown or changed policies fail closed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import sha256_json
from pvcfo.core.errors import PVCError
from pvcfo.privacy import spec

ALLOWED_MODES = ("strict_hybrid", "controlled_hybrid")


class PolicyError(PVCError):
    code = "POLICY_UNAVAILABLE"
    status_code = 503


@dataclass(frozen=True)
class PolicyBundle:
    policy_id: str
    policy_version: str
    mode: str
    purpose: str
    schema_version: str
    schema_file: str
    schema: dict[str, Any]
    policy: dict[str, Any]
    digest: str
    path: str

    @property
    def destinations(self) -> list[dict[str, Any]]:
        return list(self.policy.get("destinations", []))

    def destination(self, destination_id: str) -> dict[str, Any] | None:
        for item in self.destinations:
            if item.get("id") == destination_id:
                return item
        return None

    def limits(self) -> dict[str, Any]:
        return dict(self.policy.get("limits", {}))

    def intent_fields(self) -> dict[str, list[str]]:
        return {k: list(v) for k, v in self.policy.get("intent_fields", {}).items()}

    def intent_required(self) -> dict[str, list[str]]:
        return {k: list(v) for k, v in self.policy.get("intent_required", {}).items()}

    def public_dict(self) -> dict[str, Any]:
        return {
            "policy_id": self.policy_id,
            "policy_version": self.policy_version,
            "policy_digest": self.digest,
            "mode": self.mode,
            "purpose": self.purpose,
            "schema_version": self.schema_version,
            "schema_file": self.schema_file,
            "title": self.policy.get("title"),
            "description": self.policy.get("description"),
            "destinations": [
                {k: d.get(k) for k in ("id", "provider", "label", "host", "path", "scheme", "models")}
                for d in self.destinations
            ],
            "intents": {
                intent: {
                    "allowed_fields": self.intent_fields()[intent],
                    "required_fields": self.intent_required()[intent],
                }
                for intent in self.intent_fields()
            },
            "limits": self.limits(),
            "forbidden_classes": list(self.policy.get("forbidden_classes", [])),
        }


def compute_policy_digest(policy: dict[str, Any], schema: dict[str, Any]) -> str:
    return sha256_json({"policy": policy, "schema": schema})


def _validate_policy(policy: dict[str, Any], schema: dict[str, Any], mode: str) -> None:
    required = (
        "policy_id",
        "policy_version",
        "mode",
        "purpose",
        "schema_version",
        "schema_file",
        "destinations",
        "intent_fields",
        "intent_required",
        "limits",
    )
    missing = [key for key in required if key not in policy]
    if missing:
        raise PolicyError("Policy is missing required fields", details={"missing": missing})
    if policy["mode"] != mode:
        raise PolicyError("Policy mode does not match registry", details={"policy_mode": policy["mode"]})
    if policy["purpose"] != spec.PURPOSE:
        raise PolicyError("Policy purpose is not allowed")
    if policy["schema_version"] != spec.DTO_SCHEMA_VERSION:
        raise PolicyError("Policy schema version is not supported")
    if policy["intent_fields"] != {k: list(v) for k, v in spec.intent_fields(mode).items()}:
        raise PolicyError("Policy intent allowlist drifted from the contract")
    if policy["intent_required"] != {k: list(v) for k, v in spec.intent_required(mode).items()}:
        raise PolicyError("Policy required fields drifted from the contract")
    destinations = policy.get("destinations", [])
    if not isinstance(destinations, list) or not destinations:
        raise PolicyError("Policy must define at least one destination")
    for dest in destinations:
        if not isinstance(dest, dict) or not all(k in dest for k in ("id", "provider", "host", "path", "models")):
            raise PolicyError("Malformed destination definition")
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as exc:  # noqa: BLE001
        raise PolicyError("Outbound schema is invalid", details={"error": str(exc)}) from exc
    limits = policy.get("limits", {})
    if int(limits.get("max_dto_bytes", 0)) <= 0 or int(limits.get("max_dto_bytes", 0)) > 16384:
        raise PolicyError("max_dto_bytes is missing or out of range")
    if int(limits.get("disclosure_budget", {}).get("max_distinct_per_window", 0)) <= 0:
        raise PolicyError("disclosure budget is not configured")


def load_policy(policy_id: str, settings: Settings | None = None) -> PolicyBundle:
    settings = settings or get_settings()
    if policy_id not in ALLOWED_MODES:
        raise PolicyError("Unknown policy", details={"policy_id": policy_id})
    policy_path = settings.policy_path / f"{policy_id}.yaml"
    if not policy_path.is_file():
        raise PolicyError("Policy file is unavailable", details={"policy_id": policy_id})
    try:
        raw = yaml.safe_load(policy_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise PolicyError("Policy file could not be parsed", details={"policy_id": policy_id}) from exc
    if not isinstance(raw, dict):
        raise PolicyError("Policy file is malformed")
    schema_file = raw.get("schema_file")
    if not schema_file or "/" in str(schema_file) or ".." in str(schema_file):
        raise PolicyError("Policy schema file reference is invalid")
    schema_path = settings.schema_path / str(schema_file)
    if not schema_path.is_file():
        raise PolicyError("Policy schema is unavailable", details={"schema_file": schema_file})
    try:
        schema = yaml.safe_load(schema_path.read_text(encoding="utf-8")) if schema_path.suffix in {".yaml", ".yml"} else __import__("json").loads(schema_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise PolicyError("Policy schema could not be parsed", details={"schema_file": schema_file}) from exc
    if not isinstance(schema, dict):
        raise PolicyError("Policy schema is malformed")
    _validate_policy(raw, schema, policy_id)
    digest = compute_policy_digest(raw, schema)
    return PolicyBundle(
        policy_id=policy_id,
        policy_version=str(raw["policy_version"]),
        mode=str(raw["mode"]),
        purpose=str(raw["purpose"]),
        schema_version=str(raw["schema_version"]),
        schema_file=str(schema_file),
        schema=schema,
        policy=raw,
        digest=digest,
        path=str(policy_path),
    )


def load_policies(settings: Settings | None = None) -> dict[str, PolicyBundle]:
    settings = settings or get_settings()
    result: dict[str, PolicyBundle] = {}
    for mode in ALLOWED_MODES:
        try:
            result[mode] = load_policy(mode, settings)
        except PolicyError:
            # An unavailable optional policy must not take down local-only mode;
            # hybrid requests for that mode will fail closed via load_policy().
            continue
    return result


def effective_provider(settings: Settings) -> str:
    """Return the active provider name using fail-closed live gating.

    OpenRouter-specific allowlist/ZDR/key validation is enforced by the
    privacy gateway before any HTTP request.  Selection here deliberately does
    not require the OpenRouter key: the API/advisor process must be able to
    route to the OpenRouter destination without the key ever being injected
    into its environment.  A missing gateway key fails closed before egress.
    """
    if not settings.live_cloud_enabled:
        return "mock"
    if settings.cloud_provider == "deepseek" and bool(settings.deepseek_api_key):
        return "deepseek"
    if settings.cloud_provider == "openrouter":
        return "openrouter"
    return "mock"


def active_destination(settings: Settings, policy: PolicyBundle | None = None) -> dict[str, Any] | None:
    """Return the configured active destination for a policy (or None)."""
    provider = effective_provider(settings)
    destination_id = provider if provider in {"mock", "deepseek", "openrouter"} else "mock"
    if policy is None:
        return None
    return policy.destination(destination_id)


def provider_label(settings: Settings) -> str:
    provider = effective_provider(settings)
    if provider == "mock":
        return "mock/replay"
    if provider == "openrouter":
        return "OpenRouter (live)"
    return "DeepSeek (live)"
