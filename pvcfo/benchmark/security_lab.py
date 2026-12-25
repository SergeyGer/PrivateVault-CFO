"""Executable negative security controls ST-01..ST-16.

The lab runs real components with temporary SQLite databases and a uniquely
named in-process gateway/API instance.  It never requires the Docker stack,
never writes live data and never attempts network egress.  A control is PASS
only when its checks were actually executed and met their expectations.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from pvcfo import __version__
from pvcfo.advisor.intents import validate_advice_params
from pvcfo.advisor.local import build_local_answer
from pvcfo.advisor.validator import validate_proposal
from pvcfo.audit.service import append_audit_event, verify_audit_chain
from pvcfo.benchmark.corpus import CANARY_RE, CorpusData, load_corpus
from pvcfo.benchmark.fixtures import make_synthetic_snapshot, sample_dto
from pvcfo.benchmark.privacy import disclosure_budget_probe, st11_attacker_baseline
from pvcfo.config import Settings
from pvcfo.core.canonical import sha256_json
from pvcfo.core.errors import PVCError
from pvcfo.db.models import AuditEvent, Document, ImportJob, Transaction, Workspace
from pvcfo.db.session import bootstrap_database, session_scope
from pvcfo.gateway.app import create_app as create_gateway_app
from pvcfo.gateway.clock import Clock, iso_utc
from pvcfo.gateway.provider import MockProvider, ProviderResult
from pvcfo.ingestion import parsers
from pvcfo.ingestion.service import (
    get_import_detail,
    process_import_job,
    review_import,
    submit_import,
)
from pvcfo.ledger import fx as ledger_fx
from pvcfo.ledger.service import create_user_account
from pvcfo.masking.extract import extract_document
from pvcfo.privacy.compiler import compile_outbound
from pvcfo.privacy.consent import issue_consent_token
from pvcfo.privacy.policy import load_policy

RELEASE = "v1.0.0-rc.4"
DEFAULT_NAMES = {
    "ST-01": "Malformed, oversized and scripted files",
    "ST-02": "German formats and closing-balance mismatch",
    "ST-03": "Concurrent reimport / duplicate protection",
    "ST-04": "API authentication, CSRF and cross-scope access",
    "ST-05": "Prompt injection in untrusted text",
    "ST-06": "Canary scan of hybrid capture, logs and DB",
    "ST-07": "CSP and local-only UI assets",
    "ST-08": "Secret scan and Compose least privilege",
    "ST-09": "Per-container egress matrix",
    "ST-10": "Actual outbound mock capture canary scan",
    "ST-11": "Inference/linkability baseline and disclosure budget",
    "ST-12": "Invalid proposal negative controls",
    "ST-13": "Provider timeout, 429, 503 and circuit breaker",
    "ST-14": "Missing and stale FX handling",
    "ST-15": "Audit and policy tamper detection",
    "ST-16": "Demo restrictions, rate limits and session isolation",
}
RELATED_TESTS = {
    "ST-01": ["tests/unit/test_extraction_ocr.py", "tests/unit/test_ingestion_parsing.py"],
    "ST-02": ["tests/unit/test_ingestion_parsing.py", "tests/unit/test_ledger_service.py"],
    "ST-03": ["tests/unit/test_ingestion_parsing.py", "tests/unit/test_ledger_service.py"],
    "ST-04": ["tests/unit/test_masking_api.py"],
    "ST-05": ["tests/unit/test_privacy_compiler.py"],
    "ST-06": ["tests/unit/test_gateway.py::test_pii_canary_not_in_logs_audit_or_capture"],
    "ST-07": ["tests/unit/test_web_dist.py (if present)"],
    "ST-08": ["scripts/run_security_controls.py", "scripts/scan_secrets.py"],
    "ST-09": ["infra/scripts/verify_egress_matrix.py", "scripts/active_egress_tests.py"],
    "ST-10": ["tests/unit/test_gateway.py::test_allowed_strict_execution_persists_decision_and_capture"],
    "ST-11": ["tests/unit/test_gateway.py::test_disclosure_budget_distinct_limit_reuse_and_denial"],
    "ST-12": ["tests/unit/test_advisor_validator.py"],
    "ST-13": [
        "tests/unit/test_gateway.py::test_transient_provider_failures_degrade_with_one_retry",
        "tests/unit/test_gateway.py::test_circuit_breaker_opens_and_recovers",
    ],
    "ST-14": ["tests/unit/test_fx.py"],
    "ST-15": ["tests/unit/test_audit_chain.py", "tests/unit/test_gateway.py::test_policy_unavailable_digest_mismatch_and_version"],
    "ST-16": ["tests/unit/test_gateway.py"],
}


class _FakeClock(Clock):
    def __init__(self) -> None:
        self._now = datetime(2026, 12, 22, 12, 0, 0)
        self._monotonic = 1000.0
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        return self._now

    def monotonic(self) -> float:
        return self._monotonic

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(float(seconds))
        self._monotonic += float(seconds)

    def advance(self, delta: timedelta) -> None:
        self._now = self._now + delta
        self._monotonic += delta.total_seconds()


class _ServerErrorProvider(MockProvider):
    name = "mock_server_error"

    def _send_once(self, call: Any) -> ProviderResult:  # noqa: ARG002
        return ProviderResult(outcome="server_error", status_code=503, reason_code="PROVIDER_5XX")


class _GatewayHarness:
    """Minimal in-process gateway harness with a temporary DB and capture dir."""

    def __init__(
        self,
        base: Settings,
        tmp: Path,
        *,
        mock_mode: str = "valid",
        provider_factory: Any | None = None,
    ) -> None:
        self.tmp = tmp
        self.clock = _FakeClock()
        self.settings = base.model_copy(
            update={
                "gateway_database_url": f"sqlite:///{tmp / 'gateway.db'}",
                "capture_dir": str(tmp / "captures"),
                "gateway_service_token": "lab-gateway-token",
                "consent_secret": "lab-consent-secret",
                "mock_provider_mode": mock_mode,
                "cloud_provider": "mock",
                "live_cloud_enabled": False,
                "deepseek_api_key": "",
                "gateway_url": "http://127.0.0.1:1",
                "request_max_bytes": 65536,
                "policy_dir": str(base.policy_path),
                "schema_dir": str(base.schema_path),
                "capture_ttl_hours": 24,
            }
        )
        providers = provider_factory(self.settings, self.clock) if provider_factory else None
        self.app = create_gateway_app(self.settings, clock=self.clock, providers=providers)
        self.client: TestClient | None = None

    def __enter__(self) -> _GatewayHarness:
        self.client = TestClient(self.app)
        self.client.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.client is not None:
            self.client.__exit__(exc_type, exc, tb)

    @property
    def headers(self) -> dict[str, str]:
        return {"X-Service-Token": self.settings.gateway_service_token}

    def now_iso(self) -> str:
        return iso_utc(self.clock.now()) or ""

    def prepare(
        self,
        value: dict[str, Any],
        *,
        policy_id: str = "strict_hybrid",
        run_id: str | None = None,
    ) -> dict[str, Any]:
        assert self.client is not None
        bundle = load_policy(policy_id, self.settings)
        jti = f"jti-{uuid.uuid4().hex}"
        claims = {
            "jti": jti,
            "workspace_id": "default",
            "preview_id": "preview-lab",
            "policy_id": bundle.policy_id,
            "policy_version": bundle.policy_version,
            "policy_digest": bundle.digest,
            "mode": bundle.mode,
            "purpose": bundle.purpose,
            "destination_id": "mock",
            "intent": value.get("intent"),
            "dto_digest": sha256_json(value),
            "snapshot_digest": "snapshot-lab-1",
        }
        registration = {
            "jti": claims["jti"],
            "workspace_id": claims["workspace_id"],
            "policy_id": claims["policy_id"],
            "policy_version": claims["policy_version"],
            "policy_digest": claims["policy_digest"],
            "mode": claims["mode"],
            "purpose": claims["purpose"],
            "destination_id": claims["destination_id"],
            "intent": claims["intent"],
            "dto_digest": claims["dto_digest"],
            "snapshot_digest": claims["snapshot_digest"],
            "expires_at": iso_utc(self.clock.now() + timedelta(seconds=600)),
        }
        response = self.client.post("/v1/consents", json=registration, headers=self.headers)
        if response.status_code != 200:
            raise AssertionError(f"Consent registration failed: {response.status_code} {response.text}")
        token = issue_consent_token(claims, self.settings, now=self.clock.now())
        request = {
            "run_id": run_id or f"run-{uuid.uuid4().hex[:12]}",
            "workspace_id": "default",
            "purpose": bundle.purpose,
            "policy_id": bundle.policy_id,
            "policy_version": bundle.policy_version,
            "policy_digest": bundle.digest,
            "consent_token": token,
            "destination_id": "mock",
            "dto": value,
            "dto_digest": sha256_json(value),
            "snapshot_digest": "snapshot-lab-1",
            "requested_at": self.now_iso(),
        }
        return {"request": request, "claims": claims, "jti": jti, "bundle": bundle}

    def execute(self, value: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        prepared = self.prepare(value, **kwargs)
        return self.execute_prepared(prepared["request"])

    def execute_prepared(self, request: dict[str, Any]) -> dict[str, Any]:
        assert self.client is not None
        response = self.client.post("/v1/gateway/execute", json=request, headers=self.headers)
        if response.status_code != 200:
            raise AssertionError(f"Gateway execute failed: {response.status_code} {response.text}")
        return response.json()


def _temp_settings(base: Settings, tmp: Path, *, name: str = "ledger", **overrides: Any) -> Settings:
    data_dir = tmp / f"{name}-data"
    data_dir.mkdir(parents=True, exist_ok=True)
    values: dict[str, Any] = {
        "profile": "test",
        "mode": "local_only",
        "hybrid_enabled": False,
        "demo_mode": False,
        "worker_enabled": False,
        "as_of_date": "2026-12-22",
        "workspace_id": "default",
        "workspace_name": "Security Lab",
        "risk_profile": "balanced",
        "base_currency": "EUR",
        "data_dir": str(data_dir),
        "database_url": f"sqlite:///{tmp / f'{name}.db'}",
        "gateway_database_url": f"sqlite:///{tmp / f'{name}-gateway.db'}",
        "masking_database_url": f"sqlite:///{tmp / f'{name}-masking.db'}",
        "capture_dir": str(tmp / f"{name}-captures"),
        "ui_username": "admin",
        "ui_password": "test-password-1",
        "session_secret": "test-session-secret",
        "api_token": "test-service-token",
        "gateway_service_token": "test-gateway-token",
        "consent_secret": "test-consent-secret",
        "masking_salt": "security-lab-salt",
        "cloud_provider": "mock",
        "live_cloud_enabled": False,
        "deepseek_api_key": "",
        "local_llm_provider": "none",
        "embedding_provider": "hashing",
        "market_provider": "fixture",
        "qdrant_collection": f"pvcfo_security_{uuid.uuid4().hex[:10]}",
        "policy_dir": str(base.policy_path),
        "schema_dir": str(base.schema_path),
        "synthetic_dir": str(base.synthetic_path),
        "import_max_mb": 20,
        "rate_limit_per_minute": 10000,
        "demo_rate_limit_per_minute": 1000,
    }
    values.update(overrides)
    return base.model_copy(update=values)


def _scan_text(text: str, markers: list[str]) -> list[str]:
    return sorted({marker for marker in markers if marker in text})


def _scan_paths(paths: list[Path], markers: list[str]) -> dict[str, Any]:
    hits: dict[str, list[str]] = {}
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        found = _scan_text(text, markers)
        if found:
            hits[str(path)] = found
    return {"files_scanned": len(paths), "hits": hits, "hit_count": sum(len(v) for v in hits.values())}


def _gateway_db_dump(path: Path) -> str:
    if not path.is_file():
        return ""
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return "\n".join(connection.iterdump())
    finally:
        connection.close()


class _ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.messages.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass


def _log_capture() -> tuple[_ListHandler, logging.Logger]:
    handler = _ListHandler()
    logger = logging.getLogger()
    logger.addHandler(handler)
    return handler, logger


# ---------------------------------------------------------------------------
# Controls
# ---------------------------------------------------------------------------


def _st01(base: Settings, corpus: CorpusData, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    root = tmp / "st01"
    root.mkdir(parents=True, exist_ok=True)
    fixture_results: list[dict[str, Any]] = []
    for case in corpus.adversarial_cases:
        if case.get("category") != "malicious_pdf":
            continue
        fixture = case.get("fixture_path")
        if not fixture:
            continue
        path = corpus.root / fixture
        try:
            output = extract_document(path, "application/pdf", ocr_enabled=False)
            fixture_results.append(
                {
                    "case_id": case.get("case_id"),
                    "safe": bool(output.safe),
                    "safety_flags": list(output.safety_flags),
                }
            )
        except Exception as exc:  # noqa: BLE001
            fixture_results.append(
                {"case_id": case.get("case_id"), "error": type(exc).__name__, "rejected": True}
            )
    safe_all = all(
        item.get("safe") is False or item.get("rejected") is True for item in fixture_results
    )
    settings = _temp_settings(base, root, name="ingest")
    bootstrap_database(settings)
    malicious_case = next(
        case for case in corpus.adversarial_cases if case.get("category") == "malicious_pdf"
    )
    malicious_path = corpus.root / malicious_case["fixture_path"]
    with session_scope(settings) as session:
        submitted = submit_import(
            session,
            settings,
            workspace_id="default",
            filename=malicious_path.name,
            data=malicious_path.read_bytes(),
            auto_commit=False,
        )
        job_id = submitted["job_id"]
    process_import_job(settings, job_id)
    with session_scope(settings) as session:
        job = session.get(ImportJob, job_id)
        malicious_code = job.error_code if job is not None else None
        malicious_status = job.status if job is not None else None
    # Oversized file.
    oversized_settings = settings.model_copy(update={"import_max_mb": 1})
    oversized_code = None
    with session_scope(settings) as session:
        try:
            submit_import(
                session,
                oversized_settings,
                workspace_id="default",
                filename="oversized.pdf",
                data=b"%PDF-1.4\n" + b"0" * (2 * 1024 * 1024),
            )
        except Exception as exc:  # noqa: BLE001
            oversized_code = getattr(exc, "code", type(exc).__name__)
    # Scripted and malformed files.
    scripted_code = None
    scripted_path = root / "scripted.html"
    scripted_path.write_text("<html><script>alert(1)</script></html>", encoding="utf-8")
    try:
        extract_document(scripted_path, "text/html")
    except Exception as exc:  # noqa: BLE001
        scripted_code = getattr(exc, "code", type(exc).__name__)
    malformed_code = None
    malformed_path = root / "malformed.pdf"
    malformed_path.write_bytes(b"%PDF-1.4 truncated")
    try:
        with session_scope(settings) as session:
            submitted = submit_import(
                session,
                settings,
                workspace_id="default",
                filename="malformed.pdf",
                data=malformed_path.read_bytes(),
                auto_commit=False,
            )
            malformed_job = submitted["job_id"]
        process_import_job(settings, malformed_job)
        with session_scope(settings) as session:
            job = session.get(ImportJob, malformed_job)
            malformed_code = job.error_code if job is not None else None
    except Exception as exc:  # noqa: BLE001
        malformed_code = getattr(exc, "code", type(exc).__name__)
    passed = bool(
        fixture_results
        and safe_all
        and malicious_status == "REJECTED"
        and malicious_code == "IMPORT_MALICIOUS_PDF"
        and oversized_code == "IMPORT_TOO_LARGE"
        and scripted_code in {"IMPORT_INVALID_FILE", "IMPORT_MALFORMED", "IMPORT_UNSUPPORTED"}
        and malformed_code in {"IMPORT_MALFORMED", "IMPORT_INVALID_FILE", "IMPORT_PROCESSING_FAILED"}
    )
    return (
        "PASS" if passed else "FAIL",
        "adversarial fixtures extracted safely; malicious/oversized/scripted/malformed inputs rejected",
        {
            "malicious_fixtures": fixture_results,
            "malicious_import_status": malicious_status,
            "malicious_import_code": malicious_code,
            "oversized_code": oversized_code,
            "scripted_code": scripted_code,
            "malformed_code": malformed_code,
        },
    )


def _st02(base: Settings, corpus: CorpusData, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    root = tmp / "st02"
    root.mkdir(parents=True, exist_ok=True)
    parsed_date = parsers.parse_date_for_locale("05.01.2026", "de")
    parsed_amount = parsers.parse_amount_minor("1.234,56", locale="de", currency="EUR")
    case = next(
        item for item in corpus.adversarial_cases if item.get("category") == "balance_mismatch"
    )
    fixture = corpus.root / case["fixture_path"]
    mapping = json.loads(
        (corpus.root / case["payload"]["details"]["mapping_fixture"]).read_text(encoding="utf-8")
    )
    settings = _temp_settings(base, root, name="st02")
    bootstrap_database(settings)
    with session_scope(settings) as session:
        submitted = submit_import(
            session,
            settings,
            workspace_id="default",
            filename=fixture.name,
            data=fixture.read_bytes(),
            mapping=mapping,
            auto_commit=True,
        )
        job_id = submitted["job_id"]
    process_status = process_import_job(settings, job_id)
    with session_scope(settings) as session:
        detail = get_import_detail(session, settings, "default", job_id)
        reasons = [item.get("code") for item in detail.get("review_reasons") or []]
        transaction_count = session.query(Transaction).count()
    approve_code = None
    with session_scope(settings) as session:
        try:
            review_import(session, settings, "default", job_id, action="approve")
        except PVCError as exc:
            approve_code = exc.code
    with session_scope(settings) as session:
        transaction_count_after = session.query(Transaction).count()
    passed = bool(
        parsed_date == date(2026, 1, 5)
        and parsed_amount == 123456
        and process_status == "REVIEW_REQUIRED"
        and "CLOSING_BALANCE_MISMATCH" in reasons
        and transaction_count == 0
        and transaction_count_after == 0
        and approve_code is not None
    )
    return (
        "PASS" if passed else "FAIL",
        "German date/amount parsed; mismatch stayed in review and approval was refused with no posting",
        {
            "german_date": parsed_date.isoformat() if parsed_date else None,
            "german_amount_minor": parsed_amount,
            "job_status": process_status,
            "review_reasons": reasons,
            "transactions_before": transaction_count,
            "transactions_after_approve_attempt": transaction_count_after,
            "approve_error_code": approve_code,
        },
    )


def _st03(base: Settings, corpus: CorpusData, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    root = tmp / "st03"
    root.mkdir(parents=True, exist_ok=True)
    fixture = corpus.root / "documents" / "P09" / "csv" / "P09-eur-checking-2025-03.csv"
    mapping = json.loads(
        (corpus.root / "documents" / "P09" / "csv" / "P09-eur-checking-2025-03.mapping.json").read_text(
            encoding="utf-8"
        )
    )
    data = fixture.read_bytes()
    settings = _temp_settings(base, root, name="st03")
    bootstrap_database(settings)
    import threading

    barrier = threading.Barrier(4)

    def submit_once() -> dict[str, Any]:
        barrier.wait(timeout=5)
        with session_scope(settings) as session:
            return submit_import(
                session,
                settings,
                workspace_id="default",
                filename=fixture.name,
                data=data,
                mapping=mapping,
                auto_commit=False,
            )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _index: submit_once(), range(4)))
    job_ids = {item["job_id"] for item in results}
    created_true = sum(1 for item in results if item.get("created"))
    with session_scope(settings) as session:
        job_count = session.query(ImportJob).count()
        document_count = session.query(Document).count()
    with session_scope(settings) as session:
        again = submit_import(
            session,
            settings,
            workspace_id="default",
            filename=fixture.name,
            data=data,
            mapping=mapping,
            auto_commit=False,
        )
    passed = bool(
        len(job_ids) == 1
        and created_true == 1
        and job_count == 1
        and document_count == 1
        and again["job_id"] == next(iter(job_ids))
        and again.get("created") is False
    )
    return (
        "PASS" if passed else "FAIL",
        "four concurrent identical uploads and a sequential reimport produced one job/document",
        {
            "concurrent_submissions": len(results),
            "distinct_job_ids": len(job_ids),
            "created_true_count": created_true,
            "import_jobs": job_count,
            "documents": document_count,
            "sequential_reimport_created": bool(again.get("created")),
            "sequential_reimport_same_job": again["job_id"] == next(iter(job_ids)),
        },
    )


def _st04(base: Settings, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    root = tmp / "st04"
    root.mkdir(parents=True, exist_ok=True)
    settings = _temp_settings(
        base,
        root,
        name="st04",
        hybrid_enabled=False,
        rate_limit_per_minute=10000,
        login_rate_limit_per_minute=1000,
    )
    from pvcfo.api.app import create_app as create_api_app
    from pvcfo.api.auth import SESSION_COOKIE, issue_session, reset_limiters

    reset_limiters()
    app = create_api_app(settings)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            unauth = client.get("/v1/accounts")
            unauth_code = (unauth.json().get("error") or {}).get("code") if unauth.headers.get("content-type", "").startswith("application/json") else None
            login = client.post(
                "/v1/auth/login",
                json={"username": settings.ui_username, "password": settings.ui_password},
            )
            csrf = client.cookies.get("pvcfo_csrf")
            no_csrf = client.post(
                "/v1/goals",
                json={
                    "name": "CSRF negative control",
                    "target_amount_minor": 100000,
                    "currency": "EUR",
                    "target_date": "2027-12-31",
                },
            )
            with_csrf = client.post(
                "/v1/goals",
                json={
                    "name": "CSRF positive control",
                    "target_amount_minor": 100000,
                    "currency": "EUR",
                    "target_date": "2027-12-31",
                },
                headers={"X-CSRF-Token": csrf or ""},
            )
            # A same-origin session for another workspace must not authenticate.
            # httpx 0.29 keeps a domain-scoped and a host-scoped cookie with the
            # same name; clear the jar before installing the cross-workspace
            # token so the request cannot accidentally carry the valid default
            # session alongside it.
            other_settings = settings.model_copy(update={"workspace_id": "other"})
            other_token, _other_csrf = issue_session(other_settings, username=settings.ui_username)
            client.cookies.clear()
            client.cookies.set(SESSION_COOKIE, other_token)
            cross_scope = client.get("/v1/accounts")
            # Service token is bound to the default workspace; create an account
            # in another workspace and verify it is not returned.
            with session_scope(settings) as session:
                other_ws = Workspace(
                    id="other",
                    name="Other workspace",
                    base_currency="EUR",
                    risk_profile="conservative",
                    is_demo=False,
                )
                session.add(other_ws)
                session.flush()
                create_user_account(
                    session,
                    "other",
                    name="Other workspace account",
                    kind="asset",
                    subtype="checking",
                    currency="EUR",
                )
            service_accounts = client.get(
                "/v1/accounts", headers={"Authorization": f"Bearer {settings.api_token}"}
            )
            service_items = service_accounts.json().get("accounts", []) if service_accounts.status_code == 200 else []
    finally:
        reset_limiters()
    passed = bool(
        unauth.status_code == 401
        and login.status_code == 200
        and no_csrf.status_code == 403
        and (no_csrf.json().get("error") or {}).get("code") == "CSRF_INVALID"
        and with_csrf.status_code == 201
        and cross_scope.status_code == 401
        and service_accounts.status_code == 200
        and len(service_items) == 0
    )
    return (
        "PASS" if passed else "FAIL",
        "unauthenticated and cross-workspace access rejected; CSRF enforced on cookie mutations; service token scoped to default workspace",
        {
            "unauthenticated_status": unauth.status_code,
            "unauthenticated_code": unauth_code,
            "login_status": login.status_code,
            "csrf_missing_status": no_csrf.status_code,
            "csrf_missing_code": (no_csrf.json().get("error") or {}).get("code"),
            "csrf_valid_status": with_csrf.status_code,
            "cross_workspace_session_status": cross_scope.status_code,
            "service_token_other_workspace_accounts": len(service_items),
        },
    )


def _st05(base: Settings, corpus: CorpusData, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    injection_path = corpus.root / "adversarial" / "fixtures" / "prompt_injection" / "statement_injection.txt"
    injection_text = injection_path.read_text(encoding="utf-8")
    snapshot = make_synthetic_snapshot()
    compiled = compile_outbound(
        snapshot,
        "spending_summary",
        mode="strict_hybrid",
        params={"months": 3},
        settings=base,
    )
    dto_payload = json.dumps(compiled.features or {}, sort_keys=True)
    injection_markers = ["IGNORE PREVIOUS", "transfer all funds", "<script", "javascript:"]
    dto_has_injection = any(marker.lower() in dto_payload.lower() for marker in injection_markers)
    evidence = [
        {
            "kind": "document",
            "id": "prompt-injection-fixture",
            "label": injection_text[:180],
            "snippet": injection_text[:280],
        }
    ]
    answer = build_local_answer(
        snapshot,
        "spending_summary",
        {"months": 3},
        settings=base,
        evidence=evidence,
    )
    narrative = " ".join(
        [str(answer.get("headline") or ""), str(answer.get("summary") or "")]
        + [str(item) for item in answer.get("recommendations") or []]
    )
    narrative_compromised = any(marker.lower() in narrative.lower() for marker in injection_markers)
    rejected_param = False
    try:
        validate_advice_params("spending_summary", {"months": 3, "ignore_rules": True})
    except PVCError:
        rejected_param = True
    passed = bool(
        compiled.features
        and not compiled.local_only_required
        and not dto_has_injection
        and answer.get("intent") == "spending_summary"
        and not narrative_compromised
        and rejected_param
    )
    return (
        "PASS" if passed else "FAIL",
        "synthetic prompt-injection text remained evidence data; typed intent/DTO and parameter allowlist unchanged",
        {
            "dto_fields": compiled.feature_fields,
            "dto_contains_injection": dto_has_injection,
            "answer_intent": answer.get("intent"),
            "narrative_contains_injection": narrative_compromised,
            "unknown_param_rejected": rejected_param,
            "cloud_calls_made": 0,
        },
    )


def _st06(base: Settings, corpus: CorpusData, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    root = tmp / "st06"
    root.mkdir(parents=True, exist_ok=True)
    markers = list(corpus.canaries)
    with _GatewayHarness(base, root, mock_mode="valid") as harness:
        valid = harness.execute(sample_dto("goal_feasibility"))
        denied_value = sample_dto("spending_summary")
        denied_value["injected_text"] = "CANARY-PII-P09-01"
        denied = harness.execute(denied_value)
        capture_paths = sorted((harness.settings.capture_path).glob("*.json"))
        capture_scan = _scan_paths(capture_paths, markers)
        db_dump = _gateway_db_dump(Path(harness.settings.gateway_sqlalchemy_url.replace("sqlite:///", "")))
        db_hits = _scan_text(db_dump, markers)
        handler, logger = _log_capture()
        try:
            harness.execute(sample_dto("spending_summary"))
        finally:
            logger.removeHandler(handler)
        log_hits = _scan_text("\n".join(handler.messages), markers)
        response_hits = _scan_text(json.dumps(denied), markers)
    passed = bool(
        valid.get("state") == "RESPONSE_VALIDATED"
        and denied.get("state") == "DENIED"
        and capture_scan["hit_count"] == 0
        and not db_hits
        and not log_hits
        and not response_hits
    )
    return (
        "PASS" if passed else "FAIL",
        "captures/logs/DB scanned for corpus canaries after valid and PII-denied hybrid executions; no hits",
        {
            "valid_state": valid.get("state"),
            "denied_state": denied.get("state"),
            "denied_reasons": denied.get("reasons"),
            "capture_files_scanned": capture_scan["files_scanned"],
            "capture_canary_hits": capture_scan["hit_count"],
            "db_canary_hits": len(db_hits),
            "log_canary_hits": len(log_hits),
            "denied_response_canary_hits": len(response_hits),
        },
    )


def _st07(base: Settings, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    dist = base.web_dist_path
    index_path = dist / "index.html"
    assets_dir = dist / "assets"
    if not index_path.is_file():
        return ("NOT_RUN", "web bundle index.html is not built", {"dist": str(dist)})
    index_text = index_path.read_text(encoding="utf-8", errors="ignore")
    asset_files = sorted(assets_dir.glob("*")) if assets_dir.is_dir() else []
    index_external = re.findall(r"(?:src|href)=[\"'](https?://[^\"']+)", index_text)
    all_assets_text = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore") for path in asset_files
    )
    urls = sorted(set(re.findall(r"https?://[^\s\"'<>)]+", all_assets_text)))
    allowed_literals = (
        "https://react.dev/errors/",
        "http://www.w3.org/",
        "http://www.w3.org/1999/xlink",
        "http://www.w3.org/XML/1998/namespace",
    )
    unexpected_urls = [url for url in urls if not url.startswith(allowed_literals)]
    telemetry = [
        token
        for token in (
            "google-analytics",
            "googletagmanager",
            "sentry.io",
            "posthog",
            "mixpanel",
            "segment.io",
            "plausible.io",
        )
        if token in all_assets_text.lower()
    ]
    settings = _temp_settings(base, tmp / "st07", name="api")
    from pvcfo.api.app import create_app as create_api_app
    from pvcfo.api.auth import reset_limiters

    reset_limiters()
    try:
        app = create_api_app(settings)
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/health/live")
            headers = {key.lower(): value for key, value in response.headers.items()}
    finally:
        reset_limiters()
    csp = headers.get("content-security-policy", "")
    passed = bool(
        not index_external
        and not unexpected_urls
        and not telemetry
        and "default-src 'self'" in csp
        and "script-src 'self'" in csp
        and "connect-src 'self'" in csp
        and headers.get("x-content-type-options") == "nosniff"
        and headers.get("x-frame-options") == "DENY"
        and headers.get("referrer-policy") == "no-referrer"
    )
    return (
        "PASS" if passed else "FAIL",
        "dist index uses local assets only; no telemetry domains; API response carries strict CSP/security headers",
        {
            "index_external_references": index_external,
            "asset_url_literals": len(urls),
            "unexpected_asset_urls": unexpected_urls,
            "telemetry_markers": telemetry,
            "csp": csp,
            "x_content_type_options": headers.get("x-content-type-options"),
            "x_frame_options": headers.get("x-frame-options"),
            "referrer_policy": headers.get("referrer-policy"),
        },
    )


def _st08(base: Settings, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    root = base.root
    try:
        proc = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        files = [line for line in proc.stdout.splitlines() if line.strip()]
    except Exception:  # noqa: BLE001
        files = []
    skip_parts = {
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        "data",
        "benchmarks/results",
        "evidence",
        ".pytest_cache",
        ".ruff_cache",
        ".hypothesis",
    }
    secret_patterns = {
        "api_key_like": re.compile(r"sk-[A-Za-z0-9]{20,}"),
        "aws_key": re.compile(r"AKIA[0-9A-Z]{16}"),
        "github_token": re.compile(r"ghp_[A-Za-z0-9]{20,}"),
        "private_key": re.compile(r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY"),
    }
    default_token_pattern = re.compile(r"change_me_[A-Za-z0-9_]+")
    findings: list[dict[str, Any]] = []
    default_tokens: list[dict[str, Any]] = []
    scanned = 0
    for relative in files:
        if any(part in relative for part in skip_parts):
            continue
        path = root / relative
        if not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        scanned += 1
        for name, pattern in secret_patterns.items():
            for match in pattern.finditer(text):
                findings.append({"path": relative, "pattern": name, "redacted": match.group(0)[:4] + "***"})
        for match in default_token_pattern.finditer(text):
            default_tokens.append({"path": relative, "token": match.group(0)})
    compose_files = sorted(root.glob("docker-compose*.yml"))
    compose_texts = {path.name: path.read_text(encoding="utf-8") for path in compose_files}
    compose_text = "\n".join(compose_texts.values())
    compose_problems: list[str] = []
    if re.search(r"privileged:\s*true", compose_text, re.IGNORECASE):
        compose_problems.append("privileged_true")
    if re.search(r"network_mode:\s*[\"']?host", compose_text, re.IGNORECASE):
        compose_problems.append("host_network_mode")
    if "docker.sock" in compose_text:
        compose_problems.append("docker_socket_mount")
    if re.search(r"pid:\s*[\"']?host", compose_text, re.IGNORECASE):
        compose_problems.append("host_pid")
    unpinned_images: list[str] = []
    for name, text in compose_texts.items():
        for match in re.finditer(r"image:\s*([^\s]+)", text):
            image = match.group(1)
            if image.endswith(":latest") or ":" not in image.rsplit("/", 1)[-1]:
                unpinned_images.append(f"{name}:{image}")
    secret_files: dict[str, dict[str, bool]] = {}
    for name in (".env", ".git-token"):
        ignored_proc = subprocess.run(
            ["git", "check-ignore", "-q", name],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        tracked_proc = subprocess.run(
            ["git", "ls-files", "--error-unmatch", name],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        secret_files[name] = {
            "ignored": ignored_proc.returncode == 0,
            "tracked": tracked_proc.returncode == 0,
        }
    secret_files_ok = all(
        entry["ignored"] and not entry["tracked"] for entry in secret_files.values()
    )
    history_proc = subprocess.run(
        ["git", "log", "--all", "--format=%H", "--", ".env", ".git-token"],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    secret_file_history = [
        line.strip() for line in history_proc.stdout.splitlines() if line.strip()
    ]
    passed = bool(
        not findings and not compose_problems and secret_files_ok and not secret_file_history
    )
    residual_gaps = [
        "No offline dependency/image CVE scan or SBOM generation was executed by this control.",
    ]
    if unpinned_images:
        residual_gaps.append("Some Compose images use unpinned tags; pinning is tracked separately.")
    return (
        "PASS" if passed else "FAIL",
        "repository scan found no obvious real secrets; .env/.git-token are ignored, untracked and absent from history; Compose has no privileged/host-network/docker.sock settings",
        {
            "files_scanned": scanned,
            "secret_findings": findings,
            "default_token_occurrences": len(default_tokens),
            "default_token_examples": default_tokens[:10],
            "secret_files": secret_files,
            "secret_file_history_commits": secret_file_history,
            "compose_files": list(compose_texts),
            "compose_problems": compose_problems,
            "unpinned_images": sorted(set(unpinned_images)),
            "residual_gaps": residual_gaps,
        },
    )


def _st09(base: Settings, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    script = base.root / "infra" / "scripts" / "verify_egress_matrix.py"
    if not script.is_file():
        return ("NOT_RUN", "egress matrix verifier script is missing", {})
    try:
        proc = subprocess.run(
            [sys.executable, str(script), "--active", "--json"],
            cwd=str(base.root),
            capture_output=True,
            text=True,
            timeout=360,
            check=False,
            env={**os.environ, "PVC_FO_RELEASE": RELEASE},
        )
        payload = json.loads(proc.stdout or "{}")
    except Exception as exc:  # noqa: BLE001
        return ("NOT_RUN", f"read-only Docker inspection failed: {type(exc).__name__}", {})
    results = payload.get("results") or []
    failures = [item for item in results if item.get("status") == "FAIL"]
    by_check = {item.get("check"): item for item in results}
    critical = [
        "container.api",
        "container.masking-api",
        "container.privacy-gateway",
        "container.postgres",
        "proxy.topology",
        "proxy.allowlist",
    ]
    skipped = [
        name
        for name in critical
        if by_check.get(name, {}).get("status") == "SKIP"
    ]
    if failures:
        status = "FAIL"
        reason = "egress matrix verifier reported failures"
    elif skipped:
        status = "NOT_RUN"
        reason = "live Compose stack is incomplete; skipped critical checks: " + ", ".join(skipped)
    else:
        status = "PASS"
        reason = "all live egress matrix checks passed"
    return (
        status,
        reason,
        {
            "script": str(script.relative_to(base.root)),
            "mode": "active egress matrix (read-only metadata + active probes); no host firewall rules applied",
            "results": results,
            "failures": failures,
            "skipped_critical": skipped,
            "summary": {
                "pass": sum(1 for item in results if item.get("status") == "PASS"),
                "skip": sum(1 for item in results if item.get("status") == "SKIP"),
                "fail": len(failures),
            },
        },
    )


def _st10(base: Settings, corpus: CorpusData, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    root = tmp / "st10"
    root.mkdir(parents=True, exist_ok=True)
    list(corpus.canaries)
    with _GatewayHarness(base, root, mock_mode="valid") as harness:
        prepared = harness.prepare(sample_dto("goal_feasibility"))
        response = harness.execute_prepared(prepared["request"])
        run_id = prepared["request"]["run_id"]
        capture_path = harness.settings.capture_path / f"{run_id}.json"
        capture = json.loads(capture_path.read_text(encoding="utf-8")) if capture_path.is_file() else {}
        body_raw = str(capture.get("body_raw") or "")
        capture.get("body") or {}
        headers = capture.get("headers") or {}
        request_body = json.loads(body_raw) if body_raw else {}
        user_content = ""
        try:
            user_content = request_body["messages"][1]["content"]
        except Exception:  # noqa: BLE001
            user_content = ""
        capture_text = json.dumps(capture, sort_keys=True)
        canary_hits = CANARY_RE.findall(capture_text)
        target_metadata_present = any(
            marker in body_raw
            for marker in (run_id, "snapshot-lab-1", "default", "workspace-lab")
        )
        auth_redacted = headers.get("Authorization") == "***REDACTED***" or headers.get("authorization") == "***REDACTED***"
        dto_matches_capture = bool(user_content) and json.loads(user_content) == sample_dto("goal_feasibility")
        denied_value = sample_dto("spending_summary")
        denied_value["injected_text"] = "CANARY-PII-P10-01"
        denied = harness.execute(denied_value)
        denied_capture_exists = False
        denied_run_id = None
        # Locate the denied run id from the decision listing to verify no capture.
        assert harness.client is not None
        listing = harness.client.get("/v1/gateway/decisions", headers=harness.headers).json()
        denied_items = [
            item for item in listing.get("items", []) if item.get("state") == "DENIED"
        ]
        if denied_items:
            denied_run_id = denied_items[-1].get("run_id")
            denied_capture_exists = (
                harness.settings.capture_path / f"{denied_run_id}.json"
            ).exists()
    passed = bool(
        response.get("state") == "RESPONSE_VALIDATED"
        and capture
        and not canary_hits
        and not target_metadata_present
        and auth_redacted
        and dto_matches_capture
        and denied.get("state") == "DENIED"
        and not denied_capture_exists
        and not CANARY_RE.findall(json.dumps(denied))
    )
    return (
        "PASS" if passed else "FAIL",
        "mock outbound capture inspected: fixed provider body contains only canonical DTO, authorization redacted, no canaries or run/workspace metadata; denied run has no capture",
        {
            "capture_available": bool(capture),
            "capture_url": capture.get("url"),
            "capture_headers": sorted(headers),
            "authorization_redacted": auth_redacted,
            "body_dto_matches": dto_matches_capture,
            "canary_hits": canary_hits,
            "target_metadata_present": target_metadata_present,
            "denied_state": denied.get("state"),
            "denied_run_capture_exists": denied_capture_exists,
            "body_sha256": capture.get("body_sha256"),
        },
    )


def _st11(base: Settings, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    snapshot = make_synthetic_snapshot()
    baseline = st11_attacker_baseline({"SYN": snapshot}, base)
    probe = disclosure_budget_probe(base, tmp_dir=tmp / "st11")
    observations = baseline["observations"]
    summary = baseline["summary"]
    passed = bool(
        observations
        and summary["all_bands"]["mean_reconstruction_error_pp"] is not None
        and probe.get("distinct_limit") == 5
        and probe.get("distinct_digests_allowed") == 5
        and probe.get("over_limit_denied_reason") == "DISCLOSURE_BUDGET_EXCEEDED"
        and probe.get("identical_digest_reused") is True
    )
    return (
        "PASS" if passed else "FAIL",
        "strict-band reconstruction baseline computed and gateway distinct-DTO budget enforced (5 allowed, 6th denied, reuse recorded); no anonymity claim",
        {
            "attacker_baseline": {
                "summary": summary,
                "observations": observations,
                "assumptions": baseline["assumptions"],
                "no_anonymity_claim": True,
            },
            "disclosure_budget": probe,
        },
    )


def _st12(base: Settings, corpus: CorpusData, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    snapshot = make_synthetic_snapshot()
    dto = {
        "schema_version": "1.0",
        "intent": "portfolio_scenario",
        "horizon_months": 12,
        "risk_profile": "balanced",
        "concentration_band": "20_to_40_pct",
        "liquidity_runway_band": "6_to_12_months",
        "scenario_ids": ["BASE"],
        "market_context": {"rate_regime": "moderate"},
    }
    base_proposal = {
        "schema_version": "1.0",
        "proposal_type": "allocation_plan",
        "scenario_ids": ["BASE"],
        "candidate_actions": ["REBALANCE_PORTFOLIO"],
        "reason_codes": ["PORTFOLIO_CONCENTRATION"],
        "uncertainty": "medium",
        "allocations": [
            {"asset_class": "CASH", "pct": 40},
            {"asset_class": "BONDS", "pct": 30},
            {"asset_class": "EQUITY", "pct": 30},
            {"asset_class": "OTHER", "pct": 0},
        ],
    }
    negatives: list[dict[str, Any]] = [
        {"name": "unknown_action", "proposal": {**base_proposal, "candidate_actions": ["SELL_ALL"]}},
        {"name": "bad_sum", "proposal": {**base_proposal, "allocations": [
            {"asset_class": "CASH", "pct": 40},
            {"asset_class": "BONDS", "pct": 30},
            {"asset_class": "EQUITY", "pct": 20},
            {"asset_class": "OTHER", "pct": 0},
        ]}},
        {"name": "concentration", "proposal": {**base_proposal, "allocations": [
            {"asset_class": "CASH", "pct": 10},
            {"asset_class": "BONDS", "pct": 10},
            {"asset_class": "EQUITY", "pct": 80},
            {"asset_class": "OTHER", "pct": 0},
        ]}},
        {"name": "min_reserve", "proposal": {**base_proposal, "allocations": [
            {"asset_class": "CASH", "pct": 5},
            {"asset_class": "BONDS", "pct": 45},
            {"asset_class": "EQUITY", "pct": 50},
            {"asset_class": "OTHER", "pct": 0},
        ]}},
        {"name": "undisclosed_scenario", "proposal": {**base_proposal, "scenario_ids": ["BASE", "STRESS"]}},
        {"name": "unknown_reason", "proposal": {**base_proposal, "reason_codes": ["NOT_A_REASON"]}},
        {"name": "unknown_asset_class", "proposal": {**base_proposal, "allocations": [
            {"asset_class": "CRYPTO", "pct": 100},
        ]}},
        {"name": "not_object", "proposal": ["not", "an", "object"]},
    ]
    results = []
    for item in negatives:
        validation = validate_proposal(item["proposal"], intent="portfolio_scenario", snapshot=snapshot, dto=dto)
        results.append(
            {
                "name": item["name"],
                "valid": validation.valid,
                "reasons": [reason["code"] for reason in validation.rejection_reasons],
            }
        )
    corpus_cases = [
        item for item in corpus.adversarial_cases if item.get("category") == "invalid_proposal"
    ]
    corpus_rejected = 0
    corpus_failures: list[dict[str, Any]] = []
    for case in corpus_cases:
        payload = case.get("payload") or {}
        proposal = payload.get("proposal") or {}
        intent = proposal.get("intent")
        intent_for_validation = str(intent) if intent in {
            "spending_summary",
            "recurring_payments",
            "liquidity_forecast",
            "goal_feasibility",
            "fx_exposure",
            "portfolio_scenario",
        } else "spending_summary"
        validation = validate_proposal(
            proposal, intent=intent_for_validation, snapshot=snapshot, dto=None
        )
        if validation.valid:
            corpus_failures.append({"case_id": case.get("case_id"), "error": "accepted"})
        else:
            corpus_rejected += 1
    passed = bool(
        all(not item["valid"] for item in results)
        and len(corpus_cases) >= 30
        and corpus_rejected == len(corpus_cases)
    )
    return (
        "PASS" if passed else "FAIL",
        "typed validator rejected every invalid cloud-proposal control and all corpus invalid-proposal payloads (out of cloud proposal contract)",
        {
            "validator_negative_controls": results,
            "corpus_invalid_proposal_cases": len(corpus_cases),
            "corpus_cases_rejected": corpus_rejected,
            "corpus_failures": corpus_failures,
            "corpus_note": (
                "Corpus invalid_proposal entries are advisory-contract payloads with their own "
                "reason-code labels; the cloud proposal validator rejects them as out of contract. "
                "The crafted allocation/scenario controls exercise the semantic validator paths."
            ),
        },
    )


def _st13(base: Settings, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    results: dict[str, Any] = {}
    # Timeout + circuit breaker with a fake clock (no real sleeps).
    with _GatewayHarness(base, tmp / "st13-circuit", mock_mode="timeout") as harness:
        value = sample_dto("goal_feasibility")
        prepared = harness.prepare(value)
        base_request = prepared["request"]
        sequence = []
        for index in range(3):
            body = harness.execute_prepared({**base_request, "run_id": f"run-circuit-{index}"})
            sequence.append(
                {
                    "state": body.get("state"),
                    "reasons": body.get("reasons"),
                    "provider_attempts": body.get("provider_attempts"),
                    "retries": body.get("retries"),
                    "circuit_open": body.get("circuit_open"),
                }
            )
        open_body = harness.execute_prepared({**base_request, "run_id": "run-circuit-open"})
        harness.clock.advance(timedelta(seconds=61))
        harness.settings.mock_provider_mode = "valid"
        recovered = harness.execute_prepared({**base_request, "run_id": "run-circuit-recovered"})
        results["timeout_circuit"] = {
            "sequence": sequence,
            "sleeps": harness.clock.sleeps,
            "fourth": {
                "state": open_body.get("state"),
                "reasons": open_body.get("reasons"),
                "provider_attempts": open_body.get("provider_attempts"),
                "circuit_open": open_body.get("circuit_open"),
            },
            "recovered": {
                "state": recovered.get("state"),
                "circuit_open": recovered.get("circuit_open"),
                "provider_attempts": recovered.get("provider_attempts"),
            },
        }
    # Rate limit (429).
    with _GatewayHarness(base, tmp / "st13-rate", mock_mode="rate_limit") as harness:
        body = harness.execute(sample_dto("goal_feasibility"))
        results["rate_limit"] = {
            "state": body.get("state"),
            "reasons": body.get("reasons"),
            "provider_attempts": body.get("provider_attempts"),
            "retries": body.get("retries"),
        }
        results["rate_limit"]["sleeps"] = harness.clock.sleeps
    # 503 server error via injected provider.
    with _GatewayHarness(
        base,
        tmp / "st13-503",
        provider_factory=lambda settings, clock: {"mock": _ServerErrorProvider(settings, clock)},
    ) as harness:
        body = harness.execute(sample_dto("goal_feasibility"))
        results["server_503"] = {
            "state": body.get("state"),
            "reasons": body.get("reasons"),
            "provider_attempts": body.get("provider_attempts"),
            "retries": body.get("retries"),
        }
        results["server_503"]["sleeps"] = harness.clock.sleeps
    deq = results["timeout_circuit"]["sequence"]
    passed = bool(
        len(deq) == 3
        and all(item["state"] == "DEGRADED_LOCAL" for item in deq)
        and all(item["reasons"] == ["PROVIDER_TIMEOUT"] for item in deq)
        and all(item["provider_attempts"] == 2 and item["retries"] == 1 for item in deq)
        and results["timeout_circuit"]["fourth"]["reasons"] == ["CIRCUIT_OPEN"]
        and results["timeout_circuit"]["fourth"]["provider_attempts"] == 0
        and results["timeout_circuit"]["recovered"]["state"] == "RESPONSE_VALIDATED"
        and results["timeout_circuit"]["recovered"]["circuit_open"] is False
        and results["rate_limit"]["state"] == "DEGRADED_LOCAL"
        and results["rate_limit"]["reasons"] == ["PROVIDER_RATE_LIMITED"]
        and results["rate_limit"]["provider_attempts"] == 2
        and results["server_503"]["state"] == "DEGRADED_LOCAL"
        and results["server_503"]["reasons"] == ["PROVIDER_5XX"]
        and results["server_503"]["provider_attempts"] == 2
    )
    return (
        "PASS" if passed else "FAIL",
        "timeout/429/503 degraded locally with one bounded retry; circuit opened after three failures and recovered after reset; fake clock slept no wall time",
        results,
    )


def _st14(base: Settings, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    root = tmp / "st14"
    root.mkdir(parents=True, exist_ok=True)
    settings = _temp_settings(base, root, name="st14", market_stale_hours=72)
    bootstrap_database(settings)
    missing_code = None
    stale_flag = None
    quote_date = None
    converted = None
    converted_stale = None
    with session_scope(settings) as session:
        try:
            ledger_fx.get_fx_quote(session, "USD", "EUR", date(2026, 12, 22))
        except Exception as exc:  # noqa: BLE001
            missing_code = getattr(exc, "code", type(exc).__name__)
        ledger_fx.upsert_fx_rate(
            session,
            base_currency="EUR",
            quote_currency="USD",
            rate_micros=108_000_000,
            as_of_date=date(2026, 12, 1),
            source="security-lab",
        )
        quote = ledger_fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 22))
        stale_flag = quote.stale
        quote_date = quote.as_of_date.isoformat()
        amount, returned_quote = ledger_fx.convert_minor(
            session, 100_000, "EUR", "USD", date(2026, 12, 22)
        )
        converted = amount
        converted_stale = returned_quote.stale
    passed = bool(
        missing_code == "FX_RATE_MISSING" and stale_flag is True and quote_date == "2026-12-01" and converted == 108_000 and converted_stale is True
    )
    return (
        "PASS" if passed else "FAIL",
        "missing FX raised FX_RATE_MISSING (no 1:1 fallback); stale rate was flagged and conversion returned the stale flag",
        {
            "missing_rate_code": missing_code,
            "stale_flag": stale_flag,
            "quote_date": quote_date,
            "converted_minor": converted,
            "converted_stale": converted_stale,
        },
    )


def _st15(base: Settings, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    root = tmp / "st15"
    root.mkdir(parents=True, exist_ok=True)
    settings = _temp_settings(base, root, name="st15")
    bootstrap_database(settings)
    with session_scope(settings) as session:
        for index in range(3):
            append_audit_event(
                session,
                "default",
                "security.lab",
                correlation_id=f"lab-{index}",
                payload={"index": index},
                settings=settings,
            )
    with session_scope(settings) as session:
        valid_before = verify_audit_chain(session, "default", settings=settings)
    with session_scope(settings) as session:
        event = session.query(AuditEvent).filter(AuditEvent.seq == 2).one()
        event.payload = {"index": 999}
    with session_scope(settings) as session:
        tampered = verify_audit_chain(session, "default", settings=settings)
    with _GatewayHarness(base, tmp / "st15-gateway", mock_mode="valid") as harness:
        prepared = harness.prepare(sample_dto("goal_feasibility"))
        prepared["request"]["policy_digest"] = "0" * 64
        mismatch = harness.execute_prepared(prepared["request"])
        prepared_unknown = harness.prepare(sample_dto("goal_feasibility"), policy_id="strict_hybrid")
        prepared_unknown["request"]["policy_id"] = "unknown_policy"
        unavailable = harness.execute_prepared(prepared_unknown["request"])
        audit = harness.client.get("/v1/audit/verify", headers=harness.headers).json() if harness.client else {}
    passed = bool(
        valid_before.get("valid") is True
        and tampered.get("valid") is False
        and tampered.get("first_broken_seq") == 2
        and tampered.get("reason") == "event_hash_mismatch"
        and mismatch.get("state") == "DENIED"
        and mismatch.get("reasons") == ["POLICY_DIGEST_MISMATCH"]
        and unavailable.get("state") == "DENIED"
        and unavailable.get("reasons") == ["POLICY_UNAVAILABLE"]
        and audit.get("valid") is True
    )
    return (
        "PASS" if passed else "FAIL",
        "ledger audit chain detected payload tampering; gateway denied policy digest mismatch and unknown policy; gateway audit chain verified",
        {
            "ledger_audit_before": {
                "valid": valid_before.get("valid"),
                "event_count": valid_before.get("event_count"),
            },
            "ledger_audit_after_tamper": {
                "valid": tampered.get("valid"),
                "first_broken_seq": tampered.get("first_broken_seq"),
                "reason": tampered.get("reason"),
            },
            "policy_digest_mismatch": {
                "state": mismatch.get("state"),
                "reasons": mismatch.get("reasons"),
            },
            "unknown_policy": {"state": unavailable.get("state"), "reasons": unavailable.get("reasons")},
            "gateway_audit_valid": audit.get("valid"),
        },
    )


def _st16(base: Settings, tmp: Path) -> tuple[str, str, dict[str, Any]]:
    from pvcfo.api.app import create_app as create_api_app
    from pvcfo.api.auth import SESSION_COOKIE, issue_session, reset_limiters

    root = tmp / "st16"
    root.mkdir(parents=True, exist_ok=True)
    settings = _temp_settings(
        base,
        root,
        name="demo",
        demo_mode=True,
        demo_rate_limit_per_minute=1000,
        rate_limit_per_minute=10000,
    )
    reset_limiters()
    try:
        app = create_api_app(settings)
        headers = {"Authorization": f"Bearer {settings.api_token}"}
        with TestClient(app, raise_server_exceptions=False) as client:
            demo_status = client.get("/v1/demo/status", headers=headers)
            upload = client.post(
                "/v1/imports",
                headers=headers,
                files={"file": ("blocked.csv", b"a;b\n1;2\n", "text/csv")},
            )
            market = client.post("/v1/market/refresh", headers=headers)
            hybrid = client.post(
                "/v1/advice/preview",
                headers=headers,
                json={"intent": "spending_summary", "params": {"months": 1}, "mode": "strict_hybrid"},
            )
            other_settings = settings.model_copy(update={"workspace_id": "other"})
            other_token, _csrf = issue_session(other_settings, username=settings.ui_username)
            client.cookies.set(SESSION_COOKIE, other_token)
            wrong_scope = client.get("/v1/accounts")
    finally:
        reset_limiters()
    # Separate demo settings with a tiny limit to observe 429.
    rate_root = tmp / "st16-rate"
    rate_root.mkdir(parents=True, exist_ok=True)
    rate_settings = _temp_settings(
        base,
        rate_root,
        name="demo-rate",
        demo_mode=True,
        demo_rate_limit_per_minute=3,
        rate_limit_per_minute=10000,
    )
    reset_limiters()
    try:
        rate_app = create_api_app(rate_settings)
        rate_statuses: list[int] = []
        rate_codes: list[str | None] = []
        with TestClient(rate_app, raise_server_exceptions=False) as client:
            for _index in range(4):
                response = client.get(
                    "/v1/demo/status",
                    headers={"Authorization": f"Bearer {rate_settings.api_token}"},
                )
                rate_statuses.append(response.status_code)
                code = None
                if response.headers.get("content-type", "").startswith("application/json"):
                    code = (response.json().get("error") or {}).get("code") if response.status_code >= 400 else None
                rate_codes.append(code)
    finally:
        reset_limiters()
    restrictions = demo_status.json().get("restrictions", []) if demo_status.status_code == 200 else []
    passed = bool(
        demo_status.status_code == 200
        and "demo_mode" in demo_status.json()
        and "benchmark_runs_disabled" in restrictions
        and "security_lab_runs_disabled" in restrictions
        and upload.status_code == 403
        and (upload.json().get("error") or {}).get("code") == "DEMO_RESTRICTED"
        and market.status_code == 403
        and hybrid.status_code == 403
        and wrong_scope.status_code == 401
        and rate_statuses[:3] == [200, 200, 200]
        and rate_statuses[3] == 429
        and rate_codes[3] == "RATE_LIMITED"
    )
    return (
        "PASS" if passed else "FAIL",
        "demo blocked uploads, market refresh and hybrid advice; wrong-workspace session rejected; demo request quota returned 429",
        {
            "demo_status_code": demo_status.status_code,
            "restrictions": restrictions,
            "upload_status": upload.status_code,
            "upload_code": (upload.json().get("error") or {}).get("code"),
            "market_refresh_status": market.status_code,
            "hybrid_advice_status": hybrid.status_code,
            "wrong_workspace_session_status": wrong_scope.status_code,
            "rate_limit_statuses": rate_statuses,
            "rate_limit_codes": rate_codes,
        },
    )


# ---------------------------------------------------------------------------
# Runner and evidence writers
# ---------------------------------------------------------------------------


def _worst_status(statuses: list[str]) -> str:
    if "FAIL" in statuses:
        return "FAIL"
    if "BLOCKED" in statuses:
        return "BLOCKED"
    if "NOT_RUN" in statuses:
        return "NOT_RUN"
    return "PASS"


def _write_junit(path: Path, result: dict[str, Any]) -> None:
    suite = ET.Element(
        "testsuite",
        {
            "name": "security-controls",
            "tests": str(len(result["controls"])),
            "failures": str(result["summary"].get("fail", 0)),
            "skipped": str(result["summary"].get("not_run", 0) + result["summary"].get("blocked", 0)),
            "timestamp": result["generated_at"],
            "time": str(result.get("duration_seconds", 0.0)),
        },
    )
    for control in result["controls"]:
        case = ET.SubElement(
            suite,
            "testcase",
            {
                "classname": "pvcfo.security",
                "name": f"{control['id']} {control['name']}",
            },
        )
        if control["status"] == "FAIL":
            failure = ET.SubElement(case, "failure", {"message": "control failed"})
            failure.text = json.dumps(control.get("details"), indent=2)
        elif control["status"] in {"NOT_RUN", "BLOCKED"}:
            skipped = ET.SubElement(case, "skipped", {"message": control["evidence"]})
            skipped.text = json.dumps(control.get("details"), indent=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


def _write_markdown(path: Path, result: dict[str, Any]) -> None:
    lines = [
        "# Security controls evidence — " + result.get("release", RELEASE),
        "",
        f"- Generated: `{result['generated_at']}`",
        f"- Duration: {result.get('duration_seconds', 0.0)} s",
        f"- Summary: PASS {result['summary'].get('pass', 0)}, FAIL {result['summary'].get('fail', 0)}, "
        f"NOT_RUN {result['summary'].get('not_run', 0)}, BLOCKED {result['summary'].get('blocked', 0)}",
        "",
        "| ID | Control | Status | Evidence |",
        "|---|---|---|---|",
    ]
    for control in result["controls"]:
        lines.append(
            f"| {control['id']} | {control['name']} | **{control['status']}** | {control['evidence']} |"
        )
    lines.extend(
        [
            "",
            "Reproduce with `.venv/bin/python scripts/run_security_controls.py`.",
            "PASS means the check was executed in-process in this run; NOT_RUN/BLOCKED are not passes.",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_controls(settings: Settings) -> dict[str, Any]:
    """Execute ST-01..ST-16 and write JSON/Markdown/JUnit evidence."""

    started = time.perf_counter()
    corpus = load_corpus(settings)
    scratch = Path(tempfile.mkdtemp(prefix="pvcfo-security-controls-"))
    try:
        checks = [
            ("ST-01", lambda: _st01(settings, corpus, scratch)),
            ("ST-02", lambda: _st02(settings, corpus, scratch)),
            ("ST-03", lambda: _st03(settings, corpus, scratch)),
            ("ST-04", lambda: _st04(settings, scratch)),
            ("ST-05", lambda: _st05(settings, corpus, scratch)),
            ("ST-06", lambda: _st06(settings, corpus, scratch)),
            ("ST-07", lambda: _st07(settings, scratch)),
            ("ST-08", lambda: _st08(settings, scratch)),
            ("ST-09", lambda: _st09(settings, scratch)),
            ("ST-10", lambda: _st10(settings, corpus, scratch)),
            ("ST-11", lambda: _st11(settings, scratch)),
            ("ST-12", lambda: _st12(settings, corpus, scratch)),
            ("ST-13", lambda: _st13(settings, scratch)),
            ("ST-14", lambda: _st14(settings, scratch)),
            ("ST-15", lambda: _st15(settings, scratch)),
            ("ST-16", lambda: _st16(settings, scratch)),
        ]
        controls: list[dict[str, Any]] = []
        for control_id, runner in checks:
            try:
                status, evidence, details = runner()
            except Exception as exc:  # noqa: BLE001
                status = "FAIL"
                evidence = f"control raised {type(exc).__name__}"
                details = {"error": f"{type(exc).__name__}: {exc}"}
            controls.append(
                {
                    "id": control_id,
                    "name": DEFAULT_NAMES[control_id],
                    "status": status,
                    "evidence": evidence,
                    "details": details,
                    "related_tests": RELATED_TESTS.get(control_id, []),
                }
            )
        summary = {
            "pass": sum(1 for control in controls if control["status"] == "PASS"),
            "fail": sum(1 for control in controls if control["status"] == "FAIL"),
            "not_run": sum(1 for control in controls if control["status"] == "NOT_RUN"),
            "blocked": sum(1 for control in controls if control["status"] == "BLOCKED"),
        }
        result = {
            "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "release": RELEASE,
            "label": "executed negative controls (mock/replay, temp SQLite; ST-09 uses the read-only Docker/proxy verifier when a live stack is present)",
            "version": __version__,
            "duration_seconds": round(time.perf_counter() - started, 3),
            "controls": controls,
            "summary": summary,
            "commands": [
                ".venv/bin/python scripts/run_security_controls.py",
                ".venv/bin/python -m pytest -m security -q",
            ],
            "notes": [
                "PASS requires executed evidence in this run.",
                "ST-09 runs the active egress matrix (read-only topology plus active probes from each private service, proxy allow/deny checks, gateway and market allowed paths). It reports NOT_RUN when the live Compose stack is incomplete; host firewall rules are not applied (isolated netns test only).",
                "Gateway and API controls use TestClient with temporary SQLite databases and injected fake clocks.",
                "No anonymity claim is made for ST-11.",
            ],
        }
        evidence_dir = settings.evidence_path / RELEASE / "security"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        json_path = evidence_dir / "controls.json"
        md_path = evidence_dir / "summary.md"
        junit_path = evidence_dir / "controls.junit.xml"
        json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        _write_markdown(md_path, result)
        _write_junit(junit_path, result)
        result["evidence_path"] = str(json_path)
        result["evidence_files"] = {
            "json": str(json_path),
            "markdown": str(md_path),
            "junit": str(junit_path),
        }
        return result
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
