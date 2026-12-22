"""FastAPI application factory for the isolated Financial Privacy Gateway.

All ``/v1`` endpoints require ``X-Service-Token`` (constant-time comparison).
Request bodies are read manually so duplicate keys, NaN/Infinity and invalid
UTF-8 are rejected before any validation.  Policy/pipeline denials return HTTP
200 with a decision state; 4xx responses are reserved for auth and malformed
request envelopes and always use the safe ``{"error": {"code", "message"}}``
shape.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import threading
from collections.abc import Mapping
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from pvcfo.config import Settings, get_settings
from pvcfo.core.errors import AuthError, NotFoundError, PVCError
from pvcfo.gateway.clock import Clock
from pvcfo.gateway.provider import BaseProvider
from pvcfo.gateway.service import GatewayRequestError, GatewayService
from pvcfo.gateway.validation import JSONReject, parse_json_strict

logger = logging.getLogger("pvcfo.gateway")


def _resolve_service(request: Request) -> GatewayService:
    app = request.app
    service: GatewayService | None = getattr(app.state, "service", None)
    lazy = bool(getattr(app.state, "lazy_settings", False))
    if service is None or (lazy and service.settings is not get_settings()):
        with app.state.service_lock:
            service = getattr(app.state, "service", None)
            if service is None or (lazy and service.settings is not get_settings()):
                app.state.service = GatewayService(
                    get_settings(),
                    clock=getattr(app.state, "clock", None),
                    providers=getattr(app.state, "providers", None),
                )
                app.state.settings = app.state.service.settings
                service = app.state.service
    return service


def _settings_for_auth(request: Request) -> Settings:
    app = request.app
    if bool(getattr(app.state, "lazy_settings", False)):
        return get_settings()
    service: GatewayService | None = getattr(app.state, "service", None)
    if service is not None:
        return service.settings
    settings = getattr(app.state, "settings", None)
    if settings is not None:
        return settings
    return get_settings()


def require_service_token(
    request: Request,
    x_service_token: str | None = Header(default=None, alias="X-Service-Token"),
) -> None:
    settings = _settings_for_auth(request)
    expected = str(settings.gateway_service_token or "")
    provided = x_service_token or ""
    if not provided:
        raise AuthError("Service token is required", code="AUTH_REQUIRED", status_code=401)
    if not expected:
        raise AuthError("Service token is invalid", code="AUTH_INVALID", status_code=401)
    expected_digest = hashlib.sha256(expected.encode("utf-8")).digest()
    provided_digest = hashlib.sha256(provided.encode("utf-8")).digest()
    if not hmac.compare_digest(expected_digest, provided_digest):
        raise AuthError("Service token is invalid", code="AUTH_INVALID", status_code=401)


async def _read_limited_body(request: Request, limit: int) -> bytes:
    max_bytes = max(1, int(limit))
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > max_bytes:
                raise GatewayRequestError(
                    "Request body is too large", code="PAYLOAD_TOO_LARGE", status_code=413
                )
        except ValueError:
            pass
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise GatewayRequestError(
                "Request body is too large", code="PAYLOAD_TOO_LARGE", status_code=413
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _parse_body(raw: bytes) -> dict[str, Any]:
    if not raw:
        raise GatewayRequestError(
            "Request body is required", code="INVALID_JSON", status_code=400
        )
    try:
        payload = parse_json_strict(raw)
    except JSONReject as exc:
        raise GatewayRequestError(
            "Request body is not valid JSON", code=exc.code, status_code=400
        ) from exc
    if not isinstance(payload, dict):
        raise GatewayRequestError(
            "Request body must be a JSON object", code="INVALID_REQUEST", status_code=400
        )
    return payload


def _safe_error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def create_app(
    settings: Settings | None = None,
    *,
    service: GatewayService | None = None,
    clock: Clock | None = None,
    providers: Mapping[str, BaseProvider] | None = None,
) -> FastAPI:
    app = FastAPI(
        title="PrivateVault CFO Financial Privacy Gateway",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.service_lock = threading.Lock()
    app.state.clock = clock
    app.state.providers = dict(providers) if providers is not None else None
    if service is not None:
        app.state.service = service
        app.state.settings = service.settings
        app.state.lazy_settings = False
    elif settings is not None:
        app.state.service = GatewayService(settings, clock=clock, providers=providers)
        app.state.settings = settings
        app.state.lazy_settings = False
    else:
        app.state.service = None
        app.state.settings = None
        app.state.lazy_settings = True

    @app.exception_handler(PVCError)
    async def _pvc_error_handler(_request: Request, exc: PVCError) -> JSONResponse:
        return _safe_error(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _request_validation_handler(
        _request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return _safe_error(400, "INVALID_REQUEST", "Request validation failed")

    @app.exception_handler(StarletteHTTPException)
    async def _http_error_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        status = int(exc.status_code)
        codes = {
            400: "INVALID_REQUEST",
            401: "AUTH_REQUIRED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            413: "PAYLOAD_TOO_LARGE",
        }
        message = "Not found" if status == 404 else "Request failed"
        return _safe_error(status, codes.get(status, "HTTP_ERROR"), message)

    @app.exception_handler(Exception)
    async def _unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("gateway_unhandled_error type=%s", type(exc).__name__)
        return _safe_error(500, "INTERNAL_ERROR", "Internal server error")

    v1 = APIRouter(prefix="/v1", dependencies=[Depends(require_service_token)])

    @v1.post("/consents")
    async def register_consent(request: Request) -> dict[str, Any]:
        service = _resolve_service(request)
        raw = await _read_limited_body(request, service.settings.request_max_bytes)
        payload = _parse_body(raw)
        return await run_in_threadpool(service.register_consent, payload)

    @v1.post("/consents/{jti}/revoke")
    async def revoke_consent(jti: str, request: Request) -> dict[str, Any]:
        service = _resolve_service(request)
        result = await run_in_threadpool(service.revoke_consent, jti)
        if result is None:
            raise NotFoundError("Consent not found", code="NOT_FOUND", status_code=404)
        return result

    @v1.post("/gateway/execute")
    async def execute(request: Request) -> dict[str, Any]:
        service = _resolve_service(request)
        raw = await _read_limited_body(request, service.settings.request_max_bytes)
        payload = _parse_body(raw)
        return await run_in_threadpool(service.execute, payload)

    @v1.get("/gateway/decisions")
    async def list_decisions(
        request: Request,
        limit: int = Query(default=50, ge=1, le=200),
        workspace_id: str | None = Query(default=None, max_length=128),
    ) -> dict[str, Any]:
        service = _resolve_service(request)
        items = await run_in_threadpool(
            service.list_decisions, limit=limit, workspace_id=workspace_id
        )
        return {"items": items}

    @v1.get("/gateway/decisions/{run_id}")
    async def get_decision(run_id: str, request: Request) -> dict[str, Any]:
        service = _resolve_service(request)
        detail = await run_in_threadpool(service.get_decision_detail, run_id)
        if detail is None:
            raise NotFoundError("Decision not found", code="NOT_FOUND", status_code=404)
        return detail

    @v1.get("/audit/verify")
    async def verify_audit(request: Request) -> dict[str, Any]:
        service = _resolve_service(request)
        return await run_in_threadpool(service.verify_audit)

    app.include_router(v1)

    @app.get("/health/live")
    async def health_live() -> dict[str, str]:
        return {"status": "live"}

    @app.get("/health/ready")
    async def health_ready(request: Request) -> JSONResponse:
        try:
            service = _resolve_service(request)
            result = await run_in_threadpool(service.readiness)
        except Exception:  # noqa: BLE001 - readiness must never leak details
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "database": False, "policies": []},
            )
        if result.get("status") != "ready":
            return JSONResponse(status_code=503, content=result)
        return JSONResponse(status_code=200, content=result)

    return app


# Lazy module-level app: the service/settings are resolved on the first request
# so tests that call reload_settings() after import observe the new environment.
app = create_app()
