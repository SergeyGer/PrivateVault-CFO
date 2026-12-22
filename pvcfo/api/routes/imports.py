"""Document import, review and evidence routes."""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Header, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from pvcfo.api.deps import app_settings, auth_context, auth_with_csrf, get_session, not_demo
from pvcfo.api.helpers import actor_of, workspace_for
from pvcfo.config import Settings
from pvcfo.core.errors import ImportTooLargeError, ValidationError

router = APIRouter(tags=["imports"])


def _ingestion():
    from pvcfo import ingestion

    return ingestion


def _service():
    from pvcfo.ingestion import service as svc

    return svc


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "correct", "reject", "link"]
    corrections: list[dict[str, Any]] = Field(default_factory=list)
    account_id: str | None = None
    opening_balance: str | int | None = None
    closing_balance: str | int | None = None
    reason: str | None = Field(default=None, max_length=500)
    link_transaction_id: str | None = None


class AutomationImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=1)
    kind: str | None = None
    account_id: str | None = None
    mapping: dict[str, Any] | None = None
    auto_commit: bool | None = None


def _parse_mapping(raw: str | None) -> dict[str, Any] | None:
    if raw is None or not raw.strip():
        return None
    try:
        value = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        raise ValidationError("mapping must be valid JSON") from exc
    if not isinstance(value, dict):
        raise ValidationError("mapping must be a JSON object")
    return value


@router.post("/v1/imports", status_code=202)
async def create_import(
    file: UploadFile = File(...),
    kind: str | None = Form(default=None),
    account_id: str | None = Form(default=None),
    mapping: str | None = Form(default=None),
    auto_commit: bool | None = Form(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
    _: None = Depends(not_demo),
) -> JSONResponse:
    workspace_id = workspace_for(session, settings, context.workspace_id).id
    max_bytes = settings.import_max_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ImportTooLargeError("File exceeds the configured import limit")
    if not data:
        raise ValidationError("Uploaded file is empty")
    parsed_mapping = _parse_mapping(mapping)
    result = _service().submit_import(
        session,
        settings,
        workspace_id=workspace_id,
        filename=file.filename or "upload",
        data=data,
        declared_mime=file.content_type,
        kind=kind,
        account_id=account_id,
        mapping=parsed_mapping,
        auto_commit=auto_commit,
        idempotency_key=idempotency_key,
        actor=actor_of(context),
        source="upload",
    )
    session.commit()
    return JSONResponse(status_code=202, content=result)


@router.post("/v1/automation/imports", status_code=202)
async def create_automation_import(
    payload: AutomationImportRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
    _: None = Depends(not_demo),
) -> JSONResponse:
    workspace_id = workspace_for(session, settings, context.workspace_id).id
    try:
        data = base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationError("content_base64 is not valid base64") from exc
    max_bytes = settings.import_max_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise ImportTooLargeError("Decoded file exceeds the configured import limit")
    if not data:
        raise ValidationError("Decoded file is empty")
    result = _service().submit_import(
        session,
        settings,
        workspace_id=workspace_id,
        filename=payload.filename,
        data=data,
        kind=payload.kind,
        account_id=payload.account_id,
        mapping=payload.mapping,
        auto_commit=payload.auto_commit,
        actor=actor_of(context),
        source="automation",
    )
    session.commit()
    return JSONResponse(status_code=202, content=result)


@router.get("/v1/imports")
async def list_imports_route(
    limit: int = 50,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    workspace_id = workspace_for(session, settings, context.workspace_id).id
    items = _service().list_imports(session, workspace_id, limit=min(max(limit, 1), 200))
    return {"items": items, "count": len(items)}


@router.get("/v1/imports/{job_id}")
async def get_import(
    job_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    workspace_id = workspace_for(session, settings, context.workspace_id).id
    return _service().get_import_detail(session, settings, workspace_id, job_id)


@router.post("/v1/imports/{job_id}/review")
async def review_import_route(
    job_id: str,
    payload: ReviewRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> dict:
    workspace_id = workspace_for(session, settings, context.workspace_id).id
    result = _service().review_import(
        session,
        settings,
        workspace_id,
        job_id,
        action=payload.action,
        corrections=payload.corrections,
        account_id=payload.account_id,
        opening_balance=payload.opening_balance,
        closing_balance=payload.closing_balance,
        reason=payload.reason,
        link_transaction_id=payload.link_transaction_id,
        actor=actor_of(context),
    )
    session.commit()
    return result


@router.post("/v1/imports/{job_id}/retry")
async def retry_import_route(
    job_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> dict:
    workspace_id = workspace_for(session, settings, context.workspace_id).id
    result = _service().retry_import(
        session, settings, workspace_id, job_id, actor=actor_of(context)
    )
    session.commit()
    return result


@router.get("/v1/documents/{document_id}/pages/{page}")
async def document_page(
    document_id: str,
    page: int,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> Response:
    workspace_id = workspace_for(session, settings, context.workspace_id).id
    if page < 1:
        raise ValidationError("Page numbers are 1-based")
    data, media_type = _service().get_document_page(
        session, settings, workspace_id, document_id, page
    )
    return Response(
        content=data,
        media_type=media_type,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/v1/documents/{document_id}/file")
async def document_file(
    document_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> Response:
    workspace_id = workspace_for(session, settings, context.workspace_id).id
    data, media_type, filename = _service().get_document_file(
        session, settings, workspace_id, document_id
    )
    safe_name = quote(filename, safe="._- ()[]")
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{safe_name}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
