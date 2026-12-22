"""Statement/CSV reconciliation, commit, review and concurrency tests."""

from __future__ import annotations

import threading
from datetime import date

import pytest
from sqlalchemy import select

from pvcfo.audit.service import verify_audit_chain
from pvcfo.core.errors import (
    ImportNotReviewableError,
    NotFoundError,
    ReconciliationError,
    ValidationError,
)
from pvcfo.db.models import (
    Account,
    AuditEvent,
    BalanceSnapshot,
    Correction,
    Document,
    DocumentChunk,
    Evidence,
    ImportJob,
    OutboxEvent,
    StagingTransaction,
    Transaction,
)
from pvcfo.db.session import session_scope
from pvcfo.ingestion import service
from pvcfo.ledger.service import account_balance_minor, post_transaction
from tests.fixtures.ingestion import helpers as h


def _account_id(settings, **overrides):
    with session_scope(settings) as session:
        return h.make_account(session, **overrides).id


def _process_submit(settings, **kwargs) -> tuple[str, dict]:
    result = h.submit(settings, **kwargs)
    status = service.process_import_job(settings, result["job_id"])
    return status, result


def test_auto_commit_german_text_statement_end_to_end(settings):
    lines = h.statement_lines(
        "nordbank_giro",
        opening="100,00 EUR",
        closing="75,50 EUR",
        rows=[
            (
                "05.01.2026",
                "05.01.2026",
                "Rheinmarkt",
                "Lastschrift",
                "Ref: NB-2026-000101",
                "-24,50",
            )
        ],
    )
    pdf = h.make_text_pdf_bytes(lines)
    status, result = _process_submit(settings, filename="nord.pdf", data=pdf)
    assert status == "INDEX_PENDING"
    job_id = result["job_id"]

    with session_scope(settings) as session:
        job = session.get(ImportJob, job_id)
        document = session.get(Document, job.document_id)
        assert job.status == document.status == "INDEX_PENDING"
        assert job.review_reasons == [] and document.review_reasons == []
        assert job.kind == "statement" and document.kind == "statement"
        assert document.template == "nordbank_giro"
        assert document.page_count == 1 and document.confidence == 1.0
        assert document.error_code is None
        # Raw text is local-only; masked text/chunks must not contain the
        # invalid-checksum contract IBAN or the account holder name.
        assert "Max Mustermann" in (document.extracted_text or "")
        assert "DE89 5001" in (document.extracted_text or "")
        assert "Max Mustermann" not in (document.extracted_text_masked or "")
        assert "DE89 5001" not in (document.extracted_text_masked or "")
        assert "DE895001" not in (document.extracted_text_masked or "")

        accounts = list(
            session.scalars(select(Account).where(Account.is_system.is_(False)))
        )
        assert len(accounts) == 1
        account = accounts[0]
        assert account.kind == "asset" and account.subtype == "checking"
        assert account.currency == "EUR"
        assert account.institution == "NORD BANK AG"
        assert account.identifier_masked == "DE89 •••• •••• 7890"
        assert account.name == "Nordbank Giro ••••7890"
        assert account.identifier_hash

        transactions = list(
            session.scalars(
                select(Transaction).order_by(Transaction.booking_date, Transaction.created_at)
            )
        )
        assert [tx.category for tx in transactions] == ["opening_balance", "groceries"]
        assert [tx.amount_minor for tx in transactions] == [10000, -2450]
        assert transactions[1].source_kind == "statement"
        assert transactions[1].counterparty_name == "Rheinmarkt"
        assert transactions[1].document_id == document.id
        assert transactions[1].fingerprint

        snapshot = session.scalars(select(BalanceSnapshot)).one()
        assert snapshot.document_id == document.id
        assert snapshot.opening_balance_minor == 10000
        assert snapshot.closing_balance_minor == 7550
        assert snapshot.reconciled is True
        assert snapshot.period_start == date(2026, 1, 1)
        assert snapshot.period_end == date(2026, 1, 31)

        evidence = list(session.scalars(select(Evidence).order_by(Evidence.created_at)))
        assert {item.kind for item in evidence} == {"opening_balance", "statement_row"}
        row_evidence = next(item for item in evidence if item.kind == "statement_row")
        assert row_evidence.transaction_id == transactions[1].id
        assert row_evidence.snippet and row_evidence.masked_snippet
        assert row_evidence.masked_snippet == row_evidence.snippet  # no PII in the row
        assert row_evidence.text_span_start is not None
        assert row_evidence.confidence == 1.0
        assert row_evidence.page == 1
        assert all(tx.id in {item.transaction_id for item in evidence} for tx in transactions)

        chunks = list(session.scalars(select(DocumentChunk)))
        assert chunks and chunks[0].content_hash
        assert "Max Mustermann" not in chunks[0].text_masked
        assert "DE89 5001" not in chunks[0].text_masked
        assert verify_audit_chain(session, "default")["valid"] is True

        outbox = list(session.scalars(select(OutboxEvent)))
        assert sorted(item.event_type for item in outbox) == [
            "index.document",
            "index.transaction",
            "index.transaction",
        ]
        audit = list(
            session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == job.id)
                .order_by(AuditEvent.seq)
            )
        )
        assert [event.event_type for event in audit] == [
            "import.received",
            "import.extracted",
            "import.committed",
        ]
        committed = audit[-1].payload
        assert committed["rows_total"] == 1
        assert committed["rows_posted"] == 1
        assert committed["rows_skipped"] == 0
        assert committed["opening_balance_posted"] is True
        assert "Max Mustermann" not in str(committed)
        assert "DE89" not in str(committed)
        assert job.result["rows_posted"] == 1
        assert job.result["opening_balance_posted"] is True
        assert len(job.result["transactions_committed"]) == 2

    detail = h.detail(settings, job_id)
    assert detail["status"] == "INDEX_PENDING"
    assert detail["index_status"] == "INDEX_PENDING"
    assert detail["document"]["sha256"] == __import__("hashlib").sha256(pdf).hexdigest()
    assert detail["document"]["source_url"].endswith("/pages/1.png")
    assert detail["statement"]["template"] == "nordbank_giro"
    assert detail["statement"]["account_ref_masked"] == "DE89 •••• •••• 7890"
    assert detail["statement"]["opening_balance_minor"] == 10000
    assert detail["statement"]["closing_balance_minor"] == 7550
    assert detail["statement"]["computed_closing_balance_minor"] == 7550
    assert detail["statement"]["balance_sign"] == 1
    assert detail["statement"]["reconciliation_status"] == "balanced"
    row = detail["rows"][0]
    assert row["amount_minor"] == -2450
    assert row["amount_formatted"] == "-24.50 EUR"
    assert row["category"] == "groceries"
    assert row["category_label"] == "Groceries"
    assert row["external_tx_id"] == "NB-2026-000101"
    assert row["evidence"]["masked_snippet"]
    assert len(detail["transactions_committed"]) == 2


