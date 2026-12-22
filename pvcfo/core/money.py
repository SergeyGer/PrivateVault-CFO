"""Fixed-precision money and locale-aware amount parsing.

Posted money is always stored as a signed integer count of minor units
(``amount_minor``) with an ISO-4217 currency.  Binary floating point is never
used for monetary values.  All arithmetic in this module uses
``decimal.Decimal`` with explicit output quantisation (``ROUND_HALF_UP``).

Supported currencies use two decimal places (EUR/USD/GBP/CHF).  Extending the
table is explicit: unknown currencies are rejected rather than guessed.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

SUPPORTED_CURRENCIES: tuple[str, ...] = ("EUR", "USD", "GBP", "CHF")
CURRENCY_SCALE: dict[str, int] = {code: 2 for code in SUPPORTED_CURRENCIES}
CURRENCY_SYMBOLS: dict[str, str] = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF"}
BASE_CURRENCY = "EUR"

_MONEY_PATTERN = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")


def normalise_currency(value: str) -> str:
    code = (value or "").strip().upper()
    if code not in CURRENCY_SCALE:
        raise ValueError(f"Unsupported currency: {value!r}")
    return code


def currency_scale(currency: str) -> int:
    return CURRENCY_SCALE[normalise_currency(currency)]


def parse_decimal(
    raw: object,
    *,
    locale: str | None = None,
    decimal_sep: str | None = None,
    thousands_sep: str | None = None,
) -> Decimal:
    """Parse a signed decimal number in English, German or explicit format.

    Handles currency symbols/codes, leading/trailing signs, accounting
    parentheses, Unicode minus and NBSP/apostrophe grouping.  Ambiguous or
    structurally inconsistent input raises ``ValueError`` instead of silently
    misreading digits.
    """
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, bool):
        raise ValueError("Boolean is not a number")
    if isinstance(raw, int):
        return Decimal(raw)
    if isinstance(raw, float):
        return Decimal(str(raw))
    text = unicodedata.normalize("NFKC", str(raw)).strip()
    if not text:
        raise ValueError("Empty amount")

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()
    text = text.replace("−", "-").replace("–", "-").replace("—", "-")
    if text.endswith("-"):
        negative = not negative
        text = text[:-1].strip()
    if text.startswith("-"):
        negative = not negative
        text = text[1:].strip()
    if text.startswith("+"):
        text = text[1:].strip()
    if "-" in text or "+" in text:
        raise ValueError(f"Multiple signs in amount: {raw!r}")

    # Remove separators used for digits grouping before symbol stripping.
    text = text.replace("\u00a0", "").replace("\u202f", "").replace(" ", "")
    # Apostrophes are thousands separators in Swiss formatting.
    text = text.replace("'", "")
    # Keep only digits, dot and comma; letters are currency codes.
    text = re.sub(r"[^0-9.,]", "", text)
    if not text:
        raise ValueError("No digits found in amount")

    if locale:
        locale = locale.lower()
        if locale.startswith("de"):
            decimal_sep = decimal_sep or ","
            thousands_sep = thousands_sep or "."
        elif locale.startswith("en"):
            decimal_sep = decimal_sep or "."
            thousands_sep = thousands_sep or ","
        else:
            raise ValueError(f"Unsupported locale: {locale}")

    if decimal_sep is None and thousands_sep is None:
        has_dot = "." in text
        has_comma = "," in text
        if has_dot and has_comma:
            if text.rfind(",") > text.rfind("."):
                decimal_sep, thousands_sep = ",", "."
            else:
                decimal_sep, thousands_sep = ".", ","
        elif has_comma:
            groups = text.split(",")
            if len(groups) > 2 and all(len(g) == 3 for g in groups[1:]):
                thousands_sep, decimal_sep = ",", None
            elif len(groups) == 2 and len(groups[1]) == 3:
                # "1,234" is far more likely English grouping than 3 decimals.
                thousands_sep, decimal_sep = ",", None
            else:
                decimal_sep, thousands_sep = ",", None
        elif has_dot:
            groups = text.split(".")
            if len(groups) > 2 and all(len(g) == 3 for g in groups[1:]):
                thousands_sep, decimal_sep = ".", None
            else:
                decimal_sep, thousands_sep = ".", None
    elif decimal_sep is not None and thousands_sep is None:
        thousands_sep = "." if decimal_sep == "," else ","
    elif thousands_sep is not None and decimal_sep is None:
        decimal_sep = "." if thousands_sep == "," else ","

    if decimal_sep is not None and thousands_sep is not None and decimal_sep == thousands_sep:
        raise ValueError("Decimal and thousands separators must differ")

    if decimal_sep and thousands_sep:
        last_decimal = text.rfind(decimal_sep)
        last_thousand = text.rfind(thousands_sep)
        if text.count(decimal_sep) > 1:
            raise ValueError("Multiple decimal separators")
        if last_decimal != -1 and last_thousand > last_decimal:
            raise ValueError("Separator order does not match the requested locale")
    # Validate grouping before stripping thousands separators.
    if thousands_sep and thousands_sep in text:
        integer_part = text
        if decimal_sep and decimal_sep in text:
            integer_part, _, _fraction = text.partition(decimal_sep)
        groups = integer_part.split(thousands_sep)
        if len(groups) > 1 and not (
            groups[0].isdigit()
            and 1 <= len(groups[0]) <= 3
            and all(g.isdigit() and len(g) == 3 for g in groups[1:])
        ):
            raise ValueError(f"Malformed thousands grouping: {raw!r}")
    if thousands_sep:
        text = text.replace(thousands_sep, "")
    if decimal_sep:
        text = text.replace(decimal_sep, ".")
    if not _MONEY_PATTERN.match(text):
        raise ValueError(f"Malformed decimal amount: {raw!r}")
    try:
        with localcontext() as ctx:
            ctx.prec = 38
            value = Decimal(text)
    except InvalidOperation as exc:  # pragma: no cover - regex guards this
        raise ValueError(f"Malformed decimal amount: {raw!r}") from exc
    return -value if negative else value


def parse_amount(
    raw: object,
    *,
    currency: str | None = None,
    locale: str | None = None,
    decimal_sep: str | None = None,
    thousands_sep: str | None = None,
) -> Decimal:
    """Parse an amount and optionally quantise it to the currency's scale."""
    value = parse_decimal(raw, locale=locale, decimal_sep=decimal_sep, thousands_sep=thousands_sep)
    if currency:
        places = currency_scale(currency)
        value = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return value


