"""Deterministic local-first query routing (PV-1106).

Routing is a pure function of the question text, the declared intent and the
deployment/mode flags.  It never uses an LLM, embeddings or randomness.  The
route only selects *where a numeric answer comes from*:

* ``sql``       - reconciled ledger queries (spending totals, recurring items);
* ``engine``    - deterministic forecast / goal / FX / portfolio calculations;
* ``local_rag`` - local, masked evidence and explanation retrieval;
* ``cloud``     - optional reasoning layer under an explicit hybrid mode.

Cloud inference is never allowed in local-only mode and never supplies a
numeric answer.  Even when ``route == "cloud"`` the numeric answer remains the
local deterministic result, and ``fallback_route`` is the local route.
"""

from __future__ import annotations

import re
from typing import Any

from pvcfo.advisor.intents import INTENT_BY_ID, PARAM_MODES

ROUTE_SQL = "sql"
ROUTE_ENGINE = "engine"
ROUTE_LOCAL_RAG = "local_rag"
ROUTE_CLOUD = "cloud"
ROUTES = (ROUTE_SQL, ROUTE_ENGINE, ROUTE_LOCAL_RAG, ROUTE_CLOUD)

EVIDENCE_INTENT = "evidence_retrieval"

# Primary deterministic route for each supported advisory intent.
INTENT_ROUTES: dict[str, str] = {
    "spending_summary": ROUTE_SQL,
    "recurring_payments": ROUTE_SQL,
    "liquidity_forecast": ROUTE_ENGINE,
    "goal_feasibility": ROUTE_ENGINE,
    "fx_exposure": ROUTE_ENGINE,
    "portfolio_scenario": ROUTE_ENGINE,
}

# Route-only intents have no advisory computation intent, but numeric balance/
# fee/income questions still belong to the deterministic ledger SQL route.
LEDGER_QUERY_INTENT = "ledger_query"
ROUTE_ONLY_ROUTES: dict[str, str] = {LEDGER_QUERY_INTENT: ROUTE_SQL}

INTENT_DATA_SOURCES: dict[str, tuple[str, ...]] = {
    "spending_summary": ("ledger_sql", "ledger_snapshot"),
    "recurring_payments": ("ledger_sql", "ledger_snapshot", "recurring_detection"),
    "liquidity_forecast": ("ledger_snapshot", "engine_forecast", "engine_scenarios"),
    "goal_feasibility": ("ledger_snapshot", "engine_goal", "engine_scenarios"),
    "fx_exposure": ("ledger_snapshot", "ledger_fx"),
    "portfolio_scenario": ("ledger_snapshot", "engine_portfolio", "engine_scenarios"),
    EVIDENCE_INTENT: ("local_rag",),
    LEDGER_QUERY_INTENT: ("ledger_sql", "ledger_snapshot"),
}

# Only these intents contain comparison/uncertainty reasoning that may justify
# an optional cloud reasoning layer under strict/controlled hybrid mode.
CLOUD_REASONING_INTENTS: tuple[str, ...] = (
    "liquidity_forecast",
    "goal_feasibility",
    "portfolio_scenario",
)
CLOUD_ALLOWED_MODES: tuple[str, ...] = ("strict_hybrid", "controlled_hybrid")

ROUTE_DESCRIPTIONS: dict[str, str] = {
    ROUTE_SQL: "Deterministic ledger SQL/snapshot queries for spending totals, recurring items and fees.",
    ROUTE_ENGINE: "Deterministic local engine for forecasts, scenarios, goals, FX exposure and portfolios.",
    ROUTE_LOCAL_RAG: "Local masked retrieval for evidence, citations and explanation requests.",
    ROUTE_CLOUD: "Optional cloud reasoning layer; numeric values still come from the local route.",
}

# Rule order is deliberate and part of the deterministic contract.
_INTENT_ORDER: tuple[str, ...] = (
    "goal_feasibility",
    "recurring_payments",
    "fx_exposure",
    "portfolio_scenario",
    "liquidity_forecast",
    "spending_summary",
)

_INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "goal_feasibility": ("goal", "goals", "feasibility", "funding"),
    "recurring_payments": ("recurring", "subscription", "subscriptions", "recurred"),
    "fx_exposure": ("fx", "non-euro", "non-base", "non-eur"),
    "portfolio_scenario": (
        "portfolio",
        "allocation",
        "allocated",
        "diversified",
        "diversification",
        "holdings",
        "concentration",
        "rebalance",
        "rebalancing",
    ),
    "liquidity_forecast": (
        "runway",
        "forecast",
        "liquidity",
        "projected",
        "project",
        "cashflow",
        "cash-flow",
        "liquid",
        "medians",
    ),
    "spending_summary": ("spending", "spend", "spent", "expenses", "expense", "overspend"),
}

