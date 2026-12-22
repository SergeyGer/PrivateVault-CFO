"""Submission validation, failure handling and worker claim tests."""

from __future__ import annotations

import threading

import pymupdf
import pytest
from sqlalchemy import func, select

from pvcfo.audit.service import verify_audit_chain
from pvcfo.core.errors import (
    IdempotencyConflictError,
    ImportInvalidFileError,
    ImportNotReviewableError,
    ImportTooLargeError,
    ValidationError,
)
from pvcfo.db.models import (
    AuditEvent,
    Document,
    ImportJob,
    Transaction,
)
from pvcfo.db.session import session_scope
from pvcfo.ingestion import common, service
from pvcfo.ledger.service import get_or_create_system_account
from tests.fixtures.ingestion import helpers as h


def _setup_account(settings):
    with session_scope(settings) as session:
        account = h.make_account(session)
        return account.id


def test_magic_mime_detection_and_rejections():
    assert common.detect_mime(b"%PDF-1.7\n...") == "application/pdf"
    assert common.detect_mime(h.make_png_bytes(["x"])) == "image/png"
    assert common.detect_mime(b"\xff\xd8\xff\xe0" + b"0" * 30) == "image/jpeg"
    assert common.detect_mime(b"a;b\n1;2\n") == "text/csv"
    for bad in (b"\x00\x01\x02\x03" * 4, b"<!doctype html><html></html>", b"", b"\xff\xfe\x00"):
        with pytest.raises(Exception) as excinfo:
            common.detect_mime(bad)
        assert getattr(excinfo.value, "code", None) == "IMPORT_INVALID_FILE"
    assert common.safe_filename("../../etc/passwd") == "passwd"
    assert common.safe_filename(" ..\\evil\\statement.pdf ") == "statement.pdf"
    assert common.safe_filename("") == "upload"


