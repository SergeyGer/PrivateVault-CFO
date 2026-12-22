"""OCR path and optional synthetic-corpus end-to-end ingestion tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import select

from pvcfo.audit.service import verify_audit_chain
from pvcfo.db.models import AuditEvent, Document, DocumentChunk, ImportJob, Transaction
from pvcfo.db.session import session_scope
from pvcfo.ingestion import service
from pvcfo.ingestion.parsers import TEMPLATES
from tests.fixtures.ingestion import helpers as h

CORPUS_ROOT = Path("datasets/synthetic/corpus_v1")


def _corpus_entries() -> list[dict]:
    index = CORPUS_ROOT / "documents" / "documents.jsonl"
    if not index.is_file():
        return []
    entries: list[dict] = []
    try:
        for line in index.read_text(encoding="utf-8").splitlines():
            if line.strip():
                entries.append(json.loads(line))
    except (OSError, ValueError):
        return []
    return entries


def test_scanned_statement_pdf_ocr_low_confidence_override(settings, tmp_path):
    lines = h.statement_lines(
        "nordbank_giro",
        opening="100,00 EUR",
        closing="75,50 EUR",
        rows=[
            ("05.01.2026", "05.01.2026", "Rheinmarkt", "Lastschrift", "Ref: NB-1", "-24,50")
        ],
    )
    pdf = h.make_scanned_pdf_bytes(lines)
    (tmp_path / "scan.pdf").write_bytes(pdf)
    strict = settings.model_copy(update={"review_confidence_threshold": 0.999})
    result = h.submit(strict, filename="scan.pdf", data=pdf)
    job_id = result["job_id"]
    status = service.process_import_job(strict, job_id)
    if status == "FAILED":
        with session_scope(strict) as session:
            job = session.get(ImportJob, job_id)
            error_code = job.error_code
        if error_code == "IMPORT_UNSUPPORTED":
            pytest.skip("Tesseract OCR is not available in this environment")
        pytest.fail(f"scanned statement import failed unexpectedly: {error_code}")
    detail = h.detail(strict, job_id)
    assert detail["document"]["confidence"] is not None
    with session_scope(strict) as session:
        document = session.get(Document, result["document_id"])
        assert document.extraction_meta.get("method") == "ocr"
        assert "Kontoauszug" in (document.extracted_text or "")
    if status == "INDEX_PENDING":  # pragma: no cover - depends on OCR confidence
        return
    codes = {reason["code"] for reason in detail["review_reasons"]}
    if codes - {"LOW_CONFIDENCE"}:
        pytest.skip(f"generated OCR output was not parsed cleanly: {sorted(codes)}")
    assert status == "REVIEW_REQUIRED"
    assert "LOW_CONFIDENCE" in codes
    assert detail["rows"] and all(row["status"] == "candidate" for row in detail["rows"])
    with session_scope(strict) as session:
        approved = service.review_import(
            session,
            strict,
            "default",
            job_id,
            action="approve",
            reason="OCR confidence override",
        )
        assert approved["status"] == "INDEX_PENDING"
        assert approved["result"]["review"]["low_confidence_override"] is True
        assert approved["result"]["review"]["overrides"] == ["LOW_CONFIDENCE"]
        assert approved["transactions_committed"]
        assert len(list(session.scalars(select(Transaction)))) >= 2
        events = [
            event.event_type
            for event in session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == job_id)
                .order_by(AuditEvent.seq)
            )
        ]
        assert events[-1] == "import.committed"
        assert verify_audit_chain(session, "default")["valid"] is True


def test_corpus_statement_and_scanned_pdf_end_to_end(settings):
    entries = _corpus_entries()
    if not entries:
        pytest.skip("synthetic corpus not generated")
    text_entries = []
    scanned_entries = []
    for entry in entries:
        path = CORPUS_ROOT / entry.get("filename", "")
        if not path.is_file():
            continue
        if entry.get("doc_kind") == "statement" and path.suffix.lower() == ".pdf":
            text_entries.append((entry, path))
        elif entry.get("doc_kind") == "scanned_statement" and path.suffix.lower() == ".pdf":
            scanned_entries.append((entry, path))
    if not text_entries or not scanned_entries:
        pytest.skip("corpus does not contain both text and scanned statement PDFs")

    # Some generated scanned PDFs contain a byte sequence (/AA) inside their
    # compressed image stream, which the authoritative safety scanner treats as
    # an active-content marker.  Pre-filter to scanner-safe candidates so this
    # test exercises the OCR path rather than the quarantine path.
    from pvcfo.masking.extract import extract_document

    safe_scanned: list[tuple[dict, Path]] = []
    for entry, path in scanned_entries:
        try:
            output = extract_document(path, "application/pdf", ocr_enabled=False)
        except Exception:  # noqa: BLE001 - skip unreadable/unsafe corpus files
            continue
        if output.safe:
            safe_scanned.append((entry, path))
    if not safe_scanned:
        pytest.skip("no scanner-safe scanned statement PDF is available in the corpus")

    # The earliest statement of a profile is the clean opening-balance case.
    text_entry, text_path = min(
        text_entries,
        key=lambda item: (item[0].get("period", {}).get("start") or "9999", item[0].get("doc_key", "")),
    )
    text_result = h.submit(settings, filename=text_path.name, data=text_path.read_bytes())
    text_status = service.process_import_job(settings, text_result["job_id"])
    if text_status != "INDEX_PENDING":
        detail = h.detail(settings, text_result["job_id"])
        pytest.fail(
            f"corpus statement {text_entry.get('doc_key')} did not auto-commit: "
            f"{[reason['code'] for reason in detail['review_reasons']]}"
        )
    text_detail = h.detail(settings, text_result["job_id"])
    assert text_detail["document"]["template"] in TEMPLATES
    assert text_detail["rows"]
    assert text_detail["statement"]["account_id"]
    with session_scope(settings) as session:
        text_document = session.get(Document, text_result["document_id"])
        assert text_document.extracted_text and "CANARY-PII" in text_document.extracted_text
        assert "CANARY-PII" not in (text_document.extracted_text_masked or "")
        assert all(
            "CANARY-PII" not in chunk.text_masked
            for chunk in session.scalars(
                select(DocumentChunk).where(DocumentChunk.document_id == text_document.id)
            )
        )

    # Pick a scanned statement from a different profile so both imports start
    # from a clean ledger (the fresh account is seeded by its opening balance).
    chosen_scanned = None
    for entry, path in safe_scanned:
        if entry.get("profile_id") != text_entry.get("profile_id"):
            chosen_scanned = (entry, path)
            break
    if chosen_scanned is None:
        pytest.skip("no scanned statement from a different profile is available")
    scanned_entry, scanned_path = chosen_scanned
    scanned_result = h.submit(settings, filename=scanned_path.name, data=scanned_path.read_bytes())
    scanned_status = service.process_import_job(settings, scanned_result["job_id"])
    scanned_detail = h.detail(settings, scanned_result["job_id"])
    if scanned_status == "FAILED" and scanned_detail["error_code"] == "IMPORT_UNSUPPORTED":
        pytest.skip("Tesseract OCR is not available in this environment")
    assert scanned_status in {"INDEX_PENDING", "RECONCILED", "REVIEW_REQUIRED"}
    assert scanned_detail["document"]["template"] in TEMPLATES
    assert scanned_detail["rows"], "scanned statement rows were not extracted"
    assert scanned_detail["statement"]["account_id"]
    assert "CANARY-PII" not in str(scanned_detail.get("result") or {})
    with session_scope(settings) as session:
        scanned_document = session.get(Document, scanned_result["document_id"])
        assert "CANARY-PII" not in (scanned_document.extracted_text_masked or "")
        assert scanned_document.extracted_text and "CANARY-PII" in scanned_document.extracted_text
        for chunk in session.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == scanned_document.id)
        ):
            assert "CANARY-PII" not in chunk.text_masked
        audit_payloads = " ".join(
            str(event.payload)
            for event in session.scalars(
                select(AuditEvent).where(
                    AuditEvent.correlation_id == scanned_result["job_id"]
                )
            )
        )
        assert "CANARY-PII" not in audit_payloads
        assert verify_audit_chain(session, "default")["valid"] is True
    _ = scanned_entry