def test_english_atlas_current_creates_gbp_account(settings):
    lines = h.statement_lines(
        "atlas_current",
        opening="100.00 GBP",
        closing="75.50 GBP",
        rows=[
            (
                "05 Jan 2026",
                "05 Jan 2026",
                "Rheinmarkt",
                "Groceries",
                "Ref: ATL-2026-000101",
                "-24.50",
            )
        ],
    )
    status, result = _process_submit(
        settings, filename="atlas.pdf", data=h.make_text_pdf_bytes(lines)
    )
    assert status == "INDEX_PENDING"
    with session_scope(settings) as session:
        account = session.scalars(
            select(Account).where(Account.is_system.is_(False))
        ).one()
        assert account.name == "Atlas Current ••••6819"
        assert account.kind == "asset" and account.subtype == "checking"
        assert account.currency == "GBP"
        assert account.institution == "ATLAS BANK PLC"
        assert account.identifier_masked == "GB29 •••• •••• 6819"
        txs = list(session.scalars(select(Transaction).order_by(Transaction.booking_date)))
        assert [tx.booking_date for tx in txs] == [date(2026, 1, 1), date(2026, 1, 5)]
        assert [tx.amount_minor for tx in txs] == [10000, -2450]
        assert txs[0].currency == "GBP"
    detail = h.detail(settings, result["job_id"])
    assert detail["statement"]["template"] == "atlas_current"
    assert detail["statement"]["currency"] == "GBP"
    assert detail["rows"][0]["booking_date"] == "2026-01-05"


