
from sqlalchemy import select

from pvcfo.audit.service import (
    append_audit_event,
    list_audit_events,
    read_checkpoint,
    verify_audit_chain,
    write_checkpoint,
)
from pvcfo.db.models import AuditEvent, AuditHead
from pvcfo.db.session import session_scope


def test_audit_chain_append_and_verify(settings):
    with session_scope(settings) as session:
        for i in range(5):
            append_audit_event(
                session,
                "default",
                "test.event",
                correlation_id=f"run-{i}",
                payload={"index": i, "digest": "abc"},
                settings=settings,
            )
        result = verify_audit_chain(session, "default", settings=settings)
        assert result["valid"] is True
        assert result["event_count"] == 5
        assert result["head_seq"] == 5
        listed = list_audit_events(session, "default", correlation_id="run-2")
        assert listed["count"] == 1
        assert listed["items"][0]["payload"]["index"] == 2
        assert listed["chain"]["valid"] is True


def test_tampered_event_breaks_chain(settings):
    with session_scope(settings) as session:
        for i in range(3):
            append_audit_event(session, "default", "test.event", payload={"i": i}, settings=settings)
    with session_scope(settings) as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.seq == 2))
        event.payload = {"i": 999}
        session.flush()
    with session_scope(settings) as session:
        result = verify_audit_chain(session, "default", settings=settings)
        assert result["valid"] is False
        assert result["first_broken_seq"] == 2
        assert result["reason"] == "event_hash_mismatch"


def test_deleted_event_is_detected(settings):
    with session_scope(settings) as session:
        for i in range(3):
            append_audit_event(session, "default", "test.event", payload={"i": i}, settings=settings)
    with session_scope(settings) as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.seq == 2))
        session.delete(event)
        session.flush()
    with session_scope(settings) as session:
        result = verify_audit_chain(session, "default", settings=settings)
        assert result["valid"] is False
        assert result["first_broken_seq"] == 2
        assert result["reason"] == "sequence_gap"


def test_checkpoint_detects_truncation_and_tamper(settings):
    with session_scope(settings) as session:
        append_audit_event(session, "default", "test.event", payload={"i": 0}, settings=settings)
        checkpoint = write_checkpoint(session, "default", settings=settings)
        assert read_checkpoint("default", settings=settings)["seq"] == 1
    with session_scope(settings) as session:
        ok = verify_audit_chain(session, "default", settings=settings)
        assert ok["valid"] is True
        assert ok["checkpoint"]["present"] is True
        assert ok["checkpoint"]["signature_valid"] is True
        assert ok["checkpoint"]["matches_chain"] is True
    # Tamper with the checkpoint signature file
    path = settings.data_path / "audit_checkpoints" / "default.json"
    data = path.read_text().replace(checkpoint["signature"], "0" * 64)
    path.write_text(data)
    with session_scope(settings) as session:
        bad = verify_audit_chain(session, "default", settings=settings)
        assert bad["valid"] is False
        assert bad["checkpoint"]["signature_valid"] is False


def test_head_mismatch_detected(settings):
    with session_scope(settings) as session:
        append_audit_event(session, "default", "test.event", payload={"i": 0}, settings=settings)
    with session_scope(settings) as session:
        head = session.get(AuditHead, "default")
        head.hash = "f" * 64
        session.flush()
    with session_scope(settings) as session:
        result = verify_audit_chain(session, "default", settings=settings)
        assert result["valid"] is False
        assert result["reason"] == "head_mismatch"
