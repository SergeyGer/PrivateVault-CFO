"""Pure parser tests for the exact FR-01/FR-02 template grammars."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from pvcfo.core.money import parse_decimal
from pvcfo.ingestion import parsers
from tests.fixtures.ingestion import helpers


def _statement(text: str, template: str ="nordbank_giro"):
    pages = [parsers.SourcePage(1, text, "text", 1.0, 0)]
    return parsers.parse_statement(pages, template, full_text=text)


def test_detect_statement_templates():
    assert (
        parsers.detect_statement_template("NORD BANK AG\nKontoauszug Girokonto\n")
        == "nordbank_giro"
    )
    assert (
        parsers.detect_statement_template("NORD  BANK  AG\nKontoauszug\n")
        == "nordbank_giro"
    )
    assert (
        parsers.detect_statement_template("ATLAS BANK PLC\nCURRENT ACCOUNT STATEMENT\n")
        == "atlas_current"
    )
    assert (
        parsers.detect_statement_template("ATLAS BANK PLC\nCREDIT CARD STATEMENT\n")
        == "atlas_credit"
    )
    assert parsers.detect_statement_template("Some other bank statement") is None


def test_nordbank_header_rows_and_evidence():
    lines = helpers.statement_lines(
        "nordbank_giro",
        opening="12.345,67 EUR",
        closing="12.099,87 EUR",
        rows=[
            ("05.01.2026", "05.01.2026", "Rheinmarkt", "Lastschrift", "Ref: NB-2026-000101", "-245,80"),
            ("06.01.2026", "06.01.2026", "Nordwerk GmbH", "Salary", "Ref: NB-2026-000102", "3.450,00"),
        ],
    )
    text = "\n".join(lines)
    draft = _statement(text, "nordbank_giro")
    assert draft.supported and draft.template == "nordbank_giro"
    assert draft.currency == "EUR" and draft.balance_sign == 1
    assert draft.locale == "de"
    assert draft.holder == "Max Mustermann"
    assert draft.iban == "DE89500105171234567890"
    assert draft.bic == "NORDDEFFXXX"
    assert draft.period_start == date(2026, 1, 1)
    assert draft.period_end == date(2026, 1, 31)
    assert draft.opening_minor == 1234567
    assert draft.closing_minor == 1209987
    assert draft.has_opening and draft.has_closing and draft.has_period
    assert draft.confidence == 1.0
    assert [row.amount_minor for row in draft.rows] == [-24580, 345000]
    first = draft.rows[0]
    assert first.booking_date == date(2026, 1, 5)
    assert first.value_date == date(2026, 1, 5)
    assert first.counterparty == "Rheinmarkt"
    assert first.description == "Lastschrift"
    assert first.reference == "NB-2026-000101"
    assert first.external_tx_id == "NB-2026-000101"
    assert first.status == "candidate"
    span = first.evidence
    assert span["snippet"] == text[span["text_span_start"] : span["text_span_end"]]
    assert span["page"] == 1 and span["confidence"] == 1.0


def test_nordbank_ocr_spacing_and_missing_umlaut_headers():
    text = "\n".join(
        [
            "NORD  BANK  AG",
            "Kontoauszug Girokonto",
            "Kontoinhaber: Max Mustermann",
            "IBAN: DE17 9991 0007 0071 0007 01",
            "BIC: NORDDEFFXXX",
            "Zeitraum: 01.03.2025 - 31.03.2025",
            "Wahrung: EUR",
            "Eroffnungssaldo: 100,00 EUR",
            "Schlusssaldo: 75,50 EUR",
            "05. 01. 2025 | 05.01.2025 | Rheinmarkt | Lastschrift | Ref: X-1 | -24,50",
        ]
    )
    draft = _statement(text)
    assert draft.currency == "EUR"
    assert draft.opening_minor == 10000
    assert draft.closing_minor == 7550
    assert draft.period_start == date(2025, 3, 1)
    assert draft.rows[0].booking_date == date(2025, 1, 5)
    assert draft.rows[0].amount_minor == -2450


def test_atlas_current_english_dates_and_amounts():
    lines = helpers.statement_lines(
        "atlas_current",
        opening="4,250.00 GBP",
        closing="7,654.32 GBP",
        rows=[
            ("12 Jan 2026", "12 Jan 2026", "Nordwerk GmbH", "Salary", "Ref: ATL-2026-000101", "3,450.00"),
            ("13 Jan 2026", "13 Jan 2026", "Rheinmarkt", "Groceries", "Ref: ATL-2026-000102", "-45.68"),
        ],
    )
    text = "\n".join(lines)
    draft = _statement(text, "atlas_current")
    assert draft.template == "atlas_current"
    assert draft.locale == "en"
    assert draft.currency == "GBP"
    assert draft.balance_sign == 1
    assert draft.account_kind == "asset" and draft.account_subtype == "checking"
    assert draft.iban == "GB29ATLS60161331926819"
    assert draft.account_number == "31926819"
    assert draft.period_start == date(2026, 1, 1)
    assert draft.period_end == date(2026, 1, 31)
    assert draft.opening_minor == 425000
    assert draft.closing_minor == 765432
    assert [row.amount_minor for row in draft.rows] == [345000, -4568]
    assert draft.rows[0].booking_date == date(2026, 1, 12)
    assert draft.rows[0].reference == "ATL-2026-000101"


def test_atlas_credit_sign_convention():
    lines = helpers.statement_lines(
        "atlas_credit",
        opening="1,250.00 GBP",
        closing="1,480.00 GBP",
        rows=[
            ("05 Jan 2026", "05 Jan 2026", "Rheinmarkt", "Groceries", "Ref: ATL-CC-2026-000101", "78.40"),
            ("10 Jan 2026", "10 Jan 2026", "Modehaus Lumen", "Shopping", "Ref: ATL-CC-2026-000102", "151.60"),
        ],
    )
    line = lines[lines.index("Previous balance: 1,250.00 GBP")] if "Previous balance: 1,250.00 GBP" in lines else None
    assert line is not None  # helper uses the printed previous-balance label for credit cards
    text = "\n".join(lines)
    draft = _statement(text, "atlas_credit")
    assert draft.account_kind == "liability"
    assert draft.account_subtype == "credit_card"
    assert draft.balance_sign == -1
    assert draft.opening_minor == 125000
    assert draft.closing_minor == 148000
    # Rows are statement-signed (charges positive); the ledger multiplies by -1.
    assert [row.amount_minor for row in draft.rows] == [7840, 15160]
    assert draft.rows[0].status == "candidate"


def test_corrupt_row_becomes_needs_review_with_evidence():
    text = "\n".join(
        [
            "NORD BANK AG",
            "Kontoauszug Girokonto",
            "IBAN: DE17 9991 0007 0071 0007 01",
            "Zeitraum: 01.01.2026 - 31.01.2026",
            "Währung: EUR",
            "Eröffnungssaldo: 100,00 EUR",
            "Schlusssaldo: 90,00 EUR",
            "05.01.2026 | 05.01.2026 | Broken amount | Lastschrift | Ref: X-1 | not-a-number",
            "99.99.2026 | 99.99.2026 | Broken date | Lastschrift | Ref: X-2 | -10,00",
            "bad pipe row",
            "07.01.2026 | 07.01.2026 | too | many | fields | here | -1,00",
        ]
    )
    draft = _statement(text)
    assert len(draft.rows) == 3
    assert all(row.status == "needs_review" for row in draft.rows)
    # Fields that could be parsed are retained; the malformed ones are null.
    assert draft.rows[0].amount_minor is None
    assert draft.rows[0].booking_date == date(2026, 1, 5)
    assert draft.rows[0].counterparty == "Broken amount"
    assert draft.rows[0].evidence["snippet"].startswith("05.01.2026")
    assert all(row.evidence["text_span_start"] is not None for row in draft.rows)


def test_unsupported_statement_draft_has_no_rows():
    draft = parsers.unsupported_statement(None, confidence=0.7, method="ocr")
    assert draft.supported is False
    assert draft.rows == []
    assert draft.template == "unsupported"


@pytest.mark.parametrize(
    "raw,locale,expected",
    [
        ("-245,80", "de", Decimal("-245.80")),
        ("3.450,00", "de", Decimal("3450.00")),
        ("-245.80", "en", Decimal("-245.80")),
        ("1,234.56", "en", Decimal("1234.56")),
        ("24,50 EUR", "de", Decimal("24.50")),
    ],
)
def test_locale_amount_parsing(raw, locale, expected):
    assert parse_decimal(raw, locale=locale) == expected


def test_german_receipt_parse():
    text = "\n".join(helpers.receipt_lines())
    pages = [parsers.SourcePage(1, text, "ocr", 0.91, 0)]
    receipt = parsers.parse_receipt(pages)
    assert receipt.merchant == "RHEINMARKT"
    assert receipt.date == date(2026, 1, 5)
    assert receipt.total_minor == 2450
    assert receipt.currency == "EUR"
    assert receipt.reference == "R-2026-000101"
    assert receipt.locale == "de"
    assert receipt.confidence == 0.91
    assert receipt.parse_errors == []
    assert receipt.evidence["method"] == "ocr"
    assert receipt.evidence["snippet"].startswith("SUMME")


def test_english_receipt_parse():
    text = "\n".join(
        helpers.receipt_lines(
            german=False,
            date="05 Jan 2026 14:32",
            total="24.50 EUR",
            reference="R-2026-0009",
        )
    )
    pages = [parsers.SourcePage(1, text, "text", 1.0, 0)]
    receipt = parsers.parse_receipt(pages)
    assert receipt.merchant == "RHEINMARKT"
    assert receipt.date == date(2026, 1, 5)
    assert receipt.total_minor == 2450
    assert receipt.currency == "EUR"
    assert receipt.reference == "R-2026-0009"
    assert receipt.locale == "en"
    assert receipt.parse_errors == []


def test_receipt_missing_fields_reports_errors():
    text = "RHEINMARKT\nDatum: 05.01.2026 14:32\nSUMME: n/a\n"
    receipt = parsers.parse_receipt([parsers.SourcePage(1, text, "ocr", 0.4, 0)])
    assert receipt.total_minor is None
    assert receipt.currency is None
    assert "total" in receipt.parse_errors
    assert "currency" in receipt.parse_errors


def test_csv_mapping_with_missing_balances_and_account_ref():
    text = (
        "booking_date;value_date;counterparty;description;reference;amount;currency;"
        "opening_balance;closing_balance;account_ref\n"
        "05.01.2026;05.01.2026;Rheinmarkt;Purchase;R-1;-24,50;EUR;;;DE17 9991 0007 0071 0007 01\n"
    )
    mapping = helpers.mapping_de()
    mapping["columns"]["account_ref"] = "account_ref"
    draft = parsers.parse_csv(text, mapping)
    assert draft.template == "generic_csv"
    assert draft.supported
    assert draft.currency == "EUR"
    assert draft.has_opening is False and draft.has_closing is False
    assert draft.has_period
    assert draft.account_ref == "DE17 9991 0007 0071 0007 01"
    assert draft.rows[0].amount_minor == -2450
    assert draft.rows[0].status == "candidate"
    assert draft.rows[0].evidence["snippet"].startswith("05.01.2026")
    assert draft.header_errors == []


def test_csv_mapping_absent_required_header_is_recorded():
    text = "wrong;columns\n1;2\n"
    mapping = helpers.mapping_de()
    draft = parsers.parse_csv(text, mapping)
    assert "booking_date" in draft.header_errors
    assert "amount" in draft.header_errors


def test_csv_invalid_currency_row_needs_review():
    text = (
        "booking_date;value_date;counterparty;description;reference;amount;currency;"
        "opening_balance;closing_balance\n"
        "05.01.2026;05.01.2026;Rheinmarkt;Purchase;R-1;-24,50;XXX;100,00;75,50\n"
    )
    draft = parsers.parse_csv(text, helpers.mapping_de())
    assert draft.rows[0].status == "needs_review"
    assert draft.rows[0].amount_minor == -2450
    assert draft.currency is None


def test_csv_value_date_optional_defaults_to_booking_date():
    mapping = helpers.mapping_de()
    mapping["columns"].pop("value_date")
    text = (
        "booking_date;counterparty;description;reference;amount;currency;opening_balance;closing_balance\n"
        "05.01.2026;Rheinmarkt;Purchase;R-1;-24,50;EUR;100,00;75,50\n"
    )
    draft = parsers.parse_csv(text, mapping)
    assert draft.rows[0].value_date == date(2026, 1, 5)
    assert draft.rows[0].status == "candidate"


def test_parse_period_variants():
    assert parsers.parse_period("01.01.2026 - 31.01.2026", "de") == (
        date(2026, 1, 1),
        date(2026, 1, 31),
    )
    assert parsers.parse_period("01 Jan 2026 - 31 Jan 2026", "en") == (
        date(2026, 1, 1),
        date(2026, 1, 31),
    )
