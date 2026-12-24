"""Financial Privacy Gateway orchestration.

The service implements the fail-closed pre-send pipeline and owns no HTTP or
provider transport details beyond gluing the store, validator, capture and
provider adapters together.  Policy denials and provider outcomes are returned
as decisions (HTTP 200 at the API layer); only malformed request envelopes
raise ``GatewayRequestError``.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import new_id, sha256_hex, sha256_json
from pvcfo.core.errors import ConsentError, PVCError
from pvcfo.core.timeutil import utcfromiso
from pvcfo.gateway import store
from pvcfo.gateway.capture import (
    CaptureError,
    delete_capture,
    read_capture,
    write_capture,
)
from pvcfo.gateway.clock import (
    Clock,
    SystemClock,
    iso_utc,
    parse_requested_at,
    to_naive_utc,
)
from pvcfo.gateway.provider import (
    BaseProvider,
    OpenRouterConfig,
    ProviderCall,
    ProviderConfigurationError,
    ProviderResult,
    default_providers,
    resolve_openrouter_config,
)
from pvcfo.gateway.validation import (
    JSONReject,
    ProviderBodyError,
    build_provider_body,
    extract_proposal_from_response,
    extract_response_metadata,
    load_cloud_proposal_schema,
    parse_json_strict,
    validate_cloud_proposal,
    validate_dto_against_policy,
    validate_execute_envelope,
    validate_outbound_headers,
    validate_provider_body,
)
from pvcfo.privacy import risk as risk_gate
from pvcfo.privacy.consent import verify_consent_token
from pvcfo.privacy.policy import (
    PolicyBundle,
    PolicyError,
    active_destination,
    effective_provider,
    load_policies,
    load_policy,
)

logger = logging.getLogger("pvcfo.gateway")


class GatewayRequestError(PVCError):
    code = "INVALID_REQUEST"
    status_code = 400


class ConsentRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jti: str = Field(min_length=1, max_length=256)
    workspace_id: str = Field(min_length=1, max_length=128)
    policy_id: str = Field(min_length=1, max_length=128)
    policy_version: str = Field(min_length=1, max_length=64)
    policy_digest: str = Field(min_length=1, max_length=128)
    mode: str = Field(min_length=1, max_length=64)
    purpose: str = Field(min_length=1, max_length=128)
    destination_id: str = Field(min_length=1, max_length=128)
    intent: str = Field(min_length=1, max_length=128)
    dto_digest: str = Field(min_length=1, max_length=128)
    snapshot_digest: str = Field(min_length=1, max_length=128)
    expires_at: str = Field(min_length=1, max_length=64)
    scope: dict[str, Any] | None = None


class GatewayService:
    """Stateless-per-request service with injected settings/clock/providers."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        clock: Clock | None = None,
        providers: Mapping[str, BaseProvider] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.clock: Clock = clock or SystemClock()
        self.providers: dict[str, BaseProvider] = (
            dict(providers) if providers is not None else default_providers(self.settings, self.clock)
        )
        self.cloud_schema = load_cloud_proposal_schema(self.settings)
        store.init_gateway_db(self.settings)

    # ------------------------------------------------------------------
    # Consents
    # ------------------------------------------------------------------
    def register_consent(self, payload: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
        try:
            model = ConsentRegistration.model_validate(payload)
        except ValidationError as exc:
            raise GatewayRequestError(
                "Consent registration body is invalid", code="INVALID_REQUEST", status_code=400
            ) from exc
        try:
            expires_at = to_naive_utc(utcfromiso(model.expires_at))
        except (TypeError, ValueError) as exc:
            raise GatewayRequestError(
                "Consent registration body is invalid", code="INVALID_REQUEST", status_code=400
            ) from exc
        data = model.model_dump()
        data["expires_at"] = expires_at
        timestamp = to_naive_utc(now or self.clock.now())
        record = store.register_consent(self.settings, data, now=timestamp)
        return {"consent_id": record["consent_id"], "status": record["status"]}

    def revoke_consent(self, jti: str, *, now: datetime | None = None) -> dict[str, Any] | None:
        timestamp = to_naive_utc(now or self.clock.now())
        record = store.revoke_consent(self.settings, jti, now=timestamp)
        if record is None:
            return None
        return {"consent_id": record["consent_id"], "status": "revoked"}

    # ------------------------------------------------------------------
    # Decision queries / audit / health
    # ------------------------------------------------------------------
    def list_decisions(self, *, limit: int = 50, workspace_id: str | None = None) -> list[dict[str, Any]]:
        return store.list_decisions(self.settings, limit=limit, workspace_id=workspace_id)

    def get_decision_detail(self, run_id: str) -> dict[str, Any] | None:
        decision = store.get_decision(self.settings, run_id)
        if decision is None:
            return None
        now = self.clock.now()
        capture: dict[str, Any]
        expired = False
        if decision.get("capture_digest"):
            expires_at = None
            if decision.get("capture_expires_at"):
                try:
                    expires_at = utcfromiso(decision["capture_expires_at"])
                except ValueError:
                    expires_at = None
            capture, expired = read_capture(
                self.settings, run_id, now=now, expires_at=expires_at
            )
        elif decision.get("capture_expires_at"):
            # Defensive: capture metadata present without a digest.
            capture, expired = read_capture(
                self.settings,
                run_id,
                now=now,
                expires_at=utcfromiso(decision["capture_expires_at"]),
            )
        else:
            capture = {"available": False, "reason": "no_capture"}
        return {
            "decision": self._decision_full(decision),
            "capture": capture,
            "capture_expired": bool(expired),
        }

    def verify_audit(self) -> dict[str, Any]:
        return store.verify_audit_chain(self.settings, now=self.clock.now())

    def readiness(self) -> dict[str, Any]:
        database_ok = store.gateway_ready(self.settings)
        try:
            policies = sorted(load_policies(self.settings).keys())
        except Exception:  # noqa: BLE001 - readiness must never raise
            policies = []
        return {
            "status": "ready" if database_ok else "not_ready",
            "database": database_ok,
            "policies": policies,
        }

    # ------------------------------------------------------------------
    # Execute pipeline
    # ------------------------------------------------------------------
    def execute(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            validate_execute_envelope(payload)
            requested_dt = parse_requested_at(payload.get("requested_at"))
        except ValueError as exc:
            raise GatewayRequestError(
                "Execute request envelope is invalid", code="INVALID_REQUEST", status_code=400
            ) from exc

        dto = payload.get("dto")
        try:
            actual_dto_digest: str | None = sha256_json(dto)
        except (TypeError, ValueError):
            actual_dto_digest = None
        now = to_naive_utc(self.clock.now())
        run_id = payload["run_id"]
        workspace_id = payload["workspace_id"]
        provider_name = effective_provider(self.settings)

        # Idempotency is checked before policy/consent/provider work so a
        # legitimate retry returns the persisted decision even if its token or
        # request timestamp has since aged out.
        existing = store.get_decision(self.settings, run_id)
        if existing is not None:
            if (
                existing.get("workspace_id") == workspace_id
                and actual_dto_digest is not None
                and existing.get("dto_digest") == actual_dto_digest
            ):
                logger.info(
                    "gateway_decision_replay run_id=%s decision_id=%s state=%s",
                    run_id,
                    existing.get("decision_id"),
                    existing.get("state"),
                )
                return self._decision_response(existing)
            return self._conflict_response(payload, requested_dt, actual_dto_digest, now)

        bundle: PolicyBundle | None = None
        disclosure: dict[str, Any] | None = None
        claims: dict[str, Any] | None = None
        model_id: str | None = None
        openrouter_config: OpenRouterConfig | None = None
        risk_detail: dict[str, Any] | None = None

        def finish(state: str, reasons: list[str], **overrides: Any) -> dict[str, Any]:
            return self._finalize(
                payload=payload,
                dto=dto,
                requested_dt=requested_dt,
                actual_dto_digest=actual_dto_digest,
                state=state,
                reasons=reasons,
                bundle=overrides.pop("bundle", bundle),
                disclosure=overrides.pop("disclosure", disclosure),
                claims=overrides.pop("claims", claims),
                provider_name=overrides.pop("provider_name", provider_name),
                model_id=overrides.pop("model_id", model_id),
                risk_detail=overrides.pop("risk_detail", risk_detail),
                **overrides,
            )

        # 1. Policy must be loadable, current and bound by version/digest.
        try:
            bundle = load_policy(str(payload["policy_id"]), self.settings)
        except (PolicyError, OSError, ValueError):
            return finish("DENIED", ["POLICY_UNAVAILABLE"], bundle=None)
        policy_problems: list[str] = []
        if (
            str(payload["policy_version"]) != bundle.policy_version
            or str(payload["policy_digest"]) != bundle.digest
        ):
            policy_problems.append("POLICY_DIGEST_MISMATCH")
        if str(payload["purpose"]) != bundle.purpose:
            policy_problems.append("CONSENT_SCOPE_MISMATCH")
        if policy_problems:
            return finish("DENIED", policy_problems, bundle=bundle)

        # 2. DTO schema / allowlists / bytes / PII / digest.
        dto_problems = validate_dto_against_policy(
            bundle,
            dto,
            str(payload["dto_digest"]),
            max_bytes=self.settings.dto_max_bytes,
        )
        if dto_problems:
            return finish("DENIED", dto_problems, bundle=bundle)

        # 3. Consent token signature/expiry and claims.
        token = str(payload.get("consent_token") or "")
        if not token.strip():
            return finish("DENIED", ["CONSENT_MISSING"], bundle=bundle)
        try:
            claims = verify_consent_token(token, self.settings, now=now)
        except ConsentError as exc:
            cause_code = getattr(getattr(exc, "__cause__", None), "code", None)
            reason = "CONSENT_EXPIRED" if cause_code == "TOKEN_EXPIRED" else "CONSENT_INVALID"
            return finish("DENIED", [reason], bundle=bundle)
        except Exception:  # noqa: BLE001 - all token failures fail closed
            return finish("DENIED", ["CONSENT_INVALID"], bundle=bundle)

        intent = dto.get("intent") if isinstance(dto, dict) else None
        expected_scope: dict[str, Any] = {
            "workspace_id": payload["workspace_id"],
            "policy_id": payload["policy_id"],
            "policy_version": payload["policy_version"],
            "policy_digest": payload["policy_digest"],
            "mode": bundle.mode,
            "purpose": payload["purpose"],
            "destination_id": payload["destination_id"],
            "intent": intent,
            "dto_digest": actual_dto_digest,
            "snapshot_digest": payload["snapshot_digest"],
        }
        if any(claims.get(key) != value for key, value in expected_scope.items()):
            return finish("DENIED", ["CONSENT_SCOPE_MISMATCH"], bundle=bundle, claims=claims)

        # 4. Gateway consent record: exists, active, unexpired, unrevoked, scoped.
        jti = str(claims.get("jti"))
        record = store.get_consent(self.settings, jti)
        if record is None:
            return finish("DENIED", ["CONSENT_MISSING"], bundle=bundle, claims=claims)
        if record.get("status") == "revoked" or record.get("revoked_at"):
            return finish("DENIED", ["CONSENT_REVOKED"], bundle=bundle, claims=claims)
        try:
            record_expiry = to_naive_utc(utcfromiso(str(record.get("expires_at"))))
        except (TypeError, ValueError):
            return finish("DENIED", ["CONSENT_INVALID"], bundle=bundle, claims=claims)
        if now >= record_expiry:
            return finish("DENIED", ["CONSENT_EXPIRED"], bundle=bundle, claims=claims)
        if any(record.get(key) != value for key, value in expected_scope.items()):
            return finish("DENIED", ["CONSENT_SCOPE_MISMATCH"], bundle=bundle, claims=claims)
        record_scope = record.get("scope")
        if isinstance(record_scope, dict):
            for key, value in record_scope.items():
                if key in expected_scope and value != expected_scope[key]:
                    return finish(
                        "DENIED", ["CONSENT_SCOPE_MISMATCH"], bundle=bundle, claims=claims
                    )
                if (
                    key == "preview_id"
                    and claims.get("preview_id") is not None
                    and str(claims.get("preview_id")) != str(value)
                ):
                    return finish(
                        "DENIED", ["CONSENT_SCOPE_MISMATCH"], bundle=bundle, claims=claims
                    )

        # 5. Destination allowlist and gateway-active provider match.
        destination = bundle.destination(str(payload["destination_id"]))
        if destination is None:
            return finish("DENIED", ["DESTINATION_DENIED"], bundle=bundle, claims=claims)
        active = active_destination(self.settings, bundle)
        if (
            active is None
            or active.get("id") != payload["destination_id"]
            or active.get("provider") != provider_name
        ):
            return finish("DENIED", ["DESTINATION_NOT_CONFIGURED"], bundle=bundle, claims=claims)
        provider = self.providers.get(provider_name)
        if provider is None:
            return finish("DENIED", ["DESTINATION_NOT_CONFIGURED"], bundle=bundle, claims=claims)
        if provider_name == "openrouter":
            try:
                openrouter_config = resolve_openrouter_config(self.settings)
            except ProviderConfigurationError:
                return finish(
                    "DENIED",
                    ["PROVIDER_CONFIG_INVALID"],
                    bundle=bundle,
                    claims=claims,
                    provider_name=provider_name,
                )
        models = list(active.get("models") or [])
        if provider_name == "mock":
            model_id = str(models[0]) if models else None
        else:
            configured_model = str(getattr(self.settings, "cloud_model", "") or "")
            model_id = configured_model if configured_model in models else None
        if model_id and openrouter_config is not None:
            if model_id not in openrouter_config.model_allowlist:
                model_id = None
        if not model_id:
            return finish("DENIED", ["DESTINATION_NOT_CONFIGURED"], bundle=bundle, claims=claims)
        try:
            url = provider.build_url(active)
        except (ProviderConfigurationError, ValueError):
            return finish("DENIED", ["DESTINATION_NOT_CONFIGURED"], bundle=bundle, claims=claims)
        if token and token in url:
            return finish("DENIED", ["DESTINATION_NOT_CONFIGURED"], bundle=bundle, claims=claims)

        # 6. Request freshness / skew bound by policy limits.
        limits = bundle.limits()
        policy_ttl = int(limits.get("request_ttl_seconds", self.settings.request_ttl_seconds))
        configured_ttl = int(self.settings.request_ttl_seconds)
        ttl_seconds = (
            min(policy_ttl, configured_ttl) if configured_ttl > 0 else policy_ttl
        )
        skew_seconds = int(limits.get("request_max_skew_seconds", 30))
        if requested_dt <= now - timedelta(seconds=ttl_seconds) or requested_dt > now + timedelta(
            seconds=skew_seconds
        ):
            return finish("DENIED", ["REQUEST_EXPIRED"], bundle=bundle, claims=claims)

        # 7. Fixed provider body/header/URL validation before any budget use/send.
        body_options: dict[str, Any] = {}
        if provider_name == "openrouter" and openrouter_config is not None:
            body_options = {
                "provider": "openrouter",
                "openrouter_provider_allowlist": openrouter_config.provider_allowlist,
                "structured_outputs": openrouter_config.structured_outputs,
                "proposal_schema": self.cloud_schema,
            }
        try:
            body_text = build_provider_body(dto, model_id=model_id, **body_options)
            validate_provider_body(
                body_text,
                dto=dto,
                model_id=model_id,
                allowed_models=models,
                **body_options,
            )
        except (ProviderBodyError, ValueError):
            return finish(
                "DENIED",
                ["PROVIDER_ERROR"],
                bundle=bundle,
                claims=claims,
                provider_name=provider_name,
                model_id=model_id,
            )
        try:
            actual_headers = provider.build_headers()
            validate_outbound_headers(
                actual_headers, forbidden_values=(token, str(payload["run_id"]))
            )
        except (ProviderConfigurationError, ProviderBodyError, ValueError):
            return finish(
                "DENIED",
                ["DESTINATION_NOT_CONFIGURED"],
                bundle=bundle,
                claims=claims,
                provider_name=provider_name,
                model_id=model_id,
            )

        # 7b. High-risk disclosure gate (fail closed before budget/provider).
        try:
            risk_thresholds = risk_gate.load_risk_thresholds()
        except risk_gate.RiskConfigurationError as exc:
            return finish(
                "DENIED",
                [risk_gate.REASON_CONFIG_UNAVAILABLE],
                bundle=bundle,
                claims=claims,
                provider_name=provider_name,
                model_id=model_id,
                risk_detail={
                    "allowed": False,
                    "error": "thresholds unavailable",
                    "detail": str(exc),
                },
            )
        risk_window_hours = max(
            int((risk_thresholds.thresholds.get("differencing") or {}).get("window_hours", 24)),
            int((risk_thresholds.thresholds.get("linkability") or {}).get("window_hours", 24)),
        )
        risk_history = store.disclosure_risk_history(
            self.settings,
            workspace_id=workspace_id,
            since=now - timedelta(hours=risk_window_hours),
            profile_key=payload.get("profile_key") if isinstance(payload.get("profile_key"), str) else None,
        )
        risk_decision = risk_gate.evaluate_gateway_risk(
            dto=dto if isinstance(dto, dict) else {},
            risk_context=payload.get("risk_context"),
            history=risk_history,
            thresholds=risk_thresholds,
            signing_secret=self.settings.consent_secret,
            profile_key=payload.get("profile_key") if isinstance(payload.get("profile_key"), str) else None,
        )
        risk_detail = risk_decision.detail
        if not risk_decision.allowed:
            return finish(
                "DENIED",
                list(risk_decision.reasons) or [risk_gate.REASON_CONFIG_UNAVAILABLE],
                bundle=bundle,
                claims=claims,
                provider_name=provider_name,
                model_id=model_id,
                risk_detail=risk_detail,
            )

        # 8. Atomic disclosure budget reservation (before provider call).
        max_distinct, window_hours, max_requests = self._budget_values(bundle)
        reservation = store.reserve_disclosure(
            self.settings,
            workspace_id=workspace_id,
            purpose=str(payload["purpose"]),
            dto_digest=str(actual_dto_digest),
            run_id=run_id,
            now=now,
            max_distinct=max_distinct,
            window_hours=window_hours,
            max_requests=max_requests,
        )
        disclosure = self._disclosure_view(reservation)
        if not reservation.get("allowed"):
            reason = str(reservation.get("reason") or "DISCLOSURE_BUDGET_EXCEEDED")
            return finish(
                "DENIED",
                [reason],
                bundle=bundle,
                claims=claims,
                disclosure=disclosure,
                provider_name=provider_name,
                model_id=model_id,
            )

        # 9. Capture actual outbound body + redacted fixed headers, then call provider.
        result: ProviderResult | None = None
        capture_meta: dict[str, Any] | None = None
        if getattr(provider, "is_circuit_open", lambda: False)():
            result = ProviderResult(
                outcome="circuit_open",
                attempts=0,
                retries=0,
                latency_ms=0,
                circuit_open=True,
                reason_code="CIRCUIT_OPEN",
            )
        else:
            send_now = to_naive_utc(self.clock.now())
            try:
                capture_meta = write_capture(
                    self.settings,
                    run_id=run_id,
                    method="POST",
                    url=url,
                    headers=actual_headers,
                    body_text=body_text,
                    now=send_now,
                    ttl_seconds=self.settings.capture_ttl_seconds(),
                    secret_values=(
                        str(getattr(self.settings, "deepseek_api_key", "") or ""),
                        str(getattr(self.settings, "openrouter_api_key", "") or ""),
                        self.settings.gateway_service_token,
                        self.settings.consent_secret,
                        token,
                    ),
                )
            except CaptureError:
                return finish(
                    "DENIED",
                    ["PROVIDER_ERROR"],
                    bundle=bundle,
                    claims=claims,
                    disclosure=disclosure,
                    provider_name=provider_name,
                    model_id=model_id,
                )
            provider_call = ProviderCall(
                url=url,
                headers=actual_headers,
                body_text=body_text,
                model_id=model_id or "",
                timeout_seconds=float(self.settings.cloud_timeout_seconds),
            )
            try:
                result = provider.call(provider_call)
            except Exception:  # noqa: BLE001 - a provider bug must not leak or crash
                result = ProviderResult(
                    outcome="unavailable",
                    attempts=0,
                    retries=0,
                    latency_ms=0,
                    reason_code="PROVIDER_UNAVAILABLE",
                )
            if result.outcome == "circuit_open" and result.attempts == 0:
                delete_capture(self.settings, run_id)
                capture_meta = None

        response_digest: str | None = None
        proposal: dict[str, Any] | None = None
        response_metadata: dict[str, Any] = {}
        if result.outcome == "response":
            response_bytes = result.response_body or b""
            response_digest = sha256_hex(response_bytes)
            try:
                response_obj = parse_json_strict(response_bytes)
            except JSONReject:
                state, reasons = "REJECTED_RESPONSE", ["INVALID_JSON"]
            else:
                response_metadata = extract_response_metadata(response_obj)
                candidate, error = extract_proposal_from_response(response_obj)
                if error is not None:
                    state, reasons = "REJECTED_RESPONSE", [error]
                else:
                    proposal_errors = validate_cloud_proposal(
                        candidate, dto, self.cloud_schema  # type: ignore[arg-type]
                    )
                    if proposal_errors:
                        state, reasons = "REJECTED_RESPONSE", [proposal_errors[0]]
                    else:
                        state, reasons = "RESPONSE_VALIDATED", []
                        proposal = candidate  # type: ignore[assignment]
        else:
            state = "DEGRADED_LOCAL"
            reasons = [result.reason_code or "PROVIDER_ERROR"]

        provider_audit = self._provider_audit(
            provider_name=provider_name,
            model_id=model_id,
            openrouter_config=openrouter_config,
            result=result,
            body_text=body_text,
            response_metadata=response_metadata,
        )
        return finish(
            state,
            reasons,
            bundle=bundle,
            claims=claims,
            disclosure=disclosure,
            provider_name=provider_name,
            model_id=model_id,
            proposal=proposal,
            response_digest=response_digest,
            capture_meta=capture_meta,
            provider_result=result,
            provider_audit=provider_audit,
        )

    # ------------------------------------------------------------------
    # Decision construction / persistence
    # ------------------------------------------------------------------
    def _computed_openrouter_cost(
        self, model_id: str | None, usage: dict[str, Any]
    ) -> float | None:
        """Compute cost from optional configured per-1M-token pricing."""
        if not model_id:
            return None
        raw = str(getattr(self.settings, "openrouter_pricing", "") or "").strip()
        if not raw:
            return None
        try:
            pricing = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(pricing, dict):
            return None
        entry = pricing.get(model_id)
        if not isinstance(entry, dict):
            return None
        prompt_rate = entry.get("prompt")
        completion_rate = entry.get("completion")
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            and float(value) >= 0
            for value in (prompt_rate, completion_rate, prompt_tokens, completion_tokens)
        ):
            return None
        computed = (
            float(prompt_tokens) * float(prompt_rate)
            + float(completion_tokens) * float(completion_rate)
        ) / 1_000_000.0
        return round(computed, 8)

    def _provider_audit(
        self,
        *,
        provider_name: str | None,
        model_id: str | None,
        openrouter_config: OpenRouterConfig | None,
        result: ProviderResult,
        body_text: str,
        response_metadata: dict[str, Any],
    ) -> dict[str, Any]:
        usage = dict(response_metadata.get("usage") or {})
        reported = usage.get("cost_reported_usd")
        computed = self._computed_openrouter_cost(model_id, usage) if provider_name == "openrouter" else None
        if reported is None:
            total_cost = computed
        else:
            total_cost = reported
        cost = {
            "reported_usd": reported,
            "computed_usd": computed,
            "total_usd": total_cost,
            "source": (
                "usage.cost"
                if reported is not None
                else ("pricing" if computed is not None else None)
            ),
            "pricing_configured": computed is not None,
        }
        usage["cost_computed_usd"] = computed
        usage["cost_usd"] = total_cost
        actual_model = response_metadata.get("actual_model")
        if actual_model is None and result.outcome == "response":
            actual_model = model_id
        model_config: dict[str, Any]
        if openrouter_config is not None:
            model_config = openrouter_config.audit_dict()
        else:
            model_config = {
                "model": model_id,
                "provider": provider_name,
                "structured_output_mode": "json_object",
                "fallback_models": False,
            }
        return {
            "provider": provider_name,
            "requested_model": model_id,
            "actual_provider": response_metadata.get("actual_provider"),
            "actual_model": actual_model,
            "model_config": model_config,
            "usage": usage,
            "cost": cost,
            "prompt_logging": (
                openrouter_config.prompt_logging if openrouter_config is not None else False
            ),
            "safety_retention": (
                openrouter_config.safety_retention if openrouter_config is not None else False
            ),
            "request_body_sha256": sha256_hex(body_text),
            "response_digest": (
                sha256_hex(result.response_body) if result.response_body is not None else None
            ),
            "latency_ms": int(result.latency_ms),
            "attempts": int(result.attempts),
            "retries": int(result.retries),
            "circuit_open": bool(result.circuit_open),
        }

    def _finalize(
        self,
        *,
        payload: dict[str, Any],
        dto: Any,
        requested_dt: datetime,
        actual_dto_digest: str | None,
        state: str,
        reasons: list[str],
        bundle: PolicyBundle | None,
        disclosure: dict[str, Any] | None,
        claims: dict[str, Any] | None,
        provider_name: str | None,
        model_id: str | None,
        proposal: dict[str, Any] | None = None,
        response_digest: str | None = None,
        capture_meta: dict[str, Any] | None = None,
        provider_result: ProviderResult | None = None,
        provider_audit: dict[str, Any] | None = None,
        risk_detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        decided_at = to_naive_utc(self.clock.now())
        if disclosure is None:
            disclosure = self._snapshot_disclosure(
                bundle,
                workspace_id=str(payload["workspace_id"]),
                purpose=str(payload["purpose"]),
                dto_digest=actual_dto_digest,
                now=decided_at,
            )
        decision = self._build_decision(
            payload=payload,
            dto=dto,
            requested_dt=requested_dt,
            actual_dto_digest=actual_dto_digest,
            state=state,
            reasons=reasons,
            bundle=bundle,
            disclosure=disclosure,
            claims=claims,
            provider_name=provider_name,
            model_id=model_id,
            proposal=proposal,
            response_digest=response_digest,
            capture_meta=capture_meta,
            provider_result=provider_result,
            provider_audit=provider_audit,
            risk_detail=risk_detail,
            decided_at=decided_at,
        )
        try:
            stored = store.insert_decision(
                self.settings,
                decision,
                event_payload=self._event_payload(decision),
                now=decided_at,
            )
        except store.DecisionExistsError:
            existing = store.get_decision(self.settings, decision["run_id"])
            if (
                existing is not None
                and existing.get("workspace_id") == decision["workspace_id"]
                and actual_dto_digest is not None
                and existing.get("dto_digest") == actual_dto_digest
            ):
                return self._decision_response(existing)
            return self._conflict_response(payload, requested_dt, actual_dto_digest, decided_at)
        logger.info(
            "gateway_decision run_id=%s decision_id=%s state=%s reasons=%s policy_id=%s "
            "destination_id=%s provider=%s",
            decision["run_id"],
            decision["decision_id"],
            decision["state"],
            ",".join(decision["reasons"]),
            decision["policy_id"],
            decision["destination_id"],
            decision["provider"],
        )
        return self._decision_response(stored)

    def _build_decision(
        self,
        *,
        payload: dict[str, Any],
        dto: Any,
        requested_dt: datetime,
        actual_dto_digest: str | None,
        state: str,
        reasons: list[str],
        bundle: PolicyBundle | None,
        disclosure: dict[str, Any],
        claims: dict[str, Any] | None,
        provider_name: str | None,
        model_id: str | None,
        proposal: dict[str, Any] | None,
        response_digest: str | None,
        capture_meta: dict[str, Any] | None,
        provider_result: ProviderResult | None,
        provider_audit: dict[str, Any] | None,
        risk_detail: dict[str, Any] | None,
        decided_at: datetime,
    ) -> dict[str, Any]:
        intent: str | None = None
        if isinstance(dto, dict) and isinstance(dto.get("intent"), str):
            intent = dto["intent"]
        canonical_request = {
            "run_id": payload["run_id"],
            "workspace_id": payload["workspace_id"],
            "profile_key": payload.get("profile_key"),
            "purpose": payload["purpose"],
            "policy_id": payload["policy_id"],
            "policy_version": payload["policy_version"],
            "policy_digest": payload["policy_digest"],
            "destination_id": payload["destination_id"],
            "intent": intent,
            "dto_digest": actual_dto_digest or payload["dto_digest"],
            "snapshot_digest": payload["snapshot_digest"],
        }
        capture_digest = capture_meta.get("capture_digest") if capture_meta else None
        capture_expires_at = capture_meta.get("capture_expires_at") if capture_meta else None
        result = provider_result
        detail: dict[str, Any] = {}
        if provider_audit is not None:
            detail["provider_audit"] = provider_audit
        if risk_detail is not None:
            detail["risk"] = risk_detail
        return {
            "decision_id": new_id(),
            "run_id": payload["run_id"],
            "workspace_id": payload["workspace_id"],
            "profile_key": payload.get("profile_key"),
            "purpose": payload["purpose"],
            "policy_id": payload["policy_id"],
            "policy_version": payload["policy_version"],
            "policy_digest": payload["policy_digest"],
            "mode": bundle.mode if bundle is not None else None,
            "destination_id": payload["destination_id"],
            "provider": provider_name,
            "model_id": model_id,
            "intent": intent,
            "dto_digest": actual_dto_digest or str(payload["dto_digest"]),
            "snapshot_digest": str(payload["snapshot_digest"]),
            "state": state,
            "reasons": list(reasons),
            "decision_at": decided_at,
            "requested_at": requested_dt,
            "consent_jti": str(claims.get("jti")) if claims else None,
            "request_digest": sha256_json(canonical_request),
            "disclosure": disclosure,
            "proposal": proposal,
            "response_digest": response_digest,
            "capture_digest": capture_digest,
            "capture_expires_at": capture_expires_at,
            "provider_attempts": int(result.attempts) if result is not None else 0,
            "retries": int(result.retries) if result is not None else 0,
            "circuit_open": bool(result.circuit_open) if result is not None else False,
            "latency_ms": int(result.latency_ms) if result is not None else 0,
            "detail": detail or None,
            "created_at": decided_at,
            "updated_at": decided_at,
        }

    def _event_payload(self, decision: dict[str, Any]) -> dict[str, Any]:
        return {
            "decision_id": decision["decision_id"],
            "run_id": decision["run_id"],
            "workspace_id": decision["workspace_id"],
            "state": decision["state"],
            "reasons": list(decision["reasons"]),
            "policy_id": decision["policy_id"],
            "policy_version": decision["policy_version"],
            "policy_digest": decision["policy_digest"],
            "mode": decision.get("mode"),
            "destination_id": decision["destination_id"],
            "provider": decision.get("provider"),
            "model_id": decision.get("model_id"),
            "intent": decision.get("intent"),
            "dto_digest": decision["dto_digest"],
            "snapshot_digest": decision["snapshot_digest"],
            "disclosure": decision.get("disclosure") or {},
            "proposal": decision.get("proposal"),
            "response_digest": decision.get("response_digest"),
            "capture_digest": decision.get("capture_digest"),
            "capture_expires_at": iso_utc(decision.get("capture_expires_at")),
            "provider_attempts": int(decision.get("provider_attempts") or 0),
            "retries": int(decision.get("retries") or 0),
            "circuit_open": bool(decision.get("circuit_open")),
            "latency_ms": int(decision.get("latency_ms") or 0),
            "provider_audit": (decision.get("detail") or {}).get("provider_audit"),
            "risk": (
                {
                    key: (decision.get("detail") or {}).get("risk", {}).get(key)
                    for key in (
                        "thresholds_version",
                        "thresholds_sha256",
                        "allowed",
                        "classes",
                        "history_requests",
                    )
                }
                if isinstance((decision.get("detail") or {}).get("risk"), dict)
                else None
            ),
            "decision_at": iso_utc(decision.get("decision_at")),
            "requested_at": iso_utc(decision.get("requested_at")),
            "consent_jti": decision.get("consent_jti"),
        }

    def _conflict_response(
        self,
        payload: dict[str, Any],
        requested_dt: datetime,
        actual_dto_digest: str | None,
        now: datetime,
    ) -> dict[str, Any]:
        decided_at = to_naive_utc(now)
        disclosure = self._snapshot_disclosure(
            None,
            workspace_id=str(payload["workspace_id"]),
            purpose=str(payload["purpose"]),
            dto_digest=actual_dto_digest,
            now=decided_at,
        )
        dto = payload.get("dto")
        decision = self._build_decision(
            payload=payload,
            dto=dto,
            requested_dt=requested_dt,
            actual_dto_digest=actual_dto_digest,
            state="DENIED",
            reasons=["RUN_ID_CONFLICT"],
            bundle=None,
            disclosure=disclosure,
            claims=None,
            provider_name=effective_provider(self.settings),
            model_id=None,
            proposal=None,
            response_digest=None,
            capture_meta=None,
            provider_result=None,
            provider_audit=None,
            risk_detail=None,
            decided_at=decided_at,
        )
        event_payload = self._event_payload(decision)
        event_payload["conflict"] = True
        store.append_policy_event(
            self.settings,
            event_type="decision_conflict",
            payload=event_payload,
            now=decided_at,
            decision_id=decision["decision_id"],
            run_id=decision["run_id"],
            workspace_id=decision["workspace_id"],
        )
        logger.info(
            "gateway_decision run_id=%s decision_id=%s state=DENIED reasons=RUN_ID_CONFLICT",
            decision["run_id"],
            decision["decision_id"],
        )
        return self._decision_response(decision)

    # ------------------------------------------------------------------
    # Disclosure helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _tighten(policy_value: int, configured_value: int) -> int:
        return min(policy_value, configured_value) if configured_value > 0 else policy_value

    def _budget_values(self, bundle: PolicyBundle | None) -> tuple[int, int, int]:
        """Return effective (distinct, window_hours, requests); config may only tighten."""
        if bundle is None:
            return (
                int(self.settings.disclosure_budget_max),
                int(self.settings.disclosure_window_hours),
                int(self.settings.disclosure_max_requests),
            )
        budget = bundle.limits().get("disclosure_budget") or {}
        policy_distinct = int(
            budget.get("max_distinct_per_window", self.settings.disclosure_budget_max)
        )
        policy_window = int(budget.get("window_hours", self.settings.disclosure_window_hours))
        policy_requests = int(
            budget.get("max_requests_per_window", self.settings.disclosure_max_requests)
        )
        return (
            self._tighten(policy_distinct, int(self.settings.disclosure_budget_max)),
            self._tighten(policy_window, int(self.settings.disclosure_window_hours)),
            self._tighten(policy_requests, int(self.settings.disclosure_max_requests)),
        )

    def _budget_limits(self, bundle: PolicyBundle | None) -> tuple[int, int]:
        max_distinct, window_hours, _max_requests = self._budget_values(bundle)
        return max_distinct, window_hours

    def _snapshot_disclosure(
        self,
        bundle: PolicyBundle | None,
        *,
        workspace_id: str,
        purpose: str,
        dto_digest: str | None,
        now: datetime,
    ) -> dict[str, Any]:
        max_distinct, window_hours = self._budget_limits(bundle)
        snapshot = store.disclosure_snapshot(
            self.settings,
            workspace_id=workspace_id,
            purpose=purpose,
            now=now,
            max_distinct=max_distinct,
            window_hours=window_hours,
            dto_digest=dto_digest,
        )
        return self._disclosure_view(snapshot)

    @staticmethod
    def _disclosure_view(summary: dict[str, Any]) -> dict[str, Any]:
        return {
            "record_id": summary.get("record_id"),
            "reused": bool(summary.get("reused")),
            "distinct_used": int(summary.get("distinct_used") or 0),
            "limit": int(summary.get("limit") or 0),
            "window_hours": int(summary.get("window_hours") or 0),
        }

    # ------------------------------------------------------------------
    # Response shapes
    # ------------------------------------------------------------------
    @staticmethod
    def _decision_response(decision: dict[str, Any]) -> dict[str, Any]:
        response: dict[str, Any] = {
            "decision_id": decision["decision_id"],
            "run_id": decision["run_id"],
            "state": decision["state"],
            "reasons": list(decision.get("reasons") or []),
            "policy_id": decision["policy_id"],
            "policy_version": decision["policy_version"],
            "policy_digest": decision["policy_digest"],
            "dto_digest": decision["dto_digest"],
            "destination_id": decision["destination_id"],
            "provider": decision.get("provider"),
            "model_id": decision.get("model_id"),
            "disclosure": dict(decision.get("disclosure") or {}),
            "provider_attempts": int(decision.get("provider_attempts") or 0),
            "latency_ms": int(decision.get("latency_ms") or 0),
            "retries": int(decision.get("retries") or 0),
            "circuit_open": bool(decision.get("circuit_open")),
            "decision_at": iso_utc(decision.get("decision_at")),
        }
        detail = decision.get("detail") if isinstance(decision.get("detail"), dict) else None
        provider_audit = detail.get("provider_audit") if detail else None
        if isinstance(provider_audit, dict):
            response["provider_audit"] = provider_audit
            if isinstance(provider_audit.get("usage"), dict):
                response["usage"] = provider_audit["usage"]
            if isinstance(provider_audit.get("cost"), dict):
                response["cost"] = provider_audit["cost"]
                if provider_audit["cost"].get("total_usd") is not None:
                    response["cost_usd"] = provider_audit["cost"]["total_usd"]
            if isinstance(provider_audit.get("model_config"), dict):
                response["model_config"] = provider_audit["model_config"]
            response["actual_provider"] = provider_audit.get("actual_provider")
            response["actual_model"] = provider_audit.get("actual_model")
            response["request_body_sha256"] = provider_audit.get("request_body_sha256")
        if decision.get("proposal") is not None:
            response["proposal"] = decision["proposal"]
        if decision.get("response_digest") is not None:
            response["response_digest"] = decision["response_digest"]
        if decision.get("capture_digest") is not None:
            response["capture_digest"] = decision["capture_digest"]
        if decision.get("capture_expires_at") is not None:
            response["capture_expires_at"] = iso_utc(decision["capture_expires_at"])
        return response

    @staticmethod
    def _decision_full(decision: dict[str, Any]) -> dict[str, Any]:
        full = GatewayService._decision_response(decision)
        for key in (
            "workspace_id",
            "profile_key",
            "purpose",
            "mode",
            "intent",
            "snapshot_digest",
            "requested_at",
            "consent_jti",
            "request_digest",
            "created_at",
            "updated_at",
        ):
            if key in decision:
                value = decision[key]
                if key in {"requested_at", "created_at", "updated_at"}:
                    value = iso_utc(value)
                full[key] = value
        return full
