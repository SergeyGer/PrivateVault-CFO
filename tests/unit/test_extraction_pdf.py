"""Unit tests for local PDF extraction, safety checks and PDF OCR."""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from pvcfo.config import reload_settings
from pvcfo.core.errors import (
    ImportEncryptedError,
    ImportInvalidFileError,
    ImportMalformedError,
    ImportTooManyPagesError,
    ImportUnsupportedError,
)
from pvcfo.masking import extract as extract_module
from pvcfo.masking.extract import (
    MIME_JPEG,
    MIME_PDF,
    MIME_PNG,
    detect_mime_type,
    extract_document,
    extract_pdf_pages,
    extract_pdf_text,
)

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
RECEIPT_LINES = [
    "RHEINMARKT",
    "Filiale Berlin-Mitte",
    "Datum: 05.01.2026 14:32",
    "Beleg-Nr: R-2026-000101",
    "SUMME: 24,50 EUR",
]
STATEMENT_LINES = [
    "NORD BANK AG",
    "Kontoauszug Girokonto",
    "Kontoinhaber: Max Mustermann",
    "IBAN: DE89 3704 0044 0532 0130 00",
    "BIC: NORDDEFFXXX",
    "Zeitraum: 01.01.2026 - 31.01.2026",
    "Eröffnungssaldo: 12.345,67 EUR",
    "Schlusssaldo: 10.987,65 EUR",
    "05.01.2026 | 05.01.2026 | Rheinmarkt | Lastschrift | Ref: NB-2026-000101 | -245,80",
    "Ende des Auszugs",
]


@pytest.fixture(autouse=True)
def _isolated_limits(tmp_path, monkeypatch):
    monkeypatch.setenv("PVC_FO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PVC_FO_IMPORT_MAX_MB", "20")
    monkeypatch.setenv("PVC_FO_IMPORT_MAX_PAGES", "100")
    reload_settings()
    yield
    monkeypatch.undo()
    reload_settings()


def _make_text_pdf(path: Path, pages: list[list[str]]) -> Path:
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=595, height=842)
        y = 72
        for line in lines:
            page.insert_text((50, y), line, fontsize=11)
            y += 20
    doc.save(path)
    doc.close()
    return path


def _receipt_png(lines: list[str] | None = None) -> bytes:
    font = ImageFont.truetype(FONT_PATH, 30)
    image = Image.new("L", (900, 460), "white")
    draw = ImageDraw.Draw(image)
    y = 20
    for line in lines or RECEIPT_LINES:
        draw.text((30, y), line, font=font, fill="black")
        y += 78
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _make_pdf_with_image(path: Path, png_bytes: bytes) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=700, height=400)
    page.insert_image(pymupdf.Rect(0, 0, 700, 400), stream=png_bytes)
    doc.save(path)
    doc.close()
    return path


def _make_mixed_pdf(path: Path, png_bytes: bytes) -> Path:
    doc = pymupdf.open()
    first = doc.new_page(width=595, height=842)
    y = 72
    for line in STATEMENT_LINES:
        first.insert_text((50, y), line, fontsize=11)
        y += 20
    second = doc.new_page(width=700, height=400)
    second.insert_text((20, 20), "Anlage 1", fontsize=11)
    second.insert_image(pymupdf.Rect(20, 40, 680, 360), stream=png_bytes)
    doc.save(path)
    doc.close()
    return path


def test_text_pdf_extraction_preserves_pages(tmp_path) -> None:
    page_two = [
        "ATLAS BANK PLC",
        "CURRENT ACCOUNT STATEMENT",
        "Account holder: Anna Schmidt",
        "Account number: 31926819",
        "12 Jan 2026 | 12 Jan 2026 | Nordwerk GmbH | Salary | Ref: ATL-2026-000101 | 3,450.00",
    ]
    path = _make_text_pdf(tmp_path / "statement.pdf", [STATEMENT_LINES, page_two])
    output = extract_document(path, MIME_PDF)

    assert output.safe is True
    assert output.encrypted is False
    assert output.ocr_used is False
    assert output.safety_flags == []
    assert output.warnings == []
    assert output.page_count == 2
    assert [page.page for page in output.pages] == [1, 2]
    assert all(page.method == "text" and page.confidence == 1.0 for page in output.pages)
    for line in STATEMENT_LINES:
        assert line in output.pages[0].text
    for line in page_two:
        assert line in output.pages[1].text
    assert "Kontoinhaber: Max Mustermann" in output.text
    assert "Account holder: Anna Schmidt" in output.text
    assert "Rheinmarkt" in output.text
    assert output.text == "\n".join(page.text for page in output.pages)

    # The small helper preserves the same page texts.
    assert extract_pdf_pages(path) == [page.text for page in output.pages]
    assert extract_pdf_text(path) == output.text


