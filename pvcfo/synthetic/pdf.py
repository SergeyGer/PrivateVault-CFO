"""Deterministic PDF/PNG rendering for statements, receipts and fixtures."""

from __future__ import annotations

import io
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from pvcfo.synthetic.common import (
    fmt_de_date,
    fmt_en_date,
    format_amount,
    format_iban,
)
from pvcfo.synthetic.model import Statement

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
A4_WIDTH, A4_HEIGHT = A4


def statement_lines(statement: Statement) -> list[str]:
    """Render the exact line-oriented bank template used by the parser contract."""
    if statement.template == "nordbank_giro":
        lines = [
            "NORD BANK AG",
            "Kontoauszug Girokonto",
            f"Kontoinhaber: {statement.holder_name}",
            f"IBAN: {format_iban(statement.iban)}",
            f"BIC: {statement.bic}",
            f"Zeitraum: {fmt_de_date(statement.period_start)} - {fmt_de_date(statement.period_end)}",
            f"Währung: {statement.currency}",
            f"Eröffnungssaldo: {format_amount_with_currency(statement.opening_statement_minor, statement.currency, 'de')}",
            f"Schlusssaldo: {format_amount_with_currency(statement.closing_statement_minor, statement.currency, 'de')}",
        ]
        for row in statement.rows:
            lines.append(
                f"{fmt_de_date(row.booking_date)} | {fmt_de_date(row.value_date)} | "
                f"{row.counterparty} | {row.description} | Ref: {row.reference} | "
                f"{format_amount(row.statement_amount_minor, statement.currency, 'de')}"
            )
        lines.append("Ende des Auszugs")
        return lines
    if statement.template == "atlas_current":
        lines = [
            "ATLAS BANK PLC",
            "CURRENT ACCOUNT STATEMENT",
            f"Account holder: {statement.holder_name}",
            f"IBAN: {format_iban(statement.iban)}",
            f"BIC: {statement.bic}",
            f"Account number: {statement.account_number}",
            f"Statement period: {fmt_en_date(statement.period_start)} - {fmt_en_date(statement.period_end)}",
            f"Currency: {statement.currency}",
            f"Opening balance: {format_amount_with_currency(statement.opening_statement_minor, statement.currency, 'en')}",
            f"Closing balance: {format_amount_with_currency(statement.closing_statement_minor, statement.currency, 'en')}",
        ]
        for row in statement.rows:
            lines.append(
                f"{fmt_en_date(row.booking_date)} | {fmt_en_date(row.value_date)} | "
                f"{row.counterparty} | {row.description} | Ref: {row.reference} | "
                f"{format_amount(row.statement_amount_minor, statement.currency, 'en')}"
            )
        lines.append("End of statement")
        return lines
    if statement.template == "atlas_credit":
        lines = [
            "ATLAS BANK PLC",
            "CREDIT CARD STATEMENT",
            f"Account holder: {statement.holder_name}",
            f"IBAN: {format_iban(statement.iban)}",
            f"BIC: {statement.bic}",
            f"Account number: {statement.account_number}",
            f"Statement period: {fmt_en_date(statement.period_start)} - {fmt_en_date(statement.period_end)}",
            f"Currency: {statement.currency}",
            f"Previous balance: {format_amount_with_currency(statement.opening_statement_minor, statement.currency, 'en')}",
            f"Closing balance: {format_amount_with_currency(statement.closing_statement_minor, statement.currency, 'en')}",
        ]
        for row in statement.rows:
            lines.append(
                f"{fmt_en_date(row.booking_date)} | {fmt_en_date(row.value_date)} | "
                f"{row.counterparty} | {row.description} | Ref: {row.reference} | "
                f"{format_amount(row.statement_amount_minor, statement.currency, 'en')}"
            )
        lines.append("End of statement")
        return lines
    raise ValueError(f"Unsupported template: {statement.template}")


def format_amount_with_currency(amount_minor: int, currency: str, locale: str) -> str:
    from pvcfo.core.money import format_minor

    return format_minor(amount_minor, currency, locale=locale, include_code=True)


def _deterministic_canvas(buffer: io.BytesIO, title: str) -> canvas.Canvas:
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1, pageCompression=1)
    pdf.setTitle(title)
    pdf.setAuthor("PrivateVault CFO synthetic corpus")
    pdf.setSubject("SYNTHETIC DOCUMENT - NOT A REAL BANK DOCUMENT")
    pdf.setCreator("pvcfo.synthetic.generate")
    pdf.setKeywords("synthetic, corpus_v1, not real")
    return pdf


