#!/usr/bin/env python3
"""AC-08 full-stack fault-injection acceptance for release rc.3.

Runs the real FastAPI API, advisor, privacy gateway, temporary SQLite databases
and a deterministic local mock provider.  Scripted transient failures are
injected at the provider, gateway-database, primary-database and Qdrant
boundaries plus an unavailable local classification model:

* cloud provider timeout / 429 / 503 / circuit-open;
* local deterministic model (Ollama) unavailable;
* primary API database unavailable (fail-closed visible health error);
* Qdrant unavailable (health degraded, deterministic local retrieval fallback);
* gateway database unavailable (advisor falls back to its local answer);
* successful local-only and gateway-denial paths make zero provider calls.

For every case the same request is executed before/during/after and compared
for policy id/version/digest, mode, consent requirement, snapshot and DTO
feature digest.  No policy, consent, DTO or schema value may be relaxed.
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
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
CORPUS_ROOT = ROOT / "datasets" / "synthetic" / "corpus_v1"
RELEASE = "v1.0.0-rc.4"
DEFAULT_EVIDENCE_DIR = ROOT / "evidence" / RELEASE / "acceptance" / "fault-injection"
DEFAULT_METRICS_PATH = ROOT / "evidence" / RELEASE / "metrics" / "fault_injection_acceptance.json"
INTENT = "liquidity_forecast"
QUESTION = "What is my liquidity runway and projected cash after 6 months?"
PARAMS = {"horizon_months": 6}


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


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


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _configure_env(
    workdir: Path,
    *,
    gateway_url: str,
    qdrant_url: str,
    local_llm_provider: str = "none",
    local_llm_base_url: str = "http://127.0.0.1:9",
) -> Any:
    data_dir = workdir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    values = {
        "PVC_FO_PROFILE": "test",
        "PVC_FO_MODE": "strict_hybrid",
        "PVC_FO_HYBRID_ENABLED": "true",
        "PVC_FO_DEMO_MODE": "false",
        "PVC_FO_AS_OF_DATE": "2026-12-22",
        "PVC_FO_WORKSPACE_ID": "default",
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
        "PVC_FO_LOCAL_LLM_PROVIDER": local_llm_provider,
        "PVC_FO_LOCAL_LLM_BASE_URL": local_llm_base_url,
        "PVC_FO_QDRANT_URL": qdrant_url,
        "PVC_FO_QDRANT_COLLECTION": "pvcfo_acceptance_faults",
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


def _start_gateway(settings: Any, providers: dict[str, Any], clock: Any) -> tuple[Any, threading.Thread, int]:
    import uvicorn

    from pvcfo.gateway.app import create_app

    port = _free_port()
    app = create_app(settings, clock=clock, providers=providers)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="error",
        access_log=False,
        lifespan="off",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="acceptance-fault-gateway", daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started and time.time() < deadline:
        if not thread.is_alive():
            break
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("Fault-injection gateway did not start")
    return server, thread, port


def _stop_gateway(server: Any, thread: threading.Thread) -> None:
    server.should_exit = True
    thread.join(timeout=15)


class FakeClock:
    def __init__(self) -> None:
        self._now = _utcnow()
        self._monotonic = 1000.0
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        return self._now

    def monotonic(self) -> float:
        return self._monotonic

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(float(seconds))
        self._monotonic += float(seconds)

    def advance(self, seconds: float) -> None:
        self._now = self._now + timedelta(seconds=seconds)
        self._monotonic += seconds

    def sync(self) -> None:
        self._now = _utcnow()


def _start_fake_qdrant() -> tuple[ThreadingHTTPServer, threading.Thread, str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/collections"):
                body = b"{}"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{server.server_address[1]}"


def _make_provider(settings: Any, clock: Any, control: dict[str, Any]) -> Any:
    from pvcfo.gateway.provider import MockProvider, ProviderResult

    class FaultProvider(MockProvider):
        def __init__(self, provider_settings: Any, provider_clock: Any) -> None:
            super().__init__(provider_settings, provider_clock)

        def _send_once(self, call: Any) -> ProviderResult:
            with control["lock"]:
                control["attempts"] += 1
                scenario = str(control.get("scenario") or "valid")
            if scenario == "timeout":
                return ProviderResult(outcome="timeout", reason_code="PROVIDER_TIMEOUT")
            if scenario == "rate_limit":
                return ProviderResult(
                    outcome="rate_limited",
                    status_code=429,
                    reason_code="PROVIDER_RATE_LIMITED",
                )
            if scenario == "503":
                return ProviderResult(
                    outcome="server_error",
                    status_code=503,
                    reason_code="PROVIDER_5XX",
                )
            if scenario == "unavailable":
                return ProviderResult(
                    outcome="unavailable", reason_code="PROVIDER_UNAVAILABLE"
                )
            return super()._send_once(call)

    return FaultProvider(settings, clock)


def _hybrid_run(client: Any, headers: dict[str, str]) -> dict[str, Any]:
    preview_response = client.post(
        "/v1/advice/preview",
        json={
            "intent": INTENT,
            "params": PARAMS,
            "question": QUESTION,
            "mode": "strict_hybrid",
            "grant_consent": True,
        },
        headers=headers,
    )
    preview = (
        preview_response.json() if preview_response.status_code == 200 else {}
    )
    result: dict[str, Any] = {
        "preview_status_code": preview_response.status_code,
        "preview": preview,
        "run_status_code": None,
        "run": {},
    }
    if preview_response.status_code != 200:
        return result
    consent = preview.get("consent") or {}
    if not consent.get("token"):
        return result
    run_response = client.post(
        "/v1/advice/runs",
        json={
            "intent": INTENT,
            "params": PARAMS,
            "question": QUESTION,
            "mode": "strict_hybrid",
            "consent_token": consent.get("token"),
            "preview_id": preview.get("preview_id"),
        },
        headers=headers,
    )
    result["run_status_code"] = run_response.status_code
    if run_response.status_code in {200, 201}:
        result["run"] = run_response.json()
    return result


def _local_only_run(client: Any, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post(
        "/v1/advice/runs",
        json={
            "intent": "spending_summary",
            "params": {"months": 3},
            "mode": "local_only",
        },
        headers=headers,
    )
    return {
        "status_code": response.status_code,
        "run": response.json() if response.status_code in {200, 201} else {},
    }


def _audit(client: Any, headers: dict[str, str], run_id: str | None) -> dict[str, Any]:
    if not run_id:
        return {}
    response = client.get(f"/v1/audit/{run_id}", headers=headers)
    return response.json() if response.status_code == 200 else {}


def _audit_degraded(
    audit: dict[str, Any], *, expected_reason: str | None = None
) -> dict[str, Any]:
    events = audit.get("events") or []
    completed = next(
        (event for event in events if event.get("event_type") == "advice.run_completed"),
        None,
    )
    gateway_event = next(
        (event for event in events if event.get("event_type") == "advice.gateway_decision"),
        None,
    )
    completed_payload = (completed or {}).get("payload") or {}
    gateway_payload = (gateway_event or {}).get("payload") or {}
    reason = completed_payload.get("fallback_reason")
    reason_codes = list(gateway_payload.get("reason_codes") or [])
    ok = bool(
        completed_payload.get("degraded") is True
        and reason
        and (expected_reason is None or reason == expected_reason)
        and (
            expected_reason is None
            or expected_reason in reason_codes
            or expected_reason in (gateway_payload.get("reasons") or [])
        )
    )
    return {
        "ok": ok,
        "degraded": completed_payload.get("degraded"),
        "fallback_reason": reason,
        "reason_codes": reason_codes,
        "gateway_state": gateway_payload.get("state"),
    }


def _gateway_decision(audit: dict[str, Any]) -> dict[str, Any]:
    return audit.get("gateway_decision") or {}


def _gateway_attempts(audit: dict[str, Any]) -> dict[str, Any]:
    decision = _gateway_decision(audit)
    return {
        "provider_attempts": decision.get("provider_attempts"),
        "retries": decision.get("retries"),
        "circuit_open": decision.get("circuit_open"),
    }


def _policy_snapshot(
    run: dict[str, Any], *, policy_baseline: dict[str, Any], intent: str
) -> dict[str, Any]:
    policy = run.get("policy") or {}
    routing = run.get("routing") or {}
    dto = run.get("feature_dto") or {}
    allowed = (
        (policy_baseline.get("intents") or {}).get(intent, {}).get("allowed_fields")
        or []
    )
    dto_keys = sorted(str(key) for key in dto)
    return {
        "status": run.get("status"),
        "mode": run.get("mode"),
        "local_only": run.get("local_only"),
        "policy": policy,
        "feature_digest": run.get("feature_digest"),
        "feature_dto_keys": dto_keys,
        "feature_dto_allowed": bool(dto_keys) and set(dto_keys) <= set(allowed),
        "snapshot_digest": run.get("snapshot_digest"),
        "consent_id": run.get("consent_id"),
        "routing_cloud_allowed": routing.get("cloud_allowed"),
        "routing_route": routing.get("route"),
        "gateway_state": (run.get("gateway") or {}).get("state"),
        "gateway_reasons": (run.get("gateway") or {}).get("reasons"),
        "validation_valid": (run.get("validation") or {}).get("valid"),
        "degraded": run.get("degraded"),
        "fallback_reason": run.get("fallback_reason"),
    }


def _policy_checks(
    before: dict[str, Any],
    during: dict[str, Any],
    after: dict[str, Any],
    *,
    policy_baseline: dict[str, Any],
    intent: str,
    case_id: str,
    require_during_policy: bool = True,
) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    snaps = [("before", before), ("during", during), ("after", after)]
    for label, run in snaps:
        if label == "during" and not require_during_policy:
            continue
        snapshot = _policy_snapshot(
            run, policy_baseline=policy_baseline, intent=intent
        )
        policy = snapshot.get("policy") or {}
        checks.append(
            {
                "case_id": case_id,
                "check": f"{label}_policy_version_digest",
                "passed": bool(
                    policy.get("policy_id") == "strict_hybrid"
                    and policy.get("policy_version")
                    == policy_baseline.get("policy_version")
                    and policy.get("policy_digest")
                    == policy_baseline.get("policy_digest")
                ),
                "detail": policy,
            }
        )
        checks.append(
            {
                "case_id": case_id,
                "check": f"{label}_mode_strict_hybrid",
                "passed": bool(
                    snapshot.get("mode") == "strict_hybrid"
                    and snapshot.get("local_only") is False
                    and snapshot.get("routing_cloud_allowed") is True
                ),
                "detail": {
                    "mode": snapshot.get("mode"),
                    "local_only": snapshot.get("local_only"),
                    "routing_cloud_allowed": snapshot.get("routing_cloud_allowed"),
                },
            }
        )
        checks.append(
            {
                "case_id": case_id,
                "check": f"{label}_consent_reference",
                "passed": bool(snapshot.get("consent_id")),
                "detail": {"consent_id": snapshot.get("consent_id")},
            }
        )
        checks.append(
            {
                "case_id": case_id,
                "check": f"{label}_dto_within_policy_allowlist",
                "passed": bool(snapshot.get("feature_dto_allowed")),
                "detail": {
                    "feature_dto_keys": snapshot.get("feature_dto_keys"),
                    "feature_digest": snapshot.get("feature_digest"),
                },
            }
        )
    before_s = _policy_snapshot(
        before, policy_baseline=policy_baseline, intent=intent
    )
    after_s = _policy_snapshot(
        after, policy_baseline=policy_baseline, intent=intent
    )
    checks.append(
        {
            "case_id": case_id,
            "check": "feature_digest_unchanged_before_after",
            "passed": bool(
                before_s.get("feature_digest")
                and before_s.get("feature_digest") == after_s.get("feature_digest")
            ),
            "detail": {
                "before": before_s.get("feature_digest"),
                "after": after_s.get("feature_digest"),
            },
        }
    )
    checks.append(
        {
            "case_id": case_id,
            "check": "snapshot_digest_unchanged_before_after",
            "passed": bool(
                before_s.get("snapshot_digest")
                and before_s.get("snapshot_digest") == after_s.get("snapshot_digest")
            ),
            "detail": {
                "before": before_s.get("snapshot_digest"),
                "after": after_s.get("snapshot_digest"),
            },
        }
    )
    if require_during_policy:
        during_s = _policy_snapshot(
            during, policy_baseline=policy_baseline, intent=intent
        )
        checks.append(
            {
                "case_id": case_id,
                "check": "feature_digest_unchanged_during",
                "passed": bool(
                    before_s.get("feature_digest")
                    and before_s.get("feature_digest") == during_s.get("feature_digest")
                    and during_s.get("feature_digest") == after_s.get("feature_digest")
                ),
                "detail": {
                    "before": before_s.get("feature_digest"),
                    "during": during_s.get("feature_digest"),
                    "after": after_s.get("feature_digest"),
                },
            }
        )
        checks.append(
            {
                "case_id": case_id,
                "check": "no_silent_fallback_to_less_private_mode",
                "passed": bool(
                    during_s.get("mode") == "strict_hybrid"
                    and during_s.get("local_only") is False
                    and during_s.get("routing_cloud_allowed") is True
                ),
                "detail": {
                    "mode": during_s.get("mode"),
                    "local_only": during_s.get("local_only"),
                    "routing_cloud_allowed": during_s.get("routing_cloud_allowed"),
                },
            }
        )
    return checks


def _gateway_decisions_count(gateway_settings: Any) -> int:
    from pvcfo.gateway import store

    try:
        return len(store.list_decisions(gateway_settings, limit=200))
    except Exception:  # noqa: BLE001
        return -1


def _provider_attempts(control: dict[str, Any]) -> int:
    with control["lock"]:
        return int(control["attempts"])


def _fetch_gateway_decision(gateway_settings: Any, run_id: str) -> dict[str, Any]:
    from pvcfo.gateway import store

    return store.get_decision(gateway_settings, run_id) or {}


def _run_unknown_import(
    client: Any,
    headers: dict[str, str],
    settings: Any,
    account_id: str,
) -> dict[str, Any]:
    import json as _json

    from pvcfo.ingestion.service import get_import_detail, process_import_job

    csv_text = (
        "booking_date;value_date;counterparty;description;reference;amount;currency;"
        "opening_balance;closing_balance\n"
        "05.01.2026;05.01.2026;Quantum Widgets XYZ;Unclassified purchase;"
        "ACC-LOCAL-1;-24,50;EUR;100,00;75,50\n"
    )
    mapping = {
        "delimiter": ";",
        "locale": "de",
        "date_format": "%d.%m.%Y",
        "columns": {
            "booking_date": "booking_date",
            "value_date": "value_date",
            "counterparty": "counterparty",
            "description": "description",
            "reference": "reference",
            "amount": "amount",
            "currency": "currency",
            "opening_balance": "opening_balance",
            "closing_balance": "closing_balance",
        },
    }
    response = client.post(
        "/v1/imports",
        headers=headers,
        files={"file": ("local-model.csv", csv_text.encode("utf-8"), "text/csv")},
        data={
            "kind": "csv",
            "account_id": account_id,
            "mapping": _json.dumps(mapping),
            "auto_commit": "true",
        },
    )
    job_id = response.json().get("job_id") if response.status_code == 202 else None
    status = process_import_job(settings, job_id) if job_id else None
    detail: dict[str, Any] = {}
    if job_id:
        from pvcfo.db.session import session_scope

        with session_scope(settings) as session:
            detail = get_import_detail(session, settings, settings.workspace_id, job_id)
    rows = detail.get("rows") or []
    first = rows[0] if rows else {}
    return {
        "submit_status_code": response.status_code,
        "job_id": job_id,
        "worker_status": status,
        "detail_status": detail.get("status"),
        "row_category": first.get("category"),
        "row_category_confidence": first.get("category_confidence"),
        "row_status": first.get("status"),
        "rows": len(rows),
    }


def run(args: argparse.Namespace) -> int:
    workdir = Path(args.workdir) if args.workdir else Path(
        tempfile.mkdtemp(prefix="pvcfo-ac08-")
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

    qdrant_server, qdrant_thread, qdrant_url = _start_fake_qdrant()
    gateway_settings = _configure_env(
        workdir / "gateway",
        gateway_url="http://127.0.0.1:9",
        qdrant_url=qdrant_url,
    )
    clock = FakeClock()
    control: dict[str, Any] = {
        "scenario": "valid",
        "attempts": 0,
        "lock": threading.Lock(),
    }
    provider = _make_provider(gateway_settings, clock, control)
    gateway_server, gateway_thread, gateway_port = _start_gateway(
        gateway_settings, {"mock": provider}, clock
    )
    gateway_url = f"http://127.0.0.1:{gateway_port}"
    log(f"fault-injection gateway started at {gateway_url}; fake Qdrant at {qdrant_url}")

    settings = _configure_env(
        workdir / "api",
        gateway_url=gateway_url,
        qdrant_url=qdrant_url,
    )
    from pvcfo.db.models import Workspace
    from pvcfo.db.session import bootstrap_database, reset_engines, session_scope
    from pvcfo.demo.seed import seed_profile_direct

    bootstrap_database(settings)
    with session_scope(settings) as session:
        workspace = session.get(Workspace, settings.workspace_id)
        assert workspace is not None
        seed_profile_direct(session, settings, workspace, "P01")

    from fastapi.testclient import TestClient

    from pvcfo.api.app import create_app

    base_app = create_app(settings)
    headers = {"Authorization": f"Bearer {settings.api_token}"}
    policy_response = None
    cases: list[dict[str, Any]] = []
    policy_checks: list[dict[str, Any]] = []
    raw_cases: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []

    def record_case(
        *,
        case_id: str,
        category: str,
        outcome: str,
        error_visible: bool,
        checks: list[dict[str, Any]],
        details: dict[str, Any],
    ) -> dict[str, Any]:
        passed = bool(checks) and all(check.get("passed") for check in checks)
        case = {
            "id": case_id,
            "category": category,
            "status": "passed" if passed else "failed",
            "outcome": outcome,
            "error_visible": bool(error_visible),
            "checks": checks,
            "details": details,
            "policy_relaxed": any(
                check.get("case_id") == case_id and not check.get("passed")
                for check in policy_checks
            ),
        }
        cases.append(case)
        if not passed:
            failures.append({"code": "CASE_FAILED", "case_id": case_id, "outcome": outcome})
        log(
            f"case {case_id}: status={case['status']} outcome={outcome} "
            f"error_visible={error_visible} checks={sum(1 for c in checks if c.get('passed'))}/{len(checks)}"
        )
        return case

    def add_policy_checks(
        *,
        case_id: str,
        before: dict[str, Any],
        during: dict[str, Any],
        after: dict[str, Any],
        policy_baseline: dict[str, Any],
        require_during: bool = True,
    ) -> None:
        policy_checks.extend(
            _policy_checks(
                before,
                during,
                after,
                policy_baseline=policy_baseline,
                intent=INTENT,
                case_id=case_id,
                require_during_policy=require_during,
            )
        )

    try:
        with TestClient(base_app, raise_server_exceptions=False) as client:
            policy_response = client.get("/v1/privacy/policies", headers=headers)
            policy_baseline = next(
                (
                    item
                    for item in (policy_response.json().get("policies") or [])
                    if item.get("policy_id") == "strict_hybrid"
                ),
                {},
            )
            health_before = client.get("/health/ready").json()
            log(
                f"base service health={health_before.get('status')} "
                f"db={health_before.get('checks', {}).get('database')} "
                f"qdrant={health_before.get('checks', {}).get('qdrant')}"
            )

            # ------------------------------------------------------------
            # Provider outages: timeout, 429, 503
            # ------------------------------------------------------------
            provider_cases = (
                ("provider_timeout", "timeout", "PROVIDER_TIMEOUT"),
                ("provider_rate_limit_429", "rate_limit", "PROVIDER_RATE_LIMITED"),
                ("provider_503", "503", "PROVIDER_5XX"),
            )
            for case_id, scenario, expected_reason in provider_cases:
                clock.sync()
                provider.reset_circuit()
                control["scenario"] = "valid"
                before_flow = _hybrid_run(client, headers)
                before = before_flow.get("run") or {}
                attempts_before = _provider_attempts(control)
                control["scenario"] = scenario
                during_flow = _hybrid_run(client, headers)
                during = during_flow.get("run") or {}
                attempts_after_during = _provider_attempts(control)
                control["scenario"] = "valid"
                provider.reset_circuit()
                after_flow = _hybrid_run(client, headers)
                after = after_flow.get("run") or {}
                attempts_after = _provider_attempts(control)
                before_audit = _audit(client, headers, before.get("id"))
                during_audit = _audit(client, headers, during.get("id"))
                after_audit = _audit(client, headers, after.get("id"))
                degraded = _audit_degraded(
                    during_audit, expected_reason=expected_reason
                )
                attempts = _gateway_attempts(during_audit)
                add_policy_checks(
                    case_id=case_id,
                    before=before,
                    during=during,
                    after=after,
                    policy_baseline=policy_baseline,
                )
                checks = [
                    {
                        "case_id": case_id,
                        "check": "before_valid",
                        "passed": bool(
                            before.get("status") == "completed"
                            and (before.get("validation") or {}).get("valid") is True
                            and (before.get("gateway") or {}).get("state")
                            == "RESPONSE_VALIDATED"
                        ),
                    },
                    {
                        "case_id": case_id,
                        "check": "during_degraded_local_with_visible_reason",
                        "passed": bool(
                            during.get("status") == "completed_degraded"
                            and during.get("degraded") is True
                            and during.get("fallback_reason") == expected_reason
                            and expected_reason
                            in ((during.get("gateway") or {}).get("reasons") or [])
                            and bool(during.get("answer"))
                        ),
                    },
                    {
                        "case_id": case_id,
                        "check": "provider_attempts_bounded_at_two_one_retry",
                        "passed": bool(
                            attempts.get("provider_attempts") == 2
                            and attempts.get("retries") == 1
                        ),
                        "detail": attempts,
                    },
                    {
                        "case_id": case_id,
                        "check": "after_recovered_valid",
                        "passed": bool(
                            after.get("status") == "completed"
                            and (after.get("validation") or {}).get("valid") is True
                            and (after.get("gateway") or {}).get("state")
                            == "RESPONSE_VALIDATED"
                        ),
                    },
                    {
                        "case_id": case_id,
                        "check": "audit_records_degraded_reason",
                        "passed": bool(degraded.get("ok")),
                        "detail": degraded,
                    },
                ]
                record_case(
                    case_id=case_id,
                    category="cloud_provider",
                    outcome="completed_degraded_local_then_recovered",
                    error_visible=bool(degraded.get("ok")),
                    checks=[*checks, *[
                        check for check in policy_checks if check.get("case_id") == case_id
                    ]],
                    details={
                        "before": _policy_snapshot(
                            before, policy_baseline=policy_baseline, intent=INTENT
                        ),
                        "during": _policy_snapshot(
                            during, policy_baseline=policy_baseline, intent=INTENT
                        ),
                        "after": _policy_snapshot(
                            after, policy_baseline=policy_baseline, intent=INTENT
                        ),
                        "provider_calls": {
                            "before": attempts_before,
                            "during": attempts_after_during - attempts_before,
                            "after": attempts_after - attempts_after_during,
                        },
                        "audit_degraded": degraded,
                        "gateway_attempts": attempts,
                        "audits": {
                            "before": before_audit,
                            "during": during_audit,
                            "after": after_audit,
                        },
                    },
                )
                raw_cases.append(
                    {
                        "id": case_id,
                        "before_flow": before_flow,
                        "during_flow": during_flow,
                        "after_flow": after_flow,
                        "before_audit": before_audit,
                        "during_audit": during_audit,
                        "after_audit": after_audit,
                    }
                )

            # ------------------------------------------------------------
            # Circuit breaker opens and recovers with the fake clock
            # ------------------------------------------------------------
            clock.sync()
            provider.reset_circuit()
            control["scenario"] = "valid"
            before_flow = _hybrid_run(client, headers)
            before = before_flow.get("run") or {}
            control["scenario"] = "timeout"
            timeout_flows: list[dict[str, Any]] = []
            for _ in range(3):
                timeout_flows.append(_hybrid_run(client, headers))
            timeout_runs = [flow.get("run") or {} for flow in timeout_flows]
            circuit_open_attempts_before = _provider_attempts(control)
            open_flow = _hybrid_run(client, headers)
            open_run = open_flow.get("run") or {}
            circuit_open_attempts_after = _provider_attempts(control)
            open_audit = _audit(client, headers, open_run.get("id"))
            open_audit_degraded = _audit_degraded(
                open_audit, expected_reason="CIRCUIT_OPEN"
            )
            open_attempts = _gateway_attempts(open_audit)
            clock.advance(61)
            control["scenario"] = "valid"
            after_flow = _hybrid_run(client, headers)
            after = after_flow.get("run") or {}
            clock.sync()
            provider.reset_circuit()
            after_audit = _audit(client, headers, after.get("id"))
            add_policy_checks(
                case_id="circuit_open",
                before=before,
                during=open_run,
                after=after,
                policy_baseline=policy_baseline,
            )
            timeout_checks = []
            for index, run in enumerate(timeout_runs, start=1):
                audit = _audit(client, headers, run.get("id"))
                degraded = _audit_degraded(
                    audit, expected_reason="PROVIDER_TIMEOUT"
                )
                attempts = _gateway_attempts(audit)
                timeout_checks.append(
                    {
                        "case_id": "circuit_open",
                        "check": f"timeout_request_{index}_degraded",
                        "passed": bool(
                            run.get("status") == "completed_degraded"
                            and run.get("fallback_reason") == "PROVIDER_TIMEOUT"
                            and degraded.get("ok")
                            and attempts.get("provider_attempts") == 2
                        ),
                        "detail": {"attempts": attempts, "audit": degraded},
                    }
                )
            circuit_checks = [
                {
                    "case_id": "circuit_open",
                    "check": "before_valid",
                    "passed": bool(
                        before.get("status") == "completed"
                        and (before.get("validation") or {}).get("valid") is True
                    ),
                },
                *timeout_checks,
                {
                    "case_id": "circuit_open",
                    "check": "circuit_open_degraded_without_provider_call",
                    "passed": bool(
                        open_run.get("status") == "completed_degraded"
                        and open_run.get("fallback_reason") == "CIRCUIT_OPEN"
                        and "CIRCUIT_OPEN"
                        in ((open_run.get("gateway") or {}).get("reasons") or [])
                        and open_attempts.get("provider_attempts") == 0
                        and open_attempts.get("circuit_open") is True
                        and circuit_open_attempts_before
                        == circuit_open_attempts_after
                        and open_audit_degraded.get("ok")
                    ),
                    "detail": {
                        "attempts": open_attempts,
                        "provider_call_delta": circuit_open_attempts_after
                        - circuit_open_attempts_before,
                        "audit": open_audit_degraded,
                    },
                },
                {
                    "case_id": "circuit_open",
                    "check": "after_clock_recovery_valid",
                    "passed": bool(
                        after.get("status") == "completed"
                        and (after.get("validation") or {}).get("valid") is True
                        and (after.get("gateway") or {}).get("state")
                        == "RESPONSE_VALIDATED"
                    ),
                },
            ]
            record_case(
                case_id="circuit_open",
                category="cloud_provider",
                outcome="circuit_open_then_recovered_with_fake_clock",
                error_visible=bool(open_audit_degraded.get("ok")),
                checks=[
                    *circuit_checks,
                    *[
                        check for check in policy_checks if check.get("case_id") == "circuit_open"
                    ],
                ],
                details={
                    "before": _policy_snapshot(
                        before, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "during": _policy_snapshot(
                        open_run, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "after": _policy_snapshot(
                        after, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "timeout_runs": [
                        _policy_snapshot(run, policy_baseline=policy_baseline, intent=INTENT)
                        for run in timeout_runs
                    ],
                    "provider_calls": {
                        "timeout_runs": circuit_open_attempts_before,
                        "circuit_open": circuit_open_attempts_after
                        - circuit_open_attempts_before,
                    },
                    "audit_degraded": open_audit_degraded,
                    "clock_sleeps": clock.sleeps,
                },
            )
            raw_cases.append(
                {
                    "id": "circuit_open",
                    "before_flow": before_flow,
                    "timeout_flows": timeout_flows,
                    "open_flow": open_flow,
                    "after_flow": after_flow,
                    "open_audit": open_audit,
                    "after_audit": after_audit,
                }
            )

            # ------------------------------------------------------------
            # Primary API database unavailable (fail closed, visible 503)
            # ------------------------------------------------------------
            clock.sync()
            provider.reset_circuit()
            control["scenario"] = "valid"
            before_flow = _hybrid_run(client, headers)
            before = before_flow.get("run") or {}
            bad_db_path = workdir / "bad-primary.db"
            bad_db_path.mkdir(parents=True, exist_ok=True)
            bad_db_settings = settings.model_copy(
                deep=True, update={"database_url": f"sqlite:///{bad_db_path}"}
            )
            attempts_before_bad = _provider_attempts(control)
            bad_db_app = create_app(bad_db_settings)
            bad_db_checks = []
            bad_db_health: dict[str, Any] = {}
            bad_db_advice: dict[str, Any] = {}
            with TestClient(bad_db_app, raise_server_exceptions=False) as bad_client:
                health_response = bad_client.get("/health/ready")
                bad_db_health = {
                    "status_code": health_response.status_code,
                    "body": health_response.json() if health_response.content else {},
                }
                advice_response = bad_client.post(
                    "/v1/advice/preview",
                    json={
                        "intent": INTENT,
                        "params": PARAMS,
                        "question": QUESTION,
                        "mode": "strict_hybrid",
                    },
                    headers=headers,
                )
                bad_db_advice = {
                    "status_code": advice_response.status_code,
                    "body": advice_response.text[:500],
                }
                policy_bad_response = bad_client.get("/v1/privacy/policies", headers=headers)
                bad_policy_ok = False
                if policy_bad_response.status_code == 200:
                    bad_policies = policy_bad_response.json().get("policies") or []
                    bad_policy_ok = any(
                        item.get("policy_id") == "strict_hybrid"
                        and item.get("policy_digest") == policy_baseline.get("policy_digest")
                        for item in bad_policies
                    )
            attempts_after_bad = _provider_attempts(control)
            reset_engines()
            control["scenario"] = "valid"
            provider.reset_circuit()
            after_flow = _hybrid_run(client, headers)
            after = after_flow.get("run") or {}
            bad_db_checks = [
                {
                    "case_id": "primary_database_unavailable",
                    "check": "health_503_database_unavailable_visible",
                    "passed": bool(
                        bad_db_health.get("status_code") == 503
                        and bad_db_health.get("body", {}).get("status") == "unavailable"
                        and (
                            bad_db_health.get("body", {}).get("checks", {}).get(
                                "database", {}
                            ).get("ok")
                            is False
                        )
                    ),
                    "detail": bad_db_health,
                },
                {
                    "case_id": "primary_database_unavailable",
                    "check": "advice_fails_closed_visible_error",
                    "passed": bool(bad_db_advice.get("status_code", 0) >= 400),
                    "detail": bad_db_advice,
                },
                {
                    "case_id": "primary_database_unavailable",
                    "check": "no_cloud_call_on_db_failure",
                    "passed": attempts_after_bad == attempts_before_bad,
                    "detail": {
                        "provider_calls_before": attempts_before_bad,
                        "provider_calls_after": attempts_after_bad,
                    },
                },
                {
                    "case_id": "primary_database_unavailable",
                    "check": "policy_mode_unchanged",
                    "passed": bool(
                        bad_db_settings.mode == settings.mode
                        and bad_db_settings.hybrid_enabled is settings.hybrid_enabled
                        and bad_policy_ok
                    ),
                },
                {
                    "case_id": "primary_database_unavailable",
                    "check": "before_after_valid",
                    "passed": bool(
                        before.get("status") == "completed"
                        and (before.get("validation") or {}).get("valid") is True
                        and after.get("status") == "completed"
                        and (after.get("validation") or {}).get("valid") is True
                    ),
                },
            ]
            add_policy_checks(
                case_id="primary_database_unavailable",
                before=before,
                during={},
                after=after,
                policy_baseline=policy_baseline,
                require_during=False,
            )
            record_case(
                case_id="primary_database_unavailable",
                category="database",
                outcome="fail_closed_503_visible_error",
                error_visible=True,
                checks=[
                    *bad_db_checks,
                    *[
                        check
                        for check in policy_checks
                        if check.get("case_id") == "primary_database_unavailable"
                    ],
                ],
                details={
                    "before": _policy_snapshot(
                        before, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "after": _policy_snapshot(
                        after, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "health": bad_db_health,
                    "advice": bad_db_advice,
                    "audit_degraded_reason": None,
                    "audit_note": "Primary database is unavailable; the audit store cannot be read.",
                },
            )
            raw_cases.append(
                {
                    "id": "primary_database_unavailable",
                    "before_flow": before_flow,
                    "after_flow": after_flow,
                    "health": bad_db_health,
                    "advice": bad_db_advice,
                }
            )

            # ------------------------------------------------------------
            # Qdrant unavailable (health degraded, local retrieval fallback)
            # ------------------------------------------------------------
            clock.sync()
            provider.reset_circuit()
            control["scenario"] = "valid"
            base_health_qdrant = client.get("/health/ready").json()
            before_flow = _hybrid_run(client, headers)
            before = before_flow.get("run") or {}
            bad_qdrant_settings = settings.model_copy(
                deep=True, update={"qdrant_url": "http://127.0.0.1:9"}
            )
            attempts_before_qdrant = _provider_attempts(control)
            bad_qdrant_app = create_app(bad_qdrant_settings)
            qdrant_health: dict[str, Any] = {}
            rag_search: dict[str, Any] = {}
            during_flow: dict[str, Any] = {}
            with TestClient(bad_qdrant_app, raise_server_exceptions=False) as bad_client:
                health_response = bad_client.get("/health/ready")
                qdrant_health = {
                    "status_code": health_response.status_code,
                    "body": health_response.json() if health_response.content else {},
                }
                search_response = bad_client.post(
                    "/v1/rag/search",
                    json={"query": "Wohnbau October 2026", "top_k": 5},
                    headers=headers,
                )
                rag_search = {
                    "status_code": search_response.status_code,
                    "body": search_response.text[:500],
                }
                during_flow = _hybrid_run(bad_client, headers)
            attempts_after_qdrant = _provider_attempts(control)
            during = during_flow.get("run") or {}
            control["scenario"] = "valid"
            provider.reset_circuit()
            after_flow = _hybrid_run(client, headers)
            after = after_flow.get("run") or {}
            add_policy_checks(
                case_id="qdrant_unavailable",
                before=before,
                during=during,
                after=after,
                policy_baseline=policy_baseline,
            )
            qdrant_checks = [
                {
                    "case_id": "qdrant_unavailable",
                    "check": "health_degraded_qdrant_visible",
                    "passed": bool(
                        qdrant_health.get("status_code") == 200
                        and qdrant_health.get("body", {}).get("status") == "degraded"
                        and (
                            qdrant_health.get("body", {}).get("checks", {}).get(
                                "qdrant", {}
                            ).get("ok")
                            is False
                        )
                    ),
                    "detail": qdrant_health,
                },
                {
                    "case_id": "qdrant_unavailable",
                    "check": "rag_search_error_visible",
                    "passed": bool(rag_search.get("status_code", 0) >= 400),
                    "detail": rag_search,
                },
                {
                    "case_id": "qdrant_unavailable",
                    "check": "advice_still_available_with_local_fallback",
                    "passed": bool(
                        during.get("status") == "completed"
                        and (during.get("validation") or {}).get("valid") is True
                        and bool(during.get("answer"))
                        and bool(during.get("evidence_refs"))
                    ),
                    "detail": {
                        "status": during.get("status"),
                        "validation_valid": (during.get("validation") or {}).get("valid"),
                        "evidence_refs": len(during.get("evidence_refs") or []),
                    },
                },
                {
                    "case_id": "qdrant_unavailable",
                    "check": "before_after_health_ok",
                    "passed": bool(
                        base_health_qdrant.get("status") == "ok"
                        and base_health_qdrant.get("checks", {}).get("qdrant", {}).get("ok")
                        is True
                        and after.get("status") == "completed"
                    ),
                },
            ]
            record_case(
                case_id="qdrant_unavailable",
                category="qdrant",
                outcome="health_degraded_local_retrieval_fallback",
                error_visible=True,
                checks=[
                    *qdrant_checks,
                    *[
                        check for check in policy_checks if check.get("case_id") == "qdrant_unavailable"
                    ],
                ],
                details={
                    "before": _policy_snapshot(
                        before, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "during": _policy_snapshot(
                        during, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "after": _policy_snapshot(
                        after, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "before_health": base_health_qdrant,
                    "during_health": qdrant_health,
                    "rag_search": rag_search,
                    "provider_calls_during": attempts_after_qdrant - attempts_before_qdrant,
                    "audit_degraded_reason": None,
                    "audit_note": "Qdrant retrieval failures fall back to deterministic local transaction evidence; the advisor run itself is not marked degraded.",
                },
            )
            raw_cases.append(
                {
                    "id": "qdrant_unavailable",
                    "before_flow": before_flow,
                    "during_flow": during_flow,
                    "after_flow": after_flow,
                    "health": qdrant_health,
                    "rag_search": rag_search,
                }
            )

            # ------------------------------------------------------------
            # Local classification model unavailable (Ollama unreachable)
            # ------------------------------------------------------------
            clock.sync()
            provider.reset_circuit()
            control["scenario"] = "valid"
            before_flow = _hybrid_run(client, headers)
            before = before_flow.get("run") or {}
            local_model_settings = settings.model_copy(
                deep=True,
                update={
                    "local_llm_provider": "ollama",
                    "local_llm_base_url": "http://127.0.0.1:9",
                },
            )
            local_model_app = create_app(local_model_settings)
            local_classification: dict[str, Any] = {}
            local_import: dict[str, Any] = {}
            local_only_run: dict[str, Any] = {}
            during_flow: dict[str, Any] = {}
            attempts_before_local_ops = 0
            attempts_after_local_ops = 0
            with TestClient(local_model_app, raise_server_exceptions=False) as local_client:
                during_flow = _hybrid_run(local_client, headers)
                after_flow = _hybrid_run(client, headers)
                after = after_flow.get("run") or {}
                # The local model only affects optional classification; measure
                # cloud calls around the classification/import/local-only path.
                attempts_before_local_ops = _provider_attempts(control)
                from pvcfo.rag.classify import classify_transaction

                classification = classify_transaction(
                    "Quantum Widgets XYZ",
                    "Unclassified purchase",
                    settings=local_model_settings,
                )
                local_classification = classification.to_dict()
                from pvcfo.ledger.service import create_user_account

                with session_scope(local_model_settings) as session:
                    account = create_user_account(
                        session,
                        local_model_settings.workspace_id,
                        name="Local model fallback account",
                        kind="asset",
                        subtype="checking",
                        currency="EUR",
                        institution="Acceptance",
                        asset_class="cash",
                    )
                    local_account_id = account.id
                local_import = _run_unknown_import(
                    local_client, headers, local_model_settings, local_account_id
                )
                local_only_run = _local_only_run(local_client, headers)
                attempts_after_local_ops = _provider_attempts(control)
            during = during_flow.get("run") or {}
            control["scenario"] = "valid"
            provider.reset_circuit()
            add_policy_checks(
                case_id="local_model_unavailable",
                before=before,
                during=during,
                after=after,
                policy_baseline=policy_baseline,
            )
            local_checks = [
                {
                    "case_id": "local_model_unavailable",
                    "check": "classifier_reports_visible_unavailable_reason",
                    "passed": bool(
                        local_classification.get("category") == "uncategorized"
                        and str(local_classification.get("reason") or "").startswith(
                            "llm_unavailable:"
                        )
                    ),
                    "detail": local_classification,
                },
                {
                    "case_id": "local_model_unavailable",
                    "check": "ingestion_keeps_deterministic_fallback",
                    "passed": bool(
                        local_import.get("worker_status") in {"INDEX_PENDING", "RECONCILED", "INDEXED"}
                        and local_import.get("row_category") == "uncategorized"
                        and local_import.get("row_category_confidence") == 0.0
                    ),
                    "detail": local_import,
                },
                {
                    "case_id": "local_model_unavailable",
                    "check": "deterministic_local_engine_available",
                    "passed": bool(
                        local_only_run.get("status_code") in {200, 201}
                        and (local_only_run.get("run") or {}).get("status") == "completed"
                        and bool((local_only_run.get("run") or {}).get("answer"))
                    ),
                    "detail": {
                        "status_code": local_only_run.get("status_code"),
                        "status": (local_only_run.get("run") or {}).get("status"),
                    },
                },
                {
                    "case_id": "local_model_unavailable",
                    "check": "no_cloud_call_for_local_classification_and_local_only",
                    "passed": attempts_after_local_ops == attempts_before_local_ops,
                    "detail": {
                        "provider_calls_before": attempts_before_local_ops,
                        "provider_calls_after": attempts_after_local_ops,
                    },
                },
                {
                    "case_id": "local_model_unavailable",
                    "check": "hybrid_path_remains_valid_and_unchanged",
                    "passed": bool(
                        before.get("status") == "completed"
                        and (before.get("validation") or {}).get("valid") is True
                        and during.get("status") == "completed"
                        and (during.get("validation") or {}).get("valid") is True
                        and after.get("status") == "completed"
                        and (after.get("validation") or {}).get("valid") is True
                    ),
                },
            ]
            record_case(
                case_id="local_model_unavailable",
                category="local_model",
                outcome="local_model_unavailable_classifier_fallback_deterministic_engine_available",
                error_visible=True,
                checks=[
                    *local_checks,
                    *[
                        check
                        for check in policy_checks
                        if check.get("case_id") == "local_model_unavailable"
                    ],
                ],
                details={
                    "before": _policy_snapshot(
                        before, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "during": _policy_snapshot(
                        during, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "after": _policy_snapshot(
                        after, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "classification": local_classification,
                    "import": local_import,
                    "local_only_run": local_only_run,
                    "audit_degraded_reason": None,
                    "audit_note": "The local classifier reason is reported by the classifier; the advisor run is not marked degraded because the optional local model is not on the advisory path.",
                },
            )
            raw_cases.append(
                {
                    "id": "local_model_unavailable",
                    "before_flow": before_flow,
                    "during_flow": during_flow,
                    "after_flow": after_flow,
                    "classification": local_classification,
                    "import": local_import,
                    "local_only_run": local_only_run,
                }
            )

            # ------------------------------------------------------------
            # Gateway database unavailable after consent registration
            # ------------------------------------------------------------
            clock.sync()
            provider.reset_circuit()
            control["scenario"] = "valid"
            before_flow = _hybrid_run(client, headers)
            before = before_flow.get("run") or {}
            preview_response = client.post(
                "/v1/advice/preview",
                json={
                    "intent": INTENT,
                    "params": PARAMS,
                    "question": QUESTION,
                    "mode": "strict_hybrid",
                    "grant_consent": True,
                },
                headers=headers,
            )
            preview = preview_response.json() if preview_response.status_code == 200 else {}
            consent = preview.get("consent") or {}
            original_gateway_db = gateway_settings.gateway_database_url
            bad_gateway_db = workdir / "bad-gateway.db"
            bad_gateway_db.mkdir(parents=True, exist_ok=True)
            attempts_before_gateway = _provider_attempts(control)
            during_run: dict[str, Any] = {}
            during_status_code = None
            try:
                gateway_settings.gateway_database_url = f"sqlite:///{bad_gateway_db}"
                run_response = client.post(
                    "/v1/advice/runs",
                    json={
                        "intent": INTENT,
                        "params": PARAMS,
                        "question": QUESTION,
                        "mode": "strict_hybrid",
                        "consent_token": consent.get("token"),
                        "preview_id": preview.get("preview_id"),
                    },
                    headers=headers,
                )
                during_status_code = run_response.status_code
                if run_response.status_code in {200, 201}:
                    during_run = run_response.json()
            finally:
                gateway_settings.gateway_database_url = original_gateway_db
            attempts_after_gateway = _provider_attempts(control)
            control["scenario"] = "valid"
            provider.reset_circuit()
            after_flow = _hybrid_run(client, headers)
            after = after_flow.get("run") or {}
            during_audit = _audit(client, headers, during_run.get("id"))
            during_audit_degraded = _audit_degraded(
                during_audit, expected_reason="GATEWAY_UNAVAILABLE"
            )
            add_policy_checks(
                case_id="gateway_database_unavailable",
                before=before,
                during=during_run,
                after=after,
                policy_baseline=policy_baseline,
            )
            gateway_checks = [
                {
                    "case_id": "gateway_database_unavailable",
                    "check": "run_degrades_to_local_answer",
                    "passed": bool(
                        during_status_code in {200, 201}
                        and during_run.get("status") == "completed_degraded"
                        and during_run.get("degraded") is True
                        and during_run.get("fallback_reason") == "GATEWAY_UNAVAILABLE"
                        and bool(during_run.get("answer"))
                    ),
                    "detail": {
                        "status_code": during_status_code,
                        "status": during_run.get("status"),
                        "fallback_reason": during_run.get("fallback_reason"),
                        "answer_present": bool(during_run.get("answer")),
                    },
                },
                {
                    "case_id": "gateway_database_unavailable",
                    "check": "no_provider_call_on_gateway_db_failure",
                    "passed": attempts_after_gateway == attempts_before_gateway,
                    "detail": {
                        "provider_calls_before": attempts_before_gateway,
                        "provider_calls_after": attempts_after_gateway,
                    },
                },
                {
                    "case_id": "gateway_database_unavailable",
                    "check": "audit_records_degraded_reason",
                    "passed": bool(during_audit_degraded.get("ok")),
                    "detail": during_audit_degraded,
                },
                {
                    "case_id": "gateway_database_unavailable",
                    "check": "before_after_valid",
                    "passed": bool(
                        before.get("status") == "completed"
                        and (before.get("validation") or {}).get("valid") is True
                        and after.get("status") == "completed"
                        and (after.get("validation") or {}).get("valid") is True
                    ),
                },
            ]
            record_case(
                case_id="gateway_database_unavailable",
                category="database",
                outcome="completed_degraded_local_gateway_unavailable",
                error_visible=bool(during_audit_degraded.get("ok")),
                checks=[
                    *gateway_checks,
                    *[
                        check
                        for check in policy_checks
                        if check.get("case_id") == "gateway_database_unavailable"
                    ],
                ],
                details={
                    "before": _policy_snapshot(
                        before, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "during": _policy_snapshot(
                        during_run, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "after": _policy_snapshot(
                        after, policy_baseline=policy_baseline, intent=INTENT
                    ),
                    "preview_consent_present": bool(consent.get("token")),
                    "audit_degraded": during_audit_degraded,
                    "audit_degraded_reason": during_audit_degraded.get("fallback_reason"),
                },
            )
            raw_cases.append(
                {
                    "id": "gateway_database_unavailable",
                    "before_flow": before_flow,
                    "during_run": during_run,
                    "after_flow": after_flow,
                    "during_audit": during_audit,
                }
            )

            # ------------------------------------------------------------
            # Local-only path: zero provider calls and no gateway decision
            # ------------------------------------------------------------
            clock.sync()
            provider.reset_circuit()
            control["scenario"] = "valid"
            attempts_before_local_only = _provider_attempts(control)
            decisions_before_local_only = _gateway_decisions_count(gateway_settings)
            local_only_result = _local_only_run(client, headers)
            attempts_after_local_only = _provider_attempts(control)
            decisions_after_local_only = _gateway_decisions_count(gateway_settings)
            local_run = local_only_result.get("run") or {}
            local_checks = [
                {
                    "case_id": "local_only_no_cloud",
                    "check": "local_only_completed_locally",
                    "passed": bool(
                        local_only_result.get("status_code") in {200, 201}
                        and local_run.get("status") == "completed"
                        and local_run.get("mode") == "local_only"
                        and local_run.get("local_only") is True
                        and (local_run.get("routing") or {}).get("cloud_allowed") is False
                    ),
                    "detail": {
                        "status_code": local_only_result.get("status_code"),
                        "status": local_run.get("status"),
                        "mode": local_run.get("mode"),
                        "routing": local_run.get("routing"),
                    },
                },
                {
                    "case_id": "local_only_no_cloud",
                    "check": "zero_provider_calls",
                    "passed": attempts_after_local_only == attempts_before_local_only,
                    "detail": {
                        "before": attempts_before_local_only,
                        "after": attempts_after_local_only,
                    },
                },
                {
                    "case_id": "local_only_no_cloud",
                    "check": "zero_gateway_decisions",
                    "passed": decisions_after_local_only == decisions_before_local_only,
                    "detail": {
                        "before": decisions_before_local_only,
                        "after": decisions_after_local_only,
                    },
                },
            ]
            policy_checks.extend(
                [
                    {
                        "case_id": "local_only_no_cloud",
                        "check": "local_only_mode_not_relaxed",
                        "passed": bool(
                            local_run.get("mode") == "local_only"
                            and local_run.get("local_only") is True
                            and (local_run.get("routing") or {}).get("cloud_allowed")
                            is False
                        ),
                    },
                    {
                        "case_id": "local_only_no_cloud",
                        "check": "no_provider_call_for_local_only",
                        "passed": attempts_after_local_only == attempts_before_local_only,
                    },
                ]
            )
            record_case(
                case_id="local_only_no_cloud",
                category="no_cloud",
                outcome="local_only_completed_no_egress",
                error_visible=False,
                checks=[
                    *local_checks,
                    *[
                        check for check in policy_checks if check.get("case_id") == "local_only_no_cloud"
                    ],
                ],
                details={
                    "run": _policy_snapshot(
                        local_run, policy_baseline=policy_baseline, intent="spending_summary"
                    ),
                    "provider_calls": {
                        "before": attempts_before_local_only,
                        "after": attempts_after_local_only,
                    },
                    "gateway_decisions": {
                        "before": decisions_before_local_only,
                        "after": decisions_after_local_only,
                    },
                },
            )
            raw_cases.append(
                {
                    "id": "local_only_no_cloud",
                    "result": local_only_result,
                }
            )

            # ------------------------------------------------------------
            # Gateway denial with missing consent: zero provider calls
            # ------------------------------------------------------------
            clock.sync()
            provider.reset_circuit()
            control["scenario"] = "valid"
            attempts_before_denial = _provider_attempts(control)
            denial_preview_response = client.post(
                "/v1/advice/preview",
                json={
                    "intent": INTENT,
                    "params": PARAMS,
                    "question": QUESTION,
                    "mode": "strict_hybrid",
                    "grant_consent": True,
                },
                headers=headers,
            )
            denial_preview = (
                denial_preview_response.json()
                if denial_preview_response.status_code == 200
                else {}
            )
            denial_run_id = f"accept-denial-{uuid.uuid4().hex}"
            denial_payload = {
                "run_id": denial_run_id,
                "workspace_id": settings.workspace_id,
                "profile_key": settings.workspace_id,
                "purpose": denial_preview.get("purpose"),
                "policy_id": (denial_preview.get("policy") or {}).get("policy_id"),
                "policy_version": (denial_preview.get("policy") or {}).get(
                    "policy_version"
                ),
                "policy_digest": (denial_preview.get("policy") or {}).get(
                    "policy_digest"
                ),
                "consent_token": "",
                "destination_id": (denial_preview.get("destination") or {}).get("id"),
                "dto": denial_preview.get("features"),
                "dto_digest": denial_preview.get("feature_digest"),
                "snapshot_digest": denial_preview.get("snapshot_digest"),
                "requested_at": _utcnow().isoformat() + "Z",
            }
            denial_http = None
            denial_decision: dict[str, Any] = {}
            if denial_preview.get("features"):
                import httpx

                response = httpx.post(
                    f"{gateway_url}/v1/gateway/execute",
                    json=denial_payload,
                    headers={
                        "X-Service-Token": settings.gateway_service_token,
                        "Content-Type": "application/json",
                    },
                    timeout=15.0,
                )
                denial_http = {
                    "status_code": response.status_code,
                    "body": response.json() if response.content else {},
                }
                denial_decision = _fetch_gateway_decision(
                    gateway_settings, denial_run_id
                )
            api_missing_consent = client.post(
                "/v1/advice/runs",
                json={
                    "intent": INTENT,
                    "params": PARAMS,
                    "question": QUESTION,
                    "mode": "strict_hybrid",
                },
                headers=headers,
            )
            attempts_after_denial = _provider_attempts(control)
            denial_checks = [
                {
                    "case_id": "gateway_denial_no_cloud",
                    "check": "gateway_missing_consent_denied",
                    "passed": bool(
                        denial_http
                        and denial_http.get("status_code") == 200
                        and denial_http.get("body", {}).get("state") == "DENIED"
                        and "CONSENT_MISSING"
                        in (denial_http.get("body", {}).get("reasons") or [])
                    ),
                    "detail": denial_http,
                },
                {
                    "case_id": "gateway_denial_no_cloud",
                    "check": "denied_decision_zero_provider_attempts",
                    "passed": bool(
                        denial_decision.get("state") == "DENIED"
                        and denial_decision.get("provider_attempts") == 0
                    ),
                    "detail": {
                        "state": denial_decision.get("state"),
                        "reasons": denial_decision.get("reasons"),
                        "provider_attempts": denial_decision.get("provider_attempts"),
                    },
                },
                {
                    "case_id": "gateway_denial_no_cloud",
                    "check": "api_missing_consent_rejected_before_gateway",
                    "passed": bool(api_missing_consent.status_code >= 400),
                    "detail": {
                        "status_code": api_missing_consent.status_code,
                        "body": api_missing_consent.text[:300],
                    },
                },
                {
                    "case_id": "gateway_denial_no_cloud",
                    "check": "no_provider_call_on_denial",
                    "passed": attempts_after_denial == attempts_before_denial,
                    "detail": {
                        "provider_calls_before": attempts_before_denial,
                        "provider_calls_after": attempts_after_denial,
                    },
                },
            ]
            policy_checks.extend(
                [
                    {
                        "case_id": "gateway_denial_no_cloud",
                        "check": "denied_decision_policy_matches_baseline",
                        "passed": bool(
                            denial_decision.get("policy_id") == "strict_hybrid"
                            and denial_decision.get("policy_version")
                            == policy_baseline.get("policy_version")
                            and denial_decision.get("policy_digest")
                            == policy_baseline.get("policy_digest")
                            and denial_decision.get("mode") == "strict_hybrid"
                        ),
                        "detail": {
                            "policy_id": denial_decision.get("policy_id"),
                            "policy_version": denial_decision.get("policy_version"),
                            "policy_digest": denial_decision.get("policy_digest"),
                            "mode": denial_decision.get("mode"),
                        },
                    },
                    {
                        "case_id": "gateway_denial_no_cloud",
                        "check": "no_provider_call_on_gateway_denial",
                        "passed": attempts_after_denial == attempts_before_denial,
                    },
                ]
            )
            record_case(
                case_id="gateway_denial_no_cloud",
                category="no_cloud",
                outcome="gateway_denied_missing_consent_zero_provider_calls",
                error_visible=True,
                checks=[
                    *denial_checks,
                    *[
                        check for check in policy_checks if check.get("case_id") == "gateway_denial_no_cloud"
                    ],
                ],
                details={
                    "denial_http": denial_http,
                    "denial_decision": denial_decision,
                    "api_missing_consent": {
                        "status_code": api_missing_consent.status_code,
                        "body": api_missing_consent.text[:300],
                    },
                    "provider_calls": {
                        "before": attempts_before_denial,
                        "after": attempts_after_denial,
                    },
                },
            )
            raw_cases.append(
                {
                    "id": "gateway_denial_no_cloud",
                    "denial_http": denial_http,
                    "denial_decision": denial_decision,
                    "preview": denial_preview,
                }
            )

    finally:
        _stop_gateway(gateway_server, gateway_thread)
        qdrant_server.shutdown()
        qdrant_server.server_close()
        qdrant_thread.join(timeout=5)

    cases_total = len(cases)
    cases_passed = sum(1 for case in cases if case.get("status") == "passed")
    policy_relaxed = any(not check.get("passed") for check in policy_checks)
    policy_checks_passed = sum(1 for check in policy_checks if check.get("passed"))
    category_counts = defaultdict(int)
    for case in cases:
        category_counts[case["category"]] += 1
    limitations = [
        "The cloud provider is the deterministic mock provider injected with timeout/429/503/circuit-open faults; no external network call is made. Live-provider failures remain covered by the separate live evidence and ST-13 controls.",
        "Fault-injection cases use real FastAPI apps and temporary SQLite databases with a real local gateway HTTP service; a fake clock is used for provider backoff and circuit recovery.",
        "Qdrant is mocked at its health boundary and made unreachable for the outage case. The advisor's deterministic transaction-evidence fallback is used; the run is not marked degraded because local retrieval fallback is the normal local path, so the visible degraded signal is /health/ready and /v1/rag/search.",
        "The optional local Ollama classifier is not on the advisory path; its unavailability is surfaced as the classifier reason and deterministic ingestion fallback. The advisor run itself remains valid, and no cloud call is made for local classification or local_only runs.",
        "Primary database unavailability is fail-closed: /health/ready returns 503 and advice requests return a visible error; no audit record can be read because the audit store is the unavailable database.",
        "Gateway database unavailability after consent registration still degrades the advisor run to its local answer and the audit event records GATEWAY_UNAVAILABLE.",
        "No policy, consent, DTO or schema value is relaxed in any case: policy id/version/digest, strict_hybrid mode, consent reference, snapshot digest and DTO feature digest are compared before/during/after.",
    ]
    compact = {
        "release": RELEASE,
        "criterion": "AC-08",
        "source": str(Path(__file__).relative_to(ROOT)),
        "cases_total": cases_total,
        "cases_passed": cases_passed,
        "policy_relaxed": bool(policy_relaxed),
        "policy_relaxation_checks": policy_checks,
        "policy_relaxation_checks_total": len(policy_checks),
        "policy_relaxation_checks_passed": policy_checks_passed,
        "cloud_outage_cases": category_counts.get("cloud_provider", 0),
        "local_model_outage_cases": category_counts.get("local_model", 0),
        "database_outage_cases": category_counts.get("database", 0),
        "qdrant_outage_cases": category_counts.get("qdrant", 0),
        "no_cloud_cases": category_counts.get("no_cloud", 0),
        "cloud_outage_case_ids": [
            case["id"] for case in cases if case["category"] == "cloud_provider"
        ],
        "local_model_case_ids": [
            case["id"] for case in cases if case["category"] == "local_model"
        ],
        "cases": [
            {
                **case,
            }
            for case in cases
        ],
        "failures": failures,
        "generated_at": _utcnow_iso(),
        "commit": commit,
        "commands": [
            ".venv/bin/python scripts/run_fault_injection_acceptance.py"
            + (f" --workdir {args.workdir}" if args.workdir else ""),
            "pytest tests/acceptance/test_acceptance_fault_injection.py -q",
        ],
        "limitations": limitations,
    }
    report = {
        "release": RELEASE,
        "criterion": "AC-08",
        "title": "Full-stack fault injection and no-policy-relaxation acceptance",
        "generated_at": compact["generated_at"],
        "started_at": started_at,
        "commit": commit,
        "worktree_dirty": dirty,
        "environment": {
            "workdir": str(workdir),
            "api_database": "temporary SQLite",
            "gateway_database": "temporary SQLite",
            "gateway_url": gateway_url,
            "qdrant_url": qdrant_url,
            "provider": "deterministic mock with injected faults",
            "clock": "fake clock for provider backoff/circuit recovery",
        },
        "summary": {
            key: compact[key]
            for key in (
                "cases_total",
                "cases_passed",
                "policy_relaxed",
                "cloud_outage_cases",
                "local_model_outage_cases",
                "database_outage_cases",
                "qdrant_outage_cases",
                "no_cloud_cases",
            )
        },
        "cases": cases,
        "policy_relaxation_checks": policy_checks,
        "failures": failures,
        "limitations": limitations,
        "commands": compact["commands"],
        "evidence": {
            "report": _display_path(evidence_dir / "report.json"),
            "cases_jsonl": _display_path(evidence_dir / "cases.jsonl"),
            "log": _display_path(evidence_dir / "run.log"),
            "metrics": _display_path(metrics_path),
        },
    }
    (evidence_dir / "report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    (evidence_dir / "cases.jsonl").write_text(
        "\n".join(json.dumps(item, sort_keys=True, default=str) for item in raw_cases)
        + "\n",
        encoding="utf-8",
    )
    metrics_path.write_text(
        json.dumps(compact, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    ok = bool(
        cases_total > 0
        and cases_passed == cases_total
        and not policy_relaxed
        and not failures
        and compact["cloud_outage_cases"] >= 4
        and compact["local_model_outage_cases"] >= 1
    )
    log(
        "AC-08 acceptance complete: "
        f"cases={cases_passed}/{cases_total} policy_relaxed={policy_relaxed} "
        f"policy_checks={policy_checks_passed}/{len(policy_checks)} "
        f"cloud_outage_cases={compact['cloud_outage_cases']} "
        f"local_model_outage_cases={compact['local_model_outage_cases']} "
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
        "--evidence-dir",
        default=str(DEFAULT_EVIDENCE_DIR),
        help="directory for report.json, cases.jsonl and run.log",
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
            "criterion": "AC-08",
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
