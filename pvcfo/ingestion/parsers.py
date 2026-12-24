"""Pure parsers for bank statements, receipts and generic CSV files.

Nothing in this module touches the database, the filesystem or the network:
callers pass the extracted page text (from :mod:`pvcfo.masking.extract`) and
receive immutable draft objects.  Keeping parsing pure makes the template
grammars directly unit-testable and prevents raw document content from leaking
into logs or audit events.

Formats follow ``docs/engineering-contracts.md`` section 4.2 exactly.  Row
evidence spans are absolute character offsets into the extracted document
text; snippets are kept verbatim in memory but are only persisted (in the
local database) by the pipeline, never logged.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from pvcfo.core.money import CURRENCY_SYMBOLS, SUPPORTED_CURRENCIES, parse_amount, parse_decimal, to_minor

# ---------------------------------------------------------------------------
# Template metadata
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TemplateSpec:
    key: str
    bank: str  # bank brand used in auto-created account names
    institution: str  # institution as printed in the document
    locale: str
    currency: str  # default when a currency header is absent
    account_kind: str  # asset | liability
    account_subtype: str  # checking | credit_card
    balance_sign: int
    subtype_label: str
    external_tx_prefix: str | None = None


TEMPLATES: dict[str, TemplateSpec] = {
    "nordbank_giro": TemplateSpec(
        key="nordbank_giro",
        bank="Nordbank",
        institution="NORD BANK AG",
        locale="de",
        currency="EUR",
        account_kind="asset",
        account_subtype="checking",
        balance_sign=1,
        subtype_label="Giro",
    ),
    "atlas_current": TemplateSpec(
        key="atlas_current",
        bank="Atlas",
        institution="ATLAS BANK PLC",
        locale="en",
        currency="GBP",
        account_kind="asset",
        account_subtype="checking",
        balance_sign=1,
        subtype_label="Current",
    ),
    "atlas_credit": TemplateSpec(
        key="atlas_credit",
        bank="Atlas",
        institution="ATLAS BANK PLC",
        locale="en",
        currency="GBP",
        account_kind="liability",
        account_subtype="credit_card",
        balance_sign=-1,
        subtype_label="Credit Card",
    ),
}

CSV_TEMPLATE = "generic_csv"
RECEIPT_TEMPLATE = "receipt"

_ACCOUNT_NAME_PATTERN = "{bank} {subtype} ••••{last4}"

# ---------------------------------------------------------------------------
# Draft dataclasses
# ---------------------------------------------------------------------------


@dataclass
class SourcePage:
    """One extracted page (or the single logical page of a CSV file)."""

    number: int
    text: str
    method: str = "text"  # text | ocr | csv
    confidence: float = 1.0
    start: int = 0  # absolute offset of ``text`` in the whole document text


@dataclass
class ParsedRow:
    row_index: int
    booking_date: date | None
    value_date: date | None
    amount_minor: int | None  # statement-signed minor units
    currency: str | None
    counterparty: str | None
    reference: str | None
    description: str | None
    external_tx_id: str | None
    confidence: float
    status: str  # candidate | needs_review
    evidence: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)


@dataclass
class StatementDraft:
    template: str
    supported: bool = True
    account_kind: str = "asset"
    account_subtype: str = "checking"
    locale: str = "en"
    balance_sign: int = 1
    currency: str | None = None
    holder: str | None = None
    iban: str | None = None
    bic: str | None = None
    account_number: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    opening_minor: int | None = None  # statement-signed, as printed
    closing_minor: int | None = None  # statement-signed, as printed
    has_opening: bool = False
    has_closing: bool = False
    has_period: bool = False
    has_currency: bool = False
    rows: list[ParsedRow] = field(default_factory=list)
    confidence: float = 1.0
    header_errors: list[str] = field(default_factory=list)
    account_ref: str | None = None  # raw IBAN / account reference (never stored raw)
    opening_evidence: dict | None = None
    closing_evidence: dict | None = None
    warnings: list[str] = field(default_factory=list)
    method: str = "text"


@dataclass
class ReceiptDraft:
    template: str = RECEIPT_TEMPLATE
    merchant: str | None = None
    date: date | None = None
    total_minor: int | None = None
    currency: str | None = None
    reference: str | None = None
    locale: str = "en"
    confidence: float = 1.0
    method: str = "text"
    evidence: dict = field(default_factory=dict)
    parse_errors: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Line:
    text: str
    start: int
    end: int
    page: int
    confidence: float
    method: str


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_DE_DATE = "%d.%m.%Y"
_EN_DATE_FMTS = ("%d %b %Y", "%d %B %Y")


def parse_de_date(value: str) -> date | None:
    """Parse ``DD.MM.YYYY`` (tolerating surrounding whitespace and OCR spaces)."""
    text = " ".join(value.strip().split())
    for candidate in (text, text.replace(" ", "")):
        try:
            return datetime.strptime(candidate, _DE_DATE).date()
        except ValueError:
            continue
    return None


def parse_en_date(value: str) -> date | None:
    """Parse ``DD Mon YYYY`` / ``DD Month YYYY`` (tolerant of OCR spacing)."""
    text = " ".join(value.strip().replace(".", " ").split())
    for fmt in _EN_DATE_FMTS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_date_for_locale(value: str, locale: str) -> date | None:
    if locale == "de":
        return parse_de_date(value)
    return parse_en_date(value)


def parse_any_date(value: str) -> date | None:
    return parse_de_date(value) or parse_en_date(value)


def parse_period(value: str, locale: str) -> tuple[date | None, date | None]:
    """Parse ``<date> - <date>`` statement periods (both locales)."""
    text = value.strip()
    parts = re.split(r"\s+[-–—]\s+", text, maxsplit=1)
    if len(parts) != 2:
        # Fall back to extracting the first two date-shaped tokens.
        tokens = re.findall(
            r"\d{1,2}\.\d{1,2}\.\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\.?\s+\d{4}", text
        )
        if len(tokens) < 2:
            return None, None
        parts = [tokens[0], tokens[1]]
    return parse_date_for_locale(parts[0], locale), parse_date_for_locale(parts[1], locale)


def normalise_currency_token(value: str | None) -> str | None:
    if not value:
        return None
    code = value.strip().upper()
    return code if code in SUPPORTED_CURRENCIES else None


def detect_currency_in_text(value: str) -> str | None:
    """Find an ISO currency code or a common symbol in a short amount string."""
    match = re.search(r"\b(" + "|".join(SUPPORTED_CURRENCIES) + r")\b", value.upper())
    if match:
        return match.group(1)
    for code, symbol in CURRENCY_SYMBOLS.items():
        if symbol in value:
            return code
    return None


def _minor_from_decimal(value: Decimal, currency: str | None) -> int | None:
    # All supported currencies use two decimal places; when the currency is
    # not known yet the caller records a MISSING_CURRENCY review reason and the
    # value is re-checked once the account (or mapping) supplies it.
    try:
        return to_minor(value, currency or "EUR")
    except (ValueError, InvalidOperation):
        return None


def parse_amount_minor(
    raw: str | None, *, locale: str, currency: str | None, signed: bool = True
) -> int | None:
    """Parse a locale-formatted amount to signed minor units."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        if currency:
            value = parse_amount(text, currency=currency, locale=locale)
        else:
            value = parse_decimal(text, locale=locale)
    except (ValueError, InvalidOperation):
        return None
    if not signed:
        value = abs(value)
    return _minor_from_decimal(value, currency)


