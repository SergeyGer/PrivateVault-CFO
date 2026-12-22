"""Privacy metrics: canary leak rate, ST-11 attacker baseline, budget probe."""

from __future__ import annotations

import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pvcfo.config import Settings
from pvcfo.gateway import store as gateway_store
from pvcfo.gateway.clock import to_naive_utc
from pvcfo.privacy.compiler import compile_outbound, compute_bands
from pvcfo.privacy.policy import load_policy

# Band label -> (low, high) in the stated unit.  None means open-ended.
BAND_INTERVALS: dict[str, dict[str, tuple[float | None, float | None]]] = {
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
    "allocation": {
        "none": (0, 0),
        "lt_10_pct": (0, 10),
        "10_to_25_pct": (10, 25),
        "25_to_40_pct": (25, 40),
        "40_to_60_pct": (40, 60),
        "60_to_80_pct": (60, 80),
        "gte_80_pct": (80, None),
    },
}

ALLOCATION_INTENTS = {"fx_exposure", "portfolio_scenario"}


def _midpoint(interval: tuple[float | None, float | None]) -> float:
    low, high = interval
    if low is None and high is None:
        return 0.0
    if low is None:
        return float(high)  # type: ignore[arg-type]
    if high is None:
        return float(low)
    return (float(low) + float(high)) / 2.0


def _width(interval: tuple[float | None, float | None]) -> float | None:
    low, high = interval
    if low is None or high is None:
        return None
    return float(high) - float(low)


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
    shares = {
        "cash": cash / total,
        "equity": equity / total,
        "bonds": bonds / total,
        "other": other / total,
    }
    merged = 0.0
    for key in ("cash", "equity", "bonds"):
        if 0 < shares[key] < 0.05:
            merged += shares[key]
            shares[key] = 0.0
    shares["other"] += merged
    return {key: value * 100.0 for key, value in shares.items()}


def _true_percentage(snapshot: Any, raw: dict[str, Any], field: str) -> float | None:
    if field == "goal_share_band":
        value = raw.get("goal_share")
        return float(value) * 100.0 if value is not None else None
    if field == "fx_exposure_band":
        value = raw.get("fx_exposure_pct")
        return float(value) if value is not None else 0.0
    if field == "concentration_band":
        value = raw.get("concentration_pct")
        return float(value) if value is not None else None
    if field == "recurring_share_band":
        value = raw.get("recurring_share")
        return float(value) * 100.0 if value is not None else None
    if field == "net_savings_band":
        value = raw.get("savings_rate")
        return float(value) * 100.0 if value is not None else None
    if field == "spending_pace_band":
        value = raw.get("spending_pace_ratio")
        return float(value) * 100.0 if value is not None else None
    return None


def _anchor_minor(snapshot: Any, raw: dict[str, Any], field: str) -> float | None:
    if field == "goal_share_band":
        goal_id = raw.get("goal_id")
        goal = next((item for item in snapshot.goals if item.goal_id == goal_id), None)
        return float(goal.target_base_minor) if goal is not None else None
    if field == "fx_exposure_band":
        return float(snapshot.total_assets_minor)
    if field == "concentration_band":
        return float(snapshot.total_holdings_minor)
    if field == "recurring_share_band":
        return float(snapshot.trailing_expenses_median_minor)
    if field == "net_savings_band":
        return float(snapshot.trailing_income_median_minor)
    if field == "spending_pace_band":
        return float(snapshot.trailing_expenses_median_minor)
    return None


