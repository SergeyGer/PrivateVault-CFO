"""OpenRouter privacy verification: fail-closed app config and honest verdicts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from pvcfo.config import Settings
from pvcfo.gateway.provider import ProviderConfigurationError, resolve_openrouter_config

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from verify_openrouter_privacy import (  # noqa: E402
    APPROVED_MODELS,
    APPROVED_PROVIDERS,
    _app_request_checks,
    _effective_app_config,
    verify,
)

pytestmark = pytest.mark.security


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


def _key_info(zdr: bool = True, training_disabled: bool = True) -> dict:
    return {
        "data": {
            "label": "test-key",
            "workspace_id": "ws-test",
            "guardrails": [{"id": "gr-test"}],
            "data_policy": {
                "zdr_required": {
                    "anthropic": zdr,
                    "google": zdr,
                    "openai": zdr,
                    "other": zdr,
                    "xai": zdr,
                },
                "free_model_training_disabled": training_disabled,
                "paid_model_training_disabled": training_disabled,
            },
        }
    }


def _guardrails(zdr: bool = True, safety: bool = False, models=None, providers=None) -> dict:
    return {
        "data": {
            "guardrails": [
                {
                    "id": "gr-test",
                    "zdr": zdr,
                    "allow_safety_retention_google": safety,
                    "allow_safety_retention_other": safety,
                    "allowed_models": list(models or APPROVED_MODELS),
                    "allowed_providers": list(providers or APPROVED_PROVIDERS),
                    "prompt_logging": False,
                }
            ]
        }
    }


def _fetch(url: str, key: str, *, timeout: float = 20.0) -> dict:
    del timeout
    if url.endswith("/guardrails"):
        return {"ok": True, "status": 200, "payload": _guardrails(), "error": None}
    if url.endswith("/credits"):
        return {"ok": True, "status": 200, "payload": {"data": {"total_credits": 1}}, "error": None}
    if url.endswith("/key"):
        payload = _key_info()
        if key == "management-test-key":
            payload["data"]["is_management_key"] = True
        return {"ok": True, "status": 200, "payload": payload, "error": None}
    return {"ok": False, "status": 404, "payload": None, "error": "not found"}


def test_missing_management_key_is_never_a_pass() -> None:
    env = {"OPENROUTER_API_KEY": "sk-or-v1-test-secret-value"}
    report = verify(env, fetch=_fetch, app_env=_app_env(), app_env_source="test")
    assert report["verdict"] == "blocked"
    assert report["keys"]["management"]["present"] is False
    assert report["checks"]["non_management_key_info"]["status"] == "pass"
    serialized = json.dumps(report)
    assert "sk-or-v1-test-secret-value" not in serialized
    assert report["keys"]["non_management"]["fingerprint"].startswith("sha256:")


def test_observed_account_noncompliance_is_reported_as_fail() -> None:
    class _NonCompliantFetch:
        def __call__(self, url: str, key: str, *, timeout: float = 20.0) -> dict:
            del url, key, timeout
            return {"ok": True, "status": 200, "payload": _key_info(zdr=False), "error": None}

    report = verify(
        {"OPENROUTER_API_KEY": "sk-or-v1-test-secret-value"},
        fetch=_NonCompliantFetch(),
        app_env=_app_env(),
        app_env_source="test",
    )
    assert report["verdict"] == "fail"
    assert report["checks"]["zdr_required_all_groups"]["status"] == "fail"
    assert any("ZDR" in action for action in report["owner_actions"])


def test_compliant_management_payload_passes() -> None:
    env = {
        "OPENROUTER_API_KEY": "sk-or-v1-test-secret-value",
        "OPENROUTER_MANAGEMENT_KEY": "management-test-key",
    }
    report = verify(env, fetch=_fetch, app_env=_app_env(), app_env_source="test")
    assert report["verdict"] == "pass"
    assert report["checks"]["guardrails_assigned"]["status"] == "pass"
    assert report["checks"]["zdr_required_all_groups"]["status"] == "pass"
    assert report["checks"]["safety_retention_disabled"]["status"] == "pass"
    assert report["checks"]["allowlist_matches_app_config"]["status"] == "pass"
    assert report["checks"]["prompt_logging_disabled"]["status"] == "pass"
    serialized = json.dumps(report)
    assert "management-test-key" not in serialized
    assert "sk-or-v1-test-secret-value" not in serialized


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
