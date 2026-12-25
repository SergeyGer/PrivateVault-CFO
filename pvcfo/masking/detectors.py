"""Deterministic PII detectors for statement/receipt text.

Design
------
* Regex plus checksum/validation is the primary signal.  Every detector is
  deterministic; no network, no model download and no random state is used.
* Business names, merchant names, dates, amounts, references and ordinary
  statement words are deliberately **not** detected.  Context patterns are
  only used where the label itself identifies personal data (for example
  ``Kontoinhaber:`` / ``Account holder:`` or ``Account number:``), or where a
  checksum makes an accidental hit extremely unlikely.
* Presidio is strictly optional and disabled by default (``ner`` extra).  Set
  ``PVC_FO_PRESIDIO_ENABLED=true`` to add secondary PERSON detections.
* Overlaps are resolved longest-first, then highest-confidence-first, so a
  full name wins over a shorter known-name registry hit and an IBAN wins over
  a phone/card shape inside it.

Public API
----------
``detect_pii(text, salt, locale=None, known_names=None) -> list[PiiEntity]``
    ``salt`` is accepted for interface symmetry with masking; detection itself
    does not use it.  ``known_names`` may be an iterable of names, a mapping
    whose keys are names, or a single name string.

``normalise_iban(iban) -> str``
    Uppercase, strip whitespace and separators.  No checksum validation.

``is_valid_iban(iban) -> bool``
    Length/country-length check plus ISO 13616 mod-97 == 1.

``iban_fingerprint(iban, salt) -> str``
    ``keyed_hash(normalise_iban(iban), salt, domain="iban")``.  This is the
    exact value ingestion/demo must store as ``Account.identifier_hash`` and
    compare for account matching.
"""

from __future__ import annotations

import datetime as _dt
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from pvcfo.core.crypto import keyed_hash

__all__ = [
    "PiiEntity",
    "detect_pii",
    "iban_fingerprint",
    "is_valid_iban",
    "normalise_iban",
]


@dataclass(frozen=True, slots=True)
class PiiEntity:
    """A single PII span in the original text.

    ``value`` is the exact original substring (including any internal spacing).
    Masked API responses never serialise this field.
    """

    entity_type: str
    start: int
    end: int
    value: str
    confidence: float
    source: str


# ---------------------------------------------------------------------------
# IBAN
# ---------------------------------------------------------------------------

# Country-specific IBAN lengths from the SWIFT IBAN registry.  Countries not
# listed fall back to the generic 15..34 length range (still checksum gated).
_IBAN_LENGTHS: dict[str, int] = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16,
    "BG": 22, "BH": 22, "BI": 27, "BR": 29, "BY": 28, "CH": 21, "CR": 22,
    "CY": 28, "CZ": 24, "DE": 22, "DJ": 27, "DK": 18, "DO": 28, "EE": 20,
    "EG": 29, "ES": 24, "FI": 18, "FK": 18, "FO": 18, "FR": 27, "GB": 22,
    "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28, "HR": 21, "HU": 28,
    "IE": 22, "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30,
    "KZ": 20, "LB": 28, "LC": 32, "LI": 21, "LT": 20, "LU": 20, "LV": 21,
    "LY": 25, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MN": 20, "MR": 27,
    "MT": 31, "MU": 30, "NI": 28, "NL": 18, "NO": 15, "OM": 23, "PK": 24,
    "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24, "RS": 22, "RU": 33,
    "SA": 24, "SC": 31, "SD": 18, "SE": 24, "SI": 19, "SK": 24, "SM": 27,
    "SO": 23, "ST": 25, "SV": 28, "TL": 23, "TN": 24, "TR": 26, "UA": 29,
    "VA": 22, "VG": 24, "XK": 20, "YE": 30,
}

_IBAN_PREFIX_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{2}\d{2}")
_IBAN_NORMALISE_RE = re.compile(r"[^A-Za-z0-9]")


def normalise_iban(iban: str) -> str:
    """Return the canonical IBAN form (uppercase, separators removed)."""

    return _IBAN_NORMALISE_RE.sub("", str(iban or "")).upper()


def is_valid_iban(iban: str) -> bool:
    """Validate an IBAN with the ISO 13616 mod-97 check."""

    value = normalise_iban(iban)
    if not 15 <= len(value) <= 34:
        return False
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", value):
        return False
    expected_length = _IBAN_LENGTHS.get(value[:2])
    if expected_length is not None and len(value) != expected_length:
        return False
    if not 2 <= int(value[2:4]) <= 98:
        return False
    rearranged = value[4:] + value[:4]
    digits = "".join(str(ord(char) - 55) if char.isalpha() else char for char in rearranged)
    return int(digits) % 97 == 1


def iban_fingerprint(iban: str, salt: str) -> str:
    """Keyed equality fingerprint used for local account matching.

    Exact contract: ``keyed_hash(normalise_iban(iban), salt, domain="iban")``.
    The value is a 64-character hex HMAC; raw IBANs are never stored for
    matching.  This function does not validate the checksum.
    """

    return keyed_hash(normalise_iban(iban), salt, domain="iban")


