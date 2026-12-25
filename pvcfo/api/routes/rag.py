"""Local retrieval diagnostics route (masked results only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from pvcfo.api.deps import app_settings, auth_with_csrf, get_session
from pvcfo.api.helpers import workspace_for
from pvcfo.config import Settings

router = APIRouter(tags=["rag"])


class RagSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=50)
    kind: str | None = None


class RagAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=50)


@router.post("/v1/rag/search")
async def rag_search(
    payload: RagSearchRequest,
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> dict:
    from pvcfo.rag.retrieval import search_hybrid_response, search_response

    if payload.kind is not None and payload.kind not in {"transaction", "document"}:
        from pvcfo.core.errors import ValidationError

        raise ValidationError("kind must be 'transaction' or 'document'")
    result = search_hybrid_response(
        payload.query,
        workspace_id=context.workspace_id,
        top_k=payload.top_k,
        kind=payload.kind,
        settings=settings,
    )
    if not result.get("results"):
        result = search_response(
            payload.query,
            workspace_id=context.workspace_id,
            top_k=payload.top_k,
            kind=payload.kind,
            settings=settings,
        )
    return result


@router.post("/v1/rag/answer")
async def rag_answer(
    payload: RagAnswerRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> dict:
    """Deterministic evidence answer: citations or an explicit abstention.

    The route never calls an LLM for confidence and shares the exact gate used
    by the held-out RAG-HARD-01 harness.  A non-``SUPPORTED`` status is returned
    with an empty citation list and a human-readable reason.
    """

    from pvcfo.db.models import Document
    from pvcfo.rag.gate import retrieve_gated

    workspace = workspace_for(session, settings, context.workspace_id)
    rows = session.scalars(select(Document).where(Document.workspace_id == workspace.id))
    document_kinds = {}
    for row in rows:
        meta = getattr(row, "extraction_meta", None) or {}
        kind = meta.get("doc_kind") or getattr(row, "kind", None)
        if kind:
            document_kinds[str(row.id)] = str(kind)
    return retrieve_gated(
        payload.query,
        workspace_id=workspace.id,
        settings=settings,
        top_k=payload.top_k or settings.rag_top_k,
        document_kinds=document_kinds,
    )
