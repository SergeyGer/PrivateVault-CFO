"""Idempotency-Key support for mutating API calls."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from pvcfo.core.canonical import canonical_json, sha256_hex
from pvcfo.core.errors import IdempotencyConflictError
from pvcfo.db.models import IdempotencyKey


def request_fingerprint(payload: dict[str, Any]) -> str:
    return sha256_hex(canonical_json(payload))


def replay(
    session: Session, workspace_id: str, endpoint: str, key: str | None, request_hash: str
) -> tuple[int, dict[str, Any]] | None:
    if not key:
        return None
    row = session.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.workspace_id == workspace_id,
            IdempotencyKey.endpoint == endpoint,
            IdempotencyKey.key == key,
        )
    )
    if row is None:
        return None
    if row.request_hash != request_hash:
        raise IdempotencyConflictError("Idempotency-Key was already used for a different request")
    return row.status_code, row.response


def store(
    session: Session,
    workspace_id: str,
    endpoint: str,
    key: str | None,
    request_hash: str,
    status_code: int,
    response: dict[str, Any],
) -> None:
    if not key:
        return
    existing = session.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.workspace_id == workspace_id,
            IdempotencyKey.endpoint == endpoint,
            IdempotencyKey.key == key,
        )
    )
    if existing is not None:
        return
    session.add(
        IdempotencyKey(
            id=__import__("uuid").uuid4().hex,
            workspace_id=workspace_id,
            endpoint=endpoint,
            key=key[:120],
            request_hash=request_hash,
            status_code=status_code,
            response=response,
        )
    )
    session.flush()
