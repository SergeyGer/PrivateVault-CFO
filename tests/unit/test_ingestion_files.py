"""Import listing, detail shape and document file/page access tests."""

from __future__ import annotations

import pytest

from pvcfo.core.errors import NotFoundError
from pvcfo.db.models import Document
from pvcfo.db.session import session_scope
from pvcfo.ingestion import service
from tests.fixtures.ingestion import helpers as h


def test_list_imports_newest_first_and_detail_shape(settings):
    account_id = None
    with session_scope(settings) as session:
        account_id = h.make_account(session).id
    first = h.submit(
        settings,
        filename="first.csv",
        data=h.csv_bytes(
            [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")],
            opening="100,00",
            closing="75,50",
        ),
        kind="csv",
        account_id=account_id,
        mapping=h.mapping_de(),
        auto_commit=False,
    )
    second = h.submit_csv(
        settings,
        account_id=account_id,
        filename="second.csv",
        mapping=h.mapping_de(),
        rows=[
            ("06.01.2026", "06.01.2026", "Rheinmarkt", "Purchase", "R-2", "-10,00")
        ],
        opening="100,00",
        closing="90,00",
    )
    assert service.process_import_job(settings, first["job_id"]) == "RECONCILED"
    with session_scope(settings) as session:
        items = service.list_imports(session, "default", limit=10)
        assert len(items) == 2
        assert {item["id"] for item in items} == {first["job_id"], second["job_id"]}
        assert set(items[0]) >= {
            "id",
            "document_id",
            "filename",
            "kind",
            "status",
            "created_at",
            "updated_at",
            "error_code",
            "review_reasons",
        }
        # Newest first (created_at resolution is seconds; tie-break by id desc).
        created = [item["created_at"] for item in items]
        assert created == sorted(created, reverse=True)
        assert {item["filename"] for item in items} == {"first.csv", "second.csv"}
        limited = service.list_imports(session, "default", limit=1)
        assert len(limited) == 1
        assert service.list_imports(session, "other-workspace", limit=10) == []

        detail = service.get_import_detail(session, settings, "default", first["job_id"])
        assert set(detail) >= {
            "id",
            "document_id",
            "status",
            "kind",
            "created_at",
            "updated_at",
            "error_code",
            "error_message",
            "auto_commit",
            "review_reasons",
            "document",
            "statement",
            "rows",
            "receipt",
            "transactions_committed",
            "index_status",
            "result",
        }
        assert detail["id"] == first["job_id"]
        assert detail["kind"] == "csv"
        assert detail["document"]["kind"] == "csv"
        assert detail["document"]["filename"] == "first.csv"
        assert detail["document"]["mime_type"] == "text/csv"
        assert detail["document"]["source_url"] is None
        assert detail["statement"]["template"] == "generic_csv"
        assert detail["rows"][0]["row_index"] == 0
        assert detail["receipt"] is None
        assert detail["error_code"] is None
        with pytest.raises(NotFoundError):
            service.get_import_detail(session, settings, "default", "missing")
        with pytest.raises(NotFoundError):
            service.get_import_detail(session, settings, "other", first["job_id"])


def test_document_pdf_pages_and_file_access(settings):
    pdf = h.make_pdf_bytes(
        [
            [
                "MYSTERY BANK PLC",
                "ACCOUNT SUMMARY",
                "Page one content",
            ],
            [
                "Page two content",
                "End",
            ],
        ]
    )
    result = h.submit(
        settings,
        filename="../../tmp/../evil statement.pdf",
        data=pdf,
        kind="statement",
    )
    document_id = result["document_id"]
    status = service.process_import_job(settings, result["job_id"])
    assert status == "REVIEW_REQUIRED"
    with session_scope(settings) as session:
        document = session.get(Document, document_id)
        assert document.filename == "evil statement.pdf"
        assert document.page_count == 2

    with session_scope(settings) as session:
        page_one, mime_one = service.get_document_page(
            session, settings, "default", document_id, 1
        )
        page_two, mime_two = service.get_document_page(
            session, settings, "default", document_id, 2
        )
        assert mime_one == mime_two == "image/png"
        assert page_one.startswith(b"\x89PNG\r\n\x1a\n")
        assert page_two.startswith(b"\x89PNG\r\n\x1a\n")
        assert page_one != page_two
        with pytest.raises(NotFoundError):
            service.get_document_page(session, settings, "default", document_id, 3)
        with pytest.raises(NotFoundError):
            service.get_document_page(session, settings, "default", document_id, 0)
        with pytest.raises(NotFoundError):
            service.get_document_page(session, settings, "default", "missing", 1)
        with pytest.raises(NotFoundError):
            service.get_document_page(session, settings, "other", document_id, 1)
        data, mime, filename = service.get_document_file(
            session, settings, "default", document_id
        )
        assert data == pdf and mime == "application/pdf"
        assert filename == "evil statement.pdf"
        with pytest.raises(NotFoundError):
            service.get_document_file(session, settings, "default", "missing")


def test_document_image_original_and_csv_not_renderable(settings):
    image = h.make_png_bytes(["RHEINMARKT", "SUMME: 24,50 EUR"])
    image_result = h.submit(
        settings, filename="receipt.png", data=image, kind="receipt"
    )
    with session_scope(settings) as session:
        data, mime = service.get_document_page(
            session, settings, "default", image_result["document_id"], 1
        )
        assert data == image and mime == "image/png"
        with pytest.raises(NotFoundError):
            service.get_document_page(
                session, settings, "default", image_result["document_id"], 2
            )
        raw, raw_mime, raw_name = service.get_document_file(
            session, settings, "default", image_result["document_id"]
        )
        assert raw == image and raw_mime == "image/png" and raw_name == "receipt.png"

    csv_result = h.submit(
        settings,
        filename="statement.csv",
        data=b"a,b\n1,2\n",
        kind="csv",
        mapping={
            "delimiter": ",",
            "locale": "en",
            "date_format": "%Y-%m-%d",
            "columns": {"booking_date": "a", "amount": "b"},
        },
    )
    with session_scope(settings) as session:
        with pytest.raises(NotFoundError):
            service.get_document_page(
                session, settings, "default", csv_result["document_id"], 1
            )
        data, mime, filename = service.get_document_file(
            session, settings, "default", csv_result["document_id"]
        )
        assert data == b"a,b\n1,2\n" and mime == "text/csv" and filename == "statement.csv"
        assert service.get_import_detail(
            session, settings, "default", csv_result["job_id"]
        )["document"]["source_url"] is None


def test_listing_audit_chain_stays_valid_after_reject(settings):
    pdf = h.make_text_pdf_bytes(["MYSTERY BANK PLC", "ACCOUNT SUMMARY"])
    result = h.submit(settings, filename="unknown.pdf", data=pdf)
    assert service.process_import_job(settings, result["job_id"]) == "REVIEW_REQUIRED"
    with session_scope(settings) as session:
        service.review_import(
            session, settings, "default", result["job_id"], action="reject", reason="not needed"
        )
    from pvcfo.audit.service import verify_audit_chain

    with session_scope(settings) as session:
        chain = verify_audit_chain(session, "default")
        assert chain["valid"] is True
        assert chain["event_count"] == 4
