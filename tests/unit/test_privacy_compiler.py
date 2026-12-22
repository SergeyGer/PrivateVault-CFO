
import pytest

from pvcfo.core.errors import ValidationError
from pvcfo.ledger.types import GoalView, HoldingValuation
from pvcfo.privacy import spec
from pvcfo.privacy.compiler import compile_outbound, compute_bands
from pvcfo.privacy.policy import PolicyError, load_policy
from tests.helpers import make_snapshot


def _goal(share: float = 0.45, target: int = 2_000_000) -> GoalView:
    current = int(target * share)
    return GoalView(
        goal_id="goal-1",
        name="Emergency fund",
        target_amount_minor=target,
        currency="EUR",
        target_date="2028-06-30",
        current_saved_minor=current,
        monthly_contribution_minor=100_000,
        target_base_minor=target,
        current_saved_base_minor=current,
        share=share,
        months_remaining=18,
        required_monthly_minor=0,
    )


def _holding(value: int = 1_000_000, asset_class: str = "equity") -> HoldingValuation:
    return HoldingValuation(
        holding_id="h1",
        account_id="acc-invest",
        instrument_id="i1",
        symbol="TESTX",
        name="Test Equity",
        asset_class=asset_class,
        quantity_scaled=1_000_000,
        price_minor=value,
        price_currency="EUR",
        price_as_of="2026-12-22",
        price_source="synthetic",
        price_stale=False,
        value_minor=value,
        value_base_minor=value,
        currency="EUR",
    )


@pytest.mark.parametrize(
    "intent,expected_fragment",
    [
        ("spending_summary", "net_savings_band"),
        ("recurring_payments", "recurring_share_band"),
        ("liquidity_forecast", "liquidity_runway_band"),
        ("fx_exposure", "fx_exposure_band"),
    ],
)
def test_strict_policy_compiles_minimal_allowed_fields(intent, expected_fragment, settings):
    snapshot = make_snapshot()
    result = compile_outbound(snapshot, intent, mode="strict_hybrid", settings=settings)
    assert not result.local_only_required
    assert result.features is not None
    assert expected_fragment in result.features
    assert set(result.features) <= set(spec.STRICT_INTENT_FIELDS[intent])
    assert result.feature_digest and result.policy_digest
    assert result.destination_id == "mock"
    assert result.feature_bytes <= 4096


def test_goal_feasibility_matches_illustrative_shape(settings):
    snapshot = make_snapshot(goals=[_goal(share=0.45)], market={"rate_regime": "moderate", "market_stale": False})
    result = compile_outbound(
        snapshot,
        "goal_feasibility",
        mode="strict_hybrid",
        params={"horizon_months": 6, "scenario_ids": ["BASE", "INCOME_SHOCK"]},
        settings=settings,
    )
    assert result.features == {
        "schema_version": "1.0",
        "intent": "goal_feasibility",
        "horizon_months": 6,
        "liquidity_runway_band": "6_to_12_months",
        "goal_share_band": "40_to_50_pct",
        "net_savings_band": "positive_high",
        "risk_profile": "conservative",
        "scenario_ids": ["BASE", "INCOME_SHOCK"],
        "market_context": {"rate_regime": "moderate"},
    }


def test_controlled_adds_allowed_extras_but_no_forbidden_fields(settings):
    snapshot = make_snapshot(
        goals=[_goal(0.45)],
        holdings_minor=1_000_000,
        total_assets_minor=4_000_000,
    )
    strict = compile_outbound(snapshot, "portfolio_scenario", mode="strict_hybrid", settings=settings)
    controlled = compile_outbound(snapshot, "portfolio_scenario", mode="controlled_hybrid", settings=settings)
    assert "allocation_bands" not in (strict.features or {})
    assert "allocation_bands" in (controlled.features or {})
    assert "fx_exposure_band" in (controlled.features or {})
    assert "debt_service_band" in (controlled.features or {})
    for name in strict.features or {}:
        assert name not in spec.FORBIDDEN_FIELD_NAMES
    for name in controlled.features or {}:
        assert name not in spec.FORBIDDEN_FIELD_NAMES


def test_non_positive_liquidity_requires_local_only(settings):
    snapshot = make_snapshot(liquid_minor=0)
    for intent in spec.INTENTS:
        result = compile_outbound(snapshot, intent, mode="strict_hybrid", settings=settings)
        assert result.local_only_required is True
        assert result.features is None
        assert "LIQUIDITY_NON_POSITIVE" in {r["code"] for r in result.reasons}


