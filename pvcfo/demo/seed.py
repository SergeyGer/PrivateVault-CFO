"""Synthetic demo seeding.

The default path imports the frozen corpus documents through the real
ingestion pipeline (statements -> reconciled ledger, receipts -> linked
evidence, masked chunks -> local RAG), then adds holdings, goals, market rates
and recurring candidates.  A ``direct`` path inserts the canonical labelled
transactions without documents; it is useful for fast benchmark setup.

Only synthetic corpus v1 is used.  No network access beyond local Qdrant is
required; market data comes from the frozen public-rate fixture.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pvcfo.config import Settings, get_settings
from pvcfo.core.timeutil import parse_date
from pvcfo.db.models import (
    Account,
    Document,
    Goal,
    Holding,
    ImportJob,
    Instrument,
    Price,
    Transaction,
    Workspace,
)
from pvcfo.db.session import bootstrap_database, session_scope
from pvcfo.engine.recurring import refresh_recurring_items
from pvcfo.ledger.service import (
    create_user_account,
    get_account_by_identifier,
    post_opening_balance,
    post_transaction,
)
from pvcfo.market.service import refresh_public_market_data
from pvcfo.masking.detectors import iban_fingerprint

logger = logging.getLogger("pvcfo.demo")

DEFAULT_PROFILE = "P10"
TERMINAL_OK = {"COMMITTED", "INDEX_PENDING", "INDEXED"}


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _corpus_dir(settings: Settings) -> Path:
    root = settings.synthetic_path
    if not (root / "manifest.json").is_file():
        raise FileNotFoundError(
            f"Synthetic corpus not found at {root}; run python -m pvcfo.synthetic.generate"
        )
    return root


def _workspace_summary(session: Session, workspace_id: str) -> dict[str, Any]:
    def _count(model: Any, extra: Any = None) -> int:
        statement = select(func.count()).select_from(model).where(model.workspace_id == workspace_id)
        if extra is not None:
            statement = statement.where(extra)
        return int(session.scalar(statement) or 0)

    return {
        "accounts": _count(Account),
        "transactions": _count(Transaction),
        "documents": _count(Document),
        "import_jobs": _count(ImportJob),
        "holdings": _count(Holding),
        "goals": _count(Goal),
    }


def _workspace_has_data(session: Session, workspace_id: str) -> bool:
    summary = _workspace_summary(session, workspace_id)
    return any(summary[key] for key in ("accounts", "transactions", "documents"))


def _create_corpus_accounts(
    session: Session, settings: Settings, workspace_id: str, profile_id: str, *, identifier_salt: str
) -> dict[str, Account]:
    accounts_path = _corpus_dir(settings) / "accounts.json"
    raw = _read_json(accounts_path)["accounts"]
    mapping: dict[str, Account] = {}
    for item in raw:
        if item["profile_id"] != profile_id:
            continue
        iban = item.get("iban")
        identifier_hash = iban_fingerprint(iban, identifier_salt) if iban else None
        existing = get_account_by_identifier(session, workspace_id, identifier_hash) if identifier_hash else None
        if existing is not None:
            mapping[item["account_key"]] = existing
            continue
        account = create_user_account(
            session,
            workspace_id,
            name=item["name"],
            kind=item["kind"],
            subtype=item["subtype"],
            currency=item["currency"],
            institution=item.get("institution") or item.get("bank"),
            asset_class=item.get("asset_class"),
            identifier_hash=identifier_hash,
            identifier_masked=item.get("iban_masked"),
        )
        mapping[item["account_key"]] = account
    return mapping


def _add_holdings_and_goals(
    session: Session, settings: Settings, workspace_id: str, profile_id: str, accounts_by_key: dict[str, Account]
) -> None:
    root = _corpus_dir(settings)
    holdings_payload = _read_json(root / "holdings.json")
    for holding in holdings_payload.get("holdings", []):
        if holding["profile_id"] != profile_id:
            continue
        account_key = holding["account_key"]
        if account_key not in accounts_by_key:
            # Investment accounts have no statements, so create them from the
            # accounts fixture on demand.
            accounts_raw = _read_json(root / "accounts.json")["accounts"]
            source = next(
                (a for a in accounts_raw if a["profile_id"] == profile_id and a["account_key"] == account_key),
                None,
            )
            if source is None:
                continue
            account = create_user_account(
                session,
                workspace_id,
                name=source["name"],
                kind=source["kind"],
                subtype=source["subtype"],
                currency=source["currency"],
                institution=source.get("institution") or source.get("bank"),
                asset_class=source.get("asset_class"),
                identifier_hash=None,
                identifier_masked=None,
            )
            accounts_by_key[account_key] = account
        account = accounts_by_key[account_key]
        instrument = session.scalar(
            select(Instrument).where(
                Instrument.workspace_id == workspace_id, Instrument.symbol == holding["symbol"]
            )
        )
        if instrument is None:
            instrument = Instrument(
                id=__import__("uuid").uuid4().hex,
                workspace_id=workspace_id,
                symbol=holding["symbol"],
                name=holding["name"],
                asset_class=holding["asset_class"],
                currency=holding["price_currency"],
            )
            session.add(instrument)
            session.flush()
        price_date = parse_date(holding["price_as_of"])
        price = session.scalar(
            select(Price).where(
                Price.instrument_id == instrument.id,
                Price.as_of_date == price_date,
                Price.source == holding.get("price_source", "synthetic_fixture"),
            )
        )
        if price is None:
            session.add(
                Price(
                    id=__import__("uuid").uuid4().hex,
                    workspace_id=workspace_id,
                    instrument_id=instrument.id,
                    as_of_date=price_date,
                    price_minor=int(holding["price_minor"]),
                    quote_currency=holding["price_currency"],
                    source=holding.get("price_source", "synthetic_fixture"),
                    is_stale=False,
                )
            )
        existing_holding = session.scalar(
            select(Holding).where(
                Holding.workspace_id == workspace_id,
                Holding.account_id == account.id,
                Holding.instrument_id == instrument.id,
                Holding.as_of_date == price_date,
            )
        )
        if existing_holding is None:
            session.add(
                Holding(
                    id=__import__("uuid").uuid4().hex,
                    workspace_id=workspace_id,
                    account_id=account.id,
                    instrument_id=instrument.id,
                    quantity_scaled=int(holding["quantity_scaled"]),
                    as_of_date=price_date,
                    source=holding.get("price_source", "synthetic_fixture"),
                )
            )
    goals_payload = _read_json(root / "goals.json")
    for goal in goals_payload.get("goals", []):
        if goal["profile_id"] != profile_id:
            continue
        if session.get(Goal, goal["goal_id"]) is not None:
            continue
        session.add(
            Goal(
                id=goal["goal_id"],
                workspace_id=workspace_id,
                name=goal["name"],
                target_amount_minor=int(goal["target_amount_minor"]),
                currency=goal["currency"],
                target_date=parse_date(goal["target_date"]),
                current_saved_minor=int(goal.get("current_saved_minor", goal.get("current_amount_minor", 0))),
                monthly_contribution_minor=int(goal.get("monthly_contribution_minor", 0)),
            )
        )
    session.flush()


def _seed_market(session: Session, settings: Settings) -> dict[str, Any]:
    try:
        return refresh_public_market_data(session, provider="fixture", as_of=settings.as_of, settings=settings)
    except Exception as exc:  # noqa: BLE001 - demo can still show ledger, with stale warning
        logger.warning("market_seed_failed type=%s", type(exc).__name__)
        return {"error": type(exc).__name__}


def _refresh_recurring(session: Session, workspace_id: str, as_of: Any) -> int:
    try:
        items = refresh_recurring_items(session, workspace_id, as_of)
        return len(items)
    except Exception as exc:  # noqa: BLE001 - snapshot can compute candidates on the fly
        logger.warning("recurring_seed_failed type=%s", type(exc).__name__)
        return 0


def _collection_for_profile(profile_id: str, base: str) -> str:
    """Deterministic collection name used when benchmarking a profile."""
    return f"{base}_{profile_id.lower()}" if base else f"pvcfo_{profile_id.lower()}"


def seed_profile_direct(
    session: Session,
    settings: Settings,
    workspace: Workspace,
    profile_id: str = DEFAULT_PROFILE,
) -> dict[str, Any]:
    """Insert the canonical labelled profile into the ledger without documents."""
    root = _corpus_dir(settings)
    accounts_by_key = _create_corpus_accounts(
        session, settings, workspace.id, profile_id, identifier_salt=settings.masking_salt
    )
    accounts_raw = _read_json(root / "accounts.json")["accounts"]
    profile_meta = next(
        (p for p in _read_json(root / "profiles.json")["profiles"] if p["profile_id"] == profile_id),
        {},
    )
    history_start = parse_date(profile_meta.get("history_start", "2023-12-01"))
    for item in accounts_raw:
        if item["profile_id"] != profile_id:
            continue
        account = accounts_by_key[item["account_key"]]
        opening = int(item["opening_balance_ledger_minor"])
        has_any = session.scalar(
            select(func.count()).select_from(Transaction).where(Transaction.account_id == account.id)
        )
        if opening != 0 and not has_any:
            post_opening_balance(
                session,
                workspace.id,
                account=account,
                amount_minor=opening,
                as_of_date=history_start,
            )
    transactions = _read_jsonl(root / "transactions.jsonl")
    rows = [tx for tx in transactions if tx["profile_id"] == profile_id]
    rows.sort(key=lambda tx: (tx["booking_date"], tx["tx_key"]))
    posted = 0
    for tx in rows:
        account = accounts_by_key.get(tx["account_key"])
        if account is None:
            continue
        post_transaction(
            session,
            workspace.id,
            account=account,
            booking_date=parse_date(tx["booking_date"]),
            value_date=parse_date(tx["value_date"]),
            amount_minor=int(tx["ledger_amount_minor"]),
            currency=tx["currency"],
            category=tx["category"],
            description=tx["description"],
            counterparty_name=tx["counterparty"],
            reference=tx["reference"],
            external_tx_id=tx["external_tx_id"],
            source_kind="synthetic_direct",
            category_source="rule",
        )
        posted += 1
    _add_holdings_and_goals(session, settings, workspace.id, profile_id, accounts_by_key)
    _seed_market(session, settings)
    session.flush()
    recurring = _refresh_recurring(session, workspace.id, settings.as_of)
    return {
        "mode": "direct",
        "profile_id": profile_id,
        "accounts": len(accounts_by_key),
        "transactions_posted": posted,
        "recurring_items": recurring,
    }


def _documents_for_import(root: Path, profile_id: str) -> list[dict[str, Any]]:
    docs = _read_jsonl(root / "documents" / "documents.jsonl")
    selected: list[dict[str, Any]] = []
    for doc in docs:
        if doc["profile_id"] != profile_id:
            continue
        if doc.get("scanned"):
            continue
        if doc["doc_kind"] == "statement" and "/statements/" in doc["filename"] or doc["doc_kind"] == "receipt":
            selected.append(doc)
    # Statements chronologically per account first, then receipts.
    statements = sorted(
        (d for d in selected if d["doc_kind"] == "statement"),
        key=lambda d: (d["account_key"], d["period"]["start"], d["doc_key"]),
    )
    receipts = sorted(
        (d for d in selected if d["doc_kind"] == "receipt"), key=lambda d: d["doc_key"]
    )
    return [*statements, *receipts]


def seed_profile_via_import(
    session: Session,
    settings: Settings,
    workspace: Workspace,
    profile_id: str = DEFAULT_PROFILE,
    *,
    progress: Any | None = None,
) -> dict[str, Any]:
    """Import the profile's corpus documents through the real ingestion path."""
    from pvcfo.ingestion.service import process_import_job, submit_import

    root = _corpus_dir(settings)
    docs = _documents_for_import(root, profile_id)
    statuses: dict[str, int] = {}
    review_jobs: list[str] = []
    failed_jobs: list[str] = []
    imported = 0
    for index, doc in enumerate(docs, start=1):
        file_path = root / doc["filename"]
        if not file_path.is_file():
            failed_jobs.append(doc["doc_key"])
            continue
        data = file_path.read_bytes()
        kind = "statement" if doc["doc_kind"] == "statement" else "receipt"
        with session_scope(settings) as job_session:
            result = submit_import(
                job_session,
                settings,
                workspace_id=workspace.id,
                filename=doc["filename"],
                data=data,
                kind=kind,
                auto_commit=True,
                source="demo",
            )
            job_id = result["job_id"]
        status = process_import_job(settings, job_id)
        statuses[status] = statuses.get(status, 0) + 1
        imported += 1
        if status == "REVIEW_REQUIRED":
            review_jobs.append(job_id)
        elif status in {"FAILED", "REJECTED"}:
            failed_jobs.append(job_id)
        if progress and (index % 10 == 0 or index == len(docs)):
            progress(f"imported {index}/{len(docs)} documents")
    # Add non-statement assets and public market data.
    with session_scope(settings) as work_session:
        accounts_by_key: dict[str, Account] = {}
        for acc in work_session.scalars(select(Account).where(Account.workspace_id == workspace.id)):
            accounts_by_key[acc.id] = acc
        # Build a key map from accounts.json via IBAN hash.
        accounts_raw = _read_json(root / "accounts.json")["accounts"]
        by_hash: dict[str, Account] = {}
        for acc in work_session.scalars(
            select(Account).where(Account.workspace_id == workspace.id, Account.kind.in_(["asset", "liability"]))
        ):
            if acc.identifier_hash:
                by_hash[acc.identifier_hash] = acc
        accounts_by_key = {}
        for item in accounts_raw:
            if item["profile_id"] != profile_id:
                continue
            h = iban_fingerprint(item["iban"], settings.masking_salt) if item.get("iban") else None
            if h and h in by_hash:
                accounts_by_key[item["account_key"]] = by_hash[h]
            elif item["subtype"] == "investment":
                existing = work_session.scalar(
                    select(Account).where(
                        Account.workspace_id == workspace.id,
                        Account.subtype == "investment",
                        Account.is_system.is_(False),
                    )
                )
                if existing is None:
                    existing = create_user_account(
                        work_session,
                        workspace.id,
                        name=item["name"],
                        kind=item["kind"],
                        subtype=item["subtype"],
                        currency=item["currency"],
                        institution=item.get("institution") or item.get("bank"),
                        asset_class=item.get("asset_class"),
                    )
                accounts_by_key[item["account_key"]] = existing
        _add_holdings_and_goals(work_session, settings, workspace.id, profile_id, accounts_by_key)
        _seed_market(work_session, settings)
        work_session.flush()
        recurring = _refresh_recurring(work_session, workspace.id, settings.as_of)
    indexed = None
    try:
        from pvcfo.rag.outbox import process_outbox

        totals = {"claimed": 0, "done": 0, "retried": 0, "failed": 0, "documents_indexed": 0}
        for _ in range(20):
            summary = process_outbox(settings, limit=1000)
            for key in ("claimed", "done", "retried", "failed"):
                totals[key] += int(summary.get(key, 0))
            totals["documents_indexed"] += len(summary.get("documents_indexed") or [])
            if not summary.get("claimed"):
                break
        indexed = totals
    except Exception as exc:  # noqa: BLE001 - indexing is retryable and must not block the demo
        logger.warning("demo_index_failed type=%s", type(exc).__name__)
        indexed = {"error": type(exc).__name__}
    return {
        "mode": "import",
        "profile_id": profile_id,
        "documents_total": len(docs),
        "documents_imported": imported,
        "statuses": statuses,
        "review_job_ids": review_jobs,
        "failed_job_ids": failed_jobs,
        "recurring_items": recurring,
        "indexing": indexed,
    }