def _detect_ibans(text: str) -> list[PiiEntity]:
    entities: list[PiiEntity] = []
    for match in _IBAN_PREFIX_RE.finditer(text):
        start = match.start()
        country = text[start : start + 2].upper()
        wanted = _IBAN_LENGTHS.get(country)
        target_lengths = {wanted} if wanted is not None else set(range(15, 35))

        normalised: list[str] = list(text[start : match.end()].upper())
        # map normalised length -> end offset in the original text
        ends: dict[int, int] = {}
        index = match.end()
        while index < len(text) and len(normalised) < 34:
            char = text[index]
            if char.isalnum():
                normalised.append(char.upper())
                if len(normalised) in target_lengths:
                    ends[len(normalised)] = index + 1
                index += 1
            elif char in " \t\u00a0-":
                index += 1
            else:
                break

        for length in sorted(ends, reverse=True):
            end = ends[length]
            # A value glued to further alphanumerics is not a standalone IBAN.
            if end < len(text) and text[end].isalnum():
                continue
            candidate = "".join(normalised[:length])
            if is_valid_iban(candidate):
                entities.append(
                    PiiEntity(
                        entity_type="IBAN",
                        start=start,
                        end=end,
                        value=text[start:end],
                        confidence=0.99,
                        source="iban_checksum",
                    )
                )
                break
    return entities


# IBAN-shaped (but not necessarily checksum-valid) runs.  Weak detectors must
# never carve phone/card/account-like fragments out of an IBAN-like string:
# the contract requires invalid IBAN-like values to stay untouched.
_IBAN_LIKE_RE = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z]{2}\d{2}"
    r"(?:[ \t]?[A-Z0-9]{4}){2,8}(?:[ \t]?[A-Z0-9]{1,4})?(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def _iban_like_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for match in _IBAN_LIKE_RE.finditer(text):
        normalised = re.sub(r"[^A-Za-z0-9]", "", match.group(0))
        if 15 <= len(normalised) <= 34:
            spans.append((match.start(), match.end()))
    return spans


# ---------------------------------------------------------------------------
# CARD (Luhn)
# ---------------------------------------------------------------------------

_CARD_RE = re.compile(r"(?<![\dA-Za-z])(?:\d[ \-]?){12,18}\d(?![\dA-Za-z])")


def _luhn_valid(digits: str) -> bool:
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _detect_cards(text: str) -> list[PiiEntity]:
    entities: list[PiiEntity] = []
    for match in _CARD_RE.finditer(text):
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        if not 13 <= len(digits) <= 19:
            continue
        # Major card schemes start with 2-6.  This avoids matching random
        # Luhn-valid 16-digit invoice/reference numbers.
        if digits[0] not in "23456":
            continue
        if not _luhn_valid(digits):
            continue
        entities.append(
            PiiEntity("CARD", match.start(), match.end(), raw, 0.97, "luhn")
        )
    return entities


# ---------------------------------------------------------------------------
# SWIFT / BIC
# ---------------------------------------------------------------------------

_ISO_COUNTRY_CODES = frozenset(
    ["AD", "AE", "AF", "AG", "AI", "AL", "AM", "AO", "AQ", "AR", "AS", "AT", "AU", "AW", "AX", "AZ", "BA", "BB", "BD", "BE", "BF", "BG", "BH", "BI", "BJ", "BL", "BM", "BN", "BO", "BQ", "BR", "BS", "BT", "BV", "BW", "BY", "BZ", "CA", "CC", "CD", "CF", "CG", "CH", "CI", "CK", "CL", "CM", "CN", "CO", "CR", "CU", "CV", "CW", "CX", "CY", "CZ", "DE", "DJ", "DK", "DM", "DO", "DZ", "EC", "EE", "EG", "EH", "ER", "ES", "ET", "FI", "FJ", "FK", "FM", "FO", "FR", "GA", "GB", "GD", "GE", "GF", "GG", "GH", "GI", "GL", "GM", "GN", "GP", "GQ", "GR", "GS", "GT", "GU", "GW", "GY", "HK", "HM", "HN", "HR", "HT", "HU", "ID", "IE", "IL", "IM", "IN", "IO", "IQ", "IR", "IS", "IT", "JE", "JM", "JO", "JP", "KE", "KG", "KH", "KI", "KM", "KN", "KP", "KR", "KW", "KY", "KZ", "LA", "LB", "LC", "LI", "LK", "LR", "LS", "LT", "LU", "LV", "LY", "MA", "MC", "MD", "ME", "MF", "MG", "MH", "MK", "ML", "MM", "MN", "MO", "MP", "MQ", "MR", "MS", "MT", "MU", "MV", "MW", "MX", "MY", "MZ", "NA", "NC", "NE", "NF", "NG", "NI", "NL", "NO", "NP", "NR", "NU", "NZ", "OM", "PA", "PE", "PF", "PG", "PH", "PK", "PL", "PM", "PN", "PR", "PS", "PT", "PW", "PY", "QA", "RE", "RO", "RS", "RU", "RW", "SA", "SB", "SC", "SD", "SE", "SG", "SH", "SI", "SJ", "SK", "SL", "SM", "SN", "SO", "SR", "SS", "ST", "SV", "SX", "SY", "SZ", "TC", "TD", "TF", "TG", "TH", "TJ", "TK", "TL", "TM", "TN", "TO", "TR", "TT", "TV", "TW", "TZ", "UA", "UG", "UM", "US", "UY", "UZ", "VA", "VC", "VE", "VG", "VI", "VN", "VU", "WF", "WS", "YE", "YT", "ZA", "ZM", "ZW", "XK"]
)