def _line_list(pages: list[SourcePage]) -> list[_Line]:
    lines: list[_Line] = []
    for page in pages:
        offset = 0
        for chunk in page.text.splitlines(keepends=True):
            raw_line = chunk.rstrip("\r\n")
            left = len(raw_line) - len(raw_line.lstrip())
            content = raw_line.strip()
            if content:
                lines.append(
                    _Line(
                        text=content,
                        start=page.start + offset + left,
                        end=page.start + offset + left + len(content),
                        page=page.number,
                        confidence=float(page.confidence),
                        method=page.method,
                    )
                )
            offset += len(chunk)
    return lines


def _evidence_for(line: _Line) -> dict:
    return {
        "page": line.page,
        "text_span_start": line.start,
        "text_span_end": line.end,
        "snippet": line.text,
        "confidence": round(float(line.confidence), 4),
        "method": line.method,
    }


def _row_status(row: ParsedRow) -> str:
    if row.booking_date is None or row.amount_minor is None:
        return "needs_review"
    return "candidate"


# ---------------------------------------------------------------------------
# Statement templates
# ---------------------------------------------------------------------------

_HOLDER_RE = re.compile(r"^(?:Kontoinhaber|Account\s+holder)\s*:\s*(.+?)\s*$", re.I)
_IBAN_LINE_RE = re.compile(r"^IBAN\s*:\s*(.+?)\s*$", re.I)
_BIC_LINE_RE = re.compile(r"^BIC\s*:\s*([A-Za-z0-9]+)\s*$", re.I)
_ACCOUNT_NO_RE = re.compile(r"^(?:Account\s+number|Kontonummer)\s*:\s*(\S+)\s*$", re.I)
_PERIOD_RE = re.compile(r"^(?:Zeitraum|Statement\s+period)\s*:\s*(.+?)\s*$", re.I)
_CURRENCY_RE = re.compile(
    r"^(?:Währung|Waehrung|Wahrung|Currency)\s*:\s*([A-Za-z]{3})\s*$", re.I
)
_OPENING_RE = re.compile(
    r"^(?:Eröffnungssaldo|Eroeffnungssaldo|Eroffnungssaldo|Eröffnungssaldo|"
    r"Opening\s+balance|Previous\s+balance)\s*:\s*(.+?)\s*$",
    re.I,
)
_CLOSING_RE = re.compile(r"^(?:Schlusssaldo|Closing\s+balance)\s*:\s*(.+?)\s*$", re.I)


