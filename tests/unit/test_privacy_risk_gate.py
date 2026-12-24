"""PV-1203 high-risk disclosure gate unit tests (AC-10)."""

from __future__ import annotations

import copy
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from pvcfo.core.canonical import sha256_json
from pvcfo.gateway import store as gateway_store
from pvcfo.privacy import risk as risk_gate
from pvcfo.privacy.compiler import compile_outbound
from tests.helpers import make_snapshot
from tests.risk_test_support import (
    FixedClock,
    compile_entry,
    execute_entry,
    goal,
)

CLOCK_START = datetime(2026, 12, 24, 16, 0, 0)
ROOT = Path(__file__).resolve().parents[2]


def _service_clock():
    return FixedClock(CLOCK_START)


def test_thresholds_are_frozen_and_tamper_fails_closed(tmp_path):
    thresholds = risk_gate.load_risk_thresholds()
    assert thresholds.version
    assert thresholds.frozen_at
    config = json.loads(risk_gate.DEFAULT_RISK_THRESHOLDS_PATH.read_text(encoding="utf-8"))
    raw = copy.deepcopy(config)
    raw["thresholds"]["known_anchor"]["max_error_pp"] = 99.0
    tampered = tmp_path / "tampered.json"
    tampered.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(risk_gate.RiskConfigurationError):
        risk_gate.load_risk_thresholds(tampered)


def test_compiler_marks_known_anchor_risk_without_coarsening_dto(settings):
    snapshot = make_snapshot(
        liquid_minor=2_000_000,
        income_minor=500_000,
        expenses_minor=450_000,
        holdings_minor=0,
        goals=[goal(1_000_000, 0.45)],
        risk_profile="balanced",
    )
    compiled = compile_outbound(snapshot, "goal_feasibility", mode="strict_hybrid", settings=settings)
    assert not compiled.local_only_required
    assert compiled.features is not None
    assert risk_gate.RISK_UNKNOWN_ANCHOR in compiled.risk_classes
    assert compiled.risk and compiled.risk["flagged"] is True
    assert compiled.risk_context and compiled.risk_context.get("signature")
    # The gate attaches evidence; it never silently coarsens the DTO.
    assert compiled.features["goal_share_band"] == "40_to_50_pct"
    assert compiled.features["net_savings_band"] == "positive_low"


def test_gateway_denies_known_anchor_with_audit_and_no_budget_use(settings):
    clock = _service_clock()
    snapshot = make_snapshot(
        liquid_minor=2_000_000,
        income_minor=500_000,
        expenses_minor=450_000,
        holdings_minor=0,
        goals=[goal(1_000_000, 0.45)],
        risk_profile="balanced",
    )
    entry = compile_entry(settings, snapshot, "goal_feasibility", params={"horizon_months": 6})
    result = execute_entry(settings, clock, entry, run_id="risk-known-anchor")
    response = result["response"]
    stored = result["stored"]
    assert response["state"] == "DENIED"
    assert "RISK_KNOWN_ANCHOR_RECONSTRUCTION" in response["reasons"]
    assert response["provider_attempts"] == 0
    assert response["disclosure"]["distinct_used"] == 0
    assert stored["state"] == "DENIED"
    assert "RISK_KNOWN_ANCHOR_RECONSTRUCTION" in stored["reasons"]
    assert stored["detail"]["risk"]["classes"]
    assert result["service"].verify_audit()["valid"] is True
    gateway_store.reset_gateway_engines()


def test_gateway_denies_narrow_band_anchor_combo(settings):
    clock = _service_clock()
    snapshot = make_snapshot(
        income_minor=420_000,
        expenses_minor=300_000,
        liquid_minor=40_000,
        holdings_minor=3_920_000,
        non_base_assets_minor=40_000,
        extra_assets_minor=40_000,
        risk_profile="balanced",
    )
    entry = compile_entry(
        settings,
        snapshot,
        "fx_exposure",
        mode="controlled_hybrid",
        params={"horizon_months": 6},
    )
    assert risk_gate.RISK_NARROW_COMBO in entry["compiled"].risk_classes
    result = execute_entry(settings, clock, entry, run_id="risk-narrow-combo")
    assert result["response"]["state"] == "DENIED"
    assert "RISK_NARROW_BAND_ANCHOR_COMBO" in result["response"]["reasons"]
    assert result["response"]["provider_attempts"] == 0
    gateway_store.reset_gateway_engines()


def test_gateway_allows_ordinary_dto_with_signed_context(settings):
    clock = _service_clock()
    snapshot = make_snapshot(
        holdings_minor=1_000_000,
        goals=[goal(1_000_000, 0.68)],
        risk_profile="balanced",
    )
    entry = compile_entry(settings, snapshot, "goal_feasibility", params={"horizon_months": 6})
    assert entry["compiled"].risk_classes == []
    result = execute_entry(settings, clock, entry, run_id="risk-ordinary")
    response = result["response"]
    assert response["state"] == "RESPONSE_VALIDATED"
    assert response["reasons"] == []
    assert response["disclosure"]["distinct_used"] == 1
    assert response["provider_attempts"] == 1
    gateway_store.reset_gateway_engines()


