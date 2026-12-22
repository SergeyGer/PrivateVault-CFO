"""Reconciliation, ledger commit and receipt linking for ingestion.

The functions here participate in the caller's SQLAlchemy session and never
commit: the service layer owns transaction boundaries so that postings,
evidence, snapshots, outbox rows, audit events and job/document state commit
atomically.  Any reconciliation mismatch raises
:class:`pvcfo.core.errors.ReconciliationError` before a ledger change is kept;
the caller is expected to wrap the commit attempt in a savepoint (auto-commit
flow) or roll back its transaction (review flow).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from pvcfo.audit.service import append_audit_event
from pvcfo.config import Settings
from pvcfo.core.canonical import new_id, sha256_json
from pvcfo.core.categories import category_type, normalise_category
from pvcfo.core.errors import ReconciliationError, ValidationError
from pvcfo.core.timeutil import utcnow
from pvcfo.db.models import (
    Account,
    BalanceSnapshot,
    Document,
    Evidence,
    ImportJob,
    OutboxEvent,
    StagingTransaction,
    StatementExtract,
    Transaction,
)
from pvcfo.ingestion import adapters
from pvcfo.ingestion.common import (
    INDEX_PENDING,
    OVERRIDABLE_REASONS,
    load_extract_notes,
    make_reason,
    reason_codes,
)
from pvcfo.ingestion.parsers import CSV_TEMPLATE
from pvcfo.ledger.errors import DuplicateTransactionError
from pvcfo.ledger.service import (
    account_balance_minor,
    balance_before,
    find_existing_fingerprints,
    post_opening_balance,
    post_transaction,
    transaction_fingerprint,
)

logger = logging.getLogger("pvcfo.ingestion")

RECEIPT_DATE_WINDOW_DAYS = 3


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


@dataclass
class Evaluation:
    reasons: list[dict[str, Any]] = field(default_factory=list)
    account: Account | None = None
    ledger_opening: int | None = None
    ledger_closing: int | None = None
    computed_closing_minor: int | None = None
    statement_balanced: bool | None = None
    all_rows_parsed: bool = False
    rows_currency_consistent: bool = False
    has_history: bool | None = None
    prior_balance: int | None = None
    opening_required: bool = False
    existing_fingerprints: set[str] = field(default_factory=set)
    duplicate_row_indexes: list[int] = field(default_factory=list)
    predicted_closing: int | None = None
    reconciliation_status: str = "pending"

    @property
    def codes(self) -> list[str]:
        return reason_codes(self.reasons)

    @property
    def clean(self) -> bool:
        return not self.reasons

    @property
    def overridable_only(self) -> bool:
        return bool(self.reasons) and all(
            str(reason.get("code")) in OVERRIDABLE_REASONS for reason in self.reasons
        )

    def blocking_reasons(self) -> list[dict[str, Any]]:
        return [
            reason
            for reason in self.reasons
            if str(reason.get("code")) not in OVERRIDABLE_REASONS
        ]


def _normalise_fp_part(value: str | None) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().lower().split())


def _row_identity(row: StagingTransaction) -> str:
    return (
        _normalise_fp_part(row.external_tx_id)
        or _normalise_fp_part(row.reference)
        or _normalise_fp_part(row.description)
    )


def row_ledger_amount(extract: StatementExtract, row: StagingTransaction) -> int | None:
    if row.amount_minor is None:
        return None
    return int(extract.balance_sign) * int(row.amount_minor)


def compute_row_fingerprint(
    extract: StatementExtract, row: StagingTransaction, account: Account
) -> str | None:
    """Recompute the ledger fingerprint for a staging row."""
    amount = row_ledger_amount(extract, row)
    currency = extract.currency or account.currency
    if row.booking_date is None or amount is None or not currency:
        return None
    return transaction_fingerprint(
        account.id,
        row.booking_date,
        amount,
        currency,
        reference=row.reference,
        description=row.description,
        external_tx_id=row.external_tx_id,
    )


def recompute_row_fingerprints(
    extract: StatementExtract, rows: list[StagingTransaction], account: Account | None
) -> None:
    for row in rows:
        if account is None:
            row.fingerprint = None
        else:
            row.fingerprint = compute_row_fingerprint(extract, row, account)


# ---------------------------------------------------------------------------
# Ledger state helpers
# ---------------------------------------------------------------------------


def _count_transactions(
    session: Session,
    workspace_id: str,
    account_id: str,
    *,
    start: date | None = None,
    end: date | None = None,
    after: date | None = None,
) -> int:
    statement = (
        select(func.count())
        .select_from(Transaction)
        .where(
            Transaction.workspace_id == workspace_id,
            Transaction.account_id == account_id,
            Transaction.status == "committed",
        )
    )
    if start is not None:
        statement = statement.where(Transaction.booking_date >= start)
    if end is not None:
        statement = statement.where(Transaction.booking_date <= end)
    if after is not None:
        statement = statement.where(Transaction.booking_date > after)
    return int(session.scalar(statement) or 0)


def opening_state(
    session: Session, workspace_id: str, account_id: str, period_start: date
) -> tuple[int, bool]:
    """Return ``(prior_balance, has_history)`` at the start of a period.

    ``prior_balance`` is the ledger balance strictly before ``period_start``
    plus any existing opening-balance transactions dated exactly on the period
    start (ledger ``balance_before`` excludes the on-date rows).  ``has_history``
    is true when the account already has any committed transaction on or before
    the period start; in that case the printed opening must match the ledger
    instead of inserting a new opening-balance transaction.
    """
    prior = int(balance_before(session, workspace_id, account_id, period_start))
    opening_on_start = session.scalar(
        select(func.coalesce(func.sum(Transaction.amount_minor), 0)).where(
            Transaction.workspace_id == workspace_id,
            Transaction.account_id == account_id,
            Transaction.status == "committed",
            Transaction.booking_date == period_start,
            Transaction.category == "opening_balance",
        )
    )
    prior += int(opening_on_start or 0)
    has_history = (
        _count_transactions(session, workspace_id, account_id, end=period_start) > 0
    )
    return prior, has_history


def existing_regular_in_period(
    session: Session, workspace_id: str, account_id: str, start: date, end: date
) -> int:
    """Sum of existing non-opening-on-start movements within the period."""
    value = session.scalar(
        select(func.coalesce(func.sum(Transaction.amount_minor), 0)).where(
            Transaction.workspace_id == workspace_id,
            Transaction.account_id == account_id,
            Transaction.status == "committed",
            Transaction.booking_date >= start,
            Transaction.booking_date <= end,
            or_(
                Transaction.category != "opening_balance",
                Transaction.booking_date != start,
            ),
        )
    )
    return int(value or 0)


# ---------------------------------------------------------------------------
# Statement evaluation
# ---------------------------------------------------------------------------


def evaluate_statement(
    session: Session,
    settings: Settings,
    *,
    document: Document,
    extract: StatementExtract,
    rows: list[StagingTransaction],
    account: Account | None,
    mapping: dict | None = None,
) -> Evaluation:
    """Evaluate every auto-commit/link precondition and collect review reasons."""
    ev = Evaluation(account=account)
    seen: set[str] = set()

    def add(code: str, message: str | None = None, field: str | None = None) -> None:
        if code in seen:
            return
        seen.add(code)
        ev.reasons.append(make_reason(code, message, field))

    notes = load_extract_notes(extract.notes)
    has_opening = bool(notes.get("has_opening", True))
    has_closing = bool(notes.get("has_closing", True))
    has_period = bool(
        notes.get(
            "has_period",
            extract.period_start is not None and extract.period_end is not None,
        )
    )
    confidence = float(extract.confidence if extract.confidence is not None else 0.0)
    if confidence < float(settings.review_confidence_threshold):
        add("LOW_CONFIDENCE", field="confidence")
    # Statement templates have an explicit default currency; CSV imports only
    # know their currency when the mapping/rows/account provide one.
    currency_known = bool(extract.currency) and (
        extract.template != CSV_TEMPLATE
        or bool(notes.get("has_currency", bool(extract.currency)))
    )
    if not currency_known:
        add("MISSING_CURRENCY", field="currency")
    if extract.period_start is None or extract.period_end is None or not has_period:
        add("MISSING_PERIOD", field="period")
    if not has_opening:
        add("MISSING_BALANCES", field="opening_balance")
    elif not has_closing:
        add("MISSING_BALANCES", field="closing_balance")

    header_errors = [str(item) for item in (notes.get("header_errors") or [])]
    if header_errors:
        if extract.template == CSV_TEMPLATE:
            add("CSV_MAPPING_ERROR", field=header_errors[0][:60])
        else:
            add("HEADER_PARSE_ERROR", field=header_errors[0][:60])

    row_errors = [
        row.row_index
        for row in rows
        if row.status == "needs_review"
        or row.booking_date is None
        or row.amount_minor is None
    ]
    if row_errors:
        add("ROW_PARSE_ERROR", f"{len(row_errors)} row(s) require review", field="rows")
    ev.all_rows_parsed = not row_errors

    row_currencies = {row.currency for row in rows if row.currency}
    rows_currency_ok = currency_known
    if currency_known:
        if len(row_currencies) > 1:
            rows_currency_ok = False
            add("MIXED_CURRENCY", field="currency")
        if any(row.currency and row.currency != extract.currency for row in rows):
            rows_currency_ok = False
            add("MIXED_CURRENCY", field="currency")
    else:
        rows_currency_ok = False

    if account is None:
        add("ACCOUNT_UNRESOLVED", field="account_id")
    else:
        if currency_known and account.currency != extract.currency:
            add("ACCOUNT_CURRENCY_MISMATCH", field="account_id")
            rows_currency_ok = False
        if account.kind != extract.account_kind:
            add("ACCOUNT_KIND_MISMATCH", field="account_id")
    ev.rows_currency_consistent = rows_currency_ok

    # Statement-term arithmetic (printed opening + rows == printed closing).
    if (
        has_opening
        and has_closing
        and currency_known
        and ev.all_rows_parsed
        and rows_currency_ok
    ):
        rows_total = sum(int(row.amount_minor or 0) for row in rows)
        ev.computed_closing_minor = int(extract.opening_balance_minor) + rows_total
        ev.statement_balanced = ev.computed_closing_minor == int(
            extract.closing_balance_minor
        )
        if not ev.statement_balanced:
            add("CLOSING_BALANCE_MISMATCH", field="closing_balance")

    # Duplicate rows within the statement (business identity mirroring the
    # ledger fingerprint inputs; independent of whether the account resolved).
    seen_keys: dict[tuple, int] = {}
    duplicate_indexes: list[int] = []
    for row in rows:
        if row.booking_date is None or row.amount_minor is None:
            continue
        key = (
            row.booking_date,
            int(extract.balance_sign) * int(row.amount_minor),
            row.currency or extract.currency,
            _row_identity(row),
        )
        if key in seen_keys:
            duplicate_indexes.append(row.row_index)
        else:
            seen_keys[key] = row.row_index
    if duplicate_indexes:
        ev.duplicate_row_indexes = duplicate_indexes
        add("DUPLICATE_ROWS", "Identical rows appear more than once", field="rows")

    if account is not None:
        recompute_row_fingerprints(extract, rows, account)
        fingerprints = [row.fingerprint for row in rows if row.fingerprint]
        ev.existing_fingerprints = find_existing_fingerprints(
            session, account.workspace_id, account.id, fingerprints
        )
        if len(set(fingerprints)) != len(fingerprints) and not duplicate_indexes:
            ev.duplicate_row_indexes = [
                row.row_index for row in rows if row.fingerprint
            ]
            add("DUPLICATE_ROWS", "Identical rows appear more than once", field="rows")
        if ev.existing_fingerprints:
            add("OVERLAPPING_STATEMENT", field="rows")
        if has_period and extract.period_start and extract.period_end:
            if _count_transactions(
                session,
                account.workspace_id,
                account.id,
                start=extract.period_start,
                end=extract.period_end,
            ):
                add("OVERLAPPING_STATEMENT", field="period")
            if _count_transactions(
                session, account.workspace_id, account.id, after=extract.period_end
            ):
                add("OUT_OF_ORDER_STATEMENT", field="period_end")

        ledger_ok = (
            has_opening
            and has_closing
            and currency_known
            and extract.currency == account.currency
            and extract.account_kind == account.kind
            and has_period
            and extract.period_start is not None
            and extract.period_end is not None
        )
        if ledger_ok:
            assert extract.period_start is not None and extract.period_end is not None
            ev.ledger_opening = int(extract.balance_sign) * int(
                extract.opening_balance_minor
            )
            ev.ledger_closing = int(extract.balance_sign) * int(
                extract.closing_balance_minor
            )
            prior, has_history = opening_state(
                session,
                account.workspace_id,
                account.id,
                extract.period_start,
            )
            ev.prior_balance = prior
            ev.has_history = has_history
            opening_mismatch = has_history and prior != ev.ledger_opening
            if opening_mismatch:
                add("OPENING_BALANCE_MISMATCH", field="opening_balance")
            ev.opening_required = (not has_history) and ev.ledger_opening != 0
            if ev.all_rows_parsed and rows_currency_ok and not opening_mismatch:
                existing_regular = existing_regular_in_period(
                    session,
                    account.workspace_id,
                    account.id,
                    extract.period_start,
                    extract.period_end,
                )
                opening_post = 0 if has_history else ev.ledger_opening
                new_rows_sum = 0
                for row in rows:
                    if row.fingerprint and row.fingerprint in ev.existing_fingerprints:
                        continue
                    new_rows_sum += int(extract.balance_sign) * int(
                        row.amount_minor or 0
                    )
                predicted = prior + opening_post + existing_regular + new_rows_sum
                ev.predicted_closing = predicted
                if predicted != ev.ledger_closing:
                    add("CLOSING_BALANCE_MISMATCH", field="closing_balance")

    if not (
        has_opening
        and has_closing
        and currency_known
        and ev.all_rows_parsed
        and rows_currency_ok
    ):
        ev.reconciliation_status = "pending"
    elif ev.statement_balanced is True:
        ev.reconciliation_status = "balanced"
    elif ev.statement_balanced is False:
        ev.reconciliation_status = "mismatch"
    else:
        ev.reconciliation_status = "pending"
    return ev


def apply_evaluation(
    extract: StatementExtract, rows: list[StagingTransaction], evaluation: Evaluation
) -> None:
    """Persist evaluation-derived flags back onto the statement extract."""
    notes = load_extract_notes(extract.notes)
    notes["computed_closing_minor"] = evaluation.computed_closing_minor
    extract.notes = _dump_notes(notes)
    extract.reconciliation_status = evaluation.reconciliation_status
    extract.rows_count = len(rows)
    extract.account_id = (
        evaluation.account.id if evaluation.account is not None else extract.account_id
    )


def _dump_notes(notes: dict[str, Any]) -> str:
    from pvcfo.ingestion.common import dump_extract_notes

    return dump_extract_notes(notes)


# ---------------------------------------------------------------------------
# Document index outbox
# ---------------------------------------------------------------------------


def ensure_document_index_event(
    session: Session, *, document: Document, workspace_id: str | None = None
) -> OutboxEvent:
    workspace = workspace_id or document.workspace_id
    revision = max(int(document.revision or 1), 1)
    existing = session.scalars(
        select(OutboxEvent).where(
            OutboxEvent.event_type == "index.document",
            OutboxEvent.entity_id == document.id,
            OutboxEvent.revision == revision,
        )
    ).first()
    if existing is not None:
        return existing
    event = OutboxEvent(
        id=new_id(),
        workspace_id=workspace,
        event_type="index.document",
        entity_id=document.id,
        revision=revision,
        payload={
            "document_id": document.id,
            "workspace_id": workspace,
            "kind": document.kind,
            "sha256": document.sha256,
            "page_count": document.page_count,
            "revision": revision,
        },
        status="pending",
        available_at=utcnow(),
    )
    session.add(event)
    session.flush()
    return event


def _audit(
    session: Session,
    settings: Settings,
    job: ImportJob,
    event_type: str,
    *,
    actor: str,
    payload: dict[str, Any] | None = None,
) -> None:
    append_audit_event(
        session,
        job.workspace_id,
        event_type,
        correlation_id=job.id,
        actor=actor,
        payload=dict(payload or {}),
        settings=settings,
    )


# ---------------------------------------------------------------------------
# Statement commit
# ---------------------------------------------------------------------------


def _new_evidence(
    session: Session,
    *,
    settings: Settings,
    document: Document,
    transaction_id: str | None,
    kind: str,
    evidence: dict[str, Any] | None,
) -> Evidence:
    data = dict(evidence or {})
    snippet = data.get("snippet")
    masked = data.get("masked_snippet")
    if snippet and masked is None:
        masked = adapters.mask_text_value(str(snippet), settings)
    ev = Evidence(
        id=new_id(),
        workspace_id=document.workspace_id,
        document_id=document.id,
        transaction_id=transaction_id,
        kind=kind,
        page=data.get("page"),
        bbox=data.get("bbox"),
        text_span_start=data.get("text_span_start"),
        text_span_end=data.get("text_span_end"),
        snippet=snippet,
        masked_snippet=masked,
        confidence=data.get("confidence"),
    )
    session.add(ev)
    return ev


def _reconciliation_error(
    reasons: list[dict[str, Any]], computed: int | None = None
) -> ReconciliationError:
    details: dict[str, Any] = {"reasons": reasons}
    if computed is not None:
        details["computed_closing_balance_minor"] = computed
    return ReconciliationError("Statement does not reconcile", details=details)


def commit_statement(
    session: Session,
    settings: Settings,
    *,
    job: ImportJob,
    document: Document,
    extract: StatementExtract,
    rows: list[StagingTransaction],
    account: Account | None,
    allow_existing: bool = False,
    actor: str = "system:ingestion",
    review_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Post a reconciled statement atomically (caller owns the transaction).

    Raises :class:`ReconciliationError` on any mismatch.  When called from the
    automatic processing path the service wraps this call in a SAVEPOINT so
    staging artifacts survive a failed commit while all ledger effects are
    rolled back.
    """
    notes = load_extract_notes(extract.notes)
    has_opening = bool(notes.get("has_opening", True))
    has_closing = bool(notes.get("has_closing", True))
    has_period = bool(notes.get("has_period", False))

    def fail(code: str, field: str | None = None) -> None:
        raise _reconciliation_error([make_reason(code, field=field)])

    if account is None:
        fail("ACCOUNT_UNRESOLVED", "account_id")
    assert account is not None
    if extract.currency is None:
        fail("MISSING_CURRENCY", "currency")
    if not has_opening:
        fail("MISSING_BALANCES", "opening_balance")
    if not has_closing:
        fail("MISSING_BALANCES", "closing_balance")
    if not has_period or extract.period_start is None or extract.period_end is None:
        fail("MISSING_PERIOD", "period")
    assert extract.period_start is not None and extract.period_end is not None
    if account.currency != extract.currency:
        fail("ACCOUNT_CURRENCY_MISMATCH", "account_id")
    if account.kind != extract.account_kind:
        fail("ACCOUNT_KIND_MISMATCH", "account_id")
    if account.workspace_id != job.workspace_id:
        fail("ACCOUNT_UNRESOLVED", "account_id")

    bad_rows = [
        row
        for row in rows
        if row.status == "needs_review"
        or row.booking_date is None
        or row.amount_minor is None
        or (row.currency or extract.currency) != extract.currency
    ]
    computed_closing: int | None = None
    if bad_rows:
        fail("ROW_PARSE_ERROR", "rows")
    rows_total = sum(int(row.amount_minor or 0) for row in rows)
    computed_closing = int(extract.opening_balance_minor) + rows_total
    if computed_closing != int(extract.closing_balance_minor) or not has_opening or not has_closing:
        raise _reconciliation_error(
            [make_reason("CLOSING_BALANCE_MISMATCH", field="closing_balance")],
            computed=computed_closing,
        )

    ledger_opening = int(extract.balance_sign) * int(extract.opening_balance_minor)
    ledger_closing = int(extract.balance_sign) * int(extract.closing_balance_minor)

    recompute_row_fingerprints(extract, rows, account)
    fingerprints = [row.fingerprint for row in rows]
    if any(fp is None for fp in fingerprints):
        fail("ROW_PARSE_ERROR", "rows")
    concrete = [str(fp) for fp in fingerprints if fp]
    if len(set(concrete)) != len(concrete):
        fail("DUPLICATE_ROWS", "rows")
    existing = find_existing_fingerprints(
        session, job.workspace_id, account.id, concrete
    )
    if existing and not allow_existing:
        fail("OVERLAPPING_STATEMENT", "rows")

    prior, has_history = opening_state(
        session, job.workspace_id, account.id, extract.period_start
    )
    if has_history and prior != ledger_opening:
        fail("OPENING_BALANCE_MISMATCH", "opening_balance")

    transaction_ids: list[str] = []
    posted_rows = 0
    skipped_rows = 0
    opening_tx_id: str | None = None
    if has_history:
        opening_post = 0
    else:
        opening_post = ledger_opening
    if not has_history and opening_post != 0:
        try:
            opening_tx = post_opening_balance(
                session,
                job.workspace_id,
                account=account,
                amount_minor=opening_post,
                as_of_date=extract.period_start,
                document_id=document.id,
            )
        except DuplicateTransactionError as exc:
            raise _reconciliation_error(
                [make_reason("OPENING_BALANCE_MISMATCH", field="opening_balance")]
            ) from exc
        opening_tx_id = opening_tx.id
        transaction_ids.append(opening_tx.id)
        opening_evidence = document.extraction_meta.get("opening_evidence") if isinstance(
            document.extraction_meta, dict
        ) else None
        if not opening_evidence:
            opening_evidence = {
                "page": 1,
                "snippet": "opening balance",
                "masked_snippet": "opening balance",
                "confidence": 1.0,
                "method": "csv" if extract.template == CSV_TEMPLATE else "text",
            }
        _new_evidence(
            session,
            settings=settings,
            document=document,
            transaction_id=opening_tx.id,
            kind="opening_balance",
            evidence=opening_evidence,
        )

    source_kind = "csv" if extract.template == CSV_TEMPLATE else "statement"
    for row, fp in zip(rows, concrete, strict=False):
        if fp in existing:
            # Only reachable when allow_existing (approved overlap).
            skipped_rows += 1
            continue
        assert row.booking_date is not None and row.amount_minor is not None
        ledger_amount = int(extract.balance_sign) * int(row.amount_minor)
        category = normalise_category(row.category)
        raw = row.raw if isinstance(row.raw, dict) else {}
        category_source = str(raw.get("category_source") or "rule")
        if category_source not in {"rule", "llm", "user"}:
            category_source = "rule"
        try:
            transaction = post_transaction(
                session,
                job.workspace_id,
                account=account,
                booking_date=row.booking_date,
                amount_minor=ledger_amount,
                currency=account.currency,
                category=category,
                description=row.description,
                counterparty_name=row.counterparty,
                reference=row.reference,
                document_id=document.id,
                value_date=row.value_date or row.booking_date,
                external_tx_id=row.external_tx_id,
                source_kind=source_kind,
                category_source=category_source,
                category_confidence=row.category_confidence,
                fingerprint=fp,
            )
        except DuplicateTransactionError as exc:
            if allow_existing and fp in existing:
                skipped_rows += 1
                continue
            raise _reconciliation_error(
                [make_reason("OVERLAPPING_STATEMENT", field="rows")]
            ) from exc
        transaction_ids.append(transaction.id)
        posted_rows += 1
        _new_evidence(
            session,
            settings=settings,
            document=document,
            transaction_id=transaction.id,
            kind="statement_row",
            evidence=row.evidence if isinstance(row.evidence, dict) else {},
        )

    session.flush()
    actual_closing = int(
        account_balance_minor(
            session, job.workspace_id, account.id, as_of=extract.period_end
        )
    )
    if actual_closing != ledger_closing:
        raise _reconciliation_error(
            [
                make_reason(
                    "CLOSING_BALANCE_MISMATCH",
                    "The ledger balance at period end does not match the statement closing balance",
                    field="closing_balance",
                )
            ],
            computed=computed_closing,
        )

    snapshot = BalanceSnapshot(
        id=new_id(),
        workspace_id=job.workspace_id,
        account_id=account.id,
        document_id=document.id,
        period_start=extract.period_start,
        period_end=extract.period_end,
        as_of_date=extract.period_end,
        opening_balance_minor=ledger_opening,
        closing_balance_minor=ledger_closing,
        currency=extract.currency,
        reconciled=True,
    )
    session.add(snapshot)
    ensure_document_index_event(session, document=document)
    extract.reconciliation_status = "balanced"
    extract.account_id = account.id

    result = dict(job.result or {})
    result.update(
        {
            "rows_total": len(rows),
            "rows_posted": posted_rows,
            "rows_skipped": skipped_rows,
            "rows_skipped_existing": skipped_rows,
            "opening_balance_transaction_id": opening_tx_id,
            "opening_balance_posted": opening_tx_id is not None,
            "transactions_committed": transaction_ids,
            "rows_digest": sha256_json(concrete),
            "account_id": account.id,
            "template": extract.template,
        }
    )
    if review_meta:
        result["review"] = dict(review_meta)
    job.result = result
    job.status = INDEX_PENDING
    job.error_code = None
    job.error_message = None
    job.review_reasons = []
    document.status = INDEX_PENDING
    document.error_code = None
    document.review_reasons = []
    session.flush()

    _audit(
        session,
        settings,
        job,
        "import.committed",
        actor=actor,
        payload={
            "job_id": job.id,
            "document_id": document.id,
            "kind": document.kind,
            "template": extract.template,
            "rows_total": len(rows),
            "rows_posted": posted_rows,
            "rows_skipped": skipped_rows,
            "opening_balance_posted": opening_tx_id is not None,
            "transactions_committed": len(transaction_ids),
            "rows_digest": sha256_json(concrete),
            "document_sha256": document.sha256,
            "account_id": account.id,
            "review": dict(review_meta or {}),
        },
    )
    return result