def test_short_text_page_triggers_ocr(monkeypatch, tmp_path) -> None:
    path = _make_text_pdf(tmp_path / "short.pdf", [["Hi"]])
    calls: list[str] = []

    def fake_ocr(image, language):
        calls.append(language)
        return "OCR RESULT LONGER THAN THE SHORT TEXT", 0.91

    monkeypatch.setattr(extract_module, "_ocr_image", fake_ocr)
    output = extract_document(path, MIME_PDF, ocr_language="eng+deu")
    assert calls == ["eng+deu"]
    assert output.ocr_used is True
    assert output.page_count == 1
    assert output.pages[0].method == "ocr"
    assert output.pages[0].confidence == 0.91
    assert output.pages[0].text == "OCR RESULT LONGER THAN THE SHORT TEXT"
    assert output.text == "OCR RESULT LONGER THAN THE SHORT TEXT"
    assert output.warnings == []
    assert output.safe is True


def test_pdf_with_enough_text_does_not_call_ocr(monkeypatch, tmp_path) -> None:
    path = _make_text_pdf(tmp_path / "text.pdf", [STATEMENT_LINES])

    def fail_ocr(*_args, **_kwargs):
        raise AssertionError("OCR must not be called for a text page")

    monkeypatch.setattr(extract_module, "_ocr_image", fail_ocr)
    output = extract_document(path, MIME_PDF)
    assert output.ocr_used is False
    assert output.pages[0].method == "text"


def test_image_only_pdf_uses_ocr(tmp_path) -> None:
    path = _make_pdf_with_image(tmp_path / "scan.pdf", _receipt_png())
    output = extract_document(path, MIME_PDF)
    assert output.safe is True
    assert output.page_count == 1
    assert output.ocr_used is True
    page = output.pages[0]
    assert page.page == 1
    assert page.method == "ocr"
    assert page.confidence > 0.85  # clean rendered text should be highly confident
    assert "RHEINMARKT" in page.text
    assert "SUMME" in page.text and "24,50" in page.text
    assert output.text == page.text
    assert output.warnings == []


def test_mixed_text_and_scanned_pdf_pages(tmp_path) -> None:
    path = _make_mixed_pdf(tmp_path / "mixed.pdf", _receipt_png())
    output = extract_document(path, MIME_PDF)
    assert output.page_count == 2
    assert output.ocr_used is True
    assert output.pages[0].method == "text"
    assert "Kontoinhaber: Max Mustermann" in output.pages[0].text
    assert output.pages[1].method == "ocr"
    assert output.pages[1].confidence > 0.85
    assert "RHEINMARKT" in output.pages[1].text
    assert "Kontoinhaber: Max Mustermann" in output.text
    assert "RHEINMARKT" in output.text


def test_image_only_pdf_with_ocr_disabled(monkeypatch, tmp_path) -> None:
    path = _make_pdf_with_image(tmp_path / "scan.pdf", _receipt_png())

    def fail_ocr(*_args, **_kwargs):
        raise AssertionError("OCR must not run when disabled")

    monkeypatch.setattr(extract_module, "_ocr_image", fail_ocr)
    output = extract_document(path, MIME_PDF, ocr_enabled=False)
    assert output.page_count == 1
    assert output.ocr_used is False
    assert output.safe is True
    assert output.pages[0].text == ""
    assert output.pages[0].method == "text"
    assert output.warnings and "OCR disabled" in output.warnings[0]


def test_page_limit_is_enforced(tmp_path) -> None:
    pages = [STATEMENT_LINES, STATEMENT_LINES, STATEMENT_LINES]
    path = _make_text_pdf(tmp_path / "three.pdf", pages)
    with pytest.raises(ImportTooManyPagesError) as excinfo:
        extract_document(path, MIME_PDF, max_pages=2)
    assert excinfo.value.code == "IMPORT_TOO_MANY_PAGES"
    assert excinfo.value.details == {"page_count": 3, "max_pages": 2}

    output = extract_document(path, MIME_PDF, max_pages=3)
    assert output.page_count == 3

    with pytest.raises(ValueError):
        extract_document(path, MIME_PDF, max_pages=0)


def test_malformed_and_empty_files_raise_typed_errors(tmp_path) -> None:
    cases = {
        "empty.pdf": b"",
        "garbage.pdf": b"%PDF-1.4\nthis is not a valid pdf\n",
        "no_pages.pdf": b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n",
        "plain.pdf": b"hello world",
    }
    for name, data in cases.items():
        path = tmp_path / name
        path.write_bytes(data)
        with pytest.raises(ImportMalformedError) as excinfo:
            extract_document(path, MIME_PDF)
        assert excinfo.value.code == "IMPORT_MALFORMED"

    with pytest.raises(ImportMalformedError):
        extract_document(tmp_path / "missing.pdf", MIME_PDF)

    valid_pdf = _make_text_pdf(tmp_path / "valid.pdf", [STATEMENT_LINES])
    with pytest.raises(ImportInvalidFileError) as excinfo:
        extract_document(valid_pdf, "text/plain")
    assert excinfo.value.code == "IMPORT_INVALID_FILE"
    # Magic bytes disagree with the declared MIME type.
    with pytest.raises(ImportMalformedError):
        extract_document(valid_pdf, MIME_PNG)


