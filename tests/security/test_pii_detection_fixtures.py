"""rc.3 adversarial PII fixtures and account-number canary coverage."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pvcfo.masking.detectors import detect_pii
from pvcfo.masking.masking import mask_text

pytestmark = pytest.mark.security

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "datasets/synthetic/adversarial/pii_detection_cases.jsonl"
CORPUS = ROOT / "datasets/synthetic/corpus_v1"
SALT = "rc3-pii-fixture-salt"


def _cases() -> list[dict]:
    return [json.loads(line) for line in FIXTURES.read_text(encoding="utf-8").splitlines() if line.strip()]


def _types(text: str) -> list[str]:
    return sorted({entity.entity_type for entity in detect_pii(text, SALT)})


def test_adversarial_fixture_detections_and_masking() -> None:
    cases = _cases()
    assert len(cases) >= 40
    failures = []
    for case in cases:
        expected = sorted(case["expected_types"])
        found = _types(case["text"])
        if found != expected:
            failures.append({"case_id": case["case_id"], "expected": expected, "found": found})
            continue
        masked = mask_text(case["text"], SALT).masked_text
        for entity in detect_pii(case["text"], SALT):
            assert entity.value not in masked, case["case_id"]
    assert failures == []


def test_non_pii_fixture_cases_have_no_false_positives() -> None:
    non_pii = [case for case in _cases() if not case["expected_types"]]
    assert non_pii
    false_positives = [
        {"case_id": case["case_id"], "detected": _types(case["text"])}
        for case in non_pii
        if _types(case["text"])
    ]
    assert false_positives == []


def test_all_frozen_corpus_account_number_canaries_detected_and_masked() -> None:
    accounts = json.loads((CORPUS / "accounts.json").read_text(encoding="utf-8"))["accounts"]
    numbers = [account["account_number"] for account in accounts if account.get("account_number")]
    assert len(numbers) == 45
    for number in numbers:
        for text in (number, f"Account number: {number}"):
            found = detect_pii(text, SALT)
            assert any(entity.entity_type == "ACCOUNT_NUMBER" for entity in found), number
            masked = mask_text(text, SALT).masked_text
            assert number not in masked


def test_standalone_account_number_false_positive_guards() -> None:
    clean = [
        "Datum 05.01.2026 Betrag 1.234,56 EUR",
        "Ref: 12345678",
        "Rechnung 12345678",
        "Order number 12345678",
        "12345678 EUR",
        "12.345.678",
        "20260105",
        "05012026",
        "Ref: NB-2026-000101 | -245,80",
        "Ref 1234567812345670",
        "13597171/16180228",
        "13597171 / 16180228",
        '"quantity_scaled":45000000',
        '{"x":12345678}',
        '[45000000,1]',
    ]
    for text in clean:
        assert detect_pii(text, SALT) == [], text
    # A valid IBAN keeps precedence and is never split into an account number.
    found = detect_pii("IBAN: DE89 3704 0044 0532 0130 00", SALT)
    assert [entity.entity_type for entity in found] == ["IBAN"]
    # Card detection still wins over an account-number-shaped span.
    found = detect_pii("Account number: 4111111111111111", SALT)
    assert [entity.entity_type for entity in found] == ["CARD"]
