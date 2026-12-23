"""Policy loading/digest/schema contract tests for the privacy gateway."""

from __future__ import annotations

import json
import shutil

import pytest
import yaml
from jsonschema import Draft202012Validator
from test_gateway_support import Harness, dto

from pvcfo.config import REPO_ROOT, Settings, reload_settings
from pvcfo.core.canonical import sha256_json
from pvcfo.gateway import store
from pvcfo.privacy import spec
from pvcfo.privacy.policy import (
    PolicyError,
    active_destination,
    compute_policy_digest,
    effective_provider,
    load_policies,
    load_policy,
)


def test_policy_files_load_digest_and_match_contract():
    settings = reload_settings()
    for mode in ("strict_hybrid", "controlled_hybrid"):
        bundle = load_policy(mode, settings)
        assert bundle.policy_id == mode
        assert bundle.mode == mode
        assert bundle.policy_version == "1.0.0"
        assert bundle.purpose == "financial_advisory"
        assert bundle.schema_version == "1.0"
        assert bundle.digest == compute_policy_digest(bundle.policy, bundle.schema)
        assert bundle.intent_fields() == {
            key: list(value) for key, value in spec.intent_fields(mode).items()
        }
        assert bundle.intent_required() == {
            key: list(value) for key, value in spec.intent_required(mode).items()
        }
        destinations = {item["id"]: item for item in bundle.destinations}
        assert set(destinations) == {"mock", "deepseek", "openrouter"}
        assert destinations["mock"]["host"] == "mock-provider.local"
        assert destinations["mock"]["path"] == "/v1/chat/completions"
        assert destinations["mock"]["models"] == ["mock-advisor-v1"]
        assert destinations["deepseek"]["host"] == "api.deepseek.com"
        assert destinations["deepseek"]["path"] == "/chat/completions"
        assert "deepseek-chat" in destinations["deepseek"]["models"]
        assert destinations["openrouter"]["host"] == "openrouter.ai"
        assert destinations["openrouter"]["path"] == "/chat/completions"
        assert "openai/gpt-4.1-mini" in destinations["openrouter"]["models"]
        limits = bundle.limits()
        assert limits["max_dto_bytes"] == 4096
        assert limits["disclosure_budget"] == {
            "max_distinct_per_window": 5,
            "window_hours": 24,
            "max_requests_per_window": 30,
        }
        assert limits["consent_ttl_seconds"] == 600
        assert limits["request_ttl_seconds"] == 300
        Draft202012Validator.check_schema(bundle.schema)
        # The schema file committed under schemas/ is the compiled contract.
        committed = json.loads(
            (settings.schema_path / f"outbound_{mode}.schema.json").read_text(encoding="utf-8")
        )
        assert committed == spec.outbound_dto_schema(mode)


def test_schema_files_match_spec_contract():
    settings = reload_settings()
    assert (
        json.loads(
            (settings.schema_path / "cloud_proposal.schema.json").read_text(encoding="utf-8")
        )
        == spec.cloud_proposal_schema()
    )
    Draft202012Validator.check_schema(spec.cloud_proposal_schema())


def test_unknown_policy_and_registry_loading():
    settings = reload_settings()
    with pytest.raises(PolicyError) as excinfo:
        load_policy("unknown_policy", settings)
    assert excinfo.value.code == "POLICY_UNAVAILABLE"
    with pytest.raises(PolicyError):
        load_policy("local_only", settings)
    policies = load_policies(settings)
    assert set(policies) == {"strict_hybrid", "controlled_hybrid"}


def test_policy_digest_binds_schema_changes():
    settings = reload_settings()
    bundle = load_policy("strict_hybrid", settings)
    changed_schema = {**bundle.schema, "title": "changed"}
    assert compute_policy_digest(bundle.policy, changed_schema) != bundle.digest
    changed_policy = {**bundle.policy, "title": "changed"}
    assert compute_policy_digest(changed_policy, bundle.schema) != bundle.digest
    assert bundle.digest == sha256_json({"policy": bundle.policy, "schema": bundle.schema})