def test_submit_dedupe_storage_and_idempotency(settings):
    account_id = _setup_account(settings)
    data = h.csv_bytes(
        [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")],
        opening="100,00",
        closing="75,50",
    )
    mapping = h.mapping_de()
    first = h.submit(
        settings,
        filename="../../etc/statement.csv",
        data=data,
        kind="csv",
        account_id=account_id,
        mapping=mapping,
        idempotency_key="idem-1",
    )
    assert first["created"] is True
    assert first["job_id"] == first["status_url"].rsplit("/", 1)[-1]
    with session_scope(settings) as session:
        document = session.get(Document, first["document_id"])
        job = session.get(ImportJob, first["job_id"])
        assert document.filename == "statement.csv"
        assert document.sha256 == common.sha256_bytes(data)
        assert document.storage_path == f"uploads/default/{document.sha256}"
        assert (settings.data_path / document.storage_path).read_bytes() == data
        assert document.status == "RECEIVED" and job.status == "RECEIVED"
        assert job.correlation_id == job.id
        assert job.auto_commit is True
        assert job.idempotency_key == "idem-1"
        events = list(
            session.scalars(
                select(AuditEvent).where(AuditEvent.event_type == "import.received")
            )
        )
        assert len(events) == 1
        assert events[0].correlation_id == job.id
        assert events[0].payload["sha256"] == document.sha256
        assert events[0].payload["bytes"] == len(data)
        assert events[0].payload["kind"] == "csv"
        assert "statement.csv" not in str(events[0].payload)
        assert verify_audit_chain(session, "default")["valid"] is True

    dedupe = h.submit(
        settings,
        filename="different-name.csv",
        data=data,
        kind="csv",
        account_id=account_id,
        mapping=mapping,
    )
    assert dedupe["created"] is False
    assert dedupe["job_id"] == first["job_id"]
    assert dedupe["document_id"] == first["document_id"]

    replay = h.submit(
        settings,
        filename="other.csv",
        data=data,
        kind="csv",
        account_id=account_id,
        mapping=mapping,
        idempotency_key="idem-1",
    )
    assert replay["created"] is False and replay["job_id"] == first["job_id"]

    other = h.csv_bytes(
        [("06.01.2026", "06.01.2026", "Rheinmarkt", "Purchase", "R-2", "-10,00")],
        opening="100,00",
        closing="90,00",
    )
    with pytest.raises(IdempotencyConflictError):
        h.submit(
            settings,
            filename="conflict.csv",
            data=other,
            kind="csv",
            account_id=account_id,
            mapping=mapping,
            idempotency_key="idem-1",
        )
    with session_scope(settings) as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 1
        assert session.scalar(select(func.count()).select_from(ImportJob)) == 1


def test_submit_kind_mapping_and_account_validation(settings):
    account_id = _setup_account(settings)
    csv_data = h.csv_bytes([("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")])
    png = h.make_png_bytes(["receipt"])
    with session_scope(settings) as session:
        system = get_or_create_system_account(session, "default", "expense", "groceries", "EUR")
        system_id = system.id

    cases = [
        ({"data": b"\x00\x01\x02\x03", "kind": "csv", "mapping": h.mapping_de()}, ImportInvalidFileError),
        ({"data": csv_data, "kind": "statement"}, ImportInvalidFileError),
        ({"data": png, "kind": "statement"}, ImportInvalidFileError),
        ({"data": csv_data, "kind": "weird"}, ValidationError),
        ({"data": csv_data, "kind": "csv"}, ValidationError),  # mapping required
        ({"data": csv_data, "kind": "csv", "mapping": {"locale": "de"}}, ValidationError),
        (
            {
                "data": csv_data,
                "kind": "csv",
                "mapping": {**h.mapping_de(), "columns": {"booking_date": "booking_date"}},
            },
            ValidationError,
        ),
        (
            {
                "data": csv_data,
                "kind": "csv",
                "mapping": {**h.mapping_de(), "account_kind": "weird"},
            },
            ValidationError,
        ),
        ({"data": csv_data, "kind": "csv", "mapping": h.mapping_de(), "account_id": "missing"}, ValidationError),
        (
            {
                "data": csv_data,
                "kind": "csv",
                "mapping": h.mapping_de(),
                "account_id": system_id,
            },
            ValidationError,
        ),
    ]
    for kwargs, exc_type in cases:
        with pytest.raises(exc_type):
            h.submit(settings, filename="upload.bin", **kwargs)

    # Declared MIME is ignored: magic bytes (CSV) win and the upload is accepted.
    result = h.submit(
        settings,
        filename="spoofed.pdf",
        data=csv_data,
        declared_mime="application/pdf",
        kind="csv",
        mapping=h.mapping_de(),
        account_id=account_id,
    )
    assert result["created"] is True

    # Oversize is rejected before parsing; a zero-MB limit rejects any content.
    strict = settings.model_copy(update={"import_max_mb": 0})
    with pytest.raises(ImportTooLargeError):
        h.submit(
            strict,
            filename="big.csv",
            data=csv_data,
            kind="csv",
            mapping=h.mapping_de(),
        )


def test_concurrent_same_file_submissions_create_one_job(settings):
    account_id = _setup_account(settings)
    data = h.csv_bytes(
        [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")],
        opening="100,00",
        closing="75,50",
    )
    mapping = h.mapping_de()
    barrier = threading.Barrier(2)
    results: list[dict] = []
    errors: list[BaseException] = []

    def _worker():
        try:
            with session_scope(settings) as session:
                barrier.wait()
                results.append(
                    service.submit_import(
                        session,
                        settings,
                        workspace_id="default",
                        filename="same.csv",
                        data=data,
                        kind="csv",
                        account_id=account_id,
                        mapping=mapping,
                    )
                )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=_worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(result["created"] for result in results) == [False, True]
    assert len({result["job_id"] for result in results}) == 1
    with session_scope(settings) as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 1
        assert session.scalar(select(func.count()).select_from(ImportJob)) == 1
        assert verify_audit_chain(session, "default")["valid"] is True


def test_malformed_encrypted_malicious_and_page_limit_pdfs(settings, tmp_path):
    valid_lines = [
        "NORD BANK AG",
        "Kontoauszug Girokonto",
        "Kontoinhaber: Max Mustermann",
        "IBAN: DE17 9991 0007 0071 0007 01",
        "Trash line",
    ]
    valid = h.make_text_pdf_bytes(valid_lines)
    encrypted_path = tmp_path / "encrypted.pdf"
    source = pymupdf.open(stream=valid, filetype="pdf")
    source.save(
        str(encrypted_path),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="secret",
        owner_pw="secret",
    )
    source.close()
    encrypted = encrypted_path.read_bytes()
    malicious = valid + b"\n% /JavaScript exploit\n"
    malformed = b"%PDF-1.4\nthis is not a valid pdf\n"
    too_many = h.make_pdf_bytes([["NORD BANK AG\nKontoauszug Girokonto"], ["page 2"], ["page 3"]])

    cases = [
        ("malformed.pdf", malformed, "IMPORT_MALFORMED", settings),
        ("encrypted.pdf", encrypted, "IMPORT_ENCRYPTED", settings),
        ("malicious.pdf", malicious, "IMPORT_MALICIOUS_PDF", settings),
        (
            "pages.pdf",
            too_many,
            "IMPORT_TOO_MANY_PAGES",
            settings.model_copy(update={"import_max_pages": 2}),
        ),
    ]
    for filename, data, expected_code, current_settings in cases:
        result = h.submit(
            current_settings, filename=filename, data=data, kind="statement"
        )
        status = service.process_import_job(current_settings, result["job_id"])
        assert status == "REJECTED"
        with session_scope(current_settings) as session:
            job = session.get(ImportJob, result["job_id"])
            document = session.get(Document, job.document_id)
            assert job.status == document.status == "REJECTED"
            assert job.error_code == document.error_code == expected_code
            assert job.error_message and "Traceback" not in job.error_message
            failed = list(
                session.scalars(
                    select(AuditEvent).where(
                        AuditEvent.correlation_id == job.id,
                        AuditEvent.event_type == "import.failed",
                    )
                )
            )
            assert len(failed) == 1
            assert failed[0].payload["error_code"] == expected_code
        with session_scope(current_settings) as session:
            assert (
                session.scalar(
                    select(func.count()).select_from(Transaction).where(Transaction.workspace_id == "default")
                )
                == 0
            )
            assert verify_audit_chain(session, "default")["valid"] is True


def test_unsupported_template_review_and_reject(settings):
    pdf = h.make_text_pdf_bytes(
        ["MYSTERY BANK PLC", "ACCOUNT SUMMARY", "Some unsupported layout", "End"]
    )
    result = h.submit(settings, filename="mystery.pdf", data=pdf)
    status = service.process_import_job(settings, result["job_id"])
    assert status == "REVIEW_REQUIRED"
    detail = h.detail(settings, result["job_id"])
    assert [reason["code"] for reason in detail["review_reasons"]] == ["UNSUPPORTED_TEMPLATE"]
    assert detail["document"]["template"] is None
    assert detail["statement"] is None
    assert detail["rows"] == []
    # The file was safely stored and can be downloaded even though it was unsupported.
    with session_scope(settings) as session:
        raw = service.get_document_file(session, settings, "default", detail["document_id"])
    assert raw[0] == pdf and raw[1] == "application/pdf"

    with session_scope(settings) as session:
        with pytest.raises(ImportNotReviewableError):
            service.review_import(
                session, settings, "default", result["job_id"], action="approve"
            )
        session.rollback()
    with session_scope(settings) as session:
        rejected = service.review_import(
            session, settings, "default", result["job_id"], action="reject", reason="unknown layout"
        )
        assert rejected["status"] == "REJECTED"
    with session_scope(settings) as session:
        job = session.get(ImportJob, result["job_id"])
        assert job.status == "REJECTED"
        assert job.error_message == "unknown layout"
        events = [
            event.event_type
            for event in session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == job.id)
                .order_by(AuditEvent.seq)
            )
        ]
        assert events == [
            "import.received",
            "import.extracted",
            "import.review_required",
            "import.rejected",
        ]
        assert verify_audit_chain(session, "default")["valid"] is True


