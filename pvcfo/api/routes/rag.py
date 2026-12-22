"""Local retrieval diagnostics route (masked results only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from pvcfo.api.deps import app_settings, auth_with_csrf
from pvcfo.config import Settings

router = APIRouter(tags=["rag"])


class RagSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=50)
    kind: str | None = None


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
