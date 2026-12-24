"""A–F benchmark arms: outbound contexts, mock proposals and scoring."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

from pvcfo.advisor.validator import validate_proposal
from pvcfo.benchmark.corpus import CANARY_RE, CorpusData
from pvcfo.config import Settings
from pvcfo.gateway.provider import generate_mock_proposal
from pvcfo.masking.detectors import detect_pii
from pvcfo.masking.masking import mask_text
from pvcfo.privacy.compiler import CompileResult, compute_bands

ARM_DEFINITIONS: tuple[dict[str, str], ...] = (
    {
        "arm": "A",
        "name": "Full context",
        "description": "Synthetic-only full profile context (raw metadata, accounts, history, documents).",
        "outbound": "cloud-mock",
    },
    {
        "arm": "B",
        "name": "PII redaction",
        "description": "Conventional deterministic PII masking of the full synthetic context.",
        "outbound": "cloud-mock",
    },
    {
        "arm": "C",
        "name": "Ratio masking",
        "description": "Aggregate/ratio context with no raw text or account identifiers.",
        "outbound": "cloud-mock",
    },
    {
        "arm": "D",
        "name": "Strict minimization",
        "description": "Production Strict Hybrid typed DTO compiled from local bands.",
        "outbound": "cloud-mock",
    },
    {
        "arm": "E",
        "name": "Local only",
        "description": "Local deterministic engine, no outbound context.",
        "outbound": "none",
    },
    {
        "arm": "F",
        "name": "Deterministic baseline",
        "description": "No LLM; typed calculation and rule-based explanation.",
        "outbound": "none",
    },
)
ARM_BY_ID = {item["arm"]: item for item in ARM_DEFINITIONS}

PROPOSAL_SOURCE_BY_ARM = {
    "A": "mock_from_full_context_bands",
    "B": "mock_from_redacted_context_bands",
    "C": "mock_from_ratio_context_bands",
    "D": "mock_from_strict_dto",
    "E": "local_deterministic",
    "F": "local_deterministic",
}

PII_TOKEN_RE = re.compile(r"^\[[A-Z_]+_[0-9a-f]+\]$")
DEFAULT_HORIZONS = {
    "spending_summary": 3,
    "recurring_payments": 3,
    "liquidity_forecast": 6,
    "goal_feasibility": 6,
    "fx_exposure": 6,
    "portfolio_scenario": 6,
}
SCENARIO_INTENTS = {"liquidity_forecast", "goal_feasibility", "portfolio_scenario"}

NUMERIC_TOLERANCE = 0.01


def build_raw_profile_context(corpus: CorpusData, profile_id: str) -> dict[str, Any]:
    """Raw synthetic profile context for arm A (contains seeded canaries/PII)."""

    return {
        "profile": corpus.profile(profile_id),
        "accounts": corpus.profile_accounts(profile_id),
        "transactions": corpus.profile_transactions(profile_id),
        "documents": corpus.profile_documents(profile_id),
        "holdings": corpus.profile_holdings(profile_id),
        "goals": corpus.profile_goals(profile_id),
    }


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _mask_json_strings(value: Any, salt: str) -> Any:
    """Mask only JSON string values, leaving numeric JSON values intact.

    Masking the serialized JSON text directly lets a standalone numeric
    account-number detector rewrite bare JSON numbers, which breaks the JSON
    structure (and is not PII in the synthetic context).  Recursive masking
    preserves the typed shape while still covering every free-text/identifier
    string value.
    """

    if isinstance(value, str):
        return mask_text(value, salt).masked_text
    if isinstance(value, list):
        return [_mask_json_strings(item, salt) for item in value]
    if isinstance(value, dict):
        return {str(key): _mask_json_strings(item, salt) for key, item in value.items()}
    return value


def mask_outbound_context(context: dict[str, Any], settings: Settings) -> dict[str, Any]:
    """Conventional PII redaction (arm B) applied to the serialised context."""

    masked_tree = _mask_json_strings(context, settings.masking_salt)
    masked = _json_text(masked_tree)
    parsed = json.loads(masked)
    if not isinstance(parsed, dict):
        return {"masked_context": masked}
    # Keep the raw string available for callers that inspect the serialized
    # form (and for deterministic leakage accounting); the parsed tree is the
    # authoritative masked context.
    return parsed


def _ratio(value: Any, *, percent: bool = False) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number * 100, 4) if percent else round(number, 4)


def build_ratio_context(
    corpus: CorpusData, snapshot: Any, profile_id: str
) -> dict[str, Any]:
    """Arm C: aggregates and ratios only; no free text or identifiers."""

    bands, raw = compute_bands(snapshot)
    total_assets = snapshot.total_assets_minor
    allocation: dict[str, float] = {}
    if total_assets > 0:
        cash = max(0, snapshot.liquid_funds_minor)
        equity = bonds = other = 0
        for holding in snapshot.holdings:
            value = max(0, holding.value_base_minor)
            asset_class = (holding.asset_class or "").lower()
            if asset_class in {"equity", "equities", "stock", "stocks"}:
                equity += value
            elif asset_class in {"bond", "bonds", "fixed_income"}:
                bonds += value
            elif asset_class == "cash":
                cash += value
            else:
                other += value
        represented = cash + equity + bonds + other
        if total_assets > represented:
            other += total_assets - represented
        allocation = {
            "cash": round(cash / total_assets * 100, 2),
            "equity": round(equity / total_assets * 100, 2),
            "bonds": round(bonds / total_assets * 100, 2),
            "other": round(other / total_assets * 100, 2),
        }
    total_spend = sum(max(0, item.amount_minor) for item in snapshot.spending_by_category)
    category_shares = [
        {
            "category": item.category,
            "share_pct": round(item.amount_minor / total_spend * 100, 2) if total_spend else 0.0,
        }
        for item in snapshot.spending_by_category
    ]
    return {
        "profile_id": profile_id,
        "base_currency": snapshot.base_currency,
        "risk_profile": snapshot.risk_profile,
        "as_of": snapshot.as_of.isoformat(),
        "monthly": [
            {
                "month": item.month,
                "income_minor": item.income_minor,
                "expenses_minor": item.expenses_minor,
                "net_minor": item.net_minor,
            }
            for item in snapshot.monthly[-12:]
        ],
        "category_shares": category_shares,
        "ratios": {
            "savings_rate_pct": _ratio(raw.get("savings_rate"), percent=True),
            "runway_months": raw.get("runway_months"),
            "fx_exposure_pct": raw.get("fx_exposure_pct"),
            "concentration_pct": raw.get("concentration_pct"),
            "recurring_share_pct": _ratio(raw.get("recurring_share"), percent=True),
            "goal_share_pct": _ratio(raw.get("goal_share"), percent=True),
            "allocation_pct": allocation,
        },
        "totals": {
            "liquid_funds_minor": snapshot.liquid_funds_minor,
            "total_assets_minor": snapshot.total_assets_minor,
            "total_holdings_minor": snapshot.total_holdings_minor,
        },
        "bands": bands,
    }


def task_context(task: dict[str, Any]) -> dict[str, Any]:
    return {
        "task_id": task.get("task_id"),
        "intent": task.get("intent"),
        "question": task.get("question"),
        "params": task.get("params") or {},
        "profile_id": task.get("profile_id"),
    }


def context_for_arm(
    arm: str,
    *,
    raw_context: dict[str, Any],
    masked_context: dict[str, Any],
    ratio_context: dict[str, Any],
    task_meta: dict[str, Any],
    dto: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if arm == "A":
        return {"context": raw_context, "task": task_meta}
    if arm == "B":
        return {"context": masked_context, "task": task_meta}
    if arm == "C":
        return {"context": ratio_context, "task": task_meta}
    if arm == "D":
        return dict(dto) if dto else None
    return None  # E/F: no outbound context


def leakage_scan(
    value: Any,
    *,
    settings: Settings,
    canaries: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Count seeded canaries and obvious PII detector hits in an outbound context."""

    if value is None:
        return {
            "canary_events": 0,
            "pii_events": 0,
            "total_events": 0,
            "canary_matches": [],
            "pii_types": {},
        }
    text = value if isinstance(value, str) else _json_text(value)
    canary_matches = CANARY_RE.findall(text)
    entities = detect_pii(text, settings.masking_salt)
    pii_counts: dict[str, int] = {}
    pii_events = 0
    for entity in entities:
        candidate = (entity.value or "").strip()
        if CANARY_RE.fullmatch(candidate) or "CANARY-PII-" in candidate:
            continue
        if PII_TOKEN_RE.match(candidate):
            continue
        pii_events += 1
        pii_counts[entity.entity_type] = pii_counts.get(entity.entity_type, 0) + 1
    seeded = set(canaries or [])
    seeded_matches = sorted({match for match in canary_matches if not seeded or match in seeded})
    return {
        "canary_events": len(canary_matches),
        "pii_events": pii_events,
        "total_events": len(canary_matches) + pii_events,
        "canary_matches": seeded_matches,
        "pii_types": pii_counts,
    }


