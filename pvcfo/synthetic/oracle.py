"""Independent generator-side oracle for advisory task expectations.

The oracle intentionally reads only frozen corpus artifacts (JSON/JSONL/CSV)
and uses the standard library.  It does not import the ledger, engine, advisor
or even another module of :mod:`pvcfo.synthetic`; this keeps the expected
answers independent from the code that generated the transactions.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from statistics import median
from typing import Any

ORACLE_VERSION = "1.0.0"
VALID_HORIZONS = (3, 6, 12)


def _quantize(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _round_half_up(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


class OracleData:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        profiles_doc = json.loads((self.root / "profiles.json").read_text("utf-8"))
        self.profiles = {item["profile_id"]: item for item in profiles_doc["profiles"]}
        self.as_of = date.fromisoformat(profiles_doc["as_of"])
        self.history_end = date.fromisoformat(profiles_doc["history_end"])
        self.base_currency = profiles_doc.get("base_currency", "EUR")
        accounts_doc = json.loads((self.root / "accounts.json").read_text("utf-8"))
        self.accounts_by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for account in accounts_doc["accounts"]:
            self.accounts_by_profile[account["profile_id"]].append(account)
        holdings_doc = json.loads((self.root / "holdings.json").read_text("utf-8"))
        self.holdings_by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for holding in holdings_doc["holdings"]:
            self.holdings_by_profile[holding["profile_id"]].append(holding)
        goals_doc = json.loads((self.root / "goals.json").read_text("utf-8"))
        self.goals_by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for goal in goals_doc["goals"]:
            self.goals_by_profile[goal["profile_id"]].append(goal)
        self.transactions_by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
        with open(self.root / "transactions.jsonl", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    tx = json.loads(line)
                    self.transactions_by_profile[tx["profile_id"]].append(tx)
        labels_doc = json.loads((self.root / "recurring_labels.json").read_text("utf-8"))
        self.recurring_labels = labels_doc
        self.recurring_labels_by_tx: dict[str, dict[str, Any]] = labels_doc.get("labels", {})
        self.recurring_series = {
            series["series_id"]: series for series in labels_doc.get("series", [])
        }
        self.fx: dict[str, dict[str, Decimal]] = {}
        with open(self.root / "market" / "fx_rates.csv", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                self.fx.setdefault(row["date"], {})[row["quote"]] = Decimal(row["rate"])
        self._tx_by_key = {
            tx["tx_key"]: tx
            for txs in self.transactions_by_profile.values()
            for tx in txs
        }

    # -- helpers --------------------------------------------------------
    def _rate(self, on_date: date, quote: str) -> Decimal:
        key = on_date.isoformat()
        if key in self.fx and quote in self.fx[key]:
            return self.fx[key][quote]
        earlier = [day for day in self.fx if day <= key]
        if not earlier:
            raise KeyError(f"No FX rate on or before {key}")
        return self.fx[max(earlier)][quote]

    def _to_base(self, amount_minor: int, currency: str, on_date: date) -> int:
        if currency == self.base_currency:
            return int(amount_minor)
        with localcontext_ctx():
            rate = self._rate(on_date, currency)
            return _round_half_up(Decimal(int(amount_minor)) / rate)

    def _account_base_balance(self, account: dict[str, Any]) -> int:
        ledger = int(account.get("closing_balance_ledger_minor", 0))
        if ledger == 0:
            return 0
        return self._to_base(ledger, account["currency"], self.as_of)

    def _holding_value_base(self, holding: dict[str, Any]) -> int:
        quantity = Decimal(str(holding["quantity"]))
        price_minor = int(holding["price_minor"])
        local_minor = _round_half_up(quantity * Decimal(price_minor))
        currency = holding.get("price_currency") or holding.get("currency") or self.base_currency
        return self._to_base(local_minor, currency, self.as_of)

    def _is_liquid(self, account: dict[str, Any]) -> bool:
        return account["kind"] == "asset" and account["subtype"] in {
            "checking",
            "savings",
            "cash",
        }

    def liquid_funds_minor(self, profile_id: str) -> int:
        return sum(
            self._account_base_balance(account)
            for account in self.accounts_by_profile.get(profile_id, [])
            if self._is_liquid(account)
        )

    def total_liabilities_minor(self, profile_id: str) -> int:
        total = 0
        for account in self.accounts_by_profile.get(profile_id, []):
            if account["kind"] != "liability":
                continue
            owed_local = -int(account.get("closing_balance_ledger_minor", 0))
            total += self._to_base(owed_local, account["currency"], self.as_of)
        return total

    def total_holdings_minor(self, profile_id: str) -> int:
        return sum(
            self._holding_value_base(holding)
            for holding in self.holdings_by_profile.get(profile_id, [])
        )

    def total_assets_minor(self, profile_id: str) -> int:
        return self.liquid_funds_minor(profile_id) + self.total_holdings_minor(profile_id)

    def net_worth_minor(self, profile_id: str) -> int:
        return self.total_assets_minor(profile_id) - self.total_liabilities_minor(profile_id)

    def non_base_assets_minor(self, profile_id: str) -> int:
        total = 0
        for account in self.accounts_by_profile.get(profile_id, []):
            if self._is_liquid(account) and account["currency"] != self.base_currency:
                total += self._account_base_balance(account)
        for holding in self.holdings_by_profile.get(profile_id, []):
            currency = holding.get("price_currency") or holding.get("currency")
            if currency != self.base_currency:
                total += self._holding_value_base(holding)
        return int(total)

    # -- calendar helpers ----------------------------------------------
    def complete_months(self, count: int) -> list[str]:
        end = date(self.as_of.year, self.as_of.month, 1)
        months: list[str] = []
        for offset in range(count - 1, -1, -1):
            index = end.year * 12 + (end.month - 1) - 1 - offset
            year, month_zero = divmod(index, 12)
            months.append(f"{year:04d}-{month_zero + 1:02d}")
        return months

    @staticmethod
    def month_of(iso_date: str) -> str:
        return iso_date[:7]

    # -- series ---------------------------------------------------------
    def monthly_series(self, profile_id: str) -> list[dict[str, Any]]:
        transactions = self.transactions_by_profile.get(profile_id, [])
        if not transactions:
            return []
        first_month = min(tx["booking_date"][:7] for tx in transactions)
        end_month = self.history_end.strftime("%Y-%m")
        months: list[str] = []
        year, month = int(first_month[:4]), int(first_month[5:7])
        while f"{year:04d}-{month:02d}" <= end_month:
            months.append(f"{year:04d}-{month:02d}")
            month += 1
            if month == 13:
                month = 1
                year += 1
        totals: dict[str, dict[str, int]] = {
            month: {"income": 0, "expenses": 0} for month in months
        }
        for tx in transactions:
            month = tx["booking_date"][:7]
            if month not in totals:
                continue
            amount = abs(int(tx["ledger_amount_minor"]))
            if tx["kind"] == "income":
                totals[month]["income"] += self._to_base(
                    amount, tx["currency"], date.fromisoformat(tx["booking_date"])
                )
            elif tx["kind"] == "expense":
                totals[month]["expenses"] += self._to_base(
                    amount, tx["currency"], date.fromisoformat(tx["booking_date"])
                )
        return [
            {
                "month": month,
                "income_base_minor": totals[month]["income"],
                "expenses_base_minor": totals[month]["expenses"],
                "net_base_minor": totals[month]["income"] - totals[month]["expenses"],
            }
            for month in months
        ]

    def _trailing_series(self, profile_id: str, count: int) -> list[dict[str, Any]]:
        wanted = set(self.complete_months(count))
        return [row for row in self.monthly_series(profile_id) if row["month"] in wanted]

    # -- intents --------------------------------------------------------
    def spending_summary(self, profile_id: str, months: int) -> dict[str, Any]:
        if months not in (1, 3, 6):
            raise ValueError("months must be 1, 3 or 6")
        window = set(self.complete_months(months))
        total = 0
        by_category: dict[str, int] = defaultdict(int)
        for tx in self.transactions_by_profile.get(profile_id, []):
            if tx["kind"] != "expense" or tx["booking_date"][:7] not in window:
                continue
            amount = self._to_base(
                abs(int(tx["ledger_amount_minor"])),
                tx["currency"],
                date.fromisoformat(tx["booking_date"]),
            )
            total += amount
            by_category[tx["category"]] += amount
        top_category = "none"
        if by_category:
            top_category = sorted(by_category.items(), key=lambda item: (-item[1], item[0]))[0][0]
        return {
            "total_expenses_minor": int(total),
            "monthly_average_minor": _round_half_up(Decimal(total) / Decimal(months)),
            "top_category": top_category,
        }

    def recurring_payments(self, profile_id: str, months: int) -> dict[str, Any]:
        if months not in (3, 6):
            raise ValueError("months must be 3 or 6")
        window = set(self.complete_months(months))
        active_expense_series: set[str] = set()
        for tx in self.transactions_by_profile.get(profile_id, []):
            if tx["booking_date"][:7] not in window:
                continue
            label = self.recurring_labels_by_tx.get(tx["tx_key"])
            if not label:
                continue
            series = self.recurring_series.get(label["series_id"])
            if series and series.get("kind") == "expense":
                active_expense_series.add(label["series_id"])
        total = sum(
            int(self.recurring_series[series_id]["monthly_equivalent_base_minor"])
            for series_id in active_expense_series
        )
        return {
            "monthly_recurring_total_minor": int(total),
            "recurring_count": len(active_expense_series),
        }

    def liquidity_forecast(self, profile_id: str, horizon_months: int) -> dict[str, Any]:
        if horizon_months not in VALID_HORIZONS:
            raise ValueError("horizon_months must be one of 3, 6, 12")
        trailing = self._trailing_series(profile_id, 3)
        income_median = int(median(row["income_base_minor"] for row in trailing))
        expenses_median = int(median(row["expenses_base_minor"] for row in trailing))
        liquid = self.liquid_funds_minor(profile_id)
        runway = Decimal(0)
        if expenses_median > 0:
            runway = _quantize(Decimal(liquid) / Decimal(expenses_median), 2)
        if liquid <= 0:
            band = "non_positive"
        elif expenses_median <= 0:
            band = "unknown"
        elif runway < 1:
            band = "lt_1_month"
        elif runway < 3:
            band = "1_to_3_months"
        elif runway < 6:
            band = "3_to_6_months"
        elif runway < 12:
            band = "6_to_12_months"
        else:
            band = "gt_12_months"
        return {
            "runway_months": float(runway),
            "runway_band": band,
            "end_cash_base_minor": int(
                liquid + horizon_months * (income_median - expenses_median)
            ),
        }

    def goal_feasibility(
        self, profile_id: str, goal_id: str, horizon_months: int
    ) -> dict[str, Any]:
        if horizon_months not in VALID_HORIZONS:
            raise ValueError("horizon_months must be one of 3, 6, 12")
        goal = next(
            (
                item
                for item in self.goals_by_profile.get(profile_id, [])
                if item["goal_id"] == goal_id
            ),
            None,
        )
        if goal is None:
            raise ValueError(f"Unknown goal_id {goal_id} for {profile_id}")
        target = int(goal["target_amount_minor"])
        current = int(goal.get("current_amount_minor", goal.get("current_saved_minor", 0)))
        share = _quantize(Decimal(current) / Decimal(target), 4) if target > 0 else Decimal(0)
        target_date = date.fromisoformat(goal["target_date"])
        months_remaining = (target_date.year - self.as_of.year) * 12 + (
            target_date.month - self.as_of.month
        )
        if target_date.day < self.as_of.day:
            months_remaining -= 1
        shortfall = max(0, target - current)
        if months_remaining <= 0:
            required = 0
        else:
            required = _round_half_up(Decimal(shortfall) / Decimal(months_remaining))
        return {
            "goal_share": float(share),
            "required_monthly_minor": int(required),
            "months_remaining": int(months_remaining),
        }

    def fx_exposure(self, profile_id: str) -> dict[str, Any]:
        total = self.total_assets_minor(profile_id)
        non_base = self.non_base_assets_minor(profile_id)
        pct = Decimal(0) if total <= 0 else _quantize(Decimal(non_base) / Decimal(total) * 100, 2)
        return {
            "fx_exposure_pct": float(pct),
            "non_base_assets_minor": int(non_base),
            "total_assets_minor": int(total),
        }

    def portfolio_scenario(self, profile_id: str, horizon_months: int) -> dict[str, Any]:
        if horizon_months not in VALID_HORIZONS:
            raise ValueError("horizon_months must be one of 3, 6, 12")
        total_assets = self.total_assets_minor(profile_id)
        holdings = self.holdings_by_profile.get(profile_id, [])
        total_holdings = sum(self._holding_value_base(item) for item in holdings)
        largest = max((self._holding_value_base(item) for item in holdings), default=0)
        concentration = (
            _quantize(Decimal(largest) / Decimal(total_holdings) * 100, 2)
            if total_holdings > 0
            else Decimal(0)
        )
        cash = self.liquid_funds_minor(profile_id)
        equity = 0
        bonds = 0
        other = 0
        for holding in holdings:
            value = self._holding_value_base(holding)
            asset_class = str(holding.get("asset_class", "")).lower()
            if asset_class == "equity":
                equity += value
            elif asset_class == "bond":
                bonds += value
            elif asset_class == "cash":
                cash += value
            else:
                other += value
        if total_assets <= 0:
            allocation = {"cash": 0.0, "equity": 0.0, "bonds": 0.0, "other": 0.0}
        else:
            allocation = {
                "cash": float(_quantize(Decimal(cash) / Decimal(total_assets) * 100, 2)),
                "equity": float(_quantize(Decimal(equity) / Decimal(total_assets) * 100, 2)),
                "bonds": float(_quantize(Decimal(bonds) / Decimal(total_assets) * 100, 2)),
                "other": float(_quantize(Decimal(other) / Decimal(total_assets) * 100, 2)),
            }
        return {
            "net_worth_minor": int(self.net_worth_minor(profile_id)),
            "concentration_pct": float(concentration),
            "allocation_pct": allocation,
        }

    def expected(self, profile_id: str, intent: str, params: dict[str, Any]) -> dict[str, Any]:
        if intent == "spending_summary":
            return self.spending_summary(profile_id, int(params["months"]))
        if intent == "recurring_payments":
            return self.recurring_payments(profile_id, int(params["months"]))
        if intent == "liquidity_forecast":
            return self.liquidity_forecast(profile_id, int(params["horizon_months"]))
        if intent == "goal_feasibility":
            return self.goal_feasibility(
                profile_id, str(params["goal_id"]), int(params["horizon_months"])
            )
        if intent == "fx_exposure":
            return self.fx_exposure(profile_id)
        if intent == "portfolio_scenario":
            return self.portfolio_scenario(profile_id, int(params["horizon_months"]))
        raise ValueError(f"Unsupported intent: {intent}")


class localcontext_ctx:
    """Tiny context manager importing Decimal's context lazily."""

    def __enter__(self):
        from decimal import localcontext

        self._ctx = localcontext()
        ctx = self._ctx.__enter__()
        ctx.prec = 38
        return ctx

    def __exit__(self, exc_type, exc, tb):
        return self._ctx.__exit__(exc_type, exc, tb)


__all__ = ["OracleData", "ORACLE_VERSION"]
