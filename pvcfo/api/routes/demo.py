"""Demo/synthetic status endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from pvcfo.api.deps import app_settings, auth_context
from pvcfo.config import Settings
from pvcfo.privacy.policy import provider_label

router = APIRouter(tags=["demo"])


@router.get("/v1/demo/status")
async def demo_status(settings: Settings = Depends(app_settings), context=Depends(auth_context)) -> dict:
    restrictions = []
    if settings.demo_mode:
        restrictions = [
            "uploads_disabled",
            "live_cloud_disabled",
            "benchmark_runs_disabled",
            "security_lab_runs_disabled",
            "market_refresh_disabled",
            "read_only_evidence",
        ]
    return {
        "demo_mode": settings.demo_mode,
        "synthetic_data": True,
        "restrictions": restrictions,
        "profile": settings.profile,
        "as_of": settings.as_of.isoformat(),
        "provider_label": provider_label(settings),
    }
