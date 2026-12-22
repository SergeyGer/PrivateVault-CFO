"""API-shaped ledger reports: accounts, transactions, snapshot, FX, goals."""

from __future__ import annotations

from datetime import date

import pytest

from pvcfo.core.canonical import new_id
from pvcfo.db.models import Document, Evidence, Goal
from pvcfo.ledger import reports, service
from pvcfo.ledger.fx import upsert_fx_rate
from pvcfo.ledger.snapshot import build_financial_snapshot
from tests.fixtures.ledger.helpers import make_account, post, temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def _seed_transactions(env):
    with env.session() as session:
        giro = make_account(session, env.workspace_id, name="Giro")
        spar = make_account(session, env.workspace_id, name="Spar", subtype="savings")
        karte = make_account(
            session, env.workspace_id, name="Karte", kind="liability", subtype="credit_card"
        )
        service.post_opening_balance(
            session, env.workspace_id, account=karte, amount_minor=-50_000, as_of_date=date(2026, 10, 1)
        )
        t1 = post(
            session, env.workspace_id, giro, date(2026, 11, 5), -24_580, "groceries",
            description="Lastschrift", counterparty_name="Rheinmarkt", reference="NB-2026-101",
            external_tx_id="P01-CHK-000123", value_date=date(2026, 11, 5),
        )
        t2 = post(
            session, env.workspace_id, giro, date(2026, 11, 25), 450_000, "salary",
            description="Gehalt", counterparty_name="Nordwerk GmbH", reference="SAL-1",
        )
        t3 = post(
            session, env.workspace_id, spar, date(2026, 11, 28), -10_000, "transfer",
            description="Ueberweisung", reference="TRANS-1",
        )
        t4 = post(
            session, env.workspace_id, giro, date(2026, 10, 5), -30_000, "dining",
            description="Restaurant", counterparty_name="Bistro Nord", reference="NB-2026-099",
        )
        document = Document(
            id=new_id(), workspace_id=env.workspace_id, kind="statement", filename="statement.pdf",
            mime_type="application/pdf", size_bytes=10, sha256="a" * 64,
            storage_path="/tmp/statement.pdf", status="COMMITTED",
        )
        session.add(document)
        session.flush()
        for index in range(2):
            session.add(
                Evidence(
                    id=new_id(), workspace_id=env.workspace_id, document_id=document.id,
                    transaction_id=t1.id, kind="statement_row", page=1,
                    snippet=f"snippet-{index}",
                )
            )
        session.commit()
        return t1.id, t2.id, t3.id, t4.id


def test_accounts_view_shape_and_totals(env):
    _seed_transactions(env)
    with env.session() as session:
        view = reports.get_accounts_view(session, env.workspace_id, as_of="2026-12-22")
        assert set(view) == {"accounts", "totals"}
        assert [item["name"] for item in view["accounts"]] == ["Giro", "Spar", "Karte"]
        giro, spar, karte = view["accounts"]
        assert giro["id"] and giro["kind"] == "asset" and giro["subtype"] == "checking"
        assert giro["balance_minor"] == 395_420
        assert giro["balance_base_minor"] == 395_420
        assert giro["balance_display_minor"] == 395_420
        assert giro["is_liability"] is False
        assert giro["fx_rate"] == "1" and giro["fx_date"] == "2026-12-22"
        assert giro["fx_stale"] is False
        assert spar["balance_minor"] == -10_000
        assert karte["is_liability"] is True
        assert karte["balance_minor"] == -50_000
        assert karte["balance_base_minor"] == -50_000
        assert karte["balance_display_minor"] == 50_000
        assert karte["amount_owed_base_minor"] == 50_000
        totals = view["totals"]
        assert totals == {
            "assets_minor": 385_420,
            "liabilities_minor": 50_000,
            "net_worth_minor": 335_420,
            "base_currency": "EUR",
            "as_of": "2026-12-22",
            "stale": False,
            "warnings": totals["warnings"],
        }
        assert isinstance(totals["warnings"], list)
        assert reports.list_accounts_view is reports.get_accounts_view