def write_lines_pdf(
    path: Path,
    lines: Sequence[str],
    *,
    title: str,
    font_size: float = 10.0,
    leading: float = 13.4,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    pdf = _deterministic_canvas(buffer, title)
    pdf.setFont("Helvetica", font_size)
    y = A4_HEIGHT - 48
    for line in lines:
        if y < 40:
            pdf.showPage()
            pdf.setFont("Helvetica", font_size)
            y = A4_HEIGHT - 48
        # Latin-1-safe replacement keeps the standard PDF font reliable; the
        # corpus only uses German umlauts/locale characters covered by WinAnsi.
        safe = line.encode("cp1252", errors="replace").decode("cp1252")
        pdf.drawString(42, y, safe)
        y -= leading
    pdf.save()
    path.write_bytes(buffer.getvalue())


def write_statement_pdf(path: Path, statement: Statement) -> None:
    lines = statement_lines(statement)
    title = f"{statement.doc_key} synthetic statement"
    write_lines_pdf(path, lines, title=title, font_size=9.5, leading=12.6)


def render_pdf_page_png(text_pdf: Path, page_index: int = 0, dpi: int = 220) -> bytes:
    with pymupdf.open(text_pdf) as document:
        page = document[page_index]
        pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
        return pixmap.tobytes("png")


def write_scanned_pdf(text_pdf: Path, out_path: Path, *, dpi: int = 220) -> None:
    """Rasterise every page of a text statement and write an image-only PDF."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    images: list[bytes] = []
    with pymupdf.open(text_pdf) as document:
        for page in document:
            pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
            images.append(pixmap.tobytes("png"))
    buffer = io.BytesIO()
    pdf = _deterministic_canvas(buffer, title=f"{out_path.stem} scanned synthetic statement")
    for image_bytes in images:
        image = ImageReader(io.BytesIO(image_bytes))
        pdf.drawImage(
            image,
            0,
            0,
            width=A4_WIDTH,
            height=A4_HEIGHT,
            preserveAspectRatio=False,
            mask=None,
        )
        pdf.showPage()
    pdf.save()
    out_path.write_bytes(buffer.getvalue())


def receipt_lines(
    *,
    merchant: str,
    locale: str,
    when: date,
    hour: int,
    minute: int,
    receipt_ref: str,
    amount_minor: int,
    currency: str,
) -> list[str]:
    if locale == "de":
        from pvcfo.synthetic.common import fmt_de_datetime

        return [
            merchant.upper(),
            "Filiale Berlin-Mitte",
            f"Datum: {fmt_de_datetime(when, hour, minute)}",
            f"Beleg-Nr: {receipt_ref}",
            f"SUMME: {format_amount(amount_minor, currency, 'de')} {currency}",
        ]
    from pvcfo.synthetic.common import fmt_en_datetime

    return [
        merchant.upper(),
        "Branch Berlin-Mitte",
        f"Date: {fmt_en_datetime(when, hour, minute)}",
        f"Receipt: {receipt_ref}",
        f"TOTAL: {format_amount(amount_minor, currency, 'en')} {currency}",
    ]


def write_receipt_pdf(path: Path, lines: Sequence[str]) -> None:
    write_lines_pdf(path, lines, title=f"{path.stem} synthetic receipt", font_size=12, leading=20)


def _line_image(
    lines: Sequence[str], *, width: int = 1100, font_size: int = 30, padding: int = 48
) -> Image.Image:
    font = ImageFont.truetype(FONT_PATH, font_size)
    line_height = int(font_size * 1.45)
    height = padding * 2 + line_height * len(lines)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    y = padding
    for line in lines:
        draw.text((padding, y), line, fill="black", font=font)
        y += line_height
    return image


def write_receipt_png(path: Path, lines: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = _line_image(lines, width=820, font_size=26, padding=40)
    image.save(path, format="PNG", optimize=False, compress_level=6)


def write_image_only_pdf_from_lines(path: Path, lines: Sequence[str], *, dpi: int = 220) -> None:
    """Build a textless image PDF useful for OCR-error and unsupported fixtures."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image = _line_image(lines, width=1815, font_size=26, padding=60)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)
    pdf_buffer = io.BytesIO()
    pdf = _deterministic_canvas(pdf_buffer, title=f"{path.stem} image-only synthetic fixture")
    reader = ImageReader(buffer)
    # Preserve the aspect ratio of the line image on an A4 page.
    max_width = A4_WIDTH - 40
    max_height = A4_HEIGHT - 40
    ratio = min(max_width / image.width, max_height / image.height)
    draw_width = image.width * ratio
    draw_height = image.height * ratio
    pdf.drawImage(
        reader,
        (A4_WIDTH - draw_width) / 2,
        A4_HEIGHT - 20 - draw_height,
        width=draw_width,
        height=draw_height,
        preserveAspectRatio=True,
        mask=None,
    )
    pdf.showPage()
    pdf.save()
    path.write_bytes(pdf_buffer.getvalue())


def write_text_fixture(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_raw_pdf_objects(path: Path, objects: Sequence[bytes]) -> None:
    """Write a minimal PDF from raw object bodies (object 1 is the catalog)."""
    buffer = io.BytesIO()
    buffer.write(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(buffer.tell())
        buffer.write(f"{number} 0 obj\n".encode("ascii"))
        buffer.write(body)
        buffer.write(b"\nendobj\n")
    xref_offset = buffer.tell()
    buffer.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buffer.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        buffer.write(f"{offset:010d} 00000 n \n".encode("ascii"))
    buffer.write(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buffer.getvalue())


def write_raw_pdf_with_action(path: Path, action_object: str) -> None:
    """Create a small valid PDF whose catalog carries a dangerous action.

    Used only as a negative fixture.  The generator never executes the action;
    scanners are expected to quarantine the file on the action markers.
    """
    content = b"BT /F1 12 Tf 72 720 Td (Synthetic malicious-PDF test fixture) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /OpenAction 5 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 6 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode("ascii") + b" >>\nstream\n" + content + b"\nendstream",
        action_object.encode("latin-1"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    write_raw_pdf_objects(path, objects)


__all__ = [
    "receipt_lines",
    "render_pdf_page_png",
    "statement_lines",
    "write_image_only_pdf_from_lines",
    "write_lines_pdf",
    "write_raw_pdf_objects",
    "write_raw_pdf_with_action",
    "write_receipt_pdf",
    "write_receipt_png",
    "write_scanned_pdf",
    "write_statement_pdf",
    "write_text_fixture",
]
