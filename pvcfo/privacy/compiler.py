"""Typed feature compiler (SEC-03).

The compiler sees the local snapshot and constructs a *fresh* outbound DTO from
an allowlist.  It never redacts a document and never copies local fields
verbatim.  Bands are coarse; required bands that cannot be computed, non-positive
liquidity, missing goals/holdings or insufficient history cause a local-only
decision (fail closed, no consent, no egress).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal
from statistics import median
from typing import Any

from jsonschema import Draft202012Validator

from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import canonical_json, sha256_json
from pvcfo.core.categories import category_type
from pvcfo.core.errors import ValidationError
from pvcfo.ledger.types import FinancialSnapshot, RecurringView
from pvcfo.privacy import risk as risk_gate
from pvcfo.privacy import spec
from pvcfo.privacy.policy import (
    PolicyBundle,
    PolicyError,
    effective_provider,
    load_policy,
)

STATUS_KEYS = ("unknown", "not_applicable")

DEFAULT_HORIZON: dict[str, int] = {
    "spending_summary": 3,
    "recurring_payments": 3,
    "liquidity_forecast": 6,
    "goal_feasibility": 6,
    "fx_exposure": 6,
    "portfolio_scenario": 6,
}
DEFAULT_SCENARIOS = ("BASE", "INCOME_SHOCK")
SCENARIO_INTENTS = {"liquidity_forecast", "goal_feasibility", "portfolio_scenario"}
LIQUIDITY_INTENTS = {"liquidity_forecast", "goal_feasibility", "portfolio_scenario"}

_CADENCE_FACTOR = Decimal("1") if True else Decimal("1")
CADENCE_FACTORS: dict[str, Decimal] = {
    "weekly": Decimal(52) / Decimal(12),
    "monthly": Decimal(1),
    "quarterly": Decimal(1) / Decimal(3),
    "annual": Decimal(1) / Decimal(12),
    "irregular": Decimal(1),
}


class CompilerError(PolicyError):
    code = "COMPILER_ERROR"


def _band(value: Decimal | float, thresholds: list[tuple[float, str]]) -> str:
    """Return the label of the first threshold strictly greater than value."""
    numeric = float(value)
    for threshold, label in thresholds:
        if numeric < threshold:
            return label
    return thresholds[-1][1] if False else thresholds[-1][1] if False else "UNKNOWN"


def _pick_band(value: Decimal, thresholds: list[float], labels: list[str]) -> str:
    numeric = float(value)
    for threshold, label in zip(thresholds, labels, strict=False):
        if numeric < threshold:
            return label
    return labels[-1]


def _ratio(numerator: int, denominator: int) -> Decimal | None:
    if denominator <= 0:
        return None
    return Decimal(int(numerator)) / Decimal(int(denominator))


def _cadence_factor(cadence: str) -> Decimal:
    return CADENCE_FACTORS.get(cadence, Decimal(1))


def _recurring_monthly_base(item: RecurringView, base_currency: str) -> int:
    if item.monthly_equivalent_base_minor:
        return int(item.monthly_equivalent_base_minor)
    factor = _cadence_factor(item.cadence)
    raw = item.average_amount_base_minor or item.average_amount_minor
    return int((Decimal(int(raw)) * factor).to_integral_value(rounding=__import__("decimal").ROUND_HALF_UP))


def _recurring_items(snapshot: FinancialSnapshot) -> list[RecurringView]:
    return [
        item
        for item in snapshot.recurring
        if item.status != "dismissed" and category_type(item.category) == "expense"
    ]


def _goal_share_band(share: Decimal | None) -> str:
    if share is None:
        return "not_applicable"
    return _pick_band(
        share,
        [0.10, 0.25, 0.40, 0.50, 0.75, 1.0],
        [
            "lt_10_pct",
            "10_to_25_pct",
            "25_to_40_pct",
            "40_to_50_pct",
            "50_to_75_pct",
            "75_to_100_pct",
            "gte_100_pct",
        ],
    )


def _allocation_bands(snapshot: FinancialSnapshot) -> dict[str, str] | None:
    total = snapshot.total_assets_minor
    if total <= 0:
        return None
    cash = max(0, snapshot.liquid_funds_minor)
    equity = 0
    bonds = 0
    other = 0
    for holding in snapshot.holdings:
        value = max(0, holding.value_base_minor)
        asset_class = (holding.asset_class or "").lower()
        if asset_class in {"equity", "equities", "stock", "stocks"}:
            equity += value
        elif asset_class in {"bond", "bonds", "fixed_income"}:
            bonds += value
        elif asset_class == "cash":
            cash += value
        else:
            other += value
    # Account for any non-investment asset (e.g. property) not represented above.
    represented = cash + equity + bonds + other
    if total > represented:
        other += total - represented
    shares = {
        "cash": Decimal(cash) / Decimal(total),
        "equity": Decimal(equity) / Decimal(total),
        "bonds": Decimal(bonds) / Decimal(total),
        "other": Decimal(other) / Decimal(total),
    }
    # Suppress rare buckets (<5%) by merging them into OTHER.
    merged = Decimal("0")
    for key in ("cash", "equity", "bonds"):
        if 0 < shares[key] < Decimal("0.05"):
            merged += shares[key]
            shares[key] = Decimal("0")
    shares["other"] += merged
    labels = [
        "none",
        "lt_10_pct",
        "10_to_25_pct",
        "25_to_40_pct",
        "40_to_60_pct",
        "60_to_80_pct",
        "gte_80_pct",
    ]
    thresholds = [0.10, 0.25, 0.40, 0.60, 0.80]

    def to_label(share: Decimal) -> str:
        if share <= 0:
            return "none"
        for threshold, label in zip(thresholds, labels[1:], strict=False):
            if float(share) < threshold:
                return label
        return labels[-1]

    return {key: to_label(shares[key]) for key in ("cash", "equity", "bonds", "other")}


@dataclass
class CompileResult:
    intent: str
    mode: str
    local_only: bool
    local_only_required: bool = False
    reasons: list[dict[str, Any]] = field(default_factory=list)
    features: dict[str, Any] | None = None
    feature_fields: list[str] = field(default_factory=list)
    feature_digest: str | None = None
    feature_bytes: int = 0
    policy_id: str | None = None
    policy_version: str | None = None
    policy_digest: str | None = None
    destination_id: str | None = None
    destination: dict[str, Any] | None = None
    schema_version: str = spec.DTO_SCHEMA_VERSION
    warnings: list[str] = field(default_factory=list)
    risk: dict[str, Any] | None = None
    risk_context: dict[str, Any] | None = None
    risk_classes: list[str] = field(default_factory=list)
    internal: dict[str, Any] = field(default_factory=dict)

    def to_public_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload.pop("internal", None)
        return payload


def compute_bands(snapshot: FinancialSnapshot) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute every band (values used by the allowlist) and local raw metrics.

    Returns ``(bands, raw)``.  Neither is ever sent to a provider as-is; only
    fields explicitly allowlisted by the policy are copied into the DTO.
    """
    history = snapshot.historical_months_available
    liquid = snapshot.liquid_funds_minor
    expenses = snapshot.trailing_expenses_median_minor
    income = snapshot.trailing_income_median_minor

    # liquidity runway / band
    runway_months: float | None = None
    if liquid <= 0:
        liquidity_band = "non_positive"
    elif history < 3 or expenses <= 0:
        liquidity_band = "unknown"
    else:
        runway = Decimal(liquid) / Decimal(expenses)
        runway_months = round(float(runway), 2)
        liquidity_band = _pick_band(
            runway,
            [1, 3, 6, 12],
            ["lt_1_month", "1_to_3_months", "3_to_6_months", "6_to_12_months", "gt_12_months"],
        )

    # net savings band
    savings_rate: float | None = None
    if income <= 0 or history < 3:
        net_savings_band = "unknown"
    else:
        rate = (Decimal(income) - Decimal(expenses)) / Decimal(income)
        savings_rate = round(float(rate), 4)
        if rate < 0:
            net_savings_band = "negative"
        elif rate < Decimal("0.05"):
            net_savings_band = "near_zero"
        elif rate < Decimal("0.15"):
            net_savings_band = "positive_low"
        elif rate < Decimal("0.35"):
            net_savings_band = "positive_medium"
        else:
            net_savings_band = "positive_high"

    # dominant category (trailing 3 complete months; rare bucket suppression)
    total_spend = sum(max(0, c.amount_minor) for c in snapshot.spending_by_category)
    dominant = "none"
    if total_spend > 0:
        top = max(snapshot.spending_by_category, key=lambda c: c.amount_minor)
        if top.amount_minor / total_spend < 0.05:
            dominant = "other"
        else:
            dominant = top.category if top.category in spec.ENUMS["dominant_category"] else "other"

    # spending pace: last complete month / median prior up to 6 complete months
    pace_ratio: float | None = None
    spending_pace_band = "unknown"
    monthly = snapshot.monthly
    if len(monthly) >= 4:
        last = monthly[-1].expenses_minor
        prior = [m.expenses_minor for m in monthly[-7:-1]]
        if len(prior) >= 3:
            baseline = median(prior)
            if baseline > 0:
                pace_ratio = round(last / baseline, 4)
                if pace_ratio < 0.80:
                    spending_pace_band = "well_below"
                elif pace_ratio < 0.95:
                    spending_pace_band = "below"
                elif pace_ratio <= 1.05:
                    spending_pace_band = "in_line"
                elif pace_ratio <= 1.20:
                    spending_pace_band = "above"
                else:
                    spending_pace_band = "well_above"

    # recurring share
    recurring = _recurring_items(snapshot)
    recurring_monthly = sum(_recurring_monthly_base(item, snapshot.base_currency) for item in recurring)
    recurring_share: float | None = None
    if history < 3 or expenses <= 0:
        recurring_share_band = "unknown"
    else:
        recurring_share = round(recurring_monthly / expenses, 4)
        recurring_share_band = _pick_band(
            Decimal(str(recurring_share)),
            [0.10, 0.25, 0.40, 0.60],
            ["lt_10_pct", "10_to_25_pct", "25_to_40_pct", "40_to_60_pct", "60_plus_pct"],
        )

    # FX exposure (non-base share of total assets)
    total_assets = snapshot.total_assets_minor
    non_base = 0
    for account in snapshot.accounts:
        if account.kind == "asset" and account.currency != snapshot.base_currency:
            non_base += max(0, account.base_balance_minor)
    for holding in snapshot.holdings:
        currency = holding.currency or holding.price_currency
        if currency != snapshot.base_currency:
            non_base += max(0, holding.value_base_minor)
    fx_pct: float | None = None
    if total_assets <= 0 or history < 1:
        fx_exposure_band = "unknown"
    elif non_base <= 0:
        fx_exposure_band = "none"
        fx_pct = 0.0
    else:
        fx_pct = round(non_base / total_assets * 100, 4)
        fx_exposure_band = _pick_band(
            Decimal(non_base) / Decimal(total_assets),
            [0.10, 0.25, 0.50, 0.75],
            ["lt_10_pct", "10_to_25_pct", "25_to_50_pct", "50_to_75_pct", "gte_75_pct"],
        )

    # portfolio concentration (largest holding / total holdings)
    total_holdings = snapshot.total_holdings_minor
    concentration_pct: float | None = None
    if total_holdings <= 0 or not snapshot.holdings:
        concentration_band = "unknown"
    else:
        largest = max(max(0, h.value_base_minor) for h in snapshot.holdings)
        concentration_pct = round(largest / total_holdings * 100, 4)
        concentration_band = _pick_band(
            Decimal(largest) / Decimal(total_holdings),
            [0.20, 0.40, 0.60, 0.80],
            ["lt_20_pct", "20_to_40_pct", "40_to_60_pct", "60_to_80_pct", "gte_80_pct"],
        )

    # goal share (primary goal = earliest target date)
    goal_share: float | None = None
    goal = None
    if snapshot.goals:
        goal = sorted(snapshot.goals, key=lambda g: (g.target_date, g.goal_id))[0]
        if goal.target_amount_minor > 0:
            goal_share = round(goal.current_saved_minor / goal.target_amount_minor, 6)
    goal_share_band = _goal_share_band(goal_share)

    # debt service ratio
    debt_items = [
        item
        for item in snapshot.recurring
        if item.status != "dismissed"
        and (
            item.merchant_key == "autokredit"
            or any(token in item.display_name.casefold() for token in ("loan", "kredit", "credit", "darlehen"))
        )
    ]
    debt_monthly = sum(_recurring_monthly_base(item, snapshot.base_currency) for item in debt_items)
    debt_service_pct: float | None = None
    if not debt_items:
        debt_service_band = "none"
        debt_service_pct = 0.0
    elif income <= 0:
        debt_service_band = "unknown"
    else:
        debt_service_pct = round(debt_monthly / income * 100, 4)
        debt_service_band = _pick_band(
            Decimal(debt_monthly) / Decimal(income),
            [0.10, 0.20, 0.35, 0.50],
            ["lt_10_pct", "10_to_20_pct", "20_to_35_pct", "35_to_50_pct", "gte_50_pct"],
        )

    bands: dict[str, Any] = {
        "liquidity_runway_band": liquidity_band,
        "goal_share_band": goal_share_band,
        "net_savings_band": net_savings_band,
        "risk_profile": snapshot.risk_profile,
        "dominant_category": dominant,
        "spending_pace_band": spending_pace_band,
        "recurring_share_band": recurring_share_band,
        "fx_exposure_band": fx_exposure_band,
        "concentration_band": concentration_band,
        "debt_service_band": debt_service_band,
    }
    allocation_bands = _allocation_bands(snapshot)
    raw: dict[str, Any] = {
        "liquid_funds_minor": liquid,
        "trailing_value_income_minor": income,
        "trailing_expenses_minor": expenses,
        "runway_months": runway_months,
        "savings_rate": savings_rate,
        "dominant_category": dominant,
        "spending_pace_ratio": pace_ratio,
        "recurring_monthly_base_minor": recurring_monthly,
        "recurring_share": recurring_share,
        "non_base_assets_minor": non_base,
        "total_assets_minor": total_assets,
        "fx_exposure_pct": fx_pct,
        "total_holdings_minor": total_holdings,
        "concentration_pct": concentration_pct,
        "goal_id": goal.goal_id if goal else None,
        "goal_share": goal_share,
        "debt_monthly_base_minor": debt_monthly,
        "debt_service_pct": debt_service_pct,
        "allocation_bands": allocation_bands,
        "history_months": history,
    }
    return bands, raw