def test_transactions_view_filters_pagination_and_evidence(env):
    ids = _seed_transactions(env)
    t1, t2, t3, t4 = ids
    with env.session() as session:
        everything = reports.list_transactions_view(session, env.workspace_id)
        assert everything["total"] == 5  # 4 rows + liability opening balance
        assert everything["limit"] == 50 and everything["offset"] == 0
        assert [item["id"] for item in everything["items"][:4]] == [t3, t2, t1, t4]
        item = next(i for i in everything["items"] if i["id"] == t1)
        required = {
            "id", "account_id", "account_name", "booking_date", "value_date", "amount_minor",
            "currency", "amount_formatted", "category", "category_label", "counterparty_name",
            "reference", "description", "external_tx_id", "source_kind", "document_id",
            "evidence_count", "category_source", "category_confidence", "revision",
            "transfer_group_id",
        }
        assert required <= set(item)
        assert item["account_name"] == "Giro"
        assert item["booking_date"] == "2026-11-05" and item["value_date"] == "2026-11-05"
        assert item["amount_minor"] == -24_580
        assert item["amount_formatted"] == "-245.80 EUR"
        assert item["category"] == "groceries" and item["category_label"] == "Groceries"
        assert item["counterparty_name"] == "Rheinmarkt"
        assert item["reference"] == "NB-2026-101" and item["external_tx_id"] == "P01-CHK-000123"
        assert item["evidence_count"] == 2 and item["category_source"] == "rule"
        assert item["revision"] == 1 and item["transfer_group_id"] is None

        by_q = reports.list_transactions_view(session, env.workspace_id, q="rhein")
        assert [i["id"] for i in by_q["items"]] == [t1]
        by_reference = reports.list_transactions_view(session, env.workspace_id, q="nb-2026")
        assert {i["id"] for i in by_reference["items"]} == {t1, t4}
        by_category = reports.list_transactions_view(session, env.workspace_id, category="salary")
        assert [i["id"] for i in by_category["items"]] == [t2]
        in_november = reports.list_transactions_view(
            session, env.workspace_id, date_from="2026-11-01", date_to="2026-11-30"
        )
        assert [i["id"] for i in in_november["items"]] == [t3, t2, t1]
        by_account = reports.list_transactions_view(
            session, env.workspace_id, account_id=everything["items"][0]["account_id"]
        )
        assert [i["id"] for i in by_account["items"]] == [t3]
        page = reports.list_transactions_view(session, env.workspace_id, limit=2, offset=1)
        assert page["total"] == 5 and page["limit"] == 2 and page["offset"] == 1
        assert [i["id"] for i in page["items"]] == [t2, t1]
        clamped = reports.list_transactions_view(session, env.workspace_id, limit=10_000, offset=-5)
        assert clamped["limit"] == 500 and clamped["offset"] == 0
        empty = reports.list_transactions_view(session, env.workspace_id, q="does-not-exist")
        assert empty["total"] == 0 and empty["items"] == []
        assert reports.list_transactions_view(session, env.workspace_id, date_from="2026-12-01")["items"] == []


