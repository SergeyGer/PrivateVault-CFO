"""Helpers for ingestion tests: synthetic statements, receipts, CSV and DB."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas as rl_canvas

from pvcfo.db.session import session_scope
from pvcfo.ledger.service import create_user_account

DE_COLUMNS = {
    "booking_date": "booking_date",
    "value_date": "value_date",
    "counterparty": "counterparty",
    "description": "description",
    "reference": "reference",
    "amount": "amount",
    "currency": "currency",
    "opening_balance": "opening_balance",
    "closing_balance": "closing_balance",
}
EN_COLUMNS = dict(DE_COLUMNS)

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)


def mapping_de(**extra: Any) -> dict[str, Any]:
    mapping: dict[str, Any] = {
        "delimiter": ";",
        "locale": "de",
        "date_format": "%d.%m.%Y",
        "columns": dict(DE_COLUMNS),
    }
    mapping.update(extra)
    return mapping


def mapping_en(**extra: Any) -> dict[str, Any]:
    mapping: dict[str, Any] = {
        "delimiter": ";",
        "locale": "en",
        "date_format": "%Y-%m-%d",
        "columns": dict(EN_COLUMNS),
    }
    mapping.update(extra)
    return mapping


def csv_bytes(
    rows: list[tuple[str, str, str, str, str, str]],
    *,
    opening: str | None = "100,00",
    closing: str | None = "75,50",
    currency: str | None = "EUR",
    account_ref: str | None = None,
    header: bool = True,
) -> bytes:
    columns = [
        "booking_date",
        "value_date",
        "counterparty",
        "description",
        "reference",
        "amount",
        "currency",
        "opening_balance",
        "closing_balance",
    ]
    if account_ref is not None:
        columns.append("account_ref")
    lines = [";".join(columns)] if header else []
    for row in rows:
        cells = list(row[:6]) + [
            currency or "",
            opening or "",
            closing or "",
        ]
        if account_ref is not None:
            cells.append(account_ref)
        lines.append(";".join(cells))
    return ("\n".join(lines) + "\n").encode("utf-8")


def statement_lines(
    template: str = "nordbank_giro",
    *,
    rows: list[tuple[str, str, str, str, str, str]] | None = None,
    opening: str = "12.345,67 EUR",
    closing: str = "12.099,87 EUR",
    holder: str = "Max Mustermann",
    period: str | None = None,
    currency: str | None = None,
) -> list[str]:
    if rows is None:
        rows = [
            (
                "05.01.2026",
                "05.01.2026",
                "Rheinmarkt",
                "Lastschrift",
                "Ref: NB-2026-000101",
                "-245,80",
            )
        ]
    if template == "nordbank_giro":
        lines = [
            "NORD BANK AG",
            "Kontoauszug Girokonto",
            f"Kontoinhaber: {holder}",
            "IBAN: DE89 5001 0517 1234 5678 90",
            "BIC: NORDDEFFXXX",
            f"Zeitraum: {period or '01.01.2026 - 31.01.2026'}",
            f"Währung: {currency or 'EUR'}",
            f"Eröffnungssaldo: {opening}",
            f"Schlusssaldo: {closing}",
            "",
        ]
        for row in rows:
            lines.append(" | ".join(row))
        lines.append("Ende des Auszugs")
        return lines
    lines = [
        "ATLAS BANK PLC",
        "CREDIT CARD STATEMENT" if template == "atlas_credit" else "CURRENT ACCOUNT STATEMENT",
        f"Account holder: {holder}",
        "IBAN: GB29 ATLS 6016 1331 9268 19",
        "BIC: ATLSGB2LXXX",
        "Account number: 31926819",
        f"Statement period: {period or '01 Jan 2026 - 31 Jan 2026'}",
        f"Currency: {currency or 'GBP'}",
        f"{'Previous' if template == 'atlas_credit' else 'Opening'} balance: {opening}",
        f"Closing balance: {closing}",
        "",
    ]
    for row in rows:
        lines.append(" | ".join(row))
    lines.append("End of statement")
    return lines


def receipt_lines(
    *,
    merchant: str = "RHEINMARKT",
    german: bool = True,
    date: str = "05.01.2026 14:32",
    reference: str = "R-2026-000101",
    total: str = "24,50 EUR",
) -> list[str]:
    if german:
        return [
            merchant,
            "Filiale Berlin-Mitte",
            f"Datum: {date}",
            f"Beleg-Nr: {reference}",
            f"SUMME: {total}",
        ]
    return [
        merchant,
        "Branch Berlin-Mitte",
        f"Date: {date}",
        f"Receipt: {reference}",
        f"TOTAL: {total}",
    ]


def make_pdf_bytes(pages: list[list[str]]) -> bytes:
    buffer = io.BytesIO()
    pdf = rl_canvas.Canvas(buffer, pagesize=(595, 842))
    for lines in pages:
        y = 800
        for line in lines:
            pdf.setFont("Helvetica", 9)
            pdf.drawString(36, y, line)
            y -= 13
            if y < 40:
                pdf.showPage()
                y = 800
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def make_text_pdf_bytes(lines: list[str]) -> bytes:
    return make_pdf_bytes([lines])


def make_png_bytes(lines: list[str], *, width: int = 1400, font_size: int = 36) -> bytes:
    font = None
    for candidate in FONT_CANDIDATES:
        if Path(candidate).is_file():
            font = ImageFont.truetype(candidate, font_size)
            break
    if font is None:  # pragma: no cover - environment dependent
        font = ImageFont.load_default()
    height = len(lines) * (font_size + 18) + 60
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    y = 20
    for line in lines:
        draw.text((30, y), line, fill="black", font=font)
        y += font_size + 18
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def make_scanned_pdf_bytes(lines: list[str]) -> bytes:
    png = make_png_bytes(lines)
    from PIL import Image as PILImage

    with PILImage.open(io.BytesIO(png)) as image:
        width, height = image.size
    scale = 0.75
    from reportlab.lib.utils import ImageReader

    buffer = io.BytesIO()
    pdf = rl_canvas.Canvas(buffer, pagesize=(width * scale, height * scale))
    pdf.drawImage(
        ImageReader(io.BytesIO(png)), 0, 0, width=width * scale, height=height * scale
    )
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def make_account(session, workspace_id: str = "default", **overrides: Any):
    values: dict[str, Any] = {
        "name": "Test Current Account",
        "kind": "asset",
        "subtype": "checking",
        "currency": "EUR",
        "institution": "Test Bank",
        "asset_class": "cash",
    }
    values.update(overrides)
    return create_user_account(session, workspace_id, **values)


def submit(settings, **kwargs: Any) -> dict[str, Any]:
    from pvcfo.ingestion import service

    with session_scope(settings) as session:
        return service.submit_import(session, settings, workspace_id="default", **kwargs)


def process(settings, job_id: str) -> str:
    from pvcfo.ingestion import service

    return service.process_import_job(settings, job_id)


def detail(settings, job_id: str) -> dict[str, Any]:
    from pvcfo.ingestion import service

    with session_scope(settings) as session:
        return service.get_import_detail(session, settings, "default", job_id)


def job_and_document(settings, job_id: str):
    from pvcfo.db.models import Document, ImportJob

    with session_scope(settings) as session:
        job = session.get(ImportJob, job_id)
        document = session.get(Document, job.document_id) if job is not None else None
        return job, document


def submit_csv(
    settings,
    *,
    rows: list[tuple[str, str, str, str, str, str]] | None = None,
    mapping: dict[str, Any] | None = None,
    account_id: str | None = None,
    filename: str = "statement.csv",
    opening: str | None = "100,00",
    closing: str | None = "75,50",
    currency: str | None = "EUR",
    account_ref: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    if rows is None:
        rows = [
            (
                "05.01.2026",
                "05.01.2026",
                "Rheinmarkt",
                "Purchase",
                "R-1",
                "-24,50",
            )
        ]
    data = csv_bytes(
        rows,
        opening=opening,
        closing=closing,
        currency=currency,
        account_ref=account_ref,
    )
    if mapping is None:
        mapping = mapping_de()
        if account_ref is not None:
            mapping["columns"]["account_ref"] = "account_ref"
    return submit(
        settings,
        filename=filename,
        data=data,
        kind="csv",
        mapping=mapping,
        account_id=account_id,
        **kwargs,
    )


def json_dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True)
