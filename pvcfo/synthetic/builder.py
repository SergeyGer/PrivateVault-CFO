"""Transaction/statement builder for a single synthetic profile.

The builder only uses the catalogue in :mod:`pvcfo.core.catalog` and core
category/money helpers.  It does not import ledger, engine or advisor code.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from pvcfo.core.categories import MERCHANT_BY_KEY, category_type, label_for, merchant_key_for
from pvcfo.synthetic.common import (
    add_months,
    history_months,
    month_end,
    month_key,
    month_start,
    rng,
)
from pvcfo.synthetic.model import Row, Statement
from pvcfo.synthetic.profiles import ProfileSpec


@dataclass(frozen=True)
class ProfileResult:
    profile_id: str
    rows: list[Row]
    statements: list[Statement]
    series_meta: dict[str, dict[str, Any]]
    accounts: list[dict[str, Any]]
    final_balances: dict[str, dict[str, int]]


# Monthly variable merchants and the deterministic count range for each month.
_VARIABLE_RULES: tuple[tuple[str, int, int, float], ...] = (
    ("rheinmarkt", 2, 4, 0.40),
    ("frischemarkt", 0, 2, 0.45),
    ("bistro_nord", 0, 2, 0.50),
    ("cafe_morgen", 1, 3, 0.35),
    ("bahn_express", 0, 2, 0.45),
    ("apotheke_mitte", 0, 1, 0.35),
    ("modehaus_lumen", 0, 1, 0.55),
    ("elektro_punkt", 0, 1, 0.50),
    ("buchladen_seite", 0, 1, 0.25),
    ("fernweh_reisen", 0, 1, 0.40),
    ("taxi_funk", 0, 1, 0.35),
)
_OCCASIONAL_PROBABILITIES: dict[str, float] = {
    "taxi_funk": 0.35,
    "apotheke_mitte": 0.50,
    "modehaus_lumen": 0.42,
    "elektro_punkt": 0.12,
    "buchladen_seite": 0.24,
    "fernweh_reisen": 0.10,
}
_CARD_SHARE: float = 0.42


def _recurring_amount(seed: int, profile: ProfileSpec, key: str) -> int:
    merchant = MERCHANT_BY_KEY[key]
    random = rng(seed, profile.profile_id, "recurring-amount", key)
    candidate = int(merchant.typical_eur_minor * (0.94 + 0.12 * random.random()))
    return max(merchant.min_eur_minor, min(merchant.max_eur_minor, candidate))


def variable_plan(profile: ProfileSpec, seed: int, months: list[date]) -> list[list[dict[str, Any]]]:
    """Return one deterministic variable-expense event list per month."""
    plan: list[list[dict[str, Any]]] = []
    for month in months:
        random = rng(seed, profile.profile_id, "variable-month", month.year, month.month)
        events: list[dict[str, Any]] = []
        for key, low, high, _card_bias in _VARIABLE_RULES:
            if key in _OCCASIONAL_PROBABILITIES:
                count = 1 if random.random() < _OCCASIONAL_PROBABILITIES[key] else 0
            else:
                count = random.randint(low, high)
            merchant = MERCHANT_BY_KEY[key]
            for occurrence in range(count):
                event_random = rng(
                    seed,
                    profile.profile_id,
                    "variable-event",
                    month.year,
                    month.month,
                    key,
                    occurrence,
                )
                amount = event_random.randint(merchant.min_eur_minor, merchant.max_eur_minor)
                day = event_random.randint(1, 28)
                events.append(
                    {
                        "merchant_key": key,
                        "merchant": merchant.name,
                        "category": merchant.category,
                        "amount_minor": amount,
                        "day": day,
                        "receipt": merchant.receipt,
                    }
                )
        plan.append(events)
    return plan


class ProfileBuilder:
    def __init__(
        self,
        profile: ProfileSpec,
        *,
        seed: int,
        fx_table: Any,
        accounts: list[dict[str, Any]],
    ) -> None:
        self.profile = profile
        self.seed = seed
        self.fx_table = fx_table
        self.accounts = accounts
        self.account_by_key = {account["account_key"]: account for account in accounts}
        self.months = history_months(profile.history_months)
        self.rows_by_account: dict[str, list[Row]] = {
            account["account_key"]: [] for account in accounts
        }
        self.series_meta: dict[str, dict[str, Any]] = {}
        self.statements: list[Statement] = []
        self._order = 0
        self._config = self._prepare_config()

    # -- configuration --------------------------------------------------
    def _prepare_config(self) -> dict[str, Any]:
        profile = self.profile
        monthly_expenses = {
            "wohnbau": True,
            "stadtwerke_energie": True,
            "mobilfunk_klar": True,
            "hausrat": True,
            "kfz_schutz": profile.kfz,
            "fitpulse": profile.fitpulse,
            "streamly": True,
            "klangwelt": profile.klangwelt,
            "kontofuehrung": True,
        }
        config: dict[str, Any] = {
            "monthly_merchants": [key for key, enabled in monthly_expenses.items() if enabled],
            "annual_merchants": [],
            "quarterly_merchants": [],
            "amounts": {},
        }
        if profile.stadtbibliothek:
            config["annual_merchants"].append("stadtbibliothek")
        if profile.kanzlei:
            config["annual_merchants"].append("kanzlei_weber")
        if profile.steuerstelle:
            config["quarterly_merchants"].append("steuerstelle")
        for key in (
            *config["monthly_merchants"],
            *config["annual_merchants"],
            *config["quarterly_merchants"],
        ):
            config["amounts"][key] = _recurring_amount(self.seed, profile, key)
        config["savings_interest"] = max(
            250, min(1900, profile.opening_savings_minor * 5 // 10000)
        )
        config["dividend"] = rng(self.seed, profile.profile_id, "dividend").randint(2500, 9000)
        config["fx_interest"] = rng(self.seed, profile.profile_id, "fx-interest").randint(200, 900)
        config["autokredit"] = (
            _recurring_amount(self.seed, profile, "autokredit")
            if profile.index in (3, 6, 9)
            else None
        )
        return config

    # -- row helpers ----------------------------------------------------
    def _add(
        self,
        *,
        account_key: str,
        when: date,
        statement_amount_minor: int,
        category: str,
        counterparty: str,
        description: str,
        recurring: bool = False,
        series_id: str | None = None,
        cadence: str | None = None,
        anomaly: bool = False,
        anomaly_reason: str | None = None,
    ) -> Row:
        account = self.account_by_key[account_key]
        kind = category_type(category)
        balance_sign = int(account["balance_sign"])
        row = Row(
            profile_id=self.profile.profile_id,
            account_key=account_key,
            booking_date=when,
            value_date=when,
            statement_amount_minor=int(statement_amount_minor),
            ledger_amount_minor=balance_sign * int(statement_amount_minor),
            currency=account["currency"],
            category=category,
            counterparty=counterparty,
            description=description,
            kind=kind,
            balance_sign=balance_sign,
            recurring=bool(recurring),
            anomaly=bool(anomaly),
            series_id=series_id,
            anomaly_reason=anomaly_reason,
            order=self._order,
        )
        self._order += 1
        self.rows_by_account[account_key].append(row)
        if recurring:
            if not series_id or not cadence:
                raise ValueError("Recurring rows require series_id and cadence")
            self.series_meta.setdefault(
                series_id,
                {
                    "series_id": series_id,
                    "profile_id": self.profile.profile_id,
                    "account_key": account_key,
                    "merchant_key": merchant_key_for(counterparty),
                    "counterparty": counterparty,
                    "category": category,
                    "kind": kind,
                    "cadence": cadence,
                    "currency": account["currency"],
                },
            )
        return row

    # -- generation -----------------------------------------------------
    def _recurring_expense(self, month: date, merchant_key: str, cadence: str, day: int) -> None:
        merchant = MERCHANT_BY_KEY[merchant_key]
        amount = int(self._config["amounts"][merchant_key])
        series_id = f"rec-{self.profile.profile_id}-{merchant_key}"
        self._add(
            account_key=f"{self.profile.profile_id}-eur-checking",
            when=month.replace(day=day),
            statement_amount_minor=-amount,
            category=merchant.category,
            counterparty=merchant.name,
            description="Lastschrift",
            recurring=True,
            series_id=series_id,
            cadence=cadence,
        )

    def _generate_rows(self) -> None:
        profile = self.profile
        pid = profile.profile_id
        checking_key = f"{pid}-eur-checking"
        savings_key = f"{pid}-eur-savings"
        credit_key = f"{pid}-eur-credit"
        fx_key = f"{pid}-fx-{profile.fx_currency.lower()}" if profile.fx_currency else None
        has_card = profile.opening_credit_minor is not None
        plan = variable_plan(profile, self.seed, self.months)
        previous_card_charges = 0

        # Anomaly injections: two deliberately large purchases per profile.
        anomaly_offsets = (5, 17) if profile.history_months >= 18 else (4, 13)
        anomaly_specs = {
            anomaly_offsets[0]: (
                "elektro_punkt",
                150000 + profile.index * 15000,
                19,
                "shopping",
            ),
            anomaly_offsets[1]: (
                "fernweh_reisen",
                220000 + profile.index * 25000,
                11,
                "travel",
            ),
        }

        for month_index, month in enumerate(self.months):
            month_random = rng(self.seed, pid, "month", month.year, month.month)
            events = plan[month_index]

            # Assign card/checking channels deterministically.
            for event in events:
                bias = 0.0
                for key, _low, _high, rule_bias in _VARIABLE_RULES:
                    if key == event["merchant_key"]:
                        bias = rule_bias
                        break
                if has_card:
                    assign_random = rng(
                        self.seed,
                        pid,
                        "card-assign",
                        month.year,
                        month.month,
                        event["merchant_key"],
                        event["day"],
                        event["amount_minor"],
                    )
                    event["on_card"] = assign_random.random() < (_CARD_SHARE * (0.8 + bias))
                else:
                    event["on_card"] = False
            if has_card and events and not any(event["on_card"] for event in events):
                events[0]["on_card"] = True

            card_charges = 0
            for event in events:
                if event["on_card"]:
                    card_charges += int(event["amount_minor"])
                    self._add(
                        account_key=credit_key,
                        when=month.replace(day=int(event["day"])),
                        statement_amount_minor=int(event["amount_minor"]),
                        category=event["category"],
                        counterparty=event["merchant"],
                        description=label_for(event["category"]),
                    )

            # Credit card settlement: first month repays the opening balance,
            # later months repay the previous month's charges.
            if has_card:
                payment = int(profile.opening_credit_minor or 0) if month_index == 0 else previous_card_charges
                if payment > 0:
                    self._add(
                        account_key=credit_key,
                        when=month.replace(day=26),
                        statement_amount_minor=-payment,
                        category="transfer",
                        counterparty="Kreditkarte",
                        description="Card payment",
                        recurring=True,
                        series_id=f"rec-{pid}-kreditkarte-credit",
                        cadence="monthly",
                    )
                    self._add(
                        account_key=checking_key,
                        when=month.replace(day=26),
                        statement_amount_minor=-payment,
                        category="transfer",
                        counterparty="Kreditkarte",
                        description="Kreditkartenabrechnung",
                        recurring=True,
                        series_id=f"rec-{pid}-kreditkarte-checking",
                        cadence="monthly",
                    )
                previous_card_charges = card_charges

            # Monthly recurring expenses.
            for merchant_key in self._config["monthly_merchants"]:
                day = {
                    "wohnbau": 1,
                    "stadtwerke_energie": 5,
                    "mobilfunk_klar": 8,
                    "hausrat": 10,
                    "kfz_schutz": 12,
                    "fitpulse": 3,
                    "streamly": 15,
                    "klangwelt": 17,
                    "kontofuehrung": 27,
                }[merchant_key]
                self._recurring_expense(month, merchant_key, "monthly", day)

            # Annual and quarterly recurring expenses.
            if month.month == 3:
                for merchant_key in self._config["annual_merchants"]:
                    if merchant_key == "stadtbibliothek":
                        self._recurring_expense(month, merchant_key, "annual", 20)
            if month.month == 9:
                for merchant_key in self._config["annual_merchants"]:
                    if merchant_key == "kanzlei_weber":
                        self._recurring_expense(month, merchant_key, "annual", 14)
            if month_index % 3 == 0:
                for merchant_key in self._config["quarterly_merchants"]:
                    self._recurring_expense(month, merchant_key, "quarterly", 20)

            # Salary.
            self._add(
                account_key=checking_key,
                when=month.replace(day=28),
                statement_amount_minor=profile.salary_minor,
                category="salary",
                counterparty="Nordwerk GmbH",
                description="Gehalt",
                recurring=True,
                series_id=f"rec-{pid}-nordwerk",
                cadence="monthly",
            )

            # Monthly transfer to savings (both sides of the statement).
            canary_suffix = f" {profile.canary_memo}" if month == date(2026, 5, 1) else ""
            savings_amount = profile.savings_transfer_minor
            self._add(
                account_key=checking_key,
                when=month.replace(day=2),
                statement_amount_minor=-savings_amount,
                category="transfer",
                counterparty="Sparplan",
                description=f"Dauerauftrag{canary_suffix}",
                recurring=True,
                series_id=f"rec-{pid}-sparplan-checking",
                cadence="monthly",
            )
            self._add(
                account_key=savings_key,
                when=month.replace(day=2),
                statement_amount_minor=savings_amount,
                category="transfer",
                counterparty="Sparplan",
                description=f"Dauerauftrag{canary_suffix}",
                recurring=True,
                series_id=f"rec-{pid}-sparplan-savings",
                cadence="monthly",
            )

            # Optional car-loan standing order (transfer, excluded from spend).
            if self._config["autokredit"] is not None:
                amount = int(self._config["autokredit"])
                self._add(
                    account_key=checking_key,
                    when=month.replace(day=9),
                    statement_amount_minor=-amount,
                    category="transfer",
                    counterparty="Autokredit",
                    description="Rate",
                    recurring=True,
                    series_id=f"rec-{pid}-autokredit",
                    cadence="monthly",
                )

            # FX funding and quarterly interest.
            if fx_key and profile.fx_currency and profile.fx_transfer_eur_minor > 0:
                if month_index % 3 == 0:
                    when = month.replace(day=5)
                    eur_amount = profile.fx_transfer_eur_minor
                    local_amount = self.fx_table.convert_minor(
                        eur_amount, "EUR", profile.fx_currency, when
                    )
                    self._add(
                        account_key=checking_key,
                        when=when,
                        statement_amount_minor=-eur_amount,
                        category="transfer",
                        counterparty="FX Transfer",
                        description="Devisentransfer",
                        recurring=True,
                        series_id=f"rec-{pid}-fxtransfer-checking",
                        cadence="quarterly",
                    )
                    self._add(
                        account_key=fx_key,
                        when=when,
                        statement_amount_minor=local_amount,
                        category="transfer",
                        counterparty="FX Transfer",
                        description="Transfer",
                        recurring=True,
                        series_id=f"rec-{pid}-fxtransfer-fx",
                        cadence="quarterly",
                    )
                if month_index % 3 == 2:
                    self._add(
                        account_key=fx_key,
                        when=month.replace(day=20),
                        statement_amount_minor=int(self._config["fx_interest"]),
                        category="interest",
                        counterparty="Zinsgutschrift",
                        description="Interest",
                        recurring=True,
                        series_id=f"rec-{pid}-zinsgutschrift-fx",
                        cadence="quarterly",
                    )

            # Savings interest, monthly; dividends, quarterly.
            self._add(
                account_key=savings_key,
                when=month_end(month),
                statement_amount_minor=int(self._config["savings_interest"]),
                category="interest",
                counterparty="Zinsgutschrift",
                description="Zinsgutschrift",
                recurring=True,
                series_id=f"rec-{pid}-zinsgutschrift-savings",
                cadence="monthly",
            )
            if month_index % 3 == 2:
                self._add(
                    account_key=savings_key,
                    when=month.replace(day=15),
                    statement_amount_minor=int(self._config["dividend"]),
                    category="dividends",
                    counterparty="Dividende",
                    description="Dividende",
                    recurring=True,
                    series_id=f"rec-{pid}-dividende-savings",
                    cadence="quarterly",
                )

            # Variable spending events not assigned to the credit card.
            for event in events:
                if event["on_card"]:
                    continue
                self._add(
                    account_key=checking_key,
                    when=month.replace(day=int(event["day"])),
                    statement_amount_minor=-int(event["amount_minor"]),
                    category=event["category"],
                    counterparty=event["merchant"],
                    description="Lastschrift",
                )

            # Injected anomalies (large outliers, labelled and flagged).
            if month_index in anomaly_specs:
                merchant_key, amount, day, category = anomaly_specs[month_index]
                merchant = MERCHANT_BY_KEY[merchant_key]
                self._add(
                    account_key=checking_key,
                    when=month.replace(day=day),
                    statement_amount_minor=-amount,
                    category=category,
                    counterparty=merchant.name,
                    description="Kartenzahlung",
                    anomaly=True,
                    anomaly_reason="large_amount_outlier",
                )

            # Occasional freelance income and refunds.
            freelance_random = rng(self.seed, pid, "freelance", month.year, month.month)
            if freelance_random.random() < 0.15:
                merchant = MERCHANT_BY_KEY["freelance_studio"]
                event_random = rng(
                    self.seed, pid, "freelance-amount", month.year, month.month
                )
                amount = event_random.randint(merchant.min_eur_minor, merchant.max_eur_minor)
                self._add(
                    account_key=checking_key,
                    when=month.replace(day=event_random.randint(6, 24)),
                    statement_amount_minor=amount,
                    category="freelance",
                    counterparty=merchant.name,
                    description="Überweisung",
                )
            refund_random = rng(self.seed, pid, "refund", month.year, month.month)
            if refund_random.random() < 0.18:
                merchant = MERCHANT_BY_KEY["rueckerstattung"]
                event_random = rng(self.seed, pid, "refund-amount", month.year, month.month)
                amount = event_random.randint(merchant.min_eur_minor, merchant.max_eur_minor)
                self._add(
                    account_key=checking_key,
                    when=month.replace(day=event_random.randint(3, 26)),
                    statement_amount_minor=amount,
                    category="refunds",
                    counterparty=merchant.name,
                    description="Rückerstattung",
                )

            # A small profile-dependent use of the month RNG keeps the stream
            # explicitly consumed (documented deterministic ordering).
            _ = month_random.random()

    # -- statements and keys -------------------------------------------
    def _ensure_checking_liquidity(self) -> None:
        checking = self.account_by_key[f"{self.profile.profile_id}-eur-checking"]
        rows = sorted(
            self.rows_by_account[checking["account_key"]],
            key=lambda row: (row.booking_date, row.order),
        )
        running = 0
        minimum = 0
        for row in rows:
            running += row.ledger_amount_minor
            minimum = min(minimum, running)
        required = -minimum + 50000 if minimum < 0 else 0
        opening = max(int(checking["opening_balance_statement_minor"]), required)
        if opening != checking["opening_balance_statement_minor"]:
            checking["opening_balance_statement_minor"] = opening
            checking["opening_balance_ledger_minor"] = opening

    def _build_statements(self) -> None:
        for account in self.accounts:
            if not account["has_statements"]:
                continue
            key = account["account_key"]
            rows = self.rows_by_account[key]
            cadence = account["statement_cadence"]
            groups: dict[tuple[date, date], list[Row]] = {}
            for row in rows:
                if cadence == "monthly":
                    start = month_start(row.booking_date)
                    end = month_end(start)
                elif cadence == "quarterly":
                    month_delta = (
                        (row.booking_date.year - self.months[0].year) * 12
                        + row.booking_date.month
                        - self.months[0].month
                    )
                    block = month_delta // 3
                    start = add_months(self.months[0], block * 3)
                    end = month_end(add_months(start, 2))
                else:
                    raise ValueError(f"Unsupported cadence: {cadence}")
                groups.setdefault((start, end), []).append(row)
            balance_sign = int(account["balance_sign"])
            ledger_balance = balance_sign * int(account["opening_balance_statement_minor"])
            suffix = key.split("-", 1)[1]
            for (start, end) in sorted(groups):
                statement_rows = sorted(
                    groups[(start, end)], key=lambda row: (row.booking_date, row.order)
                )
                opening_ledger = ledger_balance
                opening_statement = opening_ledger * balance_sign
                ledger_sum = sum(int(row.ledger_amount_minor) for row in statement_rows)
                closing_ledger = opening_ledger + ledger_sum
                closing_statement = closing_ledger * balance_sign
                if opening_statement < 0 or closing_statement < 0:
                    raise AssertionError(
                        f"Negative printed balance for {key}: opening={opening_statement}, "
                        f"closing={closing_statement}"
                    )
                if cadence == "monthly":
                    label = month_key(start)
                else:
                    label = f"{month_key(start)}_{month_key(end)}"
                doc_key = f"doc-{self.profile.profile_id}-{suffix}-{label}"
                filename = (
                    f"documents/{self.profile.profile_id}/statements/{doc_key}.pdf"
                )
                statement = Statement(
                    doc_key=doc_key,
                    profile_id=self.profile.profile_id,
                    account_key=key,
                    account_kind=str(account["kind"]),
                    template=str(account["template"]),
                    locale=self.profile.locale,
                    bank=str(account["bank"]),
                    holder_name=self.profile.full_name,
                    iban=str(account["iban"]),
                    bic=str(account["bic"]),
                    account_number=str(account["account_number"]),
                    currency=str(account["currency"]),
                    balance_sign=balance_sign,
                    period_start=start,
                    period_end=end,
                    opening_statement_minor=opening_statement,
                    opening_ledger_minor=opening_ledger,
                    closing_statement_minor=closing_statement,
                    closing_ledger_minor=closing_ledger,
                    rows=statement_rows,
                    filename=filename,
                )
                for row in statement_rows:
                    row.source_doc_key = doc_key
                self.statements.append(statement)
                ledger_balance = closing_ledger
            account["closing_balance_statement_minor"] = (
                ledger_balance * balance_sign
            )
            account["closing_balance_ledger_minor"] = ledger_balance

    def _assign_references(self) -> None:
        prefixes = {
            "nordbank_giro": "NB",
            "atlas_current": "ATL",
            "atlas_credit": "ATL-CC",
        }
        by_prefix: dict[str, list[Row]] = {}
        for rows in self.rows_by_account.values():
            for item in rows:
                account = self.account_by_key[item.account_key]
                template = account.get("template")
                if template not in prefixes:
                    continue
                by_prefix.setdefault(prefixes[str(template)], []).append(item)
        for prefix, rows in by_prefix.items():
            ordered = sorted(rows, key=lambda row: (row.booking_date, row.account_key, row.order))
            for counter, row in enumerate(ordered, start=1):
                row.reference = f"{prefix}-{row.booking_date.year}-{counter:06d}"

    def _assign_tx_keys(self) -> None:
        all_rows = [row for rows in self.rows_by_account.values() for row in rows]
        ordered = sorted(
            all_rows,
            key=lambda row: (row.booking_date, row.account_key, row.reference, row.order),
        )
        for number, row in enumerate(ordered, start=1):
            row.tx_key = f"tx-{self.profile.profile_id}-{number:06d}"

    def build(self) -> ProfileResult:
        self._generate_rows()
        self._ensure_checking_liquidity()
        self._build_statements()
        self._assign_references()
        self._assign_tx_keys()
        all_rows = [row for rows in self.rows_by_account.values() for row in rows]
        all_rows.sort(
            key=lambda row: (row.booking_date, row.account_key, row.reference, row.order)
        )
        final_balances = {
            account["account_key"]: {
                "opening_statement_minor": int(account["opening_balance_statement_minor"]),
                "opening_ledger_minor": int(account["opening_balance_ledger_minor"]),
                "closing_statement_minor": int(
                    account.get("closing_balance_statement_minor", 0)
                ),
                "closing_ledger_minor": int(account.get("closing_balance_ledger_minor", 0)),
            }
            for account in self.accounts
        }
        return ProfileResult(
            profile_id=self.profile.profile_id,
            rows=all_rows,
            statements=sorted(
                self.statements,
                key=lambda st: (st.profile_id, st.account_key, st.period_start, st.doc_key),
            ),
            series_meta=dict(self.series_meta),
            accounts=self.accounts,
            final_balances=final_balances,
        )