# ---------------------------------------------------------------------------
# Receipts
# ---------------------------------------------------------------------------


def _normalise_merchant(value: str | None) -> str:
    from pvcfo.core.categories import normalise_merchant_text

    return normalise_merchant_text(value)


def _merchant_matches(receipt_merchant: str | None, transaction: Transaction) -> bool:
    receipt_norm = _normalise_merchant(receipt_merchant)
    counterparty_norm = _normalise_merchant(transaction.counterparty_name)
    if not receipt_norm or not counterparty_norm:
        return False
    return receipt_norm in counterparty_norm or counterparty_norm in receipt_norm


def _receipt_expense_category_allowed(category: str) -> bool:
    normalized = normalise_category(category)
    if normalized in {"transfer", "opening_balance", "fx_clearing"}:
        return False
    return category_type(normalized) not in {"income", "equity", "transfer"}


def _receipt_already_linked(
    session: Session, *, workspace_id: str, transaction_id: str, document_id: str
) -> bool:
    existing = session.scalars(
        select(Evidence.id).where(
            Evidence.workspace_id == workspace_id,
            Evidence.transaction_id == transaction_id,
            Evidence.kind == "receipt",
            Evidence.document_id != document_id,
        )
    ).first()
    return existing is not None


def find_receipt_candidates(
    session: Session,
    *,
    workspace_id: str,
    document_id: str,
    merchant: str | None,
    receipt_date: date | None,
    total_minor: int | None,
    currency: str | None,
) -> list[Transaction]:
    """Return committed expense transactions matching a receipt."""
    if not merchant or receipt_date is None or total_minor is None or not currency:
        return []
    if total_minor == 0:
        return []
    lower = receipt_date - timedelta(days=RECEIPT_DATE_WINDOW_DAYS)
    upper = receipt_date + timedelta(days=RECEIPT_DATE_WINDOW_DAYS)
    rows = list(
        session.scalars(
            select(Transaction)
            .where(
                Transaction.workspace_id == workspace_id,
                Transaction.status == "committed",
                Transaction.currency == currency,
                Transaction.booking_date >= lower,
                Transaction.booking_date <= upper,
            )
            .order_by(
                Transaction.booking_date.asc(),
                Transaction.created_at.asc(),
                Transaction.id.asc(),
            )
        )
    )
    candidates: list[Transaction] = []
    for transaction in rows:
        if abs(int(transaction.amount_minor)) != abs(int(total_minor)):
            continue
        if not _receipt_expense_category_allowed(transaction.category):
            continue
        if not _merchant_matches(merchant, transaction):
            continue
        if _receipt_already_linked(
            session,
            workspace_id=workspace_id,
            transaction_id=transaction.id,
            document_id=document_id,
        ):
            continue
        candidates.append(transaction)
    return candidates