def test_credit_card_statement_uses_negative_ledger_sign(settings):
    lines = h.statement_lines(
        "atlas_credit",
        opening="1,250.00 GBP",
        closing="1,480.00 GBP",
        rows=[
            (
                "05 Jan 2026",
                "05 Jan 2026",
                "Rheinmarkt",
                "Groceries",
                "Ref: ATL-CC-2026-000101",
                "78.40",
            ),
            (
                "10 Jan 2026",
                "10 Jan 2026",
                "Modehaus Lumen",
                "Shopping",
                "Ref: ATL-CC-2026-000102",
                "151.60",
            ),
        ],
    )
    status, result = _process_submit(
        settings, filename="credit.pdf", data=h.make_text_pdf_bytes(lines)
    )
    assert status == "INDEX_PENDING"
    with session_scope(settings) as session:
        account = session.scalars(
            select(Account).where(Account.is_system.is_(False))
        ).one()
        assert account.kind == "liability" and account.subtype == "credit_card"
        assert account.name == "Atlas Credit Card ••••6819"
        transactions = list(
            session.scalars(select(Transaction).order_by(Transaction.booking_date))
        )
        assert [tx.amount_minor for tx in transactions] == [-125000, -7840, -15160]
        snapshot = session.scalars(select(BalanceSnapshot)).one()
        assert snapshot.opening_balance_minor == -125000
        assert snapshot.closing_balance_minor == -148000
        assert account_balance_minor(session, "default", account.id) == -148000
    detail = h.detail(settings, result["job_id"])
    assert detail["statement"]["balance_sign"] == -1
    assert detail["statement"]["opening_balance_minor"] == 125000
    assert detail["statement"]["closing_balance_minor"] == 148000


def test_corrupt_closing_requires_review_correct_then_approve(settings):
    account_id = _account_id(settings)
    base_kwargs = {
        "filename": "mismatch.csv",
        "data": h.csv_bytes(
            [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")],
            opening="100,00",
            closing="75,00",
        ),
        "kind": "csv",
        "account_id": account_id,
        "mapping": h.mapping_de(),
    }
    result = h.submit(settings, **base_kwargs)
    job_id = result["job_id"]
    assert service.process_import_job(settings, job_id) == "REVIEW_REQUIRED"
    with session_scope(settings) as session:
        job = session.get(ImportJob, job_id)
        assert [reason["code"] for reason in job.review_reasons] == [
            "CLOSING_BALANCE_MISMATCH"
        ]
        assert session.scalars(select(Transaction)).all() == []
        events = [
            event.event_type
            for event in session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == job.id)
                .order_by(AuditEvent.seq)
            )
        ]
        assert events == ["import.received", "import.extracted", "import.review_required"]
        detail = service.get_import_detail(session, settings, "default", job_id)
        assert detail["statement"]["reconciliation_status"] == "mismatch"
        assert detail["statement"]["computed_closing_balance_minor"] == 7550
        assert detail["statement"]["closing_balance_minor"] == 7500
        assert detail["rows"][0]["status"] == "candidate"

    with pytest.raises(ValidationError), session_scope(settings) as session:
        service.review_import(
            session, settings, "default", job_id, action="correct", closing_balance="75.50"
        )
    with session_scope(settings) as session:
        corrected = service.review_import(
            session,
            settings,
            "default",
            job_id,
            action="correct",
            closing_balance="75.50",
            reason="closing balance OCR misread",
        )
        assert corrected["status"] == "RECONCILED"
        assert corrected["review_reasons"] == []
        assert corrected["statement"]["closing_balance_minor"] == 7550
        assert corrected["statement"]["reconciliation_status"] == "balanced"
        assert session.scalars(select(Transaction)).all() == []
        corrections = list(session.scalars(select(Correction)))
        assert len(corrections) == 1
        correction = corrections[0]
        assert correction.target_type == "statement_extract"
        assert correction.actor == "local-user"
        assert correction.reason == "closing balance OCR misread"
        assert correction.previous["closing_balance_minor"] == 7500
        assert correction.corrected["closing_balance_minor"] == 7550
        document = session.get(Document, result["document_id"])
        assert document.revision == 2
        events = [
            event.event_type
            for event in session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == job_id)
                .order_by(AuditEvent.seq)
            )
        ]
        assert events[-1] == "import.corrected"

    with session_scope(settings) as session:
        approved = service.review_import(
            session, settings, "default", job_id, action="approve", reason="reviewed"
        )
        assert approved["status"] == "INDEX_PENDING"
        assert len(approved["transactions_committed"]) == 2
        assert approved["statement"]["reconciliation_status"] == "balanced"
        job = session.get(ImportJob, job_id)
        assert job.status == "INDEX_PENDING" and job.review_reasons == []
        assert [tx.amount_minor for tx in session.scalars(select(Transaction))] == [
            10000,
            -2450,
        ]
        assert len(list(session.scalars(select(Evidence)))) == 2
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

    with pytest.raises(ImportNotReviewableError), session_scope(settings) as session:
        service.review_import(session, settings, "default", job_id, action="approve")


