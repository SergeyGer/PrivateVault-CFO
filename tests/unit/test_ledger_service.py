"""Unit tests for the canonical double-entry ledger service."""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import HealthCheck, given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from sqlalchemy import select

from pvcfo.core.errors import NotFoundError
from pvcfo.db.models import OutboxEvent, Posting, Transaction
from pvcfo.ledger import service
from pvcfo.ledger.errors import CategoryChangeNotAllowedError, DuplicateTransactionError
from tests.fixtures.ledger.helpers import count_rows, make_account, post, temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def _category_postings(session, tx):
    return [
        posting
        for posting in session.scalars(
            select(Posting).where(Posting.transaction_id == tx.id)
        ).all()
        if posting.account_id != tx.account_id
    ]


def test_system_accounts_are_unique_and_typed(env):
    with env.session() as session:
        first = service.get_or_create_system_account(session, env.workspace_id, "expense", "groceries", "EUR")
        second = service.get_or_create_system_account(session, env.workspace_id, "expense", "groceries", "EUR")
        assert first.id == second.id
        assert first.is_system is True and first.subtype == "system"
        income = service.get_or_create_system_account(session, env.workspace_id, "income", "salary", "EUR")
        clearing = service.get_or_create_system_account(session, env.workspace_id, "clearing", "transfer", "EUR")
        equity = service.get_or_create_system_account(session, env.workspace_id, "equity", "opening_balance", "EUR")
        assert {first.kind, income.kind, clearing.kind, equity.kind} == {
            "expense",
            "income",
            "clearing",
            "equity",
        }
        session.commit()
    with env.session() as session:
        rows = session.scalars(select(service.Account)).all()
        assert len(rows) == 4
        assert len({(a.workspace_id, a.kind, a.category_key, a.currency) for a in rows}) == 4


def test_user_account_identifier_lookup(env):
    with env.session() as session:
        account = make_account(
            session,
            env.workspace_id,
            name="Giro",
            identifier_hash="hash-1",
            identifier_masked="DE89 •••• 7890",
        )
        assert account.is_system is False
        assert service.get_account_by_identifier(session, env.workspace_id, "hash-1").id == account.id
        assert service.get_account_by_identifier(session, env.workspace_id, "missing") is None
        assert service.get_account_by_identifier(session, "other", "hash-1") is None
        with pytest.raises(NotFoundError):
            service.create_user_account(
                session, "missing-workspace", name="X", kind="asset", subtype="checking", currency="EUR"
            )
        session.commit()


def test_post_transaction_double_entry_balance_and_outbox(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id, name="Giro")
        opening = service.post_opening_balance(
            session, env.workspace_id, account=account, amount_minor=100_000, as_of_date=date(2026, 11, 1)
        )
        tx = post(
            session,
            env.workspace_id,
            account,
            date(2026, 11, 5),
            -24_580,
            "groceries",
            description="Lastschrift",
            counterparty_name="Rheinmarkt",
            reference="NB-2026-101",
            external_tx_id="P01-CHK-000123",
        )
        postings = session.scalars(select(Posting).where(Posting.transaction_id == tx.id)).all()
        assert len(postings) == 2
        assert sum(p.amount_minor for p in postings) == 0
        primary = next(p for p in postings if p.account_id == account.id)
        category = next(p for p in postings if p.account_id != account.id)
        assert primary.amount_minor == -24_580
        assert category.amount_minor == 24_580
        category_account = session.get(service.Account, category.account_id)
        assert category_account.kind == "expense" and category_account.category_key == "groceries"
        assert tx.amount_minor == -24_580 and tx.revision == 1 and tx.status == "committed"

        assert service.account_balance_minor(session, env.workspace_id, account.id) == 75_420
        assert (
            service.account_balance_minor(session, env.workspace_id, account.id, as_of=date(2026, 11, 4))
            == 100_000
        )
        assert service.balance_before(session, env.workspace_id, account.id, date(2026, 11, 5)) == 100_000
        assert service.balance_before(session, env.workspace_id, account.id, date(2026, 11, 6)) == 75_420

        events = session.scalars(select(OutboxEvent)).all()
        assert len(events) == 2  # opening balance + regular transaction
        regular_event = next(e for e in events if e.entity_id == tx.id)
        assert regular_event.event_type == "index.transaction"
        assert regular_event.revision == 1
        assert regular_event.payload["transaction_id"] == tx.id
        assert "description" not in regular_event.payload
        assert opening.category == "opening_balance"
        session.commit()

    with env.session() as session:
        assert service.account_balance_minor(session, env.workspace_id, account.id) == 75_420
        assert count_rows(session, Transaction) == 2


