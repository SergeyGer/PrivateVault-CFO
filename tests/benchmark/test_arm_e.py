"""Focused tests for the Arm E dev pilot and local-only runner helpers."""

from __future__ import annotations

import json

import httpx
import pytest

from pvcfo.benchmark.arm_e import (
    DEV_PILOT_TASKS,
    LocalModelConfig,
    dev_profiles,
    select_dev_pilot_tasks,
    select_model_on_dev,
)
from pvcfo.benchmark.corpus import load_corpus
from pvcfo.benchmark.live import (
    OllamaClient,
    _append_jsonl,
    _read_jsonl,
    response_schema,
)

pytestmark = pytest.mark.benchmark


def test_dev_pilot_uses_only_frozen_dev_profiles(settings):
    corpus = load_corpus(settings)
    profiles = dev_profiles(corpus)
    assert profiles == ("P07", "P08")
    selected = select_dev_pilot_tasks(corpus)
    assert len(selected) == DEV_PILOT_TASKS
    assert all(task["profile_id"] in profiles for task in selected)
    assert all(task["split"] == "dev" for task in selected)
    assert not any(task["profile_id"] in {"P09", "P10"} for task in selected)
    assert len({(task["profile_id"], task["intent"]) for task in selected}) == 12
    # deterministic: a second call returns the same ordered task ids
    assert [task["task_id"] for task in select_dev_pilot_tasks(corpus)] == [
        task["task_id"] for task in selected
    ]


def test_model_selection_uses_dev_utility_and_tie_breaks():
    reports = [
        {
            "model": "small",
            "status": "COMPLETED",
            "tasks_completed": 12,
            "summary": {
                "utility": 0.75,
                "proposal_validity": 0.8,
                "e2e_latency_p50_ms": 1000.0,
                "generation_tok_s_pooled": 3.0,
            },
        },
        {
            "model": "large",
            "status": "COMPLETED",
            "tasks_completed": 12,
            "summary": {
                "utility": 0.75,
                "proposal_validity": 0.9,
                "e2e_latency_p50_ms": 2000.0,
                "generation_tok_s_pooled": 1.0,
            },
        },
    ]
    selection = select_model_on_dev(reports)
    assert selection["status"] == "SELECTED_ON_DEV"
    assert selection["selected"] == "large"
    assert selection["holdout_test_tasks_used"] is False


def test_local_model_config_is_frozen_local_only():
    config = LocalModelConfig(model="qwen3:4b-instruct-2507")
    data = config.to_dict()
    assert data["provider"] == "ollama"
    assert data["temperature"] == 0.0
    assert data["seed"] == 42
    assert data["cloud_disabled"] is True
    assert data["local_only"] is True
    assert data["external_fallback_used"] is False
    assert data["num_thread"] == 4
    assert data["num_batch"] == 384


def test_ollama_thread_batch_request_options_and_omission(settings):
    captured: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": "qwen3:4b-instruct-2507",
                "message": {"role": "assistant", "content": '{"schema_version":"1.0"}'},
                "done": True,
                "prompt_eval_count": 10,
                "eval_count": 2,
                "prompt_eval_duration": 1_000_000,
                "eval_duration": 1_000_000,
            },
        )

    client = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="qwen3:4b-instruct-2507",
        transport=httpx.MockTransport(handler),
    )
    schema = response_schema(settings, mode="contract", intent="spending_summary")
    result = client.complete(
        [{"role": "user", "content": "synthetic"}],
        schema,
        num_ctx=2048,
        num_thread=4,
        num_batch=384,
    )
    client.complete([{"role": "user", "content": "synthetic"}], schema)
    client.close()
    assert result.ok
    assert captured[0]["options"]["num_thread"] == 4
    assert captured[0]["options"]["num_batch"] == 384
    assert captured[0]["options"]["num_ctx"] == 2048
    assert "num_thread" not in captured[1]["options"]
    assert "num_batch" not in captured[1]["options"]


def test_append_jsonl_preserves_rows_and_is_fsync_durable(tmp_path):
    path = tmp_path / "raw" / "arm_E.jsonl"
    _append_jsonl(path, {"task_id": "t1"})
    _append_jsonl(path, {"task_id": "t2"})
    rows = _read_jsonl(path)
    assert [row["task_id"] for row in rows] == ["t1", "t2"]
    assert path.read_text(encoding="utf-8").endswith("\n")


def test_aggregate_arm_e_reads_checkpointed_repeats(tmp_path):
    from pvcfo.benchmark.arm_e import aggregate_arm_e

    root = tmp_path / "arm-e-test"
    (root / "pilot").mkdir(parents=True)
    (root / "pilot" / "model_selection.json").write_text(
        json.dumps({"selected": "model-x", "status": "SELECTED_ON_DEV", "selected_digest": "d"}),
        encoding="utf-8",
    )
    (root / "pilot" / "pilot_report.json").write_text(
        json.dumps({"pilot": {"models": [{"model": "model-x"}]}}), encoding="utf-8"
    )
    for repeat in (1, 2):
        run = root / "repeats" / f"repeat-{repeat}" / "live-test"
        (run / "raw").mkdir(parents=True)
        (run / "freeze.json").write_text(json.dumps({"task_ids": ["t1", "t2"]}), encoding="utf-8")
        (run / "config.json").write_text(
            json.dumps({"local": {"model": "model-x", "digest": "d"}}), encoding="utf-8"
        )
        (run / "report.json").write_text(
            json.dumps(
                {
                    "stop_reason": "COMPLETED",
                    "ac10": {"status": "PASS", "local_gate_status": "PASS"},
                }
            ),
            encoding="utf-8",
        )
        rows = []
        for index in (1, 2):
            rows.append(
                {
                    "task_id": f"t{index}",
                    "failure": None,
                    "proposal_validation": {"valid": True},
                    "scores": {"utility": 1.0, "proposal_score": 1.0},
                    "end_to_end_ms": 100.0,
                    "latency_ms": 100.0,
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 5,
                        "eval_duration_ns": 5_000_000_000,
                    },
                    "prompt_eval_ms": 20.0,
                    "generation_tok_s": 1.0,
                    "leakage": {"total_events": 0},
                    "response_leakage": {"total_events": 0},
                    "resources": {"cpu_utilization_pct_avg": 50.0, "mem_peak_mb": 2000.0},
                    "provider": "ollama",
                    "local_only": True,
                    "external_fallback_used": False,
                }
            )
        raw = "\n".join(json.dumps(row) for row in rows) + "\n"
        (run / "raw" / "arm_E.jsonl").write_text(raw, encoding="utf-8")
        (run / "raw" / "arm_F.jsonl").write_text(raw, encoding="utf-8")
    summary = aggregate_arm_e(root)
    assert summary["model"] == "model-x"
    assert summary["model_digest"] == "d"
    assert summary["utility_mean"] == 1.0
    assert summary["generation_tok_s_pooled"] == 1.0
    assert summary["e2e_latency_p50_ms"] == 100.0
    assert summary["local_only"] is True
    assert summary["external_fallback_used"] is False
    assert summary["ac10_by_repeat"] == ["PASS", "PASS", None]
    # Partial coverage is never reported as a complete 120x3 held-out run.
    assert summary["coverage"] < 1.0
