"""Unit tests for deterministic PII detectors."""

from __future__ import annotations

import re

import pytest

from pvcfo.core.crypto import keyed_hash
from pvcfo.masking.detectors import (
    PiiEntity,
    detect_pii,
    iban_fingerprint,
    is_valid_iban,
    normalise_iban,
)

SALT = "unit-test-salt"
SPACED_IBAN = "DE89 3704 0044 0532 0130 00"
COMPACT_IBAN = "DE89370400440532013000"
# Checksum-valid examples (not real accounts).  The illustrative IBANs printed
# in the engineering contract examples are intentionally checksum-invalid and
# must NOT be detected (see the negative tests below).
GB_IBAN = "GB17 ATLS 6016 1331 9268 19"
INVALID_DE_IBAN = "DE89 5001 0517 1234 5678 90"
INVALID_GB_IBAN = "GB29 ATLS 6016 1331 9268 19"


def detect(text: str, **kwargs) -> list[PiiEntity]:
    return detect_pii(text, SALT, **kwargs)


def of_type(entities: list[PiiEntity], entity_type: str) -> list[PiiEntity]:
    return [entity for entity in entities if entity.entity_type == entity_type]


def test_iban_valid_spaced_and_compact_are_detected() -> None:
    text = f"IBAN: {SPACED_IBAN}\nReserve: {COMPACT_IBAN}\nBIC: NORDDEFFXXX"
    entities = detect(text)
    ibans = of_type(entities, "IBAN")
    assert [entity.value for entity in ibans] == [SPACED_IBAN, COMPACT_IBAN]
    assert all(entity.source == "iban_checksum" for entity in ibans)
    assert all(entity.confidence >= 0.95 for entity in ibans)
    assert text[ibans[0].start : ibans[0].end] == SPACED_IBAN
    assert text[ibans[1].start : ibans[1].end] == COMPACT_IBAN
    # The BIC is still detected separately and is not swallowed by the IBAN.
    assert of_type(entities, "SWIFT")[0].value == "NORDDEFFXXX"


def test_iban_requires_mod97_and_ignores_invalid_iban_like_strings() -> None:
    assert is_valid_iban(SPACED_IBAN)
    assert is_valid_iban(COMPACT_IBAN)
    assert is_valid_iban(GB_IBAN)
    assert not is_valid_iban(INVALID_DE_IBAN)
    assert not is_valid_iban(INVALID_GB_IBAN)
    assert not is_valid_iban("DE89 3704 0044 0532 0130 001")
    assert not is_valid_iban("not-an-iban")

    # Invalid IBAN-like strings must not be masked at all, not even partially
    # as a phone/card/account number.
    for text in [
        f"IBAN: {INVALID_DE_IBAN}",
        f"IBAN: {INVALID_GB_IBAN}",
        "IBAN: DE89 3704 0044 0532 0130 001",
        "Ref: 5900 1234 5678 9012 3456",
    ]:
        assert detect(text) == [], text


def test_iban_helpers_normalise_and_fingerprint() -> None:
    assert normalise_iban(" de89 3704-0044 0532 0130 00 ") == COMPACT_IBAN
    fingerprint = iban_fingerprint(SPACED_IBAN, SALT)
    assert fingerprint == keyed_hash(COMPACT_IBAN, SALT, domain="iban")
    assert fingerprint == iban_fingerprint(COMPACT_IBAN, SALT)
    assert re.fullmatch(r"[0-9a-f]{64}", fingerprint)
    assert iban_fingerprint(COMPACT_IBAN, "other-salt") != fingerprint
    # The raw IBAN is not embedded in the fingerprint.
    assert "DE89" not in fingerprint and "3704" not in fingerprint


def test_card_detection_uses_luhn_and_scheme_prefix() -> None:
    text = "Karte 4111 1111 1111 1111, 5500 0000 0000 0004, 378282246310005"
    cards = of_type(detect(text), "CARD")
    assert [card.value for card in cards] == [
        "4111 1111 1111 1111",
        "5500 0000 0000 0004",
        "378282246310005",
    ]
    assert all(card.source == "luhn" for card in cards)
    # Failing Luhn, wrong IIN, dates and 8-digit account numbers are not cards.
    for text in [
        "Karte 4111 1111 1111 1112",
        "Ref 1234567812345670",
        "Datum 05.01.2026 Betrag 1.234,56 EUR",
        "Account number: 31926819",
    ]:
        assert of_type(detect(text), "CARD") == [], text


def test_swift_detection_and_false_positive_guards() -> None:
    text = "BIC: NORDDEFFXXX\nBIC: ATLSGB2LXXX\nBIC: DEUTDEFF"
    swifts = of_type(detect(text), "SWIFT")
    assert [swift.value for swift in swifts] == ["NORDDEFFXXX", "ATLSGB2LXXX", "DEUTDEFF"]
    assert swifts[0].source == "bic_format"

    # Ordinary/upper-case statement words and invalid country codes are not BICs.
    clean = "KONTOAUSZUG KONTOINHABER LASTSCHRIFT ATLAS BANK PLC RHEINMARKT"
    assert of_type(detect(clean), "SWIFT") == []
    assert of_type(detect("ABCDZZFF"), "SWIFT") == []
    assert of_type(detect("norddeffxxx"), "SWIFT") == []


