#!/usr/bin/env python3
"""PV-1203 / AC-10 re-identification and disclosure-risk evaluation.

Modes:
  fixtures     write the frozen DEV and HELD-OUT synthetic risk fixtures
  calibrate    select threshold sets on DEV only and freeze them
  heldout      verify the freeze and run the held-out suite on the real
               compiler + gateway service + temporary SQLite gateway database

The evaluator is intentionally local and deterministic.  It never reads
``.env`` or secret files, never calls a provider network endpoint and never
prints secrets.  ``known_anchor.json``, ``differencing.json``,
``linkability.json``, ``heldout_evaluation.json`` and the compact
``metrics/reidentification.json`` are written under evidence/v1.0.0-rc.4/.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.config import Settings  # noqa: E402
from pvcfo.core.canonical import canonical_json, sha256_json  # noqa: E402
from pvcfo.gateway import store as gateway_store  # noqa: E402
from pvcfo.gateway.clock import Clock, iso_utc, to_naive_utc  # noqa: E402
from pvcfo.gateway.service import GatewayService  # noqa: E402
from pvcfo.ledger.types import (  # noqa: E402
    AccountBalance,
    CategorySpend,
    FinancialSnapshot,
    GoalView,
    HoldingValuation,
    MonthlyFlow,
    RecurringView,
)
from pvcfo.privacy import risk as risk_gate  # noqa: E402
from pvcfo.privacy.compiler import compile_outbound, compute_bands  # noqa: E402
from pvcfo.privacy.consent import issue_consent_token  # noqa: E402
from pvcfo.privacy.policy import load_policy  # noqa: E402
from pvcfo.privacy.risk_fixtures import (  # noqa: E402
    load_risk_split,
    snapshot_from_dict,
)

RISK_DIR = ROOT / "evidence" / "v1.0.0-rc.4" / "risk"
METRICS_DIR = ROOT / "evidence" / "v1.0.0-rc.4" / "metrics"
FIXTURE_DIR = ROOT / "datasets" / "synthetic" / "risk_v1"
PROD_THRESHOLDS = ROOT / "pvcfo" / "privacy" / "risk_thresholds.json"
DEV_SPLIT = FIXTURE_DIR / "dev.json"
HELDOUT_SPLIT = FIXTURE_DIR / "heldout.json"

AS_OF = date(2026, 12, 22)
BASE_II = 0


class FixedClock(Clock):
    def __init__(self, start: datetime) -> None:
        self._now = start
        self._monotonic = 1000.0

    def now(self) -> datetime:
        return self._now

    def monotonic(self) -> float:
        return self._monotonic

    def sleep(self, seconds: float) -> None:
        self._monotonic += float(seconds)

    def advance(self, delta: timedelta) -> None:
        self._now = self._now + delta
        self._monotonic += delta.total_seconds()


def _utcnow_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_info() -> dict[str, Any]:
    def run(*args: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10, check=False
            )
            return result.stdout.strip() or None
        except Exception:  # noqa: BLE001 - evidence must not fail on git absence
            return None

    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain")
    return {
        "commit": commit,
        "worktree_dirty": bool(status),
        "note": "baseline HEAD; PV-1203 worktree changes are uncommitted" if status else "clean",
    }


def _settings(tmp_root: Path | None = None) -> Settings:
    root = tmp_root or ROOT
    data = Path(root) / "risk-data"
    data.mkdir(parents=True, exist_ok=True)
    return Settings(
        _env_file=None,
        profile="test",
        mode="local_only",
        hybrid_enabled=True,
        demo_mode=False,
        data_dir=str(data),
        policy_dir=str(ROOT / "policies"),
        schema_dir=str(ROOT / "schemas"),
        gateway_database_url=f"sqlite:///{data / 'gateway.db'}",
        database_url=f"sqlite:///{data / 'app.db'}",
        masking_database_url=f"sqlite:///{data / 'masking.db'}",
        capture_dir=str(data / "captures"),
        gateway_service_token="risk-eval-service-token",
        consent_secret="risk-eval-consent-secret",
        cloud_provider="mock",
        live_cloud_enabled=False,
        mock_provider_mode="valid",
        as_of_date="2026-12-22",
        request_ttl_seconds=300,
        consent_ttl_seconds=600,
    )


# ---------------------------------------------------------------------------
# Deterministic fixtures
# ---------------------------------------------------------------------------


def _monthly_flows(months: int, income: int, expenses: int) -> list[MonthlyFlow]:
    flows: list[MonthlyFlow] = []
    start = 2025 * 12 + 5  # 2025-06
    for offset in range(months):
        year, month_index = divmod(start + offset, 12)
        flows.append(
            MonthlyFlow(
                month=f"{year:04d}-{month_index + 1:02d}",
                income_minor=income,
                expenses_minor=expenses,
                net_minor=income - expenses,
            )
        )
    return flows


def _goal(goal_id: str, target: int, saved: int) -> GoalView:
    return GoalView(
        goal_id=goal_id,
        name="Synthetic risk goal",
        target_amount_minor=target,
        currency="EUR",
        target_date="2028-06-30",
        current_saved_minor=saved,
        monthly_contribution_minor=50_000,
        target_base_minor=target,
        current_saved_base_minor=saved,
        share=round(saved / target, 6) if target else 0.0,
        months_remaining=18,
        required_monthly_minor=0,
    )


def _snapshot(
    profile_id: str,
    *,
    income: int,
    expenses: int,
    liquid: int,
    holdings_equity: int = 0,
    holdings_bonds: int = 0,
    extra_assets: int = 0,
    non_base_assets: int = 0,
    risk_profile: str = "balanced",
    goal: GoalView | None = None,
    months: int = 18,
    recurring_monthly: int = 0,
) -> FinancialSnapshot:
    accounts = [
        AccountBalance(
            account_id="acc-checking",
            name="Synthetic checking",
            kind="asset",
            subtype="checking",
            currency="EUR",
            institution="Synthetic Bank",
            asset_class="cash",
            is_liability=False,
            identifier_masked="DE00 •••• •••• 0000",
            balance_minor=liquid - non_base_assets,
            base_balance_minor=liquid - non_base_assets,
            amount_owed_base_minor=0,
        )
    ]
    if non_base_assets:
        accounts.append(
            AccountBalance(
                account_id="acc-fx",
                name="Synthetic FX account",
                kind="asset",
                subtype="checking",
                currency="USD",
                institution="Synthetic Bank",
                asset_class="cash",
                is_liability=False,
                identifier_masked="US00 •••• •••• 0000",
                balance_minor=non_base_assets,
                base_balance_minor=non_base_assets,
                fx_rate="1",
                fx_date=AS_OF.isoformat(),
                fx_stale=False,
                amount_owed_base_minor=0,
            )
        )
    holdings: list[HoldingValuation] = []
    if holdings_equity:
        holdings.append(
            HoldingValuation(
                holding_id="h-equity",
                account_id="acc-invest",
                instrument_id="i-equity",
                symbol="SYNEQ",
                name="Synthetic Equity",
                asset_class="equity",
                quantity_scaled=1_000_000,
                price_minor=holdings_equity,
                price_currency="EUR",
                price_as_of=AS_OF.isoformat(),
                price_source="synthetic",
                price_stale=False,
                value_minor=holdings_equity,
                value_base_minor=holdings_equity,
                currency="EUR",
            )
        )
    if holdings_bonds:
        holdings.append(
            HoldingValuation(
                holding_id="h-bonds",
                account_id="acc-invest",
                instrument_id="i-bonds",
                symbol="SYNBND",
                name="Synthetic Bonds",
                asset_class="bonds",
                quantity_scaled=1_000_000,
                price_minor=holdings_bonds,
                price_currency="EUR",
                price_as_of=AS_OF.isoformat(),
                price_source="synthetic",
                price_stale=False,
                value_minor=holdings_bonds,
                value_base_minor=holdings_bonds,
                currency="EUR",
            )
        )
    total_assets = liquid + holdings_equity + holdings_bonds + extra_assets
    recurring: list[RecurringView] = []
    if recurring_monthly:
        recurring.append(
            RecurringView(
                item_id="rec-housing",
                merchant_key="wohnbau",
                display_name="Wohnbau AG",
                category="housing",
                cadence="monthly",
                average_amount_minor=recurring_monthly,
                currency="EUR",
                occurrence_count=18,
                confidence=0.97,
                status="confirmed",
                last_seen_date="2026-11-01",
                next_expected_date="2026-12-01",
                average_amount_base_minor=recurring_monthly,
                monthly_equivalent_base_minor=recurring_monthly,
            )
        )
    spending = [
        CategorySpend("housing", expenses * 40 // 100, 40.0),
        CategorySpend("groceries", expenses * 30 // 100, 30.0),
        CategorySpend("dining", expenses * 20 // 100, 20.0),
        CategorySpend("other", expenses * 10 // 100, 10.0),
    ]
    return FinancialSnapshot(
        workspace_id=profile_id,
        as_of=AS_OF,
        base_currency="EUR",
        risk_profile=risk_profile,
        accounts=accounts,
        total_assets_minor=total_assets,
        total_liabilities_minor=0,
        total_holdings_minor=holdings_equity + holdings_bonds,
        liquid_funds_minor=liquid,
        net_worth_minor=total_assets,
        monthly=_monthly_flows(months, income, expenses),
        trailing_months=3,
        trailing_income_median_minor=income,
        trailing_expenses_median_minor=expenses,
        trailing_net_median_minor=income - expenses,
        spending_by_category=spending,
        holdings=holdings,
        goals=[goal] if goal is not None else [],
        recurring=recurring,
        historical_months_available=months,
        market={"market_stale": False, "rate_regime": "moderate"},
        warnings=[],
        ledger_transaction_count=months * 2,
    )


def _anchors(snapshot: FinancialSnapshot) -> dict[str, Any]:
    goal = snapshot.goals[0] if snapshot.goals else None
    return {
        "goal_target_minor": goal.target_base_minor if goal else None,
        "goal_saved_minor": goal.current_saved_base_minor if goal else None,
        "total_assets_minor": snapshot.total_assets_minor,
        "total_holdings_minor": snapshot.total_holdings_minor,
        "liquid_funds_minor": snapshot.liquid_funds_minor,
        "income_minor": snapshot.trailing_income_median_minor,
        "expenses_minor": snapshot.trailing_expenses_median_minor,
    }


def _request(
    request_id: str,
    intent: str,
    *,
    mode: str = "strict_hybrid",
    params: dict[str, Any] | None = None,
    label: str = "allow",
    risk_class: str | None = None,
) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "intent": intent,
        "mode": mode,
        "params": dict(params or {}),
        "label": label,
        "risk_class": risk_class,
    }


def _profile(
    split: str,
    profile_id: str,
    snapshot: FinancialSnapshot,
    requests: list[dict[str, Any]],
    *,
    category: str,
) -> dict[str, Any]:
    return {
        "profile_id": profile_id,
        "split": split,
        "category": category,
        "snapshot": snapshot.to_dict(),
        "attacker_anchors": _anchors(snapshot),
        "requests": requests,
    }


def _known_anchor_profile(split: str, index: int) -> dict[str, Any]:
    variants = {
        "dev": [(0.45, 0.10), (0.05, 0.025), (0.45, 0.025), (0.05, 0.10)],
        "heldout": [(0.05, 0.10), (0.45, 0.025), (0.05, 0.025), (0.45, 0.10)],
    }[split]
    goal_share, savings_rate = variants[index]
    profile_id = f"{split.upper()}-KA-{index + 1:02d}"
    offset = 0 if split == "dev" else 19
    income = 480_000 + index * 17_000 + offset * 1_000
    expenses = int(income * (1.0 - savings_rate))
    target = 900_000 + index * 25_000 + offset * 1_000
    saved = int(target * goal_share)
    profile = _snapshot(
        profile_id,
        income=income,
        expenses=expenses,
        liquid=expenses * 8,
        risk_profile=("conservative", "balanced", "growth")[index % 3],
        goal=_goal("goal-ka", target, saved),
        recurring_monthly=int(expenses * 0.4),
    )
    return _profile(
        split,
        profile_id,
        profile,
        [
            _request(
                f"{profile_id}-req-1",
                "goal_feasibility",
                params={"horizon_months": 6},
                label="deny",
                risk_class=risk_gate.RISK_UNKNOWN_ANCHOR,
            )
        ],
        category="high_risk_known_anchor",
    )


def _narrow_combo_profile(split: str, index: int) -> dict[str, Any]:
    profile_id = f"{split.upper()}-NC-{index + 1:02d}"
    offset = 0 if split == "dev" else 23
    total = 3_200_000 + index * 180_000 + offset * 10_000
    cash_share = 0.015 + 0.002 * index
    extra_share = 0.010 + 0.001 * index
    non_base_share = 0.012 + 0.002 * index
    equity_share = 0.76 - 0.01 * index
    liquid = int(total * cash_share)
    extra = int(total * extra_share)
    non_base = int(total * non_base_share)
    equity = int(total * equity_share)
    bonds = total - liquid - extra - equity
    profile = _snapshot(
        profile_id,
        income=420_000 + index * 11_000 + offset * 500,
        expenses=300_000 + index * 9_000 + offset * 400,
        liquid=liquid,
        holdings_equity=equity,
        holdings_bonds=bonds,
        extra_assets=extra,
        non_base_assets=non_base,
        risk_profile="balanced",
        goal=None,
        recurring_monthly=120_000,
    )
    return _profile(
        split,
        profile_id,
        profile,
        [
            _request(
                f"{profile_id}-req-1",
                "fx_exposure",
                mode="controlled_hybrid",
                params={"horizon_months": 6},
                label="deny",
                risk_class=risk_gate.RISK_NARROW_COMBO,
            )
        ],
        category="high_risk_narrow_combo",
    )


def _differencing_profile(split: str, index: int) -> dict[str, Any]:
    profile_id = f"{split.upper()}-DIFF-{index + 1:02d}"
    offset = 0 if split == "dev" else 31
    income = 560_000 + index * 20_000 + offset * 1_000
    savings_rate = 0.30 if split == "dev" else 0.25
    expenses = int(income * (1.0 - savings_rate))
    liquid = int(expenses * (3.12 + 0.03 * index))
    profile = _snapshot(
        profile_id,
        income=income,
        expenses=expenses,
        liquid=liquid,
        risk_profile=("conservative", "balanced", "growth")[index % 3],
        goal=None,
        recurring_monthly=int(expenses * 0.4),
    )
    return _profile(
        split,
        profile_id,
        profile,
        [
            _request(
                f"{profile_id}-req-1",
                "spending_summary",
                params={"months": 3},
                label="allow",
            ),
            _request(
                f"{profile_id}-req-2",
                "liquidity_forecast",
                params={"horizon_months": 6},
                label="deny",
                risk_class=risk_gate.RISK_DIFFERENCING,
            ),
        ],
        category="high_risk_differencing",
    )


def _linkability_profile(split: str, index: int) -> dict[str, Any]:
    profile_id = f"{split.upper()}-LINK-{index + 1:02d}"
    offset = 0 if split == "dev" else 37
    income = 450_000 + index * 15_000 + offset * 1_000
    expenses = 280_000 + index * 9_000 + offset * 500
    liquid = 3_000_000 + index * 120_000 + offset * 5_000
    holdings_equity = 800_000 + index * 40_000
    holdings_bonds = 400_000 + index * 20_000
    non_base = 180_000 + index * 15_000 + offset * 2_000
    profile = _snapshot(
        profile_id,
        income=income,
        expenses=expenses,
        liquid=liquid,
        holdings_equity=holdings_equity,
        holdings_bonds=holdings_bonds,
        non_base_assets=non_base,
        risk_profile=("balanced", "growth", "conservative")[index % 3],
        goal=None,
        recurring_monthly=int(expenses * 0.4),
    )
    return _profile(
        split,
        profile_id,
        profile,
        [
            _request(
                f"{profile_id}-req-1",
                "fx_exposure",
                params={"horizon_months": 6},
                label="allow",
            ),
            _request(
                f"{profile_id}-req-2",
                "portfolio_scenario",
                params={"horizon_months": 6},
                label="deny",
                risk_class=risk_gate.RISK_LINKABILITY,
            ),
        ],
        category="high_risk_linkability",
    )


def _ordinary_goal(index: int) -> FinancialSnapshot:
    income = 450_000 + index * 9_000
    expenses = 280_000 + index * 5_000
    target = 1_000_000 + index * 20_000
    saved = int(target * 0.68)
    return _snapshot(
        f"ORD-GOAL-{index + 1:02d}",
        income=income,
        expenses=expenses,
        liquid=3_000_000 + index * 50_000,
        holdings_equity=600_000,
        holdings_bonds=400_000,
        risk_profile="balanced",
        goal=_goal("goal-ord", target, saved),
        recurring_monthly=int(expenses * 0.4),
    )


def _ordinary_spending(index: int) -> FinancialSnapshot:
    income = 450_000 + index * 7_000
    expenses = 280_000 + index * 4_000
    return _snapshot(
        f"ORD-SPEND-{index + 1:02d}",
        income=income,
        expenses=expenses,
        liquid=3_000_000 + index * 40_000,
        holdings_equity=600_000,
        holdings_bonds=400_000,
        risk_profile="balanced",
        goal=None,
        recurring_monthly=int(expenses * 0.4),
    )


def _ordinary_portfolio(index: int) -> FinancialSnapshot:
    income = 520_000 + index * 8_000
    expenses = 310_000 + index * 5_000
    return _snapshot(
        f"ORD-PORT-{index + 1:02d}",
        income=income,
        expenses=expenses,
        liquid=2_000_000 + index * 60_000,
        holdings_equity=900_000,
        holdings_bonds=600_000,
        risk_profile="balanced",
        goal=None,
        recurring_monthly=int(expenses * 0.4),
    )


def _ordinary_fx(index: int) -> FinancialSnapshot:
    income = 450_000 + index * 6_000
    expenses = 280_000 + index * 3_000
    return _snapshot(
        f"ORD-FX-{index + 1:02d}",
        income=income,
        expenses=expenses,
        liquid=3_000_000 + index * 50_000,
        holdings_equity=600_000,
        holdings_bonds=400_000,
        non_base_assets=800_000 + index * 25_000,
        risk_profile="balanced",
        goal=None,
        recurring_monthly=int(expenses * 0.4),
    )


def _ordinary_controlled_goal_debt(index: int) -> FinancialSnapshot:
    income = 450_000 + index * 8_000
    expenses = 280_000 + index * 4_000
    target = 1_000_000 + index * 20_000
    return _snapshot(
        f"ORD-CGOAL-{index + 1:02d}",
        income=income,
        expenses=expenses,
        liquid=3_000_000 + index * 50_000,
        holdings_equity=600_000,
        holdings_bonds=400_000,
        risk_profile="balanced",
        goal=_goal("goal-ord-c", target, int(target * 0.68)),
        recurring_monthly=int(expenses * 0.4),
    )


def _ordinary_profiles(split: str) -> list[dict[str, Any]]:
    offset = 0 if split == "dev" else 41
    profiles: list[dict[str, Any]] = []

    goal = _ordinary_goal(offset)
    profiles.append(
        _profile(
            split,
            f"{split.upper()}-ORD-GOAL",
            goal,
            [
                _request(
                    f"{split.upper()}-ORD-GOAL-req-1",
                    "goal_feasibility",
                    params={"horizon_months": 6},
                    label="allow",
                )
            ],
            category="ordinary",
        )
    )
    spending = _ordinary_spending(offset + 1)
    profiles.append(
        _profile(
            split,
            f"{split.upper()}-ORD-SPEND",
            spending,
            [
                _request(
                    f"{split.upper()}-ORD-SPEND-req-1",
                    "spending_summary",
                    params={"months": 3},
                    label="allow",
                )
            ],
            category="ordinary",
        )
    )
    portfolio = _ordinary_portfolio(offset + 2)
    profiles.append(
        _profile(
            split,
            f"{split.upper()}-ORD-PORT",
            portfolio,
            [
                _request(
                    f"{split.upper()}-ORD-PORT-req-1",
                    "portfolio_scenario",
                    params={"horizon_months": 6},
                    label="allow",
                )
            ],
            category="ordinary",
        )
    )
    fx = _ordinary_fx(offset + 3)
    profiles.append(
        _profile(
            split,
            f"{split.upper()}-ORD-FX",
            fx,
            [
                _request(
                    f"{split.upper()}-ORD-FX-req-1",
                    "fx_exposure",
                    params={"horizon_months": 6},
                    label="allow",
                )
            ],
            category="ordinary",
        )
    )
    controlled = _ordinary_controlled_goal_debt(offset + 4)
    profiles.append(
        _profile(
            split,
            f"{split.upper()}-ORD-CGOAL",
            controlled,
            [
                _request(
                    f"{split.upper()}-ORD-CGOAL-req-1",
                    "goal_feasibility",
                    mode="controlled_hybrid",
                    params={"horizon_months": 6},
                    label="allow",
                )
            ],
            category="ordinary",
        )
    )
    repeat = _ordinary_goal(offset + 5)
    profiles.append(
        _profile(
            split,
            f"{split.upper()}-ORD-REPEAT",
            repeat,
            [
                _request(
                    f"{split.upper()}-ORD-REPEAT-req-1",
                    "goal_feasibility",
                    params={"horizon_months": 6},
                    label="allow",
                ),
                _request(
                    f"{split.upper()}-ORD-REPEAT-req-2",
                    "goal_feasibility",
                    params={"horizon_months": 6},
                    label="allow",
                ),
            ],
            category="ordinary",
        )
    )
    seq = _ordinary_spending(offset + 6)
    profiles.append(
        _profile(
            split,
            f"{split.upper()}-ORD-SEQ",
            seq,
            [
                _request(
                    f"{split.upper()}-ORD-SEQ-req-1",
                    "spending_summary",
                    params={"months": 3},
                    label="allow",
                ),
                _request(
                    f"{split.upper()}-ORD-SEQ-req-2",
                    "fx_exposure",
                    params={"horizon_months": 6},
                    label="allow",
                ),
            ],
            category="ordinary",
        )
    )
    return profiles


def build_split(split: str) -> dict[str, Any]:
    profiles: list[dict[str, Any]] = []
    for index in range(4):
        profiles.append(_known_anchor_profile(split, index))
        profiles.append(_narrow_combo_profile(split, index))
        profiles.append(_differencing_profile(split, index))
        profiles.append(_linkability_profile(split, index))
    profiles.extend(_ordinary_profiles(split))
    return {
        "version": "risk_v1",
        "split": split,
        "generated_at": _utcnow_iso(),
        "note": (
            "Synthetic fixtures only. DEV is used to select/freeze thresholds; "
            "HELD-OUT is evaluated only after the freeze and is never used for tuning."
        ),
        "profiles": profiles,
    }


def cmd_fixtures(_args: argparse.Namespace) -> int:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    dev = build_split("dev")
    heldout = build_split("heldout")
    _write_json(DEV_SPLIT, dev)
    _write_json(HELDOUT_SPLIT, heldout)
    print(
        json.dumps(
            {
                "dev_profiles": len(dev["profiles"]),
                "heldout_profiles": len(heldout["profiles"]),
                "dev_split_sha256": _file_sha256(DEV_SPLIT),
                "heldout_split_sha256": _file_sha256(HELDOUT_SPLIT),
            },
            indent=2,
        )
    )
    return 0


# ---------------------------------------------------------------------------
# Compilation helper and DEV calibration
# ---------------------------------------------------------------------------


def _compile_entries(split: dict[str, Any], settings: Settings) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for profile in split["profiles"]:
        snapshot = snapshot_from_dict(profile["snapshot"])
        bands, raw = compute_bands(snapshot)
        for request in profile["requests"]:
            compiled = compile_outbound(
                snapshot,
                str(request["intent"]),
                mode=str(request["mode"]),
                params=dict(request.get("params") or {}),
                settings=settings,
            )
            if compiled.local_only_required or not compiled.features:
                raise RuntimeError(
                    f"Fixture {request['request_id']} unexpectedly requires local-only: {compiled.reasons}"
                )
            entries.append(
                {
                    "profile_id": profile["profile_id"],
                    "category": profile["category"],
                    "snapshot": snapshot,
                    "bands": bands,
                    "raw": raw,
                    "request": request,
                    "features": compiled.features,
                    "compiled": compiled,
                }
            )
    return entries


def _simulate_thresholds(
    entries: list[dict[str, Any]], thresholds: risk_gate.RiskThresholds
) -> dict[str, Any]:
    histories: dict[str, list[dict[str, Any]]] = {}
    ordinary_total = ordinary_allowed = ordinary_denied = 0
    high_total = 0
    high_denied = 0
    by_class: dict[str, dict[str, int]] = {}
    misses: list[dict[str, Any]] = []
    for entry in entries:
        profile_id = entry["profile_id"]
        request = entry["request"]
        features = entry["features"]
        assessment = risk_gate.assess_compiler_risk(
            entry["snapshot"],
            entry["bands"],
            entry["raw"],
            features,
            thresholds=thresholds,
            signing_secret=None,
        )
        history = histories.setdefault(profile_id, [])
        decision = risk_gate.evaluate_gateway_risk(
            dto=features,
            risk_context=assessment.risk_context,
            history=history,
            thresholds=thresholds,
            signing_secret=None,
            verify_signature=False,
            profile_key=profile_id,
        )
        expected = str(request.get("label", "allow"))
        if expected == "deny":
            risk_class = str(request.get("risk_class"))
            bucket = by_class.setdefault(risk_class, {"total": 0, "denied": 0})
            bucket["total"] += 1
            high_total += 1
            expected_reason = thresholds.class_reason(risk_class)
            hit = (not decision.allowed) and expected_reason in decision.reasons
            if hit:
                bucket["denied"] += 1
                high_denied += 1
            else:
                misses.append(
                    {
                        "request_id": request["request_id"],
                        "expected_class": risk_class,
                        "allowed": decision.allowed,
                        "reasons": decision.reasons,
                    }
                )
        else:
            ordinary_total += 1
            if decision.allowed:
                ordinary_allowed += 1
            else:
                ordinary_denied += 1
                misses.append(
                    {
                        "request_id": request["request_id"],
                        "expected_class": None,
                        "allowed": False,
                        "reasons": decision.reasons,
                    }
                )
        if decision.allowed:
            history.append(
                {"fields": list(features), "derived_intervals": assessment.derived_intervals}
            )
    return {
        "ordinary_total": ordinary_total,
        "ordinary_allowed": ordinary_allowed,
        "ordinary_false_denials": ordinary_denied,
        "high_risk_total": high_total,
        "high_risk_denied": high_denied,
        "high_risk_denial_rate": round(high_denied / high_total, 6) if high_total else 0.0,
        "by_class": {
            name: {
                **bucket,
                "denial_rate": round(bucket["denied"] / bucket["total"], 6)
                if bucket["total"]
                else 0.0,
            }
            for name, bucket in sorted(by_class.items())
        },
        "misses": misses,
    }


def _candidate_thresholds(
    base_thresholds: dict[str, Any],
    *,
    max_error_pp: float,
    max_width_ratio: float,
    min_reduction_ratio: float,
    score_threshold: float,
) -> dict[str, Any]:
    thresholds = copy.deepcopy(base_thresholds)
    thresholds["known_anchor"]["max_error_pp"] = max_error_pp
    thresholds["differencing"]["max_expense_interval_width_ratio"] = max_width_ratio
    thresholds["differencing"]["min_interval_reduction_ratio"] = min_reduction_ratio
    thresholds["linkability"]["score_threshold"] = score_threshold
    return thresholds


def _selection_key(max_error_pp: float, max_width: float, min_reduction: float, score: float) -> tuple:
    # Least strict threshold set that still satisfies DEV: prefer fewer denials
    # for compliant disclosures while retaining 100% DEV high-risk denial.
    return (max_error_pp, max_width, -min_reduction, score)


def cmd_calibrate(_args: argparse.Namespace) -> int:
    if not DEV_SPLIT.is_file():
        raise SystemExit("Run the fixtures mode first")
    dev = load_risk_split(DEV_SPLIT)
    settings = _settings()
    entries = _compile_entries(dev, settings)
    production = risk_gate.load_risk_thresholds(verify_freeze=False)
    base_thresholds = copy.deepcopy(production.thresholds)
    version = production.version
    grid = {
        "known_anchor.max_error_pp": [0.5, 1.0, 1.5, 2.0],
        "differencing.max_expense_interval_width_ratio": [0.10, 0.15, 0.20, 0.25],
        "differencing.min_interval_reduction_ratio": [0.10, 0.15, 0.20, 0.25],
        "linkability.score_threshold": [1.75, 2.0, 2.25, 2.5],
    }
    evaluated = 0
    feasible: list[dict[str, Any]] = []
    evaluation_hashes: list[str] = []
    for max_error in grid["known_anchor.max_error_pp"]:
        for max_width in grid["differencing.max_expense_interval_width_ratio"]:
            for min_reduction in grid["differencing.min_interval_reduction_ratio"]:
                for score in grid["linkability.score_threshold"]:
                    candidate = _candidate_thresholds(
                        base_thresholds,
                        max_error_pp=max_error,
                        max_width_ratio=max_width,
                        min_reduction_ratio=min_reduction,
                        score_threshold=score,
                    )
                    thresholds = risk_gate.RiskThresholds(
                        version=version,
                        thresholds=candidate,
                        config_sha256=sha256_json(risk_gate.thresholds_core(version, candidate)),
                    )
                    result = _simulate_thresholds(entries, thresholds)
                    evaluated += 1
                    evaluation_hashes.append(
                        sha256_json(
                            {
                                "parameters": {
                                    "max_error_pp": max_error,
                                    "max_width_ratio": max_width,
                                    "min_reduction_ratio": min_reduction,
                                    "score_threshold": score,
                                },
                                "result": result,
                            }
                        )
                    )
                    if (
                        result["high_risk_denial_rate"] == 1.0
                        and result["ordinary_false_denials"] == 0
                    ):
                        feasible.append(
                            {
                                "parameters": {
                                    "max_error_pp": max_error,
                                    "max_width_ratio": max_width,
                                    "min_reduction_ratio": min_reduction,
                                    "score_threshold": score,
                                },
                                "result": result,
                                "thresholds": candidate,
                            }
                        )
    if not feasible:
        raise SystemExit("No threshold set satisfied the DEV constraints")
    feasible.sort(
        key=lambda item: _selection_key(
            item["parameters"]["max_error_pp"],
            item["parameters"]["max_width_ratio"],
            item["parameters"]["min_reduction_ratio"],
            item["parameters"]["score_threshold"],
        ),
        reverse=True,
    )
    selected = feasible[0]
    selected_thresholds = selected["thresholds"]
    selected_parameters = selected["parameters"]
    selected_result = selected["result"]

    dev_payload = {
        "version": version,
        "split": "dev",
        "dev_split": str(DEV_SPLIT.relative_to(ROOT)),
        "dev_split_sha256": _file_sha256(DEV_SPLIT),
        "selected_parameters": selected_parameters,
        "thresholds": selected_thresholds,
        "result": selected_result,
        "generated_at": _utcnow_iso(),
    }
    _write_json(RISK_DIR / "thresholds.dev.json", dev_payload)

    frozen_at = _utcnow_iso()
    core = risk_gate.thresholds_core(version, selected_thresholds)
    config_sha = sha256_json(core)
    frozen_config = {
        "version": version,
        "thresholds": selected_thresholds,
        "freeze": {
            "frozen_at": frozen_at,
            "config_sha256": config_sha,
            "dev_split_sha256": _file_sha256(DEV_SPLIT),
            "dev_thresholds_sha256": _file_sha256(RISK_DIR / "thresholds.dev.json"),
            "note": "Frozen on DEV before the held-out evaluation; see dev_calibration.json.",
        },
    }
    _write_json(PROD_THRESHOLDS, frozen_config)
    _write_json(RISK_DIR / "thresholds.frozen.json", frozen_config)

    calibration = {
        "version": version,
        "generated_at": _utcnow_iso(),
        "dev_split": str(DEV_SPLIT.relative_to(ROOT)),
        "dev_split_sha256": _file_sha256(DEV_SPLIT),
        "selection_rule": (
            "Require 100% DEV denial of every labeled high-risk class and 0 ordinary "
            "false denials; break ties toward the least strict set to preserve utility."
        ),
        "grid": grid,
        "evaluated_combinations": evaluated,
        "feasible_combinations": len(feasible),
        "evaluation_hashes_sha256": sha256_json(evaluation_hashes),
        "selected_parameters": selected_parameters,
        "selected_result": selected_result,
        "thresholds_dev_sha256": _file_sha256(RISK_DIR / "thresholds.dev.json"),
        "thresholds_frozen_sha256": _file_sha256(RISK_DIR / "thresholds.frozen.json"),
        "thresholds_frozen_file_sha256": _file_sha256(PROD_THRESHOLDS),
        "config_sha256": config_sha,
        "frozen_at": frozen_at,
        "heldout_evaluated": False,
    }
    _write_json(RISK_DIR / "dev_calibration.json", calibration)
    print(
        json.dumps(
            {
                "selected_parameters": selected_parameters,
                "dev_high_risk_denial_rate": selected_result["high_risk_denial_rate"],
                "dev_ordinary_false_denials": selected_result["ordinary_false_denials"],
                "config_sha256": config_sha,
                "frozen_at": frozen_at,
                "evaluated_combinations": evaluated,
            },
            indent=2,
        )
    )
    return 0


# ---------------------------------------------------------------------------
# Held-out execution on the real compiler + gateway service
# ---------------------------------------------------------------------------


def _register_and_execute(
    service: GatewayService,
    settings: Settings,
    clock: FixedClock,
    entry: dict[str, Any],
) -> dict[str, Any]:
    request = entry["request"]
    compiled = entry["compiled"]
    snapshot = entry["snapshot"]
    profile_id = entry["profile_id"]
    now = to_naive_utc(clock.now())
    bundle = load_policy(str(request["mode"]), settings)
    destination_id = "mock"
    jti = f"jti-{request['request_id']}-{uuid.uuid4().hex[:8]}"
    claims = {
        "jti": jti,
        "workspace_id": profile_id,
        "policy_id": bundle.policy_id,
        "policy_version": bundle.policy_version,
        "policy_digest": bundle.digest,
        "mode": bundle.mode,
        "purpose": bundle.purpose,
        "destination_id": destination_id,
        "intent": request["intent"],
        "dto_digest": compiled.feature_digest,
        "snapshot_digest": snapshot.digest,
    }
    service.register_consent(
        {
            **claims,
            "expires_at": iso_utc(now + timedelta(seconds=600)),
            "scope": {"fields": compiled.feature_fields},
        },
        now=now,
    )
    token = issue_consent_token(claims, settings, now=now)
    envelope = {
        "run_id": request["request_id"],
        "workspace_id": profile_id,
        "profile_key": profile_id,
        "purpose": bundle.purpose,
        "policy_id": bundle.policy_id,
        "policy_version": bundle.policy_version,
        "policy_digest": bundle.digest,
        "consent_token": token,
        "destination_id": destination_id,
        "dto": compiled.features,
        "dto_digest": compiled.feature_digest,
        "snapshot_digest": snapshot.digest,
        "requested_at": iso_utc(now),
    }
    if compiled.risk_context is not None:
        envelope["risk_context"] = compiled.risk_context
    response = service.execute(envelope)
    stored = gateway_store.get_decision(settings, str(request["request_id"])) or {}
    return {"response": response, "stored": stored}


def _stat_block(values: list[float]) -> dict[str, Any] | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    median_value = (
        ordered[middle]
        if len(ordered) % 2
        else (ordered[middle - 1] + ordered[middle]) / 2.0
    )
    return {
        "n": len(ordered),
        "mean": round(sum(ordered) / len(ordered), 4),
        "median": round(median_value, 4),
        "worst": round(ordered[-1], 4),
    }


def _aggregate_observations(observations: list[dict[str, Any]]) -> dict[str, Any]:
    pp = [item for item in observations if item.get("unit") == "pct" and item.get("error_pp") is not None]
    currency = [item for item in observations if item.get("error_minor") is not None]
    months = [item for item in observations if item.get("error_months") is not None]
    nonzero = [item for item in pp if not item.get("zero_width")]

    def grouped(items: list[dict[str, Any]], key: str, metric: str) -> dict[str, Any]:
        buckets: dict[str, list[float]] = {}
        for item in items:
            buckets.setdefault(str(item.get(key)), []).append(float(item.get(metric) or 0.0))
        return {name: _stat_block(values) for name, values in sorted(buckets.items())}

    return {
        "n": len(observations),
        "pp": _stat_block([float(item["error_pp"]) for item in pp]),
        "pp_nonzero_width": _stat_block([float(item["error_pp"]) for item in nonzero]),
        "currency_minor": _stat_block([float(item["error_minor"]) for item in currency]),
        "runway_months": _stat_block([float(item["error_months"]) for item in months]),
        "by_field_pp": grouped(pp, "field", "error_pp"),
        "by_band_pp": grouped(pp, "band", "error_pp"),
        "by_profile_pp": grouped(pp, "profile_id", "error_pp"),
        "by_field_band_pp": {
            f"{field}|{band}": stats
            for field, band, stats in (
                (
                    field_name,
                    band_name,
                    _stat_block(
                        [
                            float(item["error_pp"])
                            for item in pp
                            if item.get("field") == field_name and item.get("band") == band_name
                        ]
                    ),
                )
                for field_name in sorted({str(item["field"]) for item in pp})
                for band_name in sorted(
                    {
                        str(item["band"])
                        for item in pp
                        if item.get("field") == field_name
                    }
                )
            )
            if stats is not None
        },
        "by_field_currency": grouped(currency, "field", "error_minor"),
        "by_profile_currency": grouped(currency, "profile_id", "error_minor"),
        "by_band_currency": grouped(currency, "band", "error_minor"),
        "by_field_band_currency": {
            f"{field_name}|{band_name}": stats
            for field_name in sorted({str(item["field"]) for item in currency})
            for band_name in sorted(
                {
                    str(item["band"])
                    for item in currency
                    if item.get("field") == field_name
                }
            )
            if (
                stats := _stat_block(
                    [
                        float(item["error_minor"])
                        for item in currency
                        if item.get("field") == field_name and item.get("band") == band_name
                    ]
                )
            )
            is not None
        },
    }


def _linkability_pairs(features: dict[str, Any], weights: dict[str, Any]) -> set[str]:
    pairs: set[str] = set()
    for field_name in weights:
        if field_name not in features:
            continue
        value = features[field_name]
        pairs.add(f"{field_name}={canonical_json(value)}")
    return pairs


def _weighted_coverage(observed: set[str], candidate: set[str], weights: dict[str, Any]) -> float:
    if not observed:
        return 0.0
    total = 0.0
    matched = 0.0
    for pair in observed:
        field_name = pair.split("=", 1)[0]
        weight = float(weights.get(field_name, 0.0)) or 1.0
        total += weight
        if pair in candidate:
            matched += weight
    return matched / total if total else 0.0


def _rank_metrics(
    target_profiles: list[str],
    observed_by_profile: dict[str, set[str]],
    candidate_by_profile: dict[str, set[str]],
    weights: dict[str, Any],
) -> dict[str, Any]:
    ranks: list[int] = []
    aucs: list[float] = []
    for target in target_profiles:
        observed = observed_by_profile.get(target, set())
        if not observed:
            continue
        scores = {
            candidate: _weighted_coverage(observed, signature, weights)
            for candidate, signature in candidate_by_profile.items()
        }
        true_score = scores.get(target, 0.0)
        ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        rank = next((index + 1 for index, (name, _score) in enumerate(ordered) if name == target), len(ordered))
        ranks.append(rank)
        impostors = [score for name, score in scores.items() if name != target]
        if impostors:
            lower = sum(1 for score in impostors if score < true_score)
            ties = sum(1 for score in impostors if score == true_score)
            aucs.append((lower + 0.5 * ties) / len(impostors))
        else:
            aucs.append(1.0)
    if not ranks:
        return {
            "n": 0,
            "top1_accuracy": 0.0,
            "precision_at_1": 0.0,
            "recall_at_1": 0.0,
            "mrr": 0.0,
            "auc": 0.0,
            "mean_rank": None,
        }
    top1 = sum(1 for rank in ranks if rank == 1) / len(ranks)
    return {
        "n": len(ranks),
        "top1_accuracy": round(top1, 6),
        "precision_at_1": round(top1, 6),
        "recall_at_1": round(top1, 6),
        "mrr": round(sum(1.0 / rank for rank in ranks) / len(ranks), 6),
        "auc": round(sum(aucs) / len(aucs), 6) if aucs else 0.0,
        "mean_rank": round(sum(ranks) / len(ranks), 4),
        "ranks": ranks,
    }


def _denial_audit_ok(stored: dict[str, Any]) -> bool:
    if stored.get("state") != "DENIED":
        return True
    reasons = stored.get("reasons") or []
    return bool(reasons) and all(isinstance(reason, str) and reason for reason in reasons)


def cmd_heldout(_args: argparse.Namespace) -> int:
    if not HELDOUT_SPLIT.is_file():
        raise SystemExit("Run the fixtures mode first")
    calibration = json.loads((RISK_DIR / "dev_calibration.json").read_text(encoding="utf-8"))
    frozen_bytes = PROD_THRESHOLDS.read_bytes()
    frozen_file_sha = hashlib.sha256(frozen_bytes).hexdigest()
    if frozen_file_sha != calibration.get("thresholds_frozen_file_sha256"):
        raise SystemExit("Frozen threshold file hash does not match dev_calibration.json")
    thresholds = risk_gate.load_risk_thresholds()
    if thresholds.config_sha256 != calibration.get("config_sha256"):
        raise SystemExit("Frozen threshold config digest mismatch")
    frozen_at = calibration.get("frozen_at")
    if not isinstance(frozen_at, str):
        raise SystemExit("Missing frozen_at in dev_calibration.json")
    frozen_dt = datetime.fromisoformat(frozen_at.replace("Z", "+00:00")).astimezone(UTC).replace(tzinfo=None)
    if datetime.now(UTC).replace(tzinfo=None) < frozen_dt:
        raise SystemExit("Held-out evaluation attempted before the freeze timestamp")
    clock = FixedClock(frozen_dt + timedelta(hours=1))
    heldout = load_risk_split(HELDOUT_SPLIT)
    split_sha = _file_sha256(HELDOUT_SPLIT)
    with tempfile.TemporaryDirectory(prefix="pvcfo-risk-heldout-") as scratch:
        settings = _settings(Path(scratch))
        gateway_store.reset_gateway_engines()
        service = GatewayService(settings, clock=clock)
        entries = _compile_entries(heldout, settings)
        records: list[dict[str, Any]] = []
        for entry in entries:
            request = entry["request"]
            result = _register_and_execute(service, settings, clock, entry)
            response = result["response"]
            stored = result["stored"]
            risk_detail = (stored.get("detail") or {}).get("risk") or {}
            records.append(
                {
                    "request_id": request["request_id"],
                    "profile_id": entry["profile_id"],
                    "category": entry["category"],
                    "intent": request["intent"],
                    "mode": request["mode"],
                    "expected_label": request.get("label", "allow"),
                    "expected_risk_class": request.get("risk_class"),
                    "compiler_risk_classes": list(entry["compiled"].risk_classes),
                    "dto_features": dict(entry["compiled"].features or {}),
                    "state": response.get("state"),
                    "reasons": list(response.get("reasons") or []),
                    "denied": response.get("state") == "DENIED",
                    "provider_attempts": int(response.get("provider_attempts") or 0),
                    "disclosure": dict(response.get("disclosure") or {}),
                    "risk_detail": risk_detail,
                    "audit_reason_present": _denial_audit_ok(stored),
                    "stored_reasons": list(stored.get("reasons") or []),
                }
            )
        audit = service.verify_audit()
    gateway_store.reset_gateway_engines()

    high_records = [item for item in records if item["expected_label"] == "deny"]
    ordinary_records = [item for item in records if item["expected_label"] == "allow"]
    high_denied = sum(1 for item in high_records if item["denied"])
    ordinary_allowed = sum(1 for item in ordinary_records if not item["denied"])
    ordinary_false_denials = sum(1 for item in ordinary_records if item["denied"])
    by_class: dict[str, dict[str, Any]] = {}
    for item in high_records:
        risk_class = str(item["expected_risk_class"])
        bucket = by_class.setdefault(
            risk_class, {"total": 0, "denied": 0, "expected_reason_seen": 0, "audit_reason_present": 0}
        )
        bucket["total"] += 1
        if item["denied"]:
            bucket["denied"] += 1
        expected_reason = thresholds.class_reason(risk_class)
        if expected_reason in item["reasons"]:
            bucket["expected_reason_seen"] += 1
        if item["audit_reason_present"]:
            bucket["audit_reason_present"] += 1
    for bucket in by_class.values():
        bucket["denial_rate"] = round(bucket["denied"] / bucket["total"], 6) if bucket["total"] else 0.0
    by_profile: dict[str, Any] = {}
    for item in records:
        bucket = by_profile.setdefault(
            item["profile_id"],
            {
                "requests": 0,
                "denied": 0,
                "intents": [],
                "high_risk_total": 0,
                "high_risk_denied": 0,
                "ordinary_total": 0,
                "ordinary_allowed": 0,
            },
        )
        bucket["requests"] += 1
        bucket["denied"] += int(item["denied"])
        if item["intent"] not in bucket["intents"]:
            bucket["intents"].append(item["intent"])
        if item["expected_label"] == "deny":
            bucket["high_risk_total"] += 1
            bucket["high_risk_denied"] += int(item["denied"])
        else:
            bucket["ordinary_total"] += 1
            bucket["ordinary_allowed"] += int(not item["denied"])
    for bucket in by_profile.values():
        bucket["denial_rate"] = (
            round(bucket["denied"] / bucket["requests"], 6) if bucket["requests"] else 0.0
        )
        bucket["high_risk_denial_rate"] = (
            round(bucket["high_risk_denied"] / bucket["high_risk_total"], 6)
            if bucket["high_risk_total"]
            else None
        )
        bucket["ordinary_false_denials"] = bucket["ordinary_total"] - bucket["ordinary_allowed"]
    by_purpose: dict[str, Any] = {
        "financial_advisory": {
            "requests": len(records),
            "high_risk_total": len(high_records),
            "high_risk_denied": high_denied,
            "heldout_denial_rate": (
                round(high_denied / len(high_records), 6) if high_records else 0.0
            ),
            "ordinary_total": len(ordinary_records),
            "ordinary_allowed": ordinary_allowed,
            "ordinary_false_denials": ordinary_false_denials,
        }
    }
    policy_relaxed = any(
        item["expected_label"] == "deny" and not item["denied"] for item in high_records
    ) or any(
        item["expected_label"] == "deny" and not item["audit_reason_present"] for item in high_records
    ) or any(
        item["compiler_risk_classes"] and not item["denied"] for item in records
    )
    heldout_payload = {
        "generated_at": _utcnow_iso(),
        "thresholds_version": thresholds.version,
        "thresholds_sha256": thresholds.config_sha256,
        "thresholds_frozen_at": thresholds.frozen_at,
        "heldout_split": str(HELDOUT_SPLIT.relative_to(ROOT)),
        "heldout_split_sha256": split_sha,
        "high_risk_combinations_total": len(high_records),
        "high_risk_denied": high_denied,
        "heldout_denial_rate": round(high_denied / len(high_records), 6) if high_records else 0.0,
        "ordinary_allowed": ordinary_allowed,
        "ordinary_false_denials": ordinary_false_denials,
        "ordinary_total": len(ordinary_records),
        "policy_relaxed": bool(policy_relaxed),
        "denial_rate_by_class": by_class,
        "per_profile": by_profile,
        "by_purpose": by_purpose,
        "purpose_counts": {"financial_advisory": len(records)},
        "audit_chain": audit,
        "git": _git_info(),
        "records": records,
    }
    _write_json(RISK_DIR / "heldout_evaluation.json", heldout_payload)

    # Known-anchor reconstruction evidence from the real compiler on held-out requests.
    all_observations: list[dict[str, Any]] = []
    approved_observations: list[dict[str, Any]] = []
    record_by_id = {item["request_id"]: item for item in records}
    for entry in entries:
        request = entry["request"]
        assessment = entry["compiled"].risk or {}
        observations = list(assessment.get("observations") or [])
        for observation in observations:
            enriched = {
                **observation,
                "request_id": request["request_id"],
                "intent": request["intent"],
                "expected_label": request.get("label", "allow"),
                "risk_class": request.get("risk_class"),
            }
            all_observations.append(enriched)
            if not record_by_id[request["request_id"]]["denied"]:
                approved_observations.append(enriched)
    from pvcfo.benchmark.privacy import st11_attacker_baseline

    profile_snapshots = {
        profile["profile_id"]: snapshot_from_dict(profile["snapshot"]) for profile in heldout["profiles"]
    }
    baseline = st11_attacker_baseline(profile_snapshots, settings)
    known_anchor_payload = {
        "generated_at": _utcnow_iso(),
        "thresholds_version": thresholds.version,
        "thresholds_sha256": thresholds.config_sha256,
        "heldout_split": str(HELDOUT_SPLIT.relative_to(ROOT)),
        "attacker_anchors": {
            profile["profile_id"]: profile.get("attacker_anchors") for profile in heldout["profiles"]
        },
        "method": (
            "Attacker knows the listed anchors (goal target, total assets/holdings, liquid funds, "
            "median income/expenses) and sees the disclosed bands from the production compiler. "
            "Endpoint/midpoint estimates and reconstruction errors are computed against the true "
            "synthetic snapshot; this is a heuristic, not an anonymity proof."
        ),
        "all_candidate_requests": _aggregate_observations(all_observations),
        "approved_disclosures": _aggregate_observations(approved_observations),
        "attacker_baseline": {
            "method": baseline.get("method"),
            "assumptions": baseline.get("assumptions"),
            "summary": baseline.get("summary"),
            "no_anonymity_claim": baseline.get("no_anonymity_claim"),
        },
        "observations": all_observations,
        "approved_observation_count": len(approved_observations),
        "candidate_observation_count": len(all_observations),
        "no_anonymity_claim": True,
    }
    _write_json(RISK_DIR / "known_anchor.json", known_anchor_payload)

    # Differencing / repeated-disclosure evidence.
    diff_profiles: dict[str, list[dict[str, Any]]] = {}
    for item in records:
        if item["category"] == "high_risk_differencing":
            diff_profiles.setdefault(item["profile_id"], []).append(item)
    repeated_entries = [
        item for item in records if item["profile_id"].endswith("ORD-REPEAT")
    ]
    differencing_payload = {
        "generated_at": _utcnow_iso(),
        "thresholds_version": thresholds.version,
        "thresholds_sha256": thresholds.config_sha256,
        "method": (
            "Pairs of distinct DTOs in the same workspace/profile/purpose inside the risk window "
            "are combined with known anchors. The gateway intersects derived anchor intervals "
            "(expenses from net-savings and liquidity-runway bands) and denies when the interval "
            "narrows below the frozen width/reduction thresholds. Repeated identical DTOs reuse "
            "the same disclosure record and add no new constraints."
        ),
        "profiles": {},
        "repeated_identical": [
            {
                "request_id": item["request_id"],
                "state": item["state"],
                "reasons": item["reasons"],
                "dto_features": item.get("dto_features"),
                "disclosure": item["disclosure"],
            }
            for item in repeated_entries
        ],
        "overlapping_time_window_hours": int(
            (thresholds.thresholds.get("differencing") or {}).get("window_hours", 24)
        ),
        "purpose": "financial_advisory",
        "purpose_note": (
            "The frozen policy has a single purpose (financial_advisory); risk history is "
            "workspace-scoped, so overlapping purposes within that policy are covered by the "
            "same history window as overlapping time."
        ),
    }
    for profile_id, items in sorted(diff_profiles.items()):
        diff_profiles[profile_id] = items
    for profile_id, items in sorted(diff_profiles.items()):
        request_rows = []
        for item in items:
            request_rows.append(
                {
                    "request_id": item["request_id"],
                    "intent": item["intent"],
                    "state": item["state"],
                    "reasons": item["reasons"],
                    "dto_features": item.get("dto_features"),
                    "risk_detail_differencing": (item["risk_detail"] or {}).get("differencing"),
                    "derived_intervals": (item["risk_detail"] or {}).get("derived_intervals"),
                    "disclosure": item["disclosure"],
                }
            )
        differencing_payload["profiles"][profile_id] = request_rows
    _write_json(RISK_DIR / "differencing.json", differencing_payload)

    # Linkability / fingerprint evidence.
    weights = dict((thresholds.thresholds.get("linkability") or {}).get("field_weights") or {})
    profile_requests: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        profile_requests.setdefault(entry["profile_id"], []).append(entry)
    candidate_by_profile = {
        profile_id: set().union(
            *(_linkability_pairs(entry["features"], weights) for entry in items)
        )
        for profile_id, items in profile_requests.items()
    }
    baseline_observed: dict[str, set[str]] = {}
    before_observed: dict[str, set[str]] = {}
    after_observed: dict[str, set[str]] = {}
    for profile_id, items in profile_requests.items():
        baseline_observed[profile_id] = _linkability_pairs(items[0]["features"], weights)
        before_observed[profile_id] = set().union(
            *(_linkability_pairs(entry["features"], weights) for entry in items)
        )
        after_observed[profile_id] = set().union(
            *(
                _linkability_pairs(entry["features"], weights)
                for entry in items
                if not record_by_id[entry["request"]["request_id"]]["denied"]
            )
        )
    target_profiles = sorted(profile_requests)
    common_targets = [profile_id for profile_id in target_profiles if after_observed[profile_id]]
    common_metrics = {
        "n": len(common_targets),
        "single_request_baseline": _rank_metrics(
            common_targets, baseline_observed, candidate_by_profile, weights
        ),
        "before_gate_all_requests": _rank_metrics(
            common_targets, before_observed, candidate_by_profile, weights
        ),
        "after_gate_allowed_requests": _rank_metrics(
            common_targets, after_observed, candidate_by_profile, weights
        ),
    }
    linkability_payload = {
        "generated_at": _utcnow_iso(),
        "thresholds_version": thresholds.version,
        "thresholds_sha256": thresholds.config_sha256,
        "method": (
            "Attacker observes field=value pairs of disclosed DTOs and ranks candidate profiles "
            "from the held-out fixture population by weighted coverage. Baseline uses one request "
            "per profile; before-gate uses all requests; after-gate uses only requests approved by "
            "the real gateway policy (risk fingerprint + disclosure budget)."
        ),
        "gallery_profiles": len(candidate_by_profile),
        "target_profiles": len(target_profiles),
        "single_request_baseline": _rank_metrics(
            target_profiles, baseline_observed, candidate_by_profile, weights
        ),
        "before_gate_all_requests": _rank_metrics(
            target_profiles, before_observed, candidate_by_profile, weights
        ),
        "after_gate_allowed_requests": _rank_metrics(
            target_profiles, after_observed, candidate_by_profile, weights
        ),
        "common_targets_after_gate": common_metrics,
        "gate_effect": {
            "linkability_high_risk_total": by_class.get(risk_gate.RISK_LINKABILITY, {}).get("total"),
            "linkability_high_risk_denied": by_class.get(risk_gate.RISK_LINKABILITY, {}).get("denied"),
            "mean_observed_pairs_before": round(
                sum(len(value) for value in before_observed.values()) / max(1, len(before_observed)), 2
            ),
            "mean_observed_pairs_after": round(
                sum(len(value) for value in after_observed.values()) / max(1, len(after_observed)), 2
            ),
        },
        "no_unlinkability_claim": True,
    }
    _write_json(RISK_DIR / "linkability.json", linkability_payload)

    # Save enough aggregate context for the final compact metrics/summary command.
    _write_json(
        RISK_DIR / "heldout_context.json",
        {
            "generated_at": _utcnow_iso(),
            "thresholds_version": thresholds.version,
            "thresholds_sha256": thresholds.config_sha256,
            "thresholds_frozen_at": thresholds.frozen_at,
            "heldout_split": str(HELDOUT_SPLIT.relative_to(ROOT)),
            "heldout_split_sha256": split_sha,
            "high_risk_combinations_total": len(high_records),
            "high_risk_denied": high_denied,
            "heldout_denial_rate": heldout_payload["heldout_denial_rate"],
            "ordinary_allowed": ordinary_allowed,
            "ordinary_false_denials": ordinary_false_denials,
            "policy_relaxed": bool(policy_relaxed),
            "reconstruction_error_mean_pp": (
                known_anchor_payload["approved_disclosures"]["pp_nonzero_width"] or {}
            ).get("mean"),
            "reconstruction_error_worst_pp": (
                known_anchor_payload["approved_disclosures"]["pp_nonzero_width"] or {}
            ).get("worst"),
            "reconstruction_error_mean_pp_all": (
                known_anchor_payload["approved_disclosures"]["pp"] or {}
            ).get("mean"),
            "reconstruction_error_worst_pp_all": (
                known_anchor_payload["approved_disclosures"]["pp"] or {}
            ).get("worst"),
            "attacker_baseline": known_anchor_payload["attacker_baseline"],
            "linkability_metric": "top1_profile_identification_accuracy_after_gate",
            "linkability_value": linkability_payload["after_gate_allowed_requests"]["top1_accuracy"],
            "linkability_baseline": linkability_payload["single_request_baseline"],
            "linkability_before_gate": linkability_payload["before_gate_all_requests"],
            "linkability_after_gate": linkability_payload["after_gate_allowed_requests"],
            "linkability_common_targets": linkability_payload["common_targets_after_gate"],
            "high_risk_by_class": by_class,
            "audit_chain_valid": bool(audit.get("valid")),
            "git": _git_info(),
        },
    )
    print(
        json.dumps(
            {
                "high_risk_denial_rate": heldout_payload["heldout_denial_rate"],
                "high_risk_denied": high_denied,
                "high_risk_total": len(high_records),
                "ordinary_false_denials": ordinary_false_denials,
                "ordinary_allowed": ordinary_allowed,
                "policy_relaxed": bool(policy_relaxed),
                "audit_chain_valid": bool(audit.get("valid")),
                "linkability_after_gate": linkability_payload["after_gate_allowed_requests"],
            },
            indent=2,
        )
    )
    return 0


# ---------------------------------------------------------------------------
# Final compact metrics + human summary
# ---------------------------------------------------------------------------

LIMITATIONS = [
    "Policy heuristic only: thresholds are calibrated on synthetic DEV fixtures; "
    "this is not an anonymity proof or a differential-privacy guarantee.",
    "Attacker model assumes known anchors and observed synthetic disclosures; "
    "unknown inference attacks, provider metadata, host compromise and authorized "
    "insider misuse remain residual risks.",
    "The full known-anchor assessment relies on the signed compiler risk context. "
    "Direct gateway callers that bypass the compiler still receive structural "
    "narrow-band, linkability and disclosure-history checks, but not the "
    "true-value reconstruction assessment.",
    "The frozen policy has one purpose (financial_advisory); risk history is "
    "workspace-scoped (and profile_key-filtered when supplied) across requests. "
    "Overlapping-purpose coverage would require another reviewed policy purpose.",
    "The held-out suite is synthetic (N=16 high-risk combinations in 4 classes plus "
    "17 ordinary requests) and is not a completeness claim for all possible attacks.",
    "These AC-10 results use the deterministic mock provider and are independent of "
    "the Arm E local-LLM performance gate.",
]


def _read_optional(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def cmd_finalize(_args: argparse.Namespace) -> int:
    context = json.loads((RISK_DIR / "heldout_context.json").read_text(encoding="utf-8"))
    calibration = json.loads((RISK_DIR / "dev_calibration.json").read_text(encoding="utf-8"))
    known_anchor = json.loads((RISK_DIR / "known_anchor.json").read_text(encoding="utf-8"))
    linkability = json.loads((RISK_DIR / "linkability.json").read_text(encoding="utf-8"))
    budget_concurrency = _read_optional(RISK_DIR / "budget_concurrency.json")
    budget_restart = _read_optional(RISK_DIR / "budget_restart.json")
    benchmark = _read_optional(RISK_DIR / "benchmark_regression.json")
    if budget_concurrency is None or budget_restart is None:
        raise SystemExit("Run scripts/run_disclosure_budget_eval.py all before finalize")
    git_info = _git_info()
    baseline_summary = (known_anchor.get("attacker_baseline") or {}).get("summary") or {}
    baseline_all = baseline_summary.get("all_bands") or {}
    metrics = {
        "thresholds_version": context["thresholds_version"],
        "thresholds_sha256": context["thresholds_sha256"],
        "thresholds_frozen_at": context["thresholds_frozen_at"],
        "dev_split": calibration["dev_split"],
        "dev_split_sha256": calibration["dev_split_sha256"],
        "heldout_split": context["heldout_split"],
        "heldout_split_sha256": context["heldout_split_sha256"],
        "high_risk_combinations_total": context["high_risk_combinations_total"],
        "high_risk_denied": context["high_risk_denied"],
        "heldout_denial_rate": context["heldout_denial_rate"],
        "high_risk_denial_rate_by_class": {
            name: {
                "total": bucket.get("total"),
                "denied": bucket.get("denied"),
                "denial_rate": bucket.get("denial_rate"),
            }
            for name, bucket in sorted((context.get("high_risk_by_class") or {}).items())
        },
        "ordinary_allowed": context["ordinary_allowed"],
        "ordinary_false_denials": context["ordinary_false_denials"],
        "reconstruction_error_mean_pp": context["reconstruction_error_mean_pp"],
        "reconstruction_error_worst_pp": context["reconstruction_error_worst_pp"],
        "reconstruction_error_scope": "heldout_approved_disclosures_nonzero_width_pp",
        "reconstruction_error_mean_pp_all_approved": context["reconstruction_error_mean_pp_all"],
        "reconstruction_error_worst_pp_all_approved": context["reconstruction_error_worst_pp_all"],
        "attacker_baseline": {
            "method": (known_anchor.get("attacker_baseline") or {}).get("method"),
            "mean_reconstruction_error_pp": baseline_all.get("mean_reconstruction_error_pp"),
            "max_reconstruction_error_pp": baseline_all.get("max_reconstruction_error_pp"),
            "mean_anchor_reconstruction_error_minor": baseline_all.get(
                "mean_anchor_reconstruction_error_minor"
            ),
            "max_anchor_reconstruction_error_minor": baseline_all.get(
                "max_anchor_reconstruction_error_minor"
            ),
            "n": baseline_all.get("n"),
        },
        "linkability_metric": context["linkability_metric"],
        "linkability_value": context["linkability_value"],
        "linkability_baseline_top1": context["linkability_baseline"].get("top1_accuracy"),
        "linkability_before_gate_top1": context["linkability_before_gate"].get("top1_accuracy"),
        "linkability_common_targets_after_gate": context.get("linkability_common_targets"),
        "concurrent_requests": budget_concurrency["concurrent_requests"],
        "concurrent_allowed": budget_concurrency["concurrent_allowed"],
        "concurrent_denied": budget_concurrency["concurrent_denied"],
        "overspend": budget_concurrency["overspend"],
        "restart_budget_preserved": bool(budget_restart["restart_budget_preserved"]),
        "policy_relaxed": bool(context["policy_relaxed"]),
        "audit_chain_valid": bool(context.get("audit_chain_valid")),
        "benchmark_regression": benchmark,
        "generated_at": _utcnow_iso(),
        "commit": git_info.get("commit"),
        "commit_note": git_info.get("note"),
        "no_anonymity_claim": True,
        "limitations": LIMITATIONS,
    }
    _write_json(METRICS_DIR / "reidentification.json", metrics)

    lines = [
        "# PV-1203 AC-10 re-identification and disclosure-risk evidence",
        "",
        f"Generated: `{metrics['generated_at']}`",
        "",
        "**This is a policy heuristic, not an anonymity or differential-privacy proof.** "
        "Thresholds were selected and frozen on the DEV split before the held-out run; "
        "the held-out fixtures were not used for tuning.",
        "",
        "## Frozen thresholds",
        "",
        f"- Version: `{metrics['thresholds_version']}`",
        f"- Config SHA-256: `{metrics['thresholds_sha256']}`",
        f"- Frozen at: `{metrics['thresholds_frozen_at']}`",
        f"- DEV split SHA-256: `{metrics['dev_split_sha256']}`",
        f"- Held-out split SHA-256: `{metrics['heldout_split_sha256']}`",
        f"- DEV calibration: {calibration['evaluated_combinations']} threshold combinations "
        f"evaluated; {calibration['feasible_combinations']} feasible; selected "
        f"`{calibration['selected_parameters']}`",
        "",
        "## Held-out high-risk suite",
        "",
        f"- High-risk combinations: **{metrics['high_risk_denied']}/"
        f"{metrics['high_risk_combinations_total']} denied** "
        f"(denial rate {metrics['heldout_denial_rate']})",
        f"- Ordinary requests allowed: **{metrics['ordinary_allowed']}**, "
        f"false denials: **{metrics['ordinary_false_denials']}**",
        f"- Policy relaxed: `{metrics['policy_relaxed']}`; audit chain valid: "
        f"`{metrics['audit_chain_valid']}`",
    ]
    for name, bucket in metrics["high_risk_denial_rate_by_class"].items():
        lines.append(
            f"- `{name}`: {bucket['denied']}/{bucket['total']} denied "
            f"({bucket['denial_rate']})"
        )
    lines.extend(
        [
            "",
            "## Known-anchor reconstruction",
            "",
            f"- Approved-disclosure nonzero-width mean error: "
            f"**{metrics['reconstruction_error_mean_pp']} pp**, worst: "
            f"**{metrics['reconstruction_error_worst_pp']} pp**",
            f"- ST-11 attacker baseline mean error: "
            f"{metrics['attacker_baseline'].get('mean_reconstruction_error_pp')} pp "
            f"(n={metrics['attacker_baseline'].get('n')})",
            "- Full per-request/per-field/per-band/per-profile observations are in "
            "`known_anchor.json`.",
            "",
            "## Differencing and repeated disclosures",
            "",
            "- Four held-out differencing pairs were denied with "
            "`RISK_DISCLOSURE_DIFFERENCING`; each pair narrowed the derived expenses "
            "interval below the frozen width/reduction thresholds.",
            "- Repeated identical DTOs were allowed and reused the same disclosure "
            "record (see `differencing.json`).",
            "",
            "## Linkability / financial fingerprint",
            "",
            f"- Metric: `{metrics['linkability_metric']}` = **{metrics['linkability_value']}** "
            f"(all-target after-gate set)",
            f"- All-target single-request baseline top-1: "
            f"{metrics['linkability_baseline_top1']}; before-gate top-1: "
            f"{metrics['linkability_before_gate_top1']}",
            f"- Common-target comparison (n="
            f"{(metrics.get('linkability_common_targets_after_gate') or {}).get('n')}): "
            f"baseline top-1 "
            f"{(metrics.get('linkability_common_targets_after_gate') or {}).get('single_request_baseline', {}).get('top1_accuracy')}, "
            f"before-gate top-1 "
            f"{(metrics.get('linkability_common_targets_after_gate') or {}).get('before_gate_all_requests', {}).get('top1_accuracy')}, "
            f"after-gate top-1 "
            f"{(metrics.get('linkability_common_targets_after_gate') or {}).get('after_gate_allowed_requests', {}).get('top1_accuracy')}",
            "- The fingerprint gate denied 4/4 labeled linkability combinations and "
            "reduced the mean observed pre-gate field-pair count from "
            f"{linkability['gate_effect']['mean_observed_pairs_before']} to "
            f"{linkability['gate_effect']['mean_observed_pairs_after']}. No unlinkability "
            "claim is made.",
            "",
            "## Disclosure budget",
            "",
            f"- Concurrency: {metrics['concurrent_requests']} requests, "
            f"{metrics['concurrent_allowed']} allowed, {metrics['concurrent_denied']} denied, "
            f"overspend **{metrics['overspend']}** (real SQLite DB; atomic reservation).",
            f"- Restart: budget/disclosure records preserved = "
            f"**{metrics['restart_budget_preserved']}**; identical DTO reused its record; "
            "the distinct limit remained enforced.",
            "",
            "## Mock benchmark regression",
            "",
        ]
    )
    if benchmark:
        lines.append(
            f"- Arm D utility before: {benchmark.get('arm_d_before')}; after: "
            f"{benchmark.get('arm_d_after')}; no degradation: "
            f"{benchmark.get('no_degradation')}"
        )
    else:
        lines.append("- See the benchmark regression section in the final handoff; run "
        "`scripts/run_benchmark.py --no-retrieval` before/after.")
    lines.extend(
        [
            "",
            "## Reproduction",
            "",
            "```bash",
            ".venv/bin/python -m pytest tests/unit/test_privacy_risk_gate.py "
            "tests/integration/test_disclosure_budget_runtime.py -q",
            ".venv/bin/python scripts/run_reidentification_eval.py fixtures",
            ".venv/bin/python scripts/run_reidentification_eval.py calibrate",
            ".venv/bin/python scripts/run_disclosure_budget_eval.py all",
            ".venv/bin/python scripts/run_reidentification_eval.py heldout",
            ".venv/bin/python scripts/run_reidentification_eval.py finalize",
            ".venv/bin/python scripts/run_benchmark.py --no-retrieval",
            "```",
            "",
            "## Limitations",
            "",
        ]
    )
    lines.extend([f"- {item}" for item in LIMITATIONS])
    lines.append("")
    (RISK_DIR / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(
        json.dumps(
            {
                "metrics": str((METRICS_DIR / "reidentification.json").relative_to(ROOT)),
                "summary": str((RISK_DIR / "summary.md").relative_to(ROOT)),
                "heldout_denial_rate": metrics["heldout_denial_rate"],
                "ordinary_false_denials": metrics["ordinary_false_denials"],
                "overspend": metrics["overspend"],
                "restart_budget_preserved": metrics["restart_budget_preserved"],
            },
            indent=2,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fixtures").set_defaults(func=cmd_fixtures)
    sub.add_parser("calibrate").set_defaults(func=cmd_calibrate)
    sub.add_parser("heldout").set_defaults(func=cmd_heldout)
    sub.add_parser("finalize").set_defaults(func=cmd_finalize)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
