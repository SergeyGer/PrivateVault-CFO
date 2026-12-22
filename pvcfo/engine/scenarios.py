"""Deterministic cash-flow scenario engine.

The engine models liquid cash only.  Income and expenses are held constant
each month unless an adjustment changes them; one-off purchases and interest
rate deltas are applied to the month in which they occur.  FX and asset shocks
change end-of-horizon net worth but never cash flow.  Taxes and fees are not
modelled.

Monte Carlo (optional) samples independent normal multipliers for monthly
income and expenses (coefficient of variation 10%, clipped at zero), reuses the
same shocked scenario logic, and reports the distribution of ending cash plus
the probability that cash ever falls below zero.  A fixed seed makes results
reproducible.
"""

from __future__ import annotations

import csv
import json
import random
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import sha256_json
from pvcfo.core.errors import FXRateError
from pvcfo.core.money import apply_rate_minor, normalise_currency
from pvcfo.core.timeutil import add_months, month_label, month_start, parse_date
from pvcfo.engine.errors import EngineInputError
from pvcfo.ledger.types import FinancialSnapshot

ALLOWED_SCENARIO_IDS: tuple[str, ...] = (
    "BASE",
    "INCOME_SHOCK",
    "EXPENSE_SHOCK",
    "PLANNED_PURCHASE",
    "FX_SHOCK",
    "ASSET_DRAWDOWN",
    "RATE_CHANGE",
    "STRESS",
)
ALLOWED_SCENARIO_TYPES: tuple[str, ...] = (
    "BASELINE",
    "INCOME_SHOCK",
    "EXPENSE_SHOCK",
    "PLANNED_PURCHASE",
    "FX_SHOCK",
    "ASSET_DRAWDOWN",
    "RATE_CHANGE",
    "STRESS",
)
ALLOWED_ADJUSTMENT_TYPES: tuple[str, ...] = (
    "INCOME_SHOCK",
    "EXPENSE_SHOCK",
    "PLANNED_PURCHASE",
    "FX_SHOCK",
    "ASSET_DRAWDOWN",
    "RATE_CHANGE",
)
DEFAULT_ADJUSTMENT_PARAMS: dict[str, dict[str, Any]] = {
    "INCOME_SHOCK": {"start_month": 1, "duration_months": 3, "income_reduction_pct": 100},
    "EXPENSE_SHOCK": {"start_month": 1, "duration_months": 3, "expense_increase_pct": 10},
    "FX_SHOCK": {"change_pct": -10},
    "ASSET_DRAWDOWN": {"drawdown_pct": 20},
    "RATE_CHANGE": {"change_bps": 100},
}
MONTE_CARLO_CV = 0.10
DEFAULT_MONTE_CARLO_PATHS = 5000
DEFAULT_SEED = 42

ASSUMPTIONS: tuple[str, ...] = (
    "Taxes and fees are not modelled; figures exclude them.",
    "Monthly income and expenses are constant across the horizon unless adjusted.",
    "FX and asset shocks affect end-of-horizon net worth only and do not change cash flow.",
    "Rate changes apply the monthly interest delta to interest-bearing cash and variable-rate debt.",
    "Runway is the first month with ending cash below zero; min cash includes month 0.",
)
MONTE_CARLO_ASSUMPTION = (
    "Monte Carlo uses independent normal multipliers for monthly income and expenses "
    f"(coefficient of variation {MONTE_CARLO_CV:.0%}, clipped at zero), fixed seed, and "
    "reports the probability of any negative ending cash within the horizon."
)


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


def _require_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise EngineInputError(f"{name} must be an integer in minor units")
    return value


