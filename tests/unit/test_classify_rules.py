"""Unit tests for deterministic transaction classification and local LLM hooks."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from pvcfo.config import get_settings
from pvcfo.core.categories import TAXONOMY_VERSION
from pvcfo.rag import classify as classify_module
from pvcfo.rag.classify import (
    LLM_MIN_CONFIDENCE,
    MERCHANT_RULE_CONFIDENCE,
    PATTERN_RULE_CONFIDENCE,
    RULE_MODEL_ID,
    Classification,
    OllamaClient,
    classify_rows,
    classify_transaction,
)


def _settings(**updates):
    base = get_settings()
    values = {
        "local_llm_provider": "none",
        "local_llm_model": "test-llm",
        "local_llm_base_url": "http://127.0.0.1:11434",
        "local_llm_timeout_seconds": 3.0,
        "masking_salt": "classify-test-salt",
        "embedding_provider": "hashing",
    }
    values.update(updates)
    return base.model_copy(update=values)


@pytest.mark.parametrize(
    ("counterparty", "description", "category"),
    [
        ("Rheinmarkt", "Lastschrift", "groceries"),
        ("Nordwerk GmbH", "Salary January", "salary"),
        ("Wohnbau AG", "Monthly rent", "housing"),
        ("Sparplan", "", "transfer"),
        ("Kreditkarte", "Settlement", "transfer"),
        ("Kontofuehrung", "", "fees"),
        ("Stadtwerke Energie", "Abschlag", "utilities"),
        ("Rheinmarkt Filiale", "Wocheneinkauf", "groceries"),
    ],
)
def test_catalogue_merchants_use_catalog_category_with_rule_confidence(
    counterparty, description, category
):
    result = classify_transaction(counterparty, description, settings=_settings())
    assert result.category == category
    assert result.confidence == MERCHANT_RULE_CONFIDENCE
    assert result.confidence == 0.95
    assert result.source == "rule"
    assert result.model_id == RULE_MODEL_ID
    assert result.taxonomy_version == TAXONOMY_VERSION
    assert result.reason.startswith("merchant_catalog:")


def test_known_merchant_in_description_is_detected_when_counterparty_unknown():
    result = classify_transaction("Unbekannter Händler", "Einkauf Rheinmarkt", settings=_settings())
    assert result.category == "groceries"
    assert result.confidence == 0.95


@pytest.mark.parametrize(
    ("counterparty", "description", "category", "reason_part"),
    [
        ("Max Mustermann", "Überweisung an Erika Beispiel", "transfer", "pattern:transfer"),
        ("", "monatlicher Transfer auf Sparkonto", "transfer", "pattern:transfer"),
        ("Arbeitgeber X", "Gehalt Januar", "salary", "pattern:income:salary"),
        ("Bank", "Kontogebühr", "fees", "pattern:fee"),
        ("", "Zinsen Gutschrift", "interest", "pattern:income:interest"),
        ("", "Lohnzahlung", "salary", "pattern:income:salary"),
        ("", "Honorar Beratung", "freelance", "pattern:income:freelance"),
    ],
)
def test_generic_fee_income_and_transfer_patterns(counterparty, description, category, reason_part):
    result = classify_transaction(counterparty, description, settings=_settings())
    assert result.category == category
    assert result.confidence == PATTERN_RULE_CONFIDENCE
    assert result.source == "rule"
    assert reason_part in result.reason


def test_income_and_fee_patterns_take_precedence_over_transfer_words():
    salary = classify_transaction("", "Gehalt per Überweisung", settings=_settings())
    assert salary.category == "salary"
    fee = classify_transaction("", "Depotgebühr", settings=_settings())
    assert fee.category == "fees"


@pytest.mark.parametrize(
    ("counterparty", "description"),
    [
        (None, None),
        ("", ""),
        ("Bäckerei Muster", "Brötchen und Kaffee"),
        ("Unbekannter Empfänger", "Sonstige Buchung"),
    ],
)
def test_unknown_transactions_are_uncategorized_never_guessed(counterparty, description):
    result = classify_transaction(counterparty, description, settings=_settings())
    assert result.category == "uncategorized"
    assert result.confidence == 0.0
    assert result.source == "rule"
    assert result.model_id == RULE_MODEL_ID
    assert result.taxonomy_version == TAXONOMY_VERSION
    assert result.reason


def test_amounts_and_currency_are_ignored():
    base = classify_transaction("Unbekannter Händler", "Sonstige Buchung", settings=_settings())
    for amount in (-10_000_000, -1, 0, 1, 10_000_000):
        result = classify_transaction(
            "Unbekannter Händler",
            "Sonstige Buchung",
            amount_minor=amount,
            currency="USD",
            settings=_settings(),
        )
        assert result == base
        assert result.category == "uncategorized"
    # Even a known merchant's classification is independent of amount/currency.
    known_a = classify_transaction("Rheinmarkt", "", amount_minor=-1, currency="USD", settings=_settings())
    known_b = classify_transaction("Rheinmarkt", "", amount_minor=99999999, currency="EUR", settings=_settings())
    assert known_a == known_b


def test_default_configuration_makes_no_network_calls(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("network call should not happen when local_llm_provider is none")

    monkeypatch.setattr(classify_module.httpx, "post", fail)
    result = classify_transaction("Unbekannt", "Kram", settings=_settings(local_llm_provider="none"))
    assert result.category == "uncategorized"
    # Rules still work without any LLM/network access.
    assert classify_transaction("Rheinmarkt", "Lastschrift", settings=_settings()).category == "groceries"


def test_rules_win_even_when_ollama_is_enabled():
    class NoCallClient:
        model = "fake"

        def classify(self, *args, **kwargs):
            raise AssertionError("LLM should only be called for unmatched transactions")

    result = classify_transaction(
        "Rheinmarkt",
        "Lastschrift",
        settings=_settings(local_llm_provider="ollama"),
        llm_client=NoCallClient(),
    )
    assert result.category == "groceries"
    assert result.source == "rule"


class _FakeClient:
    def __init__(self, payload):
        self.payload = payload
        self.model = "fake-local-model"
        self.calls = []

    def classify(self, counterparty, description, categories):
        self.calls.append((counterparty, description, list(categories)))
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def test_optional_ollama_result_is_validated_and_masked():
    settings = _settings(local_llm_provider="ollama")
    fake = _FakeClient({"category": "groceries", "confidence": 0.91})
    result = classify_transaction(
        "Unbekannter Händler",
        "mail max@example.com IBAN DE89 3704 0044 0532 0130 00",
        settings=settings,
        llm_client=fake,
    )
    assert isinstance(result, Classification)
    assert result.category == "groceries"
    assert result.confidence == 0.91
    assert result.source == "llm"
    assert result.model_id == "fake-local-model"
    assert result.taxonomy_version == TAXONOMY_VERSION
    assert result.reason == "llm"
    sent_counterparty, sent_description, categories = fake.calls[0]
    assert "max@example.com" not in sent_description
    assert "DE89 3704" not in sent_description
    assert "[EMAIL_" in sent_description
    assert "[IBAN_" in sent_description
    assert "uncategorized" in categories
    assert "opening_balance" not in categories


@pytest.mark.parametrize(
    ("payload", "category", "confidence", "reason_part"),
    [
        ({"category": "groceries", "confidence": LLM_MIN_CONFIDENCE - 0.01}, "uncategorized", 0.0, "low_confidence"),
        ({"category": "groceries", "confidence": 0.0}, "uncategorized", 0.0, "low_confidence"),
        ({"category": "not_a_category", "confidence": 0.99}, "uncategorized", 0.0, "invalid_category"),
        ({"category": "opening_balance", "confidence": 0.99}, "uncategorized", 0.0, "invalid_category"),
        ({"category": "groceries", "confidence": 5.0}, "groceries", 1.0, "llm"),
        ({"category": "groceries", "confidence": 1.2}, "groceries", 1.0, "llm"),
        ({"category": "groceries", "confidence": -1}, "uncategorized", 0.0, "low_confidence"),
        ({"category": "uncategorized", "confidence": 0.99}, "uncategorized", 0.0, "llm_uncategorized"),
        ({"category": "GROCERIES", "confidence": "0.8"}, "groceries", 0.8, "llm"),
    ],
)
def test_llm_output_validation_clamping_and_low_confidence(
    payload, category, confidence, reason_part
):
    settings = _settings(local_llm_provider="ollama")
    result = classify_transaction(
        "Unbekannt", "Kram", settings=settings, llm_client=_FakeClient(payload)
    )
    assert result.category == category
    assert result.confidence == confidence
    assert result.source == "llm"
    assert reason_part in result.reason


def test_llm_failure_falls_back_to_uncategorized():
    settings = _settings(local_llm_provider="ollama")
    for payload in (
        RuntimeError("ollama down"),
        {"foo": "bar"},
        "not json",
        {"category": "groceries", "confidence": "not-a-number"},
    ):
        result = classify_transaction(
            "Unbekannt", "Kram", settings=settings, llm_client=_FakeClient(payload)
        )
        assert result.category == "uncategorized"
        assert result.confidence == 0.0


def test_llm_client_with_only_chat_method_is_supported():
    class ChatOnly:
        model = "chat-model"

        def __init__(self):
            self.messages = None

        def chat(self, messages):
            self.messages = messages
            return "```json\n{\"category\": \"dining\", \"confidence\": 0.8}\n```"

    fake = ChatOnly()
    settings = _settings(local_llm_provider="ollama")
    result = classify_transaction("Unbekannt", "Kram", settings=settings, llm_client=fake)
    assert result.category == "dining"
    assert result.confidence == 0.8
    assert result.source == "llm"
    assert result.model_id == "chat-model"
    assert fake.messages and fake.messages[0]["role"] == "system"


def test_ollama_client_can_be_monkeypatched(monkeypatch):
    class PatchedClient:
        model = "patched-model"

        def __init__(self, settings=None, **kwargs):
            pass

        def classify(self, counterparty, description, categories):
            return {"category": "shopping", "confidence": 0.75}

    monkeypatch.setattr(classify_module, "OllamaClient", PatchedClient)
    result = classify_transaction(
        "Unbekannt", "Kram", settings=_settings(local_llm_provider="ollama")
    )
    assert result.category == "shopping"
    assert result.confidence == 0.75
    assert result.source == "llm"
    assert result.model_id == "patched-model"


def test_llm_client_is_ignored_when_provider_is_none():
    class ShouldNotCall:
        def classify(self, *args, **kwargs):
            raise AssertionError("LLM must not be used when local_llm_provider is none")

    result = classify_transaction(
        "Unbekannt",
        "Kram",
        settings=_settings(local_llm_provider="none"),
        llm_client=ShouldNotCall(),
    )
    assert result.category == "uncategorized"
    assert result.source == "rule"


def test_ollama_client_posts_to_local_chat_endpoint_and_parses_json(monkeypatch):
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"message": {"content": json.dumps({"category": "dining", "confidence": 0.88})}}

    def fake_post(url, json=None, timeout=None):
        calls.append({"url": url, "json": json, "timeout": timeout})
        return Response()

    monkeypatch.setattr(classify_module.httpx, "post", fake_post)
    settings = _settings(local_llm_provider="ollama", local_llm_model="qwen-test")
    client = OllamaClient(settings)
    payload = client.classify("Unbekannt", "Kram")
    assert payload == {"category": "dining", "confidence": 0.88}
    call = calls[0]
    assert call["url"] == "http://127.0.0.1:11434/api/chat"
    assert call["json"]["model"] == "qwen-test"
    assert call["json"]["stream"] is False
    assert call["json"]["format"] == "json"
    assert call["json"]["options"] == {"temperature": 0}
    assert call["json"]["messages"][0]["role"] == "system"
    assert "allowed_categories" in call["json"]["messages"][1]["content"]


def test_classify_rows_accepts_mappings_and_objects_without_mutating():
    rows = [
        {"counterparty": "Rheinmarkt", "description": "Lastschrift", "amount_minor": -100},
        SimpleNamespace(counterparty="Unbekannt", description="Sonstige Buchung", amount_minor=50),
        SimpleNamespace(counterparty_name="Nordwerk GmbH", description="Salary", amount_minor=410000),
    ]
    original = dict(rows[0])
    results = classify_rows(rows, settings=_settings())
    assert [r.category for r in results] == ["groceries", "uncategorized", "salary"]
    assert all(isinstance(r, Classification) for r in results)
    assert rows[0] == original
    by_key = classify_rows(rows, settings=_settings(), as_dicts=True)
    assert [r["category"] for r in by_key] == ["groceries", "uncategorized", "salary"]
    assert results[0]["category"] == "groceries"
    assert results[0].label == "Groceries"
