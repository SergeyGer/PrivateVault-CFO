"""Deterministic forecast and Scenario Lab routes (local calculation only)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from pvcfo.api.deps import app_settings, auth_context, get_session
from pvcfo.api.helpers import workspace_for
from pvcfo.config import Settings
from pvcfo.core.errors import ValidationError

router = APIRouter(tags=["scenarios"])


class BaselineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    initial_cash_minor: int = 0
    monthly_income_minor: int = 0
    monthly_expenses_minor: int = 0
    currency: str = "EUR"
    investments_minor: int = 0
    foreign_assets_minor: int = 0
    interest_bearing_cash_minor: int = 0
    variable_rate_debt_minor: int = 0


class ScenarioRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    horizon_months: int = Field(default=12, ge=1, le=60)
    baseline: BaselineRequest | None = None
    scenarios: list[dict[str, Any]] = Field(min_length=1, max_length=12)
    monte_carlo: bool = False
    seed: int = 42
    paths: int = Field(default=5000, ge=100, le=20000)


@router.post("/v1/scenarios")
async def run_scenarios(
    payload: ScenarioRunRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    from pvcfo.engine.scenarios import BaselineInputs, derive_baseline_from_snapshot, run_scenario_set
    from pvcfo.ledger.snapshot import build_financial_snapshot

    workspace = workspace_for(session, settings, context.workspace_id)
    if payload.baseline is not None:
        baseline = BaselineInputs(**payload.baseline.model_dump())
    else:
        snapshot = build_financial_snapshot(session, workspace, as_of=settings.as_of, settings=settings)
        baseline = derive_baseline_from_snapshot(snapshot)
    for index, scenario in enumerate(payload.scenarios):
        if not isinstance(scenario, dict):
            raise ValidationError("Each scenario must be an object", details={"index": index})
        if not scenario.get("id") or not scenario.get("type"):
            raise ValidationError("Each scenario needs id and type", details={"index": index})
    result = run_scenario_set(
        baseline,
        payload.horizon_months,
        payload.scenarios,
        as_of=settings.as_of,
        monte_carlo=payload.monte_carlo,
        seed=payload.seed,
        paths=payload.paths,
        session=session,
        settings=settings,
    )
    return result


@router.get("/v1/forecast")
async def forecast(
    months: int = Query(default=12, ge=1, le=24),
    model: Literal["baseline", "ets", "seasonal_naive", "trailing_median"] = "baseline",
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    from pvcfo.engine.forecast import forecast_cashflow
    from pvcfo.ledger.snapshot import build_financial_snapshot

    workspace = workspace_for(session, settings, context.workspace_id)
    snapshot = build_financial_snapshot(session, workspace, as_of=settings.as_of, settings=settings)
    result = forecast_cashflow(
        snapshot.monthly,
        snapshot.liquid_funds_minor,
        months,
        model=model,
        as_of=settings.as_of,
        settings=settings,
    )
    result["warnings"] = list(dict.fromkeys([*(result.get("warnings") or []), *snapshot.warnings]))
    return result