def test_missing_goal_and_holdings_require_local_only(settings):
    snapshot = make_snapshot()
    goal = compile_outbound(snapshot, "goal_feasibility", mode="strict_hybrid", settings=settings)
    assert goal.local_only_required and "NO_GOAL" in {r["code"] for r in goal.reasons}
    portfolio = compile_outbound(snapshot, "portfolio_scenario", mode="strict_hybrid", settings=settings)
    assert portfolio.local_only_required and "NO_HOLDINGS" in {r["code"] for r in portfolio.reasons}


def test_insufficient_history_requires_local_only(settings):
    snapshot = make_snapshot(months=2, history_months=2)
    result = compile_outbound(snapshot, "spending_summary", mode="strict_hybrid", settings=settings)
    assert result.local_only_required
    assert "INSUFFICIENT_HISTORY" in {r["code"] for r in result.reasons}


def test_stale_market_context_is_omitted(settings):
    snapshot = make_snapshot(market={"rate_regime": "moderate", "market_stale": True})
    result = compile_outbound(snapshot, "liquidity_forecast", mode="strict_hybrid", settings=settings)
    assert result.features is not None
    assert "market_context" not in result.features


def test_scenario_ids_validation_and_defaults(settings):
    snapshot = make_snapshot()
    default = compile_outbound(snapshot, "liquidity_forecast", mode="strict_hybrid", settings=settings)
    assert default.features["scenario_ids"] == ["BASE", "INCOME_SHOCK"]
    with pytest.raises(ValidationError):
        compile_outbound(snapshot, "liquidity_forecast", mode="strict_hybrid", params={"scenario_ids": ["EVIL"]}, settings=settings)
    with pytest.raises(ValidationError):
        compile_outbound(snapshot, "liquidity_forecast", mode="strict_hybrid", params={"scenario_ids": []}, settings=settings)
    with pytest.raises(ValidationError):
        compile_outbound(snapshot, "liquidity_forecast", mode="strict_hybrid", params={"horizon_months": 5}, settings=settings)
    with pytest.raises(ValidationError):
        compile_outbound(snapshot, "unknown_intent", mode="strict_hybrid", settings=settings)


def test_local_only_mode_returns_no_features(settings):
    result = compile_outbound(make_snapshot(), "spending_summary", mode="local_only", settings=settings)
    assert result.local_only and result.features is None and result.policy_digest is None


def test_policy_drift_fails_closed(settings, tmp_path):
    # Copy policies/schemas to a temp location, tamper with the schema, and
    # verify both compiler and policy loader reject the drifted policy.
    import shutil

    from pvcfo.config import Settings

    dst = tmp_path / "contracts"
    shutil.copytree(settings.policy_path, dst / "policies")
    shutil.copytree(settings.schema_path, dst / "schemas")
    policy_file = dst / "policies" / "strict_hybrid.yaml"
    policy_file.write_text(policy_file.read_text().replace("max_dto_bytes: 4096", "max_dto_bytes: 999999"), encoding="utf-8")
    drifted = Settings(
        policy_dir=str(dst / "policies"),
        schema_dir=str(dst / "schemas"),
        data_dir=str(tmp_path / "data"),
        database_url=f"sqlite:///{tmp_path / 'data' / 'x.db'}",
    )
    with pytest.raises(PolicyError):
        load_policy("strict_hybrid", drifted)


def test_compiler_bands_and_suppression(settings):
    snapshot = make_snapshot(
        liquid_minor=3_000_000,
        income_minor=450_000,
        expenses_minor=280_000,
        holdings_minor=0,
    )
    bands, raw = compute_bands(snapshot)
    assert bands["liquidity_runway_band"] == "6_to_12_months"
    assert bands["net_savings_band"] == "positive_high"
    assert bands["dominant_category"] == "housing"
    assert raw["runway_months"] == round(3_000_000 / 280_000, 2)


def test_goal_share_bands(settings):
    from pvcfo.privacy.compiler import _goal_share_band

    assert _goal_share_band(None) == "not_applicable"
    assert _goal_share_band(0.05) == "lt_10_pct"
    assert _goal_share_band(0.45) == "40_to_50_pct"
    assert _goal_share_band(1.2) == "gte_100_pct"
