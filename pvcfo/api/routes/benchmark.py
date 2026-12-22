"""Benchmark and security-lab routes (stored evidence + bounded runs)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from pvcfo.api.deps import app_settings, auth_context, auth_with_csrf, get_session, not_demo
from pvcfo.api.helpers import actor_of, workspace_for
from pvcfo.audit.service import append_audit_event
from pvcfo.config import Settings

router = APIRouter(tags=["benchmark"])


def _lab():
    from pvcfo.benchmark import lab

    return lab


class BenchmarkRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quick: bool = True


@router.get("/v1/benchmarks")
async def benchmarks(
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    report = _lab().latest_benchmark_report(settings)
    report.setdefault("label", "mock/replay")
    report.setdefault("live_status", "BLOCKED")
    return report


@router.post("/v1/benchmarks/run")
async def run_benchmark(
    payload: BenchmarkRunRequest | None = None,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
    _: None = Depends(not_demo),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    quick = True if payload is None else bool(payload.quick)
    report = _lab().run_benchmark(settings, quick=quick)
    append_audit_event(
        session,
        workspace.id,
        "benchmark.run",
        actor=actor_of(context),
        payload={
            "quick": quick,
            "available": bool(report.get("available")),
            "label": report.get("label"),
            "live_status": report.get("live_status"),
            "generated_at": report.get("generated_at"),
        },
        settings=settings,
    )
    session.commit()
    return report


@router.get("/v1/security/controls")
async def security_controls(
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    return _lab().latest_security_controls(settings)


@router.post("/v1/security/controls/run")
async def run_security_controls(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
    _: None = Depends(not_demo),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    result = _lab().run_security_controls(settings)
    summary = result.get("summary", {}) if isinstance(result, dict) else {}
    append_audit_event(
        session,
        workspace.id,
        "security.controls_run",
        actor=actor_of(context),
        payload={
            "summary": summary,
            "generated_at": result.get("generated_at") if isinstance(result, dict) else None,
        },
        settings=settings,
    )
    session.commit()
    return result
