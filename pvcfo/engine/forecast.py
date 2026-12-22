"""Deterministic cash-flow forecasting with rolling-origin evaluation.

Baseline method: seasonal-naive (same calendar month one year earlier) when at
least 12 complete months with activity exist, otherwise the trailing median of
the last three months, modelled separately for income and expenses.  An
optional ETS model uses statsmodels when it is importable and sufficient
history exists; otherwise the baseline is used and a warning is reported.

Randomness is never used.  Rolling-origin evaluation always trains only on
months strictly before the forecast origin, so there is no future leakage.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any

from pvcfo.config import Settings, get_settings
from pvcfo.core.timeutil import add_months, month_label, month_start, parse_date, previous_month
from pvcfo.engine.errors import EngineInputError
from pvcfo.ledger.types import MonthlyFlow

ALLOWED_MODELS = ("baseline", "ets", "seasonal_naive", "trailing_median")
MIN_ROLLING_TRAIN = 3
ETS_MIN_HISTORY = 24
MIN_ACTIVE_MONTHS_FOR_SEASONAL = 12
INTERVAL_LEVEL = 0.80

FORECAST_ASSUMPTIONS: tuple[str, ...] = (
    "Forecasts use complete historical months only; no future data is used.",
    "Baseline is seasonal-naive (same calendar month one year earlier) with at least 12 "
    "complete months of activity, otherwise the trailing median of the last 3 months.",
    "Prediction intervals use the 80th percentile of absolute rolling-origin net-flow residuals as a symmetric half-width.",
    "Taxes and fees are not modelled.",
    "ETS (statsmodels) is optional and falls back to the baseline when unavailable.",
)


def _round_int(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def _as_date(value: date | datetime | str | None, settings: Settings) -> date:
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


def _median_int(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return int(ordered[middle])
    return _round_int((Decimal(ordered[middle - 1]) + Decimal(ordered[middle])) / Decimal(2))


def _quantile_int(values: list[int], quantile: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return int(ordered[0])
    q = Decimal(str(quantile))
    position = Decimal(len(ordered) - 1) * q
    lower_index = int(position.to_integral_value(rounding=ROUND_FLOOR))
    upper_index = min(len(ordered) - 1, lower_index + 1)
    fraction = position - Decimal(lower_index)
    lower_value = Decimal(ordered[lower_index])
    upper_value = Decimal(ordered[upper_index])
    return _round_int(lower_value + (upper_value - lower_value) * fraction)


def _parse_month_label(label: str) -> int | None:
    parts = str(label).split("-")
    if len(parts) < 2:
        return None
    try:
        month = int(parts[1])
    except ValueError:
        return None
    return month if 1 <= month <= 12 else None


def _extract_rows(monthly: Any) -> tuple[list[int], list[int], list[str | None]]:
    incomes: list[int] = []
    expenses: list[int] = []
    labels: list[str | None] = []
    for entry in monthly or []:
        if isinstance(entry, MonthlyFlow):
            income, expense, label = entry.income_minor, entry.expenses_minor, entry.month
        elif isinstance(entry, Mapping):
            income = entry.get("income_minor", 0)
            expense = entry.get("expenses_minor", 0)
            label = entry.get("month")
        else:
            income = getattr(entry, "income_minor", None)
            expense = getattr(entry, "expenses_minor", None)
            label = getattr(entry, "month", None)
        if isinstance(income, bool) or not isinstance(income, int):
            try:
                income = int(income)
            except (TypeError, ValueError) as exc:
                raise EngineInputError("monthly income_minor must be an integer") from exc
        if isinstance(expense, bool) or not isinstance(expense, int):
            try:
                expense = int(expense)
            except (TypeError, ValueError) as exc:
                raise EngineInputError("monthly expenses_minor must be an integer") from exc
        incomes.append(income)
        expenses.append(expense)
        labels.append(str(label) if label is not None else None)
    return incomes, expenses, labels


def _prepare_history(
    monthly: Any, as_of_date: date
) -> tuple[list[int], list[int], list[str]]:
    incomes, expenses, labels = _extract_rows(monthly)
    if all(label is not None for label in labels) and labels:
        return incomes, expenses, [str(label) for label in labels]
    # Build contiguous labels ending with the complete month before as_of.
    count = len(incomes)
    last_complete = previous_month(as_of_date)
    start = add_months(month_start(last_complete), -(count - 1)) if count else last_complete
    generated = [month_label(add_months(start, i)) for i in range(count)]
    return incomes, expenses, generated


def _active_months(incomes: list[int], expenses: list[int]) -> int:
    return sum(1 for income, expense in zip(incomes, expenses, strict=False) if income != 0 or expense != 0)


def _seasonal_map(
    incomes: list[int], expenses: list[int], labels: list[str]
) -> dict[int, tuple[int, int]]:
    mapping: dict[int, tuple[int, int]] = {}
    for income, expense, label in zip(incomes, expenses, labels, strict=False):
        month_number = _parse_month_label(label)
        if month_number is not None:
            mapping[month_number] = (income, expense)
    return mapping


def _trailing_median_forecast(
    incomes: list[int], expenses: list[int], horizon_months: int
) -> tuple[list[int], list[int]]:
    median_income = _median_int(incomes[-3:])
    median_expenses = _median_int(expenses[-3:])
    return [median_income] * horizon_months, [median_expenses] * horizon_months


def _seasonal_naive_forecast(
    incomes: list[int],
    expenses: list[int],
    labels: list[str],
    first_forecast_month: date,
    horizon_months: int,
) -> tuple[list[int], list[int]]:
    mapping = _seasonal_map(incomes, expenses, labels)
    fallback_income = _median_int(incomes[-3:])
    fallback_expenses = _median_int(expenses[-3:])
    forecast_income: list[int] = []
    forecast_expenses: list[int] = []
    for offset in range(horizon_months):
        month_number = add_months(first_forecast_month, offset).month
        income, expense = mapping.get(month_number, (fallback_income, fallback_expenses))
        forecast_income.append(income)
        forecast_expenses.append(expense)
    return forecast_income, forecast_expenses


def _ets_forecast(
    incomes: list[int],
    expenses: list[int],
    horizon_months: int,
    warnings: list[str],
) -> tuple[list[int], list[int]] | None:
    try:
        from statsmodels.tsa.holtwinters import ExponentialSmoothing  # type: ignore
    except Exception:  # noqa: BLE001 - any import failure means "unavailable"
        warnings.append("statsmodels_unavailable")
        warnings.append("ets_fallback_baseline")
        return None
    if len(incomes) < ETS_MIN_HISTORY or _active_months(incomes, expenses) < ETS_MIN_HISTORY:
        warnings.append("insufficient_history_for_ets")
        warnings.append("ets_fallback_baseline")
        return None
    try:
        income_model = ExponentialSmoothing(
            incomes,
            trend="add",
            seasonal="add",
            seasonal_periods=12,
            initialization_method="estimated",
        ).fit(optimized=True)
        expense_model = ExponentialSmoothing(
            expenses,
            trend="add",
            seasonal="add",
            seasonal_periods=12,
            initialization_method="estimated",
        ).fit(optimized=True)
        forecast_income = [max(0, _round_int(Decimal(str(v)))) for v in income_model.forecast(horizon_months)]
        forecast_expenses = [
            max(0, _round_int(Decimal(str(v)))) for v in expense_model.forecast(horizon_months)
        ]
        return [int(v) for v in forecast_income], [int(v) for v in forecast_expenses]
    except Exception:  # noqa: BLE001 - fallback is the documented behaviour
        warnings.append("ets_fit_failed")
        warnings.append("ets_fallback_baseline")
        return None


def _forecast_arrays(
    incomes: list[int],
    expenses: list[int],
    labels: list[str],
    first_forecast_month: date,
    horizon_months: int,
    model: str,
    warnings: list[str],
) -> tuple[list[int], list[int], str]:
    """Return (income, expenses, actual_method_used)."""
    active = _active_months(incomes, expenses)
    if model == "ets":
        ets_result = _ets_forecast(incomes, expenses, horizon_months, warnings)
        if ets_result is not None:
            return ets_result[0], ets_result[1], "ets"
        method = "seasonal_naive" if active >= MIN_ACTIVE_MONTHS_FOR_SEASONAL else "trailing_median"
    elif model == "seasonal_naive":
        method = "seasonal_naive"
    elif model == "trailing_median":
        method = "trailing_median"
    else:
        method = "seasonal_naive" if active >= MIN_ACTIVE_MONTHS_FOR_SEASONAL else "trailing_median"

    if method == "seasonal_naive":
        forecast_income, forecast_expenses = _seasonal_naive_forecast(
            incomes, expenses, labels, first_forecast_month, horizon_months
        )
    else:
        forecast_income, forecast_expenses = _trailing_median_forecast(
            incomes, expenses, horizon_months
        )
    return forecast_income, forecast_expenses, method


def forecast_cashflow(
    monthly: list[MonthlyFlow] | list[dict[str, Any]],
    initial_cash_minor: int,
    horizon_months: int,
    *,
    model: str = "baseline",
    as_of: date | datetime | str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Forecast net cash flow and ending cash for the next ``horizon_months``."""
    if isinstance(initial_cash_minor, bool) or not isinstance(initial_cash_minor, int):
        raise EngineInputError("initial_cash_minor must be an integer in minor units")
    if isinstance(horizon_months, bool) or not isinstance(horizon_months, int) or horizon_months < 1:
        raise EngineInputError("horizon_months must be a positive integer")
    requested_model = str(model or "baseline").strip().lower()
    if requested_model not in ALLOWED_MODELS:
        raise EngineInputError(f"Unsupported forecast model: {model!r}")
    resolved_settings = settings or get_settings()
    as_of_date = _as_date(as_of, resolved_settings)
    incomes, expenses, labels = _prepare_history(monthly, as_of_date)
    first_forecast = add_months(month_start(as_of_date), 1)

    warnings: list[str] = []
    forecast_income, forecast_expenses, actual_model = _forecast_arrays(
        incomes, expenses, labels, first_forecast, horizon_months, requested_model, warnings
    )
    if _active_months(incomes, expenses) == 0:
        warnings.append("no_historical_data")

    backtest = rolling_origin_evaluate(monthly, horizon=min(3, horizon_months), model=requested_model)
    if backtest["n_origins"] == 0:
        warnings.append("insufficient_backtest_history")
    residual_low = backtest.get("q10_residual_minor")
    residual_high = backtest.get("q90_residual_minor")

    rows: list[dict[str, Any]] = []
    ending_cash = int(initial_cash_minor)
    ending_low = int(initial_cash_minor)
    ending_high = int(initial_cash_minor)
    for offset in range(horizon_months):
        income = int(forecast_income[offset])
        expense = int(forecast_expenses[offset])
        net = income - expense
        ending_cash += net
        row: dict[str, Any] = {
            "month": month_label(add_months(first_forecast, offset)),
            "income_minor": income,
            "expenses_minor": expense,
            "net_minor": net,
            "ending_cash_minor": ending_cash,
        }
        if residual_low is not None and residual_high is not None:
            row["interval_low_minor"] = net + int(residual_low)
            row["interval_high_minor"] = net + int(residual_high)
            row["net_interval_low_minor"] = net + int(residual_low)
            row["net_interval_high_minor"] = net + int(residual_high)
            ending_low += net + int(residual_low)
            ending_high += net + int(residual_high)
            row["ending_cash_interval_low_minor"] = ending_low
            row["ending_cash_interval_high_minor"] = ending_high
        else:
            row["interval_low_minor"] = None
            row["interval_high_minor"] = None
            row["net_interval_low_minor"] = None
            row["net_interval_high_minor"] = None
            row["ending_cash_interval_low_minor"] = None
            row["ending_cash_interval_high_minor"] = None
        rows.append(row)

    # De-duplicate warnings while preserving deterministic order.
    warnings = list(dict.fromkeys(warnings))
    return {
        "model": actual_model,
        "requested_model": requested_model,
        "as_of": as_of_date.isoformat(),
        "months": horizon_months,
        "horizon_months": horizon_months,
        "initial_cash_minor": int(initial_cash_minor),
        "monthly": rows,
        "backtest": {
            "mae_minor": int(backtest["mae_minor"]),
            "wape": float(backtest["wape"]),
            "coverage": float(backtest["coverage"]),
            "n_origins": int(backtest["n_origins"]),
        },
        "warnings": warnings,
        "assumptions": list(FORECAST_ASSUMPTIONS),
    }