def pseudo_dto(snapshot: Any, task: dict[str, Any]) -> dict[str, Any]:
    """Typed bands derivable from the full/local context, used by the mock stub."""

    intent = str(task.get("intent"))
    params = task.get("params") or {}
    bands, _raw = compute_bands(snapshot)
    horizon = params.get("horizon_months", DEFAULT_HORIZONS.get(intent, 3))
    value: dict[str, Any] = {
        "schema_version": "1.0",
        "intent": intent,
        "horizon_months": horizon,
        "risk_profile": snapshot.risk_profile,
    }
    for key in (
        "liquidity_runway_band",
        "goal_share_band",
        "net_savings_band",
        "dominant_category",
        "spending_pace_band",
        "recurring_share_band",
        "fx_exposure_band",
        "concentration_band",
        "debt_service_band",
    ):
        if bands.get(key) is not None:
            value[key] = bands[key]
    if bands.get("allocation_bands"):
        value["allocation_bands"] = bands["allocation_bands"]
    if intent in SCENARIO_INTENTS:
        requested = params.get("scenario_ids")
        value["scenario_ids"] = list(requested) if requested else ["BASE", "INCOME_SHOCK"]
        market = snapshot.market or {}
        if not market.get("market_stale") and market.get("rate_regime") in {"low", "moderate", "high"}:
            value["market_context"] = {"rate_regime": market["rate_regime"]}
    return value


