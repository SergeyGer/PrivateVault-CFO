"""Static checks for the exported n8n workflows (no running n8n required).

The exports are the sanitized artifacts imported by scripts/bootstrap_n8n.py.
These tests pin the safety-relevant structure: only allowed node types, no
secret literals, no execution payload persistence, bounded polling/retries,
and the documented webhook/API routes.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import n8n_workflows  # noqa: E402

EXPORT_DIR = REPO_ROOT / "workflows" / "n8n"
ALLOWED_TYPES = {
    "n8n-nodes-base.webhook",
    "n8n-nodes-base.httpRequest",
    "n8n-nodes-base.if",
    "n8n-nodes-base.set",
    "n8n-nodes-base.wait",
    "n8n-nodes-base.respondToWebhook",
}

pytestmark = pytest.mark.integration


def _load(filename: str) -> dict:
    return json.loads((EXPORT_DIR / filename).read_text(encoding="utf-8"))


def _nodes_by_type(workflow: dict, node_type: str) -> list[dict]:
    return [node for node in workflow["nodes"] if node["type"] == node_type]


def _node(workflow: dict, name: str) -> dict:
    return next(node for node in workflow["nodes"] if node["name"] == name)


@pytest.mark.parametrize("key", ["a", "c"])
def test_export_matches_generator_and_is_valid(key: str) -> None:
    filename, builder = n8n_workflows.WORKFLOWS[key]
    path = EXPORT_DIR / filename
    assert path.is_file()
    exported = _load(filename)
    assert exported == builder()
    assert path.read_text(encoding="utf-8") == n8n_workflows.dumps(builder())
    assert n8n_workflows.validate_workflow(exported) == []


@pytest.mark.parametrize("key", ["a", "c"])
def test_only_allowed_node_types_and_no_code_execution(key: str) -> None:
    filename, _ = n8n_workflows.WORKFLOWS[key]
    workflow = _load(filename)
    assert {node["type"] for node in workflow["nodes"]} <= ALLOWED_TYPES
    for node in workflow["nodes"]:
        assert node["type"] not in {
            "n8n-nodes-base.code",
            "n8n-nodes-base.executeCommand",
            "n8n-nodes-base.ssh",
        }


@pytest.mark.parametrize("key", ["a", "c"])
def test_payload_persistence_is_disabled(key: str) -> None:
    filename, _ = n8n_workflows.WORKFLOWS[key]
    settings = _load(filename)["settings"]
    assert settings["saveDataSuccessExecution"] == "none"
    assert settings["saveDataErrorExecution"] == "none"
    assert settings["saveManualExecutions"] is False
    assert settings["saveExecutionProgress"] is False
    assert settings["executionTimeout"] <= 300
    assert settings["redactionPolicy"] == "all"


@pytest.mark.parametrize("key", ["a", "c"])
def test_exports_contain_no_literal_secrets(key: str) -> None:
    filename, _ = n8n_workflows.WORKFLOWS[key]
    text = (EXPORT_DIR / filename).read_text(encoding="utf-8")
    for forbidden in ("sk-", "eyJhbGciOi", "N8N_API_KEY", "PVC_FO_API_TOKEN", "Bearer "):
        if forbidden == "Bearer ":
            # only allowed when followed by an $env expression, never a literal token
            assert "Bearer {{ $env.PVC_FO_SERVICE_TOKEN }}" in text
            continue
        assert forbidden not in text


@pytest.mark.parametrize("key", ["a", "c"])
def test_http_nodes_use_env_api_url_and_service_token_with_bounded_retries(key: str) -> None:
    filename, _ = n8n_workflows.WORKFLOWS[key]
    workflow = _load(filename)
    http_nodes = _nodes_by_type(workflow, "n8n-nodes-base.httpRequest")
    assert http_nodes
    for node in http_nodes:
        params = node["parameters"]
        assert params["url"].startswith("={{ $env.PVC_FO_API_URL }}")
        assert node.get("retryOnFail") is True
        assert 1 <= node.get("maxTries", 0) <= 3
        assert node.get("onError") == "continueRegularOutput"
        options = params["options"]["response"]["response"]
        assert options["neverError"] is True
        assert options["fullResponse"] is True
        headers = {h["name"]: h["value"] for h in params["headerParameters"]["parameters"]}
        assert headers["Authorization"] == "=Bearer {{ $env.PVC_FO_SERVICE_TOKEN }}"


def test_workflow_a_import_polling_loop_is_bounded_and_clean() -> None:
    workflow = _load("pvcfo_workflow_a_ingestion.json")
    webhook = _nodes_by_type(workflow, "n8n-nodes-base.webhook")
    assert len(webhook) == 1
    assert webhook[0]["parameters"]["httpMethod"] == "POST"
    assert webhook[0]["parameters"]["path"] == "pvcfo/import"
    assert webhook[0]["parameters"]["responseMode"] == "responseNode"

    submits = [
        node
        for node in _nodes_by_type(workflow, "n8n-nodes-base.httpRequest")
        if node["parameters"]["method"] == "POST"
    ]
    polls = [
        node
        for node in _nodes_by_type(workflow, "n8n-nodes-base.httpRequest")
        if node["parameters"]["method"] == "GET"
    ]
    assert len(submits) == 1 and submits[0]["parameters"]["url"].endswith("/v1/automation/imports")
    assert len(polls) == 1 and "/v1/imports/" in polls[0]["parameters"]["url"]

    wait_nodes = _nodes_by_type(workflow, "n8n-nodes-base.wait")
    assert len(wait_nodes) == 1
    assert wait_nodes[0]["parameters"]["resume"] == "timeInterval"
    # The loop must return from the terminal-exhausted IF to Poll Wait.
    terminal_if = _node(workflow, "Terminal Or Exhausted?")
    loop_targets = [
        target["node"] for target in workflow["connections"][terminal_if["name"]]["main"][1]
    ]
    assert loop_targets == ["Poll Wait"]
    conditions = terminal_if["parameters"]["conditions"]["conditions"]
    statuses = {
        condition["rightValue"]
        for condition in conditions
        if condition["operator"]["operation"] == "equals"
    }
    assert statuses == set(n8n_workflows.TERMINAL_IMPORT_STATUSES)
    assert any(
        condition["operator"]["operation"] == "gte"
        and condition["rightValue"] == n8n_workflows.MAX_POLLS
        for condition in conditions
    )

    respond_nodes = _nodes_by_type(workflow, "n8n-nodes-base.respondToWebhook")
    assert len(respond_nodes) == 4
    # Every IF has two branches and all leaves are Respond nodes.
    if_nodes = _nodes_by_type(workflow, "n8n-nodes-base.if")
    for if_node in if_nodes:
        branches = workflow["connections"][if_node["name"]]["main"]
        assert len(branches) == 2 and all(branches)
    response_text = " ".join(
        node["parameters"]["responseBody"] for node in respond_nodes
    )
    for key in (
        "job_id",
        "status",
        "document_id",
        "review_reasons",
        "committed_transactions",
        "http_status",
    ):
        assert key in response_text


def test_workflow_c_modes_and_consent_gating() -> None:
    workflow = _load("pvcfo_workflow_c_advice.json")
    webhook = _nodes_by_type(workflow, "n8n-nodes-base.webhook")[0]
    assert webhook["parameters"]["path"] == "pvcfo/advice"
    assert webhook["parameters"]["httpMethod"] == "POST"
    assert webhook["parameters"]["responseMode"] == "responseNode"

    url_by_name = {
        node["name"]: node["parameters"]["url"]
        for node in _nodes_by_type(workflow, "n8n-nodes-base.httpRequest")
    }
    assert url_by_name["Preview Advice"].endswith("/v1/advice/preview")
    assert url_by_name["Create Advice Run"].endswith("/v1/advice/runs")

    # Input normalization defaults to local_only and rejects unknown modes.
    normalize = _node(workflow, "Normalize Input")["parameters"]["jsonOutput"]
    assert "$json.body?.mode ?? 'local_only'" in normalize
    for mode in ("local_only", "strict_hybrid", "controlled_hybrid"):
        assert mode in normalize

    # Hybrid without caller token must branch to a 403 Respond (not to preview).
    consent_if = _node(workflow, "Hybrid Consent Present?")
    branches = workflow["connections"][consent_if["name"]]["main"]
    assert branches[0][0]["node"] == "Preview Advice"
    assert branches[1][0]["node"] == "Respond Consent Required"
    deny = _node(workflow, "Respond Consent Required")
    assert deny["parameters"]["options"]["responseCode"] == 403
    assert "CONSENT_REQUIRED" in deny["parameters"]["responseBody"]

    preview_body = _node(workflow, "Preview Advice")["parameters"]["jsonBody"]
    assert "grant_consent: false" in preview_body

    run_body = _node(workflow, "Build Run Request")["parameters"]["jsonOutput"]
    assert "$json.body?.local_only_required" in run_body
    assert "consent_token" in run_body
    # The API requires preview_id (when sent) to match the claims inside the
    # caller-supplied consent token; this workflow's own preview has a different
    # id, so it must not override it.
    assert "preview_id" not in run_body

    respond_text = " ".join(
        node["parameters"]["responseBody"]
        for node in _nodes_by_type(workflow, "n8n-nodes-base.respondToWebhook")
    ) + " ".join(
        node["parameters"]["jsonOutput"]
        for node in _nodes_by_type(workflow, "n8n-nodes-base.set")
    )
    for key in ("run_id", "status", "degraded", "mode", "answer", "audit_url", "http_status"):
        assert key in respond_text


def test_live_n8n_workflows_active_when_requested() -> None:
    """Optional live check (set PVC_FO_N8N_LIVE_TEST=1 with a running n8n)."""
    if os.environ.get("PVC_FO_N8N_LIVE_TEST") != "1":
        pytest.skip("live n8n check disabled (set PVC_FO_N8N_LIVE_TEST=1 to enable)")
    api_key = os.environ.get("N8N_API_KEY") or ""
    if not api_key:
        pytest.skip("N8N_API_KEY is not set")
    base = os.environ.get("N8N_BASE_URL", "http://127.0.0.1:5678").rstrip("/")
    request = urllib.request.Request(
        base + "/api/v1/workflows?limit=100", headers={"X-N8N-API-KEY": api_key}
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))
    active = {
        item["name"]: item
        for item in payload.get("data", [])
        if item.get("name") in {n8n_workflows.WORKFLOW_A_NAME, n8n_workflows.WORKFLOW_C_NAME}
    }
    for name in (n8n_workflows.WORKFLOW_A_NAME, n8n_workflows.WORKFLOW_C_NAME):
        assert name in active, f"workflow {name} is not imported"
        assert active[name].get("active") is True
        assert active[name].get("activeVersionId")