def test_tampered_risk_context_fails_closed(settings):
    clock = _service_clock()
    snapshot = make_snapshot(
        holdings_minor=1_000_000,
        goals=[goal(1_000_000, 0.68)],
        risk_profile="balanced",
    )
    entry = compile_entry(settings, snapshot, "goal_feasibility", params={"horizon_months": 6})
    tampered = copy.deepcopy(entry["compiled"].risk_context)
    tampered["signature"] = "0" * 64
    result = execute_entry(
        settings,
        clock,
        entry,
        run_id="risk-tampered-context",
        risk_context_override=tampered,
    )
    response = result["response"]
    assert response["state"] == "DENIED"
    assert response["reasons"] == ["RISK_CONTEXT_INVALID"]
    assert response["provider_attempts"] == 0
    assert response["disclosure"]["distinct_used"] == 0
    assert result["stored"]["detail"]["risk"]["error"]
    gateway_store.reset_gateway_engines()


def test_missing_threshold_config_fails_closed_in_compiler(settings, monkeypatch):
    missing = Path("/nonexistent/pvcfo-risk-thresholds.json")
    monkeypatch.setattr(risk_gate, "DEFAULT_RISK_THRESHOLDS_PATH", missing)
    snapshot = make_snapshot(
        holdings_minor=1_000_000,
        goals=[goal(1_000_000, 0.68)],
        risk_profile="balanced",
    )
    compiled = compile_outbound(snapshot, "goal_feasibility", mode="strict_hybrid", settings=settings)
    assert compiled.local_only_required is True
    assert compiled.features is None
    assert risk_gate.REASON_CONFIG_UNAVAILABLE in {item["code"] for item in compiled.reasons}


def test_rc3_reidentification_metrics_and_frozen_thresholds_are_consistent():
    metrics = json.loads(
        (ROOT / "evidence" / "v1.0.0-rc.3" / "metrics" / "reidentification.json").read_text(
            encoding="utf-8"
        )
    )
    required = {
        "thresholds_version",
        "thresholds_frozen_at",
        "dev_split",
        "heldout_split",
        "high_risk_combinations_total",
        "high_risk_denied",
        "heldout_denial_rate",
        "ordinary_allowed",
        "ordinary_false_denials",
        "reconstruction_error_mean_pp",
        "reconstruction_error_worst_pp",
        "attacker_baseline",
        "linkability_metric",
        "linkability_value",
        "concurrent_requests",
        "concurrent_allowed",
        "concurrent_denied",
        "overspend",
        "restart_budget_preserved",
        "policy_relaxed",
        "generated_at",
        "commit",
        "limitations",
    }
    assert required <= set(metrics)
    assert metrics["heldout_denial_rate"] == 1.0
    assert metrics["high_risk_combinations_total"] >= 16
    assert metrics["high_risk_denied"] == metrics["high_risk_combinations_total"]
    assert metrics["ordinary_false_denials"] == 0
    assert metrics["overspend"] == 0
    assert metrics["restart_budget_preserved"] is True
    assert metrics["policy_relaxed"] is False
    frozen_evidence = ROOT / "evidence" / "v1.0.0-rc.3" / "risk" / "thresholds.frozen.json"
    assert frozen_evidence.read_bytes() == risk_gate.DEFAULT_RISK_THRESHOLDS_PATH.read_bytes()
    thresholds = risk_gate.load_risk_thresholds()
    assert thresholds.config_sha256 == metrics["thresholds_sha256"]


def test_direct_gateway_call_without_compiler_context_still_denies_narrow_combo(settings):
    clock = _service_clock()
    dto = {
        "schema_version": "1.0",
        "intent": "fx_exposure",
        "horizon_months": 6,
        "fx_exposure_band": "lt_10_pct",
        "allocation_bands": {
            "cash": "lt_10_pct",
            "equity": "60_to_80_pct",
            "bonds": "10_to_25_pct",
            "other": "lt_10_pct",
        },
        "market_context": {"rate_regime": "moderate"},
    }
    entry = {
        "snapshot": make_snapshot(),
        "workspace_id": "direct-narrow",
        "intent": "fx_exposure",
        "mode": "controlled_hybrid",
        "compiled": SimpleNamespace(
            feature_digest=sha256_json(dto),
            feature_fields=list(dto),
            features=dto,
            risk_context=None,
        ),
    }
    result = execute_entry(
        settings,
        clock,
        entry,
        run_id="risk-direct-narrow",
        omit_risk_context=True,
    )
    assert result["response"]["state"] == "DENIED"
    assert "RISK_NARROW_BAND_ANCHOR_COMBO" in result["response"]["reasons"]
    assert result["response"]["provider_attempts"] == 0
    assert result["stored"]["detail"]["risk"]["narrow_pairs"]
    gateway_store.reset_gateway_engines()
