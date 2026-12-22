"""Local, offline extraction of text from PDFs and receipt images.

Supported inputs (MIME is verified against magic bytes, never a filename):

* ``application/pdf`` - text via PyMuPDF.  Pages with fewer than
  ``MIN_PAGE_TEXT_CHARS`` non-whitespace characters are rasterised at ~220 dpi
  and OCR'd with Tesseract (``ocr_language``), and the longer result is kept.
* ``image/png`` / ``image/jpeg`` - OCR'd with Tesseract.

Safety
------
* Encrypted PDFs (including owner-password-only files and files with an
  ``/Encrypt`` marker) raise :class:`ImportEncryptedError`.
* PDFs containing ``/JavaScript``, ``/JS``, ``/OpenAction``, ``/Launch``,
  ``/EmbeddedFile``, ``/RichMedia`` or ``/AA`` are reported with
  ``safe=False`` and matching flag strings (``"/JavaScript"``, ``"/JS"``,
  ``"/OpenAction"``, ``"/Launch"``, ``"/EmbeddedFile"``, ``"/RichMedia"``,
  ``"/AA"``).  No
  pages are parsed, rendered or OCR'd in that case.  Links/scripts are never
  executed and no network is used.
* Malformed inputs raise :class:`ImportMalformedError`, too many pages raise
  :class:`ImportTooManyPagesError`, unsupported MIME types raise
  :class:`ImportInvalidFileError` and files above ``import_max_mb`` raise
  :class:`ImportTooLargeError` (all from :mod:`pvcfo.core.errors`).

OCR confidence is the mean Tesseract word confidence in ``0..1`` (or ``0.0``
when no words were recognised).  Each :class:`PageText` carries ``method``
(``"text"``, ``"ocr"`` or ``"none"``) and ``confidence`` (``1.0`` for text PDF
pages).  ``ExtractionOutput.text`` joins non-empty page texts with a newline.
"""

from __future__ import annotations

import io
import re
import statistics
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf
import pytesseract
from PIL import Image, ImageOps, UnidentifiedImageError

from pvcfo.config import get_settings
from pvcfo.core.errors import (
    ImportEncryptedError,
    ImportInvalidFileError,
    ImportMalformedError,
    ImportTooLargeError,
    ImportTooManyPagesError,
    ImportUnsupportedError,
)

__all__ = [
    "ExtractionOutput",
    "MIME_JPEG",
    "MIME_PDF",
    "MIME_PNG",
    "PageText",
    "detect_mime_type",
    "extract_document",
    "extract_pdf_pages",
    "extract_pdf_text",
]

MIME_PDF = "application/pdf"
MIME_PNG = "image/png"
MIME_JPEG = "image/jpeg"
_SUPPORTED_MIME = frozenset({MIME_PDF, MIME_PNG, MIME_JPEG})
_MIME_ALIASES = {"image/jpg": MIME_JPEG, "image/pjpeg": MIME_JPEG}

_RENDER_DPI = 220
MIN_PAGE_TEXT_CHARS = 30
_LOW_OCR_CONFIDENCE = 0.60
_OCR_CONFIG = "--psm 6"

_PDF_SAFETY_ORDER: tuple[str, ...] = (
    "JavaScript",
    "JS",
    "OpenAction",
    "Launch",
    "EmbeddedFile",
    "RichMedia",
    "AA",
)
_PDF_SAFETY_RE = re.compile(
    rb"/(JavaScript|JS|OpenAction|Launch|EmbeddedFile|RichMedia|AA)(?![A-Za-z0-9])"
)
_PDF_ENCRYPT_RE = re.compile(rb"/Encrypt(?![A-Za-z0-9])")


@dataclass(frozen=True, slots=True)
class PageText:
    """Text of one page.  ``page`` is 1-based."""

    page: int
    text: str
    method: str = "text"
    confidence: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "text": self.text,
            "method": self.method,
            "confidence": self.confidence,
        }


@dataclass(frozen=True, slots=True)
class ExtractionOutput:
    """Result of :func:`extract_document` (JSON-friendly via ``to_dict``)."""

    pages: list[PageText]
    text: str
    ocr_used: bool
    page_count: int
    encrypted: bool
    safe: bool
    safety_flags: list[str]
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "pages": [page.to_dict() for page in self.pages],
            "text": self.text,
            "ocr_used": self.ocr_used,
            "page_count": self.page_count,
            "encrypted": self.encrypted,
            "safe": self.safe,
            "safety_flags": list(self.safety_flags),
            "warnings": list(self.warnings),
        }


