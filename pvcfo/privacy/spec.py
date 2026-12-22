"""Versioned outbound DTO and cloud proposal contracts (schema 1.0).

These definitions are the single source for the generated JSON Schemas in
``schemas/`` and are imported by both the privacy compiler (API side) and the
Financial Privacy Gateway (egress side) so the two sides cannot drift.
"""

from __future__ import annotations

from typing import Any

DTO_SCHEMA_VERSION = "1.0"
POLICY_VERSION = "1.0.0"
PURPOSE = "financial_advisory"

INTENTS: tuple[str, ...] = (
    "spending_summary",
    "recurring_payments",
    "liquidity_forecast",
    "goal_feasibility",
    "fx_exposure",
    "portfolio_scenario",
)

HORIZONS: tuple[int, ...] = (3, 6, 12, 24)

SCENARIO_IDS: tuple[str, ...] = (
    "BASE",
    "INCOME_SHOCK",
    "EXPENSE_SHOCK",
    "PLANNED_PURCHASE",
    "FX_SHOCK",
    "ASSET_DRAWDOWN",
    "RATE_CHANGE",
    "STRESS",
)

ENUMS: dict[str, tuple[str, ...]] = {
    "intent": INTENTS,
    "liquidity_runway_band": (
        "lt_1_month",
        "1_to_3_months",
        "3_to_6_months",
        "6_to_12_months",
        "gt_12_months",
        "non_positive",
        "unknown",
    ),
    "goal_share_band": (
        "lt_10_pct",
        "10_to_25_pct",
        "25_to_40_pct",
        "40_to_50_pct",
        "50_to_75_pct",
        "75_to_100_pct",
        "gte_100_pct",
        "unknown",
        "not_applicable",
    ),
    "net_savings_band": (
        "negative",
        "near_zero",
        "positive_low",
        "positive_medium",
        "positive_high",
        "unknown",
    ),
    "risk_profile": ("conservative", "balanced", "growth"),
    "market_context.rate_regime": ("low", "moderate", "high"),
    "dominant_category": (
        "groceries",
        "dining",
        "transport",
        "housing",
        "utilities",
        "insurance",
        "subscriptions",
        "health",
        "shopping",
        "travel",
        "education",
        "fees",
        "taxes",
        "other",
        "none",
    ),
    "spending_pace_band": ("well_below", "below", "in_line", "above", "well_above", "unknown"),
    "recurring_share_band": (
        "lt_10_pct",
        "10_to_25_pct",
        "25_to_40_pct",
        "40_to_60_pct",
        "60_plus_pct",
        "unknown",
    ),
    "fx_exposure_band": (
        "none",
        "lt_10_pct",
        "10_to_25_pct",
        "25_to_50_pct",
        "50_to_75_pct",
        "gte_75_pct",
        "unknown",
    ),
    "concentration_band": (
        "lt_20_pct",
        "20_to_40_pct",
        "40_to_60_pct",
        "60_to_80_pct",
        "gte_80_pct",
        "unknown",
    ),
    "allocation_bands": (
        "none",
        "lt_10_pct",
        "10_to_25_pct",
        "25_to_40_pct",
        "40_to_60_pct",
        "60_to_80_pct",
        "gte_80_pct",
    ),
    "debt_service_band": (
        "none",
        "lt_10_pct",
        "10_to_20_pct",
        "20_to_35_pct",
        "35_to_50_pct",
        "gte_50_pct",
        "unknown",
    ),
}

BASE_FIELDS = ("schema_version", "intent", "horizon_months")

# Strict Hybrid allowlists per intent.
STRICT_INTENT_FIELDS: dict[str, tuple[str, ...]] = {
    "spending_summary": (
        "schema_version",
        "intent",
        "horizon_months",
        "net_savings_band",
        "dominant_category",
        "spending_pace_band",
    ),
    "recurring_payments": (
        "schema_version",
        "intent",
        "horizon_months",
        "net_savings_band",
        "recurring_share_band",
        "spending_pace_band",
    ),
    "liquidity_forecast": (
        "schema_version",
        "intent",
        "horizon_months",
        "liquidity_runway_band",
        "net_savings_band",
        "scenario_ids",
        "market_context",
    ),
    "goal_feasibility": (
        "schema_version",
        "intent",
        "horizon_months",
        "liquidity_runway_band",
        "goal_share_band",
        "net_savings_band",
        "risk_profile",
        "scenario_ids",
        "market_context",
    ),
    "fx_exposure": (
        "schema_version",
        "intent",
        "horizon_months",
        "fx_exposure_band",
        "market_context",
    ),
    "portfolio_scenario": (
        "schema_version",
        "intent",
        "horizon_months",
        "risk_profile",
        "concentration_band",
        "liquidity_runway_band",
        "scenario_ids",
        "market_context",
    ),
}

