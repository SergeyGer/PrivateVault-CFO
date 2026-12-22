"""Tests for the local FastAPI masking service (auth, mask/extract/detokenize)."""

from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from pvcfo.config import reload_settings
from pvcfo.masking.api import app

API_TOKEN = "unit-service-token"
SALT = "unit-masking-salt"
SPACED_IBAN = "DE89 3704 0044 0532 0130 00"
COMPACT_IBAN = "DE89370400440532013000"
SYNTHETIC_IBAN = "DE70 5001 0517 1234 5678 90"
AUTH = {"X-Service-Token": API_TOKEN}
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def api_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("PVC_FO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("PVC_FO_API_TOKEN", API_TOKEN)
    monkeypatch.setenv("PVC_FO_MASKING_SALT", SALT)
    monkeypatch.setenv("PVC_FO_ENCRYPTION_KEY", "unit-encryption-key")
    monkeypatch.setenv("PVC_FO_TOKEN_MAP_TTL_MINUTES", "15")
    monkeypatch.setenv("PVC_FO_IMPORT_MAX_PAGES", "100")
    monkeypatch.setenv("PVC_FO_IMPORT_MAX_MB", "20")
    monkeypatch.setenv("PVC_FO_OCR_LANGUAGE", "eng+deu")
    reload_settings()
    yield data_dir
    monkeypatch.undo()
    reload_settings()


@pytest.fixture
def client(api_env):
    return TestClient(app)


def _pdf_bytes(pages: list[list[str]]) -> bytes:
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=595, height=842)
        y = 72
        for line in lines:
            page.insert_text((50, y), line, fontsize=11)
            y += 20
    data = doc.tobytes()
    doc.close()
    return data


def _statement_pdf_bytes() -> bytes:
    return _pdf_bytes(
        [
            [
                "NORD BANK AG",
                "Kontoauszug Girokonto",
                "Kontoinhaber: Max Mustermann",
                f"IBAN: {SYNTHETIC_IBAN}",
                "BIC: NORDDEFFXXX",
                "Zeitraum: 01.01.2026 - 31.01.2026",
                "Eröffnungssaldo: 12.345,67 EUR",
                "Schlusssaldo: 10.987,65 EUR",
                "05.01.2026 | 05.01.2026 | Rheinmarkt | Lastschrift | Ref: NB-2026-000101 | -245,80",
                "Ende des Auszugs",
            ]
        ]
    )


def _unsafe_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Statement text that is long enough for extraction.", fontsize=11)
    doc.xref_set_key(
        doc.pdf_catalog(), "OpenAction", "<< /S /JavaScript /JS (app.alert\\(1\\)) >>"
    )
    data = doc.tobytes()
    doc.close()
    return data


def _receipt_png_bytes() -> bytes:
    font = ImageFont.truetype(FONT_PATH, 30)
    image = Image.new("L", (900, 460), "white")
    draw = ImageDraw.Draw(image)
    y = 20
    for line in [
        "RHEINMARKT",
        "Filiale Berlin-Mitte",
        "Datum: 05.01.2026 14:32",
        "Beleg-Nr: R-2026-000101",
        "SUMME: 24,50 EUR",
    ]:
        draw.text((30, y), line, font=font, fill="black")
        y += 78
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_health_live_requires_no_auth(client) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "masking-api"


