"""Generic CSV and receipt linking tests (no new cash movement for receipts)."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from pvcfo.audit.service import verify_audit_chain
from pvcfo.core.errors import ValidationError
from pvcfo.db.models import (
    Account,
    AuditEvent,
    BalanceSnapshot,
    Document,
    DocumentChunk,
    Evidence,
    ImportJob,
    OutboxEvent,
    Transaction,
)
from pvcfo.db.session import session_scope
from pvcfo.ingestion import service
from pvcfo.ledger.service import post_transaction
from tests.fixtures.ingestion import helpers as h


def _account(session, **overrides):
    return h.make_account(session, **overrides)


def _post_expense(session, account, *, amount_minor=-2450, day=date(2026, 1, 5), reference="R-1"):
    return post_transaction(
        session,
        "default",
        account=account,
        booking_date=day,
        amount_minor=amount_minor,
        currency=account.currency,
        category="groceries",
        description="Card purchase",
        counterparty_name="Rheinmarkt",
        reference=reference,
        source_kind="statement",
    )


def test_csv_account_ref_creates_account_and_commits(settings):
    result = h.submit_csv(
        settings,
        account_ref="DE89370400440532013000",
        rows=[
            ("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")
        ],
        opening="100,00",
        closing="75,50",
        filename="account-ref.csv",
    )
    status = service.process_import_job(settings, result["job_id"])
    assert status == "INDEX_PENDING"
    with session_scope(settings) as session:
        account = session.scalars(
            select(Account).where(Account.is_system.is_(False))
        ).one()
        assert account.name == "CSV Current ••••3000"
        assert account.kind == "asset" and account.currency == "EUR"
        assert account.identifier_masked == "DE89 •••• •••• 3000"
        assert account.identifier_hash
        txs = list(session.scalars(select(Transaction).order_by(Transaction.booking_date)))
        assert [tx.amount_minor for tx in txs] == [10000, -2450]
        assert {tx.source_kind for tx in txs} == {"csv", "opening_balance"}
    detail = h.detail(settings, result["job_id"])
    assert detail["kind"] == "csv"
    assert detail["document"]["template"] == "generic_csv"
    assert detail["statement"]["template"] == "generic_csv"
    assert detail["statement"]["account_ref_masked"] == "DE89 •••• •••• 3000"


def test_csv_missing_account_and_balances_review_then_resolve(settings):
    with session_scope(settings) as session:
        account_id = _account(session).id
    result = h.submit_csv(
        settings,
        rows=[("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")],
        opening=None,
        closing=None,
        filename="incomplete.csv",
    )
    job_id = result["job_id"]
    assert service.process_import_job(settings, job_id) == "REVIEW_REQUIRED"
    detail = h.detail(settings, job_id)
    codes = {reason["code"] for reason in detail["review_reasons"]}
    assert {"ACCOUNT_UNRESOLVED", "MISSING_BALANCES"} <= codes
    assert len(detail["rows"]) == 1
    assert detail["rows"][0]["status"] == "candidate"
    assert detail["statement"]["account_id"] is None
    with session_scope(settings) as session:
        assert session.scalars(select(Transaction)).all() == []
    with session_scope(settings) as session:
        corrected = service.review_import(
            session,
            settings,
            "default",
            job_id,
            action="correct",
            account_id=account_id,
            opening_balance="100.00",
            closing_balance="75.50",
            reason="assign account and balances",
        )
        assert corrected["status"] == "RECONCILED"
        assert corrected["review_reasons"] == []
        assert corrected["statement"]["account_id"] == account_id
        assert corrected["statement"]["opening_balance_minor"] == 10000
        assert corrected["statement"]["closing_balance_minor"] == 7550
        assert session.scalars(select(Transaction)).all() == []
    with session_scope(settings) as session:
        approved = service.review_import(
            session, settings, "default", job_id, action="approve"
        )
        assert approved["status"] == "INDEX_PENDING"
        assert len(approved["transactions_committed"]) == 2


def test_csv_currency_mismatch_can_be_corrected(settings):
    with session_scope(settings) as session:
        account_id = _account(session, currency="EUR").id
    result = h.submit_csv(
        settings,
        rows=[("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-10,00")],
        opening="100,00",
        closing="90,00",
        currency="USD",
        account_id=account_id,
        filename="usd.csv",
    )
    job_id = result["job_id"]
    assert service.process_import_job(settings, job_id) == "REVIEW_REQUIRED"
    detail = h.detail(settings, job_id)
    assert {reason["code"] for reason in detail["review_reasons"]} == {
        "ACCOUNT_CURRENCY_MISMATCH"
    }
    row_id = detail["rows"][0]["id"]
    with session_scope(settings) as session:
        corrected = service.review_import(
            session,
            settings,
            "default",
            job_id,
            action="correct",
            corrections=[{"row_id": row_id, "currency": "EUR"}],
            reason="currency column was wrong",
        )
        assert corrected["status"] == "RECONCILED"
        assert corrected["statement"]["currency"] == "EUR"
        assert corrected["rows"][0]["currency"] == "EUR"
    with session_scope(settings) as session:
        approved = service.review_import(
            session, settings, "default", job_id, action="approve"
        )
        assert approved["status"] == "INDEX_PENDING"
        txs = list(session.scalars(select(Transaction)))
        assert sorted(tx.amount_minor for tx in txs) == [-1000, 10000]


def test_csv_english_mapping_and_liability_sign(settings):
    with session_scope(settings) as session:
        account_id = _account(
            session,
            name="Card",
            kind="liability",
            subtype="credit_card",
            currency="USD",
        ).id
    mapping = h.mapping_en()
    result = h.submit(
        settings,
        filename="english.csv",
        data=(
            b"booking_date;value_date;counterparty;description;reference;amount;currency;"
            b"opening_balance;closing_balance\n"
            b"2026-01-05;2026-01-05;Rheinmarkt;Purchase;R-1;50.00;USD;100.00;150.00\n"
        ),
        kind="csv",
        account_id=account_id,
        mapping=mapping,
    )
    status = service.process_import_job(settings, result["job_id"])
    assert status == "INDEX_PENDING"
    detail = h.detail(settings, result["job_id"])
    assert detail["statement"]["balance_sign"] == -1
    assert detail["statement"]["currency"] == "USD"
    assert detail["rows"][0]["booking_date"] == "2026-01-05"
    assert detail["rows"][0]["amount_minor"] == 5000
    with session_scope(settings) as session:
        txs = list(session.scalars(select(Transaction).order_by(Transaction.booking_date)))
        assert [tx.amount_minor for tx in txs] == [-10000, -5000]
        snapshot = session.scalars(select(BalanceSnapshot)).one()
        assert snapshot.opening_balance_minor == -10000
        assert snapshot.closing_balance_minor == -15000


def test_receipt_auto_links_unique_transaction_without_cash_movement(settings):
    with session_scope(settings) as session:
        account = _account(session)
        transaction = _post_expense(session, account)
        transaction_id = transaction.id
    receipt_pdf = h.make_text_pdf_bytes(h.receipt_lines())
    result = h.submit(settings, filename="receipt.pdf", data=receipt_pdf)
    job_id = result["job_id"]
    assert service.process_import_job(settings, job_id) == "INDEX_PENDING"
    with session_scope(settings) as session:
        job = session.get(ImportJob, job_id)
        document = session.get(Document, job.document_id)
        assert job.kind == document.kind == "receipt"
        assert document.template == "receipt"
        assert job.status == document.status == "INDEX_PENDING"
        assert job.result["transactions_committed"] == []
        assert job.result["linked_transaction_id"] == transaction_id
        # No new cash movement: the only transaction is the original expense.
        assert len(list(session.scalars(select(Transaction)))) == 1
        receipt = (document.extraction_meta or {})["receipt"]
        assert receipt["merchant"] == "RHEINMARKT"
        assert receipt["total_minor"] == 2450
        assert receipt["currency"] == "EUR"
        assert receipt["date"] == "2026-01-05"
        assert receipt["linked_transaction_id"] == transaction_id
        assert receipt["matched_transaction_ids"] == [transaction_id]
        evidence = list(
            session.scalars(select(Evidence).where(Evidence.document_id == document.id))
        )
        assert len(evidence) == 1
        assert evidence[0].kind == "receipt"
        assert evidence[0].transaction_id == transaction_id
        assert evidence[0].snippet and "SUMME" in evidence[0].snippet
        assert evidence[0].text_span_start is not None
        assert list(session.scalars(select(DocumentChunk)))  # chunks for RAG
        outbox = list(session.scalars(select(OutboxEvent)))
        assert [event.event_type for event in outbox] == ["index.transaction", "index.document"]
        events = [
            event.event_type
            for event in session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == job_id)
                .order_by(AuditEvent.seq)
            )
        ]
        assert events == [
            "import.received",
            "import.extracted",
            "import.linked",
            "import.committed",
        ]
        assert verify_audit_chain(session, "default")["valid"] is True
    detail = h.detail(settings, job_id)
    assert detail["kind"] == "receipt"
    assert detail["statement"] is None
    assert detail["rows"] == []
    assert detail["receipt"]["linked_transaction_id"] == transaction_id
    assert detail["receipt"]["matched_transaction_ids"] == [transaction_id]
    assert all(
        reason["code"] not in {"RECEIPT_NO_MATCH", "RECEIPT_AMBIGUOUS_MATCH"}
        for reason in detail["review_reasons"]
    )


def test_receipt_no_match_and_ambiguous_then_manual_link(settings):
    with session_scope(settings) as session:
        account = _account(session)
        tx = _post_expense(session, account, amount_minor=-2450, reference="R-1")
        tx2 = _post_expense(session, account, amount_minor=-2450, reference="R-2")
        tx_ids = [tx.id, tx2.id]
    no_match_pdf = h.make_text_pdf_bytes(h.receipt_lines(total="99,99 EUR"))
    result = h.submit(settings, filename="no-match.pdf", data=no_match_pdf)
    assert service.process_import_job(settings, result["job_id"]) == "REVIEW_REQUIRED"
    noise = h.detail(settings, result["job_id"])
    assert [reason["code"] for reason in noise["review_reasons"]] == ["RECEIPT_NO_MATCH"]
    assert noise["receipt"]["matched_transaction_ids"] == []
    with session_scope(settings) as session:
        assert len(list(session.scalars(select(Transaction)))) == 2
        assert list(session.scalars(select(Evidence))) == []

    ambiguous_pdf = h.make_text_pdf_bytes(h.receipt_lines(reference="R-AMBIG"))
    result = h.submit(settings, filename="ambiguous.pdf", data=ambiguous_pdf)
    job_id = result["job_id"]
    assert service.process_import_job(settings, job_id) == "REVIEW_REQUIRED"
    detail = h.detail(settings, job_id)
    assert [reason["code"] for reason in detail["review_reasons"]] == [
        "RECEIPT_AMBIGUOUS_MATCH"
    ]
    assert set(detail["receipt"]["matched_transaction_ids"]) == set(tx_ids)
    assert detail["receipt"]["linked_transaction_id"] is None
    with session_scope(settings) as session:
        assert len(list(session.scalars(select(Transaction)))) == 2
        assert list(session.scalars(select(Evidence))) == []
    with pytest.raises(ValidationError), session_scope(settings) as session:
        service.review_import(
            session, settings, "default", job_id, action="approve"
        )
    with session_scope(settings) as session:
        linked = service.review_import(
            session,
            settings,
            "default",
            job_id,
            action="link",
            link_transaction_id=tx_ids[0],
        )
        assert linked["status"] == "INDEX_PENDING"
        assert linked["receipt"]["linked_transaction_id"] == tx_ids[0]
        assert len(list(session.scalars(select(Transaction)))) == 2
        evidence = list(session.scalars(select(Evidence)))
        assert len(evidence) == 1 and evidence[0].kind == "receipt"
        assert evidence[0].transaction_id == tx_ids[0]
        events = [
            event.event_type
            for event in session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == job_id)
                .order_by(AuditEvent.seq)
            )
        ]
        assert events[-2:] == ["import.linked", "import.committed"]
        assert verify_audit_chain(session, "default")["valid"] is True

    # A second receipt with the same key fields would use the remaining
    # unlinked transaction; after that no candidates remain, and a manual link
    # to an already-linked transaction is rejected.
    second = h.submit(
        settings,
        filename="second-receipt.pdf",
        data=h.make_text_pdf_bytes(h.receipt_lines(reference="R-SECOND")),
    )
    assert service.process_import_job(settings, second["job_id"]) == "INDEX_PENDING"
    with session_scope(settings) as session:
        assert len(list(session.scalars(select(Evidence)))) == 2
    third = h.submit(
        settings,
        filename="third-receipt.pdf",
        data=h.make_text_pdf_bytes(h.receipt_lines(reference="R-THIRD")),
    )
    assert service.process_import_job(settings, third["job_id"]) == "REVIEW_REQUIRED"
    with pytest.raises(ValidationError) as excinfo, session_scope(settings) as session:
        service.review_import(
            session,
            settings,
            "default",
            third["job_id"],
            action="link",
            link_transaction_id=tx_ids[0],
        )
    assert excinfo.value.code == "RECEIPT_LINK_DUPLICATE"
    with session_scope(settings) as session:
        assert len(list(session.scalars(select(Transaction)))) == 2


def test_receipt_ocr_image_low_confidence_manual_link(settings):
    with session_scope(settings) as session:
        account = _account(session)
        tx = _post_expense(session, account)
        tx_id = tx.id
    image = h.make_png_bytes(h.receipt_lines())
    strict = settings.model_copy(update={"review_confidence_threshold": 0.999})
    result = h.submit(strict, filename="receipt.png", data=image)
    status = service.process_import_job(strict, result["job_id"])
    if status == "FAILED":
        job, _ = h.job_and_document(strict, result["job_id"])
        if job is not None and job.error_code == "IMPORT_UNSUPPORTED":
            pytest.skip("Tesseract OCR is not available in this environment")
    detail = h.detail(strict, result["job_id"])
    if detail["receipt"] is None or detail["receipt"]["total_minor"] is None:
        pytest.skip("Tesseract OCR did not produce readable receipt fields")
    assert status == "REVIEW_REQUIRED"
    codes = {reason["code"] for reason in detail["review_reasons"]}
    assert "LOW_CONFIDENCE" in codes
    assert detail["receipt"]["matched_transaction_ids"] == [tx_id]
    with session_scope(strict) as session:
        linked = service.review_import(
            session,
            strict,
            "default",
            result["job_id"],
            action="link",
            link_transaction_id=tx_id,
        )
        assert linked["status"] == "INDEX_PENDING"
        assert len(list(session.scalars(select(Transaction)))) == 1
        evidence = list(session.scalars(select(Evidence)))
        assert len(evidence) == 1 and evidence[0].kind == "receipt"
