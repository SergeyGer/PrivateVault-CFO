"""Fake-transport tests for the isolated live benchmark (no paid calls)."""

from __future__ import annotations

import json

import httpx
import pytest

from pvcfo.benchmark.arms import (
    build_raw_profile_context,
    leakage_scan,
    mask_outbound_context,
    pseudo_dto,
    score_task,
)
from pvcfo.benchmark.corpus import load_corpus
from pvcfo.benchmark.fixtures import make_synthetic_snapshot
from pvcfo.benchmark.live import (
    LIVE_ARM_DEFINITIONS,
    MODEL,
    MODEL_ALLOWLIST,
    PROVIDER_ALLOWLIST,
    BudgetGuard,
    BudgetStop,
    LiveBlockedError,
    OllamaClient,
    OpenRouterClient,
    PreparedRun,
    Pricing,
    RunOptions,
    TaskState,
    _empty_leakage,
    _load_scope,
    _verify_resume_freeze,
    _write_jsonl,
    response_schema,
    sha256_json,
)
from pvcfo.gateway.provider import generate_mock_proposal
from pvcfo.privacy.compiler import compile_outbound

pytestmark = pytest.mark.benchmark


def _state(settings, intent: str = "portfolio_scenario") -> tuple[TaskState, object, object]:
    snapshot = make_synthetic_snapshot()
    params = {"horizon_months": 6}
    task = {
        "task_id": "task-test-P09-portfolio_scenario-01",
        "profile_id": "P09",
        "intent": intent,
        "params": params,
        "question": "Synthetic benchmark question",
        "expected": {},
    }
    compiled = compile_outbound(
        snapshot, intent, mode="strict_hybrid", params=params, settings=settings
    )
    state = TaskState(
        task=task,
        task_id=str(task["task_id"]),
        profile_id="P09",
        intent=intent,
        expected={},
        task_meta={
            "task_id": task["task_id"],
            "intent": intent,
            "question": task["question"],
            "params": params,
            "profile_id": "P09",
        },
        task_meta_c={
            "task_id": task["task_id"],
            "intent": intent,
            "params": params,
            "profile_id": "P09",
        },
        local_answer={"intent": intent, "metrics": [], "evidence": []},
        normalized_params=params,
        local_answer_failure=None,
        local_answer_ms=0.0,
        evidence_result={
            "score": 0.0,
            "items": 0,
            "valid_items": 0,
            "empty": True,
            "invalid": [],
        },
        local_answer_scores={
            "intent_score": 1.0,
            "numeric_score": 0.0,
            "numeric_fields": [],
            "proposal_score": 0.0,
            "evidence_score": 0.0,
            "utility": 0.0,
        },
        compile_result=compiled,
        features=compiled.features,
        features_json=json.dumps(compiled.features, sort_keys=True, separators=(",", ":"))
        if compiled.features
        else None,
        d_leakage=_empty_leakage(),
    )
    return state, snapshot, compiled


def _valid_portfolio_proposal(state: TaskState, snapshot) -> dict:
    return generate_mock_proposal(pseudo_dto(snapshot, state.task))


def test_openrouter_request_body_structured_outputs_and_cost(settings):
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        content = json.dumps(
            {
                "schema_version": "1.0",
                "proposal_type": "compare_scenarios",
                "scenario_ids": ["BASE"],
                "candidate_actions": ["MAINTAIN_PLAN"],
                "reason_codes": ["NO_ACTION_NEEDED"],
                "uncertainty": "low",
            }
        )
        return httpx.Response(
            200,
            json={
                "id": "req-test-1",
                "model": "openai/gpt-4.1-nano",
                "provider": "Azure",
                "choices": [{"message": {"role": "assistant", "content": content}}],
                "usage": {
                    "prompt_tokens": 123,
                    "completion_tokens": 45,
                    "total_tokens": 168,
                    "cost": 0.0000321,
                },
            },
        )

    client = OpenRouterClient(
        api_key="sk-test-secret-never-log",
        base_url="https://openrouter.ai/api/v1",
        model=MODEL,
        transport=httpx.MockTransport(handler),
    )
    schema = response_schema(settings, mode="contract")
    messages = [
        {"role": "system", "content": "fixed system"},
        {"role": "user", "content": "synthetic user"},
    ]
    result = client.complete(messages, schema)
    client.close()

    assert result.ok
    assert result.parsed["proposal_type"] == "compare_scenarios"
    assert result.usage["prompt_tokens"] == 123
    assert result.usage["completion_tokens"] == 45
    assert result.usage["cost_usd"] == 0.0000321
    assert result.usage["cost_source"] == "response_usage"
    assert result.request_id == "req-test-1"
    assert captured["path"] == "/api/v1/chat/completions"
    body = captured["body"]
    assert body["model"] == MODEL
    assert body["messages"] == messages
    assert body["temperature"] == 0.0
    assert body["seed"] == 42
    assert body["max_completion_tokens"] == 400
    assert body["usage"] == {"include": True}
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == schema
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["provider"] == {
        "only": list(PROVIDER_ALLOWLIST),
        "allow_fallbacks": False,
        "require_parameters": True,
        "zdr": True,
        "data_collection": "deny",
    }
    assert captured["headers"]["authorization"] == "Bearer sk-test-secret-never-log"
    assert "sk-test-secret-never-log" not in json.dumps(result.usage)


