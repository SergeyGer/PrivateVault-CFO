"""Build recurring/anomaly labels and forecast holdout series."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

from pvcfo.synthetic.builder import ProfileResult
from pvcfo.synthetic.common import (
    AS_OF,
    HISTORY_END,
    add_months,
    history_months,
    month_key,
)
from pvcfo.synthetic.profiles import PROFILES

CADENCE_FACTOR: dict[str, Decimal] = {
    "monthly": Decimal(1),
    "quarterly": Decimal(1) / Decimal(3),
    "annual": Decimal(1) / Decimal(12),
}


def _round_half_up(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def _base_amount(row: Any, fx_table: Any) -> int:
    return fx_table.convert_minor(
        abs(int(row.ledger_amount_minor)),
        str(row.currency),
        "EUR",
        row.booking_date,
    )


def build_recurring_labels(
    results: dict[str, ProfileResult], fx_table: Any
) -> dict[str, Any]:
    labels: dict[str, dict[str, Any]] = {}
    series_entries: list[dict[str, Any]] = []
    all_meta: dict[str, dict[str, Any]] = {}
    rows_by_series: dict[str, list[Any]] = defaultdict(list)
    for result in results.values():
        all_meta.update(result.series_meta)
        for row in result.rows:
            if row.recurring:
                if not row.series_id:
                    raise AssertionError(f"Missing series id for {row.tx_key}")
                labels[row.tx_key] = {
                    "series_id": row.series_id,
                    "cadence": all_meta[row.series_id]["cadence"],
                }
                rows_by_series[row.series_id].append(row)
    for series_id in sorted(all_meta):
        meta = all_meta[series_id]
        rows = sorted(rows_by_series[series_id], key=lambda row: row.tx_key)
        if not rows:
            continue
        base_amounts = sorted(_base_amount(row, fx_table) for row in rows)
        median_base = median(base_amounts)
        factor = CADENCE_FACTOR.get(meta["cadence"], Decimal(1))
        monthly_equivalent = _round_half_up(Decimal(str(median_base)) * factor)
        series_entries.append(
            {
                "series_id": series_id,
                "profile_id": meta["profile_id"],
                "account_key": meta["account_key"],
                "merchant_key": meta["merchant_key"],
                "counterparty": meta["counterparty"],
                "category": meta["category"],
                "kind": meta["kind"],
                "cadence": meta["cadence"],
                "currency": meta["currency"],
                "occurrences": len(rows),
                "first_date": rows[0].booking_date.isoformat(),
                "last_date": rows[-1].booking_date.isoformat(),
                "median_amount_base_minor": _round_half_up(Decimal(str(median_base))),
                "monthly_equivalent_base_minor": int(monthly_equivalent),
                "tx_keys": [row.tx_key for row in rows],
            }
        )
    return {
        "schema_version": "1.0",
        "corpus_version": "corpus_v1",
        "base_currency": "EUR",
        "as_of": AS_OF.isoformat(),
        "method": (
            "Series = (account, merchant-like counterparty, currency). Recurring "
            "rows are generated from a fixed cadence schedule. Monthly equivalent "
            "= round_half_up(median(abs(ledger_amount) in base at booking-date FX) "
            "/ cadence_months); cadence_months: monthly=1, quarterly=3, annual=12."
        ),
        "series": series_entries,
        "labels": labels,
    }


def build_anomaly_labels(
    results: dict[str, ProfileResult], fx_table: Any
) -> dict[str, Any]:
    labels: list[dict[str, Any]] = []
    for result in results.values():
        for row in result.rows:
            if not row.anomaly:
                continue
            labels.append(
                {
                    "tx_key": row.tx_key,
                    "profile_id": row.profile_id,
                    "account_key": row.account_key,
                    "booking_date": row.booking_date.isoformat(),
                    "counterparty": row.counterparty,
                    "category": row.category,
                    "amount_base_minor": _base_amount(row, fx_table),
                    "reason": row.anomaly_reason,
                    "label": "synthetic_injected_anomaly",
                }
            )
    labels.sort(key=lambda item: item["tx_key"])
    return {
        "schema_version": "1.0",
        "corpus_version": "corpus_v1",
        "base_currency": "EUR",
        "as_of": AS_OF.isoformat(),
        "method": (
            "Two large purchases per profile (shopping and travel) are injected "
            "as ground-truth outliers; anomaly=true on exactly these rows."
        ),
        "labels": labels,
    }


def build_forecast_holdouts(
    results: dict[str, ProfileResult], fx_table: Any
) -> dict[str, Any]:
    profiles_payload: dict[str, Any] = {}
    origin_months = ["2026-06", "2026-07", "2026-08"]
    for profile in PROFILES:
        if profile.profile_id not in results:
            continue
        result = results[profile.profile_id]
        months = history_months(profile.history_months)
        totals: dict[str, dict[str, int]] = {
            month_key(month): {"income": 0, "expenses": 0} for month in months
        }
        for row in result.rows:
            key = month_key(row.booking_date)
            if key not in totals:
                continue
            amount = fx_table.convert_minor(
                abs(int(row.ledger_amount_minor)),
                row.currency,
                "EUR",
                row.booking_date,
            )
            if row.kind == "income":
                totals[key]["income"] += amount
            elif row.kind == "expense":
                totals[key]["expenses"] += amount
        monthly = [
            {
                "month": month_key(month),
                "income_base_minor": totals[month_key(month)]["income"],
                "expenses_base_minor": totals[month_key(month)]["expenses"],
                "net_base_minor": totals[month_key(month)]["income"]
                - totals[month_key(month)]["expenses"],
            }
            for month in months
        ]
        origins: list[dict[str, Any]] = []
        for origin in origin_months:
            origin_date = date.fromisoformat(f"{origin}-01")
            # add_months returns first-of-month; format as YYYY-MM.
            targets = [
                f"{add_months(origin_date, step).year:04d}-{add_months(origin_date, step).month:02d}"
                for step in (1, 2, 3)
            ]
            origins.append(
                {
                    "origin_month": origin,
                    "train_through": origin,
                    "target_months": targets,
                }
            )
        profiles_payload[profile.profile_id] = {
            "split": profile.split,
            "history_start_month": month_key(months[0]),
            "history_end_month": month_key(months[-1]),
            "monthly": monthly,
            "holdout_origins": origins,
        }
    return {
        "schema_version": "1.0",
        "corpus_version": "corpus_v1",
        "base_currency": "EUR",
        "as_of": AS_OF.isoformat(),
        "history_end": HISTORY_END.isoformat(),
        "holdout_horizon_months": 3,
        "definition": (
            "Monthly income/expenses are base-currency sums of statement rows with "
            "kind income/expense (transfers excluded), converted at booking-date FX. "
            "Each holdout origin is the final training month; target months are the "
            "three chronological months after it."
        ),
        "profiles": profiles_payload,
    }
