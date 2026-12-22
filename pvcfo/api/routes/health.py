"""Liveness/readiness endpoints."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from pvcfo import __version__
from pvcfo.api.deps import app_settings
from pvcfo.config import Settings
from pvcfo.core.timeutil import utcnow
from pvcfo.db.session import database_ready
from pvcfo.privacy.policy import effective_provider, load_policies

router = APIRouter(tags=["health"])


def _check_qdrant(settings: Settings) -> tuple[bool, str]:
    try:
        headers = {"api-key": settings.qdrant_api_key} if settings.qdrant_api_key else {}
        response = httpx.get(f"{settings.qdrant_url.rstrip('/')}/collections", headers=headers, timeout=1.5)
        return response.status_code == 200, f"http_{response.status_code}"
    except Exception as exc:  # noqa: BLE001
        return False, type(exc).__name__


def _check_gateway(settings: Settings) -> tuple[bool, str]:
    try:
        response = httpx.get(f"{settings.gateway_url.rstrip('/')}/health/live", timeout=1.5)
        return response.status_code == 200, f"http_{response.status_code}"
    except Exception as exc:  # noqa: BLE001
        return False, type(exc).__name__


def _check_masking(settings: Settings) -> tuple[bool, str]:
    if not settings.masking_url:
        return True, "in_process"
    try:
        response = httpx.get(f"{settings.masking_url.rstrip('/')}/health/live", timeout=1.5)
        return response.status_code == 200, f"http_{response.status_code}"
    except Exception as exc:  # noqa: BLE001
        return False, type(exc).__name__


@router.get("/health/live")
async def live() -> dict:
    return {"status": "ok", "service": "pvcfo-api", "version": __version__, "time": utcnow().isoformat() + "Z"}


@router.get("/health/ready")
async def ready(settings: Settings = Depends(app_settings)) -> JSONResponse:
    db_ok = database_ready(settings)
    qdrant_ok, qdrant_info = _check_qdrant(settings)
    gateway_ok, gateway_info = _check_gateway(settings)
    masking_ok, masking_info = _check_masking(settings)
    try:
        policies = sorted(load_policies(settings).keys())
    except Exception:  # noqa: BLE001
        policies = []
    checks = {
        "database": {"ok": db_ok, "detail": "ok" if db_ok else "unavailable"},
        "qdrant": {"ok": qdrant_ok, "detail": qdrant_info},
        "gateway": {"ok": gateway_ok, "detail": gateway_info},
        "masking": {"ok": masking_ok, "detail": masking_info},
        "policies": {"ok": bool(policies), "detail": ",".join(policies) or "unavailable"},
    }
    status = "ok" if db_ok else "unavailable"
    if db_ok and not all(checks[k]["ok"] for k in ("qdrant", "gateway", "masking", "policies")):
        status = "degraded"
    body = {
        "status": status,
        "service": "pvcfo-api",
        "version": __version__,
        "time": utcnow().isoformat() + "Z",
        "as_of": settings.as_of.isoformat(),
        "checks": checks,
        "mode": settings.effective_mode,
        "provider": effective_provider(settings),
        "demo_mode": settings.demo_mode,
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=body)