def test_strict_response_schema_is_provider_compatible(settings):
    schema = response_schema(settings, mode="strict", intent="portfolio_scenario")
    assert schema["type"] == "object"
    assert "allOf" not in schema and "anyOf" not in schema
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["properties"]["proposal_type"]["enum"] == ["allocation_plan"]
    assert "minItems" not in schema["properties"]["scenario_ids"]
    assert "uniqueItems" not in schema["properties"]["scenario_ids"]
    assert "allocations" in schema["properties"]
    non_portfolio = response_schema(settings, mode="strict", intent="spending_summary")
    assert non_portfolio["properties"]["proposal_type"]["enum"] == ["compare_scenarios"]
    assert "allocations" not in non_portfolio["properties"]


def test_openrouter_model_allowlist_and_endpoint_verification(settings):
    with pytest.raises(LiveBlockedError):
        OpenRouterClient(
            api_key="test-key",
            base_url="https://openrouter.ai/api/v1",
            model="openai/gpt-4.1-mini",
            transport=httpx.MockTransport(lambda request: httpx.Response(500)),
        )
    with pytest.raises(ValueError):
        RunOptions(model="openai/gpt-4.1-mini").validate()

    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        return httpx.Response(
            200,
            json={
                "data": {
                    "endpoints": [
                        {
                            "provider_name": "OpenAI",
                            "name": "OpenAI | openai/gpt-4.1-nano",
                            "context_length": 1000000,
                            "supported_parameters": ["response_format"],
                            "pricing": {"prompt": "0.0000001", "completion": "0.0000004"},
                        },
                        {
                            "provider_name": "Azure",
                            "name": "Azure | openai/gpt-4.1-nano",
                            "context_length": 1047576,
                            "supported_parameters": [
                                "response_format",
                                "structured_outputs",
                                "temperature",
                            ],
                            "pricing": {
                                "prompt": "0.0000001",
                                "completion": "0.0000004",
                                "input_cache_read": "0.00000003",
                            },
                        },
                    ]
                }
            },
        )

    client = OpenRouterClient(
        api_key="test-key",
        base_url="https://openrouter.ai/api/v1",
        model=MODEL,
        transport=httpx.MockTransport(handler),
    )
    verification = client.verify_endpoints()
    client.close()
    assert verification["verified"] is True
    assert verification["provider_name"] == "Azure"
    assert verification["checks"]["structured_outputs_supported"] is True
    assert verification["pricing_per_token"]["prompt"] == 1e-7
    assert seen["path"] == f"/api/v1/models/{MODEL}/endpoints"


def test_ollama_request_body_and_local_schema(settings):
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "qwen2.5:7b-instruct-q4_K_M",
                "message": {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "schema_version": "1.0",
                            "proposal_type": "allocation_plan",
                            "scenario_ids": ["BASE"],
                            "candidate_actions": ["MAINTAIN_PLAN"],
                            "reason_codes": ["NO_ACTION_NEEDED"],
                            "uncertainty": "low",
                            "allocations": [
                                {"asset_class": "CASH", "pct": 50},
                                {"asset_class": "BONDS", "pct": 25},
                                {"asset_class": "EQUITY", "pct": 15},
                                {"asset_class": "OTHER", "pct": 10},
                            ],
                        }
                    ),
                },
                "done": True,
                "prompt_eval_count": 77,
                "eval_count": 33,
            },
        )

    client = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="qwen2.5:7b-instruct-q4_K_M",
        transport=httpx.MockTransport(handler),
    )
    schema = response_schema(settings, mode="strict", intent="portfolio_scenario")
    messages = [{"role": "user", "content": "synthetic local context"}]
    result = client.complete(messages, schema)
    client.close()

    assert result.ok
    assert result.usage["prompt_tokens"] == 77
    assert result.usage["completion_tokens"] == 33
    assert result.usage["cost_usd"] == 0.0
    assert captured["path"] == "/api/chat"
    body = captured["body"]
    assert body["model"] == "qwen2.5:7b-instruct-q4_K_M"
    assert body["stream"] is False
    assert body["keep_alive"] == "1h"
    assert body["format"] == schema
    assert body["options"]["temperature"] == 0.0
    assert body["options"]["num_predict"] == 400
    assert body["options"]["num_ctx"] == 8192
    assert "authorization" not in captured["headers"]


