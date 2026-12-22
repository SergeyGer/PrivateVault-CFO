"""Unit tests for local image receipt OCR extraction."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from pvcfo.config import reload_settings
from pvcfo.core.errors import ImportInvalidFileError, ImportMalformedError
from pvcfo.masking.extract import MIME_JPEG, MIME_PNG, extract_document

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
RECEIPT_LINES = [
    "RHEINMARKT",
    "Filiale Berlin-Mitte",
    "Datum: 05.01.2026 14:32",
    "Beleg-Nr: R-2026-000101",
    "SUMME: 24,50 EUR",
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


def _receipt_image(lines: list[str] | None = None) -> Image.Image:
    font = ImageFont.truetype(FONT_PATH, 30)
    image = Image.new("L", (900, 460), "white")
    draw = ImageDraw.Draw(image)
    y = 20
    for line in lines or RECEIPT_LINES:
        draw.text((30, y), line, font=font, fill="black")
        y += 78
    return image


def _write_png(path: Path) -> Path:
    _receipt_image().save(path, format="PNG")
    return path


def _write_jpeg(path: Path) -> Path:
    _receipt_image().convert("RGB").save(path, format="JPEG", quality=95)
    return path


def test_png_receipt_ocr(tmp_path) -> None:
    path = _write_png(tmp_path / "receipt.png")
    output = extract_document(path, MIME_PNG)

    assert output.safe is True
    assert output.encrypted is False
    assert output.safety_flags == []
    assert output.ocr_used is True
    assert output.page_count == 1
    assert len(output.pages) == 1
    page = output.pages[0]
    assert page.page == 1
    assert page.method == "ocr"
    assert 0.0 <= page.confidence <= 1.0
    assert page.confidence > 0.85  # clean rendered text must be highly confident
    assert "RHEINMARKT" in page.text
    assert "SUMME" in page.text and "24,50" in page.text
    assert "Datum: 05.01.2026 14:32" in page.text
    assert output.text == page.text
    assert output.warnings == []


def test_jpeg_receipt_ocr(tmp_path) -> None:
    path = _write_jpeg(tmp_path / "receipt.jpg")
    output = extract_document(path, MIME_JPEG)
    assert output.ocr_used is True
    page = output.pages[0]
    assert page.method == "ocr"
    assert page.confidence > 0.85
    assert "RHEINMARKT" in page.text
    assert "24,50" in page.text
    assert output.safe is True


def test_image_ocr_disabled_returns_empty_page(tmp_path) -> None:
    path = _write_png(tmp_path / "receipt.png")
    output = extract_document(path, MIME_PNG, ocr_enabled=False)
    assert output.page_count == 1
    assert output.ocr_used is False
    assert output.text == ""
    assert output.pages[0].page == 1
    assert output.pages[0].text == ""
    assert output.pages[0].method == "none"
    assert output.pages[0].confidence == 0.0
    assert output.safe is True
    assert output.warnings and "OCR is disabled" in output.warnings[0]


def test_invalid_image_bytes_raise_malformed(tmp_path) -> None:
    cases = {
        "empty.png": b"",
        "signature_only.png": b"\x89PNG\r\n\x1a\nnot-really-a-png",
        "text.png": b"this is not an image",
    }
    for name, data in cases.items():
        path = tmp_path / name
        path.write_bytes(data)
        with pytest.raises(ImportMalformedError) as excinfo:
            extract_document(path, MIME_PNG)
        assert excinfo.value.code == "IMPORT_MALFORMED"

    # Valid PNG bytes declared as a PDF are a MIME/content mismatch.
    valid = _write_png(tmp_path / "valid.png")
    with pytest.raises(ImportMalformedError):
        extract_document(valid, "application/pdf")
    # GIF is outside the supported receipt formats.
    gif = tmp_path / "receipt.gif"
    Image.new("RGB", (10, 10), "white").save(gif, format="GIF")
    with pytest.raises(ImportInvalidFileError) as excinfo:
        extract_document(gif, "image/gif")
    assert excinfo.value.code == "IMPORT_INVALID_FILE"
    # The jpg alias is accepted.
    jpeg = _write_jpeg(tmp_path / "alias.jpg")
    assert extract_document(jpeg, "image/jpg").ocr_used is True


def test_image_corrupt_mid_stream_raises_malformed(tmp_path) -> None:
    buffer = io.BytesIO()
    _receipt_image().save(buffer, format="PNG")
    truncated = buffer.getvalue()[:200]
    path = tmp_path / "truncated.png"
    path.write_bytes(truncated)
    with pytest.raises(ImportMalformedError):
        extract_document(path, MIME_PNG)