def _require_number(value: Any, name: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except Exception as exc:  # noqa: BLE001 - normalize bad numeric input
        raise EngineInputError(f"{name} must be numeric") from exc
    if not number.is_finite():
        raise EngineInputError(f"{name} must be finite")
    return number


def _round_int(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


@dataclass
class BaselineInputs:
    """Baseline cash-flow and balance-sheet inputs for scenarios."""

    initial_cash_minor: int = 0
    monthly_income_minor: int = 0
    monthly_expenses_minor: int = 0
    currency: str = "EUR"
    investments_minor: int = 0
    foreign_assets_minor: int = 0
    interest_bearing_cash_minor: int = 0
    variable_rate_debt_minor: int = 0
    # Aliases for monthly_income_minor / monthly_expenses_minor.
    income_minor: int | None = None
    expenses_minor: int | None = None
    derived: bool = False
    warnings: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.income_minor is not None:
            self.monthly_income_minor = _require_int(self.income_minor, "income_minor")
        if self.expenses_minor is not None:
            self.monthly_expenses_minor = _require_int(self.expenses_minor, "expenses_minor")
        for name in (
            "initial_cash_minor",
            "monthly_income_minor",
            "monthly_expenses_minor",
            "investments_minor",
            "foreign_assets_minor",
            "interest_bearing_cash_minor",
            "variable_rate_debt_minor",
        ):
            setattr(self, name, _require_int(getattr(self, name), name))
        for name in (
            "investments_minor",
            "foreign_assets_minor",
            "interest_bearing_cash_minor",
            "variable_rate_debt_minor",
        ):
            if getattr(self, name) < 0:
                raise EngineInputError(f"{name} must be non-negative")
        try:
            self.currency = normalise_currency(self.currency)
        except (TypeError, ValueError) as exc:
            raise EngineInputError(f"Unsupported currency: {self.currency!r}") from exc
        if not isinstance(self.warnings, list):
            self.warnings = list(self.warnings or [])

    def to_dict(self) -> dict[str, Any]:
        return {
            "initial_cash_minor": self.initial_cash_minor,
            "monthly_income_minor": self.monthly_income_minor,
            "monthly_expenses_minor": self.monthly_expenses_minor,
            "currency": self.currency,
            "investments_minor": self.investments_minor,
            "foreign_assets_minor": self.foreign_assets_minor,
            "interest_bearing_cash_minor": self.interest_bearing_cash_minor,
            "variable_rate_debt_minor": self.variable_rate_debt_minor,
            "derived": bool(self.derived),
            "warnings": list(self.warnings),
        }


def derive_baseline_from_snapshot(
    snapshot: FinancialSnapshot, *, warnings: list[str] | None = None
) -> BaselineInputs:
    """Derive scenario baseline inputs from a financial snapshot.

    Documented defaults: initial cash = liquid funds; income/expenses =
    trailing 3-month medians; investments = holdings market value; foreign
    assets = non-base liquid asset balances + non-base holdings; interest-bearing
    cash = savings balances; variable-rate debt = loan/credit-card amounts owed.
    """
    base = snapshot.base_currency
    initial_cash = snapshot.liquid_funds_minor
    investments = snapshot.total_holdings_minor
    foreign_assets = 0
    interest_cash = 0
    for account in snapshot.accounts:
        if account.kind == "asset":
            if account.currency != base and account.subtype in {"checking", "savings", "cash"}:
                foreign_assets += account.base_balance_minor
            if account.subtype == "savings":
                interest_cash += account.base_balance_minor
    for holding in snapshot.holdings:
        if holding.price_currency != base:
            foreign_assets += holding.value_base_minor
    variable_debt = 0
    for account in snapshot.accounts:
        if account.kind == "liability" and account.subtype in {"loan", "credit_card"}:
            variable_debt += account.amount_owed_base_minor

    derived_warnings = list(snapshot.warnings)
    if warnings:
        derived_warnings.extend(str(w) for w in warnings)
    if snapshot.historical_months_available < 3:
        derived_warnings.append("baseline_derived_from_limited_history")
    return BaselineInputs(
        initial_cash_minor=initial_cash,
        monthly_income_minor=snapshot.trailing_income_median_minor,
        monthly_expenses_minor=snapshot.trailing_expenses_median_minor,
        currency=base,
        investments_minor=max(0, investments),
        foreign_assets_minor=max(0, foreign_assets),
        interest_bearing_cash_minor=max(0, interest_cash),
        variable_rate_debt_minor=max(0, variable_debt),
        derived=True,
        warnings=derived_warnings,
    )


# ---------------------------------------------------------------------------
# FX conversion for non-base planned purchases
# ---------------------------------------------------------------------------


def _resolve_date(value: date | datetime | str | None, settings: Settings) -> date:
    if value is None:
        return settings.as_of
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return parse_date(value)
    except (TypeError, ValueError) as exc:
        raise EngineInputError(f"Invalid as_of date: {value!r}") from exc


def _fixture_rate(
    settings: Settings,
    from_currency: str,
    to_currency: str,
    as_of_date: date,
) -> Decimal:
    """Read a fixture FX rate (CSV or market JSON), latest date <= as_of."""
    if from_currency == to_currency:
        return Decimal(1)
    candidates: list[tuple[date, Decimal, str]] = []

    csv_path = Path(settings.fx_fixture_csv)
    if csv_path.exists():
        try:
            with csv_path.open("r", encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    base = (row.get("base") or "").strip().upper()
                    quote = (row.get("quote") or "").strip().upper()
                    if {base, quote} != {from_currency, to_currency}:
                        continue
                    raw_date = (row.get("date") or "").strip()
                    rate_text = (row.get("rate") or "").strip()
                    if not raw_date or not rate_text:
                        continue
                    try:
                        row_date = parse_date(raw_date)
                        rate = Decimal(rate_text)
                    except Exception:  # noqa: BLE001 - skip invalid fixture rows
                        continue
                    if rate <= 0 or row_date > as_of_date:
                        continue
                    if base == from_currency and quote == to_currency:
                        effective = rate
                    elif base == to_currency and quote == from_currency:
                        with localcontext() as ctx:
                            ctx.prec = 38
                            effective = Decimal(1) / rate
                    else:  # pragma: no cover - guarded above
                        continue
                    candidates.append((row_date, effective, row.get("source") or "fixture"))
        except OSError:
            pass

    if not candidates:
        json_path = Path(settings.market_fixture)
        if json_path.exists():
            try:
                payload = json.loads(json_path.read_text(encoding="utf-8"))
                rates = payload.get("rates", []) if isinstance(payload, dict) else payload
                for row in rates or []:
                    if not isinstance(row, Mapping):
                        continue
                    base = str(row.get("base", "")).strip().upper()
                    quote = str(row.get("quote", "")).strip().upper()
                    if {base, quote} != {from_currency, to_currency}:
                        continue
                    raw_date = row.get("as_of_date") or row.get("date")
                    if raw_date is None:
                        continue
                    try:
                        row_date = parse_date(str(raw_date))
                        rate = Decimal(str(row.get("rate")))
                    except Exception:  # noqa: BLE001 - skip invalid fixture rows
                        continue
                    if rate <= 0 or row_date > as_of_date:
                        continue
                    if base == from_currency and quote == to_currency:
                        effective = rate
                    elif base == to_currency and quote == from_currency:
                        with localcontext() as ctx:
                            ctx.prec = 38
                            effective = Decimal(1) / rate
                    else:  # pragma: no cover
                        continue
                    candidates.append((row_date, effective, str(row.get("source") or "fixture")))
            except (OSError, ValueError, TypeError):
                pass

    if not candidates:
        raise FXRateError(
            f"No fixture FX rate for {from_currency}->{to_currency} at {as_of_date.isoformat()}"
        )
    candidates.sort(key=lambda item: (item[0], item[2]))
    _date, rate, _source = candidates[-1]
    return rate


def _make_converter(
    session: Session | None,
    settings: Settings,
    base_currency: str,
    as_of_date: date,
) -> Any:
    def convert(amount_minor: int, currency: str) -> int:
        code = normalise_currency(currency)
        if code == base_currency:
            return int(amount_minor)
        if session is not None:
            from pvcfo.ledger.fx import get_fx_quote

            quote = get_fx_quote(session, code, base_currency, as_of_date, settings=settings)
            return apply_rate_minor(amount_minor, code, base_currency, quote.rate)
        rate = _fixture_rate(settings, code, base_currency, as_of_date)
        return apply_rate_minor(amount_minor, code, base_currency, rate)

    return convert


# ---------------------------------------------------------------------------
# Adjustment normalisation
# ---------------------------------------------------------------------------


def _int_month(value: Any, name: str, *, minimum: int = 1) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise EngineInputError(f"{name} must be an integer") from exc
    if isinstance(value, float) and not value.is_integer():
        raise EngineInputError(f"{name} must be an integer")
    if number < minimum:
        raise EngineInputError(f"{name} must be >= {minimum}")
    return number


def _normalise_adjustment(
    adjustment: Any,
    *,
    horizon_months: int,
    base_currency: str,
    convert: Any,
) -> dict[str, Any]:
    if not isinstance(adjustment, Mapping):
        raise EngineInputError("Each adjustment must be an object")
    kind = str(adjustment.get("type") or "").strip().upper()
    if kind not in ALLOWED_ADJUSTMENT_TYPES:
        raise EngineInputError(f"Unsupported adjustment type: {adjustment.get('type')!r}")
    params_raw = adjustment.get("params")
    if params_raw is None:
        params = {k: v for k, v in adjustment.items() if k not in {"type", "params"}}
    elif isinstance(params_raw, Mapping):
        params = dict(params_raw)
    else:
        raise EngineInputError("Adjustment params must be an object")

    defaults = dict(DEFAULT_ADJUSTMENT_PARAMS.get(kind, {}))
    merged = {**defaults, **params}

    if kind in {"INCOME_SHOCK", "EXPENSE_SHOCK"}:
        start = _int_month(merged.get("start_month", 1), "start_month")
        raw_duration = merged.get("duration_months")
        if raw_duration is None:
            duration = max(0, horizon_months - start + 1)
        else:
            duration = _int_month(raw_duration, "duration_months")
        if kind == "INCOME_SHOCK":
            pct = _require_number(merged.get("income_reduction_pct", 100), "income_reduction_pct")
            if pct < 0 or pct > 100:
                raise EngineInputError("income_reduction_pct must be between 0 and 100")
            return {
                "type": kind,
                "params": {
                    "start_month": start,
                    "duration_months": duration,
                    "income_reduction_pct": float(pct),
                },
            }
        pct = _require_number(merged.get("expense_increase_pct", 10), "expense_increase_pct")
        if pct < 0:
            raise EngineInputError("expense_increase_pct must be non-negative")
        return {
            "type": kind,
            "params": {
                "start_month": start,
                "duration_months": duration,
                "expense_increase_pct": float(pct),
            },
        }

    if kind == "PLANNED_PURCHASE":
        month = _int_month(merged.get("month"), "month")
        amount = _require_int(merged.get("amount_minor"), "amount_minor")
        if amount <= 0:
            raise EngineInputError("amount_minor must be positive")
        try:
            currency = normalise_currency(merged.get("currency") or base_currency)
        except (TypeError, ValueError) as exc:
            raise EngineInputError(f"Unsupported currency: {merged.get('currency')!r}") from exc
        amount_base = convert(amount, currency)
        return {
            "type": kind,
            "params": {
                "month": month,
                "amount_minor": amount,
                "currency": currency,
                "amount_base_minor": int(amount_base),
            },
        }

    if kind == "FX_SHOCK":
        pct = _require_number(merged.get("change_pct", -10), "change_pct")
        start = _int_month(merged.get("start_month", 1), "start_month")
        return {
            "type": kind,
            "params": {"change_pct": float(pct), "start_month": start},
        }

    if kind == "ASSET_DRAWDOWN":
        pct = _require_number(merged.get("drawdown_pct", 20), "drawdown_pct")
        if pct < 0 or pct > 100:
            raise EngineInputError("drawdown_pct must be between 0 and 100")
        start = _int_month(merged.get("start_month", 1), "start_month")
        return {
            "type": kind,
            "params": {"drawdown_pct": float(pct), "start_month": start},
        }

    if kind == "RATE_CHANGE":
        bps = _require_number(merged.get("change_bps", 100), "change_bps")
        start = _int_month(merged.get("start_month", 1), "start_month")
        raw_duration = merged.get("duration_months")
        if raw_duration is None:
            duration = max(0, horizon_months - start + 1)
        else:
            duration = _int_month(raw_duration, "duration_months")
        bps_value: int | float = int(bps) if bps == bps.to_integral_value() else float(bps)
        return {
            "type": kind,
            "params": {
                "change_bps": bps_value,
                "start_month": start,
                "duration_months": duration,
            },
        }

    raise EngineInputError(f"Unsupported adjustment type: {kind}")  # pragma: no cover


def _normalise_adjustments(
    adjustments: list[dict[str, Any]] | None,
    *,
    horizon_months: int,
    base_currency: str,
    convert: Any,
) -> list[dict[str, Any]]:
    if adjustments is None:
        return []
    if not isinstance(adjustments, list):
        raise EngineInputError("adjustments must be a list")
    return [
        _normalise_adjustment(
            adjustment,
            horizon_months=horizon_months,
            base_currency=base_currency,
            convert=convert,
        )
        for adjustment in adjustments
    ]


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------


def _in_window(month_index: int, start: int, duration: int) -> bool:
    return start <= month_index < start + duration


def _apply_adjustments(
    incomes: list[int],
    expenses: list[int],
    base: BaselineInputs,
    adjustments: list[dict[str, Any]],
    horizon_months: int,
) -> tuple[list[int], list[int], list[int], list[int], int, int]:
    """Apply all adjustments to per-month flows and return balance-sheet end states."""
    adjusted_income = list(incomes)
    adjusted_expenses = list(expenses)
    one_off = [0] * horizon_months
    interest = [0] * horizon_months
    investments_after = int(base.investments_minor)
    foreign_after = int(base.foreign_assets_minor)

    for adjustment in adjustments:
        kind = adjustment["type"]
        params = adjustment["params"]
        if kind == "INCOME_SHOCK":
            start = int(params["start_month"])
            duration = int(params["duration_months"])
            factor = (Decimal(100) - Decimal(str(params["income_reduction_pct"]))) / Decimal(100)
            for month_index in range(1, horizon_months + 1):
                if _in_window(month_index, start, duration):
                    adjusted_income[month_index - 1] = _round_int(
                        Decimal(adjusted_income[month_index - 1]) * factor
                    )
        elif kind == "EXPENSE_SHOCK":
            start = int(params["start_month"])
            duration = int(params["duration_months"])
            factor = (Decimal(100) + Decimal(str(params["expense_increase_pct"]))) / Decimal(100)
            for month_index in range(1, horizon_months + 1):
                if _in_window(month_index, start, duration):
                    adjusted_expenses[month_index - 1] = _round_int(
                        Decimal(adjusted_expenses[month_index - 1]) * factor
                    )
        elif kind == "PLANNED_PURCHASE":
            month = int(params["month"])
            if 1 <= month <= horizon_months:
                one_off[month - 1] += int(params["amount_base_minor"])
        elif kind == "FX_SHOCK":
            start = int(params["start_month"])
            if start <= horizon_months:
                factor = (Decimal(100) + Decimal(str(params["change_pct"]))) / Decimal(100)
                foreign_after = _round_int(Decimal(foreign_after) * factor)
        elif kind == "ASSET_DRAWDOWN":
            start = int(params.get("start_month", 1))
            if start <= horizon_months:
                factor = (Decimal(100) - Decimal(str(params["drawdown_pct"]))) / Decimal(100)
                investments_after = _round_int(Decimal(investments_after) * factor)
        elif kind == "RATE_CHANGE":
            start = int(params["start_month"])
            duration = int(params["duration_months"])
            bps = Decimal(str(params["change_bps"]))
            # Monthly interest delta:
            # interest_bearing_cash*bps/10000/12 - variable_rate_debt*bps/10000/12
            annual_cash = Decimal(base.interest_bearing_cash_minor) * bps / Decimal(10000)
            annual_debt = Decimal(base.variable_rate_debt_minor) * bps / Decimal(10000)
            monthly_delta = _round_int((annual_cash - annual_debt) / Decimal(12))
            for month_index in range(1, horizon_months + 1):
                if _in_window(month_index, start, duration):
                    interest[month_index - 1] += monthly_delta
        else:  # pragma: no cover - normalised above
            raise EngineInputError(f"Unsupported adjustment type: {kind}")

    return adjusted_income, adjusted_expenses, one_off, interest, investments_after, foreign_after


def _month_labels(first_month: date, horizon_months: int) -> list[str]:
    return [month_label(add_months(first_month, i)) for i in range(horizon_months)]


def _project(
    initial_cash_minor: int,
    incomes: list[int],
    expenses: list[int],
    one_off: list[int],
    interest: list[int],
    labels: list[str],
) -> tuple[list[dict[str, Any]], list[int]]:
    rows: list[dict[str, Any]] = []
    endings: list[int] = []
    cash = int(initial_cash_minor)
    for index in range(len(incomes)):
        net = incomes[index] - expenses[index] - one_off[index] + interest[index]
        cash += net
        endings.append(cash)
        rows.append(
            {
                "month_index": index + 1,
                "month": labels[index],
                "income_minor": incomes[index],
                "expenses_minor": expenses[index],
                "one_off_outflow_minor": one_off[index],
                "interest_delta_minor": interest[index],
                "net_cash_flow_minor": net,
                "ending_cash_minor": cash,
            }
        )
    return rows, endings


def _metrics(
    initial_cash_minor: int,
    incomes: list[int],
    expenses: list[int],
    one_off: list[int],
    interest: list[int],
    endings: list[int],
    labels: list[str],
    net_worth_impact_minor: int,
) -> dict[str, Any]:
    minimum = int(initial_cash_minor)
    min_month = 0
    for index, ending in enumerate(endings, start=1):
        if ending < minimum:
            minimum = ending
            min_month = index
    first_shortfall = next(
        (index for index, ending in enumerate(endings, start=1) if ending < 0), None
    )
    if initial_cash_minor < 0:
        runway: int | None = 0
    elif first_shortfall is not None:
        runway = first_shortfall
    else:
        runway = None
    return {
        "initial_cash_minor": int(initial_cash_minor),
        "end_cash_minor": int(endings[-1]) if endings else int(initial_cash_minor),
        "min_cash_minor": minimum,
        "min_cash_month": min_month,
        "min_cash_month_label": labels[min_month - 1] if min_month > 0 else None,
        "first_shortfall_month": first_shortfall,
        "first_shortfall_month_label": (
            labels[first_shortfall - 1] if first_shortfall is not None else None
        ),
        "runway_months": runway,
        "total_income_minor": int(sum(incomes)),
        "total_expenses_minor": int(sum(expenses)),
        "one_off_outflow_minor": int(sum(one_off)),
        "total_interest_delta_minor": int(sum(interest)),
        "net_change_minor": int(endings[-1] - initial_cash_minor) if endings else 0,
        "net_worth_impact_minor": int(net_worth_impact_minor),
    }


def _empty_result_metrics(initial: int) -> dict[str, Any]:  # pragma: no cover - horizon validated
    return {
        "initial_cash_minor": initial,
        "end_cash_minor": initial,
        "min_cash_minor": initial,
        "min_cash_month": 0,
        "min_cash_month_label": None,
        "first_shortfall_month": None,
        "first_shortfall_month_label": None,
        "runway_months": 0 if initial < 0 else None,
        "total_income_minor": 0,
        "total_expenses_minor": 0,
        "one_off_outflow_minor": 0,
        "total_interest_delta_minor": 0,
        "net_change_minor": 0,
        "net_worth_impact_minor": 0,
    }


def _run_normalized(
    base: BaselineInputs,
    horizon_months: int,
    normalized_adjustments: list[dict[str, Any]],
    as_of_date: date,
    *,
    baseline_reference: tuple[int, int, int] | None = None,
) -> dict[str, Any]:
    first_month = add_months(month_start(as_of_date), 1)
    labels = _month_labels(first_month, horizon_months)
    incomes = [int(base.monthly_income_minor)] * horizon_months
    expenses = [int(base.monthly_expenses_minor)] * horizon_months
    adjusted_income, adjusted_expenses, one_off, interest, investments_after, foreign_after = (
        _apply_adjustments(incomes, expenses, base, normalized_adjustments, horizon_months)
    )
    rows, endings = _project(
        base.initial_cash_minor, adjusted_income, adjusted_expenses, one_off, interest, labels
    )
    if baseline_reference is None:
        # Reference run with no adjustments, used only for net worth impact.
        ref_rows, ref_endings = _project(
            base.initial_cash_minor, incomes, expenses, [0] * horizon_months,
            [0] * horizon_months, labels,
        )
        baseline_reference = (
            int(ref_endings[-1]),
            int(base.investments_minor),
            int(base.foreign_assets_minor),
        )
        del ref_rows
    ref_end_cash, ref_investments, ref_foreign = baseline_reference
    net_worth_impact = (
        (endings[-1] - ref_end_cash)
        + (investments_after - ref_investments)
        + (foreign_after - ref_foreign)
    )
    metrics = _metrics(
        base.initial_cash_minor,
        adjusted_income,
        adjusted_expenses,
        one_off,
        interest,
        endings,
        labels,
        net_worth_impact,
    )
    metrics["horizon_months"] = horizon_months
    metrics["currency"] = base.currency
    result: dict[str, Any] = {
        "as_of": as_of_date.isoformat(),
        "horizon_months": horizon_months,
        "currency": base.currency,
        "monthly": rows,
        "metrics": metrics,
        "assumptions": list(ASSUMPTIONS),
        "baseline_reference": {
            "end_cash_minor": ref_end_cash,
            "investments_minor": ref_investments,
            "foreign_assets_minor": ref_foreign,
        },
    }
    # Convenience: expose all metric keys at the top level as well.
    result.update(metrics)
    return result


def run_cashflow(
    initial_cash_minor: int,
    monthly_income_minor: int,
    monthly_expenses_minor: int,
    horizon_months: int,
    *,
    adjustments: list[dict[str, Any]] | None = None,
    baseline: BaselineInputs | None = None,
    as_of: date | datetime | str | None = None,
    session: Session | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run one deterministic cash-flow projection.

    If ``baseline`` is supplied it provides *all* baseline fields (the three
    positional money arguments are then ignored).  ``as_of`` drives month
    labels: the first forecast month is the month after ``as_of``; when omitted
    the configured business date is used.
    """
    resolved_settings = settings or get_settings()
    as_of_date = _resolve_date(as_of, resolved_settings)
    if isinstance(horizon_months, bool) or not isinstance(horizon_months, int) or horizon_months < 1:
        raise EngineInputError("horizon_months must be a positive integer")
    if baseline is None:
        base = BaselineInputs(
            initial_cash_minor=initial_cash_minor,
            monthly_income_minor=monthly_income_minor,
            monthly_expenses_minor=monthly_expenses_minor,
        )
    else:
        base = baseline
        if not isinstance(base, BaselineInputs):
            raise EngineInputError("baseline must be a BaselineInputs instance")
    convert = _make_converter(session, resolved_settings, base.currency, as_of_date)
    normalized = _normalise_adjustments(
        adjustments,
        horizon_months=horizon_months,
        base_currency=base.currency,
        convert=convert,
    )
    result = _run_normalized(base, horizon_months, normalized, as_of_date)
    result.update(result["metrics"])
    return result


# ---------------------------------------------------------------------------
# Scenario-set orchestration and Monte Carlo
# ---------------------------------------------------------------------------


def _normalise_scenarios(
    scenarios: list[dict[str, Any]],
    *,
    horizon_months: int,
    base_currency: str,
    convert: Any,
) -> list[dict[str, Any]]:
    if not isinstance(scenarios, list):
        raise EngineInputError("scenarios must be a list")
    normalized_scenarios: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for scenario in scenarios:
        if not isinstance(scenario, Mapping):
            raise EngineInputError("Each scenario must be an object")
        scenario_id_raw = scenario.get("id")
        type_raw = scenario.get("type")
        if scenario_id_raw is None and type_raw is None:
            raise EngineInputError("Scenario requires an id or type")
        scenario_id = str(scenario_id_raw or ("BASE" if str(type_raw).upper() == "BASELINE" else type_raw)).upper()
        scenario_type = str(
            type_raw or ("BASELINE" if scenario_id == "BASE" else scenario_id)
        ).upper()
        if scenario_type == "BASE":
            scenario_type = "BASELINE"
        if scenario_id not in ALLOWED_SCENARIO_IDS:
            raise EngineInputError(f"Unsupported scenario id: {scenario_id!r}")
        if scenario_type not in ALLOWED_SCENARIO_TYPES:
            raise EngineInputError(f"Unsupported scenario type: {scenario_type!r}")
        if scenario_type == "BASELINE":
            if scenario_id != "BASE":
                raise EngineInputError("BASELINE type must use id BASE")
        elif scenario_id != scenario_type:
            raise EngineInputError(
                f"Scenario id {scenario_id!r} must match its type {scenario_type!r}"
            )
        if scenario_id in seen_ids:
            raise EngineInputError(f"Duplicate scenario id: {scenario_id!r}")
        seen_ids.add(scenario_id)

        if scenario_type == "BASELINE":
            raw_params = scenario.get("params") or {}
            if scenario.get("adjustments") or raw_params:
                raise EngineInputError("BASELINE scenario accepts no params or adjustments")
            normalized_adjustments: list[dict[str, Any]] = []
            params: dict[str, Any] = {}
        elif scenario_type == "STRESS":
            raw_adjustments = scenario.get("adjustments")
            if raw_adjustments is None:
                raw_params = scenario.get("params") or {}
                if isinstance(raw_params, Mapping):
                    raw_adjustments = raw_params.get("adjustments", [])
                else:
                    raw_adjustments = []
            if not isinstance(raw_adjustments, list):
                raise EngineInputError("STRESS adjustments must be a list")
            normalized_adjustments = [
                _normalise_adjustment(
                    adjustment,
                    horizon_months=horizon_months,
                    base_currency=base_currency,
                    convert=convert,
                )
                for adjustment in raw_adjustments
            ]
            params = {"adjustments": normalized_adjustments}
        else:
            params_raw = scenario.get("params")
            if params_raw is None:
                reserved = {"id", "type", "params", "adjustments", "name"}
                params_raw = {k: v for k, v in scenario.items() if k not in reserved}
            if not isinstance(params_raw, Mapping):
                raise EngineInputError("Scenario params must be an object")
            merged = {**DEFAULT_ADJUSTMENT_PARAMS.get(scenario_type, {}), **dict(params_raw)}
            normalized = _normalise_adjustment(
                {"type": scenario_type, "params": merged},
                horizon_months=horizon_months,
                base_currency=base_currency,
                convert=convert,
            )
            normalized_adjustments = [normalized]
            params = dict(normalized["params"])

        normalized_scenarios.append(
            {
                "id": scenario_id,
                "type": scenario_type,
                "params": params,
                "adjustments": normalized_adjustments,
            }
        )
    return normalized_scenarios


def _percentile(sorted_values: list[int], quantile: float) -> int:
    if not sorted_values:
        return 0
    if len(sorted_values) == 1:
        return int(sorted_values[0])
    q = Decimal(str(quantile))
    position = Decimal(len(sorted_values) - 1) * q
    lower_index = int(position.to_integral_value(rounding=ROUND_FLOOR))
    upper_index = min(len(sorted_values) - 1, lower_index + 1)
    fraction = position - Decimal(lower_index)
    lower_value = Decimal(sorted_values[lower_index])
    upper_value = Decimal(sorted_values[upper_index])
    return _round_int(lower_value + (upper_value - lower_value) * fraction)


def _monte_carlo_distribution(end_values: list[int]) -> dict[str, Any]:
    ordered = sorted(end_values)
    minimum = ordered[0]
    maximum = ordered[-1]
    mean = _round_int(Decimal(sum(ordered)) / Decimal(len(ordered)))
    bins = 10
    bucket_rows: list[dict[str, Any]] = []
    if minimum == maximum:
        bucket_rows.append(
            {"lower_minor": minimum, "upper_minor": maximum, "count": len(ordered)}
        )
    else:
        span = maximum - minimum
        counts = [0] * bins
        for value in ordered:
            index = min(bins - 1, ((value - minimum) * bins) // span)
            counts[index] += 1
        for index, count in enumerate(counts):
            lower = minimum + (span * index) // bins
            upper = minimum + (span * (index + 1)) // bins
            bucket_rows.append({"lower_minor": lower, "upper_minor": upper, "count": count})
    return {
        "min_minor": minimum,
        "max_minor": maximum,
        "mean_minor": mean,
        "p25_minor": _percentile(ordered, 0.25),
        "p75_minor": _percentile(ordered, 0.75),
        "buckets": bucket_rows,
    }


def _sampled_flows(
    base: BaselineInputs,
    horizon_months: int,
    paths: int,
    seed: int,
) -> list[tuple[list[int], list[int]]]:
    rng = random.Random(seed)
    sampled: list[tuple[list[int], list[int]]] = []
    for _ in range(paths):
        income: list[int] = []
        expenses: list[int] = []
        for _ in range(horizon_months):
            income_multiplier = max(0.0, rng.gauss(1.0, MONTE_CARLO_CV))
            expense_multiplier = max(0.0, rng.gauss(1.0, MONTE_CARLO_CV))
            income.append(
                _round_int(Decimal(base.monthly_income_minor) * Decimal(str(income_multiplier)))
            )
            expenses.append(
                _round_int(
                    Decimal(base.monthly_expenses_minor) * Decimal(str(expense_multiplier))
                )
            )
        sampled.append((income, expenses))
    return sampled


def _simulate_monte_carlo(
    base: BaselineInputs,
    horizon_months: int,
    normalized_adjustments: list[dict[str, Any]],
    sampled: list[tuple[list[int], list[int]]],
    *,
    seed: int,
) -> dict[str, Any]:
    end_values: list[int] = []
    shortfall_paths = 0
    for sampled_income, sampled_expenses in sampled:
        adjusted_income, adjusted_expenses, one_off, interest, _inv, _foreign = (
            _apply_adjustments(
                sampled_income,
                sampled_expenses,
                base,
                normalized_adjustments,
                horizon_months,
            )
        )
        endings = []
        cash = int(base.initial_cash_minor)
        for index in range(horizon_months):
            cash += (
                adjusted_income[index]
                - adjusted_expenses[index]
                - one_off[index]
                + interest[index]
            )
            endings.append(cash)
        end_values.append(int(endings[-1]))
        if base.initial_cash_minor < 0 or any(value < 0 for value in endings):
            shortfall_paths += 1
    ordered = sorted(end_values)
    paths = len(ordered)
    return {
        "paths": paths,
        "seed": seed,
        "probability_shortfall": (shortfall_paths / paths) if paths else 0.0,
        "p10_end_cash_minor": _percentile(ordered, 0.10),
        "p50_end_cash_minor": _percentile(ordered, 0.50),
        "p90_end_cash_minor": _percentile(ordered, 0.90),
        "distribution": _monte_carlo_distribution(ordered),
        "assumptions": [MONTE_CARLO_ASSUMPTION],
    }


def run_scenario_set(
    baseline: BaselineInputs,
    horizon_months: int,
    scenarios: list[dict[str, Any]],
    *,
    as_of: date | datetime | str | None = None,
    monte_carlo: bool = False,
    seed: int = 42,
    paths: int = 5000,
    session: Session | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run a deterministic scenario set and return the API-shaped payload."""
    if not isinstance(baseline, BaselineInputs):
        raise EngineInputError("baseline must be a BaselineInputs instance")
    if isinstance(horizon_months, bool) or not isinstance(horizon_months, int) or horizon_months < 1:
        raise EngineInputError("horizon_months must be a positive integer")
    if monte_carlo:
        if isinstance(paths, bool) or not isinstance(paths, int) or paths < 1:
            raise EngineInputError("paths must be a positive integer")
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise EngineInputError("seed must be an integer")
    resolved_settings = settings or get_settings()
    as_of_date = _resolve_date(as_of, resolved_settings)
    convert = _make_converter(session, resolved_settings, baseline.currency, as_of_date)
    normalized_scenarios = _normalise_scenarios(
        scenarios,
        horizon_months=horizon_months,
        base_currency=baseline.currency,
        convert=convert,
    )

    # One no-adjustment reference for net-worth-impact comparisons.
    reference_result = _run_normalized(
        baseline,
        horizon_months,
        [],
        as_of_date,
    )
    baseline_reference = (
        reference_result["baseline_reference"]["end_cash_minor"],
        reference_result["baseline_reference"]["investments_minor"],
        reference_result["baseline_reference"]["foreign_assets_minor"],
    )

    sampled = None
    if monte_carlo:
        sampled = _sampled_flows(baseline, horizon_months, paths, seed)

    results: list[dict[str, Any]] = []
    for scenario in normalized_scenarios:
        run = _run_normalized(
            baseline,
            horizon_months,
            scenario["adjustments"],
            as_of_date,
            baseline_reference=baseline_reference,
        )
        mc_payload = None
        if sampled is not None:
            mc_payload = _simulate_monte_carlo(
                baseline,
                horizon_months,
                scenario["adjustments"],
                sampled,
                seed=seed,
            )
        results.append(
            {
                "id": scenario["id"],
                "type": scenario["type"],
                "params": scenario["params"],
                "adjustments": scenario["adjustments"],
                "metrics": run["metrics"],
                "monthly": run["monthly"],
                "monte_carlo": mc_payload,
            }
        )

    baseline_payload = baseline.to_dict()
    digest_payload = {
        "as_of": as_of_date.isoformat(),
        "base_currency": baseline.currency,
        "horizon_months": horizon_months,
        "baseline": {
            "initial_cash_minor": baseline.initial_cash_minor,
            "monthly_income_minor": baseline.monthly_income_minor,
            "monthly_expenses_minor": baseline.monthly_expenses_minor,
            "currency": baseline.currency,
            "investments_minor": baseline.investments_minor,
            "foreign_assets_minor": baseline.foreign_assets_minor,
            "interest_bearing_cash_minor": baseline.interest_bearing_cash_minor,
            "variable_rate_debt_minor": baseline.variable_rate_debt_minor,
        },
        "scenarios": [
            {"id": item["id"], "type": item["type"], "params": item["params"]}
            for item in normalized_scenarios
        ],
        "monte_carlo": bool(monte_carlo),
        "seed": seed if monte_carlo else None,
        "paths": paths if monte_carlo else None,
    }
    assumptions = list(ASSUMPTIONS)
    if monte_carlo:
        assumptions.append(MONTE_CARLO_ASSUMPTION)
    return {
        "as_of": as_of_date.isoformat(),
        "base_currency": baseline.currency,
        "horizon_months": horizon_months,
        "baseline": baseline_payload,
        "scenarios": results,
        "assumptions": assumptions,
        "calculated_locally": True,
        "inputs_digest": sha256_json(digest_payload),
    }