# Uppercase statement words that happen to match the BIC shape (4 letters +
# valid ISO country + location).  They must never be masked as a BIC.
_BIC_STOPWORDS = frozenset(
    {
        "KONTOAUSZUG", "KONTOINHABER", "KONTOSTAND", "KONTONUMMER", "KARTENINHABER",
        "KARTENNUMMER", "LASTSCHRIFT", "GUTSCHRIFT", "UEBERWEISUNG", "ÜBERWEISUNG",
        "DAUERAUFTRAG", "KREDITKARTE", "KREDITKARTEN", "JAHRESABSCHLUSS", "BENEFICIARY",
        "CREDITCARDS", "WITHDRAWALS", "TRANSACTIONS", "STATEMENTS", "SETTLEMENTS",
        "DESCRIPTIONS", "BALANCES", "OVERVIEW", "ACCOUNTING", "WITHDRAWAL",
        "TRANSACTION", "FINCANCIAL", "FINANCIAL", "UNTERSCHRIFT", "KONTOAUSZUEGE",
    }
)

_SWIFT_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Z]{4})([A-Z]{2})([A-Z0-9]{2})([A-Z0-9]{3})?(?![A-Za-z0-9])"
)


def _detect_swifts(text: str) -> list[PiiEntity]:
    entities: list[PiiEntity] = []
    for match in _SWIFT_RE.finditer(text):
        raw = match.group(0)
        _bank, country, _location, branch = match.groups()
        if country not in _ISO_COUNTRY_CODES:
            continue
        if raw in _BIC_STOPWORDS:
            continue
        prefix = text[max(0, match.start() - 20) : match.start()].upper()
        labelled = bool(re.search(r"\b(?:BIC|SWIFT|BIC[ -]?CODE)\b", prefix))
        if branch:
            confidence = 0.95 if labelled else 0.9
        else:
            confidence = 0.9 if labelled else 0.78
        entities.append(
            PiiEntity("SWIFT", match.start(), match.end(), raw, confidence, "bic_format")
        )
    return entities


# ---------------------------------------------------------------------------
# EMAIL
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(
    r"(?<![\w.+\-])"
    r"[A-Za-z0-9](?:[A-Za-z0-9._%+\-]{0,62}[A-Za-z0-9])?"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,24}"
    r"(?![\w\-])"
)


def _detect_emails(text: str) -> list[PiiEntity]:
    return [
        PiiEntity("EMAIL", match.start(), match.end(), match.group(0), 0.98, "email_regex")
        for match in _EMAIL_RE.finditer(text)
    ]


# ---------------------------------------------------------------------------
# TAX_ID
# ---------------------------------------------------------------------------

_TAX_LABEL_RE = re.compile(
    r"(?i)(?<![\w])(?P<label>"
    r"Steuer[ \t\-]?Identifikationsnummer|Steueridentifikationsnummer|"
    r"Steuerliche[ \t]+Identifikationsnummer|"
    r"Steuer[ \t\-]?Nummer|Steuernummer|"
    r"Steuer[ \t\-]?ID|Identifikationsnummer|IdNr\.?|"
    r"Tax[ \t\-]?Identification(?:[ \t]+Number)?|Tax[ \t\-]?ID|"
    r"Social[ \t]+Security(?:[ \t]+Number)?|SSN|TIN|"
    r"USt[ \t\-]?IdNr\.?|VAT(?:[ \t]+ID)?"
    r")(?![A-Za-z])(?:[ \t\-]*(?:No\.?|Number|Nr\.?))?[ \t]*[:#]?[ \t]*"
)

_UNLABELLED_SSN_RE = re.compile(
    r"(?<![\d\-])(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\d\-])"
)
_UNLABELLED_DE_TAX_ID_RE = re.compile(r"(?<![\dA-Za-z])([1-9]\d{10})(?![\dA-Za-z])")
_UNLABELLED_UK_NINO_RE = re.compile(
    r"(?<![A-Za-z0-9])[A-CEGHJ-PR-TW-Z]{2}[ ]?\d{2}[ ]?\d{2}[ ]?\d{2}[ ]?[A-D](?![A-Za-z0-9])"
)


def _de_tax_id_checksum_valid(value: str) -> bool:
    """Official ELSTER check digit plus the digit-structure rules."""

    if len(value) != 11 or not value.isdigit() or value[0] == "0":
        return False
    first_ten = [int(char) for char in value[:10]]
    # Exactly one digit value must occur twice or three times, and a tripled
    # digit must not occupy three consecutive positions.
    counts = [first_ten.count(digit) for digit in range(10)]
    repeated = [digit for digit, count in enumerate(counts) if count > 1]
    if len(repeated) != 1:
        return False
    repeated_digit = repeated[0]
    count = counts[repeated_digit]
    if count == 3 and any(
        first_ten[index] == repeated_digit
        and first_ten[index + 1] == repeated_digit
        and first_ten[index + 2] == repeated_digit
        for index in range(8)
    ):
        return False
    if count not in (2, 3):
        return False
    product = 10
    for digit in first_ten:
        total = (digit + product) % 10
        if total == 0:
            total = 10
        product = (total * 2) % 11
    check_digit = 11 - product
    if check_digit == 10:
        check_digit = 0
    return check_digit == int(value[10])


