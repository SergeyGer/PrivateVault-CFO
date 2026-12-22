"""Canonical double-entry ledger service.

Every function in this module works inside the caller's SQLAlchemy session and
never commits.  Callers (ingestion, API, tests) own the transaction boundary so
that postings, evidence, outbox events and job state commit atomically.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pvcfo.core.canonical import new_id
from pvcfo.core.categories import category_type, label_for, normalise_category
from pvcfo.core.errors import LedgerError, NotFoundError
from pvcfo.core.money import normalise_currency
from pvcfo.core.timeutil import parse_date, utcnow
from pvcfo.db.models import (
    Account,
    Correction,
    OutboxEvent,
    Posting,
    Transaction,
    Workspace,
)
from pvcfo.ledger.errors import CategoryChangeNotAllowedError, DuplicateTransactionError

# Categories whose category posting goes somewhere other than an expense/income
# system account.  ``uncategorized`` defaults to an expense account so that
# unexplained outflows still count as spending (and unexplained inflows reduce
# it); the category can be corrected later without touching amounts.
_CATEGORY_SYSTEM_KIND: dict[str, str] = {
    "transfer": "clearing",
    "opening_balance": "equity",
    "fx_clearing": "equity",
    "uncategorized": "expense",
}

_SYSTEM_KINDS = frozenset({"income", "expense", "equity", "clearing"})
_USER_KINDS = frozenset({"asset", "liability"})
_IMMUTABLE_CATEGORIES = frozenset({"transfer", "opening_balance"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _normalise_fingerprint_part(value: str | None) -> str:
    """Lowercase, strip and collapse whitespace (empty string when absent)."""
    if value is None:
        return ""
    return " ".join(str(value).strip().lower().split())


def _normalise_date(value: date | datetime | str, *, field: str = "date") -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return parse_date(value)
    except (TypeError, ValueError) as exc:
        raise LedgerError(f"Invalid {field}: {value!r}") from exc


def _normalise_currency(value: str) -> str:
    try:
        return normalise_currency(value)
    except (TypeError, ValueError) as exc:
        raise LedgerError(f"Invalid currency: {value!r}") from exc


def _require_workspace(session: Session, workspace_id: str) -> Workspace:
    workspace = session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFoundError(f"Workspace {workspace_id!r} not found")
    return workspace


def _system_kind_for_category(category: str) -> str:
    if category in _CATEGORY_SYSTEM_KIND:
        return _CATEGORY_SYSTEM_KIND[category]
    kind = category_type(category)
    if kind == "income":
        return "income"
    if kind == "expense":
        return "expense"
    if kind in {"equity", "transfer"}:
        return "equity" if kind == "equity" else "clearing"
    return "expense"


def _outbox_event(
    session: Session,
    *,
    workspace_id: str,
    transaction: Transaction,
    event_revision: int,
    correction: bool = False,
) -> OutboxEvent:
    payload = {
        "transaction_id": transaction.id,
        "account_id": transaction.account_id,
        "workspace_id": workspace_id,
        "revision": event_revision,
        "booking_date": transaction.booking_date.isoformat(),
        "currency": transaction.currency,
        "category": transaction.category,
        "fingerprint": transaction.fingerprint,
        "document_id": transaction.document_id,
        "correction": correction,
    }
    event = OutboxEvent(
        id=new_id(),
        workspace_id=workspace_id,
        event_type="index.transaction",
        entity_id=transaction.id,
        revision=event_revision,
        payload=payload,
        status="pending",
    )
    session.add(event)
    return event


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------


def get_or_create_system_account(
    session: Session,
    workspace_id: str,
    kind: str,
    category_key: str,
    currency: str,
) -> Account:
    """Return the unique system account for ``(workspace, kind, category, currency)``.

    The lookup key mirrors the database unique constraint.  A savepoint protects
    concurrent creators: if two sessions race on the insert, the loser rolls
    back only its savepoint and returns the winner's row.
    """
    if kind not in _SYSTEM_KINDS:
        raise LedgerError(f"Invalid system account kind: {kind!r}")
    if not category_key:
        raise LedgerError("System accounts require a category_key")
    if not workspace_id:
        raise LedgerError("System accounts require a workspace_id")
    code = _normalise_currency(currency)

    def _find() -> Account | None:
        return session.scalars(
            select(Account).where(
                Account.workspace_id == workspace_id,
                Account.kind == kind,
                Account.category_key == category_key,
                Account.currency == code,
            )
        ).first()

    existing = _find()
    if existing is not None:
        return existing

    account = Account(
        id=new_id(),
        workspace_id=workspace_id,
        name=f"System {label_for(category_key)} ({kind}, {code})",
        kind=kind,
        subtype="system",
        currency=code,
        is_system=True,
        category_key=category_key,
    )
    try:
        with session.begin_nested():
            session.add(account)
            session.flush()
        return account
    except IntegrityError:
        existing = _find()
        if existing is not None:
            return existing
        raise


def create_user_account(
    session: Session,
    workspace_id: str,
    *,
    name: str,
    kind: str,
    subtype: str,
    currency: str,
    institution: str | None = None,
    asset_class: str | None = None,
    identifier_hash: str | None = None,
    identifier_masked: str | None = None,
    identifier_encrypted: str | None = None,
) -> Account:
    """Create a user asset/liability account (never a system account)."""
    if kind not in _USER_KINDS:
        raise LedgerError(f"Invalid user account kind: {kind!r}")
    clean_name = (name or "").strip()
    if not clean_name:
        raise LedgerError("Account name is required")
    clean_subtype = (subtype or "").strip() or ("checking" if kind == "asset" else "loan")
    code = _normalise_currency(currency)
    _require_workspace(session, workspace_id)

    account = Account(
        id=new_id(),
        workspace_id=workspace_id,
        name=clean_name[:160],
        kind=kind,
        subtype=clean_subtype[:30],
        currency=code,
        institution=institution,
        is_system=False,
        asset_class=asset_class,
        category_key=None,
        identifier_hash=identifier_hash,
        identifier_masked=identifier_masked,
        identifier_encrypted=identifier_encrypted,
    )
    session.add(account)
    try:
        session.flush()
    except IntegrityError as exc:  # pragma: no cover - defensive; no unique key
        raise LedgerError("Could not create account") from exc
    return account


def get_account_by_identifier(
    session: Session, workspace_id: str, identifier_hash: str | None
) -> Account | None:
    """Find a user account by its deterministic identifier HMAC."""
    if not identifier_hash:
        return None
    return session.scalars(
        select(Account)
        .where(
            Account.workspace_id == workspace_id,
            Account.identifier_hash == identifier_hash,
            Account.is_system.is_(False),
        )
        .order_by(Account.created_at.asc(), Account.id.asc())
    ).first()


# ---------------------------------------------------------------------------
# Fingerprints / posting
# ---------------------------------------------------------------------------


def transaction_fingerprint(
    account_id: str,
    booking_date: date,
    ledger_amount_minor: int,
    currency: str,
    reference: str | None = None,
    description: str | None = None,
    external_tx_id: str | None = None,
) -> str:
    """Stable transaction identity within an account.

    ``external_tx_id or normalised_reference or normalised_description`` is
    appended to the immutable economic fields; all text is lowercased, stripped
    and whitespace-collapsed.  This prevents statement re-imports from
    double-posting while remaining independent of the owning workspace.
    """
    date_text = _normalise_date(booking_date, field="booking_date").isoformat()
    identity = (
        _normalise_fingerprint_part(external_tx_id)
        or _normalise_fingerprint_part(reference)
        or _normalise_fingerprint_part(description)
    )
    material = f"{account_id}|{date_text}|{int(ledger_amount_minor)}|{str(currency).upper()}|{identity}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def find_existing_fingerprints(
    session: Session,
    workspace_id: str,
    account_id: str,
    fingerprints: Iterable[str],
) -> set[str]:
    """Return the subset of ``fingerprints`` already posted to the account."""
    values = [str(fp) for fp in fingerprints if fp]
    if not values:
        return set()
    found: set[str] = set()
    # Keep SQL parameter lists comfortably below SQLite's bind-variable limit.
    for start in range(0, len(values), 400):
        chunk = values[start : start + 400]
        rows = session.scalars(
            select(Transaction.fingerprint).where(
                Transaction.workspace_id == workspace_id,
                Transaction.account_id == account_id,
                Transaction.fingerprint.in_(chunk),
            )
        ).all()
        found.update(rows)
    return found


def post_transaction(
    session: Session,
    workspace_id: str,
    *,
    account: Account,
    booking_date: date,
    amount_minor: int,
    currency: str,
    category: str,
    description: str | None = None,
    counterparty_name: str | None = None,
    reference: str | None = None,
    document_id: str | None = None,
    value_date: date | None = None,
    external_tx_id: str | None = None,
    source_kind: str = "statement",
    category_source: str = "rule",
    category_confidence: float | None = None,
    fingerprint: str | None = None,
    transfer_group_id: str | None = None,
    destination_account: Account | None = None,
) -> Transaction:
    """Post a balanced, double-entry transaction without committing.

    The primary account receives ``+amount_minor``; the category/clearing/
    equity system account receives ``-amount_minor``.  When an explicit
    ``destination_account`` is supplied for a transfer, the destination user
    account receives ``-amount_minor`` instead of the clearing account (both
    accounts must be in the same currency).  Ingestion must not use the
    destination form for one-sided statement rows.

    A duplicate ``(workspace, account, fingerprint)`` raises
    :class:`DuplicateTransactionError`.  The transaction, both postings and the
    revision-1 ``index.transaction`` outbox event are written together.
    """
    if not isinstance(amount_minor, int) or isinstance(amount_minor, bool):
        raise LedgerError("amount_minor must be an integer in minor units")
    code = _normalise_currency(currency)
    booking = _normalise_date(booking_date, field="booking_date")
    value = _normalise_date(value_date, field="value_date") if value_date is not None else None
    if account is None or account.is_system or account.kind not in _USER_KINDS:
        raise LedgerError("A transaction must be posted to a user asset/liability account")
    if account.workspace_id != workspace_id:
        raise LedgerError("Account does not belong to the workspace")
    if account.currency != code:
        raise LedgerError(
            f"Account currency {account.currency!r} does not match transaction currency {code!r}"
        )
    clean_category = normalise_category(category)

    if destination_account is not None:
        if clean_category != "transfer":
            raise LedgerError("destination_account is only valid for transfer transactions")
        if destination_account.is_system or destination_account.kind not in _USER_KINDS:
            raise LedgerError("Destination must be a user asset/liability account")
        if destination_account.workspace_id != workspace_id:
            raise LedgerError("Destination account does not belong to the workspace")
        if destination_account.id == account.id:
            raise LedgerError("Source and destination accounts must differ")
        if destination_account.currency != code:
            raise LedgerError("Explicit transfers require matching account currencies")
        if transfer_group_id is None:
            transfer_group_id = new_id()

    if category_confidence is not None:
        try:
            category_confidence = float(category_confidence)
        except (TypeError, ValueError):
            category_confidence = None

    fp = (fingerprint or "").strip() or transaction_fingerprint(
        account.id,
        booking,
        amount_minor,
        code,
        reference=reference,
        description=description,
        external_tx_id=external_tx_id,
    )

    existing = session.scalars(
        select(Transaction.id).where(
            Transaction.workspace_id == workspace_id,
            Transaction.account_id == account.id,
            Transaction.fingerprint == fp,
        )
    ).first()
    if existing is not None:
        raise DuplicateTransactionError(
            "Transaction already exists for this account/fingerprint",
            details={"fingerprint": fp, "transaction_id": existing},
        )

    tx_id = new_id()
    transaction = Transaction(
        id=tx_id,
        workspace_id=workspace_id,
        account_id=account.id,
        document_id=document_id,
        booking_date=booking,
        value_date=value,
        amount_minor=amount_minor,
        currency=code,
        category=clean_category,
        counterparty_name=counterparty_name,
        reference=reference,
        description=description,
        status="committed",
        fingerprint=fp,
        external_tx_id=external_tx_id,
        transfer_group_id=transfer_group_id,
        source_kind=source_kind,
        category_source=category_source,
        category_confidence=category_confidence,
        revision=1,
    )

    postings: list[Posting] = []

    def _posting(account_id: str, posting_amount: int, memo: str) -> Posting:
        posting = Posting(
            id=new_id(),
            workspace_id=workspace_id,
            transaction_id=tx_id,
            account_id=account_id,
            amount_minor=posting_amount,
            currency=code,
            memo=memo,
        )
        postings.append(posting)
        return posting

    _posting(account.id, amount_minor, f"primary:{clean_category}")
    if destination_account is not None:
        _posting(destination_account.id, -amount_minor, "transfer:destination")
    else:
        kind = _system_kind_for_category(clean_category)
        system_account = get_or_create_system_account(
            session, workspace_id, kind, clean_category, code
        )
        _posting(system_account.id, -amount_minor, f"category:{clean_category}")

    # Defensive invariants: per-currency postings must sum to zero.
    totals: dict[str, int] = {}
    for posting in postings:
        totals[posting.currency] = totals.get(posting.currency, 0) + posting.amount_minor
    if len(postings) < 2 or any(total != 0 for total in totals.values()):  # pragma: no cover
        from pvcfo.core.errors import UnbalancedEntryError

        raise UnbalancedEntryError("Postings do not balance")

    try:
        with session.begin_nested():
            session.add(transaction)
            session.flush()
            session.add_all(postings)
            _outbox_event(
                session,
                workspace_id=workspace_id,
                transaction=transaction,
                event_revision=1,
            )
            session.flush()
    except IntegrityError as exc:
        existing = session.scalars(
            select(Transaction.id).where(
                Transaction.workspace_id == workspace_id,
                Transaction.account_id == account.id,
                Transaction.fingerprint == fp,
            )
        ).first()
        if existing is not None:
            raise DuplicateTransactionError(
                "Transaction already exists for this account/fingerprint",
                details={"fingerprint": fp, "transaction_id": existing},
            ) from exc
        raise LedgerError("Could not persist transaction") from exc

    return transaction


def post_opening_balance(
    session: Session,
    workspace_id: str,
    *,
    account: Account,
    amount_minor: int,
    as_of_date: date,
    document_id: str | None = None,
) -> Transaction:
    """Post the ledger-signed opening balance against opening-balance equity.

    For assets a positive amount means money present; for liabilities a
    negative amount means money owed.  Opening balances never count as income
    or expense because their counter-posting is an equity system account.
    """
    return post_transaction(
        session,
        workspace_id,
        account=account,
        booking_date=as_of_date,
        value_date=as_of_date,
        amount_minor=amount_minor,
        currency=account.currency,
        category="opening_balance",
        description="Opening balance",
        document_id=document_id,
        external_tx_id=None,
        source_kind="opening_balance",
        category_source="system",
    )


# ---------------------------------------------------------------------------
# Balances
# ---------------------------------------------------------------------------


def _require_account(session: Session, workspace_id: str, account_id: str) -> Account:
    account = session.get(Account, account_id)
    if account is None or account.workspace_id != workspace_id:
        raise NotFoundError(f"Account {account_id!r} not found")
    return account


def _sum_postings(
    session: Session,
    workspace_id: str,
    account_id: str,
    *,
    before: date | None = None,
    on_or_before: date | None = None,
) -> int:
    statement = (
        select(func.coalesce(func.sum(Posting.amount_minor), 0))
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(
            Posting.workspace_id == workspace_id,
            Posting.account_id == account_id,
            Transaction.workspace_id == workspace_id,
            Transaction.status == "committed",
        )
    )
    if on_or_before is not None:
        statement = statement.where(Transaction.booking_date <= on_or_before)
    if before is not None:
        statement = statement.where(Transaction.booking_date < before)
    value = session.scalar(statement)
    return int(value or 0)


def account_balance_minor(
    session: Session, workspace_id: str, account_id: str, *, as_of: date | None = None
) -> int:
    """Ledger-signed balance of an account (own currency) as of ``as_of``."""
    _require_account(session, workspace_id, account_id)
    cutoff = _normalise_date(as_of, field="as_of") if as_of is not None else None
    return _sum_postings(session, workspace_id, account_id, on_or_before=cutoff)


def balance_before(session: Session, workspace_id: str, account_id: str, on_date: date) -> int:
    """Ledger-signed balance from strictly before ``on_date``."""
    _require_account(session, workspace_id, account_id)
    cutoff = _normalise_date(on_date, field="on_date")
    return _sum_postings(session, workspace_id, account_id, before=cutoff)


# ---------------------------------------------------------------------------
# Corrections
# ---------------------------------------------------------------------------


def correct_transaction(
    session: Session,
    workspace_id: str,
    transaction_id: str,
    *,
    category: str | None = None,
    counterparty_name: str | None = None,
    reference: str | None = None,
    description: str | None = None,
    actor: str = "local-user",
    reason: str | None = None,
) -> Transaction:
    """Apply a correction to mutable transaction metadata without losing evidence.

    Amounts, dates, account and currency are immutable by design (they are not
    parameters).  Category changes are allowed only between non-transfer,
    non-opening categories and rewrite the category system posting so the
    transaction remains balanced.  Each real change increments ``revision``,
    appends a ``Correction`` row and queues the new revision for indexing.
    """
    transaction = session.get(Transaction, transaction_id)
    if transaction is None or transaction.workspace_id != workspace_id:
        raise NotFoundError(f"Transaction {transaction_id!r} not found")
    if transaction.status != "committed":
        raise LedgerError("Only committed transactions can be corrected")

    old_values = {
        "category": transaction.category,
        "counterparty_name": transaction.counterparty_name,
        "reference": transaction.reference,
        "description": transaction.description,
    }
    new_values = dict(old_values)
    category_changing = False

    if category is not None:
        new_category = normalise_category(category)
        if new_category != transaction.category:
            if (
                transaction.category in _IMMUTABLE_CATEGORIES
                or new_category in _IMMUTABLE_CATEGORIES
            ):
                raise CategoryChangeNotAllowedError(
                    "Category cannot be changed to or from transfer/opening_balance",
                    details={"from": transaction.category, "to": new_category},
                )
            category_changing = True
            new_values["category"] = new_category
    if counterparty_name is not None:
        new_values["counterparty_name"] = counterparty_name
    if reference is not None:
        new_values["reference"] = reference
    if description is not None:
        new_values["description"] = description

    changed = {key: new_values[key] for key in new_values if new_values[key] != old_values[key]}
    if not changed:
        return transaction

    if category_changing:
        postings = session.scalars(
            select(Posting).where(
                Posting.workspace_id == workspace_id,
                Posting.transaction_id == transaction.id,
            )
        ).all()
        category_postings = [p for p in postings if p.account_id != transaction.account_id]
        if len(category_postings) != 1:
            raise LedgerError(
                "Cannot rewrite category posting: expected exactly one system posting",
                details={"posting_count": len(category_postings)},
            )
        category_posting = category_postings[0]
        new_kind = _system_kind_for_category(new_values["category"])
        new_account = get_or_create_system_account(
            session,
            workspace_id,
            new_kind,
            new_values["category"],
            transaction.currency,
        )
        category_posting.account_id = new_account.id
        category_posting.memo = f"category:{new_values['category']}"

    transaction.category = new_values["category"]
    transaction.counterparty_name = new_values["counterparty_name"]
    transaction.reference = new_values["reference"]
    transaction.description = new_values["description"]
    transaction.revision = int(transaction.revision) + 1
    transaction.updated_at = utcnow()

    correction = Correction(
        id=new_id(),
        workspace_id=workspace_id,
        document_id=transaction.document_id,
        target_type="transaction",
        target_id=transaction.id,
        actor=actor,
        reason=reason,
        previous=old_values,
        corrected=new_values,
    )
    session.add(correction)
    _outbox_event(
        session,
        workspace_id=workspace_id,
        transaction=transaction,
        event_revision=transaction.revision,
        correction=True,
    )
    session.flush()
    return transaction