def rolling_origin_evaluate(
    monthly: list[MonthlyFlow] | list[dict[str, Any]],
    *,
    horizon: int = 3,
    model: str = "baseline",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Rolling-origin backtest over all origins with no future leakage.

    Origins start once ``MIN_ROLLING_TRAIN`` months are available.  Each origin
    trains on months ``[0, t)`` and forecasts months ``[t, t+horizon)``.
    MAE/WAPE are computed on net cash flow.  Interval coverage uses residual
    quantiles (10th/90th percentile) of the same out-of-sample residuals.
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise EngineInputError("horizon must be a positive integer")
    requested_model = str(model or "baseline").strip().lower()
    if requested_model not in ALLOWED_MODELS:
        raise EngineInputError(f"Unsupported forecast model: {model!r}")
    resolved_settings = settings or get_settings()
    as_of_date = resolved_settings.as_of
    incomes, expenses, labels = _prepare_history(monthly, as_of_date)
    n = len(incomes)

    absolute_errors: list[int] = []
    squared_errors: list[int] = []
    actual_nets: list[int] = []
    forecast_nets: list[int] = []
    income_absolute_errors: list[int] = []
    expense_absolute_errors: list[int] = []
    warnings: list[str] = []
    n_origins = 0

    for origin in range(MIN_ROLLING_TRAIN, n - horizon + 1):
        train_income = incomes[:origin]
        train_expenses = expenses[:origin]
        train_labels = labels[:origin]
        # Derive the first forecast month from the last training label so month
        # numbers align with the history; labels are contiguous YYYY-MM.
        last_train_label = train_labels[-1] if train_labels else None
        if last_train_label is not None:
            try:
                year, month = last_train_label.split("-")[:2]
                first_forecast = add_months(date(int(year), int(month), 1), 1)
            except (ValueError, TypeError):  # pragma: no cover - labels are validated upstream
                first_forecast = add_months(month_start(as_of_date), 1)
        else:  # pragma: no cover
            first_forecast = add_months(month_start(as_of_date), 1)
        forecast_income, forecast_expenses, _method = _forecast_arrays(
            train_income,
            train_expenses,
            train_labels,
            first_forecast,
            horizon,
            requested_model,
            warnings,
        )
        n_origins += 1
        for step in range(horizon):
            actual_income = incomes[origin + step]
            actual_expense = expenses[origin + step]
            actual_net = actual_income - actual_expense
            forecast_net = forecast_income[step] - forecast_expenses[step]
            error = actual_net - forecast_net
            absolute_errors.append(abs(error))
            squared_errors.append(error * error)
            actual_nets.append(actual_net)
            forecast_nets.append(forecast_net)
            income_absolute_errors.append(abs(actual_income - forecast_income[step]))
            expense_absolute_errors.append(abs(actual_expense - forecast_expenses[step]))

    total_errors = len(absolute_errors)
    if total_errors:
        mae = _round_int(Decimal(sum(absolute_errors)) / Decimal(total_errors))
        actual_abs_sum = sum(abs(value) for value in actual_nets)
        error_abs_sum = sum(absolute_errors)
        wape = (error_abs_sum / actual_abs_sum) if actual_abs_sum else 0.0
        residuals = [actual_nets[i] - forecast_nets[i] for i in range(total_errors)]
        # Symmetric empirical prediction interval: the 80th percentile of
        # absolute residuals is the half-width around each point forecast.
        half_width = _quantile_int([abs(value) for value in residuals], INTERVAL_LEVEL)
        assert half_width is not None
        q_low = -int(half_width)
        q_high = int(half_width)
        signed_low = _quantile_int(residuals, 0.10)
        signed_high = _quantile_int(residuals, 0.90)
        covered = sum(
            1
            for i in range(total_errors)
            if forecast_nets[i] - half_width <= actual_nets[i] <= forecast_nets[i] + half_width
        )
        coverage = covered / total_errors
        mae_income = _round_int(
            Decimal(sum(income_absolute_errors)) / Decimal(total_errors)
        )
        mae_expenses = _round_int(
            Decimal(sum(expense_absolute_errors)) / Decimal(total_errors)
        )
    else:
        mae = 0
        wape = 0.0
        coverage = 0.0
        q_low = None
        q_high = None
        half_width = None
        signed_low = None
        signed_high = None
        mae_income = 0
        mae_expenses = 0

    return {
        "model": requested_model,
        "horizon": horizon,
        "mae_minor": mae,
        "wape": round(float(wape), 6),
        "coverage": round(float(coverage), 6),
        "n_origins": n_origins,
        "mae_income_minor": mae_income,
        "mae_expenses_minor": mae_expenses,
        "q10_residual_minor": q_low,
        "q90_residual_minor": q_high,
        "interval_half_width_minor": half_width,
        "interval_level": INTERVAL_LEVEL,
        "signed_residual_p10_minor": signed_low,
        "signed_residual_p90_minor": signed_high,
        "n_errors": total_errors,
        "warnings": list(dict.fromkeys(warnings)),
    }