def validate_receipt_link(
    session: Session,
    *,
    workspace_id: str,
    document_id: str,
    transaction_id: str,
    currency: str | None,
    total_minor: int | None,
    receipt_date: date | None,
    merchant: str | None = None,
    require_merchant: bool = False,
) -> Transaction:
    transaction = session.get(Transaction, transaction_id)
    if (
        transaction is None
        or transaction.workspace_id != workspace_id
        or transaction.status != "committed"
    ):
        raise ValidationError(
            "Link target is not a committed transaction in this workspace",
            code="RECEIPT_LINK_INVALID",
        )
    if currency and transaction.currency != currency:
        raise ValidationError(
            "Receipt currency does not match the transaction currency",
            code="RECEIPT_LINK_INVALID",
        )
    if total_minor is None or abs(int(transaction.amount_minor)) != abs(
        int(total_minor)
    ):
        raise ValidationError(
            "Receipt total does not match the transaction amount",
            code="RECEIPT_LINK_INVALID",
        )
    if receipt_date is None or abs(
        (transaction.booking_date - receipt_date).days
    ) > RECEIPT_DATE_WINDOW_DAYS:
        raise ValidationError(
            "Transaction date is outside the receipt matching window",
            code="RECEIPT_LINK_INVALID",
        )
    if not _receipt_expense_category_allowed(transaction.category):
        raise ValidationError(
            "Receipts can only link to expense transactions",
            code="RECEIPT_LINK_INVALID",
        )
    if require_merchant and not _merchant_matches(merchant, transaction):
        raise ValidationError(
            "Receipt merchant does not match the transaction counterparty",
            code="RECEIPT_LINK_INVALID",
        )
    if _receipt_already_linked(
        session,
        workspace_id=workspace_id,
        transaction_id=transaction.id,
        document_id=document_id,
    ):
        raise ValidationError(
            "Transaction is already linked to another receipt",
            code="RECEIPT_LINK_DUPLICATE",
        )
    return transaction


