"""Shared deterministic helpers for the synthetic corpus generator.

Only the standard library and the pure core money/category helpers are used
here.  Nothing in this package imports the ledger, engine, advisor or database
layers: the corpus must stay independent from the code that consumes it.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path

from pvcfo.core.money import format_minor

CORPUS_VERSION = "corpus_v1"
GENERATOR_VERSION = "1.0.0"
DEFAULT_SEED = 20261212
AS_OF = date(2026, 12, 22)
HISTORY_END = date(2026, 11, 30)
FX_START = date(2023, 12, 1)
FX_END = date(2026, 12, 22)
BASE_CURRENCY = "EUR"
SUPPORTED_FX_QUOTES: tuple[str, ...] = ("USD", "GBP", "CHF")

NORD_BANK = "NORD BANK AG"
NORD_BIC = "NORDDEFFXXX"
ATLAS_BANK = "ATLAS BANK PLC"
ATLAS_BIC = "ATLSGB2LXXX"
NORD_TEMPLATE = "nordbank_giro"
ATLAS_CURRENT_TEMPLATE = "atlas_current"
ATLAS_CREDIT_TEMPLATE = "atlas_credit"

PROFILE_IDS: tuple[str, ...] = tuple(f"P{i:02d}" for i in range(1, 11))
SPLITS: dict[str, tuple[str, ...]] = {
    "train": ("P01", "P02", "P03", "P04", "P05", "P06"),
    "dev": ("P07", "P08"),
    "test": ("P09", "P10"),
}
PROFILE_SPLIT: dict[str, str] = {
    pid: split for split, ids in SPLITS.items() for pid in ids
}

# Fictitious bank routing codes.  The bank names and BICs are invented for this
# corpus; the IBAN check digits are real mod-97 check digits over the synthetic
# BBAN so validators accept them without pointing at a real account.
DE_FICTITIOUS_BLZ: tuple[str, ...] = tuple(f"999100{i:02d}" for i in range(1, 10))
GB_FICTITIOUS_BANK_CODE = "ATLS"
GB_FICTITIOUS_SORT_CODES: tuple[str, ...] = tuple(
    f"0000{i:02d}" for i in range(1, 10)
)


def stable_int(seed: int, *parts: object) -> int:
    payload = "|".join([str(seed), *(str(part) for part in parts)])
    return int.from_bytes(hashlib.sha256(payload.encode("utf-8")).digest()[:8], "big")


def rng(seed: int, *parts: object) -> random.Random:
    return random.Random(stable_int(seed, *parts))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def write_jsonl(path: Path, records: Iterable[object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def iso(value: date) -> str:
    return value.isoformat()


# ---------------------------------------------------------------------------
# Calendar helpers
# ---------------------------------------------------------------------------


def month_start(value: date) -> date:
    return value.replace(day=1)


def month_end(value: date) -> date:
    last = calendar.monthrange(value.year, value.month)[1]
    return value.replace(day=last)


def add_months(value: date, months: int) -> date:
    month_index = value.year * 12 + (value.month - 1) + months
    year, month_zero = divmod(month_index, 12)
    return date(year, month_zero + 1, 1)


def trailing_months(end_month: date, count: int) -> list[date]:
    end = month_start(end_month)
    return [add_months(end, -offset) for offset in range(count - 1, -1, -1)]


def history_months(months: int, end: date = HISTORY_END) -> list[date]:
    return trailing_months(month_start(end), months)


def month_key(value: date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def quarter_blocks(months: list[date]) -> list[list[date]]:
    """Split a list of first-of-month dates into (usually three-month) blocks."""
    blocks: list[list[date]] = []
    for index in range(0, len(months), 3):
        blocks.append(months[index : index + 3])
    return blocks


# ---------------------------------------------------------------------------
# FX
# ---------------------------------------------------------------------------

_FX_CENTERS: dict[str, Decimal] = {
    "USD": Decimal("1.0850"),
    "GBP": Decimal("0.8620"),
    "CHF": Decimal("0.9410"),
}
_FX_BOUNDS: dict[str, tuple[Decimal, Decimal]] = {
    "USD": (Decimal("0.9800"), Decimal("1.2200")),
    "GBP": (Decimal("0.8000"), Decimal("0.9300")),
    "CHF": (Decimal("0.8800"), Decimal("1.0300")),
}


def generate_fx_rows(seed: int = DEFAULT_SEED) -> list[dict[str, object]]:
    """Create deterministic daily EUR/USD, EUR/GBP and EUR/CHF fixture rows.

    Weekends carry the previous business-day rate.  The generator uses a
    bounded, mean-reverting random walk; no external market data is used.
    """
    generator = rng(seed, "fx-rates")
    last = dict(_FX_CENTERS)
    rows: list[dict[str, object]] = []
    current = FX_START
    while current <= FX_END:
        if current.weekday() < 5:
            for quote in SUPPORTED_FX_QUOTES:
                center = _FX_CENTERS[quote]
                lower, upper = _FX_BOUNDS[quote]
                noise = Decimal(str(generator.uniform(-0.0038, 0.0038)))
                value = last[quote] + center * noise + (center - last[quote]) * Decimal("0.03")
                value = max(lower, min(upper, value))
                last[quote] = value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        for quote in SUPPORTED_FX_QUOTES:
            rows.append(
                {
                    "date": current.isoformat(),
                    "base": "EUR",
                    "quote": quote,
                    "rate": f"{last[quote]:.4f}",
                    "source": "synthetic_fixture",
                }
            )
        current += timedelta(days=1)
    return rows


def fx_rows_to_csv_text(rows: list[dict[str, object]]) -> str:
    lines = ["date,base,quote,rate,source"]
    for row in rows:
        lines.append(
            f"{row['date']},{row['base']},{row['quote']},{row['rate']},{row['source']}"
        )
    return "\n".join(lines) + "\n"


def parse_fx_rows(rows: Iterable[dict[str, object]]) -> dict[str, dict[str, Decimal]]:
    table: dict[str, dict[str, Decimal]] = {}
    for row in rows:
        day = str(row["date"])
        table.setdefault(day, {})[str(row["quote"])] = Decimal(str(row["rate"]))
    return table


@dataclass(frozen=True)
class FxTable:
    rates: dict[str, dict[str, Decimal]]

    @classmethod
    def from_rows(cls, rows: Iterable[dict[str, object]]) -> FxTable:
        return cls(parse_fx_rows(rows))

    def rate(self, on_date: date, quote: str) -> Decimal:
        key = on_date.isoformat()
        if key in self.rates and quote in self.rates[key]:
            return self.rates[key][quote]
        earlier = [day for day in self.rates if day <= key]
        if not earlier:
            raise KeyError(f"No FX rate on or before {key}")
        return self.rates[max(earlier)][quote]

    def convert_minor(
        self,
        amount_minor: int,
        from_currency: str,
        to_currency: str,
        on_date: date,
    ) -> int:
        from_currency = from_currency.upper()
        to_currency = to_currency.upper()
        if from_currency == to_currency:
            return int(amount_minor)
        with localcontext() as ctx:
            ctx.prec = 38
            if from_currency == "EUR":
                rate = self.rate(on_date, to_currency)
                value = Decimal(int(amount_minor)) * rate
            elif to_currency == "EUR":
                rate = self.rate(on_date, from_currency)
                value = Decimal(int(amount_minor)) / rate
            else:
                from_rate = self.rate(on_date, from_currency)
                to_rate = self.rate(on_date, to_currency)
                value = Decimal(int(amount_minor)) / from_rate * to_rate
            return int(value.to_integral_value(rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------------------
# IBANs (valid checksum, invented bank codes)
# ---------------------------------------------------------------------------


def _iban_mod97(value: str) -> int:
    digits = []
    for char in value:
        if char.isdigit():
            digits.append(char)
        else:
            digits.append(str(ord(char.upper()) - ord("A") + 10))
    return int("".join(digits)) % 97


def _check_digits(country: str, bban: str) -> str:
    remainder = _iban_mod97(bban + country + "00")
    return f"{98 - remainder:02d}"


def make_de_iban(blz: str, account: str) -> str:
    if len(blz) != 8 or not blz.isdigit():
        raise ValueError("DE BLZ must be eight digits")
    account = account.zfill(10)
    if len(account) != 10 or not account.isdigit():
        raise ValueError("DE account must be ten digits")
    bban = blz + account
    return "DE" + _check_digits("DE", bban) + bban


def make_gb_iban(sort_code: str, account: str) -> str:
    if len(sort_code) != 6 or not sort_code.isdigit():
        raise ValueError("GB sort code must be six digits")
    account = account.zfill(8)
    if len(account) != 8 or not account.isdigit():
        raise ValueError("GB account must be eight digits")
    bban = GB_FICTITIOUS_BANK_CODE + sort_code + account
    return "GB" + _check_digits("GB", bban) + bban


def validate_iban(iban: str) -> bool:
    compact = "".join(iban.split()).upper()
    if len(compact) < 15 or len(compact) > 34:
        return False
    rearranged = compact[4:] + compact[:4]
    return _iban_mod97(rearranged) == 1


def format_iban(iban: str) -> str:
    compact = "".join(iban.split()).upper()
    return " ".join(compact[i : i + 4] for i in range(0, len(compact), 4))


def mask_iban(iban: str) -> str:
    compact = "".join(iban.split()).upper()
    return f"{compact[:4]} •••• •••• {compact[-4:]}"


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def format_amount(amount_minor: int, currency: str, locale: str) -> str:
    return format_minor(amount_minor, currency, locale=locale, include_code=False)


def format_amount_with_currency(amount_minor: int, currency: str, locale: str) -> str:
    return format_minor(amount_minor, currency, locale=locale, include_code=True)


def month_abbrev_en(value: date) -> str:
    return value.strftime("%b")


def fmt_de_date(value: date) -> str:
    return value.strftime("%d.%m.%Y")


def fmt_en_date(value: date) -> str:
    return value.strftime("%d %b %Y")


def fmt_de_datetime(value: date, hour: int, minute: int) -> str:
    return f"{value.strftime('%d.%m.%Y')} {hour:02d}:{minute:02d}"


def fmt_en_datetime(value: date, hour: int, minute: int) -> str:
    return f"{value.strftime('%d %b %Y')} {hour:02d}:{minute:02d}"


def rounded_ratio(numerator: int, denominator: int, places: int) -> Decimal:
    if denominator <= 0:
        return Decimal("0")
    quantum = Decimal(1).scaleb(-places)
    return (Decimal(int(numerator)) / Decimal(int(denominator))).quantize(
        quantum, rounding=ROUND_HALF_UP
    )