# ---------------------------------------------------------------------------
# File inspection helpers
# ---------------------------------------------------------------------------


def detect_mime_type(data: bytes) -> str | None:
    """Detect PDF/PNG/JPEG from magic bytes (never filename or headers)."""

    if not data:
        return None
    if b"%PDF-" in data[:1024]:
        return MIME_PDF
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return MIME_PNG
    if data.startswith(b"\xff\xd8\xff"):
        return MIME_JPEG
    return None


def _normalise_mime(mime_type: str) -> str:
    value = (mime_type or "").split(";")[0].strip().lower()
    return _MIME_ALIASES.get(value, value)


def _max_file_bytes() -> int:
    settings = get_settings()
    return max(0, int(settings.import_max_mb)) * 1024 * 1024


def _read_file(path: str | Path) -> bytes:
    file_path = Path(path)
    try:
        size = file_path.stat().st_size
    except OSError as exc:
        raise ImportMalformedError("File could not be read") from exc
    limit = _max_file_bytes()
    if limit and size > limit:
        raise ImportTooLargeError(
            "File exceeds the configured size limit",
            details={"size_bytes": size, "max_bytes": limit},
        )
    if size == 0:
        raise ImportMalformedError("File is empty")
    try:
        return file_path.read_bytes()
    except OSError as exc:
        raise ImportMalformedError("File could not be read") from exc


def _normalise_text(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _validate_max_pages(max_pages: int) -> None:
    if not isinstance(max_pages, int) or isinstance(max_pages, bool) or max_pages < 1:
        raise ValueError("max_pages must be an integer >= 1")


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------


def _ocr_image(image: Image.Image, language: str) -> tuple[str, float]:
    """Run Tesseract and return reconstructed text plus mean confidence 0..1."""

    prepared = image if image.mode == "L" else image.convert("L")
    try:
        data = pytesseract.image_to_data(
            prepared,
            lang=language,
            config=_OCR_CONFIG,
            output_type=pytesseract.Output.DICT,
        )
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError) as exc:
        raise ImportUnsupportedError("OCR engine is unavailable or failed") from exc

    lines: dict[tuple[int, int, int], list[str]] = {}
    confidences: list[float] = []
    for index, raw_word in enumerate(data.get("text", [])):
        word = (raw_word or "").strip()
        if not word:
            continue
        try:
            confidence = float(data["conf"][index])
        except (KeyError, TypeError, ValueError):
            confidence = -1.0
        if confidence >= 0:
            confidences.append(confidence)
        key = (
            int(data.get("block_num", [0] * (index + 1))[index] or 0),
            int(data.get("par_num", [0] * (index + 1))[index] or 0),
            int(data.get("line_num", [0] * (index + 1))[index] or 0),
        )
        lines.setdefault(key, []).append(word)
    text = "\n".join(" ".join(lines[key]) for key in sorted(lines))
    mean = (statistics.fmean(confidences) / 100.0) if confidences else 0.0
    return text.strip(), max(0.0, min(1.0, round(mean, 4)))


def _render_page_image(page: Any) -> Image.Image:
    pixmap = page.get_pixmap(dpi=_RENDER_DPI, colorspace=pymupdf.csGRAY, alpha=False)
    image = Image.open(io.BytesIO(pixmap.tobytes("png")))
    image.load()
    return image


# ---------------------------------------------------------------------------
# PDF handling
# ---------------------------------------------------------------------------


_PDF_STREAM_RE = re.compile(rb"stream\r?\n.*?endstream", re.DOTALL)


def _strip_pdf_streams(raw: bytes) -> bytes:
    """Remove binary stream payloads before raw marker scanning.

    Image-only scanned statements legitimately contain arbitrary compressed
    bytes (including an accidental ``/AA`` sequence).  Action dictionaries live
    in PDF objects, not in image/font stream payloads, so stripping stream
    bodies before the raw scan removes that false-positive class while still
    catching markers in minimal/partially corrupt PDFs that cannot be parsed.
    """
    return _PDF_STREAM_RE.sub(b"stream endstream", raw)