def test_retry_failed_import_after_restoring_file(settings):
    account_id = _setup_account(settings)
    data = h.csv_bytes(
        [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")],
        opening="100,00",
        closing="75,50",
    )
    mapping = h.mapping_de()
    result = h.submit(
        settings,
        filename="retry.csv",
        data=data,
        kind="csv",
        account_id=account_id,
        mapping=mapping,
    )
    with session_scope(settings) as session:
        document = session.get(Document, result["document_id"])
        stored = settings.data_path / document.storage_path
    stored.unlink()
    assert service.process_import_job(settings, result["job_id"]) == "FAILED"
    with session_scope(settings) as session:
        job = session.get(ImportJob, result["job_id"])
        assert job.error_code == "IMPORT_FILE_MISSING"
        assert job.status == "FAILED"
        assert job.review_reasons == []
    stored.parent.mkdir(parents=True, exist_ok=True)
    stored.write_bytes(data)
    with session_scope(settings) as session:
        retried = service.retry_import(session, settings, "default", result["job_id"])
        assert retried["status"] == "RECEIVED"
        assert retried["error_code"] is None
        job = session.get(ImportJob, result["job_id"])
        assert job.error_code is None and job.result == {}
        assert job.error_message is None
        assert job.attempts == 1
    assert service.process_import_job(settings, result["job_id"]) == "INDEX_PENDING"
    with pytest.raises(ImportNotReviewableError), session_scope(settings) as session:
        service.retry_import(session, settings, "default", result["job_id"])


def test_worker_process_pending_respects_limit(settings):
    account_id = _setup_account(settings)
    mapping = h.mapping_de()
    job_ids = []
    for index in range(2):
        result = h.submit(
            settings,
            filename=f"pending-{index}.csv",
            data=h.csv_bytes(
                [
                    (
                        "05.01.2026",
                        "05.01.2026",
                        "Rheinmarkt",
                        "Purchase",
                        f"R-{index}",
                        "-24,50",
                    )
                ],
                opening="100,00",
                closing="75,50",
            ),
            kind="csv",
            account_id=account_id,
            mapping=mapping,
            auto_commit=False,
        )
        job_ids.append(result["job_id"])
    assert service.process_pending_imports(settings, limit=1) == 1
    with session_scope(settings) as session:
        statuses = sorted(
            session.get(ImportJob, job_id).status for job_id in job_ids
        )
        assert statuses == ["RECEIVED", "RECONCILED"]
    assert service.process_pending_imports(settings, limit=5) == 1
    with session_scope(settings) as session:
        statuses = {session.get(ImportJob, job_id).status for job_id in job_ids}
        assert statuses == {"RECONCILED"}
        assert verify_audit_chain(session, "default")["valid"] is True
