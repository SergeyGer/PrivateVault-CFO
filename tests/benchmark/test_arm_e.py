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


def _synthetic_record(
    task_id: str,
    *,
    intent: str = "spending_summary",
    proposal: dict | None = None,
    validation_codes: list[str] | None = None,
    valid: bool = True,
    numeric_score: float = 1.0,
    proposal_score: float = 1.0,
    utility: float | None = None,
) -> dict:
    codes = validation_codes or []
    scores = {
        "intent_score": 1.0,
        "numeric_score": numeric_score,
        "evidence_score": 1.0,
        "proposal_score": proposal_score,
    }
    scores["utility"] = (
        utility
        if utility is not None
        else (scores["intent_score"] + numeric_score + proposal_score + 1.0) / 4.0
    )
    return {
        "task_id": task_id,
        "intent": intent,
        "proposal_received": True,
        "failure": None,
        "failure_code": None,
        "proposal": proposal or {},
        "proposal_validation": {
            "valid": valid,
            "rejection_reasons": [{"code": code} for code in codes],
        },
        "validation_rejection_codes": codes,
        "scores": scores,
        "usage": {"cost_usd": 0.0},
        "provider": "ollama",
        "local_only": True,
        "external_fallback_used": False,
    }


def _valid_proposal() -> dict:
    return {
        "schema_version": "1.0",
        "proposal_type": "compare_scenarios",
        "scenario_ids": ["BASE"],
        "candidate_actions": ["MAINTAIN_PLAN"],
        "reason_codes": ["NO_ACTION_NEEDED"],
        "uncertainty": "low",
    }


def test_validity_analysis_classifies_invalid_proposals_and_rejections():
    from pvcfo.benchmark.arm_e import _validity_analysis

    duplicate_proposal = _valid_proposal()
    duplicate_proposal["reason_codes"] = ["LIQUIDITY_RISK", "LIQUIDITY_RISK"]
    allocation_proposal = {
        **_valid_proposal(),
        "proposal_type": "allocation_plan",
        "allocations": [
            {"asset_class": "CASH", "pct": 50.0},
            {"asset_class": "BONDS", "pct": 30.0},
            {"asset_class": "EQUITY", "pct": 10.0},
        ],
    }
    records = [
        _synthetic_record("t1", proposal=_valid_proposal()),
        _synthetic_record(
            "t2",
            proposal=duplicate_proposal,
            validation_codes=["PROPOSAL_SCHEMA_INVALID"],
            valid=False,
            proposal_score=0.0,
            utility=0.75,
        ),
        _synthetic_record(
            "t3",
            intent="portfolio_scenario",
            proposal=allocation_proposal,
            validation_codes=["ALLOCATION_SUM_INVALID"],
            valid=False,
            proposal_score=0.0,
            utility=0.75,
        ),
    ]
    f_records = [_synthetic_record(f"t{index}") for index in (1, 2, 3)]
    analysis = _validity_analysis(records, f_records)
    assert analysis["records"] == 3
    assert analysis["valid_proposals"] == 1
    assert analysis["invalid_proposals"] == 2
    assert analysis["proposal_validity"] == pytest.approx(0.333333, abs=1e-6)
    assert analysis["raw_json_parse_failures"] == 0
    assert analysis["invalid_reasons"]["schema_contract_invalid"] == 1
    assert analysis["invalid_reasons"]["allocation_sum_invalid"] == 1
    assert analysis["schema_contract_invalid_all_duplicate_array_items"] is True
    assert analysis["duplicate_array_item_field_counts"] == {"reason_codes": 1}
    assert analysis["rejection_code_counts"] == {
        "ALLOCATION_SUM_INVALID": 1,
        "PROPOSAL_SCHEMA_INVALID": 1,
    }
    handling = analysis["invalid_proposal_handling"]
    assert handling["all_invalid_rejected_by_validator"] is True
    assert handling["invalid_accepted_as_truth"] == 0
    assert handling["invalid_with_numeric_score_1"] == 2
    quality = analysis["raw_vs_final_quality"]
    assert quality["raw_model_proposal_validity"] == pytest.approx(0.333333, abs=1e-6)
    assert quality["final_arm_e_utility_mean"] == pytest.approx(0.833333, abs=1e-6)
    assert quality["final_arm_f_deterministic_utility_mean"] == 1.0
    assert quality["invalid_proposal_user_visible_numeric_degradation"] is False