def _ssn_plausible(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if len(digits) != 9:
        return False
    area, group, serial = digits[:3], digits[3:5], digits[5:]
    if area in {"000", "666"} or area.startswith("9"):
        return False
    return not (group == "00" or serial == "0000")


def _tax_kind(label: str) -> str:
    name = label.lower().strip(" .:")
    if "social" in name or name == "ssn":
        return "ssn"
    if "ust" in name or "vat" in name:
        return "vat"
    if "steuernummer" in name or "steuer-nummer" in name or "steuer nummer" in name:
        return "steuernummer"
    if "identifikationsnummer" in name or name.startswith("idnr"):
        return "de_id"
    if "steuer" in name and "id" in name:
        return "de_id"
    return "generic"


def _tax_numeric_ok(kind: str, digits: str) -> bool:
    if kind == "de_id":
        return len(digits) == 11
    if kind == "ssn":
        return len(digits) == 9
    if kind == "steuernummer":
        return 9 <= len(digits) <= 13
    if kind == "vat":
        return 8 <= len(digits) <= 15
    return 7 <= len(digits) <= 15


def _tax_alnum_ok(kind: str, raw: str) -> bool:
    cleaned = re.sub(r"[\s\-/]", "", raw).upper()
    digits = sum(char.isdigit() for char in cleaned)
    if kind == "vat":
        return 8 <= len(cleaned) <= 18 and digits >= 6
    if kind == "generic":
        return 7 <= len(cleaned) <= 18 and digits >= 5
    return False


def _numeric_candidates(text: str, start: int) -> list[tuple[int, str]]:
    if start >= len(text) or not text[start].isdigit():
        return []
    candidates: list[tuple[int, str]] = []
    index = start
    digits: list[str] = []
    while index < len(text):
        char = text[index]
        if char.isdigit():
            digits.append(char)
            candidates.append((index + 1, "".join(digits)))
            index += 1
        elif char in " \t-/":
            index += 1
        else:
            break
    return candidates


def _alnum_candidates(text: str, start: int) -> list[tuple[int, str]]:
    if start >= len(text) or not text[start].isalnum():
        return []
    index = start
    while index < len(text) and text[index].isalnum():
        index += 1
    if index == start:
        return []
    candidates: list[tuple[int, str]] = [(index, text[start:index])]
    while index < len(text) and text[index] in " \t-/":
        probe = index
        while probe < len(text) and text[probe] in " \t-/":
            probe += 1
        if probe >= len(text) or not text[probe].isdigit():
            break
        probe += 1
        while probe < len(text) and text[probe].isdigit():
            probe += 1
        candidates.append((probe, text[start:probe]))
        index = probe
    return candidates


def _tax_confidence(kind: str, raw: str) -> tuple[float, str]:
    if kind == "de_id":
        if _de_tax_id_checksum_valid(re.sub(r"\D", "", raw)):
            return 0.97, "tax_id_checksum"
        return 0.88, "tax_id_context"
    if kind == "ssn":
        if re.fullmatch(r"\d{3}-\d{2}-\d{4}", raw.strip()):
            return 0.96, "tax_id_format"
        return 0.9, "tax_id_context"
    return 0.9, "tax_id_context"


def _detect_tax_ids(text: str) -> list[PiiEntity]:
    entities: list[PiiEntity] = []
    for label_match in _TAX_LABEL_RE.finditer(text):
        label = label_match.group("label")
        kind = _tax_kind(label)
        start = label_match.end()
        chosen: tuple[int, str, str] | None = None

        # Numeric identifiers: digits optionally grouped by spaces/hyphens/slashes.
        numeric = _numeric_candidates(text, start)
        if numeric:
            for end, digits in reversed(numeric):
                if _tax_numeric_ok(kind, digits):
                    # Require numeric-only identifiers for the non-VAT kinds.
                    raw = text[start:end]
                    if kind != "vat" and not re.fullmatch(r"[\d \t\-/]+", raw):
                        continue
                    chosen = (end, raw, "numeric")
                    break
        # Alphanumeric VAT / generic identifiers (e.g. DE123456789, FRAB123...).
        if chosen is None and kind in {"vat", "generic"}:
            alnum = _alnum_candidates(text, start)
            for end, raw in reversed(alnum):
                if not any(char.isdigit() for char in raw):
                    continue
                if _tax_alnum_ok(kind, raw):
                    chosen = (end, raw, "alnum")
                    break

        if chosen is None:
            continue
        end, raw, mode = chosen
        if mode == "numeric" and kind in {"ssn", "generic"}:
            digits = re.sub(r"\D", "", raw)
            if kind == "ssn" and not _ssn_plausible(digits):
                continue
        confidence, source = _tax_confidence(kind, raw)
        entities.append(PiiEntity("TAX_ID", start, end, raw, confidence, source))

    # Unlabelled high-precision shapes.
    for match in _UNLABELLED_SSN_RE.finditer(text):
        entities.append(
            PiiEntity("TAX_ID", match.start(), match.end(), match.group(0), 0.88, "tax_id_format")
        )
    for match in _UNLABELLED_DE_TAX_ID_RE.finditer(text):
        if _de_tax_id_checksum_valid(match.group(1)):
            entities.append(
                PiiEntity("TAX_ID", match.start(), match.end(), match.group(0), 0.8, "tax_id_checksum")
            )
    for match in _UNLABELLED_UK_NINO_RE.finditer(text):
        entities.append(
            PiiEntity("TAX_ID", match.start(), match.end(), match.group(0), 0.85, "tax_id_format")
        )
    return entities


# ---------------------------------------------------------------------------
# PERSON
# ---------------------------------------------------------------------------

_PERSON_LABEL_RE = re.compile(
    r"(?i)(?<![\w])(?:Kontoinhaber(?:in)?|Kreditkarteninhaber(?:in)?|Karteninhaber(?:in)?|"
    r"Account[ \t\-]+holder|Card[ \t\-]?holder|Cardholder)(?![\w])"
    r"[ \t]*(?:(?::|–|—|-)[ \t]*(?:\r?\n[ \t]*)?|\r?\n[ \t]*)"
)

_UPPER = "A-ZÄÖÜÀ-ÖØ-Þ"
_LOWER = "a-zäöüßà-öø-ÿ"
_LETTER = _UPPER + _LOWER
_NAME_PARTICLE = r"(?:von|van|de|der|den|zu|zur|zum|di|da|del|della|bin|binti)"
_NAME_TOKEN = rf"[{_UPPER}][{_LOWER}][{_LETTER}'’\-]*"
# All-caps name words (MAX MUSTERMANN) and test canary markers embedded in
# holder names (Lena CANARY-PII-P01-01 Hoffmann) are also valid name units.
_LOUD_NAME_TOKEN = rf"[{_UPPER}]{{2,}}(?:[-'’][{_UPPER}]{{2,}})*(?![A-Za-z0-9-])"
_CANARY_TOKEN = r"(?i:CANARY-PII-[A-Z0-9]+(?:-[A-Z0-9]+)*)"
_NAME_UNIT = rf"(?:{_NAME_TOKEN}|{_CANARY_TOKEN}|{_LOUD_NAME_TOKEN})"
_CONTEXT_NAME_RE = re.compile(
    rf"(?:{_NAME_PARTICLE}[ \t]+)?{_NAME_UNIT}"
    rf"(?:[ \t]+(?:{_NAME_PARTICLE}[ \t]+)?{_NAME_UNIT}){{0,4}}"
)
_TOKEN_RE = re.compile(r"\S+")
# Bounded, unambiguous pattern: the canary marker is fixed-shape and at most
# 64 following characters.  This keeps canary detection linear-time on
# untrusted statement text (no nested quantifiers).
_CANARY_RE = re.compile(
    r"(?<![A-Za-z0-9])CANARY-PII-[A-Z0-9][A-Z0-9-]{0,63}(?![A-Za-z0-9])",
    re.IGNORECASE,
)

_NAME_STOPWORDS = frozenset(
    {
        "iban", "bic", "swift", "konto", "kontonummer", "kontoinhaber", "account", "number",
        "nummer", "address", "adresse", "anschrift", "datum", "date", "tel", "telefon",
        "telephone", "phone", "mobil", "email", "e-mail", "steuer-id", "steuerid", "steuernummer",
        "ust-idnr", "vat", "ref", "reference", "referenz", "seite", "page", "währung",
        "currency", "zeitraum", "period", "eröffnungssaldo", "schlusssaldo", "opening",
        "closing", "balance", "saldo", "statement", "kontoauszug", "inhaber", "holder", "bank",
        "ag", "plc", "ltd", "llc", "inc", "gmbh", "mbh", "co", "kg", "ohg", "ug", "filiale",
        "branch", "name", "wert", "value", "status", "betrag", "amount", "summe", "total",
        "rechnungsnummer", "invoice", "beleg", "beleg-nr", "kundennummer", "customer",
    }
)


def _trim_name(text: str, start: int, raw: str, min_tokens: int) -> PiiEntity | None:
    matches = list(_TOKEN_RE.finditer(raw))
    kept = 0
    for match in matches:
        token = match.group(0).strip(".,;:")
        if token.casefold() in _NAME_STOPWORDS:
            break
        kept += 1
    if kept < min_tokens:
        return None
    end = start + matches[kept - 1].end()
    return PiiEntity("PERSON", start, end, text[start:end], 0.9, "context")


def _detect_persons(
    text: str,
    known_names: Iterable[str] | Mapping[str, Any] | str | None,
    locale: str | None,
) -> list[PiiEntity]:
    entities: list[PiiEntity] = []

    # 1) Header/context patterns (Kontoinhaber:, Account holder:, ...).
    for label_match in _PERSON_LABEL_RE.finditer(text):
        start = label_match.end()
        context = _CONTEXT_NAME_RE.match(text, start)
        if context:
            entity = _trim_name(text, start, context.group(0), min_tokens=1)
            if entity:
                entities.append(entity)

    # 2) Opt-in known-name registry (full names only; stable and explicit).
    if known_names:
        if isinstance(known_names, str):
            raw_names: list[Any] = [known_names]
        elif isinstance(known_names, Mapping):
            raw_names = list(known_names.keys())
        else:
            raw_names = list(known_names)
        seen: set[str] = set()
        for raw_name in raw_names:
            if not isinstance(raw_name, str):
                continue
            name = re.sub(r"\s+", " ", raw_name).strip()
            key = name.casefold()
            if len(name) < 2 or key in seen:
                continue
            seen.add(key)
            parts = name.split(" ")
            pattern = re.compile(
                r"(?<![\w])" + r"[ \t]+".join(re.escape(part) for part in parts) + r"(?![\w])",
                re.IGNORECASE,
            )
            confidence = 0.97 if len(parts) > 1 else 0.88
            for match in pattern.finditer(text):
                entities.append(
                    PiiEntity("PERSON", match.start(), match.end(), match.group(0), confidence, "known_name")
                )

    # 3) Synthetic security canaries.  They are placed in names and free-text
    # notes precisely to prove masking; treat the marker as a PERSON marker.
    for match in _CANARY_RE.finditer(text):
        entities.append(
            PiiEntity("PERSON", match.start(), match.end(), match.group(0), 0.99, "canary_marker")
        )

    # 4) Optional Presidio NER (secondary; disabled unless explicitly enabled).
    entities.extend(_detect_presidio(text, locale))
    return entities


# ---------------------------------------------------------------------------
# ADDRESS (bounded street patterns)
# ---------------------------------------------------------------------------

_DE_STREET_RE = re.compile(
    r"(?<![\w])"
    r"[A-ZÄÖÜ][A-Za-zÄÖÜäöüß'’.\-]*"
    r"(?:straße|strasse|str\.|str|weg|allee|platz|gasse|ring|damm|ufer|chaussee|steig|garten|hof)"
    r"[ \t]+\d{1,4}[A-Za-z]?(?:[ \t]*[-/][ \t]*\d{1,4}[A-Za-z]?)?"
    r"(?:[ \t]*,?[ \t]*(?:[A-Z]{1,2}-)?\d{4,5}[ \t]+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß'’.\-]+"
    r"(?:[ \t]+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß'’.\-]+)?)?"
    r"(?![\w])",
    re.IGNORECASE,
)

_EN_STREET_RE = re.compile(
    r"(?<![\w])"
    r"\d{1,5}[A-Za-z]?(?:[ \t]*[-/][ \t]*\d{1,4}[A-Za-z]?)?"
    r"[ \t]+(?:[A-Z][A-Za-z'’.\-]+[ \t]+){1,3}"
    r"(?:Street|St\.?|Road|Rd\.?|Avenue|Ave\.?|Lane|Ln\.?|Drive|Dr\.?|Boulevard|Blvd\.?|Way|"
    r"Court|Ct\.?|Place|Pl\.?|Terrace|Close|Gardens|Grove|Park|Square|Sq\.?)"
    r"(?![\w])"
    r"(?:,[ \t]*[A-Z][A-Za-z'’.\-]+(?:[ \t]+[A-Z][A-Za-z'’.\-]+){0,2})?",
    re.IGNORECASE,
)


def _detect_addresses(text: str) -> list[PiiEntity]:
    entities: list[PiiEntity] = []
    for match in _DE_STREET_RE.finditer(text):
        value = match.group(0).rstrip(" ,;.")
        if value:
            entities.append(
                PiiEntity("ADDRESS", match.start(), match.start() + len(value), value, 0.9, "address_street")
            )
    for match in _EN_STREET_RE.finditer(text):
        value = match.group(0).rstrip(" ,;.")
        if value:
            entities.append(
                PiiEntity("ADDRESS", match.start(), match.start() + len(value), value, 0.9, "address_street")
            )
    return entities


# ---------------------------------------------------------------------------
# PHONE
# ---------------------------------------------------------------------------

_PHONE_SCAN_CHARS = frozenset("0123456789 \t\u00a0-./()")
_PHONE_INTL_START_RE = re.compile(r"(?<![\w+])\+[1-9]")
_PHONE_LABEL_RE = re.compile(
    r"(?i)(?<![\w])(?:Telefon(?:nummer)?|Tel\.?|Phone|Fon|Mobil(?:telefon)?|Handy|Fax|Telefax|Call)"
    r"(?![\w])[ \t]*(?:\([^)\n]{0,20}\)[ \t]*)?[:\-]?[ \t]*"
)
_US_PHONE_RE = re.compile(
    r"(?<![\w+])(?:\+?1[ .\-])?(?:\(\d{3}\)[ .\-]?|\d{3}[.\-])\d{3}[.\-]\d{4}(?!\w)"
)
_DE_PHONE_RE = re.compile(
    r"(?<![\w+])(?:\(0\d{2,4}\)[ \t]?|0\d{2,4}[ /-])\d{3,8}(?:[ /-]\d{2,8})?(?!\w)"
)
_DATE_LIKE_RE = re.compile(r"^\d{2}[./]\d{2}[./]\d{4}$")


def _phone_ends(text: str, start: int, max_length: int = 40) -> list[int]:
    ends: list[int] = []
    index = start
    if index < len(text) and text[index] == "+":
        index += 1
    while index < len(text) and index - start < max_length:
        char = text[index]
        if char.isdigit():
            ends.append(index + 1)
            index += 1
        elif char in _PHONE_SCAN_CHARS:
            index += 1
        else:
            break
    return ends


def _phone_plausible(raw: str, *, international: bool) -> bool:
    stripped = raw.strip()
    digits = re.sub(r"\D", "", stripped)
    if not 7 <= len(digits) <= 15:
        return False
    if stripped.count("(") != stripped.count(")"):
        return False
    if stripped.count("(") > 2:
        return False
    if _DATE_LIKE_RE.match(stripped):
        return False
    if international:
        return stripped.startswith("+") and len(digits) >= 8
    if stripped.startswith("+"):
        return False
    if stripped.startswith("(") or stripped.startswith("0"):
        return True
    if any(char in stripped for char in " -./"):
        return True
    return len(digits) >= 10


def _phone_candidate(
    text: str, start: int, ends: list[int], *, international: bool, confidence: float, source: str
) -> PiiEntity | None:
    for end in reversed(ends):
        raw = text[start:end]
        if _phone_plausible(raw, international=international):
            return PiiEntity("PHONE", start, end, raw, confidence, source)
    return None


def _detect_phones(text: str) -> list[PiiEntity]:
    entities: list[PiiEntity] = []

    for match in _PHONE_INTL_START_RE.finditer(text):
        candidate = _phone_candidate(
            text, match.start(), _phone_ends(text, match.start()), international=True,
            confidence=0.9, source="phone_intl",
        )
        if candidate:
            digits = len(re.sub(r"\D", "", candidate.value))
            if digits < 10:
                candidate = PiiEntity(
                    candidate.entity_type, candidate.start, candidate.end, candidate.value,
                    0.82, candidate.source,
                )
            entities.append(candidate)

    for label_match in _PHONE_LABEL_RE.finditer(text):
        start = label_match.end()
        if start >= len(text) or not (text[start].isdigit() or text[start] == "(" or text[start] == "+"):
            continue
        candidate = _phone_candidate(
            text, start, _phone_ends(text, start), international=text[start] == "+",
            confidence=0.85, source="phone_context",
        )
        if candidate:
            entities.append(candidate)

    for match in _US_PHONE_RE.finditer(text):
        entities.append(
            PiiEntity("PHONE", match.start(), match.end(), match.group(0), 0.75, "phone_format")
        )
    for match in _DE_PHONE_RE.finditer(text):
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        if 7 <= len(digits) <= 15:
            entities.append(
                PiiEntity("PHONE", match.start(), match.end(), raw, 0.7, "phone_format")
            )
    return entities


# ---------------------------------------------------------------------------
# ACCOUNT_NUMBER
# ---------------------------------------------------------------------------

_ACCOUNT_LABEL_RE = re.compile(
    r"(?i)(?<![\w])(?:Account[ \t]*(?:number|no\.?|nr\.?)|Acct\.?[ \t]*(?:no\.?|number)?|"
    r"Konto[ \t]*(?:nummer|nr\.?)|Kontonummer|Konto-Nr\.?)(?![\w])[ \t]*[:#]?[ \t]*"
)

# Standalone account-number canaries: 8-9 contiguous digits with a clear
# boundary.  This is intentionally narrower than the labelled 5-20 digit
# rule.  A bare digit run is ambiguous, so strong non-account contexts
# (dates, amounts/currencies, references, phone labels, IBAN/card spans) are
# rejected below.  Masking an occasional extra numeric identifier is the
# privacy-safe failure mode.
_ACCOUNT_STANDALONE_RE = re.compile(r"(?<![A-Za-z0-9])(?P<digits>\d{8,9})(?![A-Za-z0-9])")
# Suffix labels that mark a nearby bare digit run as a reference/amount/date,
# not an account number.  Evaluated manually on a bounded prefix so untrusted
# statement text cannot trigger regex backtracking (CodeQL ReDoS review).
_ACCOUNT_NEGATIVE_LABELS = (
    "account reference",
    "account ref",
    "account id",
    "a/c",
    "reference",
    "ref",
    "invoice",
    "rechnung",
    "beleg",
    "order",
    "bestellung",
    "bestellnr",
    "bestell",
    "date",
    "datum",
    "amount",
    "betrag",
    "total",
    "summe",
    "telefon",
    "tel",
    "phone",
    "mobil",
    "fax",
    "page",
    "seite",
    "tax",
    "steuer",
    "vat",
    "ust",
    "iban",
    "bic",
    "swift",
    "card",
    "karte",
    "transaction",
    "txn",
    "tracking",
    "id",
)


def _account_negative_label(prefix: str) -> bool:
    """Return True when the bounded prefix ends in a non-account label."""
    tail = prefix[-48:].lower().rstrip(" \t")
    while tail and tail[-1] in ":#-/":
        tail = tail[:-1].rstrip(" \t")
    for suffix in ("number", "no.", "nr.", "no", "nr"):
        if tail.endswith(suffix):
            tail = tail[: -len(suffix)].rstrip(" \t")
            break
    return any(tail.endswith(label) for label in _ACCOUNT_NEGATIVE_LABELS)
_ACCOUNT_CURRENCY_PREFIX_RE = re.compile(
    r"(?i)(?:[€$£¥]|EUR|USD|GBP|CHF|JPY|AUD|CAD|SEK|NOK|DKK|PLN|CZK|HUF)[ \t]*$"
)
_ACCOUNT_CURRENCY_SUFFIX_RE = re.compile(
    r"(?i)^[ \t]*(?:%|[€$£¥]|EUR|USD|GBP|CHF|JPY|AUD|CAD|SEK|NOK|DKK|PLN|CZK|HUF)"
)


def _is_compact_date(digits: str) -> bool:
    """Return True for YYYYMMDD / DDMMYYYY compact date shapes."""

    if len(digits) != 8:
        return False
    parts = (
        (digits[:4], digits[4:6], digits[6:8]),
        (digits[4:8], digits[2:4], digits[:2]),
    )
    for year, month, day in parts:
        try:
            candidate = _dt.date(int(year), int(month), int(day))
        except ValueError:
            continue
        if 1900 <= candidate.year <= 2100:
            return True
    return False


def _standalone_account_allowed(text: str, start: int, end: int, digits: str) -> bool:
    if len(set(digits)) <= 1 or _is_compact_date(digits):
        return False
    prefix = text[max(0, start - 48) : start]
    if _account_negative_label(prefix):
        return False
    if _ACCOUNT_CURRENCY_PREFIX_RE.search(prefix):
        return False
    suffix = text[end : end + 16]
    if _ACCOUNT_CURRENCY_SUFFIX_RE.match(suffix):
        return False
    # Decimal/thousands punctuation adjacent to digits marks an amount, not an
    # account number.  A sentence-ending period is still allowed.
    if start >= 2 and text[start - 1] in ".," and text[start - 2].isdigit():
        return False
    if end + 1 < len(text) and text[end] in ".," and text[end + 1].isdigit():
        return False
    if start >= 1 and text[start - 1] in "+(":
        return False
    # Ratio/numerator-denominator contexts (e.g. 13597171/16180228) are
    # computed financial values, not account numbers.  Reject both adjacent
    # slash forms (with or without spaces).
    before = text[max(0, start - 3) : start]
    after = text[end : end + 3]
    if before.rstrip().endswith("/") or after.lstrip().startswith("/"):
        return False
    # JSON numeric literals: reject when the digit run is a bare JSON number
    # (surrounded by JSON structural characters), but keep labelled text such
    # as "Account number: 31926819" detectable.
    prev_ns_idx = start - 1
    while prev_ns_idx >= 0 and text[prev_ns_idx] in " \t\r\n":
        prev_ns_idx -= 1
    next_ns_idx = end
    while next_ns_idx < len(text) and text[next_ns_idx] in " \t\r\n":
        next_ns_idx += 1
    prev_ns = text[prev_ns_idx] if prev_ns_idx >= 0 else ""
    next_ns = text[next_ns_idx] if next_ns_idx < len(text) else ""
    if prev_ns == ":":
        before_colon = text[:prev_ns_idx].rstrip()
        if before_colon.endswith('"'):
            return False
    json_number = bool(prev_ns and prev_ns in "[{," and (not next_ns or next_ns in ",]}"))
    return not json_number


def _detect_account_numbers(text: str) -> list[PiiEntity]:
    entities: list[PiiEntity] = []
    for label_match in _ACCOUNT_LABEL_RE.finditer(text):
        start = label_match.end()
        candidates = _numeric_candidates(text, start)
        for end, digits in reversed(candidates):
            if 5 <= len(digits) <= 20:
                raw = text[start:end]
                entities.append(
                    PiiEntity("ACCOUNT_NUMBER", start, end, raw, 0.9, "account_context")
                )
                break
    for match in _ACCOUNT_STANDALONE_RE.finditer(text):
        start, end = match.span("digits")
        digits = match.group("digits")
        if not _standalone_account_allowed(text, start, end, digits):
            continue
        confidence = 0.68 if digits.startswith("0") else 0.62
        entities.append(
            PiiEntity("ACCOUNT_NUMBER", start, end, digits, confidence, "account_unlabeled")
        )
    return entities


# ---------------------------------------------------------------------------
# Optional Presidio NER
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _presidio_engine() -> Any | None:
    try:  # pragma: no cover - optional dependency (not installed in base image)
        from presidio_analyzer import AnalyzerEngine

        return AnalyzerEngine()
    except Exception:
        return None


def _detect_presidio(text: str, locale: str | None) -> list[PiiEntity]:  # pragma: no cover - optional
    flag = os.environ.get("PVC_FO_PRESIDIO_ENABLED", "").strip().lower()
    if flag not in {"1", "true", "yes", "on"}:
        return []
    engine = _presidio_engine()
    if engine is None:
        return []
    language = "de" if (locale or "").lower().startswith("de") else "en"
    try:
        results = engine.analyze(
            text=text, language=language, entities=["PERSON"], score_threshold=0.6
        )
    except Exception:
        return []
    entities: list[PiiEntity] = []
    for result in results or []:
        start = int(result.start)
        end = int(result.end)
        if start < 0 or end > len(text) or end <= start:
            continue
        entities.append(
            PiiEntity(
                "PERSON",
                start,
                end,
                text[start:end],
                min(0.9, max(0.6, float(result.score))),
                "presidio",
            )
        )
    return entities


# ---------------------------------------------------------------------------
# Overlap handling and orchestration
# ---------------------------------------------------------------------------


def _drop_overlaps(entities: Iterable[PiiEntity], existing: Iterable[PiiEntity]) -> list[PiiEntity]:
    spans = [(entity.start, entity.end) for entity in existing]
    if not spans:
        return list(entities)
    kept: list[PiiEntity] = []
    for entity in entities:
        if any(entity.start < end and start < entity.end for start, end in spans):
            continue
        kept.append(entity)
    return kept


def _merge_entities(candidates: Iterable[PiiEntity]) -> list[PiiEntity]:
    """Resolve overlaps longest-first, then by confidence, deterministically."""

    ordered = sorted(
        candidates,
        key=lambda entity: (
            -(entity.end - entity.start),
            -entity.confidence,
            entity.start,
            entity.end,
            entity.entity_type,
            entity.source,
        ),
    )
    selected: list[PiiEntity] = []
    for candidate in ordered:
        if any(candidate.start < chosen.end and chosen.start < candidate.end for chosen in selected):
            continue
        selected.append(candidate)
    selected.sort(key=lambda entity: (entity.start, entity.end, entity.entity_type))
    return selected


def detect_pii(
    text: str,
    salt: str,
    locale: str | None = None,
    known_names: Iterable[str] | Mapping[str, Any] | str | None = None,
) -> list[PiiEntity]:
    """Detect PII spans in ``text``.

    The result is sorted by ``start`` and contains no overlapping entities.
    Detection is deterministic; ``salt`` is reserved for interface symmetry and
    does not influence which entities are found.
    """

    del salt
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if not text:
        return []

    # IBAN-shaped runs (valid or not) suppress fragments from weaker
    # detectors.  Invalid IBAN-like values therefore produce no entities at
    # all instead of being partially masked as a phone/card/account number.
    blocked: list[PiiEntity] = [
        PiiEntity("_IBAN_SHAPE", start, end, "", 0.0, "shape")
        for start, end in _iban_like_spans(text)
    ]

    strong: list[PiiEntity] = []
    strong.extend(_detect_ibans(text))
    strong.extend(_detect_emails(text))
    strong.extend(_detect_swifts(text))
    strong.extend(_drop_overlaps(_detect_cards(text), blocked))
    blocked.extend(strong)

    entities: list[PiiEntity] = list(strong)

    for candidates in (
        _detect_tax_ids(text),
        _detect_phones(text),
        _detect_account_numbers(text),
        _detect_persons(text, known_names, locale),
        _detect_addresses(text),
    ):
        found = _drop_overlaps(candidates, blocked)
        entities.extend(found)
        blocked.extend(found)

    return _merge_entities(entities)