STRICT_REQUIRED: dict[str, tuple[str, ...]] = {
    "spending_summary": (
        "schema_version",
        "intent",
        "horizon_months",
        "net_savings_band",
        "dominant_category",
        "spending_pace_band",
    ),
    "recurring_payments": (
        "schema_version",
        "intent",
        "horizon_months",
        "net_savings_band",
        "recurring_share_band",
        "spending_pace_band",
    ),
    "liquidity_forecast": (
        "schema_version",
        "intent",
        "horizon_months",
        "liquidity_runway_band",
        "net_savings_band",
        "scenario_ids",
    ),
    "goal_feasibility": (
        "schema_version",
        "intent",
        "horizon_months",
        "liquidity_runway_band",
        "goal_share_band",
        "net_savings_band",
        "risk_profile",
        "scenario_ids",
    ),
    "fx_exposure": (
        "schema_version",
        "intent",
        "horizon_months",
        "fx_exposure_band",
    ),
    "portfolio_scenario": (
        "schema_version",
        "intent",
        "horizon_months",
        "risk_profile",
        "concentration_band",
        "liquidity_runway_band",
        "scenario_ids",
    ),
}

CONTROLLED_EXTRA_FIELDS: dict[str, tuple[str, ...]] = {
    "spending_summary": ("debt_service_band",),
    "recurring_payments": ("debt_service_band",),
    "liquidity_forecast": ("debt_service_band", "goal_share_band"),
    "goal_feasibility": ("debt_service_band",),
    "fx_exposure": ("allocation_bands",),
    "portfolio_scenario": ("allocation_bands", "fx_exposure_band", "debt_service_band"),
}

CONTROLLED_INTENT_FIELDS: dict[str, tuple[str, ...]] = {
    intent: (*STRICT_INTENT_FIELDS[intent], *CONTROLLED_EXTRA_FIELDS[intent]) for intent in INTENTS
}


def intent_fields(mode: str) -> dict[str, tuple[str, ...]]:
    if mode == "strict_hybrid":
        return STRICT_INTENT_FIELDS
    if mode == "controlled_hybrid":
        return CONTROLLED_INTENT_FIELDS
    raise ValueError(f"Unsupported outbound mode: {mode}")


def intent_required(mode: str) -> dict[str, tuple[str, ...]]:
    if mode in {"strict_hybrid", "controlled_hybrid"}:
        return STRICT_REQUIRED
    raise ValueError(f"Unsupported outbound mode: {mode}")


ALL_DTO_FIELDS: tuple[str, ...] = tuple(
    sorted(
        {
            *(
                f
                for fields in CONTROLLED_INTENT_FIELDS.values()
                for f in fields
            ),
            "scenario_ids",
            "market_context",
        }
    )
)

FORBIDDEN_FIELD_NAMES: tuple[str, ...] = (
    "name",
    "names",
    "account",
    "account_number",
    "iban",
    "bic",
    "swift",
    "card",
    "card_number",
    "tax_id",
    "address",
    "email",
    "phone",
    "merchant",
    "merchant_text",
    "counterparty",
    "transaction",
    "transactions",
    "amount",
    "amounts",
    "balance",
    "balances",
    "exact_balance",
    "question",
    "raw_question",
    "embedding",
    "embeddings",
    "token",
    "tokens",
    "token_map",
    "alias",
    "user_id",
    "url",
    "text",
    "free_text",
    "notes",
)

# --- cloud proposal contract (untrusted provider output) -------------------

PROPOSAL_SCHEMA_VERSION = "1.0"
PROPOSAL_TYPES: tuple[str, ...] = ("compare_scenarios", "allocation_plan")
CANDIDATE_ACTIONS: tuple[str, ...] = (
    "INCREASE_RESERVE",
    "REDUCE_DISCRETIONARY",
    "REVIEW_SUBSCRIPTIONS",
    "REBALANCE_PORTFOLIO",
    "DELAY_PURCHASE",
    "HEDGE_FX",
    "MAINTAIN_PLAN",
    "SET_GOAL_CONTRIBUTION",
)
REASON_CODES: tuple[str, ...] = (
    "LIQUIDITY_RISK",
    "GOAL_OFF_TRACK",
    "SPENDING_DRIFT",
    "SUBSCRIPTION_DRIFT",
    "FX_CONCENTRATION",
    "PORTFOLIO_CONCENTRATION",
    "RATE_SENSITIVITY",
    "NO_ACTION_NEEDED",
    "DATA_INSUFFICIENT",
)
UNCERTAINTY_LEVELS: tuple[str, ...] = ("low", "medium", "high")
ALLOCATION_CLASSES: tuple[str, ...] = ("CASH", "BONDS", "EQUITY", "OTHER")

# Constraint defaults used by the deterministic validator (FR-13).  These are
# local policy inputs; cloud proposals cannot change them.
RISK_PROFILE_MAX_CONCENTRATION_PCT: dict[str, float] = {
    "conservative": 50.0,
    "balanced": 60.0,
    "growth": 70.0,
}
LIQUIDITY_BAND_MIN_CASH_PCT: dict[str, float] = {
    "lt_1_month": 50.0,
    "1_to_3_months": 35.0,
    "3_to_6_months": 25.0,
    "6_to_12_months": 15.0,
    "gt_12_months": 10.0,
    "non_positive": 50.0,
    "unknown": 50.0,
}
ALLOCATION_SUM_TOLERANCE_PCT = 0.1
MIN_ALLOCATION_RATIO_PCT = 0.0
MAX_ALLOCATION_RATIO_PCT = 100.0


