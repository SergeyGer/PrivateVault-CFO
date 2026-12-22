"""Audit Trail routes: event search, chain verification and correlation traces."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from pvcfo.api.deps import app_settings, auth_context, get_session
from pvcfo.api.helpers import workspace_for
from pvcfo.audit.service import event_to_dict, list_audit_events, verify_audit_chain
from pvcfo.config import Settings
from pvcfo.core.errors import GatewayUnavailableError, NotFoundError
from pvcfo.db.models import AdviceRun, AuditEvent, Consent, ImportJob
from pvcfo.privacy.gateway_client import GatewayClient

router = APIRouter(tags=["audit"])


@router.get("/v1/audit")
async def audit_list(
    correlation_id: str | None = None,
    event_type: str | None = None,
    limit: int = 100,
    offset: int = 0,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    return list_audit_events(
        session,
        workspace.id,
        correlation_id=correlation_id,
        event_type=event_type,
        limit=limit,
        offset=offset,
    )


@router.get("/v1/audit/verify")
async def audit_verify(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    return verify_audit_chain(session, workspace.id, settings=settings)


@router.get("/v1/audit/{correlation_id}")
async def audit_trace(
    correlation_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    events = list(
        session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.workspace_id == workspace.id,
                AuditEvent.correlation_id == correlation_id,
            )
            .order_by(AuditEvent.seq.asc())
            .limit(500)
        )
    )
    run = session.get(AdviceRun, correlation_id)
    if run is not None and run.workspace_id != workspace.id:
        run = None
    job = session.get(ImportJob, correlation_id)
    if job is not None and job.workspace_id != workspace.id:
        job = None
    if job is None:
        job = session.scalar(
            select(ImportJob).where(
                ImportJob.workspace_id == workspace.id, ImportJob.document_id == correlation_id
            )
        )
    consent = session.get(Consent, correlation_id)
    if consent is not None and consent.workspace_id != workspace.id:
        consent = None
    if not events and run is None and job is None and consent is None:
        raise NotFoundError("No audit trace found for this identifier")

    run_payload = None
    gateway_decision = None
    if run is not None:
        from pvcfo.advisor.service import _run_to_dict

        run_payload = _run_to_dict(run)
        if run.gateway_decision:
            try:
                data = GatewayClient(settings).get_decision(run.id)
                decision = data.get("decision") if isinstance(data.get("decision"), dict) else data
                if isinstance(decision, dict):
                    gateway_decision = {k: v for k, v in decision.items() if k not in {"capture"}}
            except GatewayUnavailableError:
                gateway_decision = None
            except Exception:  # noqa: BLE001
                gateway_decision = None

    import_payload = None
    if job is not None:
        try:
            from pvcfo.ingestion.service import get_import_detail

            import_payload = get_import_detail(session, settings, workspace.id, job.id)
        except Exception:  # noqa: BLE001
            import_payload = {
                "id": job.id,
                "document_id": job.document_id,
                "status": job.status,
                "kind": job.kind,
                "error_code": job.error_code,
                "review_reasons": job.review_reasons,
            }

    chain = verify_audit_chain(session, workspace.id, settings=settings)
    return {
        "correlation_id": correlation_id,
        "events": [event_to_dict(e) for e in events],
        "chain": chain,
        "run": run_payload,
        "import": import_payload,
        "consent": (
            {
                "id": consent.id,
                "intent": consent.intent,
                "mode": consent.mode,
                "status": consent.status,
                "policy_id": consent.policy_id,
                "policy_version": consent.policy_version,
                "feature_digest": consent.dto_digest,
                "created_at": consent.created_at.isoformat() + "Z" if consent.created_at else None,
                "expires_at": consent.expires_at.isoformat() + "Z" if consent.expires_at else None,
            }
            if consent is not None
            else None
        ),
        "gateway_decision": gateway_decision,
    }
