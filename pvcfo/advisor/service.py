"""Advisory orchestration: local snapshot -> typed DTO -> gateway -> validation.

The deterministic local answer is always computed first.  Hybrid failures never
broaden disclosure and never replace the local answer: denials, invalid
proposals and provider outages are rendered as explicit local/degraded results.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from pvcfo.advisor.intents import INTENT_BY_ID, validate_advice_params
from pvcfo.advisor.local import build_local_answer
from pvcfo.advisor.routing import build_routing
from pvcfo.advisor.validator import validate_proposal
from pvcfo.audit.service import append_audit_event
from pvcfo.config import Settings
from pvcfo.core.categories import category_type
from pvcfo.core.errors import (
    ConsentError,
    ForbiddenError,
    GatewayUnavailableError,
    NotFoundError,
    SnapshotChangedError,
    ValidationError,
)
from pvcfo.core.timeutil import rolling_window_months, utcnow
from pvcfo.db.models import AdviceRun, Consent, Transaction, Workspace
from pvcfo.ledger.fx import convert_minor
from pvcfo.ledger.snapshot import build_financial_snapshot
from pvcfo.privacy import spec
from pvcfo.privacy.compiler import CompileResult, compile_outbound
from pvcfo.privacy.consent import issue_consent_token, verify_consent_token
from pvcfo.privacy.gateway_client import get_gateway_client
from pvcfo.privacy.policy import active_destination, effective_provider, load_policy

DEFAULT_SCENARIO_IDS = ["BASE", "INCOME_SHOCK"]


# ---------------------------------------------------------------------------
# Local analysis helpers
# ---------------------------------------------------------------------------

def _category_totals(
    session: Session, settings: Settings, workspace: Workspace, months: int
) -> dict[str, int] | None:
    """Expense totals in base currency for the last ``months`` complete months."""
    try:
        start, end = rolling_window_months(settings.as_of, max(1, months))
        rows = list(
            session.scalars(
                select(Transaction).where(
                    Transaction.workspace_id == workspace.id,
                    Transaction.status == "committed",
                    Transaction.booking_date >= start,
                    Transaction.booking_date <= end,
                )
            )
        )
    except Exception:  # noqa: BLE001 - local answer still available from snapshot
        return None
    totals: dict[str, int] = {}
    for tx in rows:
        if category_type(tx.category) != "expense":
            continue
        try:
            converted, _quote = convert_minor(
                session, -int(tx.amount_minor), tx.currency, workspace.base_currency, tx.booking_date, settings=settings
            )
        except Exception:  # noqa: BLE001 - missing FX is flagged elsewhere
            continue
        if converted > 0:
            totals[tx.category] = totals.get(tx.category, 0) + int(converted)
    return totals


def _scenario_baseline(snapshot: Any) -> Any:
    from pvcfo.engine.scenarios import BaselineInputs

    non_base = 0
    for account in snapshot.accounts:
        if account.kind == "asset" and account.currency != snapshot.base_currency:
            non_base += max(0, account.base_balance_minor)
    for holding in snapshot.holdings:
        if (holding.currency or holding.price_currency) != snapshot.base_currency:
            non_base += max(0, holding.value_base_minor)
    savings = sum(
        max(0, a.base_balance_minor)
        for a in snapshot.accounts
        if a.kind == "asset" and a.subtype in {"savings", "cash"}
    )
    loans = sum(
        abs(a.base_balance_minor)
        for a in snapshot.accounts
        if a.kind == "liability" and a.subtype == "loan"
    )
    return BaselineInputs(
        initial_cash_minor=snapshot.liquid_funds_minor,
        monthly_income_minor=snapshot.trailing_income_median_minor,
        monthly_expenses_minor=snapshot.trailing_expenses_median_minor,
        currency=snapshot.base_currency,
        investments_minor=snapshot.total_holdings_minor,
        foreign_assets_minor=non_base,
        interest_bearing_cash_minor=savings,
        variable_rate_debt_minor=loans,
    )


def _default_scenario_specs(scenario_ids: list[str], base_currency: str) -> list[dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {
        "BASE": {"id": "BASE", "type": "BASELINE"},
        "INCOME_SHOCK": {
            "id": "INCOME_SHOCK",
            "type": "INCOME_SHOCK",
            "params": {"start_month": 1, "duration_months": 3, "income_reduction_pct": 100},
        },
        "EXPENSE_SHOCK": {
            "id": "EXPENSE_SHOCK",
            "type": "EXPENSE_SHOCK",
            "params": {"start_month": 1, "duration_months": 6, "expense_increase_pct": 10},
        },
        "FX_SHOCK": {"id": "FX_SHOCK", "type": "FX_SHOCK", "params": {"change_pct": -10}},
        "ASSET_DRAWDOWN": {"id": "ASSET_DRAWDOWN", "type": "ASSET_DRAWDOWN", "params": {"drawdown_pct": 20}},
        "RATE_CHANGE": {"id": "RATE_CHANGE", "type": "RATE_CHANGE", "params": {"change_bps": 100}},
        "STRESS": {
            "id": "STRESS",
            "type": "STRESS",
            "adjustments": [
                {"type": "INCOME_SHOCK", "params": {"start_month": 1, "duration_months": 3, "income_reduction_pct": 100}},
                {"type": "EXPENSE_SHOCK", "params": {"start_month": 1, "duration_months": 6, "expense_increase_pct": 10}},
            ],
        },
    }
    result = []
    for scenario_id in scenario_ids:
        if scenario_id == "PLANNED_PURCHASE":
            # Needs an explicit amount; the Advisor intent does not carry one.
            continue
        spec_item = specs.get(scenario_id)
        if spec_item:
            result.append(spec_item)
    return result


def _scenario_results(
    snapshot: Any, params: dict[str, Any], intent: str, settings: Settings
) -> list[dict[str, Any]]:
    if intent not in {"liquidity_forecast", "goal_feasibility", "portfolio_scenario"}:
        return []
    scenario_ids = params.get("scenario_ids") or DEFAULT_SCENARIO_IDS
    specs = _default_scenario_specs(list(scenario_ids), snapshot.base_currency)
    if not specs:
        return []
    try:
        from pvcfo.engine.scenarios import run_scenario_set

        baseline = _scenario_baseline(snapshot)
        result = run_scenario_set(
            baseline, int(params.get("horizon_months", 6)), specs, as_of=settings.as_of
        )
        return list(result.get("scenarios", []))
    except Exception:  # noqa: BLE001 - scenario preview is an enhancement, not required for answer
        return []


def _evidence_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": item.get("kind"),
        "id": item.get("entity_id"),
        "external_tx_id": item.get("external_tx_id"),
        "document_id": item.get("document_id"),
        "document_sha256": item.get("document_sha256"),
        "label": (item.get("snippet") or "")[:180],
        "date": item.get("date"),
        "category": item.get("category"),
        "snippet": (item.get("snippet") or "")[:280],
        "score": item.get("score"),
    }


def _document_kind_map(session: Session, workspace_id: str) -> dict[str, str]:
    from pvcfo.db.models import Document

    rows = session.scalars(select(Document).where(Document.workspace_id == workspace_id))
    mapping: dict[str, str] = {}
    for row in rows:
        meta = getattr(row, "extraction_meta", None) or {}
        kind = meta.get("doc_kind") or getattr(row, "kind", None)
        if kind:
            mapping[str(row.id)] = str(kind)
    return mapping


def _legacy_retrieve_evidence(
    session: Session,
    settings: Settings,
    workspace: Workspace,
    snapshot: Any,
    intent: str,
    params: dict[str, Any],
    question: str | None,
) -> list[dict[str, Any]]:
    """Legacy local RAG evidence plus deterministic fallback citations.

    Used for typed advisory intents whose numeric answer is computed from the
    ledger snapshot rather than from free-text evidence.  Evidence-intent
    questions go through the deterministic gate in
    :func:`_retrieve_evidence_result`.
    """
    evidence: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    query = " ".join(
        part
        for part in [
            question or "",
            INTENT_BY_ID[intent].label,
            " ".join(f"{k}={v}" for k, v in sorted(params.items()) if not isinstance(v, list)),
        ]
        if part
    ).strip()
    try:
        from pvcfo.rag.retrieval import search, search_hybrid

        # Prefer deterministic metadata+lexical hybrid retrieval for explicit
        # merchant/category/month questions; fall back to vector similarity for
        # open-ended local questions.  Both are local-only.
        results = search_hybrid(query, workspace_id=workspace.id, top_k=settings.rag_top_k, settings=settings)
        if not results:
            results = search(query, workspace_id=workspace.id, top_k=settings.rag_top_k, settings=settings)
        for item in results:
            key = (str(item.get("kind")), str(item.get("entity_id")))
            if key in seen:
                continue
            seen.add(key)
            evidence.append(
                {
                    "kind": item.get("kind"),
                    "id": item.get("entity_id"),
                    "external_tx_id": item.get("external_tx_id"),
                    "document_id": item.get("document_id"),
                    "document_sha256": item.get("document_sha256"),
                    "label": (item.get("snippet") or "")[:180],
                    "date": item.get("date"),
                    "category": item.get("category"),
                    "snippet": (item.get("snippet") or "")[:280],
                    "score": item.get("score"),
                }
            )
        if evidence:
            return evidence[: settings.rag_top_k]
    except Exception:  # noqa: BLE001 - RAG is optional for deterministic answers
        pass

    # Deterministic fallback: cite the largest relevant expense transactions.
    try:
        start, end = rolling_window_months(settings.as_of, 3)
        rows = list(
            session.scalars(
                select(Transaction)
                .where(
                    Transaction.workspace_id == workspace.id,
                    Transaction.status == "committed",
                    Transaction.booking_date >= start,
                    Transaction.booking_date <= end,
                )
                .order_by(Transaction.amount_minor.asc())
                .limit(5)
            )
        )
        for tx in rows:
            if category_type(tx.category) != "expense":
                continue
            key = ("transaction", tx.id)
            if key in seen:
                continue
            seen.add(key)
            evidence.append(
                {
                    "kind": "transaction",
                    "id": tx.id,
                    "external_tx_id": tx.external_tx_id,
                    "label": f"{tx.category} · {tx.booking_date.isoformat()} · {tx.reference or ''}".strip(),
                    "date": tx.booking_date.isoformat(),
                    "category": tx.category,
                    "snippet": (tx.description or tx.reference or "")[:200],
                    "score": None,
                }
            )
    except Exception:  # noqa: BLE001
        pass
    return evidence


def _retrieve_evidence_result(
    session: Session,
    settings: Settings,
    workspace: Workspace,
    snapshot: Any,
    intent: str,
    params: dict[str, Any],
    question: str | None,
) -> dict[str, Any]:
    """Return evidence plus the deterministic gate decision when applicable.

    Evidence/lookup questions (the same deterministic ``local_rag`` route used
    by ``/v1/rag/answer``) always pass through the acceptance gate.  Typed
    advisory questions keep the legacy local evidence path because their
    numeric answer is derived from the reconciled ledger snapshot, not from
    retrieval; the local answer's numeric oracle agreement is therefore
    unaffected.
    """

    text = (question or "").strip() if isinstance(question, str) else ""
    if text:
        try:
            from pvcfo.advisor.routing import EVIDENCE_INTENT, classify_question

            classification = classify_question(text)
        except Exception:  # noqa: BLE001 - routing failure must not remove local answer
            classification = {}
        if classification.get("intent") == EVIDENCE_INTENT:
            try:
                from pvcfo.rag.gate import retrieve_gated

                gate = retrieve_gated(
                    text,
                    workspace_id=workspace.id,
                    settings=settings,
                    top_k=settings.rag_top_k,
                    candidate_top_k=max(int(settings.rag_top_k) * 4, 40),
                    document_kinds=_document_kind_map(session, workspace.id),
                )
                evidence = [
                    _evidence_item(item) for item in (gate.get("citations") or [])
                ]
                return {
                    "evidence": evidence[: settings.rag_top_k],
                    "gate": gate,
                    "gate_applied": True,
                }
            except Exception as exc:  # noqa: BLE001 - explicit abstention, no fallback claims
                return {
                    "evidence": [],
                    "gate": {
                        "query": text,
                        "status": "INSUFFICIENT_EVIDENCE",
                        "abstained": True,
                        "clarification_required": False,
                        "reason": "Deterministic evidence gate was unavailable; no citation is claimed.",
                        "citations": [],
                        "transaction_citations": [],
                        "document_citations": [],
                        "counts": {"citations": 0, "transactions": 0, "documents": 0},
                        "diagnostics": {
                            "error": type(exc).__name__,
                            "deterministic": True,
                            "llm_used": False,
                        },
                    },
                    "gate_applied": True,
                }
    legacy = _legacy_retrieve_evidence(
        session, settings, workspace, snapshot, intent, params, question
    )
    return {"evidence": legacy, "gate": None, "gate_applied": False}


def retrieve_evidence(
    session: Session,
    settings: Settings,
    workspace: Workspace,
    snapshot: Any,
    intent: str,
    params: dict[str, Any],
    question: str | None,
) -> list[dict[str, Any]]:
    """Local RAG evidence for compatibility; evidence questions are gated."""
    return _retrieve_evidence_result(
        session, settings, workspace, snapshot, intent, params, question
    )["evidence"]


def local_analysis(
    session: Session,
    settings: Settings,
    workspace: Workspace,
    intent: str,
    params: dict[str, Any],
    question: str | None,
) -> dict[str, Any]:
    snapshot = build_financial_snapshot(session, workspace, as_of=settings.as_of, settings=settings)
    category_totals = _category_totals(session, settings, workspace, int(params.get("months", 3))) if intent == "spending_summary" else None
    retrieval = _retrieve_evidence_result(
        session, settings, workspace, snapshot, intent, params, question
    )
    evidence = retrieval["evidence"]
    scenarios = _scenario_results(snapshot, params, intent, settings)
    answer = build_local_answer(
        snapshot,
        intent,
        params,
        settings=settings,
        evidence=evidence,
        category_totals=category_totals,
        scenario_results=scenarios,
    )
    gate = retrieval.get("gate")
    if gate is not None:
        answer["evidence_status"] = gate.get("status")
        answer["evidence_abstained"] = bool(gate.get("abstained"))
        answer["evidence_gate"] = {
            "status": gate.get("status"),
            "abstained": bool(gate.get("abstained")),
            "clarification_required": bool(gate.get("clarification_required")),
            "reason": gate.get("reason"),
            "counts": gate.get("counts"),
            "signals": gate.get("signals"),
            "deterministic": True,
            "llm_used": False,
        }
        if gate.get("status") != "SUPPORTED":
            answer.setdefault("limitations", []).append(
                f"Evidence gate status {gate.get('status')}: {gate.get('reason') or 'no supported citation returned.'}"
            )
    return {
        "snapshot": snapshot,
        "answer": answer,
        "evidence": evidence,
        "scenarios": scenarios,
        "gate": gate,
    }


# ---------------------------------------------------------------------------
# Preview / consent
# ---------------------------------------------------------------------------

def _policy_public(policy: Any) -> dict[str, Any]:
    return {
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_digest": policy.digest,
        "mode": policy.mode,
        "purpose": policy.purpose,
    }


def _destination_public(destination: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": destination.get("id"),
        "provider": destination.get("provider"),
        "label": destination.get("label"),
        "host": destination.get("host"),
    }


def preview_advice(
    session: Session,
    settings: Settings,
    workspace: Workspace,
    *,
    intent: str,
    params: dict[str, Any] | None = None,
    question: str | None = None,
    mode: str | None = None,
    grant_consent: bool = True,
    actor: str = "local-user",
) -> dict[str, Any]:
    normalised = validate_advice_params(intent, params)
    if question is not None and (not isinstance(question, str) or len(question) > 2000):
        raise ValidationError("question must be a short string (max 2000 characters)")
    if mode is None:
        mode = "local_only" if settings.effective_mode == "local_only" else settings.effective_mode
    if mode not in ("local_only", "strict_hybrid", "controlled_hybrid"):
        raise ValidationError("Unsupported advice mode", details={"mode": mode})
    if mode != "local_only" and not settings.hybrid_enabled:
        raise ForbiddenError("Hybrid mode is not enabled for this deployment", code="HYBRID_DISABLED")

    analysis = local_analysis(session, settings, workspace, intent, normalised, question)
    snapshot = analysis["snapshot"]
    answer = analysis["answer"]
    base: dict[str, Any] = {
        "mode": mode,
        "intent": intent,
        "local_only": mode == "local_only",
        "local_only_required": False,
        "reasons": [],
        "snapshot_digest": snapshot.digest,
        "local_answer": answer,
        "warnings": list(snapshot.warnings),
    }
    if mode == "local_only":
        routing = build_routing(
            intent,
            question,
            mode=mode,
            hybrid_enabled=settings.hybrid_enabled,
            consent_allowed=False,
            local_only_required=False,
        )
        base["routing"] = routing
        append_audit_event(
            session,
            workspace.id,
            "advice.preview",
            actor=actor,
            payload={
                "intent": intent,
                "mode": mode,
                "snapshot_digest": snapshot.digest,
                "local_only": True,
                "routing": routing,
            },
            settings=settings,
        )
        base.update({"policy": None, "destination": None, "purpose": None, "features": None, "feature_digest": None, "consent": None})
        return base

    compiled: CompileResult = compile_outbound(snapshot, intent, mode=mode, params=normalised, settings=settings)
    routing = build_routing(
        intent,
        question,
        mode=mode,
        hybrid_enabled=settings.hybrid_enabled,
        consent_allowed=bool(grant_consent) and not compiled.local_only_required,
        local_only_required=bool(compiled.local_only_required),
    )
    base["routing"] = routing
    base.update(
        {
            "policy": {
                "policy_id": compiled.policy_id,
                "policy_version": compiled.policy_version,
                "policy_digest": compiled.policy_digest,
            }
            if compiled.policy_id
            else None,
            "destination": _destination_public(compiled.destination) if compiled.destination else None,
            "purpose": spec.PURPOSE,
            "features": compiled.features,
            "feature_digest": compiled.feature_digest,
            "feature_bytes": compiled.feature_bytes,
            "features_fields": compiled.feature_fields,
        }
    )
    if compiled.local_only_required:
        base.update({"local_only": True, "local_only_required": True, "reasons": compiled.reasons, "consent": None, "disclosure": None})
        append_audit_event(
            session,
            workspace.id,
            "advice.preview",
            actor=actor,
            payload={
                "intent": intent,
                "mode": mode,
                "snapshot_digest": snapshot.digest,
                "local_only_required": True,
                "reason_codes": [r["code"] for r in compiled.reasons],
                "routing": routing,
            },
            settings=settings,
        )
        return base

    policy = load_policy(mode, settings)
    destination = active_destination(settings, policy) or compiled.destination or {}
    destination_id = str(destination.get("id") or compiled.destination_id or "")
    preview_id = __import__("uuid").uuid4().hex
    now = utcnow()
    expires_at = now + timedelta(seconds=settings.consent_ttl_seconds)
    if not grant_consent:
        base.update(
            {
                "preview_id": preview_id,
                "consent": None,
                "disclosure": {
                    "max_distinct_per_window": int(policy.limits().get("disclosure_budget", {}).get("max_distinct_per_window", 5)),
                    "window_hours": int(policy.limits().get("disclosure_budget", {}).get("window_hours", 24)),
                    "would_be_new": None,
                    "reused": None,
                    "distinct_used": None,
                    "note": "Consent was not granted; preview only. Request preview again with consent before running hybrid.",
                },
            }
        )
        append_audit_event(
            session,
            workspace.id,
            "advice.preview",
            actor=actor,
            payload={
                "intent": intent,
                "mode": mode,
                "snapshot_digest": snapshot.digest,
                "feature_digest": compiled.feature_digest,
                "policy_digest": policy.digest,
                "preview_id": preview_id,
                "grant_consent": False,
                "routing": routing,
            },
            settings=settings,
        )
        return base

    claims = {
        "jti": preview_id,
        "workspace_id": workspace.id,
        "preview_id": preview_id,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_digest": policy.digest,
        "mode": mode,
        "purpose": spec.PURPOSE,
        "destination_id": destination_id,
        "intent": intent,
        "dto_digest": compiled.feature_digest,
        "snapshot_digest": snapshot.digest,
    }
    token = issue_consent_token(claims, settings, now=now)
    consent = Consent(
        id=preview_id,
        workspace_id=workspace.id,
        preview_id=preview_id,
        policy_id=policy.policy_id,
        policy_version=policy.policy_version,
        policy_digest=policy.digest,
        mode=mode,
        purpose=spec.PURPOSE,
        destination_id=destination_id,
        intent=intent,
        dto_digest=str(compiled.feature_digest),
        snapshot_digest=snapshot.digest,
        preview={
            "features": compiled.features,
            "feature_digest": compiled.feature_digest,
            "destination": _destination_public(destination),
            "policy": _policy_public(policy),
            "purpose": spec.PURPOSE,
            "local_only": False,
            "routing": routing,
        },
        status="active",
        created_by=actor,
        created_at=now,
        expires_at=expires_at,
    )
    gateway = get_gateway_client(settings)
    try:
        gateway.register_consent(
            {
                "jti": preview_id,
                "workspace_id": workspace.id,
                "policy_id": policy.policy_id,
                "policy_version": policy.policy_version,
                "policy_digest": policy.digest,
                "mode": mode,
                "purpose": spec.PURPOSE,
                "destination_id": destination_id,
                "intent": intent,
                "dto_digest": compiled.feature_digest,
                "snapshot_digest": snapshot.digest,
                "expires_at": expires_at.isoformat() + "Z",
                "scope": {
                    "fields": compiled.feature_fields,
                    "policy_id": policy.policy_id,
                    "destination_id": destination_id,
                },
            }
        )
    except GatewayUnavailableError as exc:
        raise GatewayUnavailableError(
            "Privacy gateway is unavailable; hybrid consent cannot be registered (fail closed)",
            details={"reason": exc.code},
        ) from exc
    session.add(consent)
    session.flush()
    append_audit_event(
        session,
        workspace.id,
        "advice.consent_granted",
        correlation_id=preview_id,
        actor=actor,
        payload={
            "intent": intent,
            "mode": mode,
            "policy_id": policy.policy_id,
            "policy_version": policy.policy_version,
            "policy_digest": policy.digest,
            "feature_digest": compiled.feature_digest,
            "destination_id": destination_id,
            "expires_at": expires_at.isoformat() + "Z",
            "routing": routing,
        },
        settings=settings,
    )
    append_audit_event(
        session,
        workspace.id,
        "advice.preview",
        correlation_id=preview_id,
        actor=actor,
        payload={
            "intent": intent,
            "mode": mode,
            "snapshot_digest": snapshot.digest,
            "feature_digest": compiled.feature_digest,
            "policy_digest": policy.digest,
            "destination_id": destination_id,
            "consent_id": preview_id,
            "routing": routing,
        },
        settings=settings,
    )
    base.update(
        {
            "preview_id": preview_id,
            "feature_digest": compiled.feature_digest,
            "feature_bytes": compiled.feature_bytes,
            "features_fields": compiled.feature_fields,
            "consent": {
                "id": preview_id,
                "token": token,
                "expires_at": expires_at.isoformat() + "Z",
                "status": "active",
            },
            "disclosure": {
                "max_distinct_per_window": int(policy.limits().get("disclosure_budget", {}).get("max_distinct_per_window", 5)),
                "window_hours": int(policy.limits().get("disclosure_budget", {}).get("window_hours", 24)),
                "would_be_new": None,
                "reused": None,
                "distinct_used": None,
                "note": "Budget is reserved atomically by the privacy gateway immediately before egress.",
            },
        }
    )
    return base


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------

def _run_to_dict(run: AdviceRun) -> dict[str, Any]:
    meta = run.gateway_meta or {}
    validation = run.validation or {}
    proposal = meta.get("proposal")
    gateway_obj = None
    if run.gateway_decision:
        gateway_obj = {
            "decision_id": run.gateway_decision_id,
            "state": run.gateway_decision,
            "reasons": list(run.gateway_reasons or []),
            "provider": run.provider,
            "model_id": run.model_id,
            "requested_model": meta.get("requested_model"),
            "actual_provider": meta.get("actual_provider"),
            "actual_model": meta.get("actual_model"),
            "model_config": meta.get("model_config"),
            "usage": meta.get("usage"),
            "cost": meta.get("cost"),
            "prompt_logging": meta.get("prompt_logging"),
            "safety_retention": meta.get("safety_retention"),
            "capture_digest": meta.get("capture_digest"),
            "capture_expires_at": meta.get("capture_expires_at"),
            "decision_at": meta.get("decision_at"),
            "latency_ms": meta.get("latency_ms"),
            "destination_id": meta.get("destination_id"),
            "request_id": meta.get("request_id"),
        }
    proposal_obj = None
    if meta.get("proposal_received"):
        proposal_obj = {
            "received": True,
            "valid": bool(validation.get("valid", False)),
            "proposal": proposal if validation.get("valid", False) else None,
            "rejection_reasons": validation.get("rejection_reasons", []),
            "recalculated": validation.get("recalculated", {}),
        }
    policy_obj = None
    if run.policy_id:
        policy_obj = {
            "policy_id": run.policy_id,
            "policy_version": run.policy_version,
            "policy_digest": run.policy_digest,
        }
    return {
        "id": run.id,
        "status": run.status,
        "mode": run.mode,
        "intent": run.intent,
        "question": run.question,
        "local_only": run.mode == "local_only",
        "routing": meta.get("routing"),
        "degraded": bool(run.degraded),
        "fallback_reason": run.fallback_reason,
        "policy": policy_obj,
        "snapshot_digest": run.snapshot_digest,
        "feature_digest": run.feature_digest,
        "feature_dto": run.feature_dto,
        "consent_id": run.consent_id,
        "gateway": gateway_obj,
        "proposal": proposal_obj,
        "validation": validation,
        "answer": run.answer,
        "narrative": run.narrative,
        "evidence_refs": run.evidence_refs,
        "assumptions": (run.answer or {}).get("assumptions", []),
        "audit_url": f"/v1/audit/{run.id}",
        "created_at": run.created_at.isoformat() + "Z" if run.created_at else None,
        "completed_at": run.completed_at.isoformat() + "Z" if run.completed_at else None,
    }


def _narrative_accepted(intent: str, proposal: dict[str, Any], validation: dict[str, Any]) -> str:
    actions = ", ".join(proposal.get("candidate_actions", [])) or "none"
    reasons = ", ".join(proposal.get("reason_codes", [])) or "none"
    return (
        f"The provider proposal was schema-valid and accepted by the local deterministic validator for {intent}. "
        f"Candidate actions: {actions}. Reason codes: {reasons}. Uncertainty: {proposal.get('uncertainty')}. "
        "All monetary values shown are recalculated locally; the cloud supplied only typed identifiers and bands. "
        "No transaction, trade, payment or external action is executed."
    )


def _narrative_rejected(reasons: list[dict[str, str]]) -> str:
    codes = ", ".join(r.get("code", "?") for r in reasons) or "UNKNOWN"
    return (
        f"The provider proposal was rejected by local validation ({codes}). "
        "No cloud-supplied calculation was accepted or displayed as a result; the deterministic local answer is shown instead."
    )


def _narrative_denied(reasons: list[str]) -> str:
    return (
        f"The privacy gateway denied the outbound disclosure ({', '.join(reasons) or 'POLICY_DENIED'}). "
        "No provider call was made; only the local deterministic result is shown."
    )


def _narrative_degraded(reasons: list[str]) -> str:
    return (
        f"The cloud provider path was unavailable ({', '.join(reasons) or 'PROVIDER_UNAVAILABLE'}); "
        "the local deterministic result is shown and disclosure was not broadened or retried with more data."
    )


def _make_run_row(
    session: Session,
    run_id: str,
    workspace: Workspace,
    *,
    intent: str,
    mode: str,
    question: str | None,
    params: dict[str, Any],
    snapshot_digest: str,
    answer: dict[str, Any],
    evidence: list[dict[str, Any]],
    status: str,
    policy: Any | None = None,
    feature_dto: dict[str, Any] | None = None,
    feature_digest: str | None = None,
    consent_id: str | None = None,
    gateway_decision: str | None = None,
    gateway_reasons: list[str] | None = None,
    gateway_decision_id: str | None = None,
    gateway_meta: dict[str, Any] | None = None,
    provider: str | None = None,
    model_id: str | None = None,
    validation: dict[str, Any] | None = None,
    narrative: str | None = None,
    fallback_reason: str | None = None,
    degraded: bool = False,
    error_code: str | None = None,
) -> AdviceRun:
    now = utcnow()
    run = AdviceRun(
        id=run_id,
        workspace_id=workspace.id,
        intent=intent,
        mode=mode,
        status=status,
        question=question,
        params=params,
        policy_id=policy.policy_id if policy else None,
        policy_version=policy.policy_version if policy else None,
        policy_digest=policy.digest if policy else None,
        snapshot_digest=snapshot_digest,
        feature_dto=feature_dto,
        feature_digest=feature_digest,
        gateway_decision=gateway_decision,
        gateway_reasons=list(gateway_reasons or []),
        gateway_decision_id=gateway_decision_id,
        gateway_meta=gateway_meta or {},
        consent_id=consent_id,
        provider=provider,
        model_id=model_id,
        validation=validation or {},
        answer=answer,
        evidence_refs=evidence,
        narrative=narrative,
        fallback_reason=fallback_reason,
        degraded=degraded,
        error_code=error_code,
        created_at=now,
        completed_at=now,
    )
    session.add(run)
    session.flush()
    return run


def run_advice(
    session: Session,
    settings: Settings,
    workspace: Workspace,
    *,
    intent: str,
    params: dict[str, Any] | None = None,
    question: str | None = None,
    mode: str | None = None,
    consent_token: str | None = None,
    preview_id: str | None = None,
    actor: str = "local-user",
) -> dict[str, Any]:
    normalised = validate_advice_params(intent, params)
    if question is not None and (not isinstance(question, str) or len(question) > 2000):
        raise ValidationError("question must be a short string (max 2000 characters)")
    if mode is None:
        mode = "local_only" if settings.effective_mode == "local_only" else settings.effective_mode
    if mode not in ("local_only", "strict_hybrid", "controlled_hybrid"):
        raise ValidationError("Unsupported advice mode", details={"mode": mode})
    if mode != "local_only" and not settings.hybrid_enabled:
        raise ForbiddenError("Hybrid mode is not enabled for this deployment", code="HYBRID_DISABLED")

    run_id = __import__("uuid").uuid4().hex
    analysis = local_analysis(session, settings, workspace, intent, normalised, question)
    snapshot = analysis["snapshot"]
    answer = analysis["answer"]
    evidence = analysis["evidence"]

    if mode == "local_only":
        routing = build_routing(
            intent,
            question,
            mode=mode,
            hybrid_enabled=settings.hybrid_enabled,
            consent_allowed=False,
            local_only_required=False,
        )
        run = _make_run_row(
            session,
            run_id,
            workspace,
            intent=intent,
            mode=mode,
            question=question,
            params=normalised,
            snapshot_digest=snapshot.digest,
            answer=answer,
            evidence=evidence,
            status="completed",
            narrative=answer.get("summary", ""),
            gateway_meta={"routing": routing},
        )
        append_audit_event(
            session,
            workspace.id,
            "advice.run_completed",
            correlation_id=run.id,
            actor=actor,
            payload={
                "intent": intent,
                "mode": mode,
                "local_only": True,
                "snapshot_digest": snapshot.digest,
                "status": "completed",
                "routing": routing,
            },
            settings=settings,
        )
        return _run_to_dict(run)

    # --- hybrid path -----------------------------------------------------
    if not consent_token:
        raise ConsentError("A valid consent token is required for hybrid runs", code="CONSENT_MISSING")
    claims = verify_consent_token(consent_token, settings)
    if claims.get("workspace_id") != workspace.id:
        raise ConsentError("Consent token belongs to a different workspace", code="CONSENT_SCOPE_MISMATCH")
    if claims.get("intent") != intent or claims.get("mode") != mode:
        raise ConsentError("Consent token does not match the requested intent or mode", code="CONSENT_SCOPE_MISMATCH")
    if preview_id and claims.get("preview_id") != preview_id:
        raise ConsentError("Consent token does not match the preview", code="CONSENT_SCOPE_MISMATCH")
    consent = session.get(Consent, str(claims.get("jti")))
    if consent is None or consent.workspace_id != workspace.id:
        raise ConsentError("Consent record is unknown", code="CONSENT_INVALID")
    if consent.status != "active" or consent.revoked_at is not None:
        raise ConsentError("Consent has been revoked", code="CONSENT_REVOKED")
    if consent.expires_at <= utcnow():
        consent.status = "expired"
        raise ConsentError("Consent has expired", code="CONSENT_EXPIRED")

    policy = load_policy(mode, settings)
    if claims.get("policy_id") != policy.policy_id or claims.get("policy_version") != policy.policy_version:
        raise ConsentError("Consent was issued for a different policy", code="CONSENT_SCOPE_MISMATCH")
    if claims.get("policy_digest") != policy.digest or consent.policy_digest != policy.digest:
        raise ConsentError("Policy changed since consent was granted", code="CONSENT_SCOPE_MISMATCH")
    if claims.get("snapshot_digest") != snapshot.digest:
        raise SnapshotChangedError(
            "The financial snapshot changed since preview; request a new preview and consent"
        )
    compiled = compile_outbound(snapshot, intent, mode=mode, params=normalised, settings=settings)
    if compiled.local_only_required:
        raise SnapshotChangedError(
            "The current snapshot can no longer be disclosed safely; request a new preview",
            details={"reasons": [r["code"] for r in compiled.reasons]},
        )
    if compiled.feature_digest != claims.get("dto_digest") or consent.dto_digest != compiled.feature_digest:
        raise SnapshotChangedError("Disclosure features changed since preview; request a new preview and consent")
    destination = active_destination(settings, policy)
    if destination is None or destination.get("id") != claims.get("destination_id") or consent.destination_id != claims.get("destination_id"):
        raise ConsentError("Consent destination is no longer allowed", code="CONSENT_SCOPE_MISMATCH")
    destination_id = str(destination.get("id"))
    routing = build_routing(
        intent,
        question,
        mode=mode,
        hybrid_enabled=settings.hybrid_enabled,
        consent_allowed=True,
        local_only_required=False,
    )

    # Create a pending run row before egress so the local run id is always traceable.
    run = _make_run_row(
        session,
        run_id,
        workspace,
        intent=intent,
        mode=mode,
        question=question,
        params=normalised,
        snapshot_digest=snapshot.digest,
        answer=answer,
        evidence=evidence,
        status="pending",
        policy=policy,
        feature_dto=compiled.features,
        feature_digest=compiled.feature_digest,
        consent_id=consent.id,
        narrative=None,
        gateway_meta={"routing": routing},
    )
    session.flush()
    append_audit_event(
        session,
        workspace.id,
        "advice.run_started",
        correlation_id=run.id,
        actor=actor,
        payload={
            "intent": intent,
            "mode": mode,
            "policy_id": policy.policy_id,
            "policy_version": policy.policy_version,
            "policy_digest": policy.digest,
            "feature_digest": compiled.feature_digest,
            "destination_id": destination_id,
            "consent_id": consent.id,
            "routing": routing,
        },
        settings=settings,
    )

    gateway = get_gateway_client(settings)
    requested_at = utcnow().isoformat() + "Z"
    gateway_meta: dict[str, Any] = {
        "destination_id": destination_id,
        "requested_at": requested_at,
        "routing": routing,
    }
    provider_name = effective_provider(settings)
    model_id: str | None = None
    if provider_name == "mock":
        model_id = str(destination.get("models", ["mock-advisor-v1"])[0])
    else:
        model_id = settings.cloud_model
    decision_state: str
    reasons: list[str]
    validation: dict[str, Any] = {}
    proposal_stored: dict[str, Any] | None = None
    gateway_decision_id: str | None = None
    capture_digest: str | None = None
    status = "completed"
    degraded = False
    fallback_reason: str | None = None
    narrative = ""
    try:
        response = gateway.execute(
            {
                "run_id": run.id,
                "workspace_id": workspace.id,
                "profile_key": workspace.id,
                "purpose": spec.PURPOSE,
                "policy_id": policy.policy_id,
                "policy_version": policy.policy_version,
                "policy_digest": policy.digest,
                "consent_token": consent_token,
                "destination_id": destination_id,
                "dto": compiled.features,
                "dto_digest": compiled.feature_digest,
                "snapshot_digest": snapshot.digest,
                "requested_at": requested_at,
                **({"risk_context": compiled.risk_context} if compiled.risk_context else {}),
            }
        )
    except GatewayUnavailableError as exc:
        decision_state = "DEGRADED_LOCAL"
        reasons = [exc.code or "GATEWAY_UNAVAILABLE"]
        status = "completed_degraded"
        degraded = True
        fallback_reason = "GATEWAY_UNAVAILABLE"
        gateway_decision_id = None
        narrative = _narrative_degraded(["GATEWAY_UNAVAILABLE"])
        gateway_meta.update({"gateway_error": True, "decision_at": utcnow().isoformat() + "Z"})
        response = None
    except Exception as exc:  # noqa: BLE001 - never let a gateway fault remove the local answer
        decision_state = "DEGRADED_LOCAL"
        reasons = ["GATEWAY_UNAVAILABLE"]
        status = "completed_degraded"
        degraded = True
        fallback_reason = "GATEWAY_UNAVAILABLE"
        narrative = _narrative_degraded(["GATEWAY_UNAVAILABLE"])
        gateway_meta.update({"gateway_error": True, "error_type": type(exc).__name__, "decision_at": utcnow().isoformat() + "Z"})
        response = None

    if response is not None:
        decision_state = str(response.get("state") or "DEGRADED_LOCAL")
        reasons = [str(r) for r in (response.get("reasons") or [])]
        gateway_decision_id = response.get("decision_id")
        capture_digest = response.get("capture_digest")
        model_id = response.get("model_id") or model_id
        gateway_meta.update(
            {
                "decision_at": response.get("decision_at"),
                "latency_ms": response.get("latency_ms"),
                "capture_digest": capture_digest,
                "capture_expires_at": response.get("capture_expires_at"),
                "disclosure": response.get("disclosure"),
                "provider_attempts": response.get("provider_attempts"),
                "retries": response.get("retries"),
                "circuit_open": response.get("circuit_open"),
                "provider": response.get("provider") or provider_name,
                "response_digest": response.get("response_digest"),
                # Provider-independent audit: actual model/provider, frozen
                # model configuration, token usage, cost and privacy flags.
                "requested_model": response.get("requested_model") or model_id,
                "actual_provider": response.get("actual_provider"),
                "actual_model": response.get("actual_model"),
                "model_config": response.get("model_config"),
                "usage": response.get("usage"),
                "cost": response.get("cost"),
                "prompt_logging": response.get("prompt_logging"),
                "safety_retention": response.get("safety_retention"),
                "provider_audit": response.get("provider_audit"),
            }
        )
        incoming = response.get("proposal")
        if decision_state == "RESPONSE_VALIDATED":
            gateway_meta["proposal_received"] = True
            validation = validate_proposal(
                incoming,
                intent=intent,
                snapshot=snapshot,
                dto=compiled.features,
            ).to_dict()
            proposal_stored = validation.get("proposal")
            if validation.get("valid"):
                status = "completed"
                narrative = _narrative_accepted(intent, validation.get("proposal", {}), validation)
            else:
                status = "rejected_proposal"
                narrative = _narrative_rejected(validation.get("rejection_reasons", []))
                append_audit_event(
                    session,
                    workspace.id,
                    "advice.proposal_rejected",
                    correlation_id=run.id,
                    actor=actor,
                    payload={
                        "intent": intent,
                        "reason_codes": [r["code"] for r in validation.get("rejection_reasons", [])],
                        "gateway_decision_id": gateway_decision_id,
                        "feature_digest": compiled.feature_digest,
                    },
                    settings=settings,
                )
        elif decision_state == "DENIED":
            status = "denied"
            narrative = _narrative_denied(reasons)
        elif decision_state in {"DEGRADED_LOCAL"}:
            status = "completed_degraded"
            degraded = True
            fallback_reason = reasons[0] if reasons else "PROVIDER_UNAVAILABLE"
            narrative = _narrative_degraded(reasons)
        elif decision_state == "REJECTED_RESPONSE":
            status = "completed_degraded"
            degraded = True
            fallback_reason = "INVALID_RESPONSE"
            narrative = _narrative_degraded(["INVALID_RESPONSE"])
        else:
            status = "completed_degraded"
            degraded = True
            fallback_reason = "PROVIDER_STATE_UNKNOWN"
            narrative = _narrative_degraded(["PROVIDER_STATE_UNKNOWN"])

    run.status = status
    run.degraded = degraded
    run.fallback_reason = fallback_reason
    run.gateway_decision = decision_state
    run.gateway_reasons = reasons
    run.gateway_decision_id = gateway_decision_id
    run.gateway_meta = {
        **gateway_meta,
        "proposal_received": bool(gateway_meta.get("proposal_received", False)),
        "proposal": proposal_stored if validation.get("valid") else None,
    }
    run.provider = provider_name
    run.model_id = model_id
    run.validation = validation
    run.narrative = narrative
    run.completed_at = utcnow()
    session.flush()
    append_audit_event(
        session,
        workspace.id,
        "advice.gateway_decision",
        correlation_id=run.id,
        actor=actor,
        payload={
            "run_id": run.id,
            "state": decision_state,
            "reason_codes": reasons,
            "decision_id": gateway_decision_id,
            "provider": provider_name,
            "model_id": model_id,
            "feature_digest": compiled.feature_digest,
            "snapshot_digest": snapshot.digest,
            "capture_digest": capture_digest,
            "validation_valid": bool(validation.get("valid")) if validation else None,
            "validation_reasons": [r["code"] for r in validation.get("rejection_reasons", [])] if validation else [],
            "routing": routing,
            "actual_provider": gateway_meta.get("actual_provider"),
            "actual_model": gateway_meta.get("actual_model"),
            "model_config": gateway_meta.get("model_config"),
            "usage": gateway_meta.get("usage"),
            "cost": gateway_meta.get("cost"),
            "prompt_logging": gateway_meta.get("prompt_logging"),
            "safety_retention": gateway_meta.get("safety_retention"),
        },
        settings=settings,
    )
    append_audit_event(
        session,
        workspace.id,
        "advice.run_completed",
        correlation_id=run.id,
        actor=actor,
        payload={
            "intent": intent,
            "mode": mode,
            "status": status,
            "degraded": degraded,
            "fallback_reason": fallback_reason,
            "local_only": False,
            "snapshot_digest": snapshot.digest,
            "routing": routing,
        },
        settings=settings,
    )
    return _run_to_dict(run)


def get_advice_run(session: Session, workspace_id: str, run_id: str) -> dict[str, Any]:
    run = session.get(AdviceRun, run_id)
    if run is None or run.workspace_id != workspace_id:
        raise NotFoundError("Advice run not found")
    return _run_to_dict(run)


def list_advice_runs(session: Session, workspace_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
    rows = list(
        session.scalars(
            select(AdviceRun)
            .where(AdviceRun.workspace_id == workspace_id)
            .order_by(AdviceRun.created_at.desc())
            .limit(min(max(limit, 1), 100))
        )
    )
    return [
        {
            "id": r.id,
            "intent": r.intent,
            "mode": r.mode,
            "status": r.status,
            "degraded": bool(r.degraded),
            "gateway_decision": r.gateway_decision,
            "route": ((r.gateway_meta or {}).get("routing") or {}).get("route"),
            "created_at": r.created_at.isoformat() + "Z" if r.created_at else None,
            "audit_url": f"/v1/audit/{r.id}",
        }
        for r in rows
    ]


def revoke_consent(
    session: Session,
    settings: Settings,
    workspace: Workspace,
    consent_id: str,
    *,
    actor: str = "local-user",
) -> dict[str, Any]:
    consent = session.get(Consent, consent_id)
    if consent is None or consent.workspace_id != workspace.id:
        raise NotFoundError("Consent not found")
    if consent.status == "active":
        consent.status = "revoked"
        consent.revoked_at = utcnow()
    gateway = get_gateway_client(settings)
    gateway_revoked = False
    try:
        gateway.revoke_consent(consent_id)
        gateway_revoked = True
    except GatewayUnavailableError:
        gateway_revoked = False
    append_audit_event(
        session,
        workspace.id,
        "advice.consent_revoked",
        correlation_id=consent_id,
        actor=actor,
        payload={
            "consent_id": consent_id,
            "intent": consent.intent,
            "mode": consent.mode,
            "gateway_revoked": gateway_revoked,
        },
        settings=settings,
    )
    session.flush()
    return {
        "id": consent.id,
        "status": consent.status,
        "revoked_at": consent.revoked_at.isoformat() + "Z" if consent.revoked_at else None,
        "gateway_revoked": gateway_revoked,
    }


def list_consents(session: Session, workspace_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = list(
        session.scalars(
            select(Consent)
            .where(Consent.workspace_id == workspace_id)
            .order_by(Consent.created_at.desc())
            .limit(min(max(limit, 1), 100))
        )
    )
    now = utcnow()
    out = []
    for c in rows:
        status = c.status
        if status == "active" and c.expires_at <= now:
            status = "expired"
        out.append(
            {
                "id": c.id,
                "intent": c.intent,
                "mode": c.mode,
                "status": status,
                "destination_id": c.destination_id,
                "policy_id": c.policy_id,
                "policy_version": c.policy_version,
                "feature_digest": c.dto_digest,
                "created_at": c.created_at.isoformat() + "Z" if c.created_at else None,
                "expires_at": c.expires_at.isoformat() + "Z" if c.expires_at else None,
                "revoked_at": c.revoked_at.isoformat() + "Z" if c.revoked_at else None,
                "preview": c.preview,
            }
        )
    return out
