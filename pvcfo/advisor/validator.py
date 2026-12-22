"""Deterministic local validation of untrusted cloud proposals (FR-13).

The cloud returns typed proposals only.  Every identifier is re-checked against
the local contract/snapshot, allocations are re-constrained, and target amounts
are recalculated locally with Decimal arithmetic.  Cloud-supplied numbers are
never trusted.  No action is ever executed.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from jsonschema import Draft202012Validator

from pvcfo.core.errors import PVCError
from pvcfo.ledger.types import FinancialSnapshot
from pvcfo.privacy import spec

PROPOSAL_TYPES_BY_INTENT: dict[str, tuple[str, ...]] = {
    intent: (("compare_scenarios", "allocation_plan") if intent == "portfolio_scenario" else ("compare_scenarios",))
    for intent in spec.INTENTS
}


class ProposalValidationError(PVCError):
    code = "PROPOSAL_INVALID"
    status_code = 422


@dataclass
class ValidationResult:
    valid: bool
    rejection_reasons: list[dict[str, str]] = field(default_factory=list)
    constraints_checked: list[str] = field(default_factory=list)
    recalculated: dict[str, Any] = field(default_factory=dict)
    proposal: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _reject(reasons: list[dict[str, str]], code: str, message: str) -> None:
    reasons.append({"code": code, "message": message})


def _safe_proposal(proposal: dict[str, Any]) -> dict[str, Any]:
    """Keep only known proposal keys (unknown data is never echoed)."""
    known = {
        "schema_version",
        "proposal_type",
        "scenario_ids",
        "candidate_actions",
        "reason_codes",
        "uncertainty",
        "allocations",
    }
    out: dict[str, Any] = {}
    for key in known:
        if key in proposal:
            out[key] = proposal[key]
    if isinstance(proposal.get("allocations"), list):
        out["allocations"] = [
            {"asset_class": a.get("asset_class"), "pct": a.get("pct")}
            for a in proposal["allocations"]
            if isinstance(a, dict)
        ]
    return out


def _current_allocation(snapshot: FinancialSnapshot) -> dict[str, int]:
    """Current asset-class values in base currency (same definitions as compiler)."""
    cash = max(0, snapshot.liquid_funds_minor)
    equity = bonds = other = 0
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
    total = snapshot.total_assets_minor
    represented = cash + equity + bonds + other
    if total > represented:
        other += total - represented
    return {"CASH": cash, "BONDS": bonds, "EQUITY": equity, "OTHER": other}


def validate_proposal(
    proposal: Any,
    *,
    intent: str,
    snapshot: FinancialSnapshot,
    dto: dict[str, Any] | None = None,
    constraints_checked: list[str] | None = None,
) -> ValidationResult:
    """Validate a cloud proposal against local contracts and snapshot constraints."""
    checked: list[str] = [
        "proposal_schema",
        "proposal_type_for_intent",
        "known_scenario_ids",
        "scenario_ids_within_consent",
        "known_actions_and_reason_codes",
    ]
    reasons: list[dict[str, str]] = []
    if not isinstance(proposal, dict):
        _reject(reasons, "PROPOSAL_NOT_OBJECT", "Cloud response is not a JSON object")
        return ValidationResult(False, reasons, checked, {})
    schema = spec.cloud_proposal_schema()
    try:
        Draft202012Validator(schema).validate(proposal)
    except Exception:  # noqa: BLE001 - report a stable code, never raw content
        _reject(reasons, "PROPOSAL_SCHEMA_INVALID", "Cloud proposal does not match the versioned contract")
        return ValidationResult(False, reasons, checked, {})
    safe = _safe_proposal(proposal)
    proposal_type = safe.get("proposal_type")
    allowed_types = PROPOSAL_TYPES_BY_INTENT.get(intent, ("compare_scenarios",))
    if proposal_type not in allowed_types:
        _reject(reasons, "PROPOSAL_TYPE_NOT_ALLOWED", "Proposal type is not allowed for this intent")
    dto = dto or {}
    dto_scenarios = dto.get("scenario_ids")
    proposed_scenarios = safe.get("scenario_ids", [])
    if dto_scenarios is not None:
        outside = [s for s in proposed_scenarios if s not in dto_scenarios]
        if outside:
            _reject(reasons, "SCENARIO_NOT_DISCLOSED", "Proposal references scenarios outside the consented disclosure")
    unknown_actions = [a for a in safe.get("candidate_actions", []) if a not in spec.CANDIDATE_ACTIONS]
    if unknown_actions:
        _reject(reasons, "UNKNOWN_ACTION", "Proposal references an unknown action")
    unknown_reasons = [r for r in safe.get("reason_codes", []) if r not in spec.REASON_CODES]
    if unknown_reasons:
        _reject(reasons, "UNKNOWN_REASON_CODE", "Proposal references an unknown reason code")

    recalculated: dict[str, Any] = {
        "snapshot_digest": snapshot.digest,
        "as_of": snapshot.as_of.isoformat(),
        "base_currency": snapshot.base_currency,
    }

    if proposal_type == "allocation_plan":
        checked.extend(
            [
                "allocations_non_negative",
                "allocations_sum_100",
                "allocation_classes_unique",
                "minimum_reserve_constraint",
                "concentration_constraint",
                "target_amounts_recalculated_locally",
            ]
        )
        allocations = safe.get("allocations") or []
        classes_seen: set[str] = set()
        pct_by_class: dict[str, Decimal] = {}
        for item in allocations:
            asset_class = item.get("asset_class")
            if asset_class not in spec.ALLOCATION_CLASSES:
                _reject(reasons, "UNKNOWN_ASSET_CLASS", "Allocation uses an unknown asset class")
                continue
            if asset_class in classes_seen:
                _reject(reasons, "DUPLICATE_ASSET_CLASS", "Allocation repeats an asset class")
            classes_seen.add(asset_class)
            pct = item.get("pct")
            if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not math.isfinite(float(pct)):
                _reject(reasons, "INVALID_ALLOCATION_PCT", "Allocation percentage is not a finite number")
                continue
            value = Decimal(str(pct))
            if value < Decimal(spec.MIN_ALLOCATION_RATIO_PCT):
                _reject(reasons, "NEGATIVE_ALLOCATION", "Allocation percentage is negative")
            if value > Decimal(spec.MAX_ALLOCATION_RATIO_PCT):
                _reject(reasons, "ALLOCATION_OVER_100", "Allocation percentage exceeds 100")
            pct_by_class[asset_class] = pct_by_class.get(asset_class, Decimal(0)) + value
        missing = [c for c in spec.ALLOCATION_CLASSES if c not in pct_by_class]
        for c in missing:
            pct_by_class[c] = Decimal(0)
        total_pct = sum(pct_by_class.values(), Decimal(0))
        tolerance = Decimal(str(spec.ALLOCATION_SUM_TOLERANCE_PCT))
        if abs(total_pct - Decimal(100)) > tolerance:
            _reject(
                reasons,
                "ALLOCATION_SUM_INVALID",
                f"Allocations must sum to 100% within {spec.ALLOCATION_SUM_TOLERANCE_PCT} pct points",
            )
        risk_profile = str(dto.get("risk_profile") or snapshot.risk_profile or "conservative")
        max_concentration = Decimal(str(spec.RISK_PROFILE_MAX_CONCENTRATION_PCT.get(risk_profile, 60.0)))
        largest = max(pct_by_class.values()) if pct_by_class else Decimal(0)
        if largest > max_concentration:
            _reject(
                reasons,
                "CONCENTRATION_LIMIT_EXCEEDED",
                f"Largest allocation exceeds the {risk_profile} concentration limit",
            )
        liquidity_band = dto.get("liquidity_runway_band")
        if liquidity_band is None:
            from pvcfo.privacy.compiler import compute_bands

            bands, _raw = compute_bands(snapshot)
            liquidity_band = bands.get("liquidity_runway_band")
        min_cash = Decimal(str(spec.LIQUIDITY_BAND_MIN_CASH_PCT.get(str(liquidity_band), 50.0)))
        if pct_by_class.get("CASH", Decimal(0)) < min_cash:
            _reject(
                reasons,
                "MINIMUM_RESERVE_VIOLATED",
                f"Cash allocation is below the minimum reserve for liquidity band {liquidity_band}",
            )
        # Recalculate target amounts from local assets using Decimal arithmetic.
        total_assets = snapshot.total_assets_minor
        current = _current_allocation(snapshot)
        target: dict[str, int] = {}
        delta: dict[str, int] = {}
        for asset_class in spec.ALLOCATION_CLASSES:
            amount = int(
                (Decimal(total_assets) * pct_by_class[asset_class] / Decimal(100)).to_integral_value(
                    rounding=ROUND_HALF_UP
                )
            )
            target[asset_class] = amount
            delta[asset_class] = amount - current[asset_class]
        recalculated.update(
            {
                "allocation_pct": {k: str(v) for k, v in pct_by_class.items()},
                "total_assets_base_minor": total_assets,
                "current_allocation_base_minor": current,
                "target_allocation_base_minor": target,
                "delta_base_minor": delta,
                "max_concentration_pct": str(max_concentration),
                "minimum_cash_pct": str(min_cash),
                "liquidity_runway_band": liquidity_band,
                "risk_profile": risk_profile,
                "assumptions": ["Taxes, transaction costs and fees are not modelled in target allocations."],
            }
        )
    else:
        recalculated.update(
            {
                "local_net_worth_minor": snapshot.net_worth_minor,
                "local_total_assets_minor": snapshot.total_assets_minor,
                "local_liquid_funds_minor": snapshot.liquid_funds_minor,
                "local_scenarios": proposed_scenarios,
                "note": "Numeric scenario results are computed locally; cloud-supplied numbers are not accepted.",
            }
        )
    return ValidationResult(
        valid=not reasons,
        rejection_reasons=reasons,
        constraints_checked=checked,
        recalculated=recalculated,
        proposal=safe,
    )
