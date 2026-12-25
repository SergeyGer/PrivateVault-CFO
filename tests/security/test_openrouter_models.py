"""PV-1301: read-only model/Azure availability verification."""

from __future__ import annotations

from scripts import verify_openrouter_models as v

ENV = {
    "OPENROUTER_API_KEY": "test-inference-key-for-model-verification",
    "PVC_FO_OPENROUTER_MODEL_ALLOWLIST": "openai/gpt-4.1-mini,openai/gpt-4.1-nano",
    "PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST": "azure",
    "PVC_FO_OPENROUTER_BASE_URL": "https://openrouter.ai/api/v1",
}


def _fetch(url: str, key: str | None, timeout: float):
    del key, timeout
    if url.endswith("/key"):
        return 200, {"data": {"label": "sk-or-v1-abc...xyz", "workspace_id": "ws-1", "usage": 1.0, "limit": 30}}
    if url.endswith("/models/user"):
        return 200, {"data": [
            {"id": "openai/gpt-4.1-mini", "canonical_slug": "openai/gpt-4.1-mini-2025-04-14"},
            {"id": "openai/gpt-4.1-nano", "canonical_slug": "openai/gpt-4.1-nano-2025-04-14"},
        ]}
    if url.endswith("/models"):
        return 200, {"data": [
            {"id": "openai/gpt-4.1-mini", "canonical_slug": "openai/gpt-4.1-mini-2025-04-14"},
            {"id": "openai/gpt-4.1-nano", "canonical_slug": "openai/gpt-4.1-nano-2025-04-14"},
            {"id": "openai/gpt-4.1-mini:batch", "canonical_slug": "openai/gpt-4.1-mini-2025-04-14"},
        ]}
    if url.endswith("/models/openai/gpt-4.1-mini/endpoints"):
        return 200, {"data": {"endpoints": [{"provider_name": "Azure", "tag": "azure", "status": 0, "uptime_last_30m": 100}]}}
    if url.endswith("/models/openai/gpt-4.1-nano/endpoints"):
        return 200, {"data": {"endpoints": [{"provider_name": "Azure", "tag": "azure", "status": 0, "uptime_last_30m": 100}]}}
    return 404, "not found"


def _owner():
    return {
        "claims": {"target_key": {"observed": {
            "fingerprint": v._fingerprint(ENV["OPENROUTER_API_KEY"]),
            "masked_label": "sk-or-v1-abc...xyz",
            "workspace_id": "ws-1",
        }}}
    }


def test_models_canonical_and_azure_pass() -> None:
    report = v.verify(ENV, owner_evidence=_owner(), fetch=_fetch)
    checks = report["checks"]
    assert report["verdict"] == "PASS"
    assert checks["models_user"]["returned"] == ["openai/gpt-4.1-mini", "openai/gpt-4.1-nano"]
    assert checks["models_user"]["exact_allowlist_match"] is True
    assert checks["canonical_mapping"]["status"] == "pass"
    assert checks["canonical_mapping"]["public_batch_variants_not_allowed"] == ["openai/gpt-4.1-mini:batch"]
    assert checks["canonical_mapping"]["batch_variants_in_key_allowlist"] == []
    assert checks["azure_provider_routes"]["status"] == "pass"
    assert checks["owner_target_match"]["status"] == "pass"


def test_batch_in_user_allowlist_fails() -> None:
    def fetch(url: str, key: str | None, timeout: float):
        if url.endswith("/models/user"):
            return 200, {"data": [
                {"id": "openai/gpt-4.1-mini:batch", "canonical_slug": "openai/gpt-4.1-mini-2025-04-14"},
                {"id": "openai/gpt-4.1-nano", "canonical_slug": "openai/gpt-4.1-nano-2025-04-14"},
            ]}
        return _fetch(url, key, timeout)

    report = v.verify(ENV, owner_evidence=_owner(), fetch=fetch)
    assert report["verdict"] == "FAIL"
    assert report["checks"]["models_user"]["status"] == "fail"
    assert report["checks"]["models_user"]["batch_or_alias_variants"] == ["openai/gpt-4.1-mini:batch"]