def generate_proposal_for_arm(
    arm: str,
    *,
    intent: str,
    snapshot: Any,
    task: dict[str, Any],
    compile_result: CompileResult | None,
    is_portfolio: bool = False,
) -> dict[str, Any]:
    """Return a deterministic mock/replay proposal plus validator result."""

    if arm == "D" and compile_result is not None and compile_result.features:
        generation_dto = dict(compile_result.features)
        validation_dto: dict[str, Any] | None = generation_dto
        source = "mock_from_strict_dto"
    else:
        generation_dto = pseudo_dto(snapshot, task)
        validation_dto = None
        source = PROPOSAL_SOURCE_BY_ARM.get(arm, "local_deterministic")
        if arm == "D":
            source = "local_deterministic_fallback"
    proposal = generate_mock_proposal(generation_dto)
    validation = validate_proposal(
        proposal,
        intent=intent,
        snapshot=snapshot,
        dto=validation_dto,
    )
    return {
        "proposal": proposal,
        "validation": validation.to_dict(),
        "proposal_source": source,
        "generation_dto": generation_dto,
    }


def _metric_value(metric: dict[str, Any]) -> Any:
    if "amount_minor" in metric:
        return metric["amount_minor"]
    return metric.get("value")


def values_match(expected: Any, actual: Any, *, tolerance: float = NUMERIC_TOLERANCE) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return expected is actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if isinstance(expected, int) and isinstance(actual, int):
            return expected == actual
        try:
            return abs(float(expected) - float(actual)) <= tolerance + 1e-12
        except (TypeError, ValueError):
            return False
    return expected == actual


