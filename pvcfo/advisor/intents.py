"""Typed advisory intents and parameter validation (FR-10).

The question is optional local context only; numeric answers are computed from
typed parameters and the ledger snapshot.  Free text is never sent to a
provider and never selects SQL; only known intent ids and validated parameters
do.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pvcfo.core.errors import ValidationError
from pvcfo.privacy import spec

PARAM_SPECS: dict[str, list[dict[str, Any]]] = {
    "spending_summary": [
        {"name": "months", "type": "integer", "required": False, "default": 3, "minimum": 1, "maximum": 12},
        {"name": "horizon_months", "type": "integer", "required": False, "default": 3, "enum": list(spec.HORIZONS)},
    ],
    "recurring_payments": [
        {"name": "months", "type": "integer", "required": False, "default": 3, "minimum": 1, "maximum": 12},
        {"name": "horizon_months", "type": "integer", "required": False, "default": 3, "enum": list(spec.HORIZONS)},
    ],
    "liquidity_forecast": [
        {"name": "horizon_months", "type": "integer", "required": False, "default": 6, "enum": list(spec.HORIZONS)},
        {"name": "scenario_ids", "type": "array", "required": False, "enum": list(spec.SCENARIO_IDS), "max_items": 4},
    ],
    "goal_feasibility": [
        {"name": "horizon_months", "type": "integer", "required": False, "default": 6, "enum": list(spec.HORIZONS)},
        {"name": "scenario_ids", "type": "array", "required": False, "enum": list(spec.SCENARIO_IDS), "max_items": 4},
        {"name": "goal_id", "type": "string", "required": False},
    ],
    "fx_exposure": [
        {"name": "horizon_months", "type": "integer", "required": False, "default": 6, "enum": list(spec.HORIZONS)},
    ],
    "portfolio_scenario": [
        {"name": "horizon_months", "type": "integer", "required": False, "default": 6, "enum": list(spec.HORIZONS)},
        {"name": "scenario_ids", "type": "array", "required": False, "enum": list(spec.SCENARIO_IDS), "max_items": 4},
    ],
}


@dataclass(frozen=True)
class IntentSpec:
    id: str
    label: str
    description: str
    params: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    default_mode: str = "local_only"


INTENTS: tuple[IntentSpec, ...] = (
    IntentSpec(
        "spending_summary",
        "Spending summary",
        "Deterministic spending totals, monthly average and the dominant expense category over a chosen window.",
    ),
    IntentSpec(
        "recurring_payments",
        "Recurring payments",
        "Detected recurring obligations and subscriptions with cadence, confidence and monthly equivalent.",
    ),
    IntentSpec(
        "liquidity_forecast",
        "Liquidity forecast",
        "Cash runway and projected end-of-horizon cash from reconciled history and selected scenarios.",
    ),
    IntentSpec(
        "goal_feasibility",
        "Goal feasibility",
        "Goal progress, required monthly contribution and scenario impact, computed locally.",
    ),
    IntentSpec(
        "fx_exposure",
        "FX exposure",
        "Share of assets held in non-base currencies and the resulting valuation sensitivity.",
    ),
    IntentSpec(
        "portfolio_scenario",
        "Portfolio scenario",
        "Asset allocation, concentration and scenario-based rebalancing comparisons under local constraints.",
    ),
)
INTENT_BY_ID: dict[str, IntentSpec] = {item.id: item for item in INTENTS}


def intent_public_list() -> list[dict[str, Any]]:
    return [
        {
            "id": item.id,
            "label": item.label,
            "description": item.description,
            "params": PARAM_SPECS.get(item.id, []),
            "modes": list(PARAM_MODES),
        }
        for item in INTENTS
    ]


PARAM_MODES = ("local_only", "strict_hybrid", "controlled_hybrid")


def validate_advice_params(intent: str, params: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and normalise typed params; reject unknown/dangerous input."""
    if intent not in INTENT_BY_ID:
        raise ValidationError("Unsupported advice intent", details={"intent": intent})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValidationError("params must be an object")
    specs = {p["name"]: p for p in PARAM_SPECS.get(intent, [])}
    unknown = sorted(set(params) - set(specs))
    if unknown:
        raise ValidationError("Unknown advice parameters", details={"params": unknown})
    normalised: dict[str, Any] = {}
    for name, pspec in specs.items():
        if name not in params or params[name] is None:
            if "default" in pspec:
                normalised[name] = pspec["default"]
            continue
        value = params[name]
        if pspec["type"] == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValidationError(f"{name} must be an integer", details={"field": name})
            if "enum" in pspec and value not in pspec["enum"]:
                raise ValidationError(f"{name} is not an allowed value", details={"field": name})
            if "minimum" in pspec and value < pspec["minimum"]:
                raise ValidationError(f"{name} is below the minimum", details={"field": name})
            if "maximum" in pspec and value > pspec["maximum"]:
                raise ValidationError(f"{name} is above the maximum", details={"field": name})
            normalised[name] = value
        elif pspec["type"] == "array":
            if not isinstance(value, list) or not value:
                raise ValidationError(f"{name} must be a non-empty array", details={"field": name})
            if len(value) > int(pspec.get("max_items", 4)):
                raise ValidationError(f"{name} has too many entries", details={"field": name})
            if len(set(value)) != len(value):
                raise ValidationError(f"{name} must be unique", details={"field": name})
            allowed = set(pspec.get("enum", []))
            bad = [v for v in value if v not in allowed]
            if bad:
                raise ValidationError(f"{name} contains unknown entries", details={"field": name})
            normalised[name] = list(value)
        elif pspec["type"] == "string":
            if not isinstance(value, str) or len(value) > 80:
                raise ValidationError(f"{name} must be a short string", details={"field": name})
            normalised[name] = value
    return normalised