def test_email_detection() -> None:
    entities = detect("Kontakt: max.mustermann@example.org. Zweit: a.b+c@sub.example.co.uk")
    emails = of_type(entities, "EMAIL")
    assert [email.value for email in emails] == [
        "max.mustermann@example.org",
        "a.b+c@sub.example.co.uk",
    ]
    assert detect("Kein Kontakt, nur ein @zeichen und www.example.org") == []


def test_phone_detection_formats() -> None:
    cases = {
        "Telefon: +49 30 12345678": "+49 30 12345678",
        "Tel: 030 12345678": "030 12345678",
        "Phone: +1 (555) 123-4567": "+1 (555) 123-4567",
        "Call 555-123-4567": "555-123-4567",
        "Mobil: 0170 1234567": "0170 1234567",
    }
    for text, expected in cases.items():
        phones = of_type(detect(text), "PHONE")
        assert [phone.value for phone in phones] == [expected], text
        assert all(phone.confidence > 0.5 for phone in phones)


def test_phone_does_not_mask_dates_amounts_or_references() -> None:
    text = (
        "Zeitraum: 01.01.2026 - 31.01.2026\n"
        "Eröffnungssaldo: 12.345,67 EUR\n"
        "05.01.2026 | 05.01.2026 | Rheinmarkt | Lastschrift | "
        "Ref: NB-2026-000101 | -245,80\n"
        "Ref: ATL-CC-2026-000101\n"
    )
    assert detect(text) == []


def test_tax_id_labeled_and_unlabeled() -> None:
    text = (
        "Steuer-ID: 86 095 742 719\n"
        "Steuer-ID: 12 345 678 901\n"
        "SSN: 123-45-6789\n"
        "Tax ID: 12-3456789\n"
        "USt-IdNr.: DE123456789\n"
    )
    tax_ids = of_type(detect(text), "TAX_ID")
    assert [tax.value for tax in tax_ids] == [
        "86 095 742 719",
        "12 345 678 901",
        "123-45-6789",
        "12-3456789",
        "DE123456789",
    ]
    assert tax_ids[0].source == "tax_id_checksum"
    assert tax_ids[0].confidence > tax_ids[1].confidence
    assert tax_ids[2].source == "tax_id_format"

    unlabeled = detect("86095742719 und 123-45-6789 und AB 12 34 56 C")
    assert {tax.value for tax in of_type(unlabeled, "TAX_ID")} == {
        "86095742719",
        "123-45-6789",
        "AB 12 34 56 C",
    }


def test_tax_id_checksum_and_plausibility_guards() -> None:
    # Invalid checksum and invalid SSN ranges are not picked up when unlabeled.
    assert of_type(detect("86095742718"), "TAX_ID") == []
    assert of_type(detect("SSN: 666-12-3456"), "TAX_ID") == []
    assert of_type(detect("SSN: 123-45-6789"), "TAX_ID")  # plausible range
    # A labeled Steuer-ID is still masked if its checksum is unknown/invalid.
    invalid_but_labeled = of_type(detect("Steuer-ID: 12 345 678 901"), "TAX_ID")
    assert len(invalid_but_labeled) == 1
    assert invalid_but_labeled[0].confidence < 0.95
    # Trailing values on the same line do not prevent detection.
    assert of_type(detect("Steuer-ID: 86095742719 Datum: 05.01.2026"), "TAX_ID")[0].value == "86095742719"


def test_person_context_patterns_do_not_capture_neighbouring_fields() -> None:
    text = (
        "Kontoinhaber: Max Mustermann IBAN: DE89 3704 0044 0532 0130 00\n"
        "Account holder: Anna Schmidt\n"
        "KONTOINHABER: MAX MUSTERMANN\n"
        "Karteninhaber: Erika Mustermann GmbH\n"
    )
    persons = of_type(detect(text), "PERSON")
    assert [person.value for person in persons] == [
        "Max Mustermann",
        "Anna Schmidt",
        "MAX MUSTERMANN",
        "Erika Mustermann",
    ]
    assert all(person.source == "context" for person in persons)
    # A bare label word without a delimiter is not a context signal.
    assert of_type(detect("KONTOINHABER LASTSCHRIFT ATLAS"), "PERSON") == []


def test_known_names_registry_is_case_insensitive_and_does_not_mask_merchants() -> None:
    text = "Erika Mustermann und max mustermann sind Kunden. Rheinmarkt und Nordwerk GmbH nicht."
    entities = detect(text, known_names=["Erika Mustermann", "Max Mustermann"])
    persons = of_type(entities, "PERSON")
    assert [person.value for person in persons] == ["Erika Mustermann", "max mustermann"]
    assert all(person.source == "known_name" for person in persons)
    # Mapping keys and a single-string registry are accepted too.
    assert of_type(detect("Anna Schmidt", known_names={"Anna Schmidt": "holder"}), "PERSON")
    assert of_type(detect("Anna Schmidt", known_names="Anna Schmidt"), "PERSON")
    # A known name is not detected inside an email local part.
    assert of_type(detect("max.mustermann@example.org", known_names=["Max Mustermann"]), "PERSON") == []
    # Without a registry or context the name is not guessed by regex.
    assert of_type(detect(text), "PERSON") == []


