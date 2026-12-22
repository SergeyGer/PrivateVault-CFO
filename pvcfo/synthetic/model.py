"""Small data carriers shared by the generator and its PDF renderers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class Row:
    profile_id: str
    account_key: str
    booking_date: date
    value_date: date
    statement_amount_minor: int
    ledger_amount_minor: int
    currency: str
    category: str
    counterparty: str
    description: str
    kind: str
    balance_sign: int
    recurring: bool = False
    anomaly: bool = False
    series_id: str | None = None
    anomaly_reason: str | None = None
    reference: str = ""
    tx_key: str = ""
    source_doc_key: str = ""
    order: int = 0

    def to_transaction_record(self) -> dict[str, Any]:
        return {
            "tx_key": self.tx_key,
            "profile_id": self.profile_id,
            "account_key": self.account_key,
            "booking_date": self.booking_date.isoformat(),
            "value_date": self.value_date.isoformat(),
            "statement_amount_minor": int(self.statement_amount_minor),
            "ledger_amount_minor": int(self.ledger_amount_minor),
            "currency": self.currency,
            "category": self.category,
            "counterparty": self.counterparty,
            "description": self.description,
            "reference": self.reference,
            "external_tx_id": self.tx_key,
            "kind": self.kind,
            "recurring": bool(self.recurring),
            "anomaly": bool(self.anomaly),
            "series_id": self.series_id,
            "anomaly_reason": self.anomaly_reason,
            "balance_sign": self.balance_sign,
            "source_doc_key": self.source_doc_key,
        }


@dataclass
class Statement:
    doc_key: str
    profile_id: str
    account_key: str
    account_kind: str
    template: str
    locale: str
    bank: str
    holder_name: str
    iban: str
    bic: str
    account_number: str
    currency: str
    balance_sign: int
    period_start: date
    period_end: date
    opening_statement_minor: int
    opening_ledger_minor: int
    closing_statement_minor: int
    closing_ledger_minor: int
    rows: list[Row] = field(default_factory=list)
    filename: str = ""
    scanned: bool = False

    @property
    def period_dict(self) -> dict[str, str]:
        return {"start": self.period_start.isoformat(), "end": self.period_end.isoformat()}

    @property
    def rows_count(self) -> int:
        return len(self.rows)