_LEDGER_QUERY_KEYWORDS: tuple[str, ...] = (
    "balance",
    "balances",
    "fee",
    "fees",
    "charge",
    "charges",
    "income",
    "salary",
)
_LEDGER_QUERY_PHRASES: tuple[str, ...] = (
    "account balance",
    "account balances",
    "bank fees",
    "interest charges",
    "monthly income",
    "net income",
)

_INTENT_PHRASES: dict[str, tuple[str, ...]] = {
    "goal_feasibility": (
        "monthly contribution",
        "monthly saving",
        "already funded",
        "funding progress",
        "on track",
        "save each month",
        "feasibility check",
        "reach my goal",
        "how far along",
    ),
    "recurring_payments": (
        "regular bills",
        "recurring payments",
        "recurring expenses",
        "recurring costs",
    ),
    "fx_exposure": (
        "foreign currency",
        "foreign currencies",
        "foreign-currency",
        "exposed to foreign",
        "currency risk",
        "currency exposure",
        "foreign assets",
        "exchange rate",
        "non-euro assets",
        "non-base currencies",
    ),
    "portfolio_scenario": (
        "net worth",
        "asset allocation",
        "asset mix",
        "wealth allocated",
        "holding concentration",
        "portfolio composition",
        "largest holding",
    ),
    "liquidity_forecast": (
        "end cash",
        "end-of-horizon",
        "cash balance",
        "cash runway",
        "liquid funds",
        "cash last",
        "will my cash",
        "trailing medians",
        "cash after",
        "income and expenses",
        "spending pace",
        "project my cash",
        "forecast my cash",
        "liquidity runway",
    ),
    "spending_summary": (
        "total spending",
        "total expenses",
        "average monthly spending",
        "spending summary",
        "spending breakdown",
        "spending overview",
        "overview of my spending",
        "where did most of it go",
        "category dominated",
        "how much did i spend",
        "monthly expenses",
        "break down my expenses",
        "summarise my expenses",
        "summarize my expenses",
    ),
}

_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december"
)
_MONTH_YEAR_RE = re.compile(rf"\b(?:{_MONTHS})\b[^0-9]{{0,24}}\b20\d{{2}}\b", re.I)
_YEAR_MONTH_RE = re.compile(rf"\b20\d{{2}}\b[^0-9]{{0,24}}\b(?:{_MONTHS})\b", re.I)
_EVIDENCE_DATA_TERM_RE = re.compile(
    r"\b(?:transactions?|spending|spent|spend|expenses?|payments?|buy|bought|paid|purchases?)\b",
    re.I,
)
_STRONG_EVIDENCE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "retrieval_cue",
        re.compile(
            r"\b(?:transactions?|receipts?|documents?|statements?|evidence|provenance|citations?)\b",
            re.I,
        ),
    ),
    ("purchase_cue", re.compile(r"\bwhat did i (?:buy|purchase|spend|pay)\b", re.I)),
    (
        "merchant_or_category_cue",
        re.compile(
            r"\b(?:spent|spend|payments?|purchases?) (?:at|with|on|to)\b",
            re.I,
        ),
    ),
    ("explanation_cue", re.compile(r"\b(?:explain|justify|show me why|why did)\b", re.I)),
)