def detect_statement_template(text: str) -> str | None:
    """Detect the bank template from extracted text (tolerant of OCR spacing)."""
    if re.search(r"NORD\s*BANK\s*AG", text, re.I) and re.search(r"Kontoauszug", text, re.I):
        return "nordbank_giro"
    if re.search(r"ATLAS\s*BANK\s*PLC", text, re.I):
        if re.search(r"CREDIT\s*CARD\s*STATEMENT", text, re.I):
            return "atlas_credit"
        if re.search(r"CURRENT\s*ACCOUNT\s*STATEMENT", text, re.I):
            return "atlas_current"
    return None


def looks_like_receipt(text: str) -> bool:
    """Cheap receipt marker check used for kind inference on PDFs."""
    has_date = re.search(r"^\s*(?:Datum|Date)\s*:?\s*\S+", text, re.I | re.M) is not None
    has_total = re.search(r"^\s*(?:SUMME|TOTAL)\s*:?\s*\S+", text, re.I | re.M) is not None
    return bool(has_date and has_total)


def unsupported_statement(template: str | None, *, confidence: float, method: str) -> StatementDraft:
    return StatementDraft(
        template=template or "unsupported",
        supported=False,
        confidence=confidence,
        method=method,
    )


def _parse_row_line(
    line: _Line, *, row_index: int, spec: TemplateSpec, currency: str | None
) -> ParsedRow:
    evidence = _evidence_for(line)
    base = ParsedRow(
        row_index=row_index,
        booking_date=None,
        value_date=None,
        amount_minor=None,
        currency=currency,
        counterparty=None,
        reference=None,
        description=None,
        external_tx_id=None,
        confidence=round(float(line.confidence), 4),
        status="needs_review",
        evidence=evidence,
        raw={"template": spec.key, "page": line.page, "method": line.method},
    )
    parts = [part.strip() for part in re.split(r"\s*\|\s*", line.text)]
    # A trailing separator (common in OCR output) is treated as formatting.
    while len(parts) > 6 and parts and parts[-1] == "":
        parts.pop()
    if len(parts) != 6:
        return base
    booking = parse_date_for_locale(parts[0], spec.locale)
    value = parse_date_for_locale(parts[1], spec.locale)
    value_failed = bool(parts[1]) and value is None
    reference_raw = parts[4]
    reference = re.sub(r"^(?:Ref|Reference)\s*:\s*", "", reference_raw, flags=re.I).strip()
    if line.method == "ocr":
        # OCR commonly splits a long numeric reference with a spurious space
        # (e.g. "ATL-CC-2026-0001 84").  Joining digit-to-digit whitespace is
        # safe for references and avoids false CLOSING_BALANCE_MISMATCH from a
        # new fingerprint while leaving word separators intact.
        reference = re.sub(r"(?<=\d)\s+(?=\d)", "", reference)
    amount = parse_amount_minor(parts[5], locale=spec.locale, currency=currency)
    base.booking_date = booking
    base.value_date = value or (None if value_failed else booking)
    base.counterparty = parts[2] or None
    base.description = parts[3] or None
    base.reference = reference or None
    base.external_tx_id = reference or None
    base.amount_minor = amount
    # An empty value-date field falls back to the booking date; a malformed
    # provided value date (like a malformed booking date or amount) keeps the
    # row in review so the reviewer can correct it.
    if booking is None or amount is None or value_failed:
        base.status = "needs_review"
    else:
        base.status = "candidate"
    return base