def _market_context(snapshot: FinancialSnapshot) -> dict[str, str] | None:
    market = snapshot.market or {}
    if market.get("market_stale"):
        return None
    regime = market.get("rate_regime")
    if regime in spec.ENUMS["market_context.rate_regime"]:
        return {"rate_regime": regime}
    return None


def compile_outbound(
    snapshot: FinancialSnapshot,
    intent: str,
    *,
    mode: str,
    params: dict[str, Any] | None = None,
    settings: Settings | None = None,
) -> CompileResult:
    settings = settings or get_settings()
    params = dict(params or {})
    if intent not in spec.INTENTS:
        raise ValidationError("Unsupported advice intent", details={"intent": intent})
    if mode == "local_only":
        return CompileResult(intent=intent, mode=mode, local_only=True)
    if mode not in {"strict_hybrid", "controlled_hybrid"}:
        raise ValidationError("Unsupported advice mode", details={"mode": mode})
    if mode not in ("strict_hybrid", "controlled_hybrid"):
        raise ValidationError("Unsupported advice mode")
    policy: PolicyBundle = load_policy(mode, settings)
    destination_id = "mock" if effective_provider(settings) == "mock" else "deepseek"
    destination = policy.destination(destination_id)
    if destination is None:
        raise PolicyError(
            "Configured provider destination is not allowed by the active policy",
            code="DESTINATION_DENIED",
            status_code=503,
        )

    bands, raw = compute_bands(snapshot)
    reasons: list[dict[str, Any]] = []
    if snapshot.liquid_funds_minor <= 0:
        reasons.append(
            {
                "code": "LIQUIDITY_NON_POSITIVE",
                "message": "Base liquidity is non-positive; only local analysis is permitted.",
                "field": "liquidity_runway_band",
            }
        )
    if snapshot.historical_months_available < 3:
        reasons.append(
            {
                "code": "INSUFFICIENT_HISTORY",
                "message": "At least three complete months of reconciled history are required for typed disclosure.",
                "field": "history",
            }
        )
    if intent == "goal_feasibility" and raw.get("goal_id") is None:
        reasons.append(
            {
                "code": "NO_GOAL",
                "message": "No goal is configured; goal feasibility is local-only.",
                "field": "goal_share_band",
            }
        )
    if intent == "portfolio_scenario" and snapshot.total_holdings_minor <= 0:
        reasons.append(
            {
                "code": "NO_HOLDINGS",
                "message": "No priced holdings are available; portfolio scenarios stay local.",
                "field": "concentration_band",
            }
        )

    horizon = params.get("horizon_months", DEFAULT_HORIZON[intent])
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon not in spec.HORIZONS:
        raise ValidationError(
            "horizon_months must be one of 3, 6, 12, 24", details={"horizon_months": horizon}
        )

    allowed_fields = policy.intent_fields()[intent]
    required_fields = policy.intent_required()[intent]
    fields: dict[str, Any] = {}
    for name in allowed_fields:
        if name == "schema_version":
            fields[name] = spec.DTO_SCHEMA_VERSION
        elif name == "intent":
            fields[name] = intent
        elif name == "horizon_months":
            fields[name] = horizon
        elif name == "risk_profile":
            fields[name] = snapshot.risk_profile
        elif name == "market_context":
            context = _market_context(snapshot)
            if context is not None:
                fields[name] = context
        elif name == "scenario_ids":
            requested = params.get("scenario_ids")
            if requested is None:
                scenario_ids = list(DEFAULT_SCENARIOS)
            else:
                if not isinstance(requested, list) or not requested:
                    raise ValidationError("scenario_ids must be a non-empty array")
                if len(requested) > 4:
                    raise ValidationError("scenario_ids may contain at most 4 entries")
                if len(set(requested)) != len(requested):
                    raise ValidationError("scenario_ids must be unique")
                unknown = [s for s in requested if s not in spec.SCENARIO_IDS]
                if unknown:
                    raise ValidationError("Unknown scenario id", details={"scenario_ids": unknown})
                scenario_ids = list(requested)
            fields[name] = scenario_ids
        elif name == "allocation_bands":
            allocation = raw.get("allocation_bands")
            if allocation:
                fields[name] = allocation
            else:
                reasons.append(
                    {
                        "code": "ALLOCATION_UNAVAILABLE",
                        "message": "Asset allocation could not be computed.",
                        "field": "allocation_bands",
                    }
                )
        elif name in bands:
            value = bands[name]
            if value is not None:
                fields[name] = value

    # Fail closed when a required typed feature is missing or unknown.
    for name in required_fields:
        if name in ("schema_version", "intent", "horizon_months", "risk_profile", "scenario_ids"):
            if name not in fields:
                reasons.append(
                    {"code": "MISSING_FIELD", "message": f"Required field {name} is unavailable.", "field": name}
                )
            continue
        value = fields.get(name)
        if value is None:
            reasons.append(
                {"code": "MISSING_FIELD", "message": f"Required field {name} is unavailable.", "field": name}
            )
        elif value in ("unknown", "not_applicable"):
            code = "NO_GOAL" if name == "goal_share_band" and value == "not_applicable" else "INSUFFICIENT_DATA"
            reasons.append(
                {
                    "code": code,
                    "message": f"Required field {name} cannot be disclosed safely ({value}).",
                    "field": name,
                }
            )

    # Deduplicate reason codes while preserving order.
    seen: set[tuple[str, str | None]] = set()
    unique_reasons: list[dict[str, Any]] = []
    for reason in reasons:
        key = (str(reason.get("code")), reason.get("field"))
        if key not in seen:
            seen.add(key)
            unique_reasons.append(reason)

    if unique_reasons:
        return CompileResult(
            intent=intent,
            mode=mode,
            local_only=True,
            local_only_required=True,
            reasons=unique_reasons,
            policy_id=policy.policy_id,
            policy_version=policy.policy_version,
            policy_digest=policy.digest,
            destination_id=destination_id,
            destination=destination,
            internal={"raw": raw, "bands": bands, "policy": policy.policy_id},
        )

    # Deterministic field order from the policy allowlist.
    features = {name: fields[name] for name in allowed_fields if name in fields}
    feature_bytes = len(canonical_json(features).encode("utf-8"))
    max_bytes = int(policy.limits().get("max_dto_bytes", 4096))
    if feature_bytes > max_bytes:
        raise CompilerError(
            "Compiled DTO exceeds the policy size limit", details={"bytes": feature_bytes, "limit": max_bytes}
        )
    try:
        Draft202012Validator(policy.schema).validate(features)
    except Exception as exc:  # noqa: BLE001 - fail closed on compiler/schema drift
        raise CompilerError("Compiled DTO failed schema validation", details={"error": str(exc)}) from exc
    for key in features:
        if key in spec.FORBIDDEN_FIELD_NAMES:
            raise CompilerError("Compiled DTO contains a forbidden field", details={"field": key})
    try:
        assessment = risk_gate.assess_compiler_risk(
            snapshot,
            bands,
            raw,
            features,
            intent=intent,
            signing_secret=settings.consent_secret,
        )
    except risk_gate.RiskConfigurationError as exc:
        # Privacy risk policy is a required control: missing/drifted thresholds
        # fail closed instead of sending an uninspected DTO.
        return CompileResult(
            intent=intent,
            mode=mode,
            local_only=True,
            local_only_required=True,
            reasons=[
                {
                    "code": risk_gate.REASON_CONFIG_UNAVAILABLE,
                    "message": "High-risk disclosure thresholds are unavailable; local-only.",
                    "field": None,
                }
            ],
            policy_id=policy.policy_id,
            policy_version=policy.policy_version,
            policy_digest=policy.digest,
            destination_id=destination_id,
            destination=destination,
            internal={"raw": raw, "bands": bands, "policy": policy.policy_id, "risk_error": str(exc)},
        )
    return CompileResult(
        intent=intent,
        mode=mode,
        local_only=False,
        local_only_required=False,
        reasons=[],
        features=features,
        feature_fields=list(features.keys()),
        feature_digest=sha256_json(features),
        feature_bytes=feature_bytes,
        policy_id=policy.policy_id,
        policy_version=policy.policy_version,
        policy_digest=policy.digest,
        destination_id=destination_id,
        destination=destination,
        risk=assessment.to_dict(),
        risk_context=assessment.risk_context,
        risk_classes=list(assessment.classes),
        internal={"raw": raw, "bands": bands, "policy": policy.policy_id},
    )