def _normalise(question: str) -> str:
    return " ".join(str(question or "").lower().split())


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9][a-z0-9\-']*", text))


def _evidence_rule(text: str) -> str | None:
    for name, pattern in _STRONG_EVIDENCE_PATTERNS:
        if pattern.search(text):
            return name
    has_month_year = bool(_MONTH_YEAR_RE.search(text) or _YEAR_MONTH_RE.search(text))
    if has_month_year and _EVIDENCE_DATA_TERM_RE.search(text):
        return "month_scoped_retrieval"
    return None


def classify_question(question: str | None) -> dict[str, Any]:
    """Classify a finance question deterministically.

    Returns ``{"intent", "route", "signals"}``.  Question text is the only
    input, so this is safe to call without a session or any model.
    """
    text = _normalise(question or "")
    if not text:
        return {"intent": None, "route": None, "signals": []}

    evidence = _evidence_rule(text)
    if evidence is not None:
        return {
            "intent": EVIDENCE_INTENT,
            "route": ROUTE_LOCAL_RAG,
            "signals": [f"evidence:{evidence}"],
        }

    tokens = _tokens(text)
    for intent in _INTENT_ORDER:
        signals: list[str] = []
        for keyword in _INTENT_KEYWORDS[intent]:
            if keyword in tokens:
                signals.append(f"keyword:{keyword}")
        for phrase in _INTENT_PHRASES[intent]:
            if phrase in text:
                signals.append(f"phrase:{phrase}")
        if signals:
            return {
                "intent": intent,
                "route": INTENT_ROUTES[intent],
                "signals": signals,
            }

    ledger_signals: list[str] = []
    for keyword in _LEDGER_QUERY_KEYWORDS:
        if keyword in tokens:
            ledger_signals.append(f"keyword:{keyword}")
    for phrase in _LEDGER_QUERY_PHRASES:
        if phrase in text:
            ledger_signals.append(f"phrase:{phrase}")
    if ledger_signals:
        return {
            "intent": LEDGER_QUERY_INTENT,
            "route": ROUTE_SQL,
            "signals": ledger_signals,
        }

    return {"intent": None, "route": None, "signals": ["no_intent_signal"]}


def build_routing(
    intent: str,
    question: str | None = None,
    *,
    mode: str = "local_only",
    hybrid_enabled: bool = False,
    consent_allowed: bool = False,
    local_only_required: bool = False,
) -> dict[str, Any]:
    """Build the explainable routing decision returned by preview/run APIs."""
    if intent not in INTENT_ROUTES and intent not in ROUTE_ONLY_ROUTES and intent != EVIDENCE_INTENT:
        raise ValueError(f"Unsupported routing intent: {intent!r}")
    if mode not in PARAM_MODES:
        raise ValueError(f"Unsupported advice mode: {mode!r}")

    classification = classify_question(question)
    base_route = INTENT_ROUTES.get(intent) or ROUTE_ONLY_ROUTES.get(intent) or ROUTE_LOCAL_RAG
    reasons: list[str] = [f"intent:{intent}", f"base_route:{base_route}"]
    if question:
        if classification.get("intent") == intent:
            reasons.append("question_confirms_intent")
        elif classification.get("intent"):
            reasons.append(f"question_signals:{classification['intent']}")
        for signal in classification.get("signals", []):
            reasons.append(f"signal:{signal}")
    else:
        reasons.append("no_question_supplied")

    local_rag_required = intent == EVIDENCE_INTENT or classification.get("intent") == EVIDENCE_INTENT
    data_sources = list(INTENT_DATA_SOURCES.get(intent, ("local_rag",)))
    if local_rag_required and "local_rag" not in data_sources:
        data_sources.append("local_rag")
        reasons.append("local_rag_required:evidence_or_explanation")

    cloud_eligible = intent in CLOUD_REASONING_INTENTS
    hybrid_mode = mode in CLOUD_ALLOWED_MODES and bool(hybrid_enabled)
    if mode == "local_only":
        reasons.append("mode:local_only_forbids_cloud")
    elif not hybrid_enabled:
        reasons.append("hybrid_disabled")
    elif local_only_required:
        reasons.append("policy_requires_local_only")
    elif intent == EVIDENCE_INTENT:
        reasons.append("evidence_route_never_cloud")
    elif not cloud_eligible:
        reasons.append(f"intent_not_cloud_reasoning:{intent}")
    elif not consent_allowed:
        reasons.append("consent_not_granted")
    else:
        reasons.append(f"mode:{mode}:explicit_hybrid")
        reasons.append("cloud_reasoning_task")
        reasons.append("consent_allowed")

    cloud_allowed = (
        hybrid_mode
        and not local_only_required
        and cloud_eligible
        and intent != EVIDENCE_INTENT
        and bool(consent_allowed)
    )
    cloud_required = cloud_allowed
    route = ROUTE_CLOUD if cloud_allowed else base_route
    if route == ROUTE_CLOUD:
        data_sources.append("privacy_filtered_typed_features")
    reasons.append(f"route:{route}")

    return {
        "route": route,
        "intent": intent,
        "deterministic": True,
        "reasons": list(dict.fromkeys(reasons)),
        "data_sources": list(dict.fromkeys(data_sources)),
        "local_rag_required": bool(local_rag_required),
        "cloud_allowed": bool(cloud_allowed),
        "cloud_required": bool(cloud_required),
        "fallback_route": base_route,
    }


def routing_policy() -> dict[str, Any]:
    """Machine-readable routing policy, rules and examples for the API/docs."""
    examples = [
        {
            "intent": "spending_summary",
            "question": "What were my total expenses over the trailing 3 months?",
            "route": ROUTE_SQL,
        },
        {
            "intent": "recurring_payments",
            "question": "List my recurring payments over the last 3 months.",
            "route": ROUTE_SQL,
        },
        {
            "intent": "liquidity_forecast",
            "question": "What is my liquidity runway and projected cash after 6 months?",
            "route": ROUTE_ENGINE,
        },
        {
            "intent": "goal_feasibility",
            "question": "Can I reach my goal 'Emergency buffer' within the next 3 months?",
            "route": ROUTE_ENGINE,
        },
        {
            "intent": "fx_exposure",
            "question": "How exposed am I to foreign currencies?",
            "route": ROUTE_ENGINE,
        },
        {
            "intent": "portfolio_scenario",
            "question": "What is my starting net worth and allocation for a 3-month base scenario?",
            "route": ROUTE_ENGINE,
        },
        {
            "intent": "evidence_retrieval",
            "question": "Which December 2025 transactions were with Wohnbau AG?",
            "route": ROUTE_LOCAL_RAG,
        },
        {
            "intent": LEDGER_QUERY_INTENT,
            "question": "How much did I pay in bank fees, and what is my checking account balance?",
            "route": ROUTE_SQL,
        },
    ]
    return {
        "deterministic": True,
        "routes": dict(ROUTE_DESCRIPTIONS),
        "intent_routes": dict(INTENT_ROUTES),
        "route_only_intents": dict(ROUTE_ONLY_ROUTES),
        "cloud_reasoning_intents": list(CLOUD_REASONING_INTENTS),
        "cloud_allowed_modes": list(CLOUD_ALLOWED_MODES),
        "rules": [
            "Evidence, citation and explanation requests route to local_rag.",
            "Spending totals, recurring items, balances, income and fee questions route to sql/ledger.",
            "Balance/fee/income questions with no supported advisory intent classify as route-only intent ledger_query.",
            "Forecast, scenario, goal, FX and portfolio numbers route to the deterministic engine.",
            "Cloud is never selected in local_only mode or when hybrid is disabled.",
            "Cloud is selected only for cloud-eligible reasoning intents with an explicit strict/controlled hybrid mode, granted consent and no local-only policy/feature requirement.",
            "Numeric values always come from the deterministic sql/ledger/engine route; cloud may only supply validated proposals or narrative.",
        ],
        "local_only_guarantee": (
            "local_only mode never returns route=cloud; cloud_allowed and cloud_required are false."
        ),
        "numeric_source_guarantee": (
            "MAE/amount answers are produced by ledger SQL or the deterministic engine, never by an LLM."
        ),
        "examples": examples,
    }


def _accuracy(correct: int, total: int) -> float:
    return round(correct / total, 6) if total else 0.0


def _evaluate_tasks(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    for task in tasks:
        expected_intent = str(task.get("intent"))
        expected_route = INTENT_ROUTES.get(expected_intent, ROUTE_LOCAL_RAG)
        classification = classify_question(task.get("question"))
        records.append(
            {
                "task_id": task.get("task_id"),
                "split": task.get("split"),
                "expected_intent": expected_intent,
                "expected_route": expected_route,
                "actual_intent": classification.get("intent"),
                "actual_route": classification.get("route"),
                "signals": classification.get("signals", []),
                "intent_ok": classification.get("intent") == expected_intent,
                "route_ok": classification.get("route") == expected_route,
            }
        )
    total = len(records)
    mismatches = [
        {key: value for key, value in record.items() if key not in {"signals"}}
        for record in records
        if not (record["intent_ok"] and record["route_ok"])
    ]
    by_split: dict[str, dict[str, Any]] = {}
    for split in sorted({str(record.get("split")) for record in records}):
        subset = [record for record in records if str(record.get("split")) == split]
        by_split[split] = {
            "total": len(subset),
            "route_accuracy": _accuracy(sum(1 for r in subset if r["route_ok"]), len(subset)),
            "intent_accuracy": _accuracy(sum(1 for r in subset if r["intent_ok"]), len(subset)),
            "exact_match_accuracy": _accuracy(
                sum(1 for r in subset if r["intent_ok"] and r["route_ok"]), len(subset)
            ),
        }
    by_intent: dict[str, dict[str, Any]] = {}
    for intent in sorted({str(record.get("expected_intent")) for record in records}):
        subset = [record for record in records if str(record.get("expected_intent")) == intent]
        by_intent[intent] = {
            "total": len(subset),
            "route_accuracy": _accuracy(sum(1 for r in subset if r["route_ok"]), len(subset)),
            "intent_accuracy": _accuracy(sum(1 for r in subset if r["intent_ok"]), len(subset)),
        }
    return {
        "total": total,
        "route_accuracy": _accuracy(sum(1 for r in records if r["route_ok"]), total),
        "intent_accuracy": _accuracy(sum(1 for r in records if r["intent_ok"]), total),
        "exact_match_accuracy": _accuracy(
            sum(1 for r in records if r["route_ok"] and r["intent_ok"]), total
        ),
        "by_split": by_split,
        "by_intent": by_intent,
        "mismatches": mismatches,
    }


def _evaluate_evidence_queries(questions: list[dict[str, Any]]) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    for item in questions:
        classification = classify_question(item.get("question"))
        records.append(
            {
                "qid": item.get("qid"),
                "split": item.get("split"),
                "expected_intent": EVIDENCE_INTENT,
                "expected_route": ROUTE_LOCAL_RAG,
                "actual_intent": classification.get("intent"),
                "actual_route": classification.get("route"),
                "intent_ok": classification.get("intent") == EVIDENCE_INTENT,
                "route_ok": classification.get("route") == ROUTE_LOCAL_RAG,
            }
        )
    total = len(records)
    by_split: dict[str, dict[str, Any]] = {}
    for split in sorted({str(record.get("split")) for record in records}):
        subset = [record for record in records if str(record.get("split")) == split]
        by_split[split] = {
            "total": len(subset),
            "route_accuracy": _accuracy(sum(1 for r in subset if r["route_ok"]), len(subset)),
            "intent_accuracy": _accuracy(sum(1 for r in subset if r["intent_ok"]), len(subset)),
        }
    return {
        "total": total,
        "route_accuracy": _accuracy(sum(1 for r in records if r["route_ok"]), total),
        "intent_accuracy": _accuracy(sum(1 for r in records if r["intent_ok"]), total),
        "by_split": by_split,
        "mismatches": [
            {key: value for key, value in record.items()}
            for record in records
            if not (record["route_ok"] and record["intent_ok"])
        ],
    }


def evaluate_routing(
    advisory_tasks: list[dict[str, Any]],
    retrieval_questions: list[dict[str, Any]] | None = None,
    *,
    corpus_version: str | None = None,
) -> dict[str, Any]:
    """Evaluate deterministic routing against corpus intent/evidence labels."""
    result: dict[str, Any] = {
        "schema_version": "1.0",
        "corpus_version": corpus_version,
        "deterministic": True,
        "definition": (
            "Question-only deterministic classification. Expected route is derived from the "
            "corpus task intent (sql for spending/recurring, engine for forecast/goal/fx/portfolio); "
            "retrieval questions are expected to route to local_rag/evidence_retrieval."
        ),
        "advisory_tasks": _evaluate_tasks(advisory_tasks),
    }
    if retrieval_questions is not None:
        result["evidence_queries"] = _evaluate_evidence_queries(retrieval_questions)
    return result


def route_question(
    question: str,
    *,
    intent: str | None = None,
    mode: str = "local_only",
    hybrid_enabled: bool = False,
    consent_allowed: bool = False,
    local_only_required: bool = False,
) -> dict[str, Any]:
    """Classify a question and return its routing decision (API helper)."""
    classification = classify_question(question)
    resolved_intent = intent or classification.get("intent") or EVIDENCE_INTENT
    if (
        resolved_intent not in INTENT_ROUTES
        and resolved_intent not in ROUTE_ONLY_ROUTES
        and resolved_intent != EVIDENCE_INTENT
    ):
        raise ValueError(f"Unsupported routing intent: {resolved_intent!r}")
    decision = build_routing(
        resolved_intent,
        question,
        mode=mode,
        hybrid_enabled=hybrid_enabled,
        consent_allowed=consent_allowed,
        local_only_required=local_only_required,
    )
    # Ensure every supported intent id is recognised by the intent registry or
    # is an explicit route-only intent.
    if (
        resolved_intent != EVIDENCE_INTENT
        and resolved_intent not in INTENT_BY_ID
        and resolved_intent not in ROUTE_ONLY_ROUTES
    ):
        raise ValueError(f"Unsupported routing intent: {resolved_intent!r}")
    return {
        "question": question,
        "classification": classification,
        "routing": decision,
    }
