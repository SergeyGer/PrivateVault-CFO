"""Overview API shape, formatting, runway bands and freshness."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from pvcfo.core.canonical import new_id
from pvcfo.core.money import format_minor
from pvcfo.db.models import Document, Goal, ImportJob
from pvcfo.engine import overview
from pvcfo.engine.overview import build_overview, list_accounts_view
from pvcfo.ledger import service
from pvcfo.ledger.reports import get_accounts_view
from tests.fixtures.ledger.helpers import make_account, post, temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def test_empty_overview_shape(env):
    with env.session() as session:
        view = build_overview(session, env.workspace_id, as_of="2026-12-22")
        assert view["as_of"] == "2026-12-22" and view["base_currency"] == "EUR"
        assert view["synthetic_data"] is True
        assert view["net_worth"] == {
            "amount_minor": 0, "formatted": format_minor(0, "EUR"), "stale": False,
        }
        for key in (
            "assets", "liabilities", "liquid_funds", "monthly_income", "monthly_expenses",
            "monthly_net_savings",
        ):
            assert view[key] == {"amount_minor": 0, "formatted": "0.00 EUR"}
        assert view["savings_rate_pct"] == 0.0
        assert view["liquidity_runway_months"] == 0.0
        assert view["liquidity_runway_band"] == "non_positive"
        assert len(view["cashflow"]) == 12
        assert view["cashflow"][0] == {
            "month": "2025-12", "income_minor": 0, "expenses_minor": 0, "net_minor": 0,
        }
        assert view["cashflow"][-1]["month"] == "2026-11"
        assert view["asset_allocation"] == []
        assert view["accounts"] == [] and view["recurring"] == [] and view["goals"] == []
        assert view["data_freshness"] == {
            "fx_latest_date": None,
            "fx_stale": True,
            "market_snapshot_date": None,
            "market_stale": True,
            "last_import_at": None,
            "recurring_last_seen": None,
        }
        assert "no_market_snapshot" in view["warnings"]
        assert "fx_rates_missing" in view["warnings"]
        assert list_accounts_view is get_accounts_view


def test_populated_overview_matches_snapshot_and_contract(env):
    with env.session() as session:
        giro = make_account(session, env.workspace_id, name="Giro")
        karte = make_account(
            session, env.workspace_id, name="Karte", kind="liability", subtype="credit_card"
        )
        service.post_opening_balance(
            session, env.workspace_id, account=giro, amount_minor=1_200_000,
            as_of_date=date(2026, 8, 1),
        )
        service.post_opening_balance(
            session, env.workspace_id, account=karte, amount_minor=-50_000,
            as_of_date=date(2026, 8, 1),
        )
        for month in (9, 10, 11):
            post(
                session, env.workspace_id, giro, date(2026, month, 5), 400_000, "salary",
                counterparty_name="Nordwerk GmbH", reference=f"SAL-{month}",
            )
            post(
                session, env.workspace_id, giro, date(2026, month, 10), -100_000, "groceries",
                counterparty_name="Rheinmarkt", reference=f"GRO-{month}",
            )
        session.add(
            Goal(
                id="goal-1", workspace_id=env.workspace_id, name="House", target_amount_minor=1_000_000,
                currency="EUR", target_date=date(2027, 12, 22), current_saved_minor=250_000,
                monthly_contribution_minor=10_000,
            )
        )
        document = Document(
            id=new_id(), workspace_id=env.workspace_id, kind="statement", filename="s.pdf",
            mime_type="application/pdf", size_bytes=1, sha256="b" * 64,
            storage_path="/tmp/s.pdf", status="COMMITTED",
        )
        session.add(document)
        session.flush()
        session.add(
            ImportJob(
                id=new_id(), workspace_id=env.workspace_id, document_id=document.id,
                kind="statement", status="COMMITTED", auto_commit=True, correlation_id=new_id(),
                created_at=datetime(2026, 12, 20, 10, 0, 0),
                updated_at=datetime(2026, 12, 20, 10, 0, 0),
            )
        )
        session.commit()
    with env.session() as session:
        view = build_overview(session, env.workspace_id, as_of="2026-12-22")
        accounts_view = get_accounts_view(session, env.workspace_id, as_of="2026-12-22")
        assert view["net_worth"] == {
            "amount_minor": 2_050_000,
            "formatted": "20,500.00 EUR",
            "stale": False,
        }
        assert view["assets"] == {"amount_minor": 2_100_000, "formatted": "21,000.00 EUR"}
        assert view["liabilities"] == {"amount_minor": 50_000, "formatted": "500.00 EUR"}
        assert view["liquid_funds"] == {"amount_minor": 2_100_000, "formatted": "21,000.00 EUR"}
        assert view["monthly_income"] == {"amount_minor": 400_000, "formatted": "4,000.00 EUR"}
        assert view["monthly_expenses"] == {"amount_minor": 100_000, "formatted": "1,000.00 EUR"}
        assert view["monthly_net_savings"] == {"amount_minor": 300_000, "formatted": "3,000.00 EUR"}
        assert view["savings_rate_pct"] == 75.0
        assert view["liquidity_runway_months"] == 21.0
        assert view["liquidity_runway_band"] == "gt_12_months"
        assert view["cashflow"][-1] == {
            "month": "2026-11", "income_minor": 400_000, "expenses_minor": 100_000, "net_minor": 300_000,
        }
        assert view["accounts"] == accounts_view["accounts"]
        assert [a["name"] for a in view["accounts"]] == ["Giro", "Karte"]
        allocation = view["asset_allocation"]
        assert allocation == [
            {"asset_class": "cash", "value_minor": 2_100_000, "share_pct": 100.0, "share": 1.0}
        ]
        assert view["recurring"] == []
        goal = view["goals"][0]
        assert goal == {
            "goal_id": "goal-1", "name": "House", "target_amount_minor": 1_000_000,
            "currency": "EUR", "target_date": "2027-12-22", "current_saved_minor": 250_000,
            "monthly_contribution_minor": 10_000, "share": 0.25,
            "required_monthly_minor": 62_500,
        }
        assert view["data_freshness"]["last_import_at"] == "2026-12-20T10:00:00"
        assert view["data_freshness"]["fx_latest_date"] is None
        assert view["data_freshness"]["market_stale"] is True
        assert view["risk_profile"] == "conservative"
        assert "no_market_snapshot" in view["warnings"]


def test_runway_bands_and_savings_rate_helpers():
    assert overview._runway(0, 10, 12) == (0.0, "non_positive")
    assert overview._runway(-5, 10, 12) == (0.0, "non_positive")
    assert overview._runway(100, 0, 12) == (None, "unknown")
    assert overview._runway(100, 10, 0) == (None, "unknown")
    assert overview._runway(50, 100, 12)[1] == "lt_1_month"
    assert overview._runway(200, 100, 12)[1] == "1_to_3_months"
    assert overview._runway(400, 100, 12)[1] == "3_to_6_months"
    assert overview._runway(800, 100, 12)[1] == "6_to_12_months"
    assert overview._runway(1_200, 100, 12) == (12.0, "gt_12_months")
    assert overview._savings_rate_pct(0, 100) == 0.0
    assert overview._savings_rate_pct(-1, 100) == 0.0
    assert overview._savings_rate_pct(100, 100) == 0.0
    assert overview._savings_rate_pct(100, 50) == 50.0


def test_missing_fx_marks_net_worth_stale_and_non_positive_liquidity(env):
    with env.session() as session:
        usd = make_account(session, env.workspace_id, name="USD", currency="USD")
        service.post_opening_balance(
            session, env.workspace_id, account=usd, amount_minor=100_000,
            as_of_date=date(2026, 10, 1),
        )
        session.commit()
    with env.session() as session:
        view = build_overview(session, env.workspace_id, as_of="2026-12-22")
        assert view["net_worth"]["amount_minor"] == 0
        assert view["net_worth"]["stale"] is True
        assert view["liquidity_runway_band"] == "non_positive"
        assert view["liquidity_runway_months"] == 0.0
        assert any(w.startswith("fx_missing:USD->EUR") for w in view["warnings"])
        assert view["asset_allocation"] == []


def test_demo_profile_marks_synthetic_data(tmp_path):
    with (
        temp_env(tmp_path, env={"PVC_FO_DEMO_MODE": "true", "PVC_FO_PROFILE": "demo"}) as demo_env,
        demo_env.session() as session,
    ):
        view = build_overview(session, demo_env.workspace_id, as_of="2026-12-22")
        assert view["synthetic_data"] is True
        workspace = session.get(
            __import__("pvcfo.db.models", fromlist=["Workspace"]).Workspace,
            demo_env.workspace_id,
        )
        assert workspace.is_demo is True