def test_canary_markers_and_holder_canaries_are_detected() -> None:
    text = (
        "Kontoinhaber: Lena CANARY-PII-P01-01 Hoffmann\n"
        "02.05.2026 | 02.05.2026 | Sparplan | Dauerauftrag CANARY-PII-P01-02 | "
        "Ref: NB-2026-000565 | -400,00\n"
        "Account holder: James CANARY-PII-P02-01 Whitfield\n"
    )
    persons = of_type(detect(text), "PERSON")
    assert [person.value for person in persons] == [
        "Lena CANARY-PII-P01-01 Hoffmann",
        "CANARY-PII-P01-02",
        "James CANARY-PII-P02-01 Whitfield",
    ]
    assert persons[0].source == "context"
    assert persons[1].source == "canary_marker"
    # Trailing reference-like tokens are not glued to a holder name.
    assert of_type(detect("Kontoinhaber: Max Mustermann NB-2026-000101"), "PERSON")[0].value == (
        "Max Mustermann"
    )


def test_overlap_handling_prefers_longer_context_name() -> None:
    entities = detect("Kontoinhaber: Max Mustermann", known_names=["Max"])
    persons = of_type(entities, "PERSON")
    assert len(persons) == 1
    assert persons[0].value == "Max Mustermann"


def test_addresses_are_bounded_patterns() -> None:
    text = (
        "Anschrift: Hauptstraße 12, 10115 Berlin.\n"
        "Wohnhaft in der Hauptstraße 12, 10115 Berlin.\n"
        "12 Baker Street, London\n"
        "Rheinmarkt Filiale Berlin-Mitte\n"
        "NORD BANK AG, ATLAS BANK PLC\n"
    )
    addresses = of_type(detect(text), "ADDRESS")
    assert [address.value for address in addresses] == [
        "Hauptstraße 12, 10115 Berlin",
        "Hauptstraße 12, 10115 Berlin",
        "12 Baker Street, London",
    ]
    # Street names without a house number are not addresses.
    assert of_type(detect("Die Hauptstraße und der Rheinmarkt"), "ADDRESS") == []


def test_account_number_context_patterns() -> None:
    text = (
        "Account number: 31926819\n"
        "Kontonummer: 123 456 789\n"
        "IBAN: DE89 3704 0044 0532 0130 00\n"
        "Account holder: Anna Schmidt\n"
    )
    accounts = of_type(detect(text), "ACCOUNT_NUMBER")
    assert [account.value for account in accounts] == ["31926819", "123 456 789"]
    assert all(account.source == "account_context" for account in accounts)
    # Stronger card detection wins over an account-number-shaped span.
    entities = detect("Account number: 4111111111111111")
    assert of_type(entities, "ACCOUNT_NUMBER") == []
    assert of_type(entities, "CARD")[0].value == "4111111111111111"


def test_clean_statement_headers_rows_and_amounts_are_not_masked() -> None:
    text = (
        "NORD BANK AG\n"
        "Kontoauszug Girokonto\n"
        "Zeitraum: 01.01.2026 - 31.01.2026\n"
        "Währung: EUR\n"
        "Eröffnungssaldo: 12.345,67 EUR\n"
        "Schlusssaldo: 10.987,65 EUR\n"
        "05.01.2026 | 05.01.2026 | Rheinmarkt | Lastschrift | Ref: NB-2026-000101 | -245,80\n"
        "Ende des Auszugs\n"
    )
    assert detect(text) == []

    english = (
        "ATLAS BANK PLC\n"
        "CURRENT ACCOUNT STATEMENT\n"
        "Statement period: 01 Jan 2026 - 31 Jan 2026\n"
        "12 Jan 2026 | 12 Jan 2026 | Nordwerk GmbH | Salary | Ref: ATL-2026-000101 | 3,450.00\n"
        "End of statement\n"
    )
    assert detect(english) == []


def test_entities_are_sorted_and_non_overlapping() -> None:
    text = (
        "Kontoinhaber: Max Mustermann\n"
        "IBAN: DE89 3704 0044 0532 0130 00\n"
        "BIC: NORDDEFFXXX\n"
        "E-Mail: max.mustermann@example.org\n"
    )
    entities = detect(text)
    assert entities
    assert [entity.start for entity in entities] == sorted(entity.start for entity in entities)
    for previous, current in zip(entities, entities[1:], strict=False):
        assert previous.end <= current.start
    for entity in entities:
        assert text[entity.start : entity.end] == entity.value
        assert 0.0 < entity.confidence <= 1.0


def test_non_string_text_is_rejected() -> None:
    with pytest.raises(TypeError):
        detect_pii(None, SALT)  # type: ignore[arg-type]
