#!/usr/bin/env python3
"""Generate the sanitized n8n workflow exports for PrivateVault CFO.

Workflows are built programmatically so node ids, webhook ids, settings and
expressions stay deterministic and reviewable.  The generated JSON contains
only ``$env`` references (``PVC_FO_API_URL``, ``PVC_FO_SERVICE_TOKEN``); no
secrets are ever written to disk.

Usage::

    python scripts/n8n_workflows.py            # write workflows/n8n/*.json
    python scripts/n8n_workflows.py --check    # fail if exports are stale
    python scripts/n8n_workflows.py --print a  # print one workflow

Only Webhook, HTTP Request, If, Set, Wait and Respond to Webhook nodes are
used.  Execution payload persistence is disabled at workflow and n8n instance
level.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = REPO_ROOT / "workflows" / "n8n"

WORKFLOW_A_FILE = "pvcfo_workflow_a_ingestion.json"
WORKFLOW_C_FILE = "pvcfo_workflow_c_advice.json"

WORKFLOW_A_NAME = "PVC_Workflow_A_Ingestion"
WORKFLOW_C_NAME = "PVC_Workflow_C_Advice"

# Terminal import job statuses (docs/engineering-contracts.md §4 / docs/api-contract.md).
TERMINAL_IMPORT_STATUSES = (
    "COMMITTED",
    "REVIEW_REQUIRED",
    "REJECTED",
    "FAILED",
    "INDEX_PENDING",
    "INDEXED",
)
MAX_POLLS = 30
POLL_INTERVAL_SECONDS = 2

# No execution payloads are persisted.  redactionPolicy=all is defense in depth
# for manual/error executions if instance-level env settings are ever missed.
WORKFLOW_SETTINGS = {
    "saveDataSuccessExecution": "none",
    "saveDataErrorExecution": "none",
    "saveManualExecutions": False,
    "saveExecutionProgress": False,
    "executionTimeout": 300,
    "timezone": "Europe/Berlin",
    "executionOrder": "v1",
    "redactionPolicy": "all",
}

HTTP_OPTIONS = {
    "response": {
        "response": {
            "fullResponse": True,
            "neverError": True,
            "responseFormat": "json",
        }
    }
}

AUTH_HEADER = {"name": "Authorization", "value": "=Bearer {{ $env.PVC_FO_SERVICE_TOKEN }}"}
ACCEPT_HEADER = {"name": "Accept", "value": "application/json"}

ALLOWED_NODE_TYPES = frozenset(
    {
        "n8n-nodes-base.webhook",
        "n8n-nodes-base.httpRequest",
        "n8n-nodes-base.if",
        "n8n-nodes-base.set",
        "n8n-nodes-base.wait",
        "n8n-nodes-base.respondToWebhook",
    }
)


def _id(workflow: str, node: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://pvcfo.local/n8n/{workflow}/{node}"))


def _webhook_id(workflow: str, node: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://pvcfo.local/n8n/webhook/{workflow}/{node}"))


def _set(workflow: str, name: str, position: list[int], value: str, notes: str | None = None) -> dict:
    node = {
        "parameters": {"mode": "raw", "jsonOutput": value, "options": {}},
        "id": _id(workflow, name),
        "name": name,
        "type": "n8n-nodes-base.set",
        "typeVersion": 3.5,
        "position": position,
    }
    if notes:
        node["notes"] = notes
    return node


def _if(workflow: str, name: str, position: list[int], conditions: list[dict], *, combinator: str = "and") -> dict:
    return {
        "parameters": {
            "conditions": {
                "options": {
                    "caseSensitive": True,
                    "leftValue": "",
                    "typeValidation": "strict",
                    "version": 2,
                },
                "conditions": conditions,
                "combinator": combinator,
            },
            "options": {},
        },
        "id": _id(workflow, name),
        "name": name,
        "type": "n8n-nodes-base.if",
        "typeVersion": 2.4,
        "position": position,
    }


def _string_condition(left: str, operation: str, right: str = "", *, single_value: bool = False) -> dict:
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://pvcfo.local/n8n/cond/{left}/{operation}/{right}")),
        "leftValue": left,
        "rightValue": right,
        "operator": {
            "type": "string",
            "operation": operation,
            **({"singleValue": True} if single_value else {}),
        },
    }


def _number_condition(left: str, operation: str, right: int) -> dict:
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://pvcfo.local/n8n/cond/{left}/{operation}/{right}")),
        "leftValue": left,
        "rightValue": right,
        "operator": {"type": "number", "operation": operation},
    }


def _http(
    workflow: str,
    name: str,
    position: list[int],
    *,
    method: str,
    url: str,
    headers: list[dict] | None = None,
    json_body: str | None = None,
    notes: str | None = None,
) -> dict:
    parameters: dict = {
        "method": method,
        "url": url,
        "options": HTTP_OPTIONS,
    }
    if headers:
        parameters.update(
            {
                "sendHeaders": True,
                "specifyHeaders": "keypair",
                "headerParameters": {"parameters": headers},
            }
        )
    if json_body is not None:
        parameters.update(
            {
                "sendBody": True,
                "contentType": "json",
                "specifyBody": "json",
                "jsonBody": json_body,
            }
        )
    node = {
        "parameters": parameters,
        "id": _id(workflow, name),
        "name": name,
        "type": "n8n-nodes-base.httpRequest",
        "typeVersion": 4.5,
        "position": position,
        "retryOnFail": True,
        "maxTries": 3,
        "waitBetweenTries": 1000,
        "onError": "continueRegularOutput",
    }
    if notes:
        node["notes"] = notes
    return node


def _wait(workflow: str, name: str, position: list[int], seconds: int) -> dict:
    return {
        "parameters": {
            "resume": "timeInterval",
            "amount": seconds,
            "unit": "seconds",
            "options": {},
        },
        "id": _id(workflow, name),
        "name": name,
        "type": "n8n-nodes-base.wait",
        "typeVersion": 1.3,
        "position": position,
        "webhookId": _webhook_id(workflow, name),
    }


def _webhook(workflow: str, name: str, position: list[int], *, path: str) -> dict:
    return {
        "parameters": {
            "httpMethod": "POST",
            "path": path,
            "authentication": "none",
            "responseMode": "responseNode",
            "options": {},
        },
        "id": _id(workflow, name),
        "name": name,
        "type": "n8n-nodes-base.webhook",
        "typeVersion": 2.3,
        "position": position,
        "webhookId": _webhook_id(workflow, name),
    }


def _respond(
    workflow: str, name: str, position: list[int], response_body: str, response_code: str | int
) -> dict:
    options: dict = {}
    if isinstance(response_code, int):
        options["responseCode"] = response_code
    else:
        options["responseCode"] = response_code
    return {
        "parameters": {
            "respondWith": "json",
            "responseBody": response_body,
            "options": options,
        },
        "id": _id(workflow, name),
        "name": name,
        "type": "n8n-nodes-base.respondToWebhook",
        "typeVersion": 1.5,
        "position": position,
    }


def _http_ok_condition() -> list[dict]:
    return [
        _number_condition("={{ Number($json.statusCode || 0) }}", "gte", 200),
        _number_condition("={{ Number($json.statusCode || 0) }}", "lt", 300),
    ]


def _api_http_status_expression() -> str:
    return (
        "(Number($json.statusCode) >= 400 && Number($json.statusCode) <= 599) "
        "? Number($json.statusCode) : 502"
    )


def _api_error_message_expression() -> str:
    return (
        "($json.body?.error?.code ? ($json.body.error.code + ': ' + "
        "($json.body.error.message || 'API error')) : "
        "($json.error?.message || $json.body?.message || 'API request failed'))"
    )


def _connection(*targets: str | None) -> dict:
    """Build a 'main' connection entry; each argument is a node name per output."""
    main: list[list[dict]] = []
    for target in targets:
        if target is None:
            main.append([])
        else:
            main.append([{"node": target, "type": "main", "index": 0}])
    return {"main": main}


def build_workflow_a() -> dict:
    """Workflow A: import ingestion with bounded async polling."""
    wf = "a"
    nodes = [
        _webhook(wf, "Import Webhook", [0, 0], path="pvcfo/import"),
        _set(
            wf,
            "Normalize Input",
            [220, 0],
            "={{ { filename: $json.body?.filename ?? null, content_base64: $json.body?.content_base64 ?? null, "
            "kind: $json.body?.kind ?? null, account_id: $json.body?.account_id ?? null, "
            "mapping: $json.body?.mapping ?? null, auto_commit: $json.body?.auto_commit ?? null } }}",
            notes="Only the documented import fields are kept; headers and webhook metadata are dropped.",
        ),
        _if(
            wf,
            "Input Valid?",
            [440, 0],
            [
                _string_condition(
                    "={{ typeof $json.filename === 'string' ? $json.filename : '' }}",
                    "notEmpty",
                    single_value=True,
                ),
                _string_condition(
                    "={{ typeof $json.content_base64 === 'string' ? $json.content_base64 : '' }}",
                    "notEmpty",
                    single_value=True,
                ),
            ],
        ),
        _http(
            wf,
            "Submit Import",
            [660, -80],
            method="POST",
            url="={{ $env.PVC_FO_API_URL }}/v1/automation/imports",
            headers=[AUTH_HEADER, ACCEPT_HEADER],
            json_body="={{ { filename: $json.filename, content_base64: $json.content_base64, "
            "kind: $json.kind ?? undefined, account_id: $json.account_id ?? undefined, "
            "mapping: $json.mapping ?? undefined, auto_commit: $json.auto_commit ?? undefined } }}",
            notes="Starts the import job. Bounded built-in retries (3) for transport failures only.",
        ),
        _if(wf, "Submit OK?", [880, -80], _http_ok_condition()),
        _set(
            wf,
            "Init Poll State",
            [1100, -80],
            "={{ { job_id: $json.body.job_id, document_id: $json.body.document_id ?? null, "
            "status: $json.body.status ?? 'RECEIVED', review_reasons: [], committed_transactions: [], "
            "poll_count: 0, last_api_status: Number($json.statusCode) || 202 } }}",
        ),
        _wait(wf, "Poll Wait", [1320, -80], POLL_INTERVAL_SECONDS),
        _http(
            wf,
            "Poll Import",
            [1540, -80],
            method="GET",
            url="={{ $env.PVC_FO_API_URL }}/v1/imports/{{ encodeURIComponent($('Init Poll State').item.json.job_id) }}",
            headers=[AUTH_HEADER, ACCEPT_HEADER],
            notes="Polls the import job. Bounded retries (3) plus the polling loop limit.",
        ),
        _if(wf, "Poll OK?", [1760, -80], _http_ok_condition()),
        _set(
            wf,
            "Update Poll State",
            [1980, -80],
            "={{ { job_id: $('Init Poll State').item.json.job_id, "
            "document_id: $json.body?.document_id ?? $('Init Poll State').item.json.document_id ?? null, "
            "status: $json.body?.status ?? 'UNKNOWN', review_reasons: $json.body?.review_reasons ?? [], "
            "committed_transactions: $json.body?.transactions_committed ?? $json.body?.result?.committed_transactions ?? [], "
            "poll_count: $runIndex + 1, last_api_status: Number($json.statusCode) || 200 } }}",
        ),
        _if(
            wf,
            "Terminal Or Exhausted?",
            [2200, -80],
            [
                *[
                    _string_condition("={{ $json.status }}", "equals", status)
                    for status in TERMINAL_IMPORT_STATUSES
                ],
                _number_condition("={{ Number($json.poll_count || 0) }}", "gte", MAX_POLLS),
            ],
            combinator="or",
        ),
        _set(
            wf,
            "Finalize Response",
            [2420, -80],
            "={{ { job_id: $json.job_id, status: $json.status, document_id: $json.document_id, "
            "review_reasons: $json.review_reasons, committed_transactions: $json.committed_transactions, "
            "http_status: ("
            + " || ".join(f"$json.status === '{status}'" for status in TERMINAL_IMPORT_STATUSES)
            + ") ? 200 : 504 } }}",
            notes=f"Bounded polling: at most {MAX_POLLS} polls x {POLL_INTERVAL_SECONDS}s. "
            "Non-terminal exhaustion returns the last status with HTTP 504.",
        ),
        _respond(wf, "Respond Result", [2640, -80], "={{ $json }}", "={{ $json.http_status }}"),
        _respond(
            wf,
            "Respond Invalid",
            [880, 160],
            "={{ { job_id: null, status: 'INVALID_REQUEST', document_id: null, review_reasons: [], "
            "committed_transactions: [], http_status: 400, error: 'filename and content_base64 are required' } }}",
            400,
        ),
        _respond(
            wf,
            "Respond Submit Error",
            [1100, 160],
            "={{ { job_id: null, status: 'ERROR', document_id: null, review_reasons: [], "
            "committed_transactions: [], http_status: ("
            + _api_http_status_expression()
            + "), error: "
            + _api_error_message_expression()
            + " } }}",
            "={{ " + _api_http_status_expression() + " }}",
        ),
        _respond(
            wf,
            "Respond Poll Error",
            [1980, 160],
            "={{ { job_id: $('Init Poll State').item.json.job_id, status: 'ERROR', "
            "document_id: $('Init Poll State').item.json.document_id, review_reasons: [], "
            "committed_transactions: [], http_status: ("
            + _api_http_status_expression()
            + "), error: "
            + _api_error_message_expression()
            + " } }}",
            "={{ " + _api_http_status_expression() + " }}",
        ),
    ]
    connections = {
        "Import Webhook": _connection("Normalize Input"),
        "Normalize Input": _connection("Input Valid?"),
        "Input Valid?": _connection("Submit Import", "Respond Invalid"),
        "Submit Import": _connection("Submit OK?"),
        "Submit OK?": _connection("Init Poll State", "Respond Submit Error"),
        "Init Poll State": _connection("Poll Wait"),
        "Poll Wait": _connection("Poll Import"),
        "Poll Import": _connection("Poll OK?"),
        "Poll OK?": _connection("Update Poll State", "Respond Poll Error"),
        "Update Poll State": _connection("Terminal Or Exhausted?"),
        "Terminal Or Exhausted?": _connection("Finalize Response", "Poll Wait"),
        "Finalize Response": _connection("Respond Result"),
    }
    return {
        "name": WORKFLOW_A_NAME,
        "description": "PrivateVault CFO workflow A: POST /webhook/pvcfo/import -> local API import job -> bounded polling. "
        "Calls only $env.PVC_FO_API_URL with $env.PVC_FO_SERVICE_TOKEN; no payload persistence.",
        "nodes": nodes,
        "connections": connections,
        "settings": dict(WORKFLOW_SETTINGS),
    }


def build_workflow_c() -> dict:
    """Workflow C: typed local advisory (hybrid only with a caller consent token)."""
    wf = "c"
    run_error_body = (
        "={{ { run_id: $json.body?.id ?? null, status: $json.body?.status ?? 'ERROR', degraded: false, "
        "mode: $('Normalize Input').item.json.mode, answer: $json.body?.answer ?? $json.body?.local_answer ?? null, "
        "audit_url: $json.body?.audit_url ?? null, http_status: ("
        + _api_http_status_expression()
        + "), error: "
        + _api_error_message_expression()
        + " } }}"
    )
    preview_error_body = (
        "={{ { run_id: null, status: $json.body?.status ?? 'ERROR', degraded: false, "
        "mode: $('Normalize Input').item.json.mode, answer: $json.body?.local_answer ?? null, "
        "audit_url: null, http_status: ("
        + _api_http_status_expression()
        + "), error: "
        + _api_error_message_expression()
        + " } }}"
    )
    nodes = [
        _webhook(wf, "Advice Webhook", [0, 0], path="pvcfo/advice"),
        _set(
            wf,
            "Normalize Input",
            [220, 0],
            "={{ { intent: $json.body?.intent ?? null, question: $json.body?.question ?? null, "
            "params: ($json.body?.params && typeof $json.body.params === 'object' && !Array.isArray($json.body.params)) ? $json.body.params : {}, "
            "mode: $json.body?.mode ?? 'local_only', "
            "mode_valid: ($json.body?.mode === undefined || $json.body?.mode === null || "
            "$json.body.mode === 'local_only' || $json.body.mode === 'strict_hybrid' || $json.body.mode === 'controlled_hybrid'), "
            "consent_token: ($json.body?.consent_token && typeof $json.body.consent_token === 'string') ? $json.body.consent_token : null } }}",
            notes="Defaults to mode=local_only. Unknown modes are rejected; hybrid modes need a consent_token.",
        ),
        _if(
            wf,
            "Input Valid?",
            [440, 0],
            [
                _string_condition(
                    "={{ typeof $json.intent === 'string' ? $json.intent : '' }}", "notEmpty", single_value=True
                ),
                _string_condition("={{ String($json.mode_valid) }}", "equals", "true"),
            ],
        ),
        _if(
            wf,
            "Hybrid Consent Present?",
            [660, 0],
            [
                _string_condition(
                    "={{ ($json.mode === 'local_only' || !!$json.consent_token) ? 'yes' : 'no' }}",
                    "equals",
                    "yes",
                )
            ],
        ),
        _http(
            wf,
            "Preview Advice",
            [880, -80],
            method="POST",
            url="={{ $env.PVC_FO_API_URL }}/v1/advice/preview",
            headers=[AUTH_HEADER, ACCEPT_HEADER],
            json_body="={{ { intent: $json.intent, question: $json.question ?? undefined, "
            "params: $json.params, mode: $json.mode, grant_consent: false } }}",
            notes="Preview is always local/offline for local_only and never mints a new consent "
            "(grant_consent=false); hybrid runs rely solely on the caller-supplied preview token.",
        ),
        _if(wf, "Preview OK?", [1100, -80], _http_ok_condition()),
        _set(
            wf,
            "Build Run Request",
            [1320, -80],
            "={{ { intent: $('Normalize Input').item.json.intent, "
            "question: $('Normalize Input').item.json.question ?? undefined, "
            "params: $('Normalize Input').item.json.params, "
            "mode: ($('Normalize Input').item.json.mode !== 'local_only' && !$json.body?.local_only_required) "
            "? $('Normalize Input').item.json.mode : 'local_only', "
            "consent_token: ($('Normalize Input').item.json.mode !== 'local_only' && !$json.body?.local_only_required) "
            "? $('Normalize Input').item.json.consent_token : undefined } }}",
            notes="Hybrid runs require the caller-supplied consent_token; policy vetoes downgrade to local_only. "
            "The preview_id is intentionally omitted: the API requires it to match the preview_id inside the "
            "caller's consent token claims, which belongs to the caller's own preview (not this workflow's).",
        ),
        _http(
            wf,
            "Create Advice Run",
            [1540, -80],
            method="POST",
            url="={{ $env.PVC_FO_API_URL }}/v1/advice/runs",
            headers=[
                AUTH_HEADER,
                ACCEPT_HEADER,
                {"name": "Idempotency-Key", "value": "={{ $execution.id || 'pvcfo-advice' }}"},
            ],
            json_body="={{ $json }}",
            notes="Creates the run. Bounded built-in retries (3); idempotency key derived from the execution id.",
        ),
        _if(wf, "Run OK?", [1760, -80], _http_ok_condition()),
        _set(
            wf,
            "Summarize Run",
            [1980, -80],
            "={{ { run_id: $json.body?.id ?? null, status: $json.body?.status ?? 'UNKNOWN', "
            "degraded: $json.body?.degraded ?? false, mode: $json.body?.mode ?? $('Normalize Input').item.json.mode, "
            "answer: $json.body?.answer ?? null, audit_url: $json.body?.audit_url ?? null, "
            "http_status: Number($json.statusCode) || 200 } }}",
        ),
        _respond(wf, "Respond Run Result", [2200, -80], "={{ $json }}", "={{ $json.http_status }}"),
        _respond(
            wf,
            "Respond Invalid",
            [880, 160],
            "={{ { run_id: null, status: 'INVALID_REQUEST', degraded: false, "
            "mode: $('Normalize Input').item.json.mode, answer: null, audit_url: null, http_status: 400, "
            "error: 'intent must be a non-empty string and mode must be local_only, strict_hybrid or controlled_hybrid' } }}",
            400,
        ),
        _respond(
            wf,
            "Respond Consent Required",
            [880, 300],
            "={{ { run_id: null, status: 'CONSENT_REQUIRED', degraded: false, "
            "mode: $('Normalize Input').item.json.mode, answer: null, audit_url: null, http_status: 403, "
            "error: 'hybrid modes require a caller-supplied consent_token; use mode local_only for local answers' } }}",
            403,
        ),
        _respond(
            wf,
            "Respond Preview Error",
            [1320, 160],
            preview_error_body,
            "={{ " + _api_http_status_expression() + " }}",
        ),
        _respond(
            wf,
            "Respond Run Error",
            [1980, 160],
            run_error_body,
            "={{ " + _api_http_status_expression() + " }}",
        ),
    ]
    connections = {
        "Advice Webhook": _connection("Normalize Input"),
        "Normalize Input": _connection("Input Valid?"),
        "Input Valid?": _connection("Hybrid Consent Present?", "Respond Invalid"),
        "Hybrid Consent Present?": _connection("Preview Advice", "Respond Consent Required"),
        "Preview Advice": _connection("Preview OK?"),
        "Preview OK?": _connection("Build Run Request", "Respond Preview Error"),
        "Build Run Request": _connection("Create Advice Run"),
        "Create Advice Run": _connection("Run OK?"),
        "Run OK?": _connection("Summarize Run", "Respond Run Error"),
        "Summarize Run": _connection("Respond Run Result"),
    }
    return {
        "name": WORKFLOW_C_NAME,
        "description": "PrivateVault CFO workflow C: POST /webhook/pvcfo/advice -> preview -> run. "
        "Local-only by default; hybrid only with a caller-supplied consent_token. Calls only $env.PVC_FO_API_URL.",
        "nodes": nodes,
        "connections": connections,
        "settings": dict(WORKFLOW_SETTINGS),
    }


WORKFLOWS = {
    "a": (WORKFLOW_A_FILE, build_workflow_a),
    "c": (WORKFLOW_C_FILE, build_workflow_c),
}


def validate_workflow(workflow: dict) -> list[str]:
    """Return a list of structural problems (empty means valid)."""
    problems: list[str] = []
    names = {node["name"] for node in workflow.get("nodes", [])}
    for node in workflow.get("nodes", []):
        if node.get("type") not in ALLOWED_NODE_TYPES:
            problems.append(f"node {node.get('name')} has disallowed type {node.get('type')}")
    for section, outputs in workflow.get("connections", {}).items():
        if section not in names:
            problems.append(f"connection source not found: {section}")
        for branch in outputs.get("main", []):
            for target in branch:
                if target.get("node") not in names:
                    problems.append(f"connection target not found: {target.get('node')}")
    settings = workflow.get("settings", {})
    for key in ("saveDataSuccessExecution", "saveDataErrorExecution"):
        if settings.get(key) != "none":
            problems.append(f"settings.{key} must be none")
    for key in ("saveManualExecutions", "saveExecutionProgress"):
        if settings.get(key) is not False:
            problems.append(f"settings.{key} must be false")
    blob = json.dumps(workflow)
    for bad in ("sk-", "eyJhbGciOi", "N8N_API_KEY", "PVC_FO_API_TOKEN"):
        if bad in blob:
            problems.append(f"workflow export contains forbidden literal/name: {bad}")
    return problems


def dumps(workflow: dict) -> str:
    return json.dumps(workflow, indent=2, ensure_ascii=False) + "\n"


def write_exports(output_dir: Path = OUTPUT_DIR) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for key in ("a", "c"):
        filename, builder = WORKFLOWS[key]
        workflow = builder()
        problems = validate_workflow(workflow)
        if problems:
            raise SystemExit(f"{filename}: {'; '.join(problems)}")
        path = output_dir / filename
        path.write_text(dumps(workflow), encoding="utf-8")
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if exports differ from generated output")
    parser.add_argument("--print", choices=sorted(WORKFLOWS), help="print a workflow to stdout")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args(argv)

    if args.print:
        filename, builder = WORKFLOWS[args.print]
        print(dumps(builder()), end="")
        return 0
    if args.check:
        stale = []
        for key in ("a", "c"):
            filename, builder = WORKFLOWS[key]
            path = args.output_dir / filename
            expected = dumps(builder())
            if not path.exists() or path.read_text(encoding="utf-8") != expected:
                stale.append(filename)
        if stale:
            print(f"n8n workflow exports are stale: {', '.join(stale)}", file=sys.stderr)
            return 1
        print("n8n workflow exports are up to date")
        return 0
    for path in write_exports(args.output_dir):
        print(f"wrote {path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