def _outbound_schema(mode: str) -> dict[str, Any]:
    fields = intent_fields(mode)
    required = intent_required(mode)
    properties: dict[str, Any] = {
        "schema_version": {"const": DTO_SCHEMA_VERSION},
        "intent": {"enum": list(INTENTS)},
        "horizon_months": {"enum": list(HORIZONS)},
        "liquidity_runway_band": {"enum": list(ENUMS["liquidity_runway_band"])},
        "goal_share_band": {"enum": list(ENUMS["goal_share_band"])},
        "net_savings_band": {"enum": list(ENUMS["net_savings_band"])},
        "risk_profile": {"enum": list(ENUMS["risk_profile"])},
        "scenario_ids": {
            "type": "array",
            "items": {"enum": list(SCENARIO_IDS)},
            "minItems": 1,
            "maxItems": 4,
            "uniqueItems": True,
        },
        "market_context": {"$ref": "#/$defs/market_context"},
        "dominant_category": {"enum": list(ENUMS["dominant_category"])},
        "spending_pace_band": {"enum": list(ENUMS["spending_pace_band"])},
        "recurring_share_band": {"enum": list(ENUMS["recurring_share_band"])},
        "fx_exposure_band": {"enum": list(ENUMS["fx_exposure_band"])},
        "concentration_band": {"enum": list(ENUMS["concentration_band"])},
        "allocation_bands": {"$ref": "#/$defs/allocation_bands"},
        "debt_service_band": {"enum": list(ENUMS["debt_service_band"])},
    }
    branches: list[dict[str, Any]] = []
    for intent in INTENTS:
        allowed = list(fields[intent])
        branches.append(
            {
                "if": {"properties": {"intent": {"const": intent}}, "required": ["intent"]},
                "then": {
                    "properties": {field: {} for field in allowed},
                    "required": list(required[intent]),
                    "additionalProperties": False,
                },
            }
        )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://privatevault.local/schemas/outbound_{mode}.schema.json",
        "title": f"PrivateVault CFO outbound typed feature DTO ({mode})",
        "type": "object",
        "additionalProperties": False,
        "required": ["schema_version", "intent"],
        "properties": properties,
        "allOf": branches,
        "$defs": {
            "market_context": {
                "type": "object",
                "additionalProperties": False,
                "required": ["rate_regime"],
                "properties": {"rate_regime": {"enum": list(ENUMS["market_context.rate_regime"])}},
            },
            "allocation_bands": {
                "type": "object",
                "additionalProperties": False,
                "minProperties": 1,
                "properties": {
                    "cash": {"enum": list(ENUMS["allocation_bands"])},
                    "equity": {"enum": list(ENUMS["allocation_bands"])},
                    "bonds": {"enum": list(ENUMS["allocation_bands"])},
                    "other": {"enum": list(ENUMS["allocation_bands"])},
                },
            },
        },
    }


def outbound_dto_schema(mode: str) -> dict[str, Any]:
    return _outbound_schema(mode)


def cloud_proposal_schema() -> dict[str, Any]:
    """Schema for the untrusted cloud response (validated by the gateway)."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://privatevault.local/schemas/cloud_proposal.schema.json",
        "title": "PrivateVault CFO cloud proposal contract",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "schema_version",
            "proposal_type",
            "scenario_ids",
            "candidate_actions",
            "reason_codes",
            "uncertainty",
        ],
        "properties": {
            "schema_version": {"const": PROPOSAL_SCHEMA_VERSION},
            "proposal_type": {"enum": list(PROPOSAL_TYPES)},
            "scenario_ids": {
                "type": "array",
                "items": {"enum": list(SCENARIO_IDS)},
                "minItems": 1,
                "maxItems": 4,
                "uniqueItems": True,
            },
            "candidate_actions": {
                "type": "array",
                "items": {"enum": list(CANDIDATE_ACTIONS)},
                "minItems": 1,
                "maxItems": 6,
                "uniqueItems": True,
            },
            "reason_codes": {
                "type": "array",
                "items": {"enum": list(REASON_CODES)},
                "minItems": 1,
                "maxItems": 6,
                "uniqueItems": True,
            },
            "uncertainty": {"enum": list(UNCERTAINTY_LEVELS)},
            "allocations": {
                "type": "array",
                "minItems": 1,
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["asset_class", "pct"],
                    "properties": {
                        "asset_class": {"enum": list(ALLOCATION_CLASSES)},
                        "pct": {"type": "number", "minimum": 0, "maximum": 100},
                    },
                },
            },
        },
        "allOf": [
            {
                "if": {"properties": {"proposal_type": {"const": "allocation_plan"}}, "required": ["proposal_type"]},
                "then": {"required": ["allocations"]},
                "else": {"not": {"required": ["allocations"]}},
            }
        ],
    }