def test_row_correction_reparses_and_recomputes_fingerprint(settings):
    account_id = _account_id(settings)
    rows = [
        ("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50"),
        ("06.01.2026", "06.01.2026", "Bistro Nord", "Dining", "R-2", "not-an-amount"),
    ]
    result = h.submit(
        settings,
        filename="row-fix.csv",
        data=h.csv_bytes(rows, opening="100,00", closing="65,50"),
        kind="csv",
        account_id=account_id,
        mapping=h.mapping_de(),
    )
    job_id = result["job_id"]
    assert service.process_import_job(settings, job_id) == "REVIEW_REQUIRED"
    detail = h.detail(settings, job_id)
    assert [reason["code"] for reason in detail["review_reasons"]] == ["ROW_PARSE_ERROR"]
    assert [row["status"] for row in detail["rows"]] == ["candidate", "needs_review"]
    bad_row = detail["rows"][1]
    bad_row_id = bad_row["id"]
    assert bad_row["fingerprint"] is None

    # Bad correction input is rejected with 422 and writes nothing.
    with pytest.raises(ValidationError), session_scope(settings) as session:
        service.review_import(
            session,
            settings,
            "default",
            job_id,
            action="correct",
            corrections=[{"row_id": bad_row_id, "booking_date": "not-a-date"}],
            reason="fix row",
        )
    with pytest.raises(ValidationError), session_scope(settings) as session:
        service.review_import(
            session,
            settings,
            "default",
            job_id,
            action="correct",
            corrections=[{"row_id": "missing", "amount": "-10.00"}],
            reason="fix row",
        )

    with session_scope(settings) as session:
        corrected = service.review_import(
            session,
            settings,
            "default",
            job_id,
            action="correct",
            corrections=[{"row_id": bad_row_id, "amount": "-10.00", "category": "other"}],
            reason="amount misread",
        )
        assert corrected["status"] == "RECONCILED"
        assert corrected["review_reasons"] == []
        fixed = corrected["rows"][1]
        assert fixed["amount_minor"] == -1000
        assert fixed["status"] == "candidate"
        assert fixed["revision"] == 2
        assert fixed["fingerprint"]
        assert fixed["fingerprint"] != bad_row["fingerprint"]
        assert fixed["category"] == "other"
        stored = session.get(StagingTransaction, bad_row_id)
        assert stored.status == "candidate"
        assert stored.raw["category_source"] == "user"
        correction = session.scalars(
            select(Correction).where(Correction.target_type == "staging_row")
        ).one()
        assert correction.target_id == bad_row_id
        assert correction.previous["amount_minor"] is None
        assert correction.corrected["amount_minor"] == -1000
        assert correction.previous["status"] == "needs_review"
        assert correction.corrected["status"] == "candidate"
        assert session.scalars(select(Transaction)).all() == []

    with session_scope(settings) as session:
        approved = service.review_import(
            session, settings, "default", job_id, action="approve"
        )
        assert approved["status"] == "INDEX_PENDING"
        transactions = list(
            session.scalars(select(Transaction).order_by(Transaction.booking_date))
        )
        assert [tx.amount_minor for tx in transactions] == [10000, -2450, -1000]
        tx = transactions[2]
        assert tx.category == "other" and tx.category_source == "user"
        assert tx.fingerprint == fixed["fingerprint"]


