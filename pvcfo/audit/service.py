"""Hash-chained audit evidence for local actions (SEC-08).

Each workspace has an append-only chain.  Event hashes cover the previous hash
and every business field, so modifying, deleting or reordering an event breaks
verification.  This is tamper-evident at the application layer; it is not
claimed to be immutable against a compromised host administrator.  Optional
signed checkpoints in ``data/audit_checkpoints/`` allow detection of truncation
or full-chain replacement.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import hmac_sha256_hex, sha256_json
from pvcfo.core.timeutil import utcnow
from pvcfo.db.models import AuditEvent, AuditHead

GENESIS_HASH = "0" * 64
CHECKPOINT_DIR = "audit_checkpoints"


def _event_hash(
    *,
    workspace_id: str,
    seq: int,
    event_type: str,
    correlation_id: str | None,
    actor: str,
    payload: dict[str, Any],
    prev_hash: str,
    created_at: datetime,
) -> str:
    return sha256_json(
        {
            "workspace_id": workspace_id,
            "seq": seq,
            "event_type": event_type,
            "correlation_id": correlation_id,
            "actor": actor,
            "payload": payload,
            "prev_hash": prev_hash,
            "created_at": created_at.replace(microsecond=0).isoformat(),
        }
    )


def _get_head(session: Session, workspace_id: str, *, lock: bool = False) -> AuditHead:
    if lock:
        head = session.get(AuditHead, workspace_id, with_for_update=True)
    else:
        head = session.get(AuditHead, workspace_id)
    if head is None:
        head = AuditHead(workspace_id=workspace_id, seq=0, hash="", updated_at=utcnow())
        session.add(head)
        session.flush()
    return head


def append_audit_event(
    session: Session,
    workspace_id: str,
    event_type: str,
    *,
    correlation_id: str | None = None,
    actor: str = "local-user",
    payload: dict[str, Any] | None = None,
    settings: Settings | None = None,
) -> AuditEvent:
    """Append one event to the workspace chain (caller commits).

    ``payload`` must contain only sanitized metadata (ids, counts, digests,
    reason codes); never raw documents, PII, questions or outbound bodies.
    """
    safe_payload: dict[str, Any] = dict(payload or {})
    head = _get_head(session, workspace_id, lock=True)
    seq = head.seq + 1
    prev_hash = head.hash or GENESIS_HASH
    created = utcnow().replace(microsecond=0)
    event_hash = _event_hash(
        workspace_id=workspace_id,
        seq=seq,
        event_type=event_type,
        correlation_id=correlation_id,
        actor=actor,
        payload=safe_payload,
        prev_hash=prev_hash,
        created_at=created,
    )
    event = AuditEvent(
        id=__import__("uuid").uuid4().hex,
        workspace_id=workspace_id,
        seq=seq,
        event_type=event_type,
        correlation_id=correlation_id,
        actor=actor,
        payload=safe_payload,
        prev_hash=prev_hash,
        event_hash=event_hash,
        created_at=created,
    )
    session.add(event)
    head.seq = seq
    head.hash = event_hash
    head.updated_at = created
    session.flush()
    return event


def verify_audit_chain(
    session: Session,
    workspace_id: str,
    *,
    settings: Settings | None = None,
    include_checkpoint: bool = True,
) -> dict[str, Any]:
    """Recompute the entire chain and validate the head + optional checkpoint."""
    events = list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.workspace_id == workspace_id)
            .order_by(AuditEvent.seq.asc())
        )
    )
    head = session.get(AuditHead, workspace_id)
    prev = GENESIS_HASH
    expected_seq = 1
    first_broken: int | None = None
    reason: str | None = None
    for event in events:
        if event.seq != expected_seq:
            first_broken, reason = expected_seq, "sequence_gap"
            break
        recomputed = _event_hash(
            workspace_id=workspace_id,
            seq=event.seq,
            event_type=event.event_type,
            correlation_id=event.correlation_id,
            actor=event.actor,
            payload=event.payload,
            prev_hash=prev,
            created_at=event.created_at,
        )
        if event.prev_hash != prev:
            first_broken, reason = event.seq, "prev_hash_mismatch"
            break
        if event.event_hash != recomputed:
            first_broken, reason = event.seq, "event_hash_mismatch"
            break
        prev = event.event_hash
        expected_seq += 1
    chain_valid = first_broken is None
    head_valid = True
    if chain_valid:
        if events:
            if head is None or head.seq != events[-1].seq or head.hash != events[-1].event_hash:
                chain_valid, head_valid = False, False
                first_broken, reason = events[-1].seq, "head_mismatch"
        else:
            if head is not None and (head.seq != 0 or head.hash):
                chain_valid, head_valid = False, False
                first_broken, reason = 0, "head_mismatch"
    result: dict[str, Any] = {
        "valid": bool(chain_valid and head_valid),
        "event_count": len(events),
        "head_seq": head.seq if head else 0,
        "head_hash": head.hash if head else "",
        "first_broken_seq": first_broken,
        "reason": reason,
        "checked_at": utcnow().isoformat() + "Z",
        "checkpoint": None,
    }
    if include_checkpoint:
        checkpoint = read_checkpoint(workspace_id, settings=settings)
        if checkpoint:
            expected_sig = hmac_sha256_hex(
                (settings or get_settings()).consent_secret,
                f"{workspace_id}:{checkpoint.get('seq')}:{checkpoint.get('hash')}",
            )
            sig_ok = hmac_sha256_hex(
                (settings or get_settings()).consent_secret,
                f"{workspace_id}:{checkpoint.get('seq')}:{checkpoint.get('hash')}",
            ) == checkpoint.get("signature")
            matches_head = events and checkpoint.get("seq") == len(events) and checkpoint.get("hash") == prev
            result["checkpoint"] = {
                "present": True,
                "seq": checkpoint.get("seq"),
                "hash": checkpoint.get("hash"),
                "signature_valid": bool(sig_ok and expected_sig),
                "matches_chain": bool(matches_head),
            }
            if not (sig_ok and matches_head):
                result["valid"] = False
                if result["first_broken_seq"] is None:
                    result["first_broken_seq"] = checkpoint.get("seq")
                result["reason"] = result["reason"] or "checkpoint_mismatch"
    return result


def _checkpoint_dir(settings: Settings) -> Path:
    return settings.data_path / CHECKPOINT_DIR


def write_checkpoint(
    session: Session, workspace_id: str, *, settings: Settings | None = None
) -> dict[str, Any]:
    settings = settings or get_settings()
    head = session.get(AuditHead, workspace_id)
    if head is None:
        head = AuditHead(workspace_id=workspace_id, seq=0, hash="")
    record = {
        "workspace_id": workspace_id,
        "seq": head.seq,
        "hash": head.hash,
        "created_at": utcnow().isoformat() + "Z",
    }
    record["signature"] = hmac_sha256_hex(
        settings.consent_secret, f"{workspace_id}:{record['seq']}:{record['hash']}"
    )
    directory = _checkpoint_dir(settings)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{workspace_id}.json"
    path.write_text(json.dumps(record, sort_keys=True, indent=2), encoding="utf-8")
    return record


def read_checkpoint(workspace_id: str, *, settings: Settings | None = None) -> dict[str, Any] | None:
    settings = settings or get_settings()
    path = _checkpoint_dir(settings) / f"{workspace_id}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def list_audit_events(
    session: Session,
    workspace_id: str,
    *,
    correlation_id: str | None = None,
    event_type: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    from sqlalchemy import func

    conditions = [AuditEvent.workspace_id == workspace_id]
    if correlation_id:
        conditions.append(AuditEvent.correlation_id == correlation_id)
    if event_type:
        conditions.append(AuditEvent.event_type == event_type)
    count = session.scalar(select(func.count()).select_from(AuditEvent).where(*conditions)) or 0
    rows = list(
        session.scalars(
            select(AuditEvent)
            .where(*conditions)
            .order_by(AuditEvent.seq.desc())
            .limit(min(max(limit, 1), 500))
            .offset(max(offset, 0))
        )
    )
    chain = verify_audit_chain(session, workspace_id, include_checkpoint=False)
    return {
        "items": [event_to_dict(e) for e in rows],
        "count": count,
        "chain": {"valid": chain["valid"], "head_seq": chain["head_seq"], "head_hash": chain["head_hash"]},
    }


def event_to_dict(event: AuditEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "seq": event.seq,
        "event_type": event.event_type,
        "correlation_id": event.correlation_id,
        "actor": event.actor,
        "payload": event.payload,
        "prev_hash": event.prev_hash,
        "event_hash": event.event_hash,
        "created_at": event.created_at.isoformat() + "Z" if event.created_at else None,
    }
