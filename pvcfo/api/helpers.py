"""Small shared helpers for API route modules."""

from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from pvcfo.config import Settings
from pvcfo.core.errors import NotFoundError
from pvcfo.db.models import Workspace


def workspace_for(session: Session, settings: Settings, workspace_id: str) -> Workspace:
    workspace = session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace not found")
    return workspace


def actor_of(context) -> str:  # noqa: ANN001 - AuthContext; avoid circular import
    return getattr(context, "actor", "local-user")


def get_header(request: Request, name: str) -> str | None:
    value = request.headers.get(name)
    return value.strip() if value else None
