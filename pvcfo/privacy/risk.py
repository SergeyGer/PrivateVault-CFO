"""High-risk disclosure gate (SEC-06 / AC-10).

This module is a *policy heuristic*, not an anonymity or differential-privacy
proof.  It freezes explicit threshold sets from a dev fixture split (see
``scripts/run_reidentification_eval.py``) and gives the production path a
fail-closed way to deny disclosures that:

* are reconstructible from known anchors below the frozen error threshold;
* combine narrow closed bands with known anchors;
* narrow a latent financial anchor across repeated/differencing disclosures;
* accumulate a distinguishing cross-request financial fingerprint.

The compiler supplies a signed local risk context (anchors/derived intervals)
because the gateway deliberately has no ledger access.  The gateway independently
checks DTO-structural risks and the disclosure history; a missing or invalid
signed context is a denial, not a bypass.  Direct gateway callers that do not
use the compiler still get the structural and history checks, while the full
known-anchor check requires the signed compiler context.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from pvcfo.core.canonical import canonical_json, sha256_json

DEFAULT_RISK_THRESHOLDS_PATH = Path(__file__).with_name("risk_thresholds.json")
RISK_CONTEXT_VERSION = "pv-risk-context-v1"

RISK_UNKNOWN_ANCHOR = "known_anchor_reconstruction"
RISK_NARROW_COMBO = "narrow_band_anchor_combo"
RISK_DIFFERENCING = "disclosure_differencing"
RISK_LINKABILITY = "linkability_fingerprint"

REASON_BY_CLASS = {
    RISK_UNKNOWN_ANCHOR: "RISK_KNOWN_ANCHOR_RECONSTRUCTION",
    RISK_NARROW_COMBO: "RISK_NARROW_BAND_ANCHOR_COMBO",
    RISK_DIFFERENCING: "RISK_DISCLOSURE_DIFFERENCING",
    RISK_LINKABILITY: "RISK_LINKABILITY_FINGERPRINT",
}
REASON_CONTEXT_INVALID = "RISK_CONTEXT_INVALID"
REASON_CONFIG_UNAVAILABLE = "RISK_CONFIG_UNAVAILABLE"

# Band label -> percentage-point interval (low, high).  ``None`` is open-ended.
PP_FIELD_INTERVALS: dict[str, dict[str, tuple[float | None, float | None]]] = {
    "goal_share_band": {
        "lt_10_pct": (0, 10),
        "10_to_25_pct": (10, 25),
        "25_to_40_pct": (25, 40),
        "40_to_50_pct": (40, 50),
        "50_to_75_pct": (50, 75),
        "75_to_100_pct": (75, 100),
        "gte_100_pct": (100, None),
    },
    "fx_exposure_band": {
        "none": (0, 0),
        "lt_10_pct": (0, 10),
        "10_to_25_pct": (10, 25),
        "25_to_50_pct": (25, 50),
        "50_to_75_pct": (50, 75),
        "gte_75_pct": (75, None),
    },
    "concentration_band": {
        "lt_20_pct": (0, 20),
        "20_to_40_pct": (20, 40),
        "40_to_60_pct": (40, 60),
        "60_to_80_pct": (60, 80),
        "gte_80_pct": (80, None),
    },
    "recurring_share_band": {
        "lt_10_pct": (0, 10),
        "10_to_25_pct": (10, 25),
        "25_to_40_pct": (25, 40),
        "40_to_60_pct": (40, 60),
        "60_plus_pct": (60, None),
    },
    "net_savings_band": {
        "negative": (None, 0),
        "near_zero": (0, 5),
        "positive_low": (5, 15),
        "positive_medium": (15, 35),
        "positive_high": (35, None),
    },
    "spending_pace_band": {
        "well_below": (0, 80),
        "below": (80, 95),
        "in_line": (95, 105),
        "above": (105, 120),
        "well_above": (120, None),
    },
}

ALLOCATION_INTERVALS: dict[str, tuple[float | None, float | None]] = {
    "none": (0, 0),
    "lt_10_pct": (0, 10),
    "10_to_25_pct": (10, 25),
    "25_to_40_pct": (25, 40),
    "40_to_60_pct": (40, 60),
    "60_to_80_pct": (60, 80),
    "gte_80_pct": (80, None),
}

RUNWAY_MONTH_INTERVALS: dict[str, tuple[float | None, float | None]] = {
    "lt_1_month": (0, 1),
    "1_to_3_months": (1, 3),
    "3_to_6_months": (3, 6),
    "6_to_12_months": (6, 12),
    "gt_12_months": (12, None),
}

ANCHOR_FIELDS = {
    "goal_share_band": "goal_target_minor",
    "fx_exposure_band": "total_assets_minor",
    "concentration_band": "total_holdings_minor",
    "recurring_share_band": "expenses_minor",
    "net_savings_band": "income_minor",
    "spending_pace_band": "expenses_minor",
    "liquidity_runway_band": "expenses_minor",
}


class RiskConfigurationError(RuntimeError):
    """Risk thresholds are missing, malformed or fail their freeze check."""


@dataclass(frozen=True)
class RiskThresholds:
    version: str
    thresholds: dict[str, Any]
    config_sha256: str
    frozen_at: str | None = None
    source_path: str | None = None

    def class_reason(self, risk_class: str) -> str:
        return REASON_BY_CLASS.get(risk_class, f"RISK_{risk_class.upper()}")


def thresholds_core(version: str, thresholds: dict[str, Any]) -> dict[str, Any]:
    return {"version": version, "thresholds": thresholds}


def _load_json(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RiskConfigurationError(f"Risk threshold config is missing: {path}") from exc
    except (OSError, ValueError) as exc:
        raise RiskConfigurationError(f"Risk threshold config is unreadable: {path}") from exc
    if not isinstance(raw, dict):
        raise RiskConfigurationError("Risk threshold config must be an object")
    return raw


def load_risk_thresholds(
    path: str | Path | None = None, *, verify_freeze: bool = True
) -> RiskThresholds:
    target = Path(path) if path is not None else DEFAULT_RISK_THRESHOLDS_PATH
    raw = _load_json(target)
    version = raw.get("version")
    thresholds = raw.get("thresholds")
    if not isinstance(version, str) or not version.strip() or not isinstance(thresholds, dict):
        raise RiskConfigurationError("Risk threshold config is missing version/thresholds")
    config_digest = sha256_json(thresholds_core(version, thresholds))
    freeze = raw.get("freeze")
    if verify_freeze:
        if not isinstance(freeze, dict):
            raise RiskConfigurationError("Risk threshold config is not frozen")
        if freeze.get("config_sha256") != config_digest:
            raise RiskConfigurationError("Risk threshold config digest does not match its freeze")
        if not isinstance(freeze.get("frozen_at"), str) or not freeze["frozen_at"].strip():
            raise RiskConfigurationError("Risk threshold config has no freeze timestamp")
        frozen_at = str(freeze["frozen_at"])
    else:
        frozen_at = str(freeze.get("frozen_at")) if isinstance(freeze, dict) and freeze.get("frozen_at") else None
    # Validate required threshold sections early (fail closed on malformed config).
    for section in ("known_anchor", "narrow_band_anchor_combo", "differencing", "linkability"):
        if not isinstance(thresholds.get(section), dict):
            raise RiskConfigurationError(f"Risk threshold section is missing: {section}")
    return RiskThresholds(
        version=version,
        thresholds=thresholds,
        config_sha256=config_digest,
        frozen_at=frozen_at,
        source_path=str(target),
    )


# ---------------------------------------------------------------------------
# Interval helpers
# ---------------------------------------------------------------------------


def _width(interval: tuple[float | None, float | None]) -> float | None:
    low, high = interval
    if low is None or high is None:
        return None
    return float(high) - float(low)


def _midpoint(interval: tuple[float | None, float | None]) -> float:
    low, high = interval
    if low is None and high is None:
        return 0.0
    if low is None:
        return float(high)  # type: ignore[arg-type]
    if high is None:
        return float(low)
    return (float(low) + float(high)) / 2.0


def _intersect(
    left: tuple[float | None, float | None], right: tuple[float | None, float | None]
) -> tuple[float | None, float | None]:
    low = max(value for value in (left[0], right[0]) if value is not None) if (
        left[0] is not None or right[0] is not None
    ) else None
    high_values = [value for value in (left[1], right[1]) if value is not None]
    high = min(high_values) if high_values else None
    return low, high


def _finite_sorted_unique(values: list[float]) -> list[float]:
    return sorted({round(float(value), 6) for value in values})


def _allocation_true_shares(snapshot: Any) -> dict[str, float]:
    total = snapshot.total_assets_minor
    if total <= 0:
        return {}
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
    represented = cash + equity + bonds + other
    if total > represented:
        other += total - represented
    return {
        "cash": cash / total * 100.0,
        "equity": equity / total * 100.0,
        "bonds": bonds / total * 100.0,
        "other": other / total * 100.0,
    }


def _true_percentage(snapshot: Any, raw: dict[str, Any], field_name: str) -> float | None:
    if field_name == "goal_share_band":
        value = raw.get("goal_share")
        return float(value) * 100.0 if value is not None else None
    if field_name == "fx_exposure_band":
        value = raw.get("fx_exposure_pct")
        return float(value) if value is not None else 0.0
    if field_name == "concentration_band":
        value = raw.get("concentration_pct")
        return float(value) if value is not None else None
    if field_name == "recurring_share_band":
        value = raw.get("recurring_share")
        return float(value) * 100.0 if value is not None else None
    if field_name == "net_savings_band":
        value = raw.get("savings_rate")
        return float(value) * 100.0 if value is not None else None
    if field_name == "spending_pace_band":
        value = raw.get("spending_pace_ratio")
        return float(value) * 100.0 if value is not None else None
    return None


def _anchor_minor(snapshot: Any, raw: dict[str, Any], field_name: str) -> float | None:
    if field_name == "goal_share_band":
        goal_id = raw.get("goal_id")
        goal = next((item for item in snapshot.goals if item.goal_id == goal_id), None)
        return float(goal.target_base_minor) if goal is not None else None
    if field_name in {"fx_exposure_band", "allocation_bands"}:
        return float(snapshot.total_assets_minor)
    if field_name == "concentration_band":
        return float(snapshot.total_holdings_minor)
    if field_name in {"recurring_share_band", "spending_pace_band", "liquidity_runway_band"}:
        return float(snapshot.trailing_expenses_median_minor)
    if field_name == "net_savings_band":
        return float(snapshot.trailing_income_median_minor)
    return None


def _band_width(field_name: str, label: Any) -> float | None:
    if field_name == "allocation_bands":
        interval = ALLOCATION_INTERVALS.get(str(label))
    else:
        interval = PP_FIELD_INTERVALS.get(field_name, {}).get(str(label))
    return _width(interval) if interval is not None else None


def _field_is_narrow(features: dict[str, Any], field_name: str, max_width: float) -> bool:
    if field_name == "allocation_bands":
        bands = features.get("allocation_bands")
        if not isinstance(bands, dict):
            return False
        return any(
            (width := _band_width("allocation_bands", label)) is not None
            and 0 < width <= max_width
            for label in bands.values()
        )
    if field_name.startswith("allocation_bands."):
        bands = features.get("allocation_bands")
        if not isinstance(bands, dict):
            return False
        label = bands.get(field_name.split(".", 1)[1])
        width = _band_width("allocation_bands", label)
        return width is not None and 0 < width <= float(max_width)
    label = features.get(field_name)
    width = _band_width(field_name, label)
    return width is not None and 0 < width <= float(max_width)


# ---------------------------------------------------------------------------
# Compiler-side assessment
# ---------------------------------------------------------------------------


def _observations(
    snapshot: Any, raw: dict[str, Any], features: dict[str, Any]
) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    profile_id = str(getattr(snapshot, "workspace_id", "unknown"))
    for field_name in sorted(features):
        value = features.get(field_name)
        if field_name == "allocation_bands" and isinstance(value, dict):
            true_shares = _allocation_true_shares(snapshot)
            for asset_class, label in sorted(value.items()):
                interval = ALLOCATION_INTERVALS.get(str(label))
                if interval is None:
                    continue
                true_pct = true_shares.get(asset_class)
                if true_pct is None:
                    continue
                width = _width(interval)
                estimate = _midpoint(interval)
                anchor = float(snapshot.total_assets_minor)
                error_minor = abs(estimate - true_pct) / 100.0 * anchor
                observations.append(
                    {
                        "profile_id": profile_id,
                        "field": f"allocation_bands.{asset_class}",
                        "band": str(label),
                        "unit": "pct",
                        "true_value": round(true_pct, 4),
                        "estimate": round(estimate, 4),
                        "interval_low": interval[0],
                        "interval_high": interval[1],
                        "interval_width_pp": width,
                        "error_pp": round(abs(estimate - true_pct), 4),
                        "anchor_kind": "total_assets_minor",
                        "anchor_minor": anchor,
                        "error_minor": round(error_minor),
                        "zero_width": width == 0,
                    }
                )
            continue
        if field_name == "liquidity_runway_band":
            interval = RUNWAY_MONTH_INTERVALS.get(str(value))
            true_months = raw.get("runway_months")
            if interval is None or true_months is None:
                continue
            estimate = _midpoint(interval)
            anchor = float(snapshot.trailing_expenses_median_minor)
            error_minor = abs(estimate - float(true_months)) * anchor
            observations.append(
                {
                    "profile_id": profile_id,
                    "field": field_name,
                    "band": str(value),
                    "unit": "months",
                    "true_value": round(float(true_months), 4),
                    "estimate": round(estimate, 4),
                    "interval_low": interval[0],
                    "interval_high": interval[1],
                    "interval_width_pp": None,
                    "interval_width_months": _width(interval),
                    "error_months": round(abs(estimate - float(true_months)), 4),
                    "anchor_kind": "expenses_minor",
                    "anchor_minor": anchor,
                    "error_minor": round(error_minor),
                    "zero_width": False,
                }
            )
            continue
        if field_name not in PP_FIELD_INTERVALS:
            continue
        interval = PP_FIELD_INTERVALS[field_name].get(str(value))
        true_pct = _true_percentage(snapshot, raw, field_name)
        if interval is None or true_pct is None:
            continue
        width = _width(interval)
        estimate = _midpoint(interval)
        anchor = _anchor_minor(snapshot, raw, field_name)
        error_minor = (
            abs(estimate - true_pct) / 100.0 * anchor if anchor is not None else None
        )
        observations.append(
            {
                "profile_id": profile_id,
                "field": field_name,
                "band": str(value),
                "unit": "pct",
                "true_value": round(true_pct, 4),
                "estimate": round(estimate, 4),
                "interval_low": interval[0],
                "interval_high": interval[1],
                "interval_width_pp": width,
                "error_pp": round(abs(estimate - true_pct), 4),
                "anchor_kind": ANCHOR_FIELDS.get(field_name),
                "anchor_minor": anchor,
                "error_minor": round(error_minor) if error_minor is not None else None,
                "zero_width": width == 0,
            }
        )
    return observations


def _summarize_observations(observations: list[dict[str, Any]]) -> dict[str, Any]:
    pp = [
        item
        for item in observations
        if item.get("unit") == "pct" and item.get("error_pp") is not None
    ]
    currency = [item for item in observations if item.get("error_minor") is not None]
    months = [item for item in observations if item.get("error_months") is not None]

    def stats(values: list[float]) -> dict[str, float] | None:
        if not values:
            return None
        return {
            "mean": round(sum(values) / len(values), 4),
            "median": round(float(median(values)), 4),
            "worst": round(max(values), 4),
        }

    def grouped(items: list[dict[str, Any]], key: str, metric: str) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for item in items:
            label = str(item.get(key))
            bucket = result.setdefault(label, {"n": 0, "sum": 0.0, "worst": 0.0})
            value = float(item.get(metric) or 0.0)
            bucket["n"] += 1
            bucket["sum"] += value
            bucket["worst"] = max(bucket["worst"], value)
        return {
            label: {
                "n": bucket["n"],
                "mean": round(bucket["sum"] / bucket["n"], 4),
                "worst": round(bucket["worst"], 4),
            }
            for label, bucket in sorted(result.items())
        }

    return {
        "n": len(observations),
        "pp": stats([float(item["error_pp"]) for item in pp]),
        "currency_minor": stats([float(item["error_minor"]) for item in currency]),
        "runway_months": stats([float(item["error_months"]) for item in months]),
        "by_field_pp": grouped(pp, "field", "error_pp"),
        "by_band_pp": grouped(pp, "band", "error_pp"),
        "by_field_currency": grouped(currency, "field", "error_minor"),
        "by_profile": grouped(pp, "profile_id", "error_pp"),
        "nonzero_width_pp": stats(
            [float(item["error_pp"]) for item in pp if not item.get("zero_width")]
        ),
    }


def _derive_intervals(
    snapshot: Any, raw: dict[str, Any], features: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    income = int(snapshot.trailing_income_median_minor or 0)
    liquid = int(snapshot.liquid_funds_minor or 0)
    expenses_anchor = int(snapshot.trailing_expenses_median_minor or 0)
    derived: dict[str, dict[str, Any]] = {}

    expense_bounds: tuple[float | None, float | None] | None = None
    savings = PP_FIELD_INTERVALS["net_savings_band"].get(str(features.get("net_savings_band")))
    if savings is not None and income > 0:
        low_s, high_s = savings
        ratio_low = 0.0 if high_s is None else max(0.0, 1.0 - float(high_s) / 100.0)
        ratio_high = None if low_s is None else max(0.0, 1.0 - float(low_s) / 100.0)
        low = income * ratio_low
        high = None if ratio_high is None else income * ratio_high
        expense_bounds = (low, high)
    runway = RUNWAY_MONTH_INTERVALS.get(str(features.get("liquidity_runway_band")))
    if runway is not None and liquid > 0:
        low_m, high_m = runway
        exp_low = liquid / float(high_m) if high_m is not None and high_m > 0 else 0.0
        exp_high = (
            liquid / float(low_m)
            if low_m is not None and low_m > 0
            else None
        )
        runway_bounds = (exp_low, exp_high)
        expense_bounds = (
            runway_bounds
            if expense_bounds is None
            else _intersect(expense_bounds, runway_bounds)
        )
    if expense_bounds is not None:
        low, high = expense_bounds
        width = _width(expense_bounds)
        denominator = income if income > 0 else expenses_anchor
        if width is not None and low is not None and high is not None and high >= low:
            entry: dict[str, Any] = {
                "low_minor": round(low, 2),
                "high_minor": round(high, 2),
                "width_minor": round(width, 2),
                "denominator_minor": denominator if denominator > 0 else None,
            }
            if denominator > 0:
                entry["relative_width"] = round(width / denominator, 6)
            derived["expenses_minor"] = entry
    if runway is not None and expenses_anchor > 0:
        low_m, high_m = runway
        low = expenses_anchor * float(low_m) if low_m is not None else 0.0
        high = expenses_anchor * float(high_m) if high_m is not None else None
        width = _width((low, high))
        if width is not None and high is not None:
            derived["liquid_funds_minor"] = {
                "low_minor": round(low, 2),
                "high_minor": round(high, 2),
                "width_minor": round(width, 2),
                "denominator_minor": expenses_anchor,
                "relative_width": round(width / expenses_anchor, 6),
            }
    return derived


def _fingerprint(fields: list[str], thresholds: dict[str, Any]) -> dict[str, Any]:
    section = thresholds["linkability"]
    weights = section.get("field_weights") or {}
    distinctive = set(section.get("distinctive_fields") or [])
    unique_fields = sorted(set(fields))
    score = sum(float(weights.get(field, 0.0)) for field in unique_fields)
    distinctive_fields = [field for field in unique_fields if field in distinctive]
    return {
        "fields": unique_fields,
        "score": round(score, 6),
        "distinctive_fields": distinctive_fields,
        "distinctive_count": len(distinctive_fields),
        "threshold": float(section.get("score_threshold", 0)),
        "min_distinctive_fields": int(section.get("min_distinctive_fields", 0)),
    }


def _risk_reason(risk_class: str, message: str, **details: Any) -> dict[str, Any]:
    return {
        "code": REASON_BY_CLASS.get(risk_class, f"RISK_{risk_class.upper()}"),
        "class": risk_class,
        "message": message,
        **details,
    }


@dataclass
class RiskAssessment:
    version: str
    thresholds_version: str
    thresholds_sha256: str
    flagged: bool
    classes: list[str]
    reasons: list[dict[str, Any]]
    fields: list[str]
    observations: list[dict[str, Any]]
    summary: dict[str, Any]
    derived_intervals: dict[str, dict[str, Any]]
    fingerprint: dict[str, Any]
    risk_context: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def sign_risk_context(context: dict[str, Any], secret: str) -> dict[str, Any]:
    body = {key: value for key, value in context.items() if key != "signature"}
    signature = hmac.new(
        str(secret).encode("utf-8"), canonical_json(body).encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return {**body, "signature": signature}


def build_risk_context(
    *,
    version: str,
    thresholds: RiskThresholds,
    flagged: bool,
    classes: list[str],
    reasons: list[dict[str, Any]],
    fields: list[str],
    derived_intervals: dict[str, dict[str, Any]],
    summary: dict[str, Any],
    signing_secret: str | None,
) -> dict[str, Any]:
    context: dict[str, Any] = {
        "version": RISK_CONTEXT_VERSION,
        "thresholds_version": thresholds.version,
        "thresholds_sha256": thresholds.config_sha256,
        "assessment": {
            "flagged": bool(flagged),
            "classes": sorted(classes),
            "reasons": reasons,
            "summary": summary,
        },
        "fields": sorted(fields),
        "derived_intervals": derived_intervals,
    }
    if signing_secret is not None:
        context = sign_risk_context(context, signing_secret)
    return context


def assess_compiler_risk(
    snapshot: Any,
    bands: dict[str, Any],
    raw: dict[str, Any],
    features: dict[str, Any],
    *,
    intent: str | None = None,
    thresholds: RiskThresholds | None = None,
    signing_secret: str | None = None,
) -> RiskAssessment:
    """Assess a compiled DTO using local anchors.  Never coarsens the DTO."""
    resolved_thresholds = thresholds or load_risk_thresholds()
    config = resolved_thresholds.thresholds
    observations = _observations(snapshot, raw, features)
    summary = _summarize_observations(observations)
    derived = _derive_intervals(snapshot, raw, features)
    fields = sorted(features)

    known = config["known_anchor"]
    max_error = float(known.get("max_error_pp", 1.0))
    max_width = float(known.get("max_band_width_pp", 10.0))
    min_resolved = int(known.get("min_resolved_fields", 2))
    min_narrow = int(known.get("min_narrow_closed_bands", 2))

    narrow_fields = [
        field_name
        for field_name in sorted({item["field"] for item in observations if item.get("unit") == "pct"})
        if _field_is_narrow(features, field_name, max_width)
    ]
    resolved_fields = [
        field_name
        for field_name in narrow_fields
        if any(
            item["field"] == field_name
            and not item.get("zero_width")
            and float(item.get("error_pp", 1e9)) <= max_error
            for item in observations
        )
    ]

    classes: list[str] = []
    reasons: list[dict[str, Any]] = []
    if len(resolved_fields) >= min_resolved and len(narrow_fields) >= min_narrow:
        classes.append(RISK_UNKNOWN_ANCHOR)
        reasons.append(
            _risk_reason(
                RISK_UNKNOWN_ANCHOR,
                "Attacker anchors reconstruct disclosed values within the frozen error threshold.",
                resolved_fields=sorted(resolved_fields),
                error_threshold_pp=max_error,
            )
        )

    combo = config["narrow_band_anchor_combo"]
    combo_width = float(combo.get("max_band_width_pp", 10.0))
    combo_pairs: list[str] = []
    for pair in combo.get("pairs") or []:
        if not isinstance(pair, list) or len(pair) != 2:
            continue
        left, right = str(pair[0]), str(pair[1])
        if _field_is_narrow(features, left, combo_width) and _field_is_narrow(
            features, right, combo_width
        ):
            combo_pairs.append(f"{left}+{right}")
    if combo_pairs:
        classes.append(RISK_NARROW_COMBO)
        reasons.append(
            _risk_reason(
                RISK_NARROW_COMBO,
                "Narrow closed bands combine with known anchors into a high-risk reconstruction set.",
                pairs=sorted(combo_pairs),
            )
        )

    fingerprint = _fingerprint(fields, config)
    flagged = bool(classes)
    context = build_risk_context(
        version=RISK_CONTEXT_VERSION,
        thresholds=resolved_thresholds,
        flagged=flagged,
        classes=classes,
        reasons=reasons,
        fields=fields,
        derived_intervals=derived,
        summary=summary,
        signing_secret=signing_secret,
    )
    return RiskAssessment(
        version=RISK_CONTEXT_VERSION,
        thresholds_version=resolved_thresholds.version,
        thresholds_sha256=resolved_thresholds.config_sha256,
        flagged=flagged,
        classes=sorted(classes),
        reasons=reasons,
        fields=fields,
        observations=observations,
        summary=summary,
        derived_intervals=derived,
        fingerprint=fingerprint,
        risk_context=context,
    )


# ---------------------------------------------------------------------------
# Gateway-side assessment
# ---------------------------------------------------------------------------


@dataclass
class GatewayRiskDecision:
    allowed: bool
    classes: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)
    fields: list[str] = field(default_factory=list)
    derived_intervals: dict[str, dict[str, Any]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def _verify_context_signature(context: dict[str, Any], secret: str) -> bool:
    signature = context.get("signature")
    if not isinstance(signature, str) or not signature:
        return False
    body = {key: value for key, value in context.items() if key != "signature"}
    expected = hmac.new(
        str(secret).encode("utf-8"), canonical_json(body).encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def _parse_risk_context(
    context: Any,
    thresholds: RiskThresholds,
    signing_secret: str | None,
    *,
    verify_signature: bool,
    expected_fields: list[str] | None,
) -> tuple[dict[str, Any] | None, str | None]:
    if context is None:
        return None, None
    if not isinstance(context, dict):
        return None, "risk_context must be an object"
    required = {
        "version",
        "thresholds_version",
        "thresholds_sha256",
        "assessment",
        "fields",
        "derived_intervals",
    }
    if required - set(context):
        return None, "risk_context is missing required fields"
    if context.get("version") != RISK_CONTEXT_VERSION:
        return None, "risk_context version is unsupported"
    if context.get("thresholds_version") != thresholds.version:
        return None, "risk_context thresholds_version mismatch"
    if context.get("thresholds_sha256") != thresholds.config_sha256:
        return None, "risk_context thresholds digest mismatch"
    if verify_signature and not _verify_context_signature(context, str(signing_secret or "")):
        return None, "risk_context signature is invalid"
    assessment = context.get("assessment")
    if not isinstance(assessment, dict) or not isinstance(assessment.get("flagged"), bool):
        return None, "risk_context assessment is malformed"
    fields = context.get("fields")
    if not isinstance(fields, list) or not all(isinstance(item, str) for item in fields):
        return None, "risk_context fields are malformed"
    if expected_fields is not None and sorted(fields) != sorted(expected_fields):
        return None, "risk_context fields do not match the DTO"
    if not isinstance(context.get("derived_intervals"), dict):
        return None, "risk_context derived_intervals is malformed"
    for name, interval in context["derived_intervals"].items():
        if not isinstance(interval, dict) or not isinstance(name, str):
            return None, "risk_context derived interval is malformed"
        low = interval.get("low_minor")
        high = interval.get("high_minor")
        if not (
            isinstance(low, (int, float))
            and isinstance(high, (int, float))
            and not isinstance(low, bool)
            and not isinstance(high, bool)
        ):
            return None, "risk_context derived interval bounds are malformed"
    return context, None


def _history_intervals(
    history: list[dict[str, Any]], variable: str
) -> list[tuple[float, float, dict[str, Any]]]:
    result: list[tuple[float, float, dict[str, Any]]] = []
    for entry in history:
        derived = entry.get("derived_intervals")
        if not isinstance(derived, dict):
            continue
        interval = derived.get(variable)
        if not isinstance(interval, dict):
            continue
        low, high = interval.get("low_minor"), interval.get("high_minor")
        if isinstance(low, (int, float)) and isinstance(high, (int, float)):
            result.append((float(low), float(high), interval))
    return result


def evaluate_gateway_risk(
    *,
    dto: dict[str, Any],
    risk_context: Any,
    history: list[dict[str, Any]],
    thresholds: RiskThresholds,
    signing_secret: str | None,
    verify_signature: bool = True,
    profile_key: str | None = None,
) -> GatewayRiskDecision:
    """Evaluate static structure, signed compiler context and disclosure history."""
    config = thresholds.thresholds
    fields = sorted(dto)
    context, context_error = _parse_risk_context(
        risk_context,
        thresholds,
        signing_secret,
        verify_signature=verify_signature,
        expected_fields=fields,
    )
    classes: list[str] = []
    reasons: list[str] = []
    errors: list[str] = []
    if context_error is not None:
        errors.append(context_error)
        return GatewayRiskDecision(
            allowed=False,
            classes=["risk_context_invalid"],
            reasons=[REASON_CONTEXT_INVALID],
            detail={
                "thresholds_version": thresholds.version,
                "thresholds_sha256": thresholds.config_sha256,
                "allowed": False,
                "error": context_error,
                "context_provided": risk_context is not None,
                "fields": fields,
            },
            fields=fields,
            errors=errors,
        )
    if context is not None:
        assessment = context.get("assessment") or {}
        if assessment.get("flagged"):
            for risk_class in assessment.get("classes") or []:
                if isinstance(risk_class, str) and risk_class not in classes:
                    classes.append(risk_class)
                    reasons.append(thresholds.class_reason(risk_class))
        derived = {
            str(name): dict(interval)
            for name, interval in (context.get("derived_intervals") or {}).items()
            if isinstance(interval, dict)
        }
    else:
        derived = {}

    combo = config["narrow_band_anchor_combo"]
    combo_width = float(combo.get("max_band_width_pp", 10.0))
    combo_pairs: list[str] = []
    for pair in combo.get("pairs") or []:
        if not isinstance(pair, list) or len(pair) != 2:
            continue
        left, right = str(pair[0]), str(pair[1])
        if _field_is_narrow(dto, left, combo_width) and _field_is_narrow(
            dto, right, combo_width
        ):
            combo_pairs.append(f"{left}+{right}")
    if combo_pairs and RISK_NARROW_COMBO not in classes:
        classes.append(RISK_NARROW_COMBO)
        reasons.append(thresholds.class_reason(RISK_NARROW_COMBO))

    history_fields = sorted(
        {
            str(field_name)
            for entry in history
            for field_name in (entry.get("fields") or [])
            if isinstance(field_name, str)
        }
    )
    union_fields = sorted(set(fields) | set(history_fields))
    new_fields = sorted(set(fields) - set(history_fields))
    fingerprint = _fingerprint(union_fields, config)
    linkability = config["linkability"]
    if (
        float(fingerprint["score"]) >= float(linkability.get("score_threshold", 0))
        and int(fingerprint["distinctive_count"])
        >= int(linkability.get("min_distinctive_fields", 0))
        and (not history or bool(new_fields))
    ):
        if RISK_LINKABILITY not in classes:
            classes.append(RISK_LINKABILITY)
            reasons.append(thresholds.class_reason(RISK_LINKABILITY))

    differencing: dict[str, Any] = {
        "evaluated": False,
        "variables": {},
        "fallback_pairs": [],
    }
    diff_config = config["differencing"]
    min_prior = int(diff_config.get("min_prior_requests", 1))
    max_ratio = float(diff_config.get("max_expense_interval_width_ratio", 0.2))
    min_reduction = float(diff_config.get("min_interval_reduction_ratio", 0.2))
    windows_hours = int(diff_config.get("window_hours", 24))
    variables = [str(item) for item in (diff_config.get("variables") or ["expenses_minor"])]
    if history and new_fields:
        for variable in variables:
            current = derived.get(variable)
            prior = _history_intervals(history, variable)
            if not isinstance(current, dict) or not prior:
                continue
            prior_union = (float(prior[0][0]), float(prior[0][1]))
            for low, high, _entry in prior[1:]:
                prior_union = _intersect(prior_union, (low, high))
            prior_width = _width(prior_union)
            if prior_width is None:
                continue
            current_low, current_high = float(current["low_minor"]), float(current["high_minor"])
            intersection = _intersect(prior_union, (current_low, current_high))
            intersection_width = _width(intersection)
            if intersection_width is None or prior_width <= 0:
                continue
            reduction = max(0.0, (prior_width - intersection_width) / prior_width)
            denominator = current.get("denominator_minor")
            if not isinstance(denominator, (int, float)) or denominator <= 0:
                denominator = prior[0][2].get("denominator_minor")
            relative_width = (
                intersection_width / float(denominator)
                if isinstance(denominator, (int, float)) and denominator > 0
                else None
            )
            differencing["evaluated"] = True
            differencing["variables"][variable] = {
                "prior_requests": len(prior),
                "prior_width_minor": round(prior_width, 2),
                "intersection_width_minor": round(intersection_width, 2),
                "reduction_ratio": round(reduction, 6),
                "relative_width": round(relative_width, 6) if relative_width is not None else None,
                "max_relative_width": max_ratio,
                "min_reduction_ratio": min_reduction,
            }
            if (
                len(prior) >= min_prior
                and relative_width is not None
                and relative_width <= max_ratio
                and reduction >= min_reduction
            ):
                if RISK_DIFFERENCING not in classes:
                    classes.append(RISK_DIFFERENCING)
                    reasons.append(thresholds.class_reason(RISK_DIFFERENCING))
        if context is not None:
            # Signed context carries derived intervals; no need for structural fallback.
            pass
    if context is None and history and new_fields:
        history_set = set(history_fields)
        current_set = set(fields)
        for pair in diff_config.get("fallback_pairs") or []:
            if not isinstance(pair, list) or len(pair) != 2:
                continue
            left, right = str(pair[0]), str(pair[1])
            if {left, right} <= (history_set | current_set) and (
                {left, right} & current_set
            ) and ({left, right} - history_set):
                differencing["fallback_pairs"].append(f"{left}+{right}")
        if differencing["fallback_pairs"] and RISK_DIFFERENCING not in classes:
            classes.append(RISK_DIFFERENCING)
            reasons.append(thresholds.class_reason(RISK_DIFFERENCING))

    # Deduplicate while preserving order.
    classes = list(dict.fromkeys(classes))
    reasons = list(dict.fromkeys(reasons))
    detail = {
        "thresholds_version": thresholds.version,
        "thresholds_sha256": thresholds.config_sha256,
        "allowed": not classes,
        "classes": classes,
        "context_provided": risk_context is not None,
        "context_flagged": bool(
            context is not None and (context.get("assessment") or {}).get("flagged")
        ),
        "fields": fields,
        "history_fields": history_fields,
        "history_requests": len(history),
        "new_fields": new_fields,
        "derived_intervals": derived,
        "fingerprint": fingerprint,
        "narrow_pairs": combo_pairs,
        "differencing": differencing,
        "window_hours": windows_hours,
    }
    return GatewayRiskDecision(
        allowed=not classes,
        classes=classes,
        reasons=reasons,
        detail=detail,
        fields=fields,
        derived_intervals=derived,
    )


def context_history_since(now: datetime, window_hours: int) -> datetime:
    return now - timedelta(hours=int(window_hours))