def test_checkpoint_integrity_detects_duplicate_and_missing_rows(tmp_path):
    from pvcfo.benchmark.arm_e import _checkpoint_integrity

    run_dir = tmp_path / "run"
    (run_dir / "raw").mkdir(parents=True)
    rows = [
        _synthetic_record("t1"),
        _synthetic_record("t2"),
    ]
    raw = "\n".join(json.dumps(row) for row in rows) + "\n"
    (run_dir / "raw" / "arm_E.jsonl").write_text(raw, encoding="utf-8")
    (run_dir / "raw" / "arm_F.jsonl").write_text(raw, encoding="utf-8")
    (run_dir / "report.json").write_text(
        json.dumps(
            {
                "cost": {"actual_usd": 0.0},
                "provider_attempts": {"total_paid_attempts": 0},
                "provider_live": False,
                "local_only": True,
            }
        ),
        encoding="utf-8",
    )
    intact = _checkpoint_integrity(run_dir, ["t1", "t2"])
    assert intact["ok"] is True
    assert intact["all_expected_e_tasks_present"] is True
    assert intact["all_e_provider_ollama"] is True
    assert intact["all_e_zero_usage_cost"] is True
    assert intact["report_paid_attempts_zero"] is True
    assert intact["report_actual_cost_zero"] is True

    (run_dir / "raw" / "arm_E.jsonl").write_text(
        raw + json.dumps(_synthetic_record("t1")) + "\n", encoding="utf-8"
    )
    duplicated = _checkpoint_integrity(run_dir, ["t1", "t2", "t3"])
    assert duplicated["ok"] is False
    assert duplicated["duplicate_e_task_ids"] == 1
    assert duplicated["missing_e_task_ids"] == ["t3"]


def test_config_core_removes_only_loopback_endpoint():
    from pvcfo.benchmark.arm_e import _config_core

    config = LocalModelConfig(base_url="http://127.0.0.1:11436")
    data = config.to_dict()
    core = _config_core(data)
    assert "base_url" not in core
    assert core["model"] == data["model"]
    assert core["num_thread"] == data["num_thread"]
    assert core["num_batch"] == data["num_batch"]
    assert core["temperature"] == 0.0
    assert core["seed"] == 42


