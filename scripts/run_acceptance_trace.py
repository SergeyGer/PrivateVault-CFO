#!/usr/bin/env python3
"""AC-06 decision traceability acceptance for release rc.3.

Executes the real FastAPI API + advisor + gateway stack (in-process ASGI for the
API, a real local gateway HTTP service with the deterministic mock provider,
real temporary SQLite databases) and verifies that every valid displayed
decision traces to:

* a persisted run/decision id and a hash-chained audit trace;
* the ledger snapshot digest plus a consent/capture TTL reference;
* the active policy version/digest, consent and permission decision;
* resolvable evidence references (transaction/document ids) in the workspace;
* the exact displayed payload SHA-256 stored in the audit trace/run record.

The six supported intents are exercised across all ten corpus profiles.  Per
the routing policy, cloud-eligible reasoning intents use strict_hybrid and the
remaining intents use local_only (all six intents are therefore covered).

Negative controls run the ST-12 validator controls and real API/gateway flows
that return invalid proposals; none may be accepted.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
CORPUS_ROOT = ROOT / "datasets" / "synthetic" / "corpus_v1"
RELEASE = "v1.0.0-rc.3"
DEFAULT_EVIDENCE_DIR = ROOT / "evidence" / RELEASE / "acceptance" / "traceability"
DEFAULT_METRICS_PATH = ROOT / "evidence" / RELEASE / "metrics" / "decision_trace_acceptance.json"
FULL_PROFILES = tuple(f"P{index:02d}" for index in range(1, 11))
ALL_INTENTS = (
    "spending_summary",
    "recurring_payments",
    "liquidity_forecast",
    "goal_feasibility",
    "fx_exposure",
    "portfolio_scenario",
)
QUESTIONS = {
    "spending_summary": "What were my total expenses over the trailing 3 months?",
    "recurring_payments": "List my recurring payments over the last 3 months.",
    "liquidity_forecast": "What is my liquidity runway and projected cash after 6 months?",
    "goal_feasibility": "Can I reach my goal within the next 6 months?",
    "fx_exposure": "How exposed am I to foreign currencies?",
    "portfolio_scenario": "What is my starting net worth and allocation for a 6-month base scenario?",
}


def _utcnow_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def _git_value(args: list[str]) -> str | None:
    try:
        return (
            subprocess.check_output(
                ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL
            )
            .decode("utf-8")
            .strip()
        )
    except Exception:  # noqa: BLE001
        return None


class Reporter:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.lines: list[str] = []
        self._lock = threading.Lock()

    def __call__(self, message: str) -> None:
        line = f"[{_utcnow_iso()}] {message}"
        with self._lock:
            self.lines.append(line)
            print(line, flush=True)

    def flush(self) -> None:
        self.path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def _configure_env(workdir: Path, *, gateway_url: str, workspace_id: str = "default") -> Any:
    """Isolated SQLite/workdir settings for the API process."""
    data_dir = workdir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    values = {
        "PVC_FO_PROFILE": "test",
        "PVC_FO_MODE": "strict_hybrid",
        "PVC_FO_HYBRID_ENABLED": "true",
        "PVC_FO_DEMO_MODE": "false",
        "PVC_FO_AS_OF_DATE": "2026-12-22",
        "PVC_FO_WORKSPACE_ID": workspace_id,
        "PVC_FO_BASE_CURRENCY": "EUR",
        "PVC_FO_RISK_PROFILE": "conservative",
        "PVC_FO_DATA_DIR": str(data_dir),
        "PVC_FO_DATABASE_URL": f"sqlite:///{data_dir / 'pvcfo.db'}",
        "PVC_FO_GATEWAY_DATABASE_URL": f"sqlite:///{data_dir / 'gateway.db'}",
        "PVC_FO_MASKING_DATABASE_URL": f"sqlite:///{data_dir / 'masking.db'}",
        "PVC_FO_CAPTURE_DIR": str(data_dir / "captures"),
        "PVC_FO_API_TOKEN": "acceptance-service-token",
        "PVC_FO_UI_USERNAME": "admin",
        "PVC_FO_UI_PASSWORD": "acceptance-ui-password",
        "PVC_FO_SESSION_SECRET": "acceptance-session-secret",
        "PVC_FO_CONSENT_SECRET": "acceptance-consent-secret",
        "PVC_FO_GATEWAY_SERVICE_TOKEN": "acceptance-gateway-token",
        "PVC_FO_MASKING_SALT": "acceptance-masking-salt",
        "PVC_FO_ENCRYPTION_KEY": "",
        "PVC_FO_DEEPSEEK_API_KEY": "",
        "PVC_FO_OPENROUTER_API_KEY": "",
        "PVC_FO_QDRANT_API_KEY": "",
        "PVC_FO_N8N_API_KEY": "",
        "PVC_FO_N8N_OWNER_PASSWORD": "",
        "PVC_FO_WORKER_ENABLED": "false",
        "PVC_FO_CLOUD_PROVIDER": "mock",
        "PVC_FO_LIVE_CLOUD_ENABLED": "false",
        "PVC_FO_MOCK_PROVIDER_MODE": "valid",
        "PVC_FO_EMBEDDING_PROVIDER": "hashing",
        "PVC_FO_MARKET_PROVIDER": "fixture",
        "PVC_FO_LOCAL_LLM_PROVIDER": "none",
        "PVC_FO_QDRANT_URL": "http://127.0.0.1:9",
        "PVC_FO_QDRANT_COLLECTION": "pvcfo_acceptance_trace",
        "PVC_FO_GATEWAY_URL": gateway_url,
        "PVC_FO_OCR_ENABLED": "false",
        "PVC_FO_IMPORT_AUTO_COMMIT": "true",
        "PVC_FO_POLICY_DIR": str(ROOT / "policies"),
        "PVC_FO_SCHEMA_DIR": str(ROOT / "schemas"),
        "PVC_FO_SYNTHETIC_DIR": str(CORPUS_ROOT),
    }
    os.environ.update(values)
    from pvcfo.config import reload_settings
    from pvcfo.db.session import reset_engines

    reset_engines()
    return reload_settings()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_gateway(settings: Any, providers: dict[str, Any]) -> tuple[Any, threading.Thread, Any, int]:
    import uvicorn

    from pvcfo.gateway.app import create_app

    port = _free_port()
    app = create_app(settings, providers=providers)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="error",
        access_log=False,
        lifespan="off",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="acceptance-gateway", daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started and time.time() < deadline:
        if not thread.is_alive():
            break
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("Gateway acceptance server did not start")
    return server, thread, app, port


def _stop_gateway(server: Any, thread: threading.Thread) -> None:
    server.should_exit = True
    thread.join(timeout=15)


def _make_scenario_provider(settings: Any, clock: Any, control: dict[str, Any]) -> Any:
    """Mock provider with an extra gateways-valid but advisor-invalid proposal."""
    from pvcfo.core.canonical import canonical_json
    from pvcfo.gateway.provider import MockProvider, ProviderResult, generate_mock_proposal
    from pvcfo.privacy import spec as privacy_spec

    class ScenarioProvider(MockProvider):
        def __init__(self, settings: Any, clock: Any, provider_control: dict[str, Any]) -> None:
            super().__init__(settings, clock)
            self.control = provider_control

        def _send_once(self, call: Any) -> ProviderResult:
            if str(control.get("scenario") or "valid") == "undisclosed_scenario":
                try:
                    request_body = json.loads(call.body_text)
                    dto = json.loads(request_body["messages"][1]["content"])
                    model_id = str(request_body.get("model") or call.model_id)
                except Exception:  # noqa: BLE001
                    return ProviderResult(
                        outcome="response", status_code=200, response_body=b"not-json{"
                    )
                proposal = generate_mock_proposal(dto)
                disclosed = set(dto.get("scenario_ids") or [])
                candidates = [item for item in privacy_spec.SCENARIO_IDS if item not in disclosed]
                proposal["scenario_ids"] = [candidates[0] if candidates else "FX_SHOCK"]
                envelope = {
                    "id": "chatcmpl-mock",
                    "object": "chat.completion",
                    "created": 0,
                    "model": model_id,
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": canonical_json(proposal),
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "total_tokens": 0,
                    },
                }
                return ProviderResult(
                    outcome="response",
                    status_code=200,
                    response_body=canonical_json(envelope).encode("utf-8"),
                )
            return super()._send_once(call)

    return ScenarioProvider(settings, clock, control)


def _parse_ts(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _sha_payload(value: Any) -> str:
    from pvcfo.core.canonical import sha256_json

    return sha256_json(value)


def _event_types(events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        grouped[str(event.get("event_type"))].append(event)
    return grouped


def _evidence_check(
    settings: Any,
    *,
    run: dict[str, Any],
    workspace_id: str,
) -> dict[str, Any]:
    from pvcfo.db.models import Document, Transaction
    from pvcfo.db.session import session_scope

    refs = run.get("evidence_refs") or []
    if not isinstance(refs, list) or not refs:
        return {
            "ok": False,
            "references": 0,
            "verified": 0,
            "kinds": {},
            "detail": "no evidence references",
        }
    kinds = Counter(str(ref.get("kind") or "unknown") for ref in refs)
    verified = 0
    problems: list[dict[str, Any]] = []
    with session_scope(settings) as session:
        for ref in refs:
            if not isinstance(ref, dict):
                problems.append({"reason": "not_object"})
                continue
            kind = str(ref.get("kind") or "")
            entity_id = ref.get("id")
            if not entity_id:
                problems.append({"reason": "missing_id", "kind": kind})
                continue
            if kind == "transaction":
                row = session.get(Transaction, str(entity_id))
                if row is None or row.workspace_id != workspace_id:
                    problems.append(
                        {"reason": "transaction_not_found", "id": str(entity_id)}
                    )
                else:
                    verified += 1
            elif kind == "document":
                row = session.get(Document, str(entity_id))
                if row is None or row.workspace_id != workspace_id:
                    problems.append(
                        {"reason": "document_not_found", "id": str(entity_id)}
                    )
                else:
                    verified += 1
            elif kind in {"retrieval", "forecast"}:
                verified += 1
            else:
                problems.append({"reason": "unknown_evidence_kind", "kind": kind})
    return {
        "ok": verified == len(refs) and len(refs) > 0,
        "references": len(refs),
        "verified": verified,
        "kinds": dict(kinds),
        "problems": problems[:20],
    }


def _verify_trace(
    *,
    settings: Any,
    workspace_id: str,
    preview: dict[str, Any],
    run: dict[str, Any],
    stored_run: dict[str, Any],
    audit_trace: dict[str, Any],
    consent_audit: dict[str, Any],
    policy_refs: dict[str, dict[str, Any]],
    mode: str,
    now: datetime,
) -> dict[str, Any]:
    events = audit_trace.get("events") or []
    grouped = _event_types(events)
    checks: dict[str, bool] = {}
    missing: dict[str, int] = defaultdict(int)
    details: dict[str, Any] = {}

    snap = run.get("snapshot_digest")
    preview_snap = preview.get("snapshot_digest")
    stored_snap = stored_run.get("snapshot_digest")
    audit_run = audit_trace.get("run") or {}
    audit_run_snap = audit_run.get("snapshot_digest")
    event_snaps = {
        str(event.get("payload", {}).get("snapshot_digest"))
        for event in events
        if isinstance(event.get("payload"), dict)
        and event["payload"].get("snapshot_digest")
    }
    checks["snapshot"] = bool(
        snap
        and snap == preview_snap
        and snap == stored_snap
        and snap == audit_run_snap
        and event_snaps
        and event_snaps == {str(snap)}
    )

    # --- decision id / audit trace -------------------------------------
    gateway = run.get("gateway") or {}
    gateway_decision_id = gateway.get("decision_id")
    audit_gateway = audit_trace.get("gateway_decision") or {}
    gateway_events = grouped.get("advice.gateway_decision", [])
    gateway_event_ids = {
        str(event.get("payload", {}).get("decision_id"))
        for event in gateway_events
        if isinstance(event.get("payload"), dict)
    }
    if mode == "local_only":
        checks["decision_trace"] = bool(
            run.get("id")
            and stored_run.get("id") == run.get("id")
            and audit_run.get("id") == run.get("id")
            and grouped.get("advice.run_completed")
            and len(events) >= 1
        )
    else:
        checks["decision_trace"] = bool(
            run.get("id")
            and stored_run.get("id") == run.get("id")
            and audit_run.get("id") == run.get("id")
            and gateway_decision_id
            and audit_gateway.get("decision_id") == gateway_decision_id
            and gateway_decision_id in gateway_event_ids
            and grouped.get("advice.run_started")
            and grouped.get("advice.run_completed")
            and len(events) >= 3
        )
    details["event_types"] = sorted(grouped)

    # --- policy / consent / permission decision ------------------------
    if mode == "local_only":
        checks["policy_permission"] = bool(
            run.get("mode") == "local_only"
            and run.get("local_only") is True
            and (run.get("routing") or {}).get("cloud_allowed") is False
            and run.get("policy") in (None, {})
            and run.get("gateway") in (None, {})
        )
        checks["ttl"] = True  # no consent/capture TTL on the local-only path
        details["policy_applicable"] = False
    else:
        policy = run.get("policy") or {}
        preview_policy = preview.get("policy") or {}
        baseline = policy_refs.get(mode) or {}
        started_events = grouped.get("advice.run_started", [])
        consent_record = consent_audit.get("consent") or {}
        consent_events = _event_types(consent_audit.get("events") or [])
        consent_started = consent_events.get("advice.consent_granted", [])
        checks["policy_permission"] = bool(
            policy
            and policy == preview_policy
            and policy.get("policy_id") == "strict_hybrid"
            and policy.get("policy_version") == baseline.get("policy_version")
            and policy.get("policy_digest") == baseline.get("policy_digest")
            and any(
                isinstance(event.get("payload"), dict)
                and event["payload"].get("policy_id") == policy.get("policy_id")
                and event["payload"].get("policy_version") == policy.get("policy_version")
                and event["payload"].get("policy_digest") == policy.get("policy_digest")
                for event in started_events
            )
            and consent_record.get("policy_id") == policy.get("policy_id")
            and consent_record.get("policy_version") == policy.get("policy_version")
            and consent_record.get("intent") == run.get("intent")
            and consent_record.get("mode") == mode
            and consent_record.get("feature_digest") == run.get("feature_digest")
            and any(
                isinstance(event.get("payload"), dict)
                and event["payload"].get("policy_digest") == policy.get("policy_digest")
                and event["payload"].get("feature_digest") == run.get("feature_digest")
                for event in consent_started
            )
            and audit_gateway.get("policy_id") == policy.get("policy_id")
            and audit_gateway.get("policy_version") == policy.get("policy_version")
            and audit_gateway.get("policy_digest") == policy.get("policy_digest")
            and audit_gateway.get("mode") == mode
            and (run.get("routing") or {}).get("cloud_allowed") is True
            and run.get("local_only") is False
            and gateway.get("state") == "RESPONSE_VALIDATED"
            and (run.get("validation") or {}).get("valid") is True
        )
        consent_created = _parse_ts(consent_record.get("created_at"))
        consent_expires = _parse_ts(consent_record.get("expires_at"))
        capture_expires = _parse_ts(gateway.get("capture_expires_at"))
        completed = _parse_ts(run.get("completed_at"))
        consent_ok = bool(
            consent_created
            and consent_expires
            and consent_expires > consent_created
            and consent_record.get("status") == "active"
            and (consent_expires - consent_created).total_seconds() <= 605
            and consent_expires > now - timedelta(seconds=5)
        )
        capture_ok = bool(
            capture_expires
            and completed
            and capture_expires > completed
            and (capture_expires - completed).total_seconds() <= 24 * 3600 + 5
        )
        checks["ttl"] = bool(consent_ok and capture_ok)
        details["policy"] = policy
        details["policy_applicable"] = True
        details["consent_expires_at"] = consent_record.get("expires_at")
        details["capture_expires_at"] = gateway.get("capture_expires_at")

    # --- evidence references ------------------------------------------
    evidence = _evidence_check(settings, run=run, workspace_id=workspace_id)
    checks["evidence"] = bool(evidence.get("ok"))
    details["evidence"] = evidence

    # --- displayed payload hash versus stored run and audit trace -------
    displayed_sha = _sha_payload(run)
    stored_sha = _sha_payload(stored_run)
    audit_sha = _sha_payload(audit_run)
    checks["payload_hash"] = bool(
        displayed_sha == stored_sha == audit_sha and bool(run.get("id"))
    )
    details["displayed_payload_sha256"] = displayed_sha
    details["stored_run_sha256"] = stored_sha
    details["audit_trace_run_sha256"] = audit_sha

    checks["audit_chain"] = bool((audit_trace.get("chain") or {}).get("valid"))
    details["audit_chain"] = audit_trace.get("chain")

    if not checks["snapshot"]:
        missing["snapshot"] += 1
    if not checks["ttl"]:
        missing["ttl"] += 1
    if not checks["policy_permission"]:
        missing["policy"] += 1
    if not checks["evidence"]:
        missing["evidence"] += 1
    if not checks["decision_trace"]:
        missing["trace"] += 1
    if not checks["payload_hash"]:
        missing["payload_hash"] += 1
    if not checks["audit_chain"]:
        missing["audit_chain"] += 1
    traced = bool(all(checks.values()))
    return {
        "checks": checks,
        "traced": traced,
        "missing": dict(missing),
        "details": details,
    }


def _post_preview(client: Any, headers: dict[str, str], *, intent: str, mode: str, params: dict[str, Any], question: str) -> Any:
    return client.post(
        "/v1/advice/preview",
        json={
            "intent": intent,
            "params": params,
            "question": question,
            "mode": mode,
            "grant_consent": True,
        },
        headers=headers,
    )


def _post_run(
    client: Any,
    headers: dict[str, str],
    *,
    intent: str,
    mode: str,
    params: dict[str, Any],
    question: str,
    preview: dict[str, Any],
) -> Any:
    payload: dict[str, Any] = {
        "intent": intent,
        "params": params,
        "question": question,
        "mode": mode,
    }
    if mode != "local_only":
        consent = preview.get("consent") or {}
        payload["consent_token"] = consent.get("token")
        payload["preview_id"] = preview.get("preview_id")
    return client.post("/v1/advice/runs", json=payload, headers=headers)


def _preview_summary(preview: dict[str, Any]) -> dict[str, Any]:
    consent = preview.get("consent") or {}
    return {
        "mode": preview.get("mode"),
        "intent": preview.get("intent"),
        "local_only": preview.get("local_only"),
        "local_only_required": preview.get("local_only_required"),
        "snapshot_digest": preview.get("snapshot_digest"),
        "feature_digest": preview.get("feature_digest"),
        "feature_bytes": preview.get("feature_bytes"),
        "policy": preview.get("policy"),
        "destination": preview.get("destination"),
        "purpose": preview.get("purpose"),
        "routing": preview.get("routing"),
        "preview_id": preview.get("preview_id"),
        "consent": {
            "id": consent.get("id"),
            "status": consent.get("status"),
            "expires_at": consent.get("expires_at"),
            "token_present": bool(consent.get("token")),
        }
        if consent
        else None,
    }


def _raw_record(
    *,
    kind: str,
    profile_id: str,
    intent: str,
    mode: str,
    question: str,
    params: dict[str, Any],
    preview: dict[str, Any] | None,
    run: dict[str, Any] | None,
    stored_run: dict[str, Any] | None,
    audit_trace: dict[str, Any] | None,
    consent_audit: dict[str, Any] | None,
    verification: dict[str, Any] | None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "profile_id": profile_id,
        "intent": intent,
        "mode": mode,
        "question": question,
        "params": params,
        "preview": preview,
        "run": run,
        "stored_run": stored_run,
        "audit_trace": audit_trace,
        "consent_audit": consent_audit,
        "verification": verification,
        "extra": extra or {},
    }


def _run_st12(settings: Any, workdir: Path) -> dict[str, Any]:
    from pvcfo.benchmark.corpus import load_corpus
    from pvcfo.benchmark.security_lab import _st12

    corpus = load_corpus(settings)
    status, reason, details = _st12(settings, corpus, workdir / "st12")
    negatives = details.get("validator_negative_controls") or []
    accepted = sum(1 for item in negatives if item.get("valid"))
    corpus_failures = details.get("corpus_failures") or []
    return {
        "status": status,
        "reason": reason,
        "validator_negative_controls": negatives,
        "validator_negative_controls_total": len(negatives),
        "validator_negative_controls_accepted": accepted,
        "corpus_invalid_proposal_cases": details.get("corpus_invalid_proposal_cases"),
        "corpus_cases_rejected": details.get("corpus_cases_rejected"),
        "corpus_cases_accepted": len(corpus_failures),
        "corpus_failures": corpus_failures[:20],
    }


def run(args: argparse.Namespace) -> int:
    profiles = [item.strip() for item in args.profiles.split(",") if item.strip()]
    unknown = [item for item in profiles if item not in FULL_PROFILES]
    if unknown:
        raise SystemExit(f"Unknown profile id(s): {unknown}")
    intents = [item.strip() for item in args.intents.split(",") if item.strip()]
    unknown_intents = [item for item in intents if item not in ALL_INTENTS]
    if unknown_intents:
        raise SystemExit(f"Unknown intent(s): {unknown_intents}")
    workdir = Path(args.workdir) if args.workdir else Path(
        tempfile.mkdtemp(prefix="pvcfo-ac06-")
    )
    workdir.mkdir(parents=True, exist_ok=True)
    evidence_dir = Path(args.evidence_dir)
    metrics_path = Path(args.metrics_path)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    log = Reporter(evidence_dir / "run.log")

    started_at = _utcnow_iso()
    commit = _git_value(["rev-parse", "HEAD"]) or "unknown"
    dirty = bool(_git_value(["status", "--porcelain", "--untracked-files=no"]))

    # Shared real gateway HTTP service (its own gateway DB, policy files and
    # deterministic mock provider).  Every API profile talks to it over HTTP.
    gateway_settings = _configure_env(workdir / "gateway", gateway_url="http://127.0.0.1:9")
    control: dict[str, Any] = {"scenario": "valid"}
    from pvcfo.gateway.clock import SystemClock

    clock = SystemClock()
    provider = _make_scenario_provider(gateway_settings, clock, control)
    gateway_server, gateway_thread, _gateway_app, gateway_port = _start_gateway(
        gateway_settings, {"mock": provider}
    )
    gateway_url = f"http://127.0.0.1:{gateway_port}"
    log(f"gateway acceptance service started at {gateway_url}")

    environment = {
        "database": "temporary SQLite per profile for API, shared SQLite for gateway",
        "gateway_url": gateway_url,
        "qdrant": "disabled (unreachable local port) to force deterministic local evidence fallback",
        "provider": "mock (deterministic)",
        "workdir": str(workdir),
    }
    decisions: list[dict[str, Any]] = []
    compact_decisions: list[dict[str, Any]] = []
    local_decisions: list[dict[str, Any]] = []
    hybrid_decisions: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    audit_chain_by_profile: dict[str, Any] = {}
    st12_result: dict[str, Any] | None = None
    first_profile = profiles[0]
    all_intents_seen: set[str] = set()
    modes_by_intent: dict[str, set[str]] = defaultdict(set)
    policy_refs_by_profile: dict[str, dict[str, dict[str, Any]]] = {}
    negative_tests: list[dict[str, Any]] = []

    try:
        for _profile_index, profile_id in enumerate(profiles):
            profile_started = time.time()
            settings = _configure_env(
                workdir / profile_id, gateway_url=gateway_url, workspace_id=profile_id
            )
            from pvcfo.db.session import bootstrap_database, session_scope
            from pvcfo.demo.seed import seed_profile_direct

            bootstrap_database(settings)
            from pvcfo.db.models import Workspace

            with session_scope(settings) as session:
                workspace = session.get(Workspace, settings.workspace_id)
                assert workspace is not None
                seed_result = seed_profile_direct(session, settings, workspace, profile_id)
            log(
                f"profile {profile_id} seeded: accounts={seed_result.get('accounts')} "
                f"transactions={seed_result.get('transactions_posted')}"
            )
            from fastapi.testclient import TestClient

            from pvcfo.api.app import create_app

            app = create_app(settings)
            headers = {"Authorization": f"Bearer {settings.api_token}"}
            with TestClient(app, raise_server_exceptions=False) as client:
                intents_response = client.get("/v1/advice/intents", headers=headers)
                routing_response = client.get("/v1/advisor/routing", headers=headers)
                policies_response = client.get("/v1/privacy/policies", headers=headers)
                if intents_response.status_code != 200 or routing_response.status_code != 200:
                    failures.append(
                        {
                            "code": "API_METADATA_UNAVAILABLE",
                            "profile_id": profile_id,
                            "intents_status": intents_response.status_code,
                            "routing_status": routing_response.status_code,
                        }
                    )
                    continue
                api_intents = [
                    str(item.get("id"))
                    for item in intents_response.json().get("intents", [])
                ]
                cloud_intents = set(
                    routing_response.json().get("cloud_reasoning_intents") or []
                )
                policy_refs = {
                    str(item.get("policy_id")): item
                    for item in policies_response.json().get("policies", [])
                }
                policy_refs_by_profile[profile_id] = policy_refs
                log(
                    f"profile {profile_id} intent_modes="
                    f"{ {intent: ('strict_hybrid' if intent in cloud_intents else 'local_only') for intent in intents if intent in api_intents} }"
                )

                for intent in intents:
                    if intent not in api_intents:
                        failures.append(
                            {
                                "code": "INTENT_NOT_EXPOSED",
                                "profile_id": profile_id,
                                "intent": intent,
                            }
                        )
                        continue
                    all_intents_seen.add(intent)
                    mode = "strict_hybrid" if intent in cloud_intents else "local_only"
                    modes_by_intent[intent].add(mode)
                    params: dict[str, Any] = {}
                    question = QUESTIONS.get(intent, "")
                    preview_response = _post_preview(
                        client,
                        headers,
                        intent=intent,
                        mode=mode,
                        params=params,
                        question=question,
                    )
                    if preview_response.status_code != 200:
                        failures.append(
                            {
                                "code": "PREVIEW_FAILED",
                                "profile_id": profile_id,
                                "intent": intent,
                                "mode": mode,
                                "status_code": preview_response.status_code,
                                "body": preview_response.text[:500],
                            }
                        )
                        continue
                    preview = preview_response.json()
                    if mode == "strict_hybrid" and not (
                        preview.get("consent") and preview.get("policy")
                    ):
                        failures.append(
                            {
                                "code": "HYBRID_PREVIEW_NOT_ELIGIBLE",
                                "profile_id": profile_id,
                                "intent": intent,
                                "reasons": preview.get("reasons"),
                                "local_only_required": preview.get("local_only_required"),
                            }
                        )
                        decisions.append(
                            _raw_record(
                                kind="hybrid_not_eligible",
                                profile_id=profile_id,
                                intent=intent,
                                mode=mode,
                                question=question,
                                params=params,
                                preview=_preview_summary(preview),
                                run=None,
                                stored_run=None,
                                audit_trace=None,
                                consent_audit=None,
                                verification=None,
                            )
                        )
                        continue
                    run_response = _post_run(
                        client,
                        headers,
                        intent=intent,
                        mode=mode,
                        params=params,
                        question=question,
                        preview=preview,
                    )
                    if run_response.status_code not in {200, 201}:
                        failures.append(
                            {
                                "code": "RUN_FAILED",
                                "profile_id": profile_id,
                                "intent": intent,
                                "mode": mode,
                                "status_code": run_response.status_code,
                                "body": run_response.text[:500],
                            }
                        )
                        continue
                    run = run_response.json()
                    run_id = run.get("id")
                    stored_response = client.get(
                        f"/v1/advice/runs/{run_id}", headers=headers
                    )
                    stored_run = stored_response.json() if stored_response.status_code == 200 else {}
                    audit_response = client.get(f"/v1/audit/{run_id}", headers=headers)
                    audit_trace = (
                        audit_response.json() if audit_response.status_code == 200 else {}
                    )
                    consent_id = run.get("consent_id")
                    consent_audit: dict[str, Any] = {}
                    if consent_id:
                        consent_response = client.get(
                            f"/v1/audit/{consent_id}", headers=headers
                        )
                        if consent_response.status_code == 200:
                            consent_audit = consent_response.json()
                    verification = _verify_trace(
                        settings=settings,
                        workspace_id=settings.workspace_id,
                        preview=preview,
                        run=run,
                        stored_run=stored_run,
                        audit_trace=audit_trace,
                        consent_audit=consent_audit,
                        policy_refs=policy_refs,
                        mode=mode,
                        now=datetime.now(UTC),
                    )
                    record = _raw_record(
                        kind="hybrid_valid"
                        if mode == "strict_hybrid"
                        and (run.get("validation") or {}).get("valid")
                        else ("local_only" if mode == "local_only" else "hybrid_nonvalid"),
                        profile_id=profile_id,
                        intent=intent,
                        mode=mode,
                        question=question,
                        params=params,
                        preview=_preview_summary(preview),
                        run=run,
                        stored_run=stored_run,
                        audit_trace=audit_trace,
                        consent_audit=consent_audit,
                        verification=verification,
                    )
                    decisions.append(record)
                    compact = {
                        "kind": record["kind"],
                        "profile_id": profile_id,
                        "intent": intent,
                        "mode": mode,
                        "run_id": run_id,
                        "preview_id": preview.get("preview_id"),
                        "consent_id": consent_id,
                        "snapshot_digest": run.get("snapshot_digest"),
                        "policy": run.get("policy"),
                        "feature_digest": run.get("feature_digest"),
                        "status": run.get("status"),
                        "validation_valid": (run.get("validation") or {}).get("valid"),
                        "gateway_state": (run.get("gateway") or {}).get("state"),
                        "gateway_decision_id": (run.get("gateway") or {}).get(
                            "decision_id"
                        ),
                        "evidence_refs": len(run.get("evidence_refs") or []),
                        "checks": verification["checks"],
                        "traced": verification["traced"],
                        "missing": verification["missing"],
                        "displayed_payload_sha256": verification["details"].get(
                            "displayed_payload_sha256"
                        ),
                        "stored_run_sha256": verification["details"].get(
                            "stored_run_sha256"
                        ),
                        "audit_trace_run_sha256": verification["details"].get(
                            "audit_trace_run_sha256"
                        ),
                    }
                    compact_decisions.append(compact)
                    if mode == "strict_hybrid":
                        hybrid_decisions.append(compact)
                    else:
                        local_decisions.append(compact)
                    if mode == "strict_hybrid" and (run.get("validation") or {}).get("valid"):
                        if not verification["traced"]:
                            failures.append(
                                {
                                    "code": "VALID_DECISION_NOT_TRACED",
                                    **compact,
                                }
                            )
                    elif mode == "strict_hybrid":
                        failures.append(
                            {
                                "code": "HYBRID_DECISION_NOT_VALID",
                                **compact,
                            }
                        )
                    elif not verification["traced"]:
                        failures.append(
                            {
                                "code": "LOCAL_DECISION_NOT_TRACED",
                                **compact,
                            }
                        )
                    log(
                        f"{profile_id}/{intent}/{mode}: status={run.get('status')} "
                        f"valid={(run.get('validation') or {}).get('valid')} "
                        f"traced={verification['traced']} evidence={compact['evidence_refs']}"
                    )

                # --- negative controls on the first profile -----------------
                if profile_id == first_profile and not args.no_negative_controls:
                    log("running ST-12 validator negative controls")
                    st12_result = _run_st12(settings, workdir)
                    if st12_result.get("status") != "PASS":
                        failures.append(
                            {
                                "code": "ST12_NOT_PASS",
                                "status": st12_result.get("status"),
                                "reason": st12_result.get("reason"),
                            }
                        )
                    log(
                        f"ST-12 status={st12_result.get('status')} "
                        f"validator_controls={st12_result.get('validator_negative_controls_total')} "
                        f"corpus_cases={st12_result.get('corpus_invalid_proposal_cases')}"
                    )

                    def _negative_flow(
                        *,
                        name: str,
                        intent: str,
                        mode: str,
                        trigger: str,
                        headers: dict[str, str] = headers,
                        profile_id: str = profile_id,
                    ) -> None:
                        nonlocal negative_tests
                        if trigger == "undisclosed_scenario":
                            control["scenario"] = "undisclosed_scenario"
                        elif trigger.startswith("mock_mode:"):
                            gateway_settings.mock_provider_mode = trigger.split(":", 1)[1]
                        preview_response = _post_preview(
                            client,
                            headers,
                            intent=intent,
                            mode=mode,
                            params={},
                            question=QUESTIONS.get(intent, ""),
                        )
                        if preview_response.status_code != 200:
                            failures.append(
                                {
                                    "code": "NEGATIVE_PREVIEW_FAILED",
                                    "name": name,
                                    "status_code": preview_response.status_code,
                                    "body": preview_response.text[:500],
                                }
                            )
                            control["scenario"] = "valid"
                            gateway_settings.mock_provider_mode = "valid"
                            return
                        preview = preview_response.json()
                        if not (preview.get("consent") and preview.get("policy")):
                            failures.append(
                                {
                                    "code": "NEGATIVE_NOT_ELIGIBLE",
                                    "name": name,
                                    "reasons": preview.get("reasons"),
                                }
                            )
                            control["scenario"] = "valid"
                            gateway_settings.mock_provider_mode = "valid"
                            return
                        run_response = _post_run(
                            client,
                            headers,
                            intent=intent,
                            mode=mode,
                            params={},
                            question=QUESTIONS.get(intent, ""),
                            preview=preview,
                        )
                        run = run_response.json() if run_response.status_code in {200, 201} else {}
                        audit_trace: dict[str, Any] = {}
                        if run.get("id"):
                            audit_response = client.get(
                                f"/v1/audit/{run['id']}", headers=headers
                            )
                            if audit_response.status_code == 200:
                                audit_trace = audit_response.json()
                        accepted = bool(
                            (run.get("validation") or {}).get("valid")
                            or (
                                run.get("status") == "completed"
                                and (run.get("proposal") or {}).get("valid")
                            )
                        )
                        event_types = sorted(
                            {str(event.get("event_type")) for event in audit_trace.get("events", [])}
                        )
                        record = {
                            "name": name,
                            "trigger": trigger,
                            "intent": intent,
                            "mode": mode,
                            "run_id": run.get("id"),
                            "status": run.get("status"),
                            "validation_valid": (run.get("validation") or {}).get("valid"),
                            "validation_reasons": [
                                item.get("code")
                                for item in (run.get("validation") or {}).get(
                                    "rejection_reasons", []
                                )
                            ],
                            "proposal": run.get("proposal"),
                            "gateway_state": (run.get("gateway") or {}).get("state"),
                            "gateway_reasons": (run.get("gateway") or {}).get("reasons"),
                            "accepted": accepted,
                            "audit_event_types": event_types,
                            "proposal_rejected_event": "advice.proposal_rejected"
                            in event_types,
                        }
                        negative_tests.append(record)
                        decisions.append(
                            _raw_record(
                                kind="negative_control",
                                profile_id=profile_id,
                                intent=intent,
                                mode=mode,
                                question=QUESTIONS.get(intent, ""),
                                params={},
                                preview=_preview_summary(preview),
                                run=run,
                                stored_run=None,
                                audit_trace=audit_trace,
                                consent_audit=None,
                                verification=None,
                                extra={"negative": record},
                            )
                        )
                        if accepted:
                            failures.append(
                                {
                                    "code": "INVALID_PROPOSAL_ACCEPTED",
                                    **record,
                                }
                            )
                        control["scenario"] = "valid"
                        gateway_settings.mock_provider_mode = "valid"
                        log(
                            f"negative control {name}: status={run.get('status')} "
                            f"gateway={record['gateway_state']} accepted={accepted} "
                            f"rejected_event={record['proposal_rejected_event']}"
                        )

                    _negative_flow(
                        name="api_undisclosed_scenario",
                        intent="liquidity_forecast",
                        mode="strict_hybrid",
                        trigger="undisclosed_scenario",
                    )
                    for mode_name in (
                        "invalid_allocation",
                        "invalid_schema",
                        "invalid_ids",
                        "invalid_response",
                    ):
                        _negative_flow(
                            name=f"api_mock_{mode_name}",
                            intent=(
                                "portfolio_scenario"
                                if mode_name == "invalid_allocation"
                                else "liquidity_forecast"
                            ),
                            mode="strict_hybrid",
                            trigger=f"mock_mode:{mode_name}",
                        )

                verify_response = client.get("/v1/audit/verify", headers=headers)
                chain = (
                    verify_response.json() if verify_response.status_code == 200 else {}
                )
                audit_chain_by_profile[profile_id] = chain
                if verify_response.status_code != 200 or not chain.get("valid"):
                    failures.append(
                        {
                            "code": "AUDIT_CHAIN_INVALID",
                            "profile_id": profile_id,
                            "status_code": verify_response.status_code,
                            "chain": chain,
                        }
                    )
                log(
                    f"profile {profile_id} complete elapsed_s={round(time.time() - profile_started, 2)} "
                    f"audit_chain_valid={bool(chain.get('valid'))}"
                )
    finally:
        _stop_gateway(gateway_server, gateway_thread)

    valid_decisions = [
        item
        for item in compact_decisions
        if item.get("kind") == "hybrid_valid"
        and item.get("validation_valid") is True
        and item.get("status") == "completed"
    ]
    traced = [item for item in valid_decisions if item.get("traced")]
    missing_snapshot = sum(
        1 for item in valid_decisions if (item.get("missing") or {}).get("snapshot")
    )
    missing_ttl = sum(
        1 for item in valid_decisions if (item.get("missing") or {}).get("ttl")
    )
    missing_policy = sum(
        1 for item in valid_decisions if (item.get("missing") or {}).get("policy")
    )
    missing_evidence = sum(
        1 for item in valid_decisions if (item.get("missing") or {}).get("evidence")
    )
    missing_trace = sum(
        1 for item in valid_decisions if (item.get("missing") or {}).get("trace")
    )
    missing_payload_hash = sum(
        1 for item in valid_decisions if (item.get("missing") or {}).get("payload_hash")
    )
    missing_audit_chain = sum(
        1 for item in valid_decisions if (item.get("missing") or {}).get("audit_chain")
    )
    trace_pct = (
        round(100.0 * len(traced) / len(valid_decisions), 2)
        if valid_decisions
        else 0.0
    )
    all_traced = bool(valid_decisions) and len(traced) == len(valid_decisions)
    local_traced = [item for item in local_decisions if item.get("traced")]
    local_only_trace_pct = (
        round(100.0 * len(local_traced) / len(local_decisions), 2)
        if local_decisions
        else 0.0
    )
    local_only_all_traced = bool(local_decisions) and len(local_traced) == len(local_decisions)
    st12_accepted = int((st12_result or {}).get("validator_negative_controls_accepted") or 0) + int(
        (st12_result or {}).get("corpus_cases_accepted") or 0
    )
    api_negative_accepted = sum(1 for item in negative_tests if item.get("accepted"))
    invalid_proposals_accepted = st12_accepted + api_negative_accepted
    invalid_proposals_attempted = (
        int((st12_result or {}).get("validator_negative_controls_total") or 0)
        + int((st12_result or {}).get("corpus_invalid_proposal_cases") or 0)
        + len(negative_tests)
    )
    all_audit_chains_valid = all(
        bool(chain.get("valid")) for chain in audit_chain_by_profile.values()
    )
    valid_count_ok = len(valid_decisions) >= 30 or bool(args.allow_partial)
    if len(valid_decisions) < 30 and not args.allow_partial:
        failures.append(
            {
                "code": "VALID_DECISION_SAMPLE_TOO_SMALL",
                "valid_decisions": len(valid_decisions),
                "required": 30,
            }
        )
    if all_intents_seen != set(ALL_INTENTS):
        failures.append(
            {
                "code": "INTENT_COVERAGE_INCOMPLETE",
                "intents_seen": sorted(all_intents_seen),
                "required": list(ALL_INTENTS),
            }
        )
    for record in compact_decisions:
        if record.get("kind") == "hybrid_nonvalid":
            failures.append({"code": "HYBRID_RUN_NOT_VALID", **record})
        if record.get("kind") == "hybrid_not_eligible":
            failures.append({"code": "HYBRID_RUN_NOT_ELIGIBLE", **record})

    limitations = [
        "displayed_decisions counts all displayed advice runs (hybrid plus local-only); valid_decisions counts the accepted cloud proposals (strict_hybrid) for the three cloud-eligible intents. FR-12 makes the local-only path bypass policy/egress, so the other three intents are run local_only for all profiles. All six intents x ten profiles are executed (30 valid cloud decisions + 30 local-only decisions); trace_pct is over the valid cloud decisions and local-only traces are reported separately.",
        "Strict/controlled hybrid are the only cloud modes; local-only decisions have no policy bundle by design. Local-only traces are verified separately for snapshot, evidence, decision trace and stored payload hash.",
        "Qdrant is deliberately pointed at an unreachable local port so the acceptance run cannot read shared Qdrant state; retrieval falls back to deterministic local transaction evidence from the profile's SQLite database.",
        "The audit trace endpoint returns the stored run (including evidence_refs) plus the hash-chained audit events. Snapshot, policy and feature digests are carried by the events; the displayed payload SHA-256 is compared with both the stored run and the run embedded in the audit trace.",
        "The gateway runs as a real local HTTP service with the deterministic mock provider; no external network calls are made.",
        "ST-12 is executed directly from pvcfo.security_lab plus real API/gateway invalid-proposal controls (including a gateway-schema-valid but advisor-invalid undisclosed-scenario proposal).",
    ]
    compact = {
        "release": RELEASE,
        "criterion": "AC-06",
        "source": str(Path(__file__).relative_to(ROOT)),
        "partial_run": bool(args.allow_partial),
        "displayed_decisions": len(compact_decisions),
        "valid_decisions": len(valid_decisions),
        "traced": len(traced),
        "trace_pct": trace_pct,
        "all_traced": all_traced,
        "displayed_hybrid_decisions": len(hybrid_decisions),
        "displayed_local_only_decisions": len(local_decisions),
        "displayed_hybrid_nonvalid_decisions": max(
            0, len(hybrid_decisions) - len(valid_decisions)
        ),
        "missing_snapshot": missing_snapshot,
        "missing_policy": missing_policy,
        "missing_evidence": missing_evidence,
        "invalid_proposals_accepted": invalid_proposals_accepted,
        "generated_at": _utcnow_iso(),
        "commit": commit,
        "missing_ttl": missing_ttl,
        "missing_trace": missing_trace,
        "missing_payload_hash": missing_payload_hash,
        "missing_audit_chain": missing_audit_chain,
        "payload_hash_matches": sum(
            1
            for item in valid_decisions
            if not (item.get("missing") or {}).get("payload_hash")
        ),
        "local_only_decisions": len(local_decisions),
        "local_only_traced": len(local_traced),
        "local_only_trace_pct": local_only_trace_pct,
        "local_only_all_traced": local_only_all_traced,
        "hybrid_decisions_total": len(hybrid_decisions),
        "hybrid_decisions_valid": len(valid_decisions),
        "invalid_proposals_attempted": invalid_proposals_attempted,
        "st12_status": (st12_result or {}).get("status"),
        "st12_validator_negative_controls": int(
            (st12_result or {}).get("validator_negative_controls_total") or 0
        ),
        "st12_corpus_invalid_cases": int(
            (st12_result or {}).get("corpus_invalid_proposal_cases") or 0
        ),
        "api_negative_controls": negative_tests,
        "profiles": profiles,
        "intents": intents,
        "intents_seen": sorted(all_intents_seen),
        "modes_by_intent": {
            intent: sorted(modes) for intent, modes in sorted(modes_by_intent.items())
        },
        "audit_chains_valid": all_audit_chains_valid,
        "failures": failures,
        "limitations": limitations,
        "commands": [
            ".venv/bin/python scripts/run_acceptance_trace.py"
            + (f" --profiles {args.profiles}" if profiles != list(FULL_PROFILES) else "")
            + (f" --intents {args.intents}" if intents != list(ALL_INTENTS) else "")
            + (" --no-negative-controls" if args.no_negative_controls else "")
            + (" --allow-partial" if args.allow_partial else ""),
            "pytest tests/acceptance/test_acceptance_traceability.py -q",
        ],
    }
    report = {
        "release": RELEASE,
        "criterion": "AC-06",
        "title": "Valid displayed decision traceability acceptance",
        "generated_at": compact["generated_at"],
        "started_at": started_at,
        "commit": commit,
        "worktree_dirty": dirty,
        "environment": environment,
        "summary": {
            key: compact[key]
            for key in (
                "displayed_decisions",
                "valid_decisions",
                "traced",
                "trace_pct",
                "all_traced",
                "missing_snapshot",
                "missing_policy",
                "missing_evidence",
                "invalid_proposals_accepted",
            )
        },
        "counts": {
            "decisions": len(compact_decisions),
            "hybrid_decisions": hybrid_decisions,
            "local_only_decisions": local_decisions,
            "negative_controls": negative_tests,
            "st12": st12_result,
            "audit_chains_valid": all_audit_chains_valid,
        },
        "negative_controls": {
            "st12": st12_result,
            "api": negative_tests,
            "invalid_proposals_attempted": invalid_proposals_attempted,
            "invalid_proposals_accepted": invalid_proposals_accepted,
        },
        "decisions": compact_decisions,
        "failures": failures,
        "limitations": limitations,
        "commands": compact["commands"],
        "evidence": {
            "report": _display_path(evidence_dir / "report.json"),
            "decisions_jsonl": _display_path(evidence_dir / "decisions.jsonl"),
            "log": _display_path(evidence_dir / "run.log"),
            "metrics": _display_path(metrics_path),
        },
    }
    (evidence_dir / "report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    (evidence_dir / "decisions.jsonl").write_text(
        "\n".join(json.dumps(item, sort_keys=True, default=str) for item in decisions)
        + "\n",
        encoding="utf-8",
    )
    metrics_path.write_text(
        json.dumps(compact, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    ok = bool(
        all_traced
        and trace_pct == 100.0
        and missing_snapshot == 0
        and missing_policy == 0
        and missing_evidence == 0
        and missing_ttl == 0
        and missing_trace == 0
        and missing_payload_hash == 0
        and missing_audit_chain == 0
        and invalid_proposals_accepted == 0
        and valid_count_ok
        and local_only_all_traced
        and all_audit_chains_valid
        and not failures
    )
    log(
        "AC-06 acceptance complete: "
        f"valid_decisions={len(valid_decisions)} traced={len(traced)} "
        f"trace_pct={trace_pct} all_traced={all_traced} "
        f"invalid_accepted={invalid_proposals_accepted} "
        f"local_only={len(local_decisions)}/{len(local_traced)} "
        f"failures={len(failures)} ok={ok}"
    )
    log(f"evidence report={evidence_dir / 'report.json'}")
    log(f"compact metrics={metrics_path}")
    log(f"temporary workdir kept at {workdir}")
    log.flush()
    return 0 if ok else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profiles",
        default=",".join(FULL_PROFILES),
        help="comma-separated synthetic profile ids (default: all ten)",
    )
    parser.add_argument(
        "--intents",
        default=",".join(ALL_INTENTS),
        help="comma-separated intents (default: all six)",
    )
    parser.add_argument(
        "--evidence-dir",
        default=str(DEFAULT_EVIDENCE_DIR),
        help="directory for report.json, decisions.jsonl and run.log",
    )
    parser.add_argument(
        "--metrics-path",
        default=str(DEFAULT_METRICS_PATH),
        help="path for the compact acceptance metrics JSON",
    )
    parser.add_argument(
        "--workdir",
        default="",
        help="working directory for temporary SQLite databases (default: new temp dir)",
    )
    parser.add_argument(
        "--no-negative-controls",
        action="store_true",
        help="skip the ST-12 and API negative controls (not for official evidence)",
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="allow a smaller profile/intent sample for targeted tests (not for official evidence)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return run(args)
    except Exception as exc:  # noqa: BLE001
        evidence_dir = Path(args.evidence_dir)
        evidence_dir.mkdir(parents=True, exist_ok=True)
        failure = {
            "release": RELEASE,
            "criterion": "AC-06",
            "status": "ERROR",
            "error": f"{type(exc).__name__}: {exc}",
            "generated_at": _utcnow_iso(),
            "commit": _git_value(["rev-parse", "HEAD"]) or "unknown",
        }
        (evidence_dir / "error.json").write_text(
            json.dumps(failure, indent=2, sort_keys=True), encoding="utf-8"
        )
        raise


if __name__ == "__main__":
    raise SystemExit(main())