def test_transactions_view_query_escaping(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        post(
            session, env.workspace_id, account, date(2026, 11, 5), -100, "other",
            description="100% cashback", reference="PCT-1",
        )
        post(
            session, env.workspace_id, account, date(2026, 11, 6), -200, "other",
            description="plain", reference="PLAIN_1",
        )
        session.commit()
    with env.session() as session:
        percent = reports.list_transactions_view(session, env.workspace_id, q="%")
        assert percent["total"] == 1
        underscore = reports.list_transactions_view(session, env.workspace_id, q="_")
        assert underscore["total"] == 1


def test_ledger_snapshot_view_contains_digest_and_aliases(env):
    _seed_transactions(env)
    with env.session() as session:
        view = reports.get_ledger_snapshot_view(session, env.workspace_id, as_of="2026-12-22")
        snapshot = build_financial_snapshot(session, env.workspace_id, as_of="2026-12-22")
        assert view["digest"] == snapshot.digest == view["snapshot_digest"]
        assert view["snapshot"]["workspace_id"] == env.workspace_id
        assert view["balances"] == view["accounts"]
        assert view["as_of"] == "2026-12-22"
        assert set(view) >= {
            "accounts", "monthly", "holdings", "goals", "recurring", "market", "warnings",
            "net_worth_minor", "digest", "snapshot",
        }
        assert view["net_worth_minor"] == snapshot.net_worth_minor
        assert view["snapshot"]["as_of"] == "2026-12-22"


def test_ledger_snapshot_view_empty_database(env):
    with env.session() as session:
        view = reports.get_ledger_snapshot_view(session, env.workspace_id, as_of="2026-12-22")
        assert view["accounts"] == [] and view["holdings"] == [] and view["goals"] == []
        assert view["net_worth_minor"] == 0
        assert len(view["digest"]) == 64


def test_fx_view_latest_pairs_staleness_and_empty(env):
    with env.session() as session:
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="USD", rate_micros=100_000_000,
            as_of_date=date(2026, 12, 1), source="test",
        )
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="USD", rate_micros=108_000_000,
            as_of_date=date(2026, 12, 22), source="test",
        )
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="GBP", rate_micros=85_000_000,
            as_of_date=date(2026, 12, 10), source="test",
        )
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="CHF", rate_micros=95_000_000,
            as_of_date=date(2026, 12, 25), source="test",
        )
        session.commit()
    with env.session() as session:
        view = reports.get_fx_view(session, env.workspace_id, as_of="2026-12-22")
        assert view["base_currency"] == "EUR" and view["as_of"] == "2026-12-22"
        assert view["latest_date"] == "2026-12-22"  # future-dated CHF row is ignored by as_of
        assert view["stale"] is False
        rates = {(r["base"], r["quote"]): r for r in view["rates"]}
        assert set(rates) == {("EUR", "USD"), ("EUR", "GBP")}  # future CHF excluded from rows
        assert rates[("EUR", "USD")]["rate"] == pytest.approx(1.08)
        assert rates[("EUR", "USD")]["rate_micros"] == 108_000_000
        assert rates[("EUR", "USD")]["stale"] is False
        assert rates[("EUR", "GBP")]["stale"] is True
        assert rates[("EUR", "GBP")]["as_of_date"] == "2026-12-10"
        assert view["threshold_days"] == 3
        assert reports.get_fx_view(session, env.workspace_id, as_of="2026-12-22")["warnings"] == []


def test_fx_view_empty_database(env):
    with env.session() as session:
        view = reports.get_fx_view(session, env.workspace_id)
        assert view["rates"] == []
        assert view["latest_date"] is None
        assert view["stale"] is True
        assert view["warnings"] == ["fx_rates_missing"]


def test_goals_view_shape(env):
    with env.session() as session:
        session.add(
            Goal(
                id="goal-1", workspace_id=env.workspace_id, name="House", target_amount_minor=1_800_000,
                currency="EUR", target_date=date(2028, 6, 30), current_saved_minor=300_000,
                monthly_contribution_minor=50_000,
            )
        )
        session.commit()
    with env.session() as session:
        view = reports.get_goals_view(session, env.workspace_id, as_of="2026-12-22")
        assert view["count"] == 1 and view["base_currency"] == "EUR"
        goal = view["goals"][0]
        assert set(goal) >= {
            "goal_id", "name", "target_amount_minor", "currency", "target_date",
            "current_saved_minor", "monthly_contribution_minor", "share",
            "required_monthly_minor", "target_base_minor", "current_saved_base_minor",
            "months_remaining",
        }
        assert goal["goal_id"] == "goal-1" and goal["months_remaining"] == 18
        assert goal["share"] == pytest.approx(300_000 / 1_800_000, abs=1e-6)
        assert goal["required_monthly_minor"] == -(-1_500_000 // 18)