def test_opening_balance_continuation_and_mismatch(settings):
    account_id = _account_id(settings)
    mapping = h.mapping_de()

    def submit_statement(rows, opening, closing, filename):
        return h.submit(
            settings,
            filename=filename,
            data=h.csv_bytes(rows, opening=opening, closing=closing),
            kind="csv",
            account_id=account_id,
            mapping=mapping,
        )

    jan = submit_statement(
        [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "J-1", "-24,50")],
        "100,00",
        "75,50",
        "jan.csv",
    )
    assert service.process_import_job(settings, jan["job_id"]) == "INDEX_PENDING"
    feb = submit_statement(
        [("05.02.2026", "05.02.2026", "Nordwerk GmbH", "Salary", "F-1", "10,00")],
        "75,50",
        "85,50",
        "feb.csv",
    )
    assert service.process_import_job(settings, feb["job_id"]) == "INDEX_PENDING"
    with session_scope(settings) as session:
        transactions = list(
            session.scalars(select(Transaction).order_by(Transaction.booking_date))
        )
        assert [(tx.booking_date, tx.amount_minor) for tx in transactions] == [
            (date(2026, 1, 5), 10000),
            (date(2026, 1, 5), -2450),
            (date(2026, 2, 5), 1000),
        ]
        assert [tx.category for tx in transactions].count("opening_balance") == 1
        snapshots = list(
            session.scalars(select(BalanceSnapshot).order_by(BalanceSnapshot.period_start))
        )
        assert len(snapshots) == 2
        assert snapshots[1].opening_balance_minor == 7550
        assert snapshots[1].closing_balance_minor == 8550

    mar = submit_statement(
        [("05.03.2026", "05.03.2026", "Rheinmarkt", "Purchase", "M-1", "-10,00")],
        "80,00",
        "70,00",
        "mar.csv",
    )
    assert service.process_import_job(settings, mar["job_id"]) == "REVIEW_REQUIRED"
    with session_scope(settings) as session:
        job = session.get(ImportJob, mar["job_id"])
        assert [reason["code"] for reason in job.review_reasons] == [
            "OPENING_BALANCE_MISMATCH"
        ]
        assert len(list(session.scalars(select(Transaction)))) == 3
        detail = service.get_import_detail(session, settings, "default", mar["job_id"])
        assert detail["statement"]["reconciliation_status"] == "balanced"
    with pytest.raises(ReconciliationError) as excinfo, session_scope(settings) as session:
        service.review_import(session, settings, "default", mar["job_id"], action="approve")
    assert excinfo.value.status_code == 409
    assert "OPENING_BALANCE_MISMATCH" in {
        reason["code"] for reason in excinfo.value.details["reasons"]
    }
    with session_scope(settings) as session:
        assert len(list(session.scalars(select(Transaction)))) == 3