def _scan_safety_flags(raw: bytes, doc: Any | None = None) -> list[str]:
    """Return dangerous PDF action flags from object dictionaries and raw text.

    Raw bytes are scanned only after stream payloads are stripped; when the
    document is parseable, decoded xref objects (including object streams) are
    also inspected.  This catches scripted/action PDFs without flagging binary
    image data in scanned statements.
    """
    found: set[str] = set()
    for match in _PDF_SAFETY_RE.finditer(_strip_pdf_streams(raw)):
        found.add(match.group(1).decode("ascii"))
    if doc is not None:
        try:
            xref_count = doc.xref_length()
        except Exception:
            xref_count = 0
        for xref in range(1, xref_count):
            try:
                obj = doc.xref_object(xref, compressed=False)
            except Exception:
                continue
            if not obj:
                continue
            for match in _PDF_SAFETY_RE.finditer(obj.encode("utf-8", "ignore")):
                found.add(match.group(1).decode("ascii"))
    return [f"/{name}" for name in _PDF_SAFETY_ORDER if name in found]


def _unsafe_output(page_count: int, flags: list[str]) -> ExtractionOutput:
    return ExtractionOutput(
        pages=[],
        text="",
        ocr_used=False,
        page_count=page_count,
        encrypted=False,
        safe=False,
        safety_flags=flags,
        warnings=["PDF contains unsafe actions; content was not parsed."],
    )


