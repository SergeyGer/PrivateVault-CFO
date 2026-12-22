"""Shared helpers/fakes for gateway unit tests (not a test module)."""

from __future__ import annotations

import json
import uuid
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from pvcfo.config import Settings, reload_settings
from pvcfo.core.canonical import sha256_json
from pvcfo.gateway import store
from pvcfo.gateway.app import create_app
from pvcfo.gateway.clock import Clock, iso_utc
from pvcfo.privacy.consent import issue_consent_token
from pvcfo.privacy.policy import PolicyBundle, load_policy

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_TOKEN = "test-gateway-token"
CONSENT_SECRET = "test-consent-secret"


class FakeClock(Clock):
    """Deterministic wall + monotonic clock; ``sleep`` never blocks."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2025, 1, 15, 12, 0, 0)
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

    def set(self, value: datetime) -> None:
        delta = value - self._now
        self.advance(delta)


def base_dto(intent: str = "goal_feasibility") -> dict[str, Any]:
    if intent == "goal_feasibility":
        return {
            "schema_version": "1.0",
            "intent": "goal_feasibility",
            "horizon_months": 12,
            "liquidity_runway_band": "6_to_12_months",
            "goal_share_band": "40_to_50_pct",
            "net_savings_band": "positive_medium",
            "risk_profile": "balanced",
            "scenario_ids": ["BASE"],
            "market_context": {"rate_regime": "moderate"},
        }
    if intent == "spending_summary":
        return {
            "schema_version": "1.0",
            "intent": "spending_summary",
            "horizon_months": 6,
            "net_savings_band": "positive_low",
            "dominant_category": "groceries",
            "spending_pace_band": "in_line",
        }
    if intent == "recurring_payments":
        return {
            "schema_version": "1.0",
            "intent": "recurring_payments",
            "horizon_months": 6,
            "net_savings_band": "positive_low",
            "recurring_share_band": "10_to_25_pct",
            "spending_pace_band": "in_line",
        }
    if intent == "liquidity_forecast":
        return {
            "schema_version": "1.0",
            "intent": "liquidity_forecast",
            "horizon_months": 12,
            "liquidity_runway_band": "3_to_6_months",
            "net_savings_band": "positive_medium",
            "scenario_ids": ["BASE", "INCOME_SHOCK"],
            "market_context": {"rate_regime": "moderate"},
        }
    if intent == "fx_exposure":
        return {
            "schema_version": "1.0",
            "intent": "fx_exposure",
            "horizon_months": 12,
            "fx_exposure_band": "10_to_25_pct",
            "market_context": {"rate_regime": "low"},
        }
    if intent == "portfolio_scenario":
        return {
            "schema_version": "1.0",
            "intent": "portfolio_scenario",
            "horizon_months": 24,
            "risk_profile": "balanced",
            "concentration_band": "20_to_40_pct",
            "liquidity_runway_band": "3_to_6_months",
            "scenario_ids": ["BASE", "STRESS"],
            "market_context": {"rate_regime": "moderate"},
        }
    raise ValueError(intent)


def dto(intent: str = "goal_feasibility", **overrides: Any) -> dict[str, Any]:
    value = base_dto(intent)
    value.update(overrides)
    return value


def _token_claim_subset(claims: dict[str, Any]) -> dict[str, Any]:
    required = (
        "jti",
        "workspace_id",
        "preview_id",
        "policy_id",
        "policy_version",
        "policy_digest",
        "mode",
        "purpose",
        "destination_id",
        "intent",
        "dto_digest",
        "snapshot_digest",
    )
    return {key: claims[key] for key in required if key in claims}


class Harness:
    """Temporary gateway DB + capture dir + TestClient with fake clock."""

    def __init__(
        self,
        monkeypatch,
        tmp_path: Path,
        *,
        env: dict[str, str] | None = None,
        clock: FakeClock | None = None,
        providers: dict[str, Any] | None = None,
    ) -> None:
        self.tmp_path = tmp_path
        self.db_path = tmp_path / "gateway.db"
        self.capture_dir = tmp_path / "captures"
        self.clock = clock or FakeClock()
        self.monkeypatch = monkeypatch
        values = {
            "PVC_FO_GATEWAY_DATABASE_URL": f"sqlite:///{self.db_path}",
            "PVC_FO_CAPTURE_DIR": str(self.capture_dir),
            "PVC_FO_GATEWAY_SERVICE_TOKEN": SERVICE_TOKEN,
            "PVC_FO_CONSENT_SECRET": CONSENT_SECRET,
            "PVC_FO_MOCK_PROVIDER_MODE": "valid",
            "PVC_FO_CLOUD_PROVIDER": "mock",
            "PVC_FO_LIVE_CLOUD_ENABLED": "false",
            "PVC_FO_DEEPSEEK_API_KEY": "",
            "PVC_FO_CLOUD_BASE_URL": "https://api.deepseek.com",
            "PVC_FO_CLOUD_MODEL": "deepseek-chat",
            "PVC_FO_CLOUD_TIMEOUT_SECONDS": "30",
            "PVC_FO_CLOUD_MAX_RETRIES": "1",
            "PVC_FO_CLOUD_BACKOFF_SECONDS": "0.5",
            "PVC_FO_CIRCUIT_BREAKER_FAILURES": "3",
            "PVC_FO_CIRCUIT_BREAKER_RESET_SECONDS": "60",
            "PVC_FO_CAPTURE_TTL_HOURS": "24",
            "PVC_FO_REQUEST_MAX_BYTES": "65536",
            "PVC_FO_DTO_MAX_BYTES": "4096",
            "PVC_FO_POLICY_DIR": str(REPO_ROOT / "policies"),
            "PVC_FO_SCHEMA_DIR": str(REPO_ROOT / "schemas"),
        }
        values.update(env or {})
        for key, value in values.items():
            monkeypatch.setenv(key, str(value))
        store.reset_gateway_engines()
        self.settings: Settings = reload_settings()
        self.providers = providers
        self.app = create_app(self.settings, clock=self.clock, providers=providers)
        self.client: TestClient | None = None

    def __enter__(self) -> Harness:
        self.client = TestClient(self.app)
        self.client.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.client is not None:
            self.client.__exit__(exc_type, exc, tb)
        store.reset_gateway_engines()

    @property
    def headers(self) -> dict[str, str]:
        return {"X-Service-Token": self.settings.gateway_service_token}

    def now(self) -> datetime:
        return self.clock.now()

    def now_iso(self) -> str:
        return iso_utc(self.clock.now()) or ""

    def bundle(self, policy_id: str = "strict_hybrid") -> PolicyBundle:
        return load_policy(policy_id, self.settings)

    def register(self, payload: dict[str, Any], *, headers: dict[str, str] | None = None):
        assert self.client is not None
        return self.client.post("/v1/consents", json=payload, headers=headers or self.headers)

    def revoke(self, jti: str, *, headers: dict[str, str] | None = None):
        assert self.client is not None
        return self.client.post(f"/v1/consents/{jti}/revoke", headers=headers or self.headers)

    def prepare(
        self,
        value: dict[str, Any],
        *,
        policy_id: str = "strict_hybrid",
        register: bool = True,
        claims_overrides: dict[str, Any] | None = None,
        register_overrides: dict[str, Any] | None = None,
        token_now: datetime | None = None,
        request_overrides: dict[str, Any] | None = None,
        run_id: str | None = None,
        revoke: bool = False,
    ) -> dict[str, Any]:
        bundle = self.bundle(policy_id)
        claims: dict[str, Any] = {
            "jti": f"jti-{uuid.uuid4().hex}",
            "workspace_id": "default",
            "preview_id": "preview-1",
            "policy_id": bundle.policy_id,
            "policy_version": bundle.policy_version,
            "policy_digest": bundle.digest,
            "mode": bundle.mode,
            "purpose": bundle.purpose,
            "destination_id": "mock",
            "intent": value.get("intent") if isinstance(value, dict) else None,
            "dto_digest": sha256_json(value),
            "snapshot_digest": "snapshot-1",
        }
        claims.update(claims_overrides or {})
        registration: dict[str, Any] = {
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
        registration.update(register_overrides or {})
        registration_response = None
        if register:
            registration_response = self.register(registration)
            if registration_response.status_code != 200:
                raise AssertionError(
                    f"Consent registration failed: {registration_response.status_code} "
                    f"{registration_response.text}"
                )
        token = issue_consent_token(
            _token_claim_subset(claims),
            self.settings,
            now=token_now or self.clock.now(),
        )
        request_payload: dict[str, Any] = {
            "run_id": run_id or f"run-{uuid.uuid4().hex[:12]}",
            "workspace_id": claims["workspace_id"],
            "purpose": claims["purpose"],
            "policy_id": claims["policy_id"],
            "policy_version": claims["policy_version"],
            "policy_digest": claims["policy_digest"],
            "consent_token": token,
            "destination_id": claims["destination_id"],
            "dto": value,
            "dto_digest": claims["dto_digest"],
            "snapshot_digest": claims["snapshot_digest"],
            "requested_at": self.now_iso(),
        }
        request_payload.update(request_overrides or {})
        jti = registration["jti"]
        if revoke:
            revocation = self.revoke(jti)
            if revocation.status_code != 200:
                raise AssertionError(f"Consent revoke failed: {revocation.text}")
        return {
            "request": request_payload,
            "claims": claims,
            "token": token,
            "registration": registration,
            "registration_response": registration_response,
            "jti": jti,
            "policy": bundle,
        }

    def post_execute(
        self, payload: dict[str, Any], *, headers: dict[str, str] | None = None
    ):
        assert self.client is not None
        return self.client.post(
            "/v1/gateway/execute", json=payload, headers=headers or self.headers
        )

    def execute(self, value: dict[str, Any], **prepare_kwargs: Any):
        prepared = self.prepare(value, **prepare_kwargs)
        return self.post_execute(prepared["request"])

    def execute_prepared(self, prepared: dict[str, Any]):
        return self.post_execute(prepared["request"])

    def get_decision(self, run_id: str, *, headers: dict[str, str] | None = None):
        assert self.client is not None
        return self.client.get(
            f"/v1/gateway/decisions/{run_id}", headers=headers or self.headers
        )

    def list_decisions(self, *, headers: dict[str, str] | None = None, **params: Any):
        assert self.client is not None
        return self.client.get("/v1/gateway/decisions", headers=headers or self.headers, params=params)

    def verify_audit(self, *, headers: dict[str, str] | None = None):
        assert self.client is not None
        return self.client.get("/v1/audit/verify", headers=headers or self.headers)


def execute_denied(response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "DENIED", body
    return body


def mutate(value: dict[str, Any], **changes: Any) -> dict[str, Any]:
    result = deepcopy(value)
    result.update(changes)
    return result


def raw_body(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"))