def parse_statement(
    pages: list[SourcePage],
    template: str,
    *,
    full_text: str,
    confidence: float | None = None,
) -> StatementDraft:
    """Parse a supported bank statement template."""
    spec = TEMPLATES[template]
    if confidence is None:
        confidence = min((p.confidence for p in pages), default=0.0)
    draft = StatementDraft(
        template=spec.key,
        supported=True,
        account_kind=spec.account_kind,
        account_subtype=spec.account_subtype,
        locale=spec.locale,
        balance_sign=spec.balance_sign,
        currency=spec.currency,
        confidence=round(float(confidence), 4),
        method=pages[0].method if pages else "text",
    )
    lines = _line_list(pages)

    raw_headers: dict[str, tuple[str, _Line]] = {}
    currency_raw: str | None = None
    for line in lines:
        text = line.text
        for key, regex in (
            ("holder", _HOLDER_RE),
            ("iban", _IBAN_LINE_RE),
            ("bic", _BIC_LINE_RE),
            ("account_number", _ACCOUNT_NO_RE),
            ("period", _PERIOD_RE),
            ("currency", _CURRENCY_RE),
            ("opening", _OPENING_RE),
            ("closing", _CLOSING_RE),
        ):
            match = regex.match(text)
            if match:
                raw_headers.setdefault(key, (match.group(1).strip(), line))
                break

    if "holder" in raw_headers:
        draft.holder = raw_headers["holder"][0] or None
    if "iban" in raw_headers:
        draft.account_ref = raw_headers["iban"][0]
        draft.iban = re.sub(r"[^A-Za-z0-9]", "", raw_headers["iban"][0]).upper()
    if "bic" in raw_headers:
        draft.bic = raw_headers["bic"][0].upper()
    if "account_number" in raw_headers:
        draft.account_number = raw_headers["account_number"][0]
    if "currency" in raw_headers:
        currency_raw = raw_headers["currency"][0]
        parsed_currency = normalise_currency_token(currency_raw)
        if parsed_currency:
            draft.currency = parsed_currency
            draft.has_currency = True
        else:
            draft.header_errors.append("currency")
    else:
        # Template default; currency headers are present in the reference
        # formats, but OCR occasionally drops the line.  The default is
        # explicit per template and is documented in docs/ingestion.md.
        draft.has_currency = False
    if "period" in raw_headers:
        start, end = parse_period(raw_headers["period"][0], spec.locale)
        draft.period_start, draft.period_end = start, end
        draft.has_period = bool(start and end)
        if not draft.has_period:
            draft.header_errors.append("period")
    if "opening" in raw_headers:
        raw_value, line = raw_headers["opening"]
        opening_currency = detect_currency_in_text(raw_value) or draft.currency
        amount = parse_amount_minor(
            raw_value, locale=spec.locale, currency=opening_currency
        )
        if amount is not None:
            draft.opening_minor = amount
            draft.has_opening = True
            draft.opening_evidence = _evidence_for(line)
        else:
            draft.header_errors.append("opening_balance")
    if "closing" in raw_headers:
        raw_value, line = raw_headers["closing"]
        closing_currency = detect_currency_in_text(raw_value) or draft.currency
        amount = parse_amount_minor(
            raw_value, locale=spec.locale, currency=closing_currency
        )
        if amount is not None:
            draft.closing_minor = amount
            draft.has_closing = True
            draft.closing_evidence = _evidence_for(line)
        else:
            draft.header_errors.append("closing_balance")

    # Row detection: every line containing a pipe separator is a row attempt.
    row_index = 0
    for line in lines:
        if "|" not in line.text:
            continue
        draft.rows.append(
            _parse_row_line(line, row_index=row_index, spec=spec, currency=draft.currency)
        )
        row_index += 1

    return draft