def _open_pdf(raw: bytes) -> Any:
    try:
        return pymupdf.open(stream=raw, filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several private error classes
        raise ImportMalformedError("PDF could not be opened") from exc


def _validate_pdf_document(doc: Any, raw: bytes, max_pages: int) -> ExtractionOutput | None:
    """Apply safety/page checks; return unsafe output or ``None`` when safe."""

    flags = _scan_safety_flags(raw, doc)
    if doc.needs_pass or doc.is_encrypted:
        raise ImportEncryptedError("PDF is encrypted")
    if flags:
        return _unsafe_output(int(getattr(doc, "page_count", 0) or 0), flags)
    if bool(getattr(doc, "is_repaired", False)):
        raise ImportMalformedError("PDF structure is damaged")
    if int(doc.page_count) < 1:
        raise ImportMalformedError("PDF contains no pages")
    if int(doc.page_count) > max_pages:
        raise ImportTooManyPagesError(
            "PDF has too many pages",
            details={"page_count": int(doc.page_count), "max_pages": max_pages},
        )
    return None


def _extract_pdf_page_texts(doc: Any) -> list[str]:
    texts: list[str] = []
    for page in doc:
        text = _normalise_text(page.get_text("text") or "").rstrip("\n")
        texts.append(text)
    return texts


def _extract_pdf(
    raw: bytes,
    *,
    ocr_enabled: bool,
    max_pages: int,
    ocr_language: str,
) -> ExtractionOutput:
    # Encrypted files are rejected before any parsing, even if PyMuPDF could
    # open them with an empty user password (owner-only encryption).
    if _PDF_ENCRYPT_RE.search(raw):
        raise ImportEncryptedError("PDF is encrypted")

    try:
        doc = _open_pdf(raw)
    except ImportMalformedError:
        raw_flags = _scan_safety_flags(raw)
        if raw_flags:
            return _unsafe_output(0, raw_flags)
        raise
    try:
        unsafe = _validate_pdf_document(doc, raw, max_pages)
        if unsafe is not None:
            return unsafe

        pages = []
        warnings: list[str] = []
        for index, page in enumerate(doc):
            number = index + 1
            raw_text = _normalise_text(page.get_text("text") or "").rstrip("\n")
            text = raw_text
            method = "text"
            confidence = 1.0
            if not ocr_enabled:
                if not raw_text.strip():
                    warnings.append(f"page {number}: no extractable text (OCR disabled).")
            elif len(raw_text.strip()) < MIN_PAGE_TEXT_CHARS:
                try:
                    ocr_text, ocr_confidence = _ocr_image(_render_page_image(page), ocr_language)
                except ImportUnsupportedError:
                    raise
                if ocr_text and len(ocr_text.strip()) > len(raw_text.strip()):
                    text = ocr_text
                    method = "ocr"
                    confidence = ocr_confidence
                    if ocr_confidence < _LOW_OCR_CONFIDENCE:
                        warnings.append(
                            f"page {number}: low OCR confidence ({ocr_confidence:.2f})."
                        )
                elif not ocr_text and not raw_text.strip():
                    warnings.append(f"page {number}: OCR returned no text.")
            pages.append(PageText(number, text, method, confidence))

        joined = "\n".join(page.text for page in pages if page.text)
        return ExtractionOutput(
            pages=pages,
            text=joined,
            ocr_used=any(page.method == "ocr" for page in pages),
            page_count=len(pages),
            encrypted=False,
            safe=True,
            safety_flags=[],
            warnings=warnings,
        )
    finally:
        with suppress(Exception):
            doc.close()


# ---------------------------------------------------------------------------
# Image handling
# ---------------------------------------------------------------------------


def _extract_image(
    raw: bytes, *, ocr_enabled: bool, ocr_language: str
) -> ExtractionOutput:
    if not ocr_enabled:
        return ExtractionOutput(
            pages=[PageText(1, "", "none", 0.0)],
            text="",
            ocr_used=False,
            page_count=1,
            encrypted=False,
            safe=True,
            safety_flags=[],
            warnings=["OCR is disabled; image contains no extractable text."],
        )
    try:
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
            prepared = ImageOps.exif_transpose(image).convert("L")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ImportMalformedError("Image could not be decoded") from exc

    ocr_text, confidence = _ocr_image(prepared, ocr_language)
    warnings: list[str] = []
    if not ocr_text.strip():
        warnings.append("page 1: OCR returned no text.")
    if confidence < _LOW_OCR_CONFIDENCE:
        warnings.append(f"page 1: low OCR confidence ({confidence:.2f}).")
    return ExtractionOutput(
        pages=[PageText(1, ocr_text, "ocr", confidence)],
        text=ocr_text,
        ocr_used=True,
        page_count=1,
        encrypted=False,
        safe=True,
        safety_flags=[],
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Public extraction API
# ---------------------------------------------------------------------------


def extract_document(
    path: str | Path,
    mime_type: str,
    *,
    ocr_enabled: bool = True,
    max_pages: int = 100,
    ocr_language: str = "eng+deu",
) -> ExtractionOutput:
    """Safely extract text (and OCR when needed) from a local document."""

    _validate_max_pages(max_pages)
    declared = _normalise_mime(mime_type)
    if declared not in _SUPPORTED_MIME and declared not in {"", "application/octet-stream"}:
        raise ImportInvalidFileError("Unsupported media type")
    raw = _read_file(path)
    actual = detect_mime_type(raw)
    if actual is None:
        raise ImportMalformedError("File content does not match a supported document type")
    if declared in {"", "application/octet-stream"}:
        declared = actual
    if declared != actual:
        raise ImportMalformedError("File content does not match the declared media type")

    if declared == MIME_PDF:
        return _extract_pdf(
            raw,
            ocr_enabled=bool(ocr_enabled),
            max_pages=max_pages,
            ocr_language=ocr_language,
        )
    return _extract_image(raw, ocr_enabled=bool(ocr_enabled), ocr_language=ocr_language)


def extract_pdf_pages(path: str | Path, *, max_pages: int | None = None) -> list[str]:
    """Return raw text for each PDF page (1-based order, text preserved).

    Encrypted/malformed PDFs and PDFs with unsafe actions raise typed errors;
    the helper never parses an unsafe document.
    """

    if max_pages is None:
        max_pages = int(get_settings().import_max_pages)
    _validate_max_pages(max_pages)
    raw = _read_file(path)
    if detect_mime_type(raw) != MIME_PDF:
        raise ImportMalformedError("File is not a PDF")
    if _PDF_ENCRYPT_RE.search(raw):
        raise ImportEncryptedError("PDF is encrypted")
    doc = _open_pdf(raw)
    try:
        unsafe = _validate_pdf_document(doc, raw, max_pages)
        if unsafe is not None:
            raise ImportUnsupportedError("PDF contains unsafe actions")
        return _extract_pdf_page_texts(doc)
    finally:
        with suppress(Exception):
            doc.close()


def extract_pdf_text(path: str | Path, *, max_pages: int | None = None) -> str:
    """Return raw PDF text with page texts joined by newlines."""

    return "\n".join(text for text in extract_pdf_pages(path, max_pages=max_pages) if text)