def test_liability_signs(env):
    with env.session() as session:
        card = make_account(
            session,
            env.workspace_id,
            name="Kreditkarte",
            kind="liability",
            subtype="credit_card",
            asset_class=None,
        )
        service.post_opening_balance(
            session, env.workspace_id, account=card, amount_minor=-50_000, as_of_date=date(2026, 11, 1)
        )
        tx = post(
            session, env.workspace_id, card, date(2026, 11, 4), -10_000, "shopping", description="Kauf"
        )
        assert service.account_balance_minor(session, env.workspace_id, card.id) == -60_000
        postings = session.scalars(select(Posting).where(Posting.transaction_id == tx.id)).all()
        assert sum(p.amount_minor for p in postings) == 0
        session.commit()
    from pvcfo.ledger.snapshot import build_financial_snapshot

    with env.session() as session:
        snapshot = build_financial_snapshot(session, env.workspace_id, as_of="2026-12-22")
        assert snapshot.total_assets_minor == 0
        assert snapshot.total_liabilities_minor == 60_000
        assert snapshot.net_worth_minor == -60_000
        assert snapshot.accounts[0].balance_minor == -60_000
        assert snapshot.accounts[0].amount_owed_base_minor == 60_000


def test_transfers_net_to_zero(env):
    with env.session() as session:
        checking = make_account(session, env.workspace_id, name="Giro")
        savings = make_account(session, env.workspace_id, name="Spar", subtype="savings")
        service.post_opening_balance(session, env.workspace_id, account=checking, amount_minor=200_000, as_of_date=date(2026, 10, 1))
        service.post_opening_balance(session, env.workspace_id, account=savings, amount_minor=50_000, as_of_date=date(2026, 10, 1))
        clear = service.get_or_create_system_account(session, env.workspace_id, "clearing", "transfer", "EUR")
        post(session, env.workspace_id, checking, date(2026, 11, 2), -50_000, "transfer", description="Sparplan")
        post(session, env.workspace_id, savings, date(2026, 11, 2), 50_000, "transfer", description="Sparplan")
        assert service.account_balance_minor(session, env.workspace_id, clear.id) == 0
        assert service.account_balance_minor(session, env.workspace_id, checking.id) == 150_000
        assert service.account_balance_minor(session, env.workspace_id, savings.id) == 100_000
        session.commit()

    from pvcfo.ledger.snapshot import build_financial_snapshot

    with env.session() as session:
        snapshot = build_financial_snapshot(session, env.workspace_id, as_of="2026-12-22")
        assert snapshot.trailing_income_median_minor == 0
        assert snapshot.trailing_expenses_median_minor == 0
        assert all(flow.income_minor == 0 and flow.expenses_minor == 0 for flow in snapshot.monthly)


def test_explicit_destination_transfer(env):
    with env.session() as session:
        checking = make_account(session, env.workspace_id, name="Giro")
        savings = make_account(session, env.workspace_id, name="Spar", subtype="savings")
        service.post_opening_balance(session, env.workspace_id, account=checking, amount_minor=100_000, as_of_date=date(2026, 10, 1))
        tx = post(
            session,
            env.workspace_id,
            checking,
            date(2026, 11, 3),
            -20_000,
            "transfer",
            description="Internal",
            destination_account=savings,
        )
        assert tx.transfer_group_id
        postings = session.scalars(select(Posting).where(Posting.transaction_id == tx.id)).all()
        assert {p.account_id for p in postings} == {checking.id, savings.id}
        assert sum(p.amount_minor for p in postings) == 0
        assert service.account_balance_minor(session, env.workspace_id, savings.id) == 20_000
        assert service.account_balance_minor(session, env.workspace_id, checking.id) == 80_000
        clear = service.get_or_create_system_account(session, env.workspace_id, "clearing", "transfer", "EUR")
        assert service.account_balance_minor(session, env.workspace_id, clear.id) == 0
        with pytest.raises(service.LedgerError if hasattr(service, "LedgerError") else Exception):
            post(
                session,
                env.workspace_id,
                checking,
                date(2026, 11, 4),
                -1_000,
                "groceries",
                destination_account=savings,
            )
        session.commit()