# ---------------------------------------------------------------------------
# Receipts
# ---------------------------------------------------------------------------

_RECEIPT_DATE_RE = re.compile(r"^\s*(Datum|Date)\s*:?\s*(.+?)\s*$", re.I)
_RECEIPT_REF_RE = re.compile(r"^\s*(?:Beleg-Nr\.?|Receipt(?:\s+No\.?)?)\s*:?\s*(.+?)\s*$", re.I)
_RECEIPT_TOTAL_RE = re.compile(r"^\s*(SUMME|TOTAL)\s*:?\s*(.+?)\s*$", re.I)


def parse_receipt(
    pages: list[SourcePage],
    *,
    confidence: float | None = None,
) -> ReceiptDraft:
    """Parse a receipt PDF/image (German or English labels)."""
    if confidence is None:
        confidence = min((p.confidence for p in pages), default=0.0)
    draft = ReceiptDraft(
        confidence=round(float(confidence), 4),
        method=pages[0].method if pages else "text",
        locale="en",
    )
    lines = _line_list(pages)
    if not lines:
        draft.parse_errors.append("empty")
        return draft

    merchant_line = lines[0]
    if not (
        _RECEIPT_DATE_RE.match(merchant_line.text)
        or _RECEIPT_TOTAL_RE.match(merchant_line.text)
        or _RECEIPT_REF_RE.match(merchant_line.text)
    ):
        draft.merchant = merchant_line.text.strip()[:240] or None
    else:
        draft.parse_errors.append("merchant")

    date_line: _Line | None = None
    total_line: _Line | None = None
    german_labels = False
    english_labels = False
    for line in lines:
        date_match = _RECEIPT_DATE_RE.match(line.text)
        if date_match and date_line is None:
            label, raw_value = date_match.group(1), date_match.group(2)
            if label.lower().startswith("datum"):
                german_labels = True
                parsed = parse_de_date(raw_value) or parse_any_date(raw_value)
            else:
                english_labels = True
                parsed = parse_en_date(raw_value) or parse_any_date(raw_value)
            if parsed is not None:
                draft.date = parsed
                date_line = line
            else:
                # Try the raw date token extraction (labels often include time).
                token = re.search(r"\d{1,2}\.\d{1,2}\.\d{4}", raw_value)
                if token:
                    parsed = parse_de_date(token.group(0))
                else:
                    token = re.search(r"\d{1,2}\s+[A-Za-z]{3,9}\.?\s+\d{4}", raw_value)
                    if token:
                        parsed = parse_any_date(token.group(0))
                if parsed is not None:
                    draft.date = parsed
                    date_line = line
                else:
                    draft.parse_errors.append("date")
            continue
        ref_match = _RECEIPT_REF_RE.match(line.text)
        if ref_match and draft.reference is None:
            draft.reference = ref_match.group(1).strip()[:160] or None
            continue
        total_match = _RECEIPT_TOTAL_RE.match(line.text)
        if total_match and total_line is None:
            label, raw_value = total_match.group(1), total_match.group(2)
            if label.lower() == "summe":
                german_labels = True
            else:
                english_labels = True
            draft.currency = detect_currency_in_text(raw_value) or detect_currency_in_text(
                " ".join(item.text for item in lines)
            )
            total_line = line
            preferred = "de" if german_labels else "en" if english_labels else "en"
            order = [preferred, "en" if preferred == "de" else "de"]
            amount = None
            for locale in order:
                amount = parse_amount_minor(
                    raw_value, locale=locale, currency=draft.currency
                )
                if amount is not None:
                    draft.locale = locale
                    break
            if amount is not None:
                draft.total_minor = amount
            else:
                draft.parse_errors.append("total")
            continue

    if draft.merchant is None:
        draft.parse_errors.append("merchant")
    if draft.date is None:
        draft.parse_errors.append("date")
    if draft.total_minor is None:
        draft.parse_errors.append("total")
    if not draft.currency:
        draft.parse_errors.append("currency")
    if german_labels and not english_labels:
        draft.locale = "de"
    elif english_labels and not german_labels:
        draft.locale = "en"

    evidence_line = total_line or date_line or merchant_line
    draft.evidence = _evidence_for(evidence_line)
    return draft


