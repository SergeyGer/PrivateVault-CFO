"""Audit hash-chain verification and tamper-detection tests."""

from __future__ import annotations

from sqlalchemy import select
from test_gateway_support import Harness, dto

from pvcfo.gateway import store
from pvcfo.gateway.store import AuditCheckpoint, AuditHead, PolicyEvent


def _execute_one(h: Harness, band: str = "40_to_50_pct") -> dict:
    prepared = h.prepare(dto("goal_feasibility", goal_share_band=band))
    body = h.post_execute(prepared["request"]).json()
    assert body["state"] == "RESPONSE_VALIDATED", body
    return body


def test_audit_chain_valid_and_contains_consent_and_decisions(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        _execute_one(h, "40_to_50_pct")
        _execute_one(h, "50_to_75_pct")
        audit = h.verify_audit().json()
        assert audit["valid"] is True
        assert audit["first_broken_seq"] is None
        assert audit["reason"] is None
        assert audit["events"] == 4
        assert audit["head"]["seq"] == 4
        assert audit["head"]["event_hash"]
        with store.gateway_session_scope(h.settings) as session:
            events = list(session.scalars(select(PolicyEvent).order_by(PolicyEvent.seq)).all())
            assert [event.seq for event in events] == [1, 2, 3, 4]
            assert [event.event_type for event in events] == [
                "consent_registered",
                "decision",
                "consent_registered",
                "decision",
            ]
            assert events[0].prev_hash == store.GENESIS_HASH
            assert all(event.decision_id for event in events if event.event_type == "decision")
            header = session.get(AuditHead, 1)
            assert header is not None
            assert header.seq == 4
            assert header.event_hash == audit["head"]["event_hash"]
            assert events[-1].event_hash == audit["head"]["event_hash"]


def test_tampering_event_payload_breaks_chain_at_sequence(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        body = _execute_one(h)
        assert h.verify_audit().json()["valid"] is True
        with store.gateway_session_scope(h.settings) as session:
            event = session.scalar(select(PolicyEvent).where(PolicyEvent.seq == 2))
            assert event is not None
            payload = dict(event.payload)
            payload["state"] = "TAMPERED"
            event.payload = payload
        audit = h.verify_audit().json()
        assert audit["valid"] is False
        assert audit["first_broken_seq"] == 2
        assert audit["reason"] == "event_hash_mismatch"
        assert audit["head"]["seq"] == 2
        detail = h.get_decision(body["run_id"]).json()
        assert detail["decision"]["state"] == "RESPONSE_VALIDATED"


def test_tampering_event_hash_breaks_chain_at_first_event(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        _execute_one(h)
        with store.gateway_session_scope(h.settings) as session:
            event = session.scalar(select(PolicyEvent).where(PolicyEvent.seq == 1))
            assert event is not None
            event.event_hash = "f" * 64
        audit = h.verify_audit().json()
        assert audit["valid"] is False
        assert audit["first_broken_seq"] == 1
        assert audit["reason"] == "event_hash_mismatch"


def test_deleting_tail_event_is_detected_via_head(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        _execute_one(h)
        with store.gateway_session_scope(h.settings) as session:
            event = session.scalar(select(PolicyEvent).where(PolicyEvent.seq == 2))
            assert event is not None
            session.delete(event)
        audit = h.verify_audit().json()
        assert audit["valid"] is False
        assert audit["first_broken_seq"] == 2
        assert audit["reason"] == "missing_event"


def test_deleting_middle_event_is_detected_as_sequence_gap(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        _execute_one(h, "40_to_50_pct")
        _execute_one(h, "50_to_75_pct")
        with store.gateway_session_scope(h.settings) as session:
            event = session.scalar(select(PolicyEvent).where(PolicyEvent.seq == 2))
            assert event is not None
            session.delete(event)
        audit = h.verify_audit().json()
        assert audit["valid"] is False
        assert audit["first_broken_seq"] == 2
        assert audit["reason"] == "sequence_gap"


def test_audit_head_tampering_is_detected(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        _execute_one(h)
        with store.gateway_session_scope(h.settings) as session:
            head = session.get(AuditHead, 1)
            assert head is not None
            head.event_hash = "0" * 64
        audit = h.verify_audit().json()
        assert audit["valid"] is False
        assert audit["first_broken_seq"] == 2
        assert audit["reason"] == "head_hash_mismatch"


def test_optional_audit_checkpoint_records_head(monkeypatch, tmp_path):
    with Harness(monkeypatch, tmp_path) as h:
        _execute_one(h)
        audit = h.verify_audit().json()
        checkpoint = store.create_audit_checkpoint(
            h.settings, note="unit-test", now=h.now()
        )
        assert checkpoint["seq"] == audit["head"]["seq"]
        assert checkpoint["event_hash"] == audit["head"]["event_hash"]
        assert checkpoint["note"] == "unit-test"
        with store.gateway_session_scope(h.settings) as session:
            rows = list(session.scalars(select(AuditCheckpoint)).all())
            assert len(rows) == 1
            assert rows[0].event_hash == audit["head"]["event_hash"]
        assert h.verify_audit().json()["valid"] is True