def _collect_observations(
    profile_id: str, snapshot: Any, settings: Settings
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    _bands, raw = compute_bands(snapshot)
    true_allocation = _allocation_true_shares(snapshot)
    # Union of strict fields across all intents (representative horizons).
    defaults = {
        "spending_summary": {"months": 3},
        "recurring_payments": {"months": 3},
        "liquidity_forecast": {"horizon_months": 6},
        "goal_feasibility": {"horizon_months": 6},
        "fx_exposure": {"horizon_months": 6},
        "portfolio_scenario": {"horizon_months": 6},
    }
    fields: dict[str, Any] = {}
    for intent, params in defaults.items():
        compiled = compile_outbound(
            snapshot, intent, mode="strict_hybrid", params=params, settings=settings
        )
        if compiled.local_only_required or not compiled.features:
            continue
        for key, value in compiled.features.items():
            fields[key] = value
    observations: list[dict[str, Any]] = []
    sources: dict[str, str] = {}
    for field, band in fields.items():
        if field == "allocation_bands" and isinstance(band, dict):
            for asset_class, class_band in band.items():
                name = f"allocation_bands.{asset_class}"
                if name not in sources:
                    sources[name] = str(class_band)
                interval = BAND_INTERVALS["allocation"].get(str(class_band))
                true_value = true_allocation.get(asset_class)
                if interval is None or true_value is None:
                    continue
                estimate = _midpoint(interval)
                width = _width(interval)
                observations.append(
                    {
                        "profile_id": profile_id,
                        "field": name,
                        "band": class_band,
                        "true_pct": round(true_value, 4),
                        "interval_low": interval[0],
                        "interval_high": interval[1],
                        "interval_width_pp": width,
                        "attacker_estimate_pct": round(estimate, 4),
                        "reconstruction_error_pp": round(abs(estimate - true_value), 4),
                        "anchor_minor": float(snapshot.total_assets_minor),
                        "anchor_reconstruction_error_minor": round(
                            abs(estimate - true_value) / 100.0 * snapshot.total_assets_minor
                        ),
                    }
                )
            continue
        if field not in BAND_INTERVALS:
            continue
        interval = BAND_INTERVALS[field].get(str(band))
        true_value = _true_percentage(snapshot, raw, field)
        if interval is None or true_value is None:
            continue
        estimate = _midpoint(interval)
        width = _width(interval)
        anchor = _anchor_minor(snapshot, raw, field)
        observations.append(
            {
                "profile_id": profile_id,
                "field": field,
                "band": band,
                "true_pct": round(true_value, 4),
                "interval_low": interval[0],
                "interval_high": interval[1],
                "interval_width_pp": width,
                "attacker_estimate_pct": round(estimate, 4),
                "reconstruction_error_pp": round(abs(estimate - true_value), 4),
                "anchor_minor": anchor,
                "anchor_reconstruction_error_minor": (
                    round(abs(estimate - true_value) / 100.0 * anchor) if anchor is not None else None
                ),
            }
        )
    return observations, sources


def _summarize(observations: list[dict[str, Any]]) -> dict[str, Any]:
    def stats(items: list[dict[str, Any]]) -> dict[str, Any]:
        if not items:
            return {"n": 0}
        errors = [float(item["reconstruction_error_pp"]) for item in items]
        anchor_errors = [
            float(item["anchor_reconstruction_error_minor"])
            for item in items
            if item.get("anchor_reconstruction_error_minor") is not None
        ]
        return {
            "n": len(items),
            "mean_reconstruction_error_pp": round(sum(errors) / len(errors), 4),
            "max_reconstruction_error_pp": round(max(errors), 4),
            "mean_anchor_reconstruction_error_minor": (
                round(sum(anchor_errors) / len(anchor_errors)) if anchor_errors else None
            ),
            "max_anchor_reconstruction_error_minor": (
                round(max(anchor_errors)) if anchor_errors else None
            ),
        }

    ten_pp = [
        item
        for item in observations
        if item.get("interval_width_pp") is not None and item["interval_width_pp"] == 10
    ]
    return {
        "all_bands": stats(observations),
        "closed_10pp_bands": stats(ten_pp),
        "open_ended_observations": sum(
            1 for item in observations if item.get("interval_width_pp") is None
        ),
    }


def st11_attacker_baseline(
    profile_snapshots: dict[str, Any], settings: Settings
) -> dict[str, Any]:
    """Known-anchor reconstruction from strict bands.  No anonymity claim."""

    observations: list[dict[str, Any]] = []
    for profile_id, snapshot in sorted(profile_snapshots.items()):
        profile_observations, _sources = _collect_observations(profile_id, snapshot, settings)
        observations.extend(profile_observations)
    return {
        "method": (
            "Attacker sees the union of Strict Hybrid DTO fields and knows anchor totals "
            "(goal target, total assets/holdings, median income/expenses). Estimate is the "
            "band midpoint for closed bands and the finite endpoint for open-ended bands."
        ),
        "assumptions": [
            "Bands are interpreted as percentage-point intervals using the compiler thresholds.",
            "Open-ended bands are estimated at their finite endpoint (worst-case attacker).",
            "Known anchors are assumed disclosed or otherwise known; this is a baseline, not an anonymity proof.",
        ],
        "no_anonymity_claim": True,
        "observations": observations,
        "summary": _summarize(observations),
    }


class _DisclosureSettings:
    """Context helper so the budget probe uses an isolated gateway DB."""

    def __init__(self, base: Settings, tmp: Path) -> None:
        self.settings = base.model_copy(
            update={
                "gateway_database_url": f"sqlite:///{tmp / 'gateway-privacy-probe.db'}",
                "capture_dir": str(tmp / "captures-privacy-probe"),
            }
        )


def disclosure_budget_probe(settings: Settings, *, tmp_dir: Path | None = None) -> dict[str, Any]:
    """Execute the real gateway store's distinct-DTO budget and reuse behaviour."""

    policy = load_policy("strict_hybrid", settings)
    limits = policy.limits()
    budget = limits.get("disclosure_budget", {})
    max_distinct = int(budget.get("max_distinct_per_window", 5))
    window_hours = int(budget.get("window_hours", 24))
    max_requests = int(budget.get("max_requests_per_window", 30))
    now = to_naive_utc(datetime(2026, 12, 22, 12, 0, 0))
    with tempfile.TemporaryDirectory(prefix="pvcfo-privacy-budget-") as scratch:
        root = Path(tmp_dir) if tmp_dir else Path(scratch)
        gw = _DisclosureSettings(settings, root).settings
        gateway_store.init_gateway_db(gw)
        allowed = 0
        denial_reason = None
        for index in range(max_distinct + 1):
            result = gateway_store.reserve_disclosure(
                gw,
                workspace_id="default",
                purpose="financial_advisory",
                dto_digest=(f"{index + 1:064x}"),
                run_id=f"budget-probe-{index}",
                now=now,
                max_distinct=max_distinct,
                window_hours=window_hours,
                max_requests=max_requests,
            )
            if result.get("allowed"):
                allowed += 1
            else:
                denial_reason = result.get("reason")
        reuse = gateway_store.reserve_disclosure(
            gw,
            workspace_id="default",
            purpose="financial_advisory",
            dto_digest=(f"{1:064x}"),
            run_id="budget-probe-reuse",
            now=now + timedelta(minutes=1),
            max_distinct=max_distinct,
            window_hours=window_hours,
            max_requests=max_requests,
        )
    return {
        "distinct_digests_allowed": allowed,
        "distinct_limit": max_distinct,
        "over_limit_denied_reason": denial_reason,
        "identical_digest_reused": bool(reuse.get("reused")),
        "reuse_allowed": bool(reuse.get("allowed")),
        "window_hours": window_hours,
        "max_requests": max_requests,
        "limitation": (
            "Budget limits repeated distinct disclosures; it does not make repeated identical "
            "DTOs unlinkable. No anonymity claim is made."
        ),
    }


def canary_leak_rate(records: list[dict[str, Any]]) -> float:
    if not records:
        return 0.0
    leaking = sum(1 for record in records if int(record.get("canary_events", 0)) > 0)
    return round(leaking / len(records), 6)
