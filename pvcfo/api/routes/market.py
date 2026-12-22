"""Public market/rate status and refresh routes (no private inputs)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from pvcfo.api.deps import app_settings, auth_context, auth_with_csrf, get_session, not_demo
from pvcfo.api.helpers import actor_of, workspace_for
from pvcfo.audit.service import append_audit_event
from pvcfo.config import Settings
from pvcfo.market.service import market_status, refresh_public_market_data

router = APIRouter(tags=["market"])


class MarketRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str | None = None


@router.get("/v1/market/status")
async def get_market_status(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    workspace_for(session, settings, context.workspace_id)
    return market_status(session, as_of=settings.as_of, settings=settings)


@router.post("/v1/market/refresh")
async def refresh_market(
    payload: MarketRefreshRequest | None = None,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
    _: None = Depends(not_demo),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    provider = (payload.provider if payload else None) or settings.market_provider
    result = refresh_public_market_data(session, provider=provider, as_of=settings.as_of, settings=settings)
    append_audit_event(
        session,
        workspace.id,
        "market.refreshed",
        actor=actor_of(context),
        payload={
            "provider": result.get("provider"),
            "rows_written": result.get("rows_written"),
            "effective_date": result.get("effective_date"),
            "digest": result.get("digest"),
            "live": result.get("live"),
        },
        settings=settings,
    )
    session.commit()
    return result
