"""Privacy Inspector routes: policy status, decisions, capture view and consents."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from pvcfo.advisor.service import list_consents, revoke_consent
from pvcfo.api.deps import app_settings, auth_context, auth_with_csrf, get_session
from pvcfo.api.helpers import actor_of, workspace_for
from pvcfo.config import Settings
from pvcfo.core.errors import GatewayUnavailableError
from pvcfo.privacy.gateway_client import GatewayClient
from pvcfo.privacy.policy import (
    active_destination,
    effective_provider,
    load_policies,
    provider_label,
)

router = APIRouter(tags=["privacy"])


def _capture_metadata(capture: dict | None) -> dict | None:
    if not isinstance(capture, dict):
        return None
    return {
        "available": bool(capture.get("available", True)),
        "reason": capture.get("reason"),
        "expires_at": capture.get("expires_at"),
        "requested_at": capture.get("requested_at"),
        "method": capture.get("method"),
        "url": capture.get("url"),
        "body_sha256": capture.get("body_sha256"),
        "capture_digest": capture.get("capture_digest"),
    }


@router.get("/v1/privacy/status")
async def privacy_status(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    policies = load_policies(settings)
    provider = effective_provider(settings)
    destination = active_destination(settings, policies.get(settings.mode if settings.mode in policies else "strict_hybrid"))
    capture_count = 0
    try:
        if settings.capture_path.is_dir():
            capture_count = len(list(settings.capture_path.glob("*.json")))
    except Exception:  # noqa: BLE001
        capture_count = 0
    gateway_available = GatewayClient(settings).health()
    policy_public = {pid: bundle.public_dict() for pid, bundle in policies.items()}
    return {
        "mode": settings.mode,
        "effective_mode": settings.effective_mode,
        "hybrid_enabled": settings.hybrid_enabled,
        "demo_mode": settings.demo_mode,
        "provider": {
            "name": provider,
            "label": provider_label(settings),
            "live": provider != "mock",
            "configured": settings.cloud_provider,
            "cloud_model": settings.cloud_model,
        },
        "destination": (
            {k: destination.get(k) for k in ("id", "provider", "label", "host", "path")}
            if destination
            else None
        ),
        "policies": policy_public,
        "disclosure": {
            "max_distinct_per_window": settings.disclosure_budget_max,
            "window_hours": settings.disclosure_window_hours,
            "max_requests_per_window": settings.disclosure_max_requests,
        },
        "capture_ttl_hours": settings.capture_ttl_hours,
        "consent_ttl_seconds": settings.consent_ttl_seconds,
        "capture_count": capture_count,
        "gateway_available": gateway_available,
    }


@router.get("/v1/privacy/policies")
async def privacy_policies(
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    policies = load_policies(settings)
    return {"policies": [bundle.public_dict() for bundle in policies.values()]}


@router.get("/v1/privacy/decisions")
async def privacy_decisions(
    limit: int = 50,
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    client = GatewayClient(settings)
    try:
        data = client.list_decisions(limit=min(max(limit, 1), 100))
    except GatewayUnavailableError:
        return {"items": [], "gateway_available": False}
    items = data.get("items")
    if items is None:
        items = data.get("decisions", [])
    return {"items": items, "gateway_available": True}


@router.get("/v1/privacy/decisions/{run_id}")
async def privacy_decision_detail(
    run_id: str,
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    client = GatewayClient(settings)
    try:
        data = client.get_decision(run_id)
    except GatewayUnavailableError as exc:
        if exc.status_code == 404:
            from pvcfo.core.errors import NotFoundError

            raise NotFoundError("Gateway decision not found") from exc
        raise
    decision = data.get("decision") if isinstance(data.get("decision"), dict) else data
    capture = data.get("capture") if isinstance(data.get("capture"), dict) else None
    if capture is None and "body_raw" in data:
        capture = {k: data.get(k) for k in ("requested_at", "expires_at", "method", "url", "headers", "body", "body_raw", "body_sha256", "capture_digest", "available", "reason")}
    if settings.demo_mode:
        # Public demo: never expose raw outbound body or headers in the browser.
        # For seeded mock/replay decisions only, show the already-masked typed DTO
        # so reviewers can inspect the allowed payload; headers and body_raw are
        # always dropped. Live captures and non-mock decisions stay restricted.
        provider = str(decision.get("provider") or "").lower()
        if (
            provider == "mock"
            and isinstance(capture, dict)
            and capture.get("available", True)
            and isinstance(capture.get("body"), dict)
        ):
            capture = {
                "available": True,
                "masked_replay": True,
                "reason": "masked_replay",
                "method": capture.get("method"),
                "url": capture.get("url"),
                "body": capture.get("body"),
                "body_sha256": capture.get("body_sha256"),
                "capture_digest": capture.get("capture_digest"),
                "requested_at": capture.get("requested_at"),
                "expires_at": capture.get("expires_at"),
                "headers": {},
            }
        else:
            capture = {
                "available": False,
                "reason": "demo_restricted",
                "capture_expired": (capture or {}).get("reason") == "capture_expired",
                "expires_at": (capture or {}).get("expires_at"),
            }
    return {"decision": decision, "capture": capture, "gateway_available": True}


@router.get("/v1/privacy/consents")
async def privacy_consents(
    limit: int = 50,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    items = list_consents(session, workspace.id, limit=limit)
    return {"items": items, "count": len(items)}


@router.post("/v1/privacy/consents/{consent_id}/revoke")
async def privacy_consent_revoke(
    consent_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    result = revoke_consent(session, settings, workspace, consent_id, actor=actor_of(context))
    session.commit()
    return result
