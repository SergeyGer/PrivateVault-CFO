"""Robust median/MAD anomaly detection and evaluation."""

from __future__ import annotations

from datetime import date

import pytest

from pvcfo.engine.anomalies import (
    detect_anomalies,
    evaluate_anomalies,
    median_mad,
    modified_z_score,
)
from tests.fixtures.ledger.helpers import make_account, post, temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def _seed_expenses(session, env, account):
    baseline = [
        (date(2026, 5, 5), 1_000),
        (date(2026, 6, 5), 1_100),
        (date(2026, 7, 5), 900),
        (date(2026, 8, 5), 1_000),
        (date(2026, 9, 5), 1_050),
        (date(2026, 10, 5), 950),
    ]
    ids = {}
    for index, (booking, amount) in enumerate(baseline):
        tx = post(
            session, env.workspace_id, account, booking, -amount, "groceries",
            reference=f"BASE-{index}", counterparty_name="Rheinmarkt",
        )
        ids[booking] = tx.id
    anomaly = post(
        session, env.workspace_id, account, date(2026, 11, 5), -10_000, "groceries",
        reference="ANOMALY", counterparty_name="Rheinmarkt",
    )
    normal = post(
        session, env.workspace_id, account, date(2026, 11, 7), -1_050, "groceries",
        reference="NORMAL", counterparty_name="Rheinmarkt",
    )
    return ids, anomaly, normal


def test_detects_large_expense_against_prior_six_months(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        _, anomaly, normal = _seed_expenses(session, env, account)
        session.commit()
    with env.session() as session:
        candidates = detect_anomalies(session, env.workspace_id, "2026-12-22")
        ids = {candidate["transaction_id"] for candidate in candidates}
        assert anomaly.id in ids
        assert normal.id not in ids
        candidate = next(c for c in candidates if c["transaction_id"] == anomaly.id)
        assert candidate["category"] == "groceries"
        assert candidate["currency"] == "EUR"
        assert candidate["amount_minor"] == 10_000
        assert candidate["median_minor"] == 1_000
        assert candidate["mad_minor"] == 50
        assert candidate["modified_z_score"] >= 3.5
        assert candidate["deviation_minor"] == 9_000
        assert candidate["reason"]
        assert candidate["reasons"] == ["modified_z_score", "absolute_deviation"]
        assert candidate["merchant_key"] == "rheinmarkt"
        assert len(candidates) == 1


def test_threshold_floor_and_target_window(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        _seed_expenses(session, env, account)
        session.commit()
    with env.session() as session:
        assert detect_anomalies(
            session, env.workspace_id, "2026-12-22", threshold=500
        ) == []
        assert detect_anomalies(
            session, env.workspace_id, "2026-12-22", absolute_floor_minor=100_000
        ) == []
        in_november = detect_anomalies(
            session, env.workspace_id, "2026-12-22", since="2026-11-01"
        )
        assert len(in_november) == 1
        assert detect_anomalies(
            session, env.workspace_id, "2026-12-22", until="2026-10-31"
        ) == []
        assert detect_anomalies(session, env.workspace_id, "2026-01-01") == []


def test_lookback_baseline_is_rolling_not_future(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        # Build six calm months, then a single large month, then calm again.
        for month in range(1, 7):
            post(
                session, env.workspace_id, account, date(2026, month, 5), -1_000, "dining",
                reference=f"CALM-{month}", counterparty_name="Bistro Nord",
            )
        spike = post(
            session, env.workspace_id, account, date(2026, 7, 5), -20_000, "dining",
            reference="SPIKE", counterparty_name="Bistro Nord",
        )
        # August is scored against March-July including the spike; a return to
        # 1,000 is below the median and not an "unusually large" outlier.
        post(
            session, env.workspace_id, account, date(2026, 8, 5), -1_000, "dining",
            reference="AFTER", counterparty_name="Bistro Nord",
        )
        session.commit()
    with env.session() as session:
        candidates = detect_anomalies(session, env.workspace_id, "2026-12-22")
        flagged = [candidate["transaction_id"] for candidate in candidates]
        assert spike.id in flagged
        assert len(flagged) == 1


def test_modified_z_score_and_median_mad_helpers():
    median, mad = median_mad([1000, 1100, 900])
    assert median == 1000 and mad == 100
    assert median_mad([]) == (0, 0)
    assert float(modified_z_score(2000, 1000, 0)) == pytest.approx(6.745, rel=1e-3)
    assert modified_z_score(1000, 1000, 0) == 0
    assert float(modified_z_score(1100, 1000, 100)) == pytest.approx(0.6745, rel=1e-6)


def test_evaluate_anomalies_metrics():
    labels = {
        "a": True,
        "c": True,
        "b": False,
        "d": False,
    }
    predicted = [{"transaction_id": "a"}, {"transaction_id": "b"}]
    metrics = evaluate_anomalies(predicted, labels)
    assert metrics["tp"] == 1 and metrics["fp"] == 1 and metrics["fn"] == 1 and metrics["tn"] == 1
    assert metrics["precision"] == pytest.approx(0.5)
    assert metrics["recall"] == pytest.approx(0.5)
    assert metrics["fpr"] == pytest.approx(0.5)
    structured = [
        {"tx_id": "a", "is_anomaly": True},
        {"tx_id": "b", "is_anomaly": False},
        {"tx_id": "d", "is_anomaly": False},
    ]
    structured_metrics = evaluate_anomalies(predicted, structured)
    assert structured_metrics["tp"] == 1 and structured_metrics["fp"] == 1
    assert structured_metrics["fpr"] == pytest.approx(1 / 2)
    assert evaluate_anomalies(["a"], labels)["precision"] == pytest.approx(1.0)
