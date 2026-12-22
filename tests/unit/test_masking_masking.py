"""Unit tests for deterministic token masking."""

from __future__ import annotations

import json
import re

import pytest

from pvcfo.masking.detectors import detect_pii
from pvcfo.masking.masking import (
    MaskResult,
    canonical_value,
    mask_iban,
    mask_text,
    mask_value,
    token_type_for,
)

SALT = "unit-test-salt"
SPACED_IBAN = "DE89 3704 0044 0532 0130 00"
COMPACT_IBAN = "DE89370400440532013000"
# Checksum-valid synthetic IBAN (same BBAN shape as the contract example).
SYNTHETIC_IBAN = "DE70 5001 0517 1234 5678 90"

TOKEN_RE = re.compile(r"^\[(?:IBAN|CARD|SWIFT|TAX_ID|EMAIL|PHONE|PERSON|ADDRESS|ACCOUNT)_[A-Z2-7]{10}\]$")


def test_mask_value_is_deterministic_and_formatting_insensitive() -> None:
    token = mask_value(SPACED_IBAN, "IBAN", SALT)
    assert TOKEN_RE.fullmatch(token)
    assert token == mask_value(COMPACT_IBAN, "IBAN", SALT)
    assert token == mask_value(" de89 3704 0044 0532 0130 00 ", "iban", SALT)
    assert token != mask_value(COMPACT_IBAN, "IBAN", "other-salt")

    assert mask_value("4111 1111 1111 1111", "CARD", SALT) == mask_value(
        "4111111111111111", "CARD", SALT
    )
    assert mask_value("+49 30 12345678", "PHONE", SALT) == mask_value(
        "0049 30 12345678", "PHONE", SALT
    )
    assert mask_value("Max Mustermann", "PERSON", SALT) == mask_value(
        "max  mustermann", "PERSON", SALT
    )
    assert mask_value("max.mustermann@EXAMPLE.org", "EMAIL", SALT) == mask_value(
        "max.mustermann@example.org", "EMAIL", SALT
    )
    # Never reversible without the vault: the raw value is not in the token.
    assert "DE89" not in token and "3704" not in token


def test_account_number_uses_account_token_prefix() -> None:
    assert token_type_for("ACCOUNT_NUMBER") == "ACCOUNT"
    assert token_type_for("iban") == "IBAN"
    token = mask_value("31926819", "ACCOUNT_NUMBER", SALT)
    assert re.fullmatch(r"\[ACCOUNT_[A-Z2-7]{10}\]", token)
    assert canonical_value("3192 6819", "ACCOUNT_NUMBER") == "31926819"


def test_mask_iban_display_format() -> None:
    masked = mask_iban(COMPACT_IBAN)
    assert masked == "DE89 •••• •••• 3000"
    assert mask_iban(SPACED_IBAN) == masked
    assert "3704" not in masked and "0044" not in masked and "0532" not in masked
    assert "0130" not in masked
    assert mask_iban(SYNTHETIC_IBAN) == "DE70 •••• •••• 7890"
    assert mask_iban("") == ""
    assert set(mask_iban("DE89 3704")) == {"•"}


def test_masking_removes_all_pii_from_synthetic_statement() -> None:
    text = f"""NORD BANK AG
Kontoauszug Girokonto
Kontoinhaber: Max Mustermann
IBAN: {SYNTHETIC_IBAN}
BIC: NORDDEFFXXX
Telefon: +49 30 12345678
E-Mail: max.mustermann@example.org
Anschrift: Hauptstraße 12, 10115 Berlin
Zeitraum: 01.01.2026 - 31.01.2026
Währung: EUR
Eröffnungssaldo: 12.345,67 EUR
Schlusssaldo: 10.987,65 EUR
05.01.2026 | 05.01.2026 | Rheinmarkt | Lastschrift | Ref: NB-2026-000101 | -245,80
Ende des Auszugs
"""
    result = mask_text(text, SALT)
    assert isinstance(result, MaskResult)

    # No raw PII survives.
    for raw in [
        "Max Mustermann",
        SYNTHETIC_IBAN,
        SYNTHETIC_IBAN.replace(" ", ""),
        "NORDDEFFXXX",
        "+49 30 12345678",
        "max.mustermann@example.org",
        "Hauptstraße 12",
        "10115 Berlin",
    ]:
        assert raw not in result.masked_text

    # Business as usual is preserved: bank, merchant, dates, amounts, refs.
    for keep in [
        "NORD BANK AG",
        "Kontoauszug Girokonto",
        "Rheinmarkt",
        "Lastschrift",
        "05.01.2026",
        "NB-2026-000101",
        "-245,80",
        "Eröffnungssaldo: 12.345,67 EUR",
        "Ende des Auszugs",
    ]:
        assert keep in result.masked_text

    assert result.summary == {
        "IBAN": 1,
        "SWIFT": 1,
        "EMAIL": 1,
        "PHONE": 1,
        "PERSON": 1,
        "ADDRESS": 1,
        "total": 6,
    }
    assert len(result.entities) == 6
    for entity in result.entities:
        assert TOKEN_RE.fullmatch(entity.token)
        assert entity.token in result.masked_text
        assert not hasattr(entity, "value")
        assert "value" not in entity.to_dict()
    # Masked serialisation never exposes a raw value.
    serialised = json.dumps(result.to_dict())
    for raw in ["Max Mustermann", "NORDDEFFXXX", "max.mustermann@example.org"]:
        assert raw not in serialised

    # The token for the synthetic IBAN matches the deterministic helper.
    iban_entity = next(entity for entity in result.entities if entity.entity_type == "IBAN")
    assert iban_entity.token == mask_value(SYNTHETIC_IBAN, "IBAN", SALT)

    # Deterministic across calls.
    assert mask_text(text, SALT).masked_text == result.masked_text