def _encrypted_pdf(path: Path, *, user_pw: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Encrypted statement text for the extraction safety test.", fontsize=11)
    doc.save(
        path,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner-password",
        user_pw=user_pw,
    )
    doc.close()
    return path


def test_encrypted_pdf_with_user_password_is_rejected(tmp_path) -> None:
    path = _encrypted_pdf(tmp_path / "encrypted.pdf", user_pw="user-password")
    with pytest.raises(ImportEncryptedError) as excinfo:
        extract_document(path, MIME_PDF)
    assert excinfo.value.code == "IMPORT_ENCRYPTED"


def test_owner_only_encrypted_pdf_is_rejected(tmp_path) -> None:
    path = _encrypted_pdf(tmp_path / "owner_encrypted.pdf", user_pw="")
    with pytest.raises(ImportEncryptedError) as excinfo:
        extract_document(path, MIME_PDF)
    assert excinfo.value.code == "IMPORT_ENCRYPTED"


def test_malicious_javascript_pdf_is_not_parsed(monkeypatch, tmp_path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), STATEMENT_LINES[0], fontsize=11)
    doc.xref_set_key(
        doc.pdf_catalog(),
        "OpenAction",
        "<< /S /JavaScript /JS (app.alert\\(1\\)) >>",
    )
    path = tmp_path / "javascript.pdf"
    doc.save(path)
    doc.close()

    def fail_ocr(*_args, **_kwargs):
        raise AssertionError("unsafe PDFs must not be OCR'd")

    monkeypatch.setattr(extract_module, "_ocr_image", fail_ocr)
    output = extract_document(path, MIME_PDF)
    assert output.safe is False
    assert output.encrypted is False
    assert output.ocr_used is False
    assert output.pages == []
    assert output.text == ""
    assert output.page_count == 1
    assert output.safety_flags == ["/JavaScript", "/JS", "/OpenAction"]
    assert output.warnings


@pytest.mark.parametrize(
    "marker",
    ["JavaScript", "JS", "OpenAction", "Launch", "EmbeddedFile", "RichMedia", "AA"],
)
def test_raw_pdf_action_markers_are_detected(tmp_path, marker: str) -> None:
    valid = _make_text_pdf(tmp_path / "base.pdf", [STATEMENT_LINES]).read_bytes()
    newline = valid.index(b"\n") + 1
    data = valid[:newline] + b"% /" + marker.encode("ascii") + b"\n" + valid[newline:]
    path = tmp_path / f"marker_{marker}.pdf"
    path.write_bytes(data)
    output = extract_document(path, MIME_PDF)
    assert output.safe is False
    assert output.safety_flags == [f"/{marker}"]
    assert output.pages == [] and output.text == ""
    assert output.ocr_used is False


def test_actual_launch_link_and_embedded_file_are_detected(tmp_path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "A sentence long enough to be extracted without OCR.", fontsize=11)
    page.insert_link(
        {
            "kind": pymupdf.LINK_LAUNCH,
            "from": pymupdf.Rect(50, 50, 200, 80),
            "file": "calc.exe",
        }
    )
    launch_path = tmp_path / "launch.pdf"
    doc.save(launch_path)
    doc.close()
    launch_output = extract_document(launch_path, MIME_PDF)
    assert launch_output.safe is False
    assert "/Launch" in launch_output.safety_flags
    assert launch_output.pages == []

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "A sentence long enough to be extracted without OCR.", fontsize=11)
    doc.embfile_add("payload.txt", b"payload", filename="payload.txt", desc="test")
    embed_path = tmp_path / "embedded.pdf"
    doc.save(embed_path)
    doc.close()
    embed_output = extract_document(embed_path, MIME_PDF)
    assert embed_output.safe is False
    assert "/EmbeddedFile" in embed_output.safety_flags
    assert embed_output.pages == []


def test_pdf_helpers_reject_unsafe_pdfs(tmp_path) -> None:
    valid = _make_text_pdf(tmp_path / "base.pdf", [STATEMENT_LINES]).read_bytes()
    newline = valid.index(b"\n") + 1
    path = tmp_path / "unsafe.pdf"
    path.write_bytes(valid[:newline] + b"% /Launch\n" + valid[newline:])
    with pytest.raises(ImportUnsupportedError):
        extract_pdf_pages(path)
    with pytest.raises(ImportUnsupportedError):
        extract_pdf_text(path)


def test_detect_mime_type_uses_magic_bytes() -> None:
    assert detect_mime_type(b"%PDF-1.7\n...") == MIME_PDF
    assert detect_mime_type(b"\x89PNG\r\n\x1a\nrest") == MIME_PNG
    assert detect_mime_type(b"\xff\xd8\xff\xe0rest") == MIME_JPEG
    assert detect_mime_type(b"GIF89a...") is None
    assert detect_mime_type(b"") is None
