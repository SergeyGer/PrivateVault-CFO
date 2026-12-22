"""FastAPI application for the local masking service.

Endpoints (all ``/v1`` routes require ``X-Service-Token`` ==
``settings.api_token``, compared in constant time):

* ``POST /v1/extract`` - multipart ``file`` plus optional ``ocr`` and
  ``max_pages``; returns the raw extraction output plus masked text,
  tokenised entities and a summary.  Tokens are registered in the local vault.
* ``POST /v1/mask`` - ``{text, known_names?, locale?}``; returns masked text,
  entities without raw values and a summary; tokens are registered in the local
  vault.
* ``POST /v1/detokenize`` - ``{token}``; local-only reverse lookup; 404 when the
  token is unknown or its TTL has expired.
* ``GET /health/live`` - unauthenticated liveness probe.

The service reads the shared :class:`pvcfo.config.Settings` (``PVC_FO_*`` env)
on every request, so the running process and tests use the same configuration.
No raw request values are logged by this module.
"""

from __future__ import annotations

import hmac
import os
import tempfile
from contextlib import suppress
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from pvcfo.config import get_settings
from pvcfo.core.errors import (
    AuthError,
    ImportInvalidFileError,
    ImportMalformedError,
    ImportTooLargeError,
    NotFoundError,
    PVCError,
    ValidationError,
)
from pvcfo.masking.extract import detect_mime_type, extract_document
from pvcfo.masking.masking import mask_text
from pvcfo.masking.vault import TokenVault

__all__ = ["app", "create_app", "require_service_token", "router"]

_MIME_SUFFIX = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
}


def require_service_token(
    x_service_token: Annotated[str | None, Header(alias="X-Service-Token")] = None,
) -> None:
    """Constant-time service-token check for ``/v1`` routes."""

    settings = get_settings()
    expected = settings.api_token or ""
    supplied = x_service_token or ""
    if (
        not expected
        or not supplied
        or not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))
    ):
        raise AuthError("A valid X-Service-Token header is required")


router = APIRouter(prefix="/v1", dependencies=[Depends(require_service_token)])


class MaskRequest(BaseModel):
    text: str = Field(max_length=2_000_000)
    known_names: list[str] | None = None
    locale: str | None = Field(default=None, max_length=16)


class DetokenizeRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)


def _iso_utc(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=UTC).isoformat()


@router.post("/mask")
def mask_endpoint(payload: MaskRequest) -> dict[str, Any]:
    settings = get_settings()
    vault = TokenVault(settings=settings)
    result = mask_text(
        payload.text,
        settings.masking_salt,
        known_names=payload.known_names,
        locale=payload.locale,
        vault=vault,
    )
    response = result.to_dict()
    response["tokens"] = list(dict.fromkeys(entity.token for entity in result.entities))
    return response


@router.post("/detokenize")
def detokenize_endpoint(payload: DetokenizeRequest) -> dict[str, Any]:
    settings = get_settings()
    vault = TokenVault(settings=settings)
    entry = vault.resolve(payload.token)
    if entry is None:
        raise NotFoundError("Token not found or expired")
    return {
        "token": entry.token,
        "entity_type": entry.entity_type,
        "value": entry.value,
        "expires_at": _iso_utc(entry.expires_at),
    }


def _query_bool(value: str | None) -> bool | None:
    if value is None:
        return None
    lowered = value.strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ValidationError("ocr must be a boolean")


@router.post("/extract")
def extract_endpoint(
    request: Request,
    file: UploadFile = File(...),
    ocr: bool | None = Form(None),
    max_pages: int | None = Form(None),
) -> dict[str, Any]:
    settings = get_settings()
    # Optional flags may be provided as multipart form fields or query params.
    if ocr is None:
        ocr = _query_bool(request.query_params.get("ocr"))
    effective_ocr = True if ocr is None else bool(ocr)
    if max_pages is None:
        raw_max_pages = request.query_params.get("max_pages")
        if raw_max_pages is not None:
            try:
                max_pages = int(raw_max_pages)
            except ValueError as exc:
                raise ValidationError("max_pages must be an integer") from exc
    configured_max_pages = int(settings.import_max_pages)
    if max_pages is not None and max_pages < 1:
        raise ValidationError("max_pages must be >= 1")
    if max_pages is None:
        effective_max_pages = configured_max_pages
    else:
        effective_max_pages = min(max_pages, configured_max_pages)
    if effective_max_pages < 1:
        raise ValidationError("The configured page limit must be >= 1")

    max_bytes = max(0, int(settings.import_max_mb)) * 1024 * 1024
    try:
        if max_bytes:
            data = file.file.read(max_bytes + 1)
        else:
            data = file.file.read()
    except OSError as exc:
        raise ImportMalformedError("Uploaded file could not be read") from exc
    if not data:
        raise ImportMalformedError("Uploaded file is empty")
    if max_bytes and len(data) > max_bytes:
        raise ImportTooLargeError(
            "Uploaded file exceeds the configured size limit",
            details={"size_bytes": len(data), "max_bytes": max_bytes},
        )

    mime_type = detect_mime_type(data)
    if mime_type is None:
        raise ImportInvalidFileError("Unsupported file type")
    suffix = _MIME_SUFFIX.get(mime_type, ".bin")

    temp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix="pvcfo-masking-", suffix=suffix, delete=False
        ) as handle:
            temp_path = handle.name
            handle.write(data)
        extraction = extract_document(
            temp_path,
            mime_type,
            ocr_enabled=effective_ocr,
            max_pages=effective_max_pages,
            ocr_language=settings.ocr_language,
        )
    finally:
        if temp_path:
            with suppress(OSError):
                os.unlink(temp_path)

    vault = TokenVault(settings=settings)
    masked = mask_text(extraction.text, settings.masking_salt, vault=vault)
    masked_pages: list[dict[str, Any]] = []
    for page in extraction.pages:
        page_masked = mask_text(page.text, settings.masking_salt, vault=vault)
        masked_pages.append({"page": page.page, "text": page_masked.masked_text})

    response = extraction.to_dict()
    response["masked_text"] = masked.masked_text
    response["masked_pages"] = masked_pages
    response["entities"] = [entity.to_dict() for entity in masked.entities]
    response["summary"] = masked.summary
    response["tokens"] = list(dict.fromkeys(entity.token for entity in masked.entities))
    return response


async def health_live() -> dict[str, str]:
    return {"status": "ok", "service": "masking-api"}


def create_app() -> FastAPI:
    application = FastAPI(
        title="PrivateVault CFO Masking API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @application.exception_handler(PVCError)
    async def pvc_error_handler(_request: Any, exc: PVCError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Any, _exc: RequestValidationError) -> JSONResponse:
        # Deliberately generic: request bodies/text must never be echoed.
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed",
                }
            },
        )

    application.include_router(router)
    application.add_api_route("/health/live", health_live, methods=["GET"], include_in_schema=False)
    return application


app = create_app()