def reset_database(settings: Settings) -> None:
    """Drop and recreate the local application schema (demo/test reset only)."""
    from pvcfo.db.base import Base
    from pvcfo.db.session import get_engine

    engine = get_engine(settings)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def seed_demo_data(
    settings: Settings | None = None,
    engine: Any | None = None,
    *,
    profile_id: str = DEFAULT_PROFILE,
    mode: str = "import",
    force: bool = False,
    reset: bool = False,
) -> dict[str, Any]:
    """Seed the default workspace from corpus v1.

    Idempotent: an already-seeded workspace is left untouched unless ``force``
    is set (force does not delete existing rows; it reports ``already_seeded``).
    """
    settings = settings or get_settings()
    _corpus_dir(settings)
    if reset:
        reset_database(settings)
    bootstrap_database(settings)
    with session_scope(settings) as session:
        workspace = session.get(Workspace, settings.workspace_id)
        if workspace is None:
            from pvcfo.db.session import ensure_default_workspace

            workspace = ensure_default_workspace(session, settings)
        if _workspace_has_data(session, workspace.id) and not force:
            return {
                "seeded": False,
                "reason": "already_seeded",
                "profile_id": profile_id,
                "summary": _workspace_summary(session, workspace.id),
            }
        if mode == "direct":
            result = seed_profile_direct(session, settings, workspace, profile_id)
            summary = _workspace_summary(session, workspace.id)
            return {"seeded": True, "mode": "direct", "profile_id": profile_id, "result": result, "summary": summary}
    # Import path manages its own sessions per job; run outside the outer session.
    with session_scope(settings) as session:
        workspace = session.get(Workspace, settings.workspace_id)
        if workspace is None:
            from pvcfo.db.session import ensure_default_workspace

            workspace = ensure_default_workspace(session, settings)
        if _workspace_has_data(session, workspace.id) and not force:
            return {"seeded": False, "reason": "already_seeded", "profile_id": profile_id}
    with session_scope(settings) as session:
        workspace = session.get(Workspace, settings.workspace_id)
        assert workspace is not None
        result = seed_profile_via_import(session, settings, workspace, profile_id)
    with session_scope(settings) as session:
        workspace = session.get(Workspace, settings.workspace_id)
        assert workspace is not None
        summary = _workspace_summary(session, workspace.id)
    return {"seeded": True, "mode": "import", "profile_id": profile_id, "result": result, "summary": summary}


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Seed the synthetic demo workspace")
    parser.add_argument("--profile", default=DEFAULT_PROFILE, help="synthetic profile id (default P10)")
    parser.add_argument("--mode", choices=["import", "direct"], default="import")
    parser.add_argument("--reset", action="store_true", help="drop and recreate the local application schema first")
    parser.add_argument("--force", action="store_true", help="run even if the workspace already has data")
    args = parser.parse_args(argv)
    settings = get_settings()
    result = seed_demo_data(
        settings,
        profile_id=args.profile,
        mode=args.mode,
        force=args.force,
        reset=args.reset,
    )
    import json

    print(json.dumps(result, indent=2, default=str))
    return 0


__all__ = ["DEFAULT_PROFILE", "reset_database", "seed_demo_data", "seed_profile_direct", "seed_profile_via_import"]


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