def test_opening_balances_excluded_from_income_expense(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id, name="Giro")
        service.post_opening_balance(session, env.workspace_id, account=account, amount_minor=500_000, as_of_date=date(2026, 10, 1))
        session.commit()
    from pvcfo.ledger.snapshot import build_financial_snapshot

    with env.session() as session:
        snapshot = build_financial_snapshot(session, env.workspace_id, as_of="2026-12-22")
        assert snapshot.total_assets_minor == 500_000
        assert all(flow.income_minor == 0 for flow in snapshot.monthly)
        assert all(flow.expenses_minor == 0 for flow in snapshot.monthly)
        assert snapshot.spending_by_category == []
        assert snapshot.trailing_income_median_minor == 0
        assert snapshot.trailing_expenses_median_minor == 0


def test_fingerprint_normalisation_and_uniqueness():
    fp1 = service.transaction_fingerprint("acc", date(2026, 11, 5), -100, "eur", reference="  AB  12 ")
    fp2 = service.transaction_fingerprint("acc", date(2026, 11, 5), -100, "EUR", reference="ab 12")
    assert fp1 == fp2 and len(fp1) == 64
    # External id takes precedence over reference/description.
    fp3 = service.transaction_fingerprint(
        "acc", date(2026, 11, 5), -100, "EUR", reference="ab 12", external_tx_id="EXT"
    )
    fp4 = service.transaction_fingerprint("acc", date(2026, 11, 5), -100, "EUR", external_tx_id=" ext ")
    assert fp3 == fp4 != fp1
    assert service.transaction_fingerprint("acc2", date(2026, 11, 5), -100, "EUR", reference="ab 12") != fp1
    assert service.transaction_fingerprint("acc", date(2026, 11, 6), -100, "EUR", reference="ab 12") != fp1
    assert service.transaction_fingerprint("acc", date(2026, 11, 5), 100, "EUR", reference="ab 12") != fp1


def test_duplicate_fingerprint_and_batch_lookup(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id, name="Giro")
        tx = post(
            session, env.workspace_id, account, date(2026, 11, 5), -1_000, "groceries",
            description="Coffee", reference="REF-1",
        )
        with pytest.raises(DuplicateTransactionError) as exc:
            post(
                session, env.workspace_id, account, date(2026, 11, 5), -1_000, "groceries",
                description="Different description ignored because reference takes precedence",
                reference="ref-1",
            )
        assert exc.value.code == "DUPLICATE_TRANSACTION"
        # Different reference is a different transaction.
        other = post(
            session, env.workspace_id, account, date(2026, 11, 5), -1_000, "groceries",
            description="Coffee", reference="REF-2",
        )
        expected = {
            service.transaction_fingerprint(account.id, date(2026, 11, 5), -1_000, "EUR", reference="REF-1"),
            service.transaction_fingerprint(account.id, date(2026, 11, 5), -1_000, "EUR", reference="REF-2"),
            "missing",
        }
        found = service.find_existing_fingerprints(session, env.workspace_id, account.id, list(expected))
        assert found == {tx.fingerprint, other.fingerprint}
        assert service.find_existing_fingerprints(session, env.workspace_id, account.id, []) == set()
        # Explicit fingerprint conflict as well.
        with pytest.raises(DuplicateTransactionError):
            post(session, env.workspace_id, account, date(2026, 11, 5), -1, "groceries", fingerprint=tx.fingerprint)
        session.commit()