def _receipt_meta_copy(document: Document) -> dict[str, Any]:
    meta = document.extraction_meta if isinstance(document.extraction_meta, dict) else {}
    receipt = meta.get("receipt") if isinstance(meta.get("receipt"), dict) else {}
    return dict(receipt)


def _store_receipt_meta(document: Document, receipt: dict[str, Any]) -> None:
    meta = dict(document.extraction_meta or {})
    meta["receipt"] = receipt
    document.extraction_meta = meta


def commit_receipt_link(
    session: Session,
    settings: Settings,
    *,
    job: ImportJob,
    document: Document,
    transaction: Transaction,
    method: str,
    actor: str = "system:ingestion",
    review_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attach a receipt to an existing transaction and finalize the job."""
    receipt = _receipt_meta_copy(document)
    already_linked = session.scalars(
        select(Evidence.id).where(
            Evidence.workspace_id == job.workspace_id,
            Evidence.transaction_id == transaction.id,
            Evidence.kind == "receipt",
            Evidence.document_id != document.id,
        )
    ).first()
    if already_linked is not None:
        raise ValidationError(
            "Transaction is already linked to another receipt",
            code="RECEIPT_LINK_DUPLICATE",
        )
    existing_for_document = session.scalars(
        select(Evidence.id).where(
            Evidence.workspace_id == job.workspace_id,
            Evidence.document_id == document.id,
            Evidence.kind == "receipt",
        )
    ).first()
    if existing_for_document is not None:
        raise ValidationError(
            "Receipt is already linked", code="RECEIPT_LINK_DUPLICATE"
        )

    meta = dict(document.extraction_meta or {})
    evidence = meta.get("receipt_evidence")
    if not isinstance(evidence, dict) or not evidence:
        evidence = {
            "page": 1,
            "snippet": str(receipt.get("merchant") or "receipt"),
            "masked_snippet": str(receipt.get("merchant") or "receipt"),
            "confidence": receipt.get("confidence"),
            "method": "receipt",
        }
    _new_evidence(
        session,
        settings=settings,
        document=document,
        transaction_id=transaction.id,
        kind="receipt",
        evidence=evidence,
    )
    matched = list(receipt.get("matched_transaction_ids") or [])
    if transaction.id not in matched:
        matched.append(transaction.id)
    receipt.update(
        {
            "matched_transaction_ids": matched,
            "linked_transaction_id": transaction.id,
            "status": "linked",
            "match_method": method,
        }
    )
    _store_receipt_meta(document, receipt)
    ensure_document_index_event(session, document=document)

    result = dict(job.result or {})
    result.update(
        {
            "transactions_committed": [],
            "rows_total": 0,
            "rows_posted": 0,
            "rows_skipped": 0,
            "linked_transaction_id": transaction.id,
            "template": "receipt",
        }
    )
    if review_meta:
        result["review"] = dict(review_meta)
    job.result = result
    job.status = INDEX_PENDING
    job.error_code = None
    job.error_message = None
    job.review_reasons = []
    document.status = INDEX_PENDING
    document.error_code = None
    document.review_reasons = []
    session.flush()

    _audit(
        session,
        settings,
        job,
        "import.linked",
        actor=actor,
        payload={
            "job_id": job.id,
            "document_id": document.id,
            "transaction_id": transaction.id,
            "method": method,
        },
    )
    _audit(
        session,
        settings,
        job,
        "import.committed",
        actor=actor,
        payload={
            "job_id": job.id,
            "document_id": document.id,
            "kind": "receipt",
            "template": "receipt",
            "rows_total": 0,
            "rows_posted": 0,
            "rows_skipped": 0,
            "transactions_committed": 0,
            "linked_transaction_id": transaction.id,
            "document_sha256": document.sha256,
            "review": dict(review_meta or {}),
        },
    )
    return result


# ---------------------------------------------------------------------------
# Recurring refresh
# ---------------------------------------------------------------------------


def refresh_recurring_best_effort(
    session: Session, settings: Settings, workspace_id: str
) -> bool:
    """Refresh recurring items after a commit; failures never affect the import."""
    try:
        with session.begin_nested():
            adapters.refresh_recurring(session, workspace_id, settings.as_of)
        return True
    except Exception as exc:  # noqa: BLE001 - best effort by contract
        logger.warning("recurring_refresh_failed type=%s", type(exc).__name__)
        return False


__all__ = [
    "Evaluation",
    "RECEIPT_DATE_WINDOW_DAYS",
    "apply_evaluation",
    "commit_receipt_link",
    "commit_statement",
    "compute_row_fingerprint",
    "ensure_document_index_event",
    "evaluate_statement",
    "existing_regular_in_period",
    "find_receipt_candidates",
    "opening_state",
    "recompute_row_fingerprints",
    "refresh_recurring_best_effort",
    "row_ledger_amount",
    "validate_receipt_link",
]
