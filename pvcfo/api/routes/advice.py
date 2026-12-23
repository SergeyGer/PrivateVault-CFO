"""Advisory preview, consent and run routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from pvcfo.advisor.intents import intent_public_list
from pvcfo.advisor.routing import INTENT_ROUTES, route_question, routing_policy
from pvcfo.advisor.service import (
    get_advice_run,
    list_advice_runs,
    preview_advice,
    run_advice,
)
from pvcfo.api.deps import app_settings, auth_context, auth_with_csrf, get_session
from pvcfo.api.helpers import actor_of, workspace_for
from pvcfo.api.idempotency import replay, request_fingerprint, store
from pvcfo.config import Settings
from pvcfo.core.errors import DemoRestrictedError, ValidationError
from pvcfo.privacy import spec
from pvcfo.privacy.policy import effective_provider, load_policies, provider_label

router = APIRouter(tags=["advice"])


class AdviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: str
    question: str | None = Field(default=None, max_length=2000)
    params: dict[str, Any] = Field(default_factory=dict)
    mode: str | None = None
    grant_consent: bool = True
    consent_token: str | None = None
    preview_id: str | None = None


class AdvisorRouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=2000)
    intent: str | None = None
    mode: str | None = None
    consent_allowed: bool = False


@router.get("/v1/advice/intents")
async def advice_intents(
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    policies = load_policies(settings)
    policy_map = {
        policy_id: {
            "policy_id": bundle.policy_id,
            "policy_version": bundle.policy_version,
            "policy_digest": bundle.digest,
            "mode": bundle.mode,
            "purpose": bundle.purpose,
            "destinations": [
                {k: d.get(k) for k in ("id", "provider", "label", "host", "path", "models")}
                for d in bundle.destinations
            ],
        }
        for policy_id, bundle in policies.items()
    }
    provider = effective_provider(settings)
    modes = [
        {
            "id": "local_only",
            "label": "Local Only",
            "enabled": True,
            "requires_consent": False,
            "provider": "none",
            "description": "No LLM egress; local deterministic engine and local evidence only.",
        },
        {
            "id": "strict_hybrid",
            "label": "Strict Hybrid",
            "enabled": bool(settings.hybrid_enabled and "strict_hybrid" in policies),
            "requires_consent": True,
            "provider": provider,
            "description": "Only coarse typed features required for the intent; no raw text, identifiers or exact money.",
        },
        {
            "id": "controlled_hybrid",
            "label": "Controlled Hybrid",
            "enabled": bool(settings.hybrid_enabled and "controlled_hybrid" in policies),
            "requires_consent": True,
            "provider": provider,
            "description": "Opt-in bounded extra bands under a separate reviewed policy and preview.",
        },
    ]
    intents = intent_public_list()
    for item in intents:
        item["route"] = INTENT_ROUTES.get(str(item.get("id")))
    return {
        "intents": intents,
        "modes": modes,
        "policy": policy_map,
        "provider": {
            "name": provider,
            "label": provider_label(settings),
            "live": provider != "mock",
            "cloud_model": settings.cloud_model if provider != "mock" else "mock-advisor-v1",
        },
        "purpose": spec.PURPOSE,
        "horizons": list(spec.HORIZONS),
        "scenario_ids": list(spec.SCENARIO_IDS),
        "hybrid_enabled": settings.hybrid_enabled,
        "demo_mode": settings.demo_mode,
    }


@router.get("/v1/advisor/routing")
async def advisor_routing(
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    policy = routing_policy()
    policy.update(
        {
            "mode_effective": settings.effective_mode,
            "hybrid_enabled": settings.hybrid_enabled,
            "demo_mode": settings.demo_mode,
        }
    )
    return policy


@router.post("/v1/advisor/route")
async def advisor_route(
    payload: AdvisorRouteRequest,
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> dict:
    mode = payload.mode or (
        "local_only" if settings.effective_mode == "local_only" else settings.effective_mode
    )
    if mode not in ("local_only", "strict_hybrid", "controlled_hybrid"):
        raise ValidationError("Unsupported advice mode", details={"mode": mode})
    if settings.demo_mode and mode != "local_only":
        raise DemoRestrictedError("Hybrid advisory modes are disabled in the synthetic public demo")
    try:
        result = route_question(
            payload.question,
            intent=payload.intent,
            mode=mode,
            hybrid_enabled=settings.hybrid_enabled,
            consent_allowed=payload.consent_allowed,
            local_only_required=False,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    result.update({"mode": mode, "hybrid_enabled": settings.hybrid_enabled})
    return result


@router.post("/v1/advice/preview")
async def advice_preview(
    payload: AdviceRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> dict:
    if settings.demo_mode and payload.mode not in (None, "local_only"):
        raise DemoRestrictedError("Hybrid advisory modes are disabled in the synthetic public demo")
    workspace = workspace_for(session, settings, context.workspace_id)
    result = preview_advice(
        session,
        settings,
        workspace,
        intent=payload.intent,
        params=payload.params,
        question=payload.question,
        mode=payload.mode,
        grant_consent=payload.grant_consent,
        actor=actor_of(context),
    )
    session.commit()
    return result


@router.post("/v1/advice/runs", status_code=201)
async def advice_run(
    payload: AdviceRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> JSONResponse:
    if settings.demo_mode and payload.mode not in (None, "local_only"):
        raise DemoRestrictedError("Hybrid advisory modes are disabled in the synthetic public demo")
    workspace = workspace_for(session, settings, context.workspace_id)
    request_hash = request_fingerprint(
        {
            "intent": payload.intent,
            "question": payload.question,
            "params": payload.params,
            "mode": payload.mode,
            "consent_token": payload.consent_token,
            "preview_id": payload.preview_id,
        }
    )
    previous = replay(session, workspace.id, "advice.runs", idempotency_key, request_hash)
    if previous is not None:
        status_code, body = previous
        return JSONResponse(status_code=200, content=body, headers={"Idempotent-Replay": "true"})
    result = run_advice(
        session,
        settings,
        workspace,
        intent=payload.intent,
        params=payload.params,
        question=payload.question,
        mode=payload.mode,
        consent_token=payload.consent_token,
        preview_id=payload.preview_id,
        actor=actor_of(context),
    )
    store(session, workspace.id, "advice.runs", idempotency_key, request_hash, 201, result)
    session.commit()
    return JSONResponse(status_code=201, content=result)


@router.get("/v1/advice/runs")
async def advice_runs(
    limit: int = 20,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    items = list_advice_runs(session, workspace.id, limit=limit)
    return {"items": items, "count": len(items)}


@router.get("/v1/advice/runs/{run_id}")
async def advice_run_detail(
    run_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    return get_advice_run(session, workspace.id, run_id)