def test_v1_endpoints_require_valid_service_token(client) -> None:
    secret_text = "Kontoinhaber: Max Mustermann\nIBAN: DE89 3704 0044 0532 0130 00"
    mask_body = {"text": secret_text}

    response = client.post("/v1/mask", json=mask_body)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"
    assert "Max Mustermann" not in response.text

    response = client.post("/v1/mask", json=mask_body, headers={"X-Service-Token": "wrong"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post("/v1/detokenize", json={"token": "[IBAN_ABCDEFGHIJ]"})
    assert response.status_code == 401
    response = client.post("/v1/detokenize", json={"token": "[IBAN_ABCDEFGHIJ]"}, headers={"X-Service-Token": "wrong"})
    assert response.status_code == 401

    response = client.post(
        "/v1/extract",
        files={"file": ("statement.pdf", _statement_pdf_bytes(), "application/pdf")},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_mask_and_detokenize_roundtrip(client, api_env) -> None:
    text = (
        "NORD BANK AG\n"
        "Kontoauszug Girokonto\n"
        "Kontoinhaber: Max Mustermann\n"
        f"IBAN: {SYNTHETIC_IBAN}\n"
        "BIC: NORDDEFFXXX\n"
        "Kontonummer: 123 456 789\n"
        "Erika Mustermann\n"
        "05.01.2026 | 05.01.2026 | Rheinmarkt | Lastschrift | Ref: NB-2026-000101 | -245,80\n"
    )
    payload = {"text": text, "known_names": ["Erika Mustermann"]}
    response = client.post("/v1/mask", json=payload, headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"masked_text", "entities", "summary", "tokens"}
    assert body["tokens"] == [
        entity["token"] for entity in body["entities"]
    ]
    assert body["summary"] == {
        "IBAN": 1,
        "SWIFT": 1,
        "PERSON": 2,
        "ACCOUNT": 1,
        "total": 5,
    }
    masked_text = body["masked_text"]
    for raw in [
        "Max Mustermann",
        "Erika Mustermann",
        SYNTHETIC_IBAN,
        "NORDDEFFXXX",
        "123 456 789",
    ]:
        assert raw not in masked_text
    assert "Rheinmarkt" in masked_text and "-245,80" in masked_text
    assert "NB-2026-000101" in masked_text

    for entity in body["entities"]:
        assert "value" not in entity
        assert entity["token"] in masked_text
        assert entity["start"] < entity["end"]
    assert "Max Mustermann" not in json.dumps(body)

    iban_entity = next(entity for entity in body["entities"] if entity["entity_type"] == "IBAN")
    response = client.post(
        "/v1/detokenize", json={"token": iban_entity["token"]}, headers=AUTH
    )
    assert response.status_code == 200
    detokenized = response.json()
    assert detokenized["token"] == iban_entity["token"]
    assert detokenized["entity_type"] == "IBAN"
    assert detokenized["value"] == SYNTHETIC_IBAN
    assert detokenized["expires_at"].endswith("+00:00")

    unknown = client.post("/v1/detokenize", json={"token": "[IBAN_NOTAREALTOKEN]"}, headers=AUTH)
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "NOT_FOUND"

    # Tokens are stable across requests/formatting variants.
    formatted = client.post(
        "/v1/mask",
        json={"text": f"IBAN: {SYNTHETIC_IBAN.replace(' ', '')}"},
        headers=AUTH,
    )
    assert formatted.status_code == 200
    assert formatted.json()["entities"][0]["token"] == iban_entity["token"]

    # The vault lives under the configured data dir and stores ciphertext only.
    vault_path = api_env / "token_vault.db"
    assert vault_path.exists()
    raw_db = vault_path.read_bytes()
    assert b"Max Mustermann" not in raw_db
    assert b"Erika Mustermann" not in raw_db
    assert SYNTHETIC_IBAN.encode() not in raw_db


def test_extract_text_pdf_returns_raw_and_masked_text(client, api_env) -> None:
    response = client.post(
        "/v1/extract",
        files={"file": ("statement.pdf", _statement_pdf_bytes(), "application/pdf")},
        data={"ocr": "false", "max_pages": "100"},
        headers=AUTH,
    )
    assert response.status_code == 200
    body = response.json()

    # Extraction output fields (raw, local-only response) ...
    assert body["safe"] is True
    assert body["encrypted"] is False
    assert body["safety_flags"] == []
    assert body["ocr_used"] is False
    assert body["page_count"] == 1
    assert body["pages"][0]["page"] == 1
    assert body["pages"][0]["method"] == "text"
    assert body["pages"][0]["confidence"] == 1.0
    assert "Kontoinhaber: Max Mustermann" in body["text"]
    assert SYNTHETIC_IBAN in body["text"]

    # ... plus the masked representation.
    masked_text = body["masked_text"]
    assert "Max Mustermann" not in masked_text
    assert SYNTHETIC_IBAN not in masked_text
    assert "NORDDEFFXXX" not in masked_text
    assert "Rheinmarkt" in masked_text
    assert "-245,80" in masked_text
    assert "NB-2026-000101" in masked_text
    assert "05.01.2026" in masked_text
    assert body["masked_pages"][0]["page"] == 1
    assert "Max Mustermann" not in body["masked_pages"][0]["text"]
    assert SYNTHETIC_IBAN not in body["masked_pages"][0]["text"]
    assert body["summary"] == {"IBAN": 1, "SWIFT": 1, "PERSON": 1, "total": 3}
    for entity in body["entities"]:
        assert "value" not in entity
    assert "Max Mustermann" not in json.dumps(body["entities"])

    # Extracted tokens are resolvable through the local vault.
    iban_entity = next(entity for entity in body["entities"] if entity["entity_type"] == "IBAN")
    detokenized = client.post(
        "/v1/detokenize", json={"token": iban_entity["token"]}, headers=AUTH
    )
    assert detokenized.status_code == 200
    assert detokenized.json()["value"] == SYNTHETIC_IBAN
    assert (api_env / "token_vault.db").exists()

    # The client-provided Content-Type is ignored: magic bytes decide.
    spoofed = client.post(
        "/v1/extract",
        files={"file": ("statement.pdf", _statement_pdf_bytes(), "image/png")},
        data={"ocr": "false"},
        headers=AUTH,
    )
    assert spoofed.status_code == 200
    assert spoofed.json()["page_count"] == 1


def test_extract_png_receipt_uses_ocr(client) -> None:
    response = client.post(
        "/v1/extract",
        files={"file": ("receipt.png", _receipt_png_bytes(), "image/png")},
        headers=AUTH,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["safe"] is True
    assert body["ocr_used"] is True
    assert body["page_count"] == 1
    assert body["pages"][0]["method"] == "ocr"
    assert body["pages"][0]["confidence"] > 0.85
    assert "RHEINMARKT" in body["text"]
    assert "SUMME" in body["text"] and "24,50" in body["text"]
    assert "RHEINMARKT" in body["masked_text"]
    assert body["summary"]["total"] == 0


def test_extract_rejects_malformed_and_reports_unsafe_pdf(client) -> None:
    malformed = client.post(
        "/v1/extract",
        files={"file": ("broken.pdf", b"%PDF-1.4\nnot really a pdf\n", "application/pdf")},
        headers=AUTH,
    )
    assert malformed.status_code == 422
    assert malformed.json()["error"]["code"] == "IMPORT_MALFORMED"

    garbage = client.post(
        "/v1/extract",
        files={"file": ("notes.pdf", b"just some text", "application/pdf")},
        headers=AUTH,
    )
    assert garbage.status_code == 422
    assert garbage.json()["error"]["code"] == "IMPORT_INVALID_FILE"

    empty = client.post(
        "/v1/extract",
        files={"file": ("empty.pdf", b"", "application/pdf")},
        headers=AUTH,
    )
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "IMPORT_MALFORMED"

    unsafe = client.post(
        "/v1/extract",
        files={"file": ("unsafe.pdf", _unsafe_pdf_bytes(), "application/pdf")},
        data={"ocr": "false"},
        headers=AUTH,
    )
    assert unsafe.status_code == 200
    body = unsafe.json()
    assert body["safe"] is False
    assert "/JavaScript" in body["safety_flags"]
    assert body["pages"] == []
    assert body["text"] == ""
    assert body["masked_text"] == ""
    assert body["entities"] == []


def test_extract_enforces_page_limit(client) -> None:
    two_pages = _pdf_bytes(
        [
            ["NORD BANK AG", "Kontoauszug Girokonto", "Page one with enough text to be extracted."],
            ["NORD BANK AG", "Kontoauszug Girokonto", "Page two with enough text to be extracted."],
        ]
    )
    response = client.post(
        "/v1/extract",
        files={"file": ("two.pdf", two_pages, "application/pdf")},
        data={"ocr": "false", "max_pages": "1"},
        headers=AUTH,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "IMPORT_TOO_MANY_PAGES"

    response = client.post(
        "/v1/extract",
        files={"file": ("two.pdf", two_pages, "application/pdf")},
        data={"ocr": "false", "max_pages": "0"},
        headers=AUTH,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_v1_validation_errors_do_not_echo_request_body(client) -> None:
    response = client.post("/v1/mask", json={"text": None}, headers=AUTH)
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "detail" not in body
    assert "Max Mustermann" not in response.text


def test_services_entrypoint_reexports_app() -> None:
    script = REPO_ROOT / "services" / "masking-api" / "main.py"
    spec = importlib.util.spec_from_file_location("masking_api_service_main_test", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.app is app
    assert callable(module.main)