def test_effective_provider_fail_closed_gating():
    assert effective_provider(Settings()) == "mock"
    assert (
        effective_provider(
            Settings(cloud_provider="deepseek", live_cloud_enabled=False, deepseek_api_key="sk-x")
        )
        == "mock"
    )
    assert (
        effective_provider(
            Settings(cloud_provider="deepseek", live_cloud_enabled=True, deepseek_api_key="")
        )
        == "mock"
    )
    assert (
        effective_provider(
            Settings(cloud_provider="deepseek", live_cloud_enabled=True, deepseek_api_key="sk-x")
        )
        == "deepseek"
    )
    mock_settings = Settings(cloud_provider="mock", live_cloud_enabled=True, deepseek_api_key="")
    policy = load_policy("strict_hybrid", mock_settings)
    active = active_destination(mock_settings, policy)
    assert active is not None and active["id"] == "mock"

    assert (
        effective_provider(
            Settings(
                cloud_provider="openrouter",
                live_cloud_enabled=False,
                openrouter_api_key="sk-or-x",
                cloud_model="openai/gpt-4.1-mini",
            )
        )
        == "mock"
    )
    assert (
        effective_provider(
            Settings(
                cloud_provider="openrouter",
                live_cloud_enabled=True,
                openrouter_api_key="",
                cloud_model="openai/gpt-4.1-mini",
            )
        )
        == "openrouter"
    )
    openrouter_settings = Settings(
        cloud_provider="openrouter",
        live_cloud_enabled=True,
        openrouter_api_key="sk-or-x",
        cloud_model="openai/gpt-4.1-mini",
    )
    assert effective_provider(openrouter_settings) == "openrouter"
    active = active_destination(openrouter_settings, policy)
    assert active is not None and active["id"] == "openrouter"


def test_compiled_outbound_schema_enforces_allowlists():
    settings = reload_settings()
    strict = load_policy("strict_hybrid", settings)
    validator = Draft202012Validator(strict.schema)
    valid = dto("goal_feasibility")
    assert list(validator.iter_errors(valid)) == []
    unknown = {**valid, "unexpected_extra": "x"}
    assert list(validator.iter_errors(unknown))
    extra_for_intent = {**valid, "debt_service_band": "none"}
    assert list(validator.iter_errors(extra_for_intent))
    invalid_enum = {**valid, "risk_profile": "aggressive"}
    assert list(validator.iter_errors(invalid_enum))


def test_policy_file_tamper_fails_closed_with_digest_mismatch(monkeypatch, tmp_path):
    copied = tmp_path / "policies_copy"
    shutil.copytree(REPO_ROOT / "policies", copied)
    with Harness(
        monkeypatch,
        tmp_path / "gateway",
        env={"PVC_FO_POLICY_DIR": str(copied)},
    ) as h:
        original = h.bundle("strict_hybrid")
        prepared = h.prepare(dto("goal_feasibility"))
        # Tamper a non-contractual policy field; the canonical digest changes.
        policy_path = copied / "strict_hybrid.yaml"
        raw = yaml.safe_load(policy_path.read_text(encoding="utf-8"))
        raw["title"] = "Tampered after consent"
        policy_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        tampered = h.bundle("strict_hybrid")
        assert tampered.digest != original.digest

        response = h.post_execute(prepared["request"])
        assert response.status_code == 200
        body = response.json()
        assert body["state"] == "DENIED"
        assert "POLICY_DIGEST_MISMATCH" in body["reasons"]
        assert body["provider_attempts"] == 0
        assert "proposal" not in body
        # The failed decision is still persisted and audited.
        detail = h.get_decision(prepared["request"]["run_id"])
        assert detail.status_code == 200
        assert detail.json()["decision"]["state"] == "DENIED"
        assert h.verify_audit().json()["valid"] is True
        store.reset_gateway_engines()