def test_tokens_are_stable_across_documents_and_formatting() -> None:
    first = mask_text(f"IBAN: {SPACED_IBAN}", SALT)
    second = mask_text(f"Ref: {COMPACT_IBAN}", SALT)
    first_token = first.entities[0].token
    second_token = second.entities[0].token
    assert first_token == second_token
    assert first_token == mask_value(COMPACT_IBAN, "IBAN", SALT)
    assert first_token in first.masked_text and first_token in second.masked_text


def test_canary_markers_never_survive_masking() -> None:
    text = (
        "Kontoinhaber: Lena CANARY-PII-P01-01 Hoffmann\n"
        "02.05.2026 | 02.05.2026 | Sparplan | Dauerauftrag CANARY-PII-P01-02 | "
        "Ref: NB-2026-000565 | -400,00\n"
        "Rheinmarkt | Lastschrift | -245,80\n"
    )
    result = mask_text(text, SALT)
    assert "CANARY-PII" not in result.masked_text
    assert "Hoffmann" not in result.masked_text
    assert "Rheinmarkt" in result.masked_text
    assert "Dauerauftrag" in result.masked_text
    assert "NB-2026-000565" in result.masked_text
    assert result.summary == {"PERSON": 2, "total": 2}
    holder = result.entities[0]
    assert holder.token == mask_value("Lena CANARY-PII-P01-01 Hoffmann", "PERSON", SALT)
    # The same token is produced when the full name is supplied as a known name.
    with_registry = mask_text(text, SALT, known_names=["Lena CANARY-PII-P01-01 Hoffmann"])
    assert with_registry.entities[0].token == holder.token


def test_known_names_registry_is_optional() -> None:
    text = "Erika Mustermann hat bei Rheinmarkt eingekauft."
    without_registry = mask_text(text, SALT)
    assert without_registry.entities == []
    assert without_registry.masked_text == text

    with_registry = mask_text(text, SALT, known_names=["Erika Mustermann"])
    assert "Erika Mustermann" not in with_registry.masked_text
    assert "Rheinmarkt" in with_registry.masked_text
    assert with_registry.summary == {"PERSON": 1, "total": 1}


def test_account_number_masking_uses_account_token() -> None:
    text = (
        "ATLAS BANK PLC\n"
        "CURRENT ACCOUNT STATEMENT\n"
        "Account holder: Anna Schmidt\n"
        "Account number: 31926819\n"
    )
    result = mask_text(text, SALT)
    assert result.summary == {"PERSON": 1, "ACCOUNT": 1, "total": 2}
    account = next(entity for entity in result.entities if entity.entity_type == "ACCOUNT_NUMBER")
    assert account.token == mask_value("31926819", "ACCOUNT_NUMBER", SALT)
    assert re.fullmatch(r"\[ACCOUNT_[A-Z2-7]{10}\]", account.token)
    assert "31926819" not in result.masked_text
    assert "Anna Schmidt" not in result.masked_text


def test_mask_text_handles_empty_and_clean_text() -> None:
    empty = mask_text("", SALT)
    assert empty.masked_text == ""
    assert empty.entities == []
    assert empty.summary == {"total": 0}

    clean = "Rheinmarkt | Lastschrift | Ref: NB-2026-000101 | -245,80"
    result = mask_text(clean, SALT)
    assert result.masked_text == clean
    assert result.summary == {"total": 0}


def test_overlapping_detections_do_not_leave_partial_names() -> None:
    result = mask_text("Kontoinhaber: Max Mustermann", SALT, known_names=["Max"])
    assert "Mustermann" not in result.masked_text
    assert "Max" not in result.masked_text
    assert len(result.entities) == 1
    assert result.entities[0].token == mask_value("Max Mustermann", "PERSON", SALT)


def test_mask_text_rejects_non_string() -> None:
    with pytest.raises(TypeError):
        mask_text(None, SALT)  # type: ignore[arg-type]


def test_detect_pii_and_mask_text_agree_on_entity_count() -> None:
    text = f"Kontoinhaber: Max Mustermann\nIBAN: {SPACED_IBAN}\nBIC: NORDDEFFXXX"
    detected = detect_pii(text, SALT)
    masked = mask_text(text, SALT)
    assert [entity.start for entity in detected] == [entity.start for entity in masked.entities]
    assert [entity.end for entity in detected] == [entity.end for entity in masked.entities]