def test_corrections_rewrite_category_posting_and_queue_reindex(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id, name="Giro")
        tx = post(
            session, env.workspace_id, account, date(2026, 11, 5), -2_000, "groceries",
            description="Markt", counterparty_name="Rheinmarkt",
        )
        corrected = service.correct_transaction(
            session, env.workspace_id, tx.id, category="dining", counterparty_name="Bistro Nord",
            reference="R-2", description="Restaurant", actor="tester", reason="wrong category",
        )
        assert corrected.revision == 2
        assert corrected.category == "dining"
        assert corrected.counterparty_name == "Bistro Nord"
        category_post = _category_postings(session, corrected)[0]
        account_row = session.get(service.Account, category_post.account_id)
        assert account_row.category_key == "dining" and account_row.kind == "expense"
        assert category_post.amount_minor == 2_000
        postings = session.scalars(select(Posting).where(Posting.transaction_id == tx.id)).all()
        assert sum(p.amount_minor for p in postings) == 0
        from pvcfo.db.models import Correction

        corrections = session.scalars(select(Correction)).all()
        assert len(corrections) == 1
        assert corrections[0].previous["category"] == "groceries"
        assert corrections[0].corrected["category"] == "dining"
        assert corrections[0].actor == "tester"
        assert corrections[0].reason == "wrong category"
        events = session.scalars(
            select(OutboxEvent).where(OutboxEvent.entity_id == tx.id).order_by(OutboxEvent.revision)
        ).all()
        assert [e.revision for e in events] == [1, 2]
        # No-op correction does not bump revision.
        same = service.correct_transaction(session, env.workspace_id, tx.id, category="dining")
        assert same.revision == 2
        # Immutable category transition is rejected on both sides.
        with pytest.raises(CategoryChangeNotAllowedError):
            service.correct_transaction(session, env.workspace_id, tx.id, category="transfer")
        transfer_tx = post(session, env.workspace_id, account, date(2026, 11, 6), -500, "transfer")
        with pytest.raises(CategoryChangeNotAllowedError):
            service.correct_transaction(session, env.workspace_id, transfer_tx.id, category="groceries")
        # Income <-> expense rewrites still balance.
        income_tx = post(session, env.workspace_id, account, date(2026, 11, 7), 10_000, "salary")
        rewritten = service.correct_transaction(session, env.workspace_id, income_tx.id, category="refunds")
        income_postings = session.scalars(
            select(Posting).where(Posting.transaction_id == income_tx.id)
        ).all()
        assert sum(p.amount_minor for p in income_postings) == 0
        assert rewritten.revision == 2
        session.commit()

    with env.session() as session:
        assert service.account_balance_minor(session, env.workspace_id, account.id) == -2_000 + 10_000 - 500


def test_opening_balance_category_is_immutable_for_corrections(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id, name="Giro")
        opening = service.post_opening_balance(
            session, env.workspace_id, account=account, amount_minor=100_000, as_of_date=date(2026, 10, 1)
        )
        with pytest.raises(CategoryChangeNotAllowedError):
            service.correct_transaction(session, env.workspace_id, opening.id, category="salary")
        # Other metadata corrections are still allowed on opening balances.
        changed = service.correct_transaction(
            session, env.workspace_id, opening.id, description="Opening 2026-10"
        )
        assert changed.revision == 2
        session.commit()


def test_balance_queries_reject_wrong_workspace(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id, name="Giro")
        with pytest.raises(NotFoundError):
            service.account_balance_minor(session, "other", account.id)
        with pytest.raises(NotFoundError):
            service.balance_before(session, env.workspace_id, "missing", date(2026, 1, 1))


@given(
    amount=st.integers(min_value=-10**8, max_value=10**8),
    category=st.sampled_from(["groceries", "dining", "salary", "transfer", "opening_balance"]),
    reference=st.text(min_size=1, max_size=16),
)
@hypothesis_settings(
    max_examples=15,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
def test_every_posted_transaction_balances(env, amount, category, reference):
    with env.session() as session:
        account = make_account(session, env.workspace_id, name="Hyp")
        tx = post(
            session,
            env.workspace_id,
            account,
            date(2026, 11, 5),
            amount,
            category,
            reference=reference,
            counterparty_name="Prop",
        )
        postings = session.scalars(select(Posting).where(Posting.transaction_id == tx.id)).all()
        assert len(postings) >= 2
        by_currency = {}
        for posting in postings:
            by_currency[posting.currency] = by_currency.get(posting.currency, 0) + posting.amount_minor
        assert all(total == 0 for total in by_currency.values())
        assert service.account_balance_minor(session, env.workspace_id, account.id, as_of=date(2026, 11, 5)) == amount
        session.rollback()