# ---------------------------------------------------------------------------
# Generic CSV
# ---------------------------------------------------------------------------


def _csv_header_index(columns: dict, header: list[str]) -> tuple[dict[str, int], list[str]]:
    mapping: dict[str, int] = {}
    errors: list[str] = []
    normalised_header = [cell.strip().lower() for cell in header]
    for logical, target in columns.items():
        index: int | None = None
        if isinstance(target, bool):
            index = None
        elif isinstance(target, int):
            index = target
        elif isinstance(target, str):
            probe = target.strip()
            if probe in header:
                index = header.index(probe)
            elif probe.lower() in normalised_header:
                index = normalised_header.index(probe.lower())
            elif probe.isdigit():
                index = int(probe)
        if index is None or index < 0 or index >= len(header):
            errors.append(str(logical))
        else:
            mapping[logical] = index
    return mapping, errors


def _cell(cells: list[str], mapping: dict[str, int], logical: str) -> str | None:
    index = mapping.get(logical)
    if index is None or index >= len(cells):
        return None
    value = cells[index].strip()
    return value or None


def parse_csv(text: str, mapping: dict) -> StatementDraft:
    """Parse a generic CSV using the validated upload mapping."""
    locale = str(mapping.get("locale", "en")).lower()
    date_format = str(mapping.get("date_format", "%Y-%m-%d"))
    delimiter = str(mapping.get("delimiter", ","))
    columns = mapping.get("columns") or {}
    account_kind = str(mapping.get("account_kind", "asset")).lower()
    if account_kind not in {"asset", "liability"}:
        account_kind = "asset"
    currency_default = normalise_currency_token(mapping.get("currency"))
    draft = StatementDraft(
        template=CSV_TEMPLATE,
        supported=True,
        account_kind=account_kind,
        account_subtype=str(
            mapping.get("account_subtype")
            or ("credit_card" if account_kind == "liability" else "checking")
        ),
        locale=locale,
        balance_sign=-1 if account_kind == "liability" else 1,
        currency=currency_default,
        confidence=1.0,
        method="csv",
    )
    if currency_default:
        draft.has_currency = True
    text = text.lstrip("\ufeff")
    if not isinstance(columns, dict) or not columns:
        draft.header_errors.append("columns")
        return draft

    raw_lines: list[tuple[str, int]] = []
    offset = 0
    for chunk in text.splitlines(keepends=True):
        line = chunk.rstrip("\r\n")
        raw_lines.append((line, offset))
        offset += len(chunk)
    non_empty = [(line, start) for line, start in raw_lines if line.strip()]
    if not non_empty:
        draft.header_errors.append("header")
        return draft

    header_line, header_start = non_empty[0]
    try:
        header = next(csv.reader([header_line], delimiter=delimiter))
    except (csv.Error, TypeError):
        draft.header_errors.append("header")
        return draft
    header = [cell.lstrip("\ufeff").strip() for cell in header]
    index_map, header_errors = _csv_header_index(columns, header)
    required = [name for name in ("booking_date", "amount") if name in columns]
    for name in required:
        if name not in index_map and name not in header_errors:
            header_errors.append(name)
    for logical in header_errors:
        draft.header_errors.append(logical)

    row_currency: str | None = currency_default
    parsed_rows: list[ParsedRow] = []
    row_index = 0
    opening_cell: str | None = None
    closing_cell: str | None = None
    period_start_cell: str | None = None
    period_end_cell: str | None = None
    account_ref_cell: str | None = None

    def _first(existing: str | None, value: str | None) -> str | None:
        return existing if existing is not None else value

    for line, line_start in non_empty[1:]:
        if not line.strip():
            continue
        try:
            cells = next(csv.reader([line], delimiter=delimiter))
        except (csv.Error, TypeError):
            cells = []
        left = len(line) - len(line.lstrip())
        snippet = line.strip()
        evidence = {
            "page": 1,
            "text_span_start": line_start + left,
            "text_span_end": line_start + left + len(snippet),
            "snippet": snippet,
            "confidence": 1.0,
            "method": "csv",
        }
        booking_raw = _cell(cells, index_map, "booking_date")
        value_raw = _cell(cells, index_map, "value_date")
        amount_raw = _cell(cells, index_map, "amount")
        row_currency_cell = _cell(cells, index_map, "currency")
        if row_currency_cell and normalise_currency_token(row_currency_cell) is None:
            # Invalid currency cell: keep the row in review.
            currency_value = None
        else:
            currency_value = normalise_currency_token(row_currency_cell) if row_currency_cell else None
        if currency_value and row_currency is None:
            row_currency = currency_value
        effective_currency = currency_value or row_currency

        def parse_csv_date(raw: str | None) -> date | None:
            if not raw:
                return None
            try:
                return datetime.strptime(raw.strip(), date_format).date()
            except ValueError:
                return parse_any_date(raw)

        booking = parse_csv_date(booking_raw)
        value = parse_csv_date(value_raw)
        if value_raw is not None and value is None:
            value_parse_failed = True
        else:
            value_parse_failed = False
        if value is None and not value_parse_failed:
            value = booking
        amount = parse_amount_minor(amount_raw, locale=locale, currency=effective_currency)
        row = ParsedRow(
            row_index=row_index,
            booking_date=booking,
            value_date=value,
            amount_minor=amount,
            currency=effective_currency,
            counterparty=_cell(cells, index_map, "counterparty"),
            reference=_cell(cells, index_map, "reference"),
            description=_cell(cells, index_map, "description"),
            external_tx_id=_cell(cells, index_map, "external_tx_id")
            or _cell(cells, index_map, "reference"),
            confidence=1.0,
            status="needs_review",
            evidence=evidence,
            raw={"template": CSV_TEMPLATE, "row_number": row_index + 1},
        )
        if booking is not None and amount is not None and not value_parse_failed:
            if row_currency_cell and currency_value is None:
                row.status = "needs_review"
            else:
                row.status = "candidate"
        parsed_rows.append(row)
        row_index += 1

        opening_cell = _first(opening_cell, _cell(cells, index_map, "opening_balance"))
        closing_cell = _first(closing_cell, _cell(cells, index_map, "closing_balance"))
        period_start_cell = _first(period_start_cell, _cell(cells, index_map, "period_start"))
        period_end_cell = _first(period_end_cell, _cell(cells, index_map, "period_end"))
        if account_ref_cell is None:
            for ref_key in (
                "account_ref",
                "iban",
                "account_identifier",
                "account_number",
                "account",
            ):
                if _cell(cells, index_map, ref_key):
                    account_ref_cell = _cell(cells, index_map, ref_key)
                    break

    draft.rows = parsed_rows
    draft.account_ref = account_ref_cell

    # Determine the statement currency before parsing balances.
    if draft.currency is None:
        currencies = {row.currency for row in parsed_rows if row.currency}
        if len(currencies) == 1:
            draft.currency = next(iter(currencies))
        elif len(currencies) > 1:
            draft.warnings.append("mixed_currencies")
    if draft.currency:
        draft.has_currency = True

    def _parse_balance(raw: str | None, field_name: str) -> int | None:
        if raw is None:
            return None
        amount = parse_amount_minor(
            raw, locale=locale, currency=draft.currency or currency_default
        )
        if amount is None:
            draft.header_errors.append(field_name)
        return amount

    if "opening_balance" in index_map:
        draft.opening_minor = _parse_balance(opening_cell, "opening_balance")
        draft.has_opening = draft.opening_minor is not None
    elif "opening_balance" in columns:
        draft.header_errors.append("opening_balance")
    if "closing_balance" in index_map:
        draft.closing_minor = _parse_balance(closing_cell, "closing_balance")
        draft.has_closing = draft.closing_minor is not None
    elif "closing_balance" in columns:
        draft.header_errors.append("closing_balance")

    # Period: explicit columns when supplied, otherwise the row date range.
    if period_start_cell:
        parsed = parse_any_date(period_start_cell) or (
            datetime.strptime(period_start_cell, "%Y-%m-%d").date()
            if re.match(r"^\d{4}-\d{2}-\d{2}$", period_start_cell)
            else None
        )
        draft.period_start = parsed
    if period_end_cell:
        parsed = parse_any_date(period_end_cell) or (
            datetime.strptime(period_end_cell, "%Y-%m-%d").date()
            if re.match(r"^\d{4}-\d{2}-\d{2}$", period_end_cell)
            else None
        )
        draft.period_end = parsed
    if draft.period_start is None or draft.period_end is None:
        dates = [row.booking_date for row in parsed_rows if row.booking_date]
        if dates:
            draft.period_start = draft.period_start or min(dates)
            draft.period_end = draft.period_end or max(dates)
    draft.has_period = bool(draft.period_start and draft.period_end)
    return draft


__all__ = [
    "CSV_TEMPLATE",
    "RECEIPT_TEMPLATE",
    "TEMPLATES",
    "ParsedRow",
    "ReceiptDraft",
    "SourcePage",
    "StatementDraft",
    "TemplateSpec",
    "detect_currency_in_text",
    "detect_statement_template",
    "looks_like_receipt",
    "normalise_currency_token",
    "parse_amount_minor",
    "parse_any_date",
    "parse_csv",
    "parse_date_for_locale",
    "parse_de_date",
    "parse_en_date",
    "parse_period",
    "parse_receipt",
    "parse_statement",
    "unsupported_statement",
]
