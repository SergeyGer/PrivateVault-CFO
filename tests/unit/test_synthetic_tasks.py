"""Held-out task, retrieval and label consistency checks for corpus_v1."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from pvcfo.synthetic.oracle import OracleData

ROOT = Path(__file__).resolve().parents[2] / "datasets" / "synthetic" / "corpus_v1"


def _jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _load() -> dict:
    return {
        "data": OracleData(ROOT),
        "tasks": _jsonl(ROOT / "advisory_tasks.jsonl"),
        "questions": _jsonl(ROOT / "retrieval_questions.jsonl"),
        "documents": _jsonl(ROOT / "documents" / "documents.jsonl"),
        "forecast": json.loads((ROOT / "forecast_holdouts.json").read_text("utf-8")),
        "recurring": json.loads((ROOT / "recurring_labels.json").read_text("utf-8")),
        "anomalies": json.loads((ROOT / "anomaly_labels.json").read_text("utf-8")),
    }


def test_advisory_task_counts_and_splits() -> None:
    loaded = _load()
    tasks = loaded["tasks"]
    data: OracleData = loaded["data"]
    assert len(tasks) >= 100
    assert all(task["split"] in ("dev", "test") for task in tasks)
    by_split = Counter(task["split"] for task in tasks)
    assert by_split["test"] >= 100
    assert by_split["dev"] > 0
    by_profile_intent = Counter(
        (task["profile_id"], task["intent"]) for task in tasks if task["split"] == "test"
    )
    test_profiles = {profile_id for profile_id, profile in data.profiles.items() if profile["split"] == "test"}
    assert test_profiles == {"P09", "P10"}
    assert all(
        task["profile_id"] in test_profiles for task in tasks if task["split"] == "test"
    )
    assert all(
        task["profile_id"] in {"P07", "P08"} for task in tasks if task["split"] == "dev"
    )
    assert len({task["task_id"] for task in tasks}) == len(tasks)
    intents = {
        "spending_summary",
        "recurring_payments",
        "liquidity_forecast",
        "goal_feasibility",
        "fx_exposure",
        "portfolio_scenario",
    }
    assert {task["intent"] for task in tasks if task["split"] == "test"} == intents
    for profile_id in test_profiles:
        for intent in intents:
            assert by_profile_intent[(profile_id, intent)] >= 10


def test_advisory_expected_matches_independent_oracle() -> None:
    loaded = _load()
    data: OracleData = loaded["data"]
    for task in loaded["tasks"]:
        expected = data.expected(task["profile_id"], task["intent"], task["params"])
        assert task["expected"] == expected, task["task_id"]


def test_advisory_params_valid() -> None:
    loaded = _load()
    data: OracleData = loaded["data"]
    goals = {
        (goal["profile_id"], goal["goal_id"]): goal
        for items in data.goals_by_profile.values()
        for goal in items
    }
    for task in loaded["tasks"]:
        intent = task["intent"]
        params = task["params"]
        if intent == "spending_summary":
            assert params["months"] in (1, 3, 6)
            assert set(params) == {"months"}
        elif intent == "recurring_payments":
            assert params["months"] in (3, 6)
            assert set(params) == {"months"}
        elif intent in ("liquidity_forecast", "portfolio_scenario"):
            assert params["horizon_months"] in (3, 6, 12)
            assert set(params) == {"horizon_months"}
        elif intent == "goal_feasibility":
            assert set(params) == {"goal_id", "horizon_months"}
            goal = goals[(task["profile_id"], params["goal_id"])]
            assert params["horizon_months"] in (3, 6, 12)
            assert task["expected"]["months_remaining"] == goal["horizon_months"]
            assert task["expected"]["months_remaining"] == params["horizon_months"]
        elif intent == "fx_exposure":
            assert params == {}
        else:
            raise AssertionError(f"unknown intent {intent}")
        assert "CANARY-PII" not in json.dumps(task, ensure_ascii=False)


def test_retrieval_questions_recompute() -> None:
    loaded = _load()
    data: OracleData = loaded["data"]
    questions = loaded["questions"]
    documents = loaded["documents"]
    assert len(questions) >= 100
    by_split = Counter(question["split"] for question in questions)
    assert by_split["test"] >= 100
    assert by_split["dev"] > 0
    assert len({question["qid"] for question in questions}) == len(questions)
    assert all(
        question["profile_id"] in {"P09", "P10"}
        for question in questions
        if question["split"] == "test"
    )
    assert all(
        question["profile_id"] in {"P07", "P08"}
        for question in questions
        if question["split"] == "dev"
    )
    docs_by_tx: dict[str, set[str]] = defaultdict(set)
    for document in documents:
        keys = list(document.get("source_tx_keys") or [])
        if document.get("linked_tx_key"):
            keys.append(document["linked_tx_key"])
        for key in keys:
            docs_by_tx[key].add(document["doc_key"])
    tx_by_key = {
        tx["tx_key"]: tx
        for transactions in data.transactions_by_profile.values()
        for tx in transactions
    }
    assert all("CANARY-PII" not in question["question"] for question in questions)
    for question in questions:
        expected_tx = set(question["expected_tx_keys"])
        assert expected_tx
        assert all(key in tx_by_key for key in expected_tx)
        assert all(
            tx_by_key[key]["profile_id"] == question["profile_id"]
            and tx_by_key[key]["booking_date"][:7] == question["month"]
            and tx_by_key[key]["kind"] == "expense"
            for key in expected_tx
        )
        if question["question_type"] in ("merchant", "merchant_alias"):
            assert all(
                tx_by_key[key]["counterparty"] == question["target"] for key in expected_tx
            )
            recomputed = {
                tx["tx_key"]
                for tx in data.transactions_by_profile[question["profile_id"]]
                if tx["kind"] == "expense"
                and tx["booking_date"][:7] == question["month"]
                and tx["counterparty"] == question["target"]
            }
        else:
            assert question["question_type"] == "category"
            assert all(tx_by_key[key]["category"] == question["target"] for key in expected_tx)
            recomputed = {
                tx["tx_key"]
                for tx in data.transactions_by_profile[question["profile_id"]]
                if tx["kind"] == "expense"
                and tx["booking_date"][:7] == question["month"]
                and tx["category"] == question["target"]
            }
        assert expected_tx == recomputed
        docs = set(question["expected_document_keys"])
        assert docs
        assert docs == set().union(*(docs_by_tx[key] for key in expected_tx))
        assert all(docs_by_tx[key] for key in expected_tx)


def test_labels_align_with_transactions() -> None:
    loaded = _load()
    data: OracleData = loaded["data"]
    recurring = loaded["recurring"]
    anomalies = loaded["anomalies"]
    labels = recurring["labels"]
    series = {item["series_id"]: item for item in recurring["series"]}
    tx_by_key = {
        tx["tx_key"]: tx
        for transactions in data.transactions_by_profile.values()
        for tx in transactions
    }
    flagged = {
        tx_key
        for tx_key, tx in tx_by_key.items()
        if tx["recurring"]
    }
    assert set(labels) == flagged
    assert set(series) == {label["series_id"] for label in labels.values()}
    assert len(series) == len(recurring["series"])
    for tx_key, label in labels.items():
        tx = tx_by_key[tx_key]
        assert tx["series_id"] == label["series_id"]
        assert series[label["series_id"]]["profile_id"] == tx["profile_id"]
        assert series[label["series_id"]]["kind"] == tx["kind"]
        assert series[label["series_id"]]["monthly_equivalent_base_minor"] >= 0
    anomaly_keys = {item["tx_key"] for item in anomalies["labels"]}
    flagged_anomalies = {tx_key for tx_key, tx in tx_by_key.items() if tx["anomaly"]}
    assert anomaly_keys == flagged_anomalies
    for item in anomalies["labels"]:
        tx = tx_by_key[item["tx_key"]]
        assert tx["category"] == item["category"]
        assert item["reason"] == "large_amount_outlier"
    assert all("CANARY-PII" not in json.dumps(item) for item in anomalies["labels"])


def test_forecast_holdouts_match_monthly_series() -> None:
    loaded = _load()
    data: OracleData = loaded["data"]
    forecast = loaded["forecast"]
    assert forecast["base_currency"] == "EUR"
    assert forecast["holdout_horizon_months"] == 3
    assert set(forecast["profiles"]) == set(data.profiles)
    for profile_id, payload in forecast["profiles"].items():
        oracle_series = data.monthly_series(profile_id)
        assert payload["monthly"] == oracle_series
        assert payload["split"] == data.profiles[profile_id]["split"]
        origins = payload["holdout_origins"]
        assert [item["origin_month"] for item in origins] == [
            "2026-06",
            "2026-07",
            "2026-08",
        ]
        for item in origins:
            assert item["train_through"] == item["origin_month"]
            assert len(item["target_months"]) == 3
            assert all(month > item["origin_month"] for month in item["target_months"])
        month_series = [item["month"] for item in payload["monthly"]]
        assert month_series == sorted(month_series)
        assert month_series[-1] == "2026-11"