def to_minor(amount: Decimal | str | int, currency: str) -> int:
    """Convert a Decimal-compatible amount to signed integer minor units."""
    code = normalise_currency(currency)
    places = CURRENCY_SCALE[code]
    if isinstance(amount, Decimal):
        value = amount
    elif isinstance(amount, int):
        value = Decimal(amount)
    else:
        value = parse_decimal(amount)
    quantum = Decimal(1).scaleb(-places)
    quantised = value.quantize(quantum, rounding=ROUND_HALF_UP)
    minor = int((quantised * (10**places)).to_integral_value(rounding=ROUND_HALF_UP))
    return minor


def from_minor(amount_minor: int, currency: str) -> Decimal:
    code = normalise_currency(currency)
    places = CURRENCY_SCALE[code]
    return (Decimal(int(amount_minor)) / (10**places)).quantize(
        Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP
    )


def round_minor(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def round_half_up(value: Decimal, places: int = 2) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _group_digits(digits: str, sep: str) -> str:
    if not sep or len(digits) <= 3:
        return digits
    lead = len(digits) % 3 or 3
    groups = [digits[:lead]] + [digits[i : i + 3] for i in range(lead, len(digits), 3)]
    return sep.join(groups)


def format_decimal(value: Decimal, places: int = 2, *, locale: str = "en") -> str:
    value = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    sign = "-" if value < 0 else ""
    absolute = abs(value)
    text = f"{absolute:.{places}f}"
    integer, _, fraction = text.partition(".")
    if locale.startswith("de"):
        integer = _group_digits(integer, ".")
        return f"{sign}{integer},{fraction}"
    integer = _group_digits(integer, ",")
    return f"{sign}{integer}.{fraction}"


def format_minor(
    amount_minor: int,
    currency: str,
    *,
    locale: str = "en",
    include_code: bool = True,
    symbol: bool = False,
) -> str:
    code = normalise_currency(currency)
    places = CURRENCY_SCALE[code]
    text = format_decimal(from_minor(amount_minor, code), places, locale=locale)
    if symbol:
        glyph = CURRENCY_SYMBOLS[code]
        if locale.startswith("de"):
            return f"{text} {glyph}" if code == "CHF" else f"{text} {glyph}"
        return f"{glyph}{text}" if code != "CHF" else f"{glyph} {text}"
    if include_code:
        return f"{text} {code}"
    return text


def apply_rate_minor(
    amount_minor: int,
    from_currency: str,
    to_currency: str,
    rate: Decimal,
) -> int:
    """Convert minor units using ``rate`` = units of ``to_currency`` per unit
    of ``from_currency``.  Returns integer minor units in ``to_currency``.
    """
    source = normalise_currency(from_currency)
    target = normalise_currency(to_currency)
    if source == target:
        return int(amount_minor)
    if rate is None or rate <= 0:
        raise ValueError("FX rate must be positive")
    with localcontext() as ctx:
        ctx.prec = 38
        source_places = CURRENCY_SCALE[source]
        target_places = CURRENCY_SCALE[target]
        major = Decimal(int(amount_minor)) / (10**source_places)
        converted = major * rate
        return int((converted * (10**target_places)).to_integral_value(rounding=ROUND_HALF_UP))


def minor_sum(values: list[int]) -> int:
    return int(sum(int(v) for v in values))