def test_duplicate_rows_require_review_and_block_approval(settings):
    account_id = _account_id(settings)
    rows = [
        ("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "D-1", "-10,00"),
        ("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "D-1", "-10,00"),
    ]
    result = h.submit(
        settings,
        filename="dup.csv",
        data=h.csv_bytes(rows, opening="100,00", closing="80,00"),
        kind="csv",
        account_id=account_id,
        mapping=h.mapping_de(),
    )
    status = service.process_import_job(settings, result["job_id"])
    assert status == "REVIEW_REQUIRED"
    with session_scope(settings) as session:
        job = session.get(ImportJob, result["job_id"])
        assert [reason["code"] for reason in job.review_reasons] == ["DUPLICATE_ROWS"]
        assert session.scalars(select(Transaction)).all() == []
    with pytest.raises(ReconciliationError) as excinfo, session_scope(settings) as session:
        service.review_import(
            session, settings, "default", result["job_id"], action="approve"
        )
    assert "DUPLICATE_ROWS" in {reason["code"] for reason in excinfo.value.details["reasons"]}
    with session_scope(settings) as session:
        assert session.scalars(select(Transaction)).all() == []


def test_overlapping_statement_approval_skips_existing_fingerprints(settings):
    account_id = _account_id(settings)
    mapping = h.mapping_de()
    first_rows = [
        ("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "A-1", "-24,50"),
        ("10.01.2026", "10.01.2026", "Bistro Nord", "Dining", "A-2", "-10,00"),
    ]
    first = h.submit(
        settings,
        filename="overlap-a.csv",
        data=h.csv_bytes(first_rows, opening="100,00", closing="65,50"),
        kind="csv",
        account_id=account_id,
        mapping=mapping,
    )
    assert service.process_import_job(settings, first["job_id"]) == "INDEX_PENDING"
    second_rows = first_rows + [
        ("20.01.2026", "20.01.2026", "Apotheke Mitte", "Health", "A-3", "5,00")
    ]
    second = h.submit(
        settings,
        filename="overlap-b.csv",
        data=h.csv_bytes(second_rows, opening="100,00", closing="70,50"),
        kind="csv",
        account_id=account_id,
        mapping=mapping,
    )
    assert service.process_import_job(settings, second["job_id"]) == "REVIEW_REQUIRED"
    with session_scope(settings) as session:
        job = session.get(ImportJob, second["job_id"])
        assert [reason["code"] for reason in job.review_reasons] == [
            "OVERLAPPING_STATEMENT"
        ]
        assert len(list(session.scalars(select(Transaction)))) == 3
    with session_scope(settings) as session:
        approved = service.review_import(
            session, settings, "default", second["job_id"], action="approve"
        )
        assert approved["status"] == "INDEX_PENDING"
        assert approved["result"]["rows_total"] == 3
        assert approved["result"]["rows_posted"] == 1
        assert approved["result"]["rows_skipped"] == 2
        assert approved["result"]["review"]["overlapping"] is True
        assert "OVERLAPPING_STATEMENT" in approved["result"]["review"]["overrides"]
        transactions = list(
            session.scalars(select(Transaction).order_by(Transaction.booking_date))
        )
        assert [tx.amount_minor for tx in transactions] == [10000, -2450, -1000, 500]
        fingerprints = [tx.fingerprint for tx in transactions]
        assert len(fingerprints) == len(set(fingerprints))
        rows = list(
            session.scalars(
                select(StagingTransaction).where(
                    StagingTransaction.document_id == approved["document_id"]
                )
            )
        )
        assert len(rows) == 3
        evidence_for_posted = session.scalars(
            select(Evidence).where(Evidence.transaction_id == transactions[-1].id)
        ).all()
        assert len(evidence_for_posted) == 1
        assert len(list(session.scalars(select(BalanceSnapshot)))) == 2
        assert session.scalar(select(ImportJob).where(ImportJob.id == first["job_id"])).status == "INDEX_PENDING"
        assert verify_audit_chain(session, "default")["valid"] is True


def test_concurrent_processing_no_duplicate_postings(settings):
    account_id = _account_id(settings)
    mapping = h.mapping_de()
    row = ("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "C-1", "-24,50")
    first = h.submit(
        settings,
        filename="concurrent-a.csv",
        data=h.csv_bytes([row], opening="100,00", closing="75,50"),
        kind="csv",
        account_id=account_id,
        mapping=mapping,
    )
    second = h.submit(
        settings,
        filename="concurrent-b.csv",
        data=h.csv_bytes([row], opening="100,00", closing="75,50") + b"\n",
        kind="csv",
        account_id=account_id,
        mapping=mapping,
    )
    assert first["job_id"] != second["job_id"]
    barrier = threading.Barrier(2)
    results: list[tuple[str, str]] = []
    errors: list[BaseException] = []

    def _worker(job_id: str):
        try:
            barrier.wait()
            results.append((job_id, service.process_import_job(settings, job_id)))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [
        threading.Thread(target=_worker, args=(first["job_id"],)),
        threading.Thread(target=_worker, args=(second["job_id"],)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    statuses = sorted(status for _, status in results)
    assert statuses == ["INDEX_PENDING", "REVIEW_REQUIRED"]
    with session_scope(settings) as session:
        transactions = list(session.scalars(select(Transaction)))
        assert len(transactions) == 2
        assert len({tx.fingerprint for tx in transactions}) == 2
        assert sorted(tx.amount_minor for tx in transactions) == [-2450, 10000]
        review_job = session.scalars(
            select(ImportJob).where(ImportJob.status == "REVIEW_REQUIRED")
        ).one()
        assert [reason["code"] for reason in review_job.review_reasons] == [
            "OVERLAPPING_STATEMENT"
        ]
        assert verify_audit_chain(session, "default")["valid"] is True


def test_auto_commit_false_reaches_reconciled_then_approve(settings):
    account_id = _account_id(settings)
    result = h.submit(
        settings,
        filename="manual.csv",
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
    assert service.process_import_job(settings, result["job_id"]) == "RECONCILED"
    with session_scope(settings) as session:
        job = session.get(ImportJob, result["job_id"])
        assert job.status == "RECONCILED" and job.auto_commit is False
        assert job.review_reasons == []
        assert session.scalars(select(Transaction)).all() == []
    with session_scope(settings) as session:
        approved = service.review_import(
            session, settings, "default", result["job_id"], action="approve"
        )
        assert approved["status"] == "INDEX_PENDING"
        assert len(approved["transactions_committed"]) == 2


def test_out_of_order_statement_is_blocked(settings):
    account_id = _account_id(settings)
    with session_scope(settings) as session:
        account = session.get(Account, account_id)
        post_transaction(
            session,
            "default",
            account=account,
            booking_date=date(2026, 2, 10),
            amount_minor=50000,
            currency="EUR",
            category="salary",
            description="Manual future booking",
            reference="M-1",
            source_kind="statement",
        )
    result = h.submit(
        settings,
        filename="out-of-order.csv",
        data=h.csv_bytes(
            [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "O-1", "-24,50")],
            opening="100,00",
            closing="75,50",
        ),
        kind="csv",
        account_id=account_id,
        mapping=h.mapping_de(),
    )
    assert service.process_import_job(settings, result["job_id"]) == "REVIEW_REQUIRED"
    with session_scope(settings) as session:
        job = session.get(ImportJob, result["job_id"])
        assert "OUT_OF_ORDER_STATEMENT" in {reason["code"] for reason in job.review_reasons}
        # Only the pre-existing manual transaction is present.
        assert len(list(session.scalars(select(Transaction)))) == 1
    with pytest.raises(ReconciliationError) as excinfo, session_scope(settings) as session:
        service.review_import(
            session, settings, "default", result["job_id"], action="approve"
        )
    assert "OUT_OF_ORDER_STATEMENT" in {
        reason["code"] for reason in excinfo.value.details["reasons"]
    }
    with session_scope(settings) as session:
        assert len(list(session.scalars(select(Transaction)))) == 1
        assert verify_audit_chain(session, "default")["valid"] is True


def test_ledger_verification_failure_rolls_back_and_requires_review(settings, monkeypatch):
    account_id = _account_id(settings)
    result = h.submit(
        settings,
        filename="verify-fail.csv",
        data=h.csv_bytes(
            [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "V-1", "-24,50")],
            opening="100,00",
            closing="75,50",
        ),
        kind="csv",
        account_id=account_id,
        mapping=h.mapping_de(),
    )
    # Simulate the post-posting verification seeing a different ledger balance.
    monkeypatch.setattr(
        "pvcfo.ingestion.pipeline.account_balance_minor",
        lambda *args, **kwargs: 0,
    )
    status = service.process_import_job(settings, result["job_id"])
    assert status == "REVIEW_REQUIRED"
    with session_scope(settings) as session:
        job = session.get(ImportJob, result["job_id"])
        assert [reason["code"] for reason in job.review_reasons] == [
            "CLOSING_BALANCE_MISMATCH"
        ]
        # All ledger effects were rolled back by the SAVEPOINT, but staging
        # rows, chunks and extraction state survive for the reviewer.
        assert session.scalars(select(Transaction)).all() == []
        assert session.scalars(select(Evidence)).all() == []
        assert session.scalars(select(BalanceSnapshot)).all() == []
        assert session.scalars(select(OutboxEvent)).all() == []
        assert len(list(session.scalars(select(StagingTransaction)))) == 1
        assert len(list(session.scalars(select(DocumentChunk)))) >= 1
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
        ]
        assert verify_audit_chain(session, "default")["valid"] is True


def test_review_permission_and_validation_errors(settings):
    account_id = _account_id(settings)
    result = h.submit(
        settings,
        filename="review.csv",
        data=h.csv_bytes(
            [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")],
            opening="100,00",
            closing="75,50",
        ),
        kind="csv",
        account_id=account_id,
        mapping=h.mapping_de(),
    )
    job_id = result["job_id"]
    # A RECEIVED job is not reviewable yet.
    with pytest.raises(ImportNotReviewableError), session_scope(settings) as session:
        service.review_import(session, settings, "default", job_id, action="approve")
    assert service.process_import_job(settings, job_id) == "INDEX_PENDING"
    with pytest.raises(ImportNotReviewableError), session_scope(settings) as session:
        service.review_import(session, settings, "default", job_id, action="correct", reason="x")
    with session_scope(settings) as session:
        with pytest.raises(ImportNotReviewableError):
            service.review_import(session, settings, "default", job_id, action="reject")
        session.rollback()
    with session_scope(settings) as session:
        with pytest.raises(ValidationError):
            service.review_import(
                session, settings, "default", job_id, action="not-an-action"
            )
        session.rollback()
    with pytest.raises(NotFoundError), session_scope(settings) as session:
        service.review_import(session, settings, "default", "missing", action="approve")
    with session_scope(settings) as session:
        assert verify_audit_chain(session, "default")["valid"] is True
