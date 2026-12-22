"""Recurring detection, persistence status, cadence helpers and evaluation."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from pvcfo.core.errors import NotFoundError
from pvcfo.db.models import Account, RecurringItem
from pvcfo.engine.recurring import (
    confirm_recurring,
    detect_recurring_candidates,
    dismiss_recurring,
    evaluate_recurring,
    monthly_equivalent_minor,
    refresh_recurring_items,
    total_monthly_equivalent_minor,
)
from tests.fixtures.ledger.helpers import make_account, post, temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def _post_series(session, env, account, *, merchant, category, start, count, step_days=30, amount=1_499):
    tx_ids = []
    for index in range(count):
        booking = date.fromordinal(start.toordinal() + index * step_days)
        tx = post(
            session, env.workspace_id, account, booking, -amount, category,
            counterparty_name=merchant, description=f"{merchant} payment",
            reference=f"{merchant}-{index}", external_tx_id=f"{merchant}-{index}",
        )
        tx_ids.append(tx.id)
    return tx_ids


def test_monthly_detection_and_stable_id(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        _post_series(
            session, env, account, merchant="Streamly", category="subscriptions",
            start=date(2026, 9, 15), count=3, step_days=30,
        )
        session.commit()
    with env.session() as session:
        candidates = detect_recurring_candidates(session, env.workspace_id, "2026-12-22")
        assert len(candidates) == 1
        candidate = candidates[0]
        assert candidate["merchant_key"] == "streamly"
        assert candidate["cadence"] == "monthly"
        assert candidate["occurrence_count"] == 3
        assert candidate["average_amount_minor"] == 1_499
        assert candidate["currency"] == "EUR"
        assert candidate["status"] == "suspected"
        assert 0.0 <= candidate["confidence"] <= 1.0
        assert candidate["last_seen_date"] == date(2026, 11, 14)
        assert candidate["next_expected_date"] == date(2026, 12, 14)
        assert candidate["item_id"] == detect_recurring_candidates(
            session, env.workspace_id, "2026-12-22"
        )[0]["item_id"]
        # Candidate detection is read-only.
        assert session.scalars(select(RecurringItem)).all() == []
        assert len(candidate["evidence"]["transaction_ids"]) == 3


def test_weekly_requires_four_occurrences(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        # Unknown merchants are not filtered by the catalogue's
        # recurring/non-recurring flag; cadence/amount evidence decides.
        _post_series(
            session, env, account, merchant="Corner Shop", category="groceries",
            start=date(2026, 10, 1), count=4, step_days=7, amount=24_500,
        )
        _post_series(
            session, env, account, merchant="Deli Corner", category="groceries",
            start=date(2026, 10, 1), count=3, step_days=7, amount=5_800,
        )
        session.commit()
    with env.session() as session:
        candidates = detect_recurring_candidates(session, env.workspace_id, "2026-12-22")
        assert len(candidates) == 1
        candidate = candidates[0]
        assert candidate["merchant_key"].startswith("m_")
        assert candidate["cadence"] == "weekly"
        assert candidate["occurrence_count"] == 4
        assert candidate["average_amount_minor"] == 24_500


def test_quarterly_and_annual_cadences(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        _post_series(
            session, env, account, merchant="Depotgebuehr", category="fees",
            start=date(2026, 2, 15), count=3, step_days=91, amount=2_400,
        )
        _post_series(
            session, env, account, merchant="Stadtbibliothek", category="education",
            start=date(2024, 1, 15), count=3, step_days=365, amount=1_800,
        )
        session.commit()
    with env.session() as session:
        candidates = {
            c["merchant_key"]: c
            for c in detect_recurring_candidates(session, env.workspace_id, "2026-12-22")
        }
        assert candidates["depot_gebuehr"]["cadence"] == "quarterly"
        assert candidates["stadtbibliothek"]["cadence"] == "annual"
        assert candidates["stadtbibliothek"]["next_expected_date"] == date(2027, 1, 14)


def test_amount_outlier_tolerance_and_unknown_merchant_fallback(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        # Third amount is far outside the robust tolerance -> only 2 consistent
        # occurrences remain, below the monthly minimum of 3.
        for index, amount in enumerate((1_099, 1_099, 50_000)):
            post(
                session, env.workspace_id, account,
                date(2026, 9 + index, 10), -amount, "subscriptions",
                counterparty_name="Klangwelt", reference=f"KL-{index}",
            )
        # No counterparty name: merchant key falls back to normalised description.
        for index in range(3):
            post(
                session, env.workspace_id, account, date(2026, 9 + index, 5), -3_499, "health",
                description="Local Gym", reference=f"GYM-{index}",
            )
        session.commit()
    with env.session() as session:
        candidates = {
            c["merchant_key"]: c
            for c in detect_recurring_candidates(session, env.workspace_id, "2026-12-22")
        }
        assert "klangwelt" not in candidates
        gym_keys = [key for key in candidates if key.startswith("m_")]
        assert len(gym_keys) == 1
        gym = candidates[gym_keys[0]]
        assert gym["display_name"] == "Local Gym"
        assert gym["average_amount_minor"] == 3_499


def test_refresh_preserves_confirmed_and_dismissed_status(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        _post_series(
            session, env, account, merchant="Streamly", category="subscriptions",
            start=date(2026, 9, 15), count=3, step_days=30,
        )
        session.commit()
    with env.session() as session:
        items = refresh_recurring_items(session, env.workspace_id, "2026-12-22")
        assert len(items) == 1
        item = items[0]
        item_id = item.id
        assert item.status == "suspected"
        assert item.id == detect_recurring_candidates(session, env.workspace_id, "2026-12-22")[0]["item_id"]
        confirm_recurring(session, env.workspace_id, item_id)
        session.commit()
    with env.session() as session:
        # A new occurrence updates counts but never the confirmed status.
        account = session.scalars(select(Account)).first()
        post(
            session, env.workspace_id, account, date(2026, 12, 15), -1_499, "subscriptions",
            counterparty_name="Streamly", reference="STREAM-DEC", external_tx_id="STREAM-DEC",
        )
        session.commit()
    with env.session() as session:
        items = refresh_recurring_items(session, env.workspace_id, "2026-12-22")
        assert len(items) == 1
        assert items[0].id == item_id
        assert items[0].status == "confirmed"
        assert items[0].occurrence_count == 4
        dismiss_recurring(session, env.workspace_id, item_id)
        session.commit()
    with env.session() as session:
        items = refresh_recurring_items(session, env.workspace_id, "2026-12-22")
        assert items[0].status == "dismissed"
        with pytest.raises(NotFoundError):
            confirm_recurring(session, env.workspace_id, "missing")
        with pytest.raises(NotFoundError):
            dismiss_recurring(session, "other-workspace", item_id)


def test_monthly_equivalent_and_totals():
    assert monthly_equivalent_minor("weekly", 1_000) == 4_333
    assert monthly_equivalent_minor("monthly", 1_000) == 1_000
    assert monthly_equivalent_minor("quarterly", 3_000) == 1_000
    assert monthly_equivalent_minor("annual", 12_000) == 1_000
    assert monthly_equivalent_minor({"cadence": "weekly", "average_amount_minor": 1_000}) == 4_333
    items = [
        {"cadence": "monthly", "average_amount_minor": 1_500, "status": "confirmed"},
        {"cadence": "annual", "average_amount_minor": 12_000, "status": "suspected"},
        {"cadence": "monthly", "average_amount_minor": 9_999, "status": "dismissed"},
    ]
    assert total_monthly_equivalent_minor(items) == 2_500
    assert total_monthly_equivalent_minor(items, include_dismissed=True) == 12_499
    with pytest.raises(ValueError):
        monthly_equivalent_minor("irregular", 100)
    with pytest.raises(ValueError):
        monthly_equivalent_minor("monthly")


def test_evaluate_recurring_metrics():
    labels = {"streamly": True, "rheinmarkt": False, "unknown_merchant": False}
    predicted = [
        {"merchant_key": "streamly", "status": "confirmed"},
        {"merchant_key": "other", "status": "suspected"},
        {"merchant_key": "dismissed_one", "status": "dismissed"},
    ]
    metrics = evaluate_recurring(predicted, labels)
    assert metrics["tp"] == 1 and metrics["fp"] == 1
    assert metrics["precision"] == pytest.approx(0.5)
    assert metrics["recall"] == pytest.approx(1.0)
    # TN = 2 labelled negatives (rheinmarkt, unknown_merchant), FPR = 1/(1+2).
    assert metrics["fpr"] == pytest.approx(1 / 3)
    assert metrics["false_positive_rate"] == pytest.approx(1 / 3)
    structured = [
        {"merchant_key": "streamly", "is_recurring": True},
        {"merchant_key": "rheinmarkt", "is_recurring": False},
    ]
    structured_metrics = evaluate_recurring(
        predicted, structured, negative_keys=["unknown_merchant"]
    )
    assert structured_metrics["tp"] == 1
    assert structured_metrics["fpr"] == pytest.approx(1 / 3)
    # Dismissed predictions are excluded unless explicitly included.
    dismissed_only = [{"merchant_key": "dismissed_one", "status": "dismissed"}]
    assert evaluate_recurring(dismissed_only, {"streamly": True})["predicted"] == 0
    assert evaluate_recurring(
        dismissed_only, {"dismissed_one": True}, include_dismissed=True
    )["tp"] == 1