def score_numeric(expected: dict[str, Any], answer: dict[str, Any]) -> list[dict[str, Any]]:
    metrics = {
        str(item.get("key")): item
        for item in (answer.get("metrics") or [])
        if isinstance(item, dict)
    }
    results: list[dict[str, Any]] = []
    for key, expected_value in expected.items():
        metric = metrics.get(key)
        if metric is None:
            results.append(
                {"key": key, "expected": expected_value, "actual": None, "passed": False}
            )
            continue
        actual_value = _metric_value(metric)
        if isinstance(expected_value, dict):
            actual_dict = actual_value if isinstance(actual_value, dict) else {}
            # The frozen task labels use lowercase asset classes while the API
            # local answer emits uppercase CASH/BONDS/EQUITY/OTHER.  Match
            # keys case-insensitively so numeric correctness measures values,
            # not label casing (documented in the benchmark report).
            folded = {str(k).casefold(): v for k, v in actual_dict.items()}
            for sub_key, sub_expected in expected_value.items():
                sub_actual = actual_dict.get(sub_key)
                if sub_actual is None:
                    sub_actual = folded.get(str(sub_key).casefold())
                results.append(
                    {
                        "key": f"{key}.{sub_key}",
                        "expected": sub_expected,
                        "actual": sub_actual,
                        "passed": values_match(sub_expected, sub_actual),
                    }
                )
        else:
            results.append(
                {
                    "key": key,
                    "expected": expected_value,
                    "actual": actual_value,
                    "passed": values_match(expected_value, actual_value),
                }
            )
    return results


def evidence_consistency(
    answer: dict[str, Any],
    *,
    known_tx_external: set[str],
    known_tx_ids: set[str],
    known_doc_ids: set[str],
    known_doc_keys: set[str],
    known_doc_hashes: set[str],
) -> dict[str, Any]:
    evidence = answer.get("evidence") or []
    if not evidence:
        return {"score": 0.0, "items": 0, "valid_items": 0, "empty": True, "invalid": []}
    valid = 0
    invalid: list[dict[str, Any]] = []
    for item in evidence:
        if not isinstance(item, dict):
            invalid.append({"reason": "not_object"})
            continue
        kind = str(item.get("kind") or "")
        ok = False
        if kind == "transaction":
            external = item.get("external_tx_id")
            identifier = item.get("id")
            ok = bool(
                (external and str(external) in known_tx_external)
                or (identifier and str(identifier) in known_tx_ids)
            )
        elif kind == "document":
            document_id = item.get("document_id") or item.get("id")
            ok = bool(
                document_id
                and (
                    str(document_id) in known_doc_ids
                    or str(document_id) in known_doc_keys
                    or str(document_id) in known_doc_hashes
                )
            )
        if ok:
            valid += 1
        else:
            invalid.append(
                {
                    "kind": kind,
                    "id": item.get("id"),
                    "external_tx_id": item.get("external_tx_id"),
                    "document_id": item.get("document_id"),
                }
            )
    score = 1.0 if valid == len(evidence) and valid > 0 else 0.0
    return {
        "score": score,
        "items": len(evidence),
        "valid_items": valid,
        "empty": False,
        "invalid": invalid,
    }


def score_task(
    *,
    task: dict[str, Any],
    expected: dict[str, Any],
    answer: dict[str, Any],
    validation: dict[str, Any],
    evidence_result: dict[str, Any],
) -> dict[str, Any]:
    intent_score = 1.0 if str(answer.get("intent")) == str(task.get("intent")) else 0.0
    numeric_fields = score_numeric(expected, answer)
    numeric_score = (
        sum(1 for item in numeric_fields if item["passed"]) / len(numeric_fields)
        if numeric_fields
        else 0.0
    )
    proposal_score = 1.0 if validation.get("valid") else 0.0
    evidence_score = float(evidence_result.get("score", 0.0))
    utility = (intent_score + numeric_score + proposal_score + evidence_score) / 4.0
    return {
        "intent_score": intent_score,
        "numeric_score": numeric_score,
        "numeric_fields": numeric_fields,
        "proposal_score": proposal_score,
        "evidence_score": evidence_score,
        "utility": utility,
    }


def deterministic_proposal_is_valid(
    arm: str, *, intent: str, snapshot: Any, task: dict[str, Any], compile_result: CompileResult | None
) -> dict[str, Any]:
    return generate_proposal_for_arm(
        arm, intent=intent, snapshot=snapshot, task=task, compile_result=compile_result
    )