def test_import_reference_pilot_copies_without_changing_selection(tmp_path):
    from pvcfo.benchmark.arm_e import import_reference_pilot

    model = "qwen2.5:7b-instruct-q4_K_M"
    slug = "qwen2.5_7b-instruct-q4_K_M"
    source = tmp_path / "source"
    target = tmp_path / "target"
    (source / "pilot" / slug / "raw").mkdir(parents=True)
    (target / "pilot").mkdir(parents=True)
    report = {
        "model": model,
        "model_digest": "digest-7b",
        "tasks_planned": 12,
        "tasks_completed": 12,
        "status": "COMPLETED",
        "summary": {"utility": 0.5},
        "config": {
            "task_ids": ["t1", "t2"],
            "prompt": {"prompt_digests_sha256": "prompt-sha"},
        },
    }
    (source / "pilot" / slug / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (source / "pilot" / slug / "raw" / "arm_E.jsonl").write_text(
        "\n".join("{}" for _ in range(12)) + "\n", encoding="utf-8"
    )
    (source / "pilot" / "pilot_report.json").write_text(
        json.dumps({"pilot": {"models": [{"model": model}]}}), encoding="utf-8"
    )
    (target / "pilot" / "config_freeze.json").write_text(
        json.dumps(
            {
                "task_ids": ["t1", "t2"],
                "prompt_digests_sha256": "prompt-sha",
            }
        ),
        encoding="utf-8",
    )
    selection = {"selected": "qwen2.5:3b-instruct-q4_K_M", "status": "SELECTED_ON_DEV"}
    (target / "pilot" / "model_selection.json").write_text(
        json.dumps(selection), encoding="utf-8"
    )
    imported = import_reference_pilot(source, target)
    assert imported["model"] == model
    assert (target / "pilot" / slug / "report.json").is_file()
    assert (target / "pilot" / slug / "raw" / "arm_E.jsonl").is_file()
    assert (target / "pilot" / "pilot_7b_reference.json").is_file()
    assert json.loads(
        (target / "pilot" / "model_selection.json").read_text(encoding="utf-8")
    ) == selection

    (source / "pilot" / slug / "raw" / "arm_E.jsonl").write_text(
        "{}\n", encoding="utf-8"
    )
    with pytest.raises(RuntimeError, match="incomplete"):
        import_reference_pilot(source, target)


def test_repeat_index_mode_allows_only_endpoint_variation(tmp_path, settings, monkeypatch):
    from pvcfo.benchmark import arm_e

    root = tmp_path / "arm-e"
    (root / "pilot").mkdir(parents=True)
    model = "qwen2.5:3b-instruct-q4_K_M"
    (root / "pilot" / "model_selection.json").write_text(
        json.dumps(
            {
                "selected": model,
                "status": "SELECTED_ON_DEV",
                "selected_digest": "digest-3b",
            }
        ),
        encoding="utf-8",
    )
    root_config = LocalModelConfig(
        model=model, base_url="http://127.0.0.1:11435"
    )
    freeze = {
        "task_ids": ["t1"],
        "model": model,
        "model_digest": "digest-3b",
        "prompt": {"prompt_digests_sha256": "prompt-sha"},
        "model_config": root_config.to_dict(),
        "repeats_planned": 3,
    }
    (root / "freeze.json").write_text(json.dumps(freeze), encoding="utf-8")
    worker_config = LocalModelConfig(
        model=model, base_url="http://127.0.0.1:11436"
    )

    def fake_freeze(_settings, _corpus, config, *, repeats):
        return {
            **freeze,
            "model_config": config.to_dict(),
            "repeats_planned": repeats,
            "frozen_at": "2026-01-01T00:00:00Z",
        }

    monkeypatch.setattr(arm_e, "_heldout_freeze", fake_freeze)
    calls = []

    def fake_run(_settings, options, *, resume=None, progress=None):
        calls.append((options.local_base_url, resume))
        run_dir = root / "repeats" / "repeat-2" / "live-fake"
        (run_dir / "raw").mkdir(parents=True, exist_ok=True)
        return {
            "files": {"results_dir": str(run_dir)},
            "stop_reason": "COMPLETED",
        }

    monkeypatch.setattr(arm_e, "run_live_benchmark", fake_run)
    with pytest.raises(ValueError, match="model_config"):
        arm_e.run_heldout_repeats(
            settings,
            None,
            worker_config,
            root=root,
            repeats=3,
            repeat_indices=(2,),
            allow_endpoint_variation=False,
        )
    summary = arm_e.run_heldout_repeats(
        settings,
        None,
        worker_config,
        root=root,
        repeats=3,
        repeat_indices=(2,),
        allow_endpoint_variation=True,
    )
    assert summary["mode"] == "repeat_subset"
    assert summary["repeat_indices"] == [2]
    assert calls == [("http://127.0.0.1:11436", None)]
    assert (root / "repeats" / "repeat-2").is_dir()
    assert not (root / "repeats" / "repeat-1").exists()
