"""OpenRouter target-key privacy verification: scoped policies and honest verdicts."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import pytest

from pvcfo.config import Settings
from pvcfo.gateway.provider import ProviderConfigurationError, resolve_openrouter_config

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from verify_openrouter_privacy import (  # noqa: E402
    APPROVED_MODELS,
    APPROVED_PROVIDERS,
    DEFAULT_GUARDRAIL_NAME,
    RELEASE,
    _app_request_checks,
    _effective_app_config,
    _fingerprint,
    _select_relevant_guardrails,
    verify,
)

pytestmark = pytest.mark.security

TARGET_KEY = "sk-or-v1-test-secret-value"
MGMT_KEY = "management-test-key-value"
TARGET_LABEL = "sk-or-v1-test...e54"
WORKSPACE_ID = "11111111-2222-4333-8444-555555555555"
KEY_HASH = "a" * 64
OTHER_HASH = "b" * 64


def _app_env(**overrides: str) -> dict[str, str]:
    values = {
        "PVC_FO_CLOUD_PROVIDER": "openrouter",
        "PVC_FO_CLOUD_MODEL": "openai/gpt-4.1-mini",
        "PVC_FO_OPENROUTER_MODEL_ALLOWLIST": ",".join(APPROVED_MODELS),
        "PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST": ",".join(APPROVED_PROVIDERS),
        "PVC_FO_OPENROUTER_ZDR": "true",
        "PVC_FO_OPENROUTER_DATA_COLLECTION": "deny",
        "PVC_FO_OPENROUTER_PROMPT_LOGGING": "false",
        "PVC_FO_OPENROUTER_SAFETY_RETENTION": "false",
        "PVC_FO_OPENROUTER_STRUCTURED_OUTPUTS": "true",
        "PVC_FO_OPENROUTER_BASE_URL": "https://openrouter.ai/api/v1",
    }
    values.update(overrides)
    return values


def _key_info(
    zdr: bool = True,
    *,
    paid_training_disabled: bool = True,
    free_training_disabled: bool = False,
    label: str = TARGET_LABEL,
    workspace_id: str = WORKSPACE_ID,
) -> dict:
    return {
        "data": {
            "label": label,
            "workspace_id": workspace_id,
            "is_management_key": False,
            "is_provisioning_key": False,
            "creator_user_id": "user_test_creator",
            "organization_id": None,
            "allowed_data_regions": ["global"],
            "usage": 4.16545738,
            "usage_daily": 0,
            "usage_weekly": 4.16545738,
            "usage_monthly": 4.16545738,
            "limit": 30,
            "limit_reset": "weekly",
            "limit_remaining": 25.83454262,
            "budgets": [
                {
                    "scope": "key_limit",
                    "guardrail_id": None,
                    "limit_usd": 30,
                    "spend_usd": 4.16545738,
                    "remaining_usd": 25.83454262,
                    "reset_interval": "weekly",
                    "include_byok": False,
                }
            ],
            "effective_budget": {
                "scope": "key_limit",
                "guardrail_id": None,
                "limit_usd": 30,
                "spend_usd": 4.16545738,
                "remaining_usd": 25.83454262,
                "reset_interval": "weekly",
                "include_byok": False,
            },
            "data_policy": {
                "zdr_required": {
                    "anthropic": zdr,
                    "google": zdr,
                    "openai": zdr,
                    "other": zdr,
                    "xai": zdr,
                },
                "free_model_training_disabled": free_training_disabled,
                "paid_model_training_disabled": paid_training_disabled,
            },
        }
    }


def _guardrail_config(
    *,
    zdr: bool = True,
    safe: bool = False,
    models: list[str] | None = None,
    providers: list[str] | None = None,
    training: bool = False,
    publication: bool = False,
) -> dict:
    """Return config where ``safe``/``training``/``publication`` True means permissive."""

    return {
        "allowed_models": list(models or APPROVED_MODELS),
        "allowed_providers": list(providers or APPROVED_PROVIDERS),
        "enforce_zdr_anthropic": zdr,
        "enforce_zdr_openai": zdr,
        "enforce_zdr_google": zdr,
        "enforce_zdr_xai": zdr,
        "enforce_zdr_other": zdr,
        "allow_safety_retention_google": safe,
        "allow_safety_retention_openai": safe,
        "allow_safety_retention_other": safe,
        "enable_paid_model_training": training,
        "enable_free_model_training": training,
        "enable_free_model_publication": publication,
    }


def _policy(
    guardrail_id: str,
    name: str,
    *,
    assigned_hashes: list[str] | None = None,
    workspace_default: bool = False,
    config: dict | None = None,
    include_assignments: bool = False,
) -> dict:
    payload: dict = {
        "id": guardrail_id,
        "name": name,
        "policy_type": "model_availability",
        "workspace_id": WORKSPACE_ID,
        "is_workspace_default": workspace_default,
        "api_key_count": len(assigned_hashes or []),
        "config": config or _guardrail_config(),
    }
    if include_assignments:
        payload["api_key_hashes"] = list(assigned_hashes or [])
    return payload


def _target_keys() -> dict:
    return {
        "data": [
            {
                "hash": KEY_HASH,
                "label": TARGET_LABEL,
                "name": "PrivateVault CFO",
                "workspace_id": WORKSPACE_ID,
                "usage": 4.16545738,
                "limit": 30,
                "limit_reset": "weekly",
            },
            {
                "hash": OTHER_HASH,
                "label": "sk-or-v1-other...999",
                "name": "Other project",
                "workspace_id": WORKSPACE_ID,
                "usage": 1.0,
                "limit": 100,
                "limit_reset": "monthly",
            },
        ]
    }


class _RoutingFetch:
    """Small deterministic stand-in for the OpenRouter read-only routes."""

    def __init__(
        self,
        *,
        key_info: dict | None = None,
        policies: list[dict] | None = None,
        legacy_guardrails: list[dict] | None = None,
        legacy_assignments: list[dict] | None = None,
        keys: dict | None = None,
    ) -> None:
        self.key_info = key_info or _key_info()
        self.policies = list(policies or [])
        self.legacy_guardrails = list(legacy_guardrails or [])
        self.legacy_assignments = list(legacy_assignments or [])
        self.keys = keys or _target_keys()
        self.recorded: list[str] = []

    def __call__(self, url: str, key: str, *, timeout: float = 20.0) -> dict:
        del timeout
        self.recorded.append(url)
        parsed = urlparse(url)
        path = parsed.path
        if path.endswith("/key"):
            if key == TARGET_KEY:
                return {"ok": True, "status": 200, "payload": self.key_info, "error": None}
            return {"ok": False, "status": 401, "payload": None, "error": "HTTP 401"}
        if path.endswith("/keys"):
            return {"ok": True, "status": 200, "payload": self.keys, "error": None}
        if path.endswith("/guardrails/policies/model-availability"):
            return {
                "ok": True,
                "status": 200,
                "payload": {"data": self.policies, "total_count": len(self.policies)},
                "error": None,
            }
        if "/guardrails/policies/model-availability/" in path:
            policy_id = path.rsplit("/", 1)[-1]
            for item in self.policies:
                if str(item.get("id")) == policy_id:
                    detail = dict(item)
                    detail["api_key_hashes"] = list(item.get("api_key_hashes", []))
                    return {"ok": True, "status": 200, "payload": {"data": detail}, "error": None}
            return {"ok": False, "status": 404, "payload": None, "error": "HTTP 404"}
        if path.endswith("/guardrails/assignments/keys"):
            return {
                "ok": True,
                "status": 200,
                "payload": {"data": self.legacy_assignments},
                "error": None,
            }
        if path.endswith("/guardrails"):
            return {
                "ok": True,
                "status": 200,
                "payload": {"data": self.legacy_guardrails},
                "error": None,
            }
        return {"ok": False, "status": 404, "payload": None, "error": "not found"}


def _key_only_fetch(payload: dict) -> _RoutingFetch:
    fetch = _RoutingFetch(key_info=payload, policies=[], legacy_guardrails=[], legacy_assignments=[])
    fetch.keys = {"data": []}
    return fetch


def _owner_evidence(**overrides: object) -> dict:
    payload: dict = {
        "schema_version": "2.0",
        "release": RELEASE,
        "attested_by": "owner",
        "attested_at": datetime.now(UTC).isoformat(),
        "source": "OpenRouter dashboard manual verification",
        "sanitized": True,
        "claims": {
            "target_key": {
                "status": "pass",
                "evidence": "Sanitized API key detail screenshot",
                "observed": {
                    "fingerprint": _fingerprint(TARGET_KEY),
                    "masked_label": TARGET_LABEL,
                    "workspace_id": WORKSPACE_ID,
                    "is_management_key": False,
                },
            },
            "guardrail": {
                "status": "pass",
                "evidence": "Workspace Guardrails > Assignments screenshot",
                "observed": {
                    "name": DEFAULT_GUARDRAIL_NAME,
                    "workspace_id": WORKSPACE_ID,
                    "assigned_to_target_key": True,
                    "is_workspace_default": False,
                    "assignment_method": "API key assignment",
                },
            },
            "workspace": {
                "status": "pass",
                "evidence": "Default workspace Guardrails page; global privacy untouched",
                "observed": {
                    "workspace_id": WORKSPACE_ID,
                    "guardrail_scope": "api_key",
                    "account_global_privacy_changed": False,
                },
            },
            "effective_zdr": {
                "status": "pass",
                "evidence": "GET /key shows ZDR required for all five groups",
                "observed": {
                    "zdr_required": {
                        "anthropic": True,
                        "openai": True,
                        "google": True,
                        "xai": True,
                        "other": True,
                    }
                },
            },
            "safety_retention": {
                "status": "pass",
                "evidence": "Guardrail: Safety Retention ZDR only",
                "observed": {
                    "allow_safety_retention_google": False,
                    "allow_safety_retention_other": False,
                    "allow_safety_retention_openai": False,
                },
            },
            "prompt_logging": {
                "status": "pass",
                "evidence": "Observability input/output logging off; 1% discount off; no Broadcast forwarding",
                "observed": {
                    "private_input_output_logging": False,
                    "openrouter_use_of_inputs_outputs": False,
                    "broadcast_forwarding_enabled": False,
                },
            },
            "prompt_publication": {
                "status": "pass",
                "evidence": "Guardrail disables free-model prompt publication",
                "observed": {"enable_free_model_publication": False},
            },
            "allowlist": {
                "status": "pass",
                "evidence": "Guardrail model/provider allowlist screenshot",
                "observed": {
                    "allowed_models": list(APPROVED_MODELS),
                    "allowed_providers": list(APPROVED_PROVIDERS),
                },
            },
            "fallback": {
                "status": "pass",
                "evidence": "Gateway request config and guardrail show no fallback",
                "observed": {"allow_fallbacks": False, "zdr": True, "data_collection": "deny"},
            },
            "training": {
                "status": "pass",
                "evidence": "Guardrail disables paid and free training",
                "observed": {
                    "enable_paid_model_training": False,
                    "enable_free_model_training": False,
                },
            },
            "key_exclusivity": {
                "status": "pass",
                "evidence": "Owner attests only PrivateVault CFO uses this key; residual reviewed",
                "observed": {
                    "exclusive_to_privatevault_cfo": True,
                    "other_consumers": [],
                    "account_shared_with_other_projects": True,
                    "other_projects_use_separate_keys": True,
                    "usage_residual_reviewed": True,
                },
            },
            "inheritance": {
                "status": "pass",
                "evidence": "Account privacy shared and unchanged; key guardrail adds stricter controls",
                "observed": {
                    "account_zdr_required": {
                        "anthropic": False,
                        "openai": False,
                        "google": False,
                        "xai": False,
                        "other": False,
                    },
                    "guardrail_zdr_required": {
                        "anthropic": True,
                        "openai": True,
                        "google": True,
                        "xai": True,
                        "other": True,
                    },
                    "effective_zdr_required": {
                        "anthropic": True,
                        "openai": True,
                        "google": True,
                        "xai": True,
                        "other": True,
                    },
                    "account_allow_safety_retention_google": True,
                    "account_allow_safety_retention_other": True,
                    "guardrail_allow_safety_retention_google": False,
                    "guardrail_allow_safety_retention_other": False,
                    "effective_allow_safety_retention_google": False,
                    "effective_allow_safety_retention_other": False,
                    "rule": "ZDR is OR across layers; Safety Retention is strictest-wins",
                    "reasoning": (
                        "The account is shared and its privacy settings are unchanged. The dedicated "
                        "PrivateVault CFO guardrail enforces ZDR for all groups and excludes Safety "
                        "Retention for this key, so the key-specific effective policy is stricter."
                    ),
                },
            },
        },
        "attachments": [
            {"path": "owner-guardrail-assignment.png", "sha256": "sha256:test", "sanitized": True}
        ],
    }
    payload.update(overrides)
    return payload


def _management_env() -> dict[str, str]:
    return {"OPENROUTER_API_KEY": TARGET_KEY, "OPENROUTER_MANAGEMENT_KEY": MGMT_KEY}


def _pv_guardrail(**config_overrides: object) -> dict:
    config = _guardrail_config()
    config.update(config_overrides)
    return _policy(
        "gr-pv",
        DEFAULT_GUARDRAIL_NAME,
        assigned_hashes=[KEY_HASH],
        config=config,
        include_assignments=True,
    )


def _unrelated_guardrail() -> dict:
    return _policy(
        "gr-other",
        "Other Project",
        assigned_hashes=[OTHER_HASH],
        config=_guardrail_config(
            zdr=False,
            safe=True,
            models=["openai/gpt-4o"],
            providers=["openai"],
            training=True,
            publication=True,
        ),
        include_assignments=True,
    )


def _unrelated_default() -> dict:
    return _policy(
        "gr-default-other",
        "Other Project workspace default",
        assigned_hashes=[],
        workspace_default=True,
        config=_guardrail_config(
            zdr=False,
            safe=True,
            models=["openai/gpt-4o"],
            providers=["openai"],
            training=True,
            publication=True,
        ),
        include_assignments=True,
    )


def test_current_effective_zdr_false_is_blocked_observed_noncompliance() -> None:
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info(zdr=False)),
        app_env=_app_env(),
        app_env_source="test",
    )
    assert report["verdict"] == "blocked"
    assert report["verdict_class"] == "observed_noncompliance"
    assert report["pv1202_status"] == "BLOCKED"
    assert report["checks"]["zdr_required_all_groups"]["status"] == "fail"
    assert "zdr_required_all_groups" in report["observed_noncompliance"]
    assert "guardrails_assigned" in report["unverified_checks"]
    assert report["guarantee_scope"]["account_wide_zdr_claimed"] is False
    assert all("PASS" not in action for action in report["owner_actions"])
    serialized = json.dumps(report)
    assert TARGET_KEY not in serialized
    assert report["target_key"]["masked_label"] == TARGET_LABEL
    assert report["target_key"]["workspace_id"] == WORKSPACE_ID
    assert report["key_scope"]["value"] == "inference_api_key"


def test_target_key_effective_zdr_true_still_blocked_without_owner_checks() -> None:
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info(zdr=True)),
        app_env=_app_env(),
        app_env_source="test",
    )
    assert report["verdict"] == "blocked"
    assert report["verdict_class"] == "unverified"
    assert report["pv1202_status"] == "BLOCKED"
    assert report["checks"]["zdr_required_all_groups"]["status"] == "pass"
    assert {
        "guardrails_assigned",
        "guardrail_scope",
        "workspace_scope",
        "safety_retention_disabled",
        "training_disabled",
        "prompt_publication_disabled",
        "prompt_logging_disabled",
        "allowlist_matches_app_config",
        "effective_policy_inheritance",
        "key_exclusivity",
    } <= set(report["unverified_checks"])
    assert report["observed_noncompliance"] == []


def test_target_key_guardrail_selection_excludes_unrelated_projects() -> None:
    report = verify(
        _management_env(),
        fetch=_RoutingFetch(
            policies=[_pv_guardrail(), _unrelated_guardrail(), _unrelated_default()]
        ),
        app_env=_app_env(),
        app_env_source="test",
    )
    resolution = report["guardrail_resolution"]
    assert resolution["selected"] == [DEFAULT_GUARDRAIL_NAME]
    ignored_names = {item["name"] for item in resolution["ignored"]}
    assert {"Other Project", "Other Project workspace default"} <= ignored_names
    assert report["checks"]["guardrails_assigned"]["status"] == "pass"
    assert report["checks"]["guardrail_scope"]["status"] == "pass"
    assert report["checks"]["safety_retention_disabled"]["status"] == "pass"
    assert report["checks"]["allowlist_matches_app_config"]["status"] == "pass"
    assert report["checks"]["training_disabled"]["status"] == "pass"
    assert report["checks"]["prompt_publication_disabled"]["status"] == "pass"
    assert report["checks"]["zdr_required_all_groups"]["status"] == "pass"
    assert report["verdict"] == "blocked"
    assert report["pv1202_status"] == "BLOCKED"
    assert "Other Project" not in json.dumps(report["policy_layers"]["guardrail"]["effective_values"])


def test_workspace_default_named_for_project_is_not_key_specific() -> None:
    policy = _pv_guardrail()
    policy["is_workspace_default"] = True
    policy["api_key_hashes"] = []
    report = verify(
        _management_env(),
        fetch=_RoutingFetch(policies=[policy, _unrelated_guardrail(), _unrelated_default()]),
        app_env=_app_env(),
        app_env_source="test",
    )
    assert report["checks"]["guardrails_assigned"]["status"] == "pass"
    assert report["checks"]["guardrail_scope"]["status"] == "fail"
    assert "workspace default" in report["checks"]["guardrail_scope"]["reason"]
    assert report["verdict"] == "blocked"
    assert report["pv1202_status"] == "BLOCKED"


def test_unrelated_guardrails_with_other_provider_do_not_cause_false_fail() -> None:
    report = verify(
        _management_env(),
        fetch=_RoutingFetch(policies=[_pv_guardrail(), _unrelated_guardrail(), _unrelated_default()]),
        app_env=_app_env(),
        app_env_source="test",
    )
    # If the unrelated allowlist/provider or Safety Retention flags had been
    # aggregated, these checks would be fail.
    assert report["checks"]["allowlist_matches_app_config"]["status"] == "pass"
    assert report["checks"]["safety_retention_disabled"]["status"] == "pass"
    assert report["checks"]["guardrails_assigned"]["status"] == "pass"


def test_named_workspace_default_is_selected_but_unrelated_default_is_ignored() -> None:
    selection = _select_relevant_guardrails(
        [
            {
                "id": "gr-pv-default",
                "name": DEFAULT_GUARDRAIL_NAME,
                "workspace_id": WORKSPACE_ID,
                "is_workspace_default": True,
                "api_key_hashes": [],
                "config": _guardrail_config(),
            },
            {
                "id": "gr-other-default",
                "name": "Other project default",
                "workspace_id": WORKSPACE_ID,
                "is_workspace_default": True,
                "api_key_hashes": [],
                "config": _guardrail_config(zdr=False, safe=True),
            },
        ],
        [],
        None,
        workspace_id=WORKSPACE_ID,
        guardrail_name=DEFAULT_GUARDRAIL_NAME,
        target_key_hash=KEY_HASH,
        target_masked_label=TARGET_LABEL,
    )
    assert [item["name"] for item in selection["selected"]] == [DEFAULT_GUARDRAIL_NAME]
    assert all(item["name"] != "Other project default" for item in selection["selected"])
    ignored = {item["name"]: item["selection_reason"] for item in selection["ignored"]}
    assert ignored["Other project default"] == "unrelated_workspace_default_ignored"


def test_legacy_guardrail_selection_by_key_hash_or_label() -> None:
    legacy = {
        "id": "gr-legacy",
        "name": DEFAULT_GUARDRAIL_NAME,
        "workspace_id": WORKSPACE_ID,
        "config": _guardrail_config(),
        "api_key_hashes": None,
    }
    select_by_hash = _select_relevant_guardrails(
        [],
        [legacy],
        [{"guardrail_id": "gr-legacy", "key_hash": KEY_HASH, "key_label": TARGET_LABEL}],
        workspace_id=WORKSPACE_ID,
        guardrail_name=DEFAULT_GUARDRAIL_NAME,
        target_key_hash=KEY_HASH,
        target_masked_label=None,
    )
    assert [item["id"] for item in select_by_hash["selected"]] == ["gr-legacy"]
    select_by_label = _select_relevant_guardrails(
        [],
        [legacy],
        [{"guardrail_id": "gr-legacy", "key_hash": OTHER_HASH, "key_label": TARGET_LABEL}],
        workspace_id=WORKSPACE_ID,
        guardrail_name=DEFAULT_GUARDRAIL_NAME,
        target_key_hash=None,
        target_masked_label=TARGET_LABEL,
    )
    assert [item["id"] for item in select_by_label["selected"]] == ["gr-legacy"]


def test_strictest_wins_owner_evidence_and_owner_checks_are_labeled() -> None:
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info(zdr=True)),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=_owner_evidence(),
        owner_evidence_source="test-owner-evidence.json",
        owner_evidence_sha256="sha256:test",
    )
    assert report["owner_evidence"]["valid"] is True
    assert report["checks"]["zdr_required_all_groups"]["status"] == "pass"
    assert report["checks"]["effective_policy_inheritance"]["status"] == "owner_attested"
    assert report["checks"]["effective_policy_inheritance"]["verification"] == "owner_attested"
    assert report["checks"]["safety_retention_disabled"]["status"] == "owner_attested"
    assert report["checks"]["prompt_logging_disabled"]["status"] == "owner_attested"
    assert report["checks"]["key_exclusivity"]["status"] == "owner_attested"
    assert report["checks"]["guardrails_assigned"]["status"] == "owner_attested"
    assert report["checks"]["guardrail_scope"]["status"] == "owner_attested"
    assert report["pv1202_status"] == "READY_FOR_CLOSURE"
    assert report["verdict"] == "ready_for_closure"
    assert report["verdict_class"] == "owner_attested_ready"
    assert "verified" not in {
        report["checks"]["prompt_logging_disabled"]["status"],
        report["checks"]["key_exclusivity"]["status"],
    }
    assert report["key_exclusivity"]["assessment"] == "owner_attested"
    assert report["key_exclusivity"]["owner_claim"]["observed"]["exclusive_to_privatevault_cfo"] is True
    assert report["guarantee_scope"]["account_wide_zdr_claimed"] is False
    assert "No account-wide ZDR claim" in report["guarantee_scope"]["statement"]
    assert TARGET_KEY not in json.dumps(report)
    assert MGMT_KEY not in json.dumps(report)


def test_guardrail_must_itself_enforce_zdr_even_when_target_key_effective_flags_are_true() -> None:
    policy = _policy(
        "gr-pv",
        DEFAULT_GUARDRAIL_NAME,
        assigned_hashes=[KEY_HASH],
        config=_guardrail_config(zdr=False),
        include_assignments=True,
    )
    report = verify(
        _management_env(),
        fetch=_RoutingFetch(policies=[policy]),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=_owner_evidence(),
        owner_evidence_source="test-owner-evidence.json",
    )
    assert report["checks"]["zdr_required_all_groups"]["status"] == "pass"
    assert report["checks"]["guardrail_zdr_required"]["status"] == "fail"
    assert report["checks"]["effective_policy_inheritance"]["status"] == "blocked"
    assert report["pv1202_status"] == "BLOCKED"
    assert report["verdict"] == "blocked"
    assert "guardrail ZDR" in "\n".join(report["owner_evidence"]["conflicts"])


def test_owner_effective_zdr_cannot_override_target_key_failure() -> None:
    report = verify(
        _management_env(),
        fetch=_RoutingFetch(key_info=_key_info(zdr=False), policies=[_pv_guardrail()]),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=_owner_evidence(),
        owner_evidence_source="test-owner-evidence.json",
    )
    assert report["checks"]["zdr_required_all_groups"]["status"] == "fail"
    assert report["pv1202_status"] == "BLOCKED"
    assert report["verdict"] == "blocked"
    assert report["verdict_class"] == "observed_noncompliance"
    conflicts = "\n".join(report["owner_evidence"]["conflicts"])
    assert "zdr_required_all_groups" in conflicts or "effective_zdr" in conflicts
    assert "inheritance" in conflicts
    assert report["owner_evidence"]["valid"] is True


def test_creation_of_guardrail_without_assignment_is_not_confirmed_by_owner_claim() -> None:
    # A complete API inventory with no relevant guardrail is definitive absence:
    # an owner claim must not turn it into a pass.
    fetch = _RoutingFetch(policies=[_unrelated_guardrail()])
    report = verify(
        _management_env(),
        fetch=fetch,
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=_owner_evidence(),
        owner_evidence_source="test-owner-evidence.json",
    )
    assert report["checks"]["guardrails_assigned"]["status"] == "blocked"
    assert report["checks"]["guardrails_assigned"]["owner_evidence_allowed"] is False
    assert report["checks"]["guardrail_scope"]["status"] == "blocked"
    assert report["pv1202_status"] == "BLOCKED"
    assert "API inventory is complete" in "\n".join(report["owner_evidence"]["conflicts"])
    assert report["management_api"]["per_key_assignment_get_called"] is False


def test_owner_evidence_template_is_not_a_blanket_pass() -> None:
    # A blank/pending owner sheet must never be accepted as an attestation.
    # The public working template was removed from the tree to minimize
    # operational identifiers; this in-memory sheet models the old blank form.
    template = {
        "schema_version": "2.0",
        "release": "v1.0.0-rc.4",
        "sanitized": True,
        "attested_by": None,
        "attested_at": None,
        "source": "blank template",
        "claims": {
            "target_key": {
                "status": "pending",
                "evidence": "blank owner sheet",
                "observed": {
                    "fingerprint": _fingerprint(TARGET_KEY),
                    "masked_label": TARGET_LABEL,
                    "workspace_id": WORKSPACE_ID,
                    "is_management_key": False,
                },
            }
        },
    }
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=template,
    )
    assert report["owner_evidence"]["valid"] is False
    assert report["pv1202_status"] == "BLOCKED"
    assert any("claim target_key status" in issue for issue in report["owner_evidence"]["issues"])


def test_owner_evidence_rejects_secret_and_target_mismatch() -> None:
    evidence = _owner_evidence()
    evidence["claims"]["guardrail"]["evidence"] = f"screenshot included {TARGET_KEY}"
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=evidence,
        owner_evidence_source="test",
    )
    assert report["owner_evidence"]["valid"] is False
    assert report["pv1202_status"] == "BLOCKED"
    assert any("OPENROUTER_API_KEY" in issue for issue in report["owner_evidence"]["issues"])
    assert TARGET_KEY not in json.dumps(report)

    mismatch = _owner_evidence()
    mismatch["claims"]["target_key"]["observed"]["fingerprint"] = "sha256:0000000000000000"
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=mismatch,
        owner_evidence_source="test",
    )
    assert report["owner_evidence"]["valid"] is False
    assert any("fingerprint" in issue for issue in report["owner_evidence"]["issues"])
    assert report["pv1202_status"] == "BLOCKED"


def test_owner_evidence_requires_all_claims_freshness_and_sanitization() -> None:
    missing = _owner_evidence()
    missing["claims"].pop("key_exclusivity")
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=missing,
    )
    assert report["owner_evidence"]["valid"] is False
    assert any("missing required claims" in issue for issue in report["owner_evidence"]["issues"])

    stale = _owner_evidence(attested_at=(datetime.now(UTC) - timedelta(days=31)).isoformat())
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=stale,
    )
    assert report["owner_evidence"]["valid"] is False
    assert any("older than 30 days" in issue for issue in report["owner_evidence"]["issues"])

    unsanitized = _owner_evidence(sanitized=False)
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=unsanitized,
    )
    assert report["owner_evidence"]["valid"] is False
    assert any("sanitized" in issue for issue in report["owner_evidence"]["issues"])


def test_owner_evidence_noncompliance_is_reported_as_fail() -> None:
    evidence = _owner_evidence()
    evidence["claims"]["safety_retention"]["observed"]["allow_safety_retention_google"] = True
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=evidence,
        owner_evidence_sha256="sha256:test",
    )
    assert report["checks"]["safety_retention_disabled"]["status"] == "fail"
    assert report["pv1202_status"] == "BLOCKED"
    assert "safety_retention_disabled" in report["observed_noncompliance"]


def test_owner_evidence_inheritance_must_follow_strictest_wins() -> None:
    evidence = _owner_evidence()
    evidence["claims"]["inheritance"]["observed"]["effective_zdr_required"]["openai"] = False
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        owner_evidence=evidence,
        owner_evidence_sha256="sha256:test",
    )
    assert report["checks"]["effective_policy_inheritance"]["status"] == "fail"
    assert report["pv1202_status"] == "BLOCKED"


def test_key_identity_pins_fail_closed() -> None:
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        workspace_id="00000000-0000-0000-0000-000000000000",
    )
    assert report["checks"]["target_key_identity"]["status"] == "fail"
    assert "workspace" in report["checks"]["target_key_identity"]["reason"]
    assert report["pv1202_status"] == "BLOCKED"

    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
        key_fingerprint="sha256:0000000000000000",
    )
    assert report["checks"]["target_key_identity"]["status"] == "fail"


def test_management_read_path_avoids_billing_and_per_key_assignment_get() -> None:
    fetch = _RoutingFetch(policies=[_pv_guardrail()])
    verify(
        _management_env(),
        fetch=fetch,
        app_env=_app_env(),
        app_env_source="test",
    )
    joined = "\n".join(fetch.recorded)
    assert "/credits" not in joined
    assert "/guardrails/policies/assignments/api-keys/" not in joined
    assert "/guardrails/assignments/keys" in joined
    assert "/guardrails/policies/model-availability" in joined


def test_usage_reconciliation_records_no_new_spend_and_residual() -> None:
    report = verify(
        {"OPENROUTER_API_KEY": TARGET_KEY},
        fetch=_key_only_fetch(_key_info()),
        app_env=_app_env(),
        app_env_source="test",
    )
    usage = report["key_exclusivity"]["usage_reconciliation"]
    assert usage["current_key_usage_usd"] == "4.16545738"
    assert usage["delta_since_rc3_recorded_usage_usd"] == "0.00000000"
    assert usage["no_additional_target_key_spend_since_rc3"] is True
    assert usage["no_spend_observed_in_current_utc_day"] is True
    assert usage["unexplained_residual_usd"] in {"0.0125251", 0.0125251}
    assert report["key_exclusivity"]["runtime_evidence"] is None
    assert report["key_exclusivity"]["assessment"] == "not_proven_owner_attestation_required"


@pytest.mark.parametrize(
    "override",
    [
        {"openrouter_zdr": False},
        {"openrouter_data_collection": "allow"},
        {"openrouter_safety_retention": True},
        {"openrouter_model_allowlist": "openai/gpt-4.1-mini"},
        {"openrouter_provider_allowlist": "google"},
    ],
)
def test_app_request_config_fails_closed(override: dict[str, object]) -> None:
    app_env = _app_env()
    app_config = _effective_app_config({}, app_env, "test")
    app_config.update(override)
    check = _app_request_checks(app_config)
    assert check["status"] == "fail"


def test_gateway_resolver_rejects_unsafe_openrouter_settings() -> None:
    base = {
        "cloud_provider": "openrouter",
        "cloud_model": "openai/gpt-4.1-mini",
        "openrouter_model_allowlist": ",".join(APPROVED_MODELS),
        "openrouter_provider_allowlist": ",".join(APPROVED_PROVIDERS),
        "openrouter_zdr": True,
        "openrouter_data_collection": "deny",
        "openrouter_prompt_logging": False,
        "openrouter_safety_retention": False,
    }
    resolve_openrouter_config(Settings(_env_file=None, **base))
    for unsafe in (
        {"openrouter_zdr": False},
        {"openrouter_data_collection": "allow"},
        {"openrouter_safety_retention": True},
        {"openrouter_provider_allowlist": "google"},
        {"openrouter_provider_allowlist": "google-vertex"},
        {"openrouter_provider_allowlist": ""},
    ):
        with pytest.raises(ProviderConfigurationError):
            resolve_openrouter_config(Settings(_env_file=None, **{**base, **unsafe}))
