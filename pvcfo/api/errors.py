"""Safe error mapping for the local API."""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from pvcfo.core.errors import PVCError

logger = logging.getLogger("pvcfo.api")


def error_response(status_code: int, code: str, message: str, details: object | None = None) -> JSONResponse:
    body: dict = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=body)


def _safe_validation_details(exc: RequestValidationError) -> list[dict]:
    details = []
    for item in exc.errors()[:20]:
        details.append(
            {
                "loc": [str(part) for part in item.get("loc", [])],
                "type": str(item.get("type", "validation_error")),
                "msg": str(item.get("msg", "Invalid value")),
            }
        )
    return details


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(PVCError)
    async def _pvc_error(_request: Request, exc: PVCError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(422, "VALIDATION_ERROR", "Request validation failed", _safe_validation_details(exc))

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        message = "Resource not found" if exc.status_code == 404 else str(exc.detail or "Request failed")
        if exc.status_code == 405:
            code, message = "METHOD_NOT_ALLOWED", "Method not allowed"
        return error_response(exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception) -> JSONResponse:
        error_id = uuid.uuid4().hex[:12]
        # Never log payloads, PII or exception text; keep correlation only.
        logger.error("unhandled_error id=%s type=%s", error_id, type(exc).__name__)
        return error_response(500, "INTERNAL_ERROR", "An internal error occurred", {"incident_id": error_id})
