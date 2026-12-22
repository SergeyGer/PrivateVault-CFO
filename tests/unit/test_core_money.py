from decimal import Decimal

import pytest

from pvcfo.core.money import (
    apply_rate_minor,
    format_minor,
    from_minor,
    parse_amount,
    parse_decimal,
    to_minor,
)


@pytest.mark.parametrize(
    "raw,locale,expected",
    [
        ("1,234.56", None, "1234.56"),
        ("1.234,56", "de", "1234.56"),
        ("1.234,56", None, "1234.56"),
        ("-245,80", "de", "-245.80"),
        ("-\u20091.234,56", "de", "-1234.56"),
        ("(1,234.56)", None, "-1234.56"),
        ("1.234,56-", "de", "-1234.56"),
        ("€ 24,50", "de", "24.50"),
        ("24.50 EUR", None, "24.50"),
        ("1'234.56", None, "1234.56"),
        ("+42", None, "42"),
        ("4.500,00", "de", "4500.00"),
        ("0,125", "de", "0.125"),
    ],
)
def test_parse_decimal_locales(raw, locale, expected):
    assert parse_decimal(raw, locale=locale) == Decimal(expected)


@pytest.mark.parametrize("raw", ["", "abc", "1.2.3", "12,34,56.7", "1,23.4,5", "--5", "1-2", "1.2,3.4"])
def test_parse_decimal_rejects_malformed(raw):
    with pytest.raises(ValueError):
        parse_decimal(raw)


def test_parse_amount_and_minor_units():
    assert to_minor(parse_amount("1.234,56", currency="EUR", locale="de"), "EUR") == 123456
    assert to_minor("-0.005", "EUR") == -1
    assert to_minor("0.005", "EUR") == 1
    assert from_minor(123456, "EUR") == Decimal("1234.56")
    assert from_minor(-24580, "EUR") == Decimal("-245.80")


def test_format_minor_locales():
    assert format_minor(123456, "EUR") == "1,234.56 EUR"
    assert format_minor(123456, "EUR", locale="de") == "1.234,56 EUR"
    assert format_minor(-24580, "USD", include_code=False) == "-245.80"
    assert format_minor(123456, "CHF", symbol=True) == "CHF 1,234.56"


def test_fx_conversion_rounding():
    # 100.00 USD at 0.92 EUR/USD = 92.00 EUR
    assert apply_rate_minor(10000, "USD", "EUR", Decimal("0.92")) == 9200
    # inverse direction: 92.00 EUR at 1/0.92
    assert apply_rate_minor(9200, "EUR", "USD", Decimal("1") / Decimal("0.92")) == 10000
    assert apply_rate_minor(1234, "EUR", "EUR", Decimal("1")) == 1234
    with pytest.raises(ValueError):
        apply_rate_minor(100, "EUR", "USD", Decimal("0"))