def test_proposal_id_normalization_and_invalid_rejection_scoring(settings):
    state, _snapshot, _compiled = _state(settings)
    snapshot = make_synthetic_snapshot()
    task = state.task
    compiled = compile_outbound(
        snapshot, "portfolio_scenario", mode="strict_hybrid", params=state.normalized_params, settings=settings
    )
    state.features = compiled.features
    valid = generate_mock_proposal(pseudo_dto(snapshot, task))
    lower = dict(valid)
    lower["proposal_type"] = str(lower["proposal_type"]).lower()
    lower["scenario_ids"] = [str(item).lower() for item in lower["scenario_ids"]]
    lower["candidate_actions"] = [str(item).lower() for item in lower["candidate_actions"]]
    lower["reason_codes"] = [str(item).lower() for item in lower["reason_codes"]]
    lower["allocations"] = [
        {**item, "asset_class": str(item["asset_class"]).lower()}
        for item in lower.get("allocations", [])
    ]
    from pvcfo.benchmark.live import _validate_live_proposal

    validation, normalized = _validate_live_proposal(lower, arm="D", state=state, snapshot=snapshot)
    assert normalized["proposal_type"] == "allocation_plan"
    assert normalized["allocations"][0]["asset_class"] in {"CASH", "BONDS", "EQUITY", "OTHER"}
    assert validation["valid"] is True
    scores_valid = score_task(
        task=task,
        expected={},
        answer=state.local_answer,
        validation=validation,
        evidence_result=state.evidence_result,
    )
    assert scores_valid["proposal_score"] == 1.0

    invalid = dict(valid)
    invalid["allocations"] = [
        {**item, "pct": 10} for item in invalid["allocations"]
    ]
    invalid_validation, _ = _validate_live_proposal(invalid, arm="D", state=state, snapshot=snapshot)
    assert invalid_validation["valid"] is False
    codes = {item["code"] for item in invalid_validation["rejection_reasons"]}
    assert "ALLOCATION_SUM_INVALID" in codes
    scores_invalid = score_task(
        task=task,
        expected={},
        answer=state.local_answer,
        validation=invalid_validation,
        evidence_result=state.evidence_result,
    )
    assert scores_invalid["proposal_score"] == 0.0
    assert scores_invalid["utility"] < scores_valid["utility"]


def test_budget_hard_cap_and_call_limit():
    guard = BudgetGuard(
        total_cap_usd=0.15,
        prior_spend_usd=0.0,
        max_paid_calls=10,
        pricing=Pricing(),
        safety_buffer_usd=0.0,
    )
    worst_case = guard.check_before_call(1_000_000, 400)
    assert worst_case == pytest.approx(0.10016)
    guard.settle(0.10, {"prompt_tokens": 1_000_000, "completion_tokens": 400})
    with pytest.raises(BudgetStop) as exc:
        guard.check_before_call(1_000_000, 400)
    assert exc.value.stop_reason == "BUDGET_EXCEEDED"

    call_limited = BudgetGuard(
        total_cap_usd=100.0,
        prior_spend_usd=0.0,
        max_paid_calls=1,
        pricing=Pricing(),
        safety_buffer_usd=0.0,
    )
    call_limited.check_before_call(100, 10)
    call_limited.settle(0.0, {"prompt_tokens": 100, "completion_tokens": 10})
    with pytest.raises(BudgetStop) as exc:
        call_limited.check_before_call(100, 10)
    assert exc.value.stop_reason == "CALL_LIMIT_REACHED"


def test_arm_isolation_and_synthetic_leakage(settings):
    corpus = load_corpus(settings)
    raw = build_raw_profile_context(corpus, "P09")
    masked = mask_outbound_context(raw, settings)
    ratio = {"profile_id": "P09", "ratios": {"savings_rate_pct": 12.5}}
    state, _snapshot, _compiled = _state(settings)
    state.task_id = "task-test-P09-portfolio_scenario-01"
    state.task["task_id"] = state.task_id
    state.task_meta["task_id"] = state.task_id
    prepared = PreparedRun(
        settings=settings,
        corpus=corpus,
        selected=[state],
        snapshots={"P09": _snapshot},
        contexts={"A": {"P09": raw}, "B": {"P09": masked}, "C": {"P09": ratio}},
        context_json={
            "A": {"P09": json.dumps(raw, sort_keys=True)},
            "B": {"P09": json.dumps(masked, sort_keys=True)},
            "C": {"P09": json.dumps(ratio, sort_keys=True)},
        },
        profile_leaks={
            "A": {"P09": leakage_scan(raw, settings=settings, canaries=corpus.canaries)},
            "B": {"P09": leakage_scan(masked, settings=settings, canaries=corpus.canaries)},
            "C": {"P09": leakage_scan(ratio, settings=settings, canaries=corpus.canaries)},
            "E": {"P09": leakage_scan(ratio, settings=settings, canaries=corpus.canaries)},
        },
        task_leaks={arm: {state.task_id: _empty_leakage()} for arm in ("A", "B", "C", "D", "E", "F")},
        retrieval={"status": "NOT_RUN", "reason": "unit test"},
        environment={},
        known={},
    )
    assert prepared.leakage_for("A", state)["canary_events"] > 0
    for arm in ("B", "C", "D", "E", "F"):
        assert prepared.leakage_for(arm, state)["total_events"] == 0
    assert "CANARY-PII-" in json.dumps(prepared.context_for("A", state))
    assert "CANARY-PII-" not in json.dumps(prepared.context_for("B", state))
    assert settings.cloud_provider == "mock"
    assert settings.live_cloud_enabled is False
    assert any("benchmark-only" in item["isolation"] for item in LIVE_ARM_DEFINITIONS)


def test_resume_freeze_verification(settings, tmp_path):
    prompt_specs = [{"arm": "A", "task_id": "t1", "prompt_sha256": "abc"}]
    config = {
        "dataset": {
            "corpus_manifest_sha256": "manifest-sha",
            "corpus_manifest_canonical_sha256": "canonical-sha",
            "task_ids": ["t1"],
            "task_count": 1,
        },
        "arms": [{"arm": "A", "name": "Full Context"}],
        "cloud": {
            "model": MODEL,
            "model_allowlist": list(MODEL_ALLOWLIST),
            "provider_allowlist": list(PROVIDER_ALLOWLIST),
            "routing": {"only": list(PROVIDER_ALLOWLIST)},
            "temperature": 0.0,
            "max_output_tokens": 400,
            "response_schema": "strict",
            "response_schema_sha256": "schema-sha",
            "seed": 42,
            "timeout_seconds": 90.0,
            "max_retries": 1,
            "strict": True,
        },
        "local": {
            "model": "qwen2.5:7b-instruct-q4_K_M",
            "base_url": "http://127.0.0.1:11434",
            "temperature": 0.0,
            "max_output_tokens": 400,
            "num_ctx": 8192,
            "timeout_seconds": 300.0,
            "format": "json_schema",
            "response_schema_mode": "strict",
        },
        "prompt": {"prompt_digests_sha256": sha256_json(prompt_specs)},
        "budget": {"total_cap_usd": 5.0},
    }
    results_dir = tmp_path / "live-test"
    results_dir.mkdir()
    freeze = {
        "config_sha256": sha256_json(config),
        "task_ids": ["t1"],
        "corpus_manifest_sha256": "manifest-sha",
        "arms": config["arms"],
    }
    (results_dir / "freeze.json").write_text(json.dumps(freeze), encoding="utf-8")
    options = RunOptions(
        model=MODEL,
        arms=("A",),
        task_ids=["t1"],
        max_cost_usd=5.0,
        local_timeout_seconds=300.0,
    )
    selected_raw = [{"task_id": "t1"}]
    _verify_resume_freeze(
        config,
        results_dir,
        options=options,
        selected_raw=selected_raw,
        prompt_specs=prompt_specs,
    )
    with pytest.raises(ValueError):
        _verify_resume_freeze(
            config,
            results_dir,
            options=options,
            selected_raw=[{"task_id": "other"}],
            prompt_specs=prompt_specs,
        )


def test_resume_retry_failed_filters_failed_records(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    rows = [
        {"arm": "A", "task_id": "t1", "status": "ok", "failure": None},
        {"arm": "A", "task_id": "t2", "status": "failed", "failure": "HTTP_500"},
    ]
    _write_jsonl(raw_dir / "arm_A.jsonl", rows)
    records, done = _load_scope(raw_dir, ("A",), retry_failed=True)
    assert [record["task_id"] for record in records["A"]] == ["t1"]
    assert done == {("A", "t1")}
    retried = [json.loads(line) for line in (raw_dir / "retried_arm_A.jsonl").read_text().splitlines()]
    assert retried[0]["task_id"] == "t2"
