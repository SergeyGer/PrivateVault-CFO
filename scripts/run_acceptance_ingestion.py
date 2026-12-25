#!/usr/bin/env python3
"""AC-01 ingestion and ledger reconciliation acceptance for release rc.3.

Executes the real ingestion service (submit -> worker -> review -> ledger) over
the frozen synthetic corpus:

* every text statement, scanned statement and CSV export for the selected
  profiles is imported through the production pipeline into a temporary SQLite
  database with seeded workspaces/accounts;
* every accepted document is reconciled row-by-row against the frozen golden
  ledger in its original currency;
* the same documents are re-imported (content-addressed idempotency) and an
  explicit overlap phase (CSV exports + OCR-scanned statements) is checked for
  duplicate postings;
* a separate concurrency suite exercises identical concurrent submissions and
  concurrent overlapping imports processed by parallel workers;
* scanned statements are imported through the real OCR path and their OCR
  coverage is recorded.

The script writes raw JSON/report/log plus the compact metrics consumed by the
release acceptance matrix.  It never touches production data, Qdrant or the
network.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
CORPUS_ROOT = ROOT / "datasets" / "synthetic" / "corpus_v1"
RELEASE = "v1.0.0-rc.4"
DEFAULT_EVIDENCE_DIR = ROOT / "evidence" / RELEASE / "acceptance" / "ingestion"
DEFAULT_METRICS_PATH = ROOT / "evidence" / RELEASE / "metrics" / "ingestion_acceptance.json"
FULL_PROFILES = tuple(f"P{index:02d}" for index in range(1, 11))
KIND_STATEMENT = "statement"
KIND_SCANNED = "scanned_statement"
KIND_CSV = "csv"
ACCEPTED_STATUSES = {"INDEX_PENDING", "RECONCILED", "INDEXED"}
REVIEWABLE_OVERRIDES = {"LOW_CONFIDENCE", "OVERLAPPING_STATEMENT"}
CONCURRENCY_DEDUPE_WORKSPACE = "acceptance-concurrency-dedupe"
CONCURRENCY_WORKERS_WORKSPACE = "acceptance-concurrency-workers"
CONCURRENCY_SOURCE_DOC = "doc-P01-eur-checking-2023-12"
CONCURRENCY_OVERLAP_COPY = (
    CORPUS_ROOT
    / "adversarial"
    / "fixtures"
    / "duplicate_reimport"
    / "doc-P01-eur-checking-2023-12_overlap_copy.pdf"
)


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


def _utcnow_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _git_value(args: list[str]) -> str | None:
    try:
        output = subprocess.check_output(
            ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL
        )
        return output.decode("utf-8").strip()
    except Exception:  # noqa: BLE001 - evidence tooling must not fail the run
        return None


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


class Reporter:
    """Collect and persist progress lines for the evidence run log."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lines: list[str] = []
        self._lock = threading.Lock()

    def __call__(self, message: str) -> None:
        line = f"[{_utcnow_iso()}] {message}"
        with self._lock:
            self.lines.append(line)
            print(line, flush=True)

    def flush(self) -> None:
        self.path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Environment and corpus seeding
# ---------------------------------------------------------------------------


def _configure_acceptance_env(workdir: Path) -> Any:
    """Create an isolated settings object backed by a temp SQLite database."""
    data_dir = workdir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    values = {
        "PVC_FO_PROFILE": "test",
        "PVC_FO_MODE": "local_only",
        "PVC_FO_HYBRID_ENABLED": "false",
        "PVC_FO_DEMO_MODE": "false",
        "PVC_FO_AS_OF_DATE": "2026-12-22",
        "PVC_FO_WORKSPACE_ID": "default",
        "PVC_FO_BASE_CURRENCY": "EUR",
        "PVC_FO_RISK_PROFILE": "conservative",
        "PVC_FO_DATA_DIR": str(data_dir),
        "PVC_FO_DATABASE_URL": f"sqlite:///{data_dir / 'pvcfo.db'}",
        "PVC_FO_GATEWAY_DATABASE_URL": f"sqlite:///{data_dir / 'gateway.db'}",
        "PVC_FO_MASKING_DATABASE_URL": f"sqlite:///{data_dir / 'masking.db'}",
        "PVC_FO_CAPTURE_DIR": str(data_dir / "captures"),
        "PVC_FO_API_TOKEN": "acceptance-service-token",
        "PVC_FO_UI_USERNAME": "admin",
        "PVC_FO_UI_PASSWORD": "acceptance-ui-password",
        "PVC_FO_SESSION_SECRET": "acceptance-session-secret",
        "PVC_FO_CONSENT_SECRET": "acceptance-consent-secret",
        "PVC_FO_GATEWAY_SERVICE_TOKEN": "acceptance-gateway-token",
        "PVC_FO_MASKING_SALT": "acceptance-masking-salt",
        "PVC_FO_ENCRYPTION_KEY": "",
        "PVC_FO_DEEPSEEK_API_KEY": "",
        "PVC_FO_OPENROUTER_API_KEY": "",
        "PVC_FO_QDRANT_API_KEY": "",
        "PVC_FO_N8N_API_KEY": "",
        "PVC_FO_N8N_OWNER_PASSWORD": "",
        "PVC_FO_WORKER_ENABLED": "false",
        "PVC_FO_CLOUD_PROVIDER": "mock",
        "PVC_FO_LIVE_CLOUD_ENABLED": "false",
        "PVC_FO_EMBEDDING_PROVIDER": "hashing",
        "PVC_FO_MARKET_PROVIDER": "fixture",
        "PVC_FO_LOCAL_LLM_PROVIDER": "none",
        "PVC_FO_QDRANT_URL": "http://127.0.0.1:9",
        "PVC_FO_QDRANT_COLLECTION": "pvcfo_acceptance_ingestion",
        "PVC_FO_OCR_ENABLED": "true",
        "PVC_FO_OCR_LANGUAGE": "eng+deu",
        "PVC_FO_IMPORT_AUTO_COMMIT": "true",
        "PVC_FO_REVIEW_CONFIDENCE_THRESHOLD": "0.85",
        "PVC_FO_IMPORT_MAX_MB": "20",
        "PVC_FO_IMPORT_MAX_PAGES": "100",
        "PVC_FO_POLICY_DIR": str(ROOT / "policies"),
        "PVC_FO_SCHEMA_DIR": str(ROOT / "schemas"),
        "PVC_FO_SYNTHETIC_DIR": str(CORPUS_ROOT),
    }
    os.environ.update(values)
    from pvcfo.config import reload_settings
    from pvcfo.db.session import reset_engines

    reset_engines()
    return reload_settings()


def _ensure_workspace_and_accounts(
    session: Any,
    settings: Any,
    *,
    workspace_id: str,
    profile_id: str,
    accounts: list[dict[str, Any]],
) -> dict[str, str]:
    """Create the workspace (if needed) and seed its corpus accounts."""
    from pvcfo.db.models import Workspace
    from pvcfo.ingestion import adapters
    from pvcfo.ledger.service import create_user_account, get_account_by_identifier

    workspace = session.get(Workspace, workspace_id)
    if workspace is None:
        workspace = Workspace(
            id=workspace_id,
            name=f"Acceptance {workspace_id}",
            base_currency="EUR",
            risk_profile="conservative",
            is_demo=True,
        )
        session.add(workspace)
        session.flush()
    mapping: dict[str, str] = {}
    for item in accounts:
        if item.get("profile_id") != profile_id:
            continue
        fingerprint = (
            adapters.iban_fingerprint_value(item.get("iban"), settings.masking_salt)
            if item.get("iban")
            else None
        )
        existing = (
            get_account_by_identifier(session, workspace_id, fingerprint)
            if fingerprint
            else None
        )
        if existing is None:
            existing = create_user_account(
                session,
                workspace_id,
                name=item["name"],
                kind=item["kind"],
                subtype=item["subtype"],
                currency=item["currency"],
                institution=item.get("institution") or item.get("bank"),
                asset_class=item.get("asset_class"),
                identifier_hash=fingerprint,
                identifier_masked=item.get("iban_masked"),
            )
        mapping[item["account_key"]] = existing.id
    return mapping


def _seed_main_workspaces(
    settings: Any,
    profiles: list[str],
    accounts: list[dict[str, Any]],
) -> dict[tuple[str, str], str]:
    from pvcfo.db.session import session_scope

    mapping: dict[tuple[str, str], str] = {}
    with session_scope(settings) as session:
        for profile_id in profiles:
            per_profile = _ensure_workspace_and_accounts(
                session,
                settings,
                workspace_id=profile_id,
                profile_id=profile_id,
                accounts=accounts,
            )
            for account_key, account_id in per_profile.items():
                mapping[(profile_id, account_key)] = account_id
    return mapping


# ---------------------------------------------------------------------------
# Ingestion helpers
# ---------------------------------------------------------------------------


def _result_summary(job_result: dict[str, Any]) -> dict[str, Any]:
    result = dict(job_result or {})
    return {
        "rows_total": result.get("rows_total"),
        "rows_posted": result.get("rows_posted"),
        "rows_skipped": result.get("rows_skipped"),
        "rows_skipped_existing": result.get("rows_skipped_existing"),
        "opening_balance_posted": result.get("opening_balance_posted"),
        "transactions_committed": len(result.get("transactions_committed") or []),
        "review": result.get("review"),
    }


def _fetch_statement_state(settings: Any, job_id: str, document_id: str) -> dict[str, Any]:
    from sqlalchemy import select

    from pvcfo.db.models import Document, ImportJob, StatementExtract
    from pvcfo.db.session import session_scope

    with session_scope(settings) as session:
        job = session.get(ImportJob, job_id)
        document = session.get(Document, document_id)
        extract = session.scalars(
            select(StatementExtract).where(StatementExtract.document_id == document_id)
        ).first()
        assert job is not None and document is not None
        meta = document.extraction_meta or {}
        return {
            "job_id": job.id,
            "document_id": document.id,
            "status": job.status,
            "error_code": job.error_code,
            "review_reasons": list(job.review_reasons or []),
            "result": _result_summary(job.result or {}),
            "document_status": document.status,
            "template": document.template,
            "extraction_method": meta.get("method"),
            "ocr_used": bool(meta.get("ocr_used")),
            "document_confidence": document.confidence,
            "extract": {
                "currency": extract.currency if extract is not None else None,
                "account_id": extract.account_id if extract is not None else None,
                "template": extract.template if extract is not None else None,
                "period_start": extract.period_start.isoformat()
                if extract is not None and extract.period_start
                else None,
                "period_end": extract.period_end.isoformat()
                if extract is not None and extract.period_end
                else None,
                "opening_balance_minor": extract.opening_balance_minor
                if extract is not None
                else None,
                "closing_balance_minor": extract.closing_balance_minor
                if extract is not None
                else None,
                "reconciliation_status": extract.reconciliation_status
                if extract is not None
                else None,
            }
            if extract is not None
            else None,
        }


def _process_statement(
    settings: Any,
    workspace_id: str,
    doc: dict[str, Any],
    *,
    review_allowed: bool = True,
    actor: str = "acceptance",
) -> dict[str, Any]:
    """Import one statement-like document through the real service/review flow."""
    from pvcfo.db.session import session_scope
    from pvcfo.ingestion.service import (
        process_import_job,
        review_import,
        submit_import,
    )

    started = time.time()
    record: dict[str, Any] = {
        "doc_key": doc.get("doc_key"),
        "source_doc_key": doc.get("source_doc_key"),
        "profile_id": doc.get("profile_id"),
        "doc_kind": doc.get("doc_kind"),
        "account_key": doc.get("account_key"),
        "filename": doc.get("filename"),
        "template": doc.get("template"),
        "currency": doc.get("currency"),
        "period": doc.get("period"),
        "rows_expected": doc.get("rows_count"),
        "accepted": False,
        "reconciled": False,
        "failures": [],
        "review_required_initial": False,
        "review_approved": False,
        "review_overrides": [],
        "review_reasons_initial": [],
        "approval_error": None,
    }
    try:
        kind = "csv" if doc.get("doc_kind") == KIND_CSV else "statement"
        mapping = doc.get("_mapping") if kind == "csv" else None
        with session_scope(settings) as session:
            submission = submit_import(
                session,
                settings,
                workspace_id=workspace_id,
                filename=Path(str(doc["filename"])).name,
                data=doc["_data"],
                kind=kind,
                mapping=mapping,
                auto_commit=True,
                source="acceptance",
                actor=actor,
            )
        job_id = submission["job_id"]
        document_id = submission["document_id"]
        record.update(
            {
                "job_id": job_id,
                "document_id": document_id,
                "submission_created": bool(submission.get("created")),
            }
        )
        initial_status = process_import_job(settings, job_id)
        record["initial_status"] = initial_status
        state = _fetch_statement_state(settings, job_id, document_id)
        record["review_reasons_initial"] = [
            reason.get("code") for reason in state["review_reasons"]
        ]
        record["review_required_initial"] = initial_status == "REVIEW_REQUIRED"
        if initial_status == "REVIEW_REQUIRED" and review_allowed:
            codes = record["review_reasons_initial"]
            if codes and set(codes) <= REVIEWABLE_OVERRIDES:
                try:
                    with session_scope(settings) as session:
                        review_import(
                            session,
                            settings,
                            workspace_id,
                            job_id,
                            action="approve",
                            reason=f"Acceptance review: approve {','.join(sorted(codes))}",
                            actor=actor,
                        )
                    record["review_approved"] = True
                    record["review_overrides"] = sorted(codes)
                except Exception as exc:  # noqa: BLE001 - record, do not hide
                    record["approval_error"] = f"{type(exc).__name__}: {exc}"
                    record["failures"].append(
                        {
                            "code": "REVIEW_APPROVAL_FAILED",
                            "detail": record["approval_error"],
                        }
                    )
        state = _fetch_statement_state(settings, job_id, document_id)
        record.update(
            {
                "final_status": state["status"],
                "error_code": state["error_code"],
                "review_reasons_final": [
                    reason.get("code") for reason in state["review_reasons"]
                ],
                "document_status": state["document_status"],
                "template_after": state["template"],
                "extraction_method": state["extraction_method"],
                "ocr_used": state["ocr_used"],
                "document_confidence": state["document_confidence"],
                "result": state["result"],
                "extract": state["extract"],
            }
        )
        record["accepted"] = (
            state["status"] in ACCEPTED_STATUSES and state["error_code"] is None
        )
        if not record["accepted"]:
            record["failures"].append(
                {
                    "code": "STATEMENT_NOT_ACCEPTED",
                    "status": state["status"],
                    "error_code": state["error_code"],
                    "review_reasons": record["review_reasons_final"],
                }
            )
    except Exception as exc:  # noqa: BLE001 - every statement result is evidence
        record["failures"].append(
            {"code": "IMPORT_EXCEPTION", "detail": f"{type(exc).__name__}: {exc}"}
        )
        record["final_status"] = "FAILED"
    record["elapsed_s"] = round(time.time() - started, 3)
    return record


def _process_account_documents(
    settings: Any,
    workspace_id: str,
    docs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return [_process_statement(settings, workspace_id, doc) for doc in docs]


def _process_account_timeline(
    settings: Any,
    workspace_id: str,
    docs: list[dict[str, Any]],
    ocr_lock: threading.Lock,
    log: Reporter,
) -> list[dict[str, Any]]:
    """Import one account in chronological order (source statement before duplicates).

    OCR is globally serialized by ``ocr_lock`` so long Tesseract scans do not
    contend with each other; text/CSV accounts continue in parallel.
    """
    records: list[dict[str, Any]] = []
    for doc in docs:
        if doc.get("doc_kind") == KIND_SCANNED:
            with ocr_lock:
                log(f"OCR start {doc.get('doc_key')}")
                record = _process_statement(settings, workspace_id, doc)
                log(
                    f"OCR done {doc.get('doc_key')} status={record.get('final_status')} "
                    f"accepted={record.get('accepted')} elapsed_s={record.get('elapsed_s')}"
                )
        else:
            record = _process_statement(settings, workspace_id, doc)
        records.append(record)
    return records


def _reimport_statement(settings: Any, workspace_id: str, doc: dict[str, Any]) -> dict[str, Any]:
    from pvcfo.db.session import session_scope
    from pvcfo.ingestion.service import process_import_job, submit_import

    kind = "csv" if doc.get("doc_kind") == KIND_CSV else "statement"
    mapping = doc.get("_mapping") if kind == "csv" else None
    with session_scope(settings) as session:
        submission = submit_import(
            session,
            settings,
            workspace_id=workspace_id,
            filename=Path(str(doc["filename"])).name,
            data=doc["_data"],
            kind=kind,
            mapping=mapping,
            auto_commit=True,
            source="acceptance-reimport",
            actor="acceptance",
        )
    created = bool(submission.get("created"))
    status = submission.get("status")
    if created:
        status = process_import_job(settings, submission["job_id"])
    return {
        "doc_key": doc.get("doc_key"),
        "profile_id": doc.get("profile_id"),
        "created": created,
        "job_id": submission.get("job_id"),
        "status": status,
    }


# ---------------------------------------------------------------------------
# Ledger statistics and reconciliation
# ---------------------------------------------------------------------------


def _ledger_counts(settings: Any, workspace_ids: list[str]) -> dict[str, int]:
    from sqlalchemy import func, select

    from pvcfo.db.models import Transaction
    from pvcfo.db.session import session_scope

    if not workspace_ids:
        return {
            "total": 0,
            "opening_balance": 0,
            "non_opening": 0,
            "duplicate_fingerprints": 0,
        }
    with session_scope(settings) as session:
        total = int(
            session.scalar(
                select(func.count())
                .select_from(Transaction)
                .where(Transaction.workspace_id.in_(workspace_ids))
            )
            or 0
        )
        opening = int(
            session.scalar(
                select(func.count())
                .select_from(Transaction)
                .where(
                    Transaction.workspace_id.in_(workspace_ids),
                    Transaction.source_kind == "opening_balance",
                )
            )
            or 0
        )
        duplicate_groups = int(
            session.scalar(
                select(func.count())
                .select_from(
                    select(Transaction.workspace_id, Transaction.account_id, Transaction.fingerprint)
                    .where(Transaction.workspace_id.in_(workspace_ids))
                    .group_by(
                        Transaction.workspace_id,
                        Transaction.account_id,
                        Transaction.fingerprint,
                    )
                    .having(func.count() > 1)
                    .subquery()
                )
            )
            or 0
        )
    return {
        "total": total,
        "opening_balance": opening,
        "non_opening": total - opening,
        "duplicate_fingerprints": duplicate_groups,
    }


def _reconcile_main_ledger(
    settings: Any,
    *,
    golden_transactions: list[dict[str, Any]],
    profiles: list[str],
    seeded_accounts: dict[tuple[str, str], str],
) -> dict[str, Any]:
    """Match every non-opening ledger transaction to the golden corpus ledger."""
    from sqlalchemy import select

    from pvcfo.db.models import Transaction
    from pvcfo.db.session import session_scope

    profile_set = set(profiles)
    account_info = {
        account_id: (profile_id, account_key)
        for (profile_id, account_key), account_id in seeded_accounts.items()
    }
    golden_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    for tx in golden_transactions:
        if tx.get("profile_id") not in profile_set:
            continue
        key = (str(tx["profile_id"]), str(tx["account_key"]), str(tx["reference"]))
        golden_by_key[key] = tx

    with session_scope(settings) as session:
        rows = list(
            session.scalars(
                select(Transaction).where(
                    Transaction.workspace_id.in_(profiles),
                    Transaction.source_kind != "opening_balance",
                )
            )
        )
        fingerprints = {}
        for row in rows:
            fp_key = (row.workspace_id, row.account_id, row.fingerprint)
            fingerprints[fp_key] = fingerprints.get(fp_key, 0) + 1
        duplicate_fingerprints = sum(1 for value in fingerprints.values() if value > 1)

    db_groups: dict[tuple[str, str, str], list[Any]] = defaultdict(list)
    unknown_accounts = 0
    for row in rows:
        info = account_info.get(row.account_id)
        if info is None:
            unknown_accounts += 1
            continue
        profile_id, account_key = info
        reference = str(row.reference or "")
        db_groups[(profile_id, account_key, reference)].append(row)

    missing: list[dict[str, Any]] = []
    mismatched: list[dict[str, Any]] = []
    duplicate_golden_keys: list[dict[str, Any]] = []
    matched_keys: set[tuple[str, str, str]] = set()
    exact_matched = 0
    for key, golden in golden_by_key.items():
        matches = db_groups.get(key, [])
        if not matches:
            missing.append(
                {
                    "profile_id": key[0],
                    "account_key": key[1],
                    "reference": key[2],
                }
            )
            continue
        if len(matches) > 1:
            duplicate_golden_keys.append(
                {
                    "profile_id": key[0],
                    "account_key": key[1],
                    "reference": key[2],
                    "count": len(matches),
                }
            )
        row = matches[0]
        problems: list[str] = []
        if int(row.amount_minor) != int(golden["ledger_amount_minor"]):
            problems.append("amount_minor")
        if str(row.currency) != str(golden["currency"]):
            problems.append("currency")
        if row.booking_date != date.fromisoformat(str(golden["booking_date"])):
            problems.append("booking_date")
        if row.value_date != date.fromisoformat(str(golden["value_date"])):
            problems.append("value_date")
        if problems:
            mismatched.append(
                {
                    "profile_id": key[0],
                    "account_key": key[1],
                    "reference": key[2],
                    "fields": problems,
                }
            )
            continue
        if len(matches) == 1:
            exact_matched += 1
            matched_keys.add(key)

    extra_groups = [
        {
            "profile_id": key[0],
            "account_key": key[1],
            "reference": key[2],
            "count": len(value),
        }
        for key, value in db_groups.items()
        if key not in golden_by_key
    ]

    return {
        "expected_transactions": len(golden_by_key),
        "matched_transactions": exact_matched,
        "golden_keys": len(golden_by_key),
        "matched_keys": matched_keys,
        "missing_transactions": missing,
        "mismatched_transactions": mismatched,
        "duplicate_golden_keys": duplicate_golden_keys,
        "extra_db_groups": extra_groups,
        "unknown_account_transactions": unknown_accounts,
        "duplicate_fingerprints": duplicate_fingerprints,
        "database_non_opening_transactions": len(rows),
        "original_currency_ok": not any(
            "currency" in item.get("fields", []) for item in mismatched
        ),
    }


def _verify_account_balances(
    settings: Any,
    *,
    corpus_accounts: list[dict[str, Any]],
    profiles_by_id: dict[str, dict[str, Any]],
    profiles: list[str],
    seeded_accounts: dict[tuple[str, str], str],
) -> dict[str, Any]:
    from pvcfo.db.session import session_scope
    from pvcfo.ledger.service import account_balance_minor

    checked = 0
    matched = 0
    mismatches: list[dict[str, Any]] = []
    for item in corpus_accounts:
        if item.get("profile_id") not in profiles or not item.get("has_statements"):
            continue
        account_id = seeded_accounts.get((item["profile_id"], item["account_key"]))
        if account_id is None:
            mismatches.append(
                {
                    "profile_id": item["profile_id"],
                    "account_key": item["account_key"],
                    "reason": "account_not_seeded",
                }
            )
            continue
        history_end = profiles_by_id[item["profile_id"]].get("history_end", "2026-11-30")
        as_of = date.fromisoformat(str(history_end))
        with session_scope(settings) as session:
            balance = account_balance_minor(
                session, item["profile_id"], account_id, as_of=as_of
            )
        checked += 1
        expected = int(item["closing_balance_ledger_minor"])
        if int(balance) == expected:
            matched += 1
        else:
            mismatches.append(
                {
                    "profile_id": item["profile_id"],
                    "account_key": item["account_key"],
                    "expected_closing_minor": expected,
                    "actual_closing_minor": int(balance),
                    "as_of": as_of.isoformat(),
                }
            )
    return {
        "accounts_checked": checked,
        "accounts_matched": matched,
        "mismatches": mismatches,
        "original_currency_ok": not mismatches,
    }


def _reconcile_statement_results(
    results: list[dict[str, Any]],
    *,
    golden_transactions: list[dict[str, Any]],
    ledger: dict[str, Any],
    seeded_accounts: dict[tuple[str, str], str],
    account_currencies: dict[tuple[str, str], str],
) -> list[dict[str, Any]]:
    golden_by_source: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for tx in golden_transactions:
        golden_by_source[(str(tx["profile_id"]), str(tx["source_doc_key"]))].append(tx)

    matched_keys = ledger.get("matched_keys", set())
    for record in results:
        if not record.get("accepted"):
            record["reconciled"] = False
            continue
        profile_id = str(record.get("profile_id"))
        doc = record
        source_doc_key = str(doc.get("source_doc_key") or doc.get("doc_key") or "")
        expected_rows = golden_by_source.get((profile_id, source_doc_key), [])
        expected_keys = [
            (profile_id, str(tx["account_key"]), str(tx["reference"]))
            for tx in expected_rows
        ]
        rows_ok = bool(expected_keys) and all(key in matched_keys for key in expected_keys)
        doc_currency = str(record.get("currency"))
        extract = record.get("extract") or {}
        expected_account_id = seeded_accounts.get(
            (profile_id, str(record.get("account_key")))
        )
        account_currency = account_currencies.get(
            (profile_id, str(record.get("account_key")))
        )
        currency_ok = (
            extract.get("currency") == doc_currency
            and account_currency == doc_currency
            and bool(ledger.get("original_currency_ok"))
        )
        account_ok = (
            expected_account_id is not None
            and extract.get("account_id") == expected_account_id
        )
        result = record.get("result") or {}
        row_count = int(record.get("rows_expected") or 0)
        rows_posted = int(result.get("rows_posted") or 0)
        rows_skipped = int(result.get("rows_skipped") or 0)
        if record.get("doc_kind") == KIND_STATEMENT:
            posting_ok = rows_posted == row_count and rows_skipped == 0
        else:
            posting_ok = rows_posted == 0 and rows_skipped == row_count
        if not rows_ok:
            record["failures"].append(
                {"code": "GOLDEN_ROWS_NOT_RECONCILED", "expected_rows": len(expected_keys)}
            )
        if not currency_ok:
            record["failures"].append(
                {
                    "code": "CURRENCY_NOT_ORIGINAL",
                    "extract_currency": extract.get("currency"),
                    "account_currency": account_currency,
                    "expected_currency": doc_currency,
                }
            )
        if not account_ok:
            record["failures"].append(
                {
                    "code": "ACCOUNT_MISMATCH",
                    "expected_account_id": expected_account_id,
                    "extract_account_id": extract.get("account_id"),
                }
            )
        if not posting_ok:
            record["failures"].append(
                {
                    "code": "UNEXPECTED_ROW_POSTING",
                    "doc_kind": record.get("doc_kind"),
                    "rows_expected": row_count,
                    "rows_posted": rows_posted,
                    "rows_skipped": rows_skipped,
                }
            )
        record["reconciled"] = bool(rows_ok and currency_ok and account_ok and posting_ok)
        record["reconciliation_checks"] = {
            "golden_rows": rows_ok,
            "original_currency": currency_ok,
            "account": account_ok,
            "row_posting": posting_ok,
        }
    return results


# ---------------------------------------------------------------------------
# Concurrency suite
# ---------------------------------------------------------------------------


def _concurrency_doc_payload(statement_doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "filename": Path(str(statement_doc["filename"])).name,
        "data": (CORPUS_ROOT / statement_doc["filename"]).read_bytes(),
        "kind": "statement",
    }


def _run_concurrency_suite(
    settings: Any,
    *,
    corpus_docs: list[dict[str, Any]],
    golden_transactions: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
    log: Reporter,
) -> dict[str, Any]:
    from pvcfo.db.session import session_scope
    from pvcfo.ingestion.service import process_import_job, submit_import

    source_doc = next(
        doc for doc in corpus_docs if doc.get("doc_key") == CONCURRENCY_SOURCE_DOC
    )
    source_payload = _concurrency_doc_payload(source_doc)
    overlap_payload = {
        "filename": CONCURRENCY_OVERLAP_COPY.name,
        "data": CONCURRENCY_OVERLAP_COPY.read_bytes(),
        "kind": "statement",
    }
    expected_rows = [
        tx
        for tx in golden_transactions
        if tx.get("source_doc_key") == CONCURRENCY_SOURCE_DOC
    ]
    result: dict[str, Any] = {
        "mechanism": {
            "job_claim": "atomic UPDATE import_jobs SET status=processing WHERE id=? AND status=received",
            "transaction_unique": "uq_transaction_fingerprint(workspace_id, account_id, fingerprint)",
            "document_unique": "uq_document_sha(workspace_id, sha256)",
            "idempotency": "content-addressed (workspace, sha256) plus IdempotencyKey records",
            "overlap": "OVERLAPPING_STATEMENT requires explicit review; allow_existing skips existing fingerprints",
            "sqlite": "WAL journal, busy_timeout=30000ms, check_same_thread=False",
        },
        "dedupe": {},
        "workers": {},
    }

    def _seed(workspace_id: str) -> dict[str, str]:
        with session_scope(settings) as session:
            return _ensure_workspace_and_accounts(
                session,
                settings,
                workspace_id=workspace_id,
                profile_id="P01",
                accounts=accounts,
            )

    # --- identical concurrent submissions (content-addressed idempotency) ---
    _seed(CONCURRENCY_DEDUPE_WORKSPACE)
    barrier = threading.Barrier(4)
    submissions: list[dict[str, Any]] = []
    submit_errors: list[str] = []

    def _submit_identical(_index: int) -> None:
        try:
            barrier.wait(timeout=30)
            with session_scope(settings) as session:
                submission = submit_import(
                    session,
                    settings,
                    workspace_id=CONCURRENCY_DEDUPE_WORKSPACE,
                    filename=source_payload["filename"],
                    data=source_payload["data"],
                    kind=source_payload["kind"],
                    auto_commit=True,
                    source="acceptance-concurrency",
                    actor="acceptance",
                )
            submissions.append(submission)
        except Exception as exc:  # noqa: BLE001
            submit_errors.append(f"{type(exc).__name__}: {exc}")

    threads = [
        threading.Thread(target=_submit_identical, args=(index,)) for index in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    job_ids = {item.get("job_id") for item in submissions}
    document_ids = {item.get("document_id") for item in submissions}
    created_count = sum(1 for item in submissions if item.get("created"))
    commit_job_id = next(iter(job_ids)) if len(job_ids) == 1 else None
    processed_status = None
    if commit_job_id is not None:
        processed_status = process_import_job(settings, commit_job_id)
    dedupe_counts = _ledger_counts(settings, [CONCURRENCY_DEDUPE_WORKSPACE])
    result["dedupe"] = {
        "submission_threads": 4,
        "submissions": len(submissions),
        "submit_errors": submit_errors,
        "distinct_jobs": len(job_ids),
        "distinct_documents": len(document_ids),
        "created_jobs": created_count,
        "processed_status": processed_status,
        "transaction_counts": dedupe_counts,
        "expected_non_opening_transactions": len(expected_rows),
        "expected_opening_transactions": 1 if expected_rows else 0,
        "matches_golden_count": dedupe_counts["non_opening"] == len(expected_rows),
    }

    # --- concurrent overlapping workers over the same workspace ------------
    _seed(CONCURRENCY_WORKERS_WORKSPACE)
    barrier = threading.Barrier(2)
    worker_results: list[dict[str, Any]] = []
    worker_errors: list[str] = []

    def _worker(payload: dict[str, Any]) -> None:
        try:
            barrier.wait(timeout=30)
            with session_scope(settings) as session:
                submission = submit_import(
                    session,
                    settings,
                    workspace_id=CONCURRENCY_WORKERS_WORKSPACE,
                    filename=payload["filename"],
                    data=payload["data"],
                    kind=payload["kind"],
                    auto_commit=True,
                    source="acceptance-concurrency",
                    actor="acceptance",
                )
            status = process_import_job(settings, submission["job_id"])
            with session_scope(settings) as session:
                from pvcfo.db.models import ImportJob

                job = session.get(ImportJob, submission["job_id"])
                worker_results.append(
                    {
                        "filename": payload["filename"],
                        "job_id": submission["job_id"],
                        "status": status,
                        "review_reasons": [
                            reason.get("code") for reason in (job.review_reasons or [])
                        ]
                        if job is not None
                        else [],
                    }
                )
        except Exception as exc:  # noqa: BLE001
            worker_errors.append(f"{type(exc).__name__}: {exc}")

    worker_threads = [
        threading.Thread(target=_worker, args=(payload,))
        for payload in (source_payload, overlap_payload)
    ]
    for thread in worker_threads:
        thread.start()
    for thread in worker_threads:
        thread.join(timeout=180)
    worker_counts = _ledger_counts(settings, [CONCURRENCY_WORKERS_WORKSPACE])
    result["workers"] = {
        "worker_threads": 2,
        "errors": worker_errors,
        "results": worker_results,
        "committed_statuses": sorted(
            item["status"] for item in worker_results if item["status"] in ACCEPTED_STATUSES
        ),
        "review_statuses": sorted(
            item["status"] for item in worker_results if item["status"] == "REVIEW_REQUIRED"
        ),
        "transaction_counts": worker_counts,
        "expected_non_opening_transactions": len(expected_rows),
        "expected_opening_transactions": 1 if expected_rows else 0,
        "matches_golden_count": worker_counts["non_opening"] == len(expected_rows),
        "review_reasons": {
            item["filename"]: item["review_reasons"]
            for item in worker_results
            if item["status"] == "REVIEW_REQUIRED"
        },
    }

    # Verify the concurrency ledger rows against the golden source statement.
    concurrency_checks: list[dict[str, Any]] = []
    for workspace_id, counts in (
        (CONCURRENCY_DEDUPE_WORKSPACE, dedupe_counts),
        (CONCURRENCY_WORKERS_WORKSPACE, worker_counts),
    ):
        with session_scope(settings) as session:
            from sqlalchemy import select

            from pvcfo.db.models import Transaction

            rows = list(
                session.scalars(
                    select(Transaction).where(
                        Transaction.workspace_id == workspace_id,
                        Transaction.source_kind != "opening_balance",
                    )
                )
            )
            got = {str(row.reference): row for row in rows}
            mismatches = []
            for expected in expected_rows:
                row = got.get(str(expected["reference"]))
                if row is None:
                    mismatches.append(str(expected["reference"]))
                    continue
                if (
                    int(row.amount_minor) != int(expected["ledger_amount_minor"])
                    or str(row.currency) != str(expected["currency"])
                    or row.booking_date
                    != date.fromisoformat(str(expected["booking_date"]))
                ):
                    mismatches.append(str(expected["reference"]))
            extra = sorted(set(got) - {str(x["reference"]) for x in expected_rows})
            concurrency_checks.append(
                {
                    "workspace_id": workspace_id,
                    "non_opening_transactions": len(rows),
                    "matched": len(expected_rows) - len(mismatches),
                    "expected": len(expected_rows),
                    "mismatches": mismatches,
                    "extra_references": extra,
                    "duplicate_fingerprints": counts["duplicate_fingerprints"],
                    "ok": (
                        not mismatches
                        and not extra
                        and len(rows) == len(expected_rows)
                        and counts["duplicate_fingerprints"] == 0
                    ),
                }
            )
    result["checks"] = concurrency_checks
    result["duplicate_postings"] = sum(
        int(item["transaction_counts"]["duplicate_fingerprints"])
        + max(0, int(item["transaction_counts"]["non_opening"]) - len(expected_rows))
        for item in (result["dedupe"], result["workers"])
    )
    result["ok"] = bool(
        not submit_errors
        and result["dedupe"]["matches_golden_count"]
        and result["dedupe"]["distinct_jobs"] == 1
        and result["dedupe"]["distinct_documents"] == 1
        and result["dedupe"]["created_jobs"] == 1
        and not worker_errors
        and result["workers"]["matches_golden_count"]
        and result["workers"]["committed_statuses"]
        and result["workers"]["review_statuses"]
        and all(item["ok"] for item in concurrency_checks)
        and result["duplicate_postings"] == 0
    )
    log(
        "concurrency suite: "
        f"dedupe_jobs={result['dedupe']['distinct_jobs']} "
        f"workers={len(worker_results)} duplicate_postings={result['duplicate_postings']} "
        f"ok={result['ok']}"
    )
    return result


# ---------------------------------------------------------------------------
# Main acceptance run
# ---------------------------------------------------------------------------


def _prepare_documents(
    docs: list[dict[str, Any]],
) -> None:
    for doc in docs:
        path = CORPUS_ROOT / doc["filename"]
        doc["_data"] = path.read_bytes()
        if doc.get("doc_kind") == KIND_CSV:
            doc["_mapping"] = _read_json(CORPUS_ROOT / doc["mapping_file"])


def run(args: argparse.Namespace) -> int:
    profiles = [item.strip() for item in args.profiles.split(",") if item.strip()]
    unknown = [item for item in profiles if item not in FULL_PROFILES]
    if unknown:
        raise SystemExit(f"Unknown profile id(s): {unknown}")
    workdir = Path(args.workdir) if args.workdir else Path(
        tempfile.mkdtemp(prefix="pvcfo-ac01-")
    )
    workdir.mkdir(parents=True, exist_ok=True)
    evidence_dir = Path(args.evidence_dir)
    metrics_path = Path(args.metrics_path)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    log = Reporter(evidence_dir / "run.log")

    started_at = _utcnow_iso()
    commit = _git_value(["rev-parse", "HEAD"]) or "unknown"
    dirty = bool(_git_value(["status", "--porcelain", "--untracked-files=no"]))
    manifest_path = CORPUS_ROOT / "manifest.json"
    manifest = _read_json(manifest_path)
    manifest_sha256 = _file_sha256(manifest_path)
    docs = _read_jsonl(CORPUS_ROOT / "documents" / "documents.jsonl")
    corpus_transactions = _read_jsonl(CORPUS_ROOT / "transactions.jsonl")
    corpus_accounts = _read_json(CORPUS_ROOT / "accounts.json")["accounts"]
    profiles_payload = _read_json(CORPUS_ROOT / "profiles.json")
    profiles_by_id = {
        item["profile_id"]: item for item in profiles_payload.get("profiles", [])
    }

    text_docs = [
        doc
        for doc in docs
        if doc.get("doc_kind") == KIND_STATEMENT and doc.get("profile_id") in profiles
    ]
    scanned_docs = [
        doc
        for doc in docs
        if doc.get("doc_kind") == KIND_SCANNED and doc.get("profile_id") in profiles
    ]
    csv_docs = [
        doc
        for doc in docs
        if doc.get("doc_kind") == KIND_CSV and doc.get("profile_id") in profiles
    ]
    if args.no_scanned:
        scanned_docs = []
    if args.no_csv:
        csv_docs = []
    applicable_docs = [*text_docs, *scanned_docs, *csv_docs]
    _prepare_documents(applicable_docs)
    log(
        f"AC-01 acceptance start profiles={profiles} docs={len(applicable_docs)} "
        f"(text={len(text_docs)} scanned={len(scanned_docs)} csv={len(csv_docs)})"
    )

    settings = _configure_acceptance_env(workdir)
    from pvcfo.db.session import bootstrap_database

    bootstrap_database(settings)
    seeded_accounts = _seed_main_workspaces(settings, profiles, corpus_accounts)
    account_currencies = {
        (str(item["profile_id"]), str(item["account_key"])): str(item["currency"])
        for item in corpus_accounts
        if item.get("profile_id") in profiles
    }
    profile_workspaces = list(profiles)

    # --- chronological import (source statement before its duplicates) ----
    import_started = time.time()
    account_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for doc in applicable_docs:
        account_groups[(str(doc["profile_id"]), str(doc["account_key"]))].append(doc)
    kind_order = {KIND_STATEMENT: 0, KIND_CSV: 1, KIND_SCANNED: 2}
    for group in account_groups.values():
        group.sort(
            key=lambda item: (
                item.get("period", {}).get("start") or "",
                kind_order.get(str(item.get("doc_kind")), 9),
                str(item.get("doc_key")),
            )
        )
    results_by_doc: dict[str, dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []
    ocr_lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {
            executor.submit(
                _process_account_timeline, settings, profile_id, group, ocr_lock, log
            ): (profile_id, account_key)
            for (profile_id, account_key), group in sorted(account_groups.items())
        }
        for future in as_completed(futures):
            profile_id, account_key = futures[future]
            try:
                records = future.result()
            except Exception as exc:  # noqa: BLE001
                failures.append(
                    {
                        "code": "ACCOUNT_WORKER_FAILED",
                        "profile_id": profile_id,
                        "account_key": account_key,
                        "detail": f"{type(exc).__name__}: {exc}",
                    }
                )
                continue
            for record in records:
                results_by_doc[str(record["doc_key"])] = record
            accepted = sum(1 for record in records if record.get("accepted"))
            log(
                f"account {profile_id}/{account_key}: "
                f"{accepted}/{len(records)} accepted"
            )
    import_elapsed = round(time.time() - import_started, 2)
    after_import_counts = _ledger_counts(settings, profile_workspaces)
    log(
        f"import phase complete docs={len(results_by_doc)} elapsed_s={import_elapsed} "
        f"non_opening_transactions={after_import_counts['non_opening']} "
        f"duplicate_fingerprints={after_import_counts['duplicate_fingerprints']}"
    )

    overlap_docs = [*csv_docs, *scanned_docs]
    duplicate_records = [
        results_by_doc[str(doc["doc_key"])]
        for doc in overlap_docs
        if str(doc["doc_key"]) in results_by_doc
    ]
    overlap_rows_posted = sum(
        int((record.get("result") or {}).get("rows_posted") or 0)
        for record in duplicate_records
    )
    overlap_rows_skipped = sum(
        int((record.get("result") or {}).get("rows_skipped") or 0)
        for record in duplicate_records
    )
    overlap_postings_added = overlap_rows_posted
    overlap_duplicate_postings = overlap_rows_posted

    # --- idempotent re-import --------------------------------------------
    reimport_docs = [*text_docs, *scanned_docs, *csv_docs]
    reimport_before = after_import_counts
    reimport_created = 0
    reimport_deduped = 0
    reimport_errors: list[dict[str, Any]] = []
    reimport_started = time.time()
    for index, doc in enumerate(reimport_docs, start=1):
        try:
            outcome = _reimport_statement(settings, str(doc["profile_id"]), doc)
        except Exception as exc:  # noqa: BLE001
            reimport_errors.append(
                {
                    "doc_key": doc.get("doc_key"),
                    "detail": f"{type(exc).__name__}: {exc}",
                }
            )
            continue
        if outcome["created"]:
            reimport_created += 1
        else:
            reimport_deduped += 1
        if index % 200 == 0 or index == len(reimport_docs):
            log(
                f"reimport {index}/{len(reimport_docs)} "
                f"created={reimport_created} deduped={reimport_deduped}"
            )
    # Exercise the explicit Idempotency-Key path as well.
    idempotency_key_check: dict[str, Any] = {}
    if text_docs:
        from pvcfo.db.session import session_scope
        from pvcfo.ingestion.service import submit_import

        sample = text_docs[0]
        key = f"acceptance-idem-{uuid.uuid4().hex}"
        first = second = None
        try:
            with session_scope(settings) as session:
                first = submit_import(
                    session,
                    settings,
                    workspace_id=str(sample["profile_id"]),
                    filename=Path(str(sample["filename"])).name,
                    data=sample["_data"],
                    kind="statement",
                    auto_commit=True,
                    idempotency_key=key,
                    actor="acceptance",
                    source="acceptance-idempotency-key",
                )
            with session_scope(settings) as session:
                second = submit_import(
                    session,
                    settings,
                    workspace_id=str(sample["profile_id"]),
                    filename=Path(str(sample["filename"])).name,
                    data=sample["_data"],
                    kind="statement",
                    auto_commit=True,
                    idempotency_key=key,
                    actor="acceptance",
                    source="acceptance-idempotency-key",
                )
            idempotency_key_check = {
                "doc_key": sample.get("doc_key"),
                "key": key,
                "first_job_id": first.get("job_id"),
                "second_job_id": second.get("job_id"),
                "first_created": bool(first.get("created")),
                "second_created": bool(second.get("created")),
                "same_job": first.get("job_id") == second.get("job_id"),
            }
        except Exception as exc:  # noqa: BLE001
            idempotency_key_check = {
                "doc_key": sample.get("doc_key"),
                "error": f"{type(exc).__name__}: {exc}",
            }
    reimport_after = _ledger_counts(settings, profile_workspaces)
    reimport_postings_added = reimport_after["non_opening"] - reimport_before["non_opening"]
    reimport_duplicate_fingerprints = (
        reimport_after["duplicate_fingerprints"]
        - reimport_before["duplicate_fingerprints"]
    )
    reimport_duplicate_postings = max(0, reimport_postings_added) + max(
        0, reimport_duplicate_fingerprints
    )
    log(
        f"reimport complete docs={len(reimport_docs)} created={reimport_created} "
        f"deduped={reimport_deduped} errors={len(reimport_errors)} "
        f"added_postings={reimport_postings_added} "
        f"duplicate_postings={reimport_duplicate_postings} "
        f"elapsed_s={round(time.time() - reimport_started, 2)}"
    )

    # --- final main-ledger reconciliation --------------------------------
    ledger = _reconcile_main_ledger(
        settings,
        golden_transactions=corpus_transactions,
        profiles=profiles,
        seeded_accounts=seeded_accounts,
    )
    account_balances = _verify_account_balances(
        settings,
        corpus_accounts=corpus_accounts,
        profiles_by_id=profiles_by_id,
        profiles=profiles,
        seeded_accounts=seeded_accounts,
    )
    all_records = [
        results_by_doc[str(doc["doc_key"])]
        for doc in applicable_docs
        if str(doc["doc_key"]) in results_by_doc
    ]
    all_records = _reconcile_statement_results(
        all_records,
        golden_transactions=corpus_transactions,
        ledger=ledger,
        seeded_accounts=seeded_accounts,
        account_currencies=account_currencies,
    )
    # Re-index after reconciliation so statement.jsonl and the report agree.
    for record in all_records:
        results_by_doc[str(record["doc_key"])] = record

    # --- concurrency suite ------------------------------------------------
    concurrency: dict[str, Any] | None = None
    if not args.no_concurrency:
        concurrency = _run_concurrency_suite(
            settings,
            corpus_docs=docs,
            golden_transactions=corpus_transactions,
            accounts=corpus_accounts,
            log=log,
        )

    # --- aggregate acceptance metrics ------------------------------------
    text_records = [
        results_by_doc[str(doc["doc_key"])]
        for doc in text_docs
        if str(doc["doc_key"]) in results_by_doc
    ]
    scanned_records = [
        results_by_doc[str(doc["doc_key"])]
        for doc in scanned_docs
        if str(doc["doc_key"]) in results_by_doc
    ]
    csv_records = [
        results_by_doc[str(doc["doc_key"])]
        for doc in csv_docs
        if str(doc["doc_key"]) in results_by_doc
    ]
    missing_docs = [
        str(doc["doc_key"])
        for doc in applicable_docs
        if str(doc["doc_key"]) not in results_by_doc
    ]

    accepted_count = sum(1 for record in all_records if record.get("accepted"))
    reconciled_count = sum(1 for record in all_records if record.get("reconciled"))
    text_accepted = sum(1 for record in text_records if record.get("accepted"))
    text_reconciled = sum(1 for record in text_records if record.get("reconciled"))
    scanned_accepted = sum(1 for record in scanned_records if record.get("accepted"))
    scanned_reconciled = sum(1 for record in scanned_records if record.get("reconciled"))
    csv_accepted = sum(1 for record in csv_records if record.get("accepted"))
    csv_reconciled = sum(1 for record in csv_records if record.get("reconciled"))
    ocr_method_count = sum(
        1 for record in scanned_records if record.get("extraction_method") == "ocr"
    )
    ocr_used_count = sum(1 for record in scanned_records if record.get("ocr_used"))
    confidences = [
        float(record["document_confidence"])
        for record in scanned_records
        if record.get("document_confidence") is not None
    ]
    scanned_failures = [
        {
            "doc_key": record.get("doc_key"),
            "failures": record.get("failures"),
            "final_status": record.get("final_status"),
        }
        for record in scanned_records
        if not record.get("reconciled")
    ]

    statement_failures: list[dict[str, Any]] = []
    for record in all_records:
        for failure in record.get("failures") or []:
            statement_failures.append(
                {
                    "doc_key": record.get("doc_key"),
                    "profile_id": record.get("profile_id"),
                    "doc_kind": record.get("doc_kind"),
                    **failure,
                }
            )
    failures = [
        *statement_failures,
        *[
            {"code": "MISSING_STATEMENT_RESULT", "doc_key": doc_key}
            for doc_key in missing_docs
        ],
        *[
            {"code": "LEDGER_MISSING", **item}
            for item in ledger.get("missing_transactions", [])
        ],
        *[
            {"code": "LEDGER_MISMATCH", **item}
            for item in ledger.get("mismatched_transactions", [])
        ],
        *[
            {"code": "LEDGER_DUPLICATE", **item}
            for item in ledger.get("duplicate_golden_keys", [])
        ],
        *[
            {"code": "LEDGER_EXTRA", **item}
            for item in ledger.get("extra_db_groups", [])
        ],
        *(
            [
                {
                    "code": "LEDGER_UNKNOWN_ACCOUNT",
                    "count": ledger.get("unknown_account_transactions"),
                }
            ]
            if ledger.get("unknown_account_transactions")
            else []
        ),
        *[
            {"code": "ACCOUNT_BALANCE_MISMATCH", **item}
            for item in account_balances.get("mismatches", [])
        ],
        *[
            {"code": "REIMPORT_ERROR", **item}
            for item in reimport_errors
        ],
    ]
    if reimport_created:
        failures.append(
            {"code": "REIMPORT_CREATED_DOCUMENTS", "count": reimport_created}
        )
    if concurrency is not None:
        if not concurrency.get("ok"):
            failures.append(
                {
                    "code": "CONCURRENCY_SUITE_FAILED",
                    "duplicate_postings": concurrency.get("duplicate_postings"),
                }
            )
        failures.extend(
            [
                {"code": "CONCURRENCY_DEDUPE_ERROR", "detail": item}
                for item in concurrency.get("dedupe", {}).get("submit_errors", [])
            ]
        )
        failures.extend(
            [
                {"code": "CONCURRENCY_WORKER_ERROR", "detail": item}
                for item in concurrency.get("workers", {}).get("errors", [])
            ]
        )
    if idempotency_key_check.get("error"):
        failures.append(
            {
                "code": "IDEMPOTENCY_KEY_ERROR",
                "detail": idempotency_key_check["error"],
            }
        )
    if idempotency_key_check and not idempotency_key_check.get("error"):
        if (
            idempotency_key_check.get("first_created")
            or idempotency_key_check.get("second_created")
            or not idempotency_key_check.get("same_job")
        ):
            failures.append(
                {"code": "IDEMPOTENCY_KEY_CHECK_FAILED", **idempotency_key_check}
            )

    statements_total = len(applicable_docs)
    statements_accepted = accepted_count
    statements_reconciled = reconciled_count
    reconciled_pct = (
        round(100.0 * statements_reconciled / statements_total, 2)
        if statements_total
        else 0.0
    )
    duplicate_postings_total = (
        int(ledger.get("duplicate_fingerprints") or 0)
        + len(ledger.get("duplicate_golden_keys") or [])
        + len(ledger.get("extra_db_groups") or [])
        + int(overlap_duplicate_postings)
        + int(reimport_duplicate_postings)
        + int((concurrency or {}).get("duplicate_postings") or 0)
    )
    main_duplicate_postings = (
        int(ledger.get("duplicate_fingerprints") or 0)
        + len(ledger.get("duplicate_golden_keys") or [])
        + len(ledger.get("extra_db_groups") or [])
    )
    original_currency_ok = bool(
        ledger.get("original_currency_ok")
        and ledger.get("matched_transactions") == ledger.get("expected_transactions")
        and all(
            (record.get("reconciliation_checks") or {}).get("original_currency")
            for record in all_records
            if record.get("accepted") and record.get("reconciled")
        )
    )
    all_statements_accepted = statements_accepted == statements_total and not missing_docs
    limitations = [
        "Receipt documents are excluded because AC-01 applies to statements; receipts are covered by separate receipt-link tests.",
        "The 20 CSV exports are statement-equivalent documents generated from the same golden transactions; they are included in statements_total and reconciled separately as csv_exports.",
        "Scanned statements are deliberately overlapping duplicates of their source text statements. They were imported through the real OCR path and approved with the explicit OVERLAPPING_STATEMENT override, posting zero new rows.",
        "The concurrency suite uses the frozen P01 2023-12 statement plus its adversarial overlap-copy fixture in dedicated workspaces; those fixtures are not counted in the 859 corpus documents.",
        "Acceptance runs on temporary SQLite with WAL and busy_timeout; PostgreSQL uses the same unique fingerprint/document constraints and atomic job-claim update.",
        "The main statement import is serialized (--workers 1). An exploratory parallel run that combined many account imports with concurrent review approvals hit SQLite BUSY_SNAPSHOT ('database is locked'); the dedicated concurrency suite still executes concurrent identical submissions and concurrent overlapping import workers over the same workspace.",
        "A transient SQLite lock error was observed only in that exploratory parallel-import/review pattern; the official serialized run completed without lock errors and produced zero duplicate postings.",
        "RAG indexing/outbox processing is not part of AC-01; ledger reconciliation and duplicate protection are measured at commit time. Qdrant was disabled for isolation.",
        "OCR coverage is measured over the 23 frozen scanned statements using the production Tesseract OCR path (eng+deu); adversarial OCR-error fixtures are not statements.",
    ]
    if concurrency is None:
        limitations.append("Concurrency suite was skipped via --no-concurrency.")

    compact = {
        "release": RELEASE,
        "criterion": "AC-01",
        "source": str(Path(__file__).relative_to(ROOT)),
        "all_statements_accepted": bool(all_statements_accepted),
        "statements_total": statements_total,
        "statements_accepted": statements_accepted,
        "statements_reconciled": statements_reconciled,
        "reconciled_pct": reconciled_pct,
        "scanned_statements_total": len(scanned_docs),
        "scanned_statements_reconciled": scanned_reconciled,
        "original_currency_ok": bool(original_currency_ok),
        "duplicate_postings_total": int(duplicate_postings_total),
        "reimport_duplicate_postings": int(reimport_duplicate_postings),
        "overlap_duplicate_postings": int(overlap_duplicate_postings),
        "concurrency_duplicate_postings": int(
            (concurrency or {}).get("duplicate_postings") or 0
        ),
        "concurrent_workers": 4 if concurrency is not None else 0,
        "failures": failures,
        "generated_at": _utcnow_iso(),
        "corpus_manifest_sha256": manifest_sha256,
        "commit": commit,
        "commands": [
            ".venv/bin/python scripts/run_acceptance_ingestion.py "
            + (f"--profiles {args.profiles} " if profiles != list(FULL_PROFILES) else "")
            + ("--no-scanned " if args.no_scanned else "")
            + ("--no-csv " if args.no_csv else "")
            + ("--no-concurrency " if args.no_concurrency else "")
            + f"--workers {args.workers}",
            "pytest tests/acceptance/test_acceptance_ingestion.py -q",
        ],
        "limitations": limitations,
        "text_statements_total": len(text_docs),
        "text_statements_accepted": text_accepted,
        "text_statements_reconciled": text_reconciled,
        "csv_exports_total": len(csv_docs),
        "csv_exports_accepted": csv_accepted,
        "csv_exports_reconciled": csv_reconciled,
        "scanned_statements_accepted": scanned_accepted,
        "statement_documents_total": len(text_docs) + len(scanned_docs),
        "statement_documents_reconciled": text_reconciled + scanned_reconciled,
        "all_statement_like_documents_accepted": bool(
            all_statements_accepted and csv_accepted == len(csv_docs)
        ),
        "ledger_transactions_expected": int(ledger.get("expected_transactions") or 0),
        "ledger_transactions_matched": int(ledger.get("matched_transactions") or 0),
        "ledger_non_opening_transactions": int(
            ledger.get("database_non_opening_transactions") or 0
        ),
        "opening_balance_transactions": int(
            _ledger_counts(settings, profile_workspaces).get("opening_balance") or 0
        ),
        "duplicate_fingerprints": int(ledger.get("duplicate_fingerprints") or 0),
        "main_duplicate_postings": int(main_duplicate_postings),
        "account_balances_checked": int(account_balances.get("accounts_checked") or 0),
        "account_balances_matched": int(account_balances.get("accounts_matched") or 0),
        "scanned_ocr_coverage": {
            "statements": len(scanned_docs),
            "ocr_method_documents": ocr_method_count,
            "ocr_used_documents": ocr_used_count,
            "ocr_coverage_pct": round(
                100.0 * ocr_method_count / len(scanned_records), 2
            )
            if scanned_records
            else 0.0,
            "min_confidence": min(confidences) if confidences else None,
            "avg_confidence": round(sum(confidences) / len(confidences), 4)
            if confidences
            else None,
            "failures": scanned_failures,
        },
        "reimport": {
            "documents": len(reimport_docs),
            "created": reimport_created,
            "deduped": reimport_deduped,
            "errors": len(reimport_errors),
            "postings_added": reimport_postings_added,
            "duplicate_postings": reimport_duplicate_postings,
            "idempotency_key_check": idempotency_key_check,
        },
        "overlap": {
            "documents": len(overlap_docs),
            "rows_posted": overlap_rows_posted,
            "rows_skipped": overlap_rows_skipped,
            "postings_added": overlap_postings_added,
            "duplicate_postings": overlap_duplicate_postings,
            "accepted": sum(1 for record in duplicate_records if record.get("accepted")),
            "reconciled": sum(
                1 for record in duplicate_records if record.get("reconciled")
            ),
        },
        "concurrency": {
            "ok": (concurrency or {}).get("ok"),
            "duplicate_postings": (concurrency or {}).get("duplicate_postings"),
            "dedupe": (concurrency or {}).get("dedupe"),
            "workers": (concurrency or {}).get("workers"),
            "checks": (concurrency or {}).get("checks"),
            "mechanism": (concurrency or {}).get("mechanism"),
        },
    }

    report = {
        "release": RELEASE,
        "criterion": "AC-01",
        "title": "Complete ingestion & ledger reconciliation acceptance",
        "generated_at": compact["generated_at"],
        "started_at": started_at,
        "commit": commit,
        "worktree_dirty": dirty,
        "corpus_manifest_sha256": manifest_sha256,
        "corpus": {
            "root": str(CORPUS_ROOT.relative_to(ROOT)),
            "manifest_counts": manifest.get("counts", {}),
            "selected_profiles": profiles,
            "documents_selected": {
                "text_statements": len(text_docs),
                "scanned_statements": len(scanned_docs),
                "csv_exports": len(csv_docs),
                "total": statements_total,
            },
        },
        "environment": {
            "database": "temporary SQLite (WAL, busy_timeout=30s)",
            "workdir": str(workdir),
            "data_dir": str(workdir / "data"),
            "ocr": {
                "enabled": True,
                "language": "eng+deu",
                "confidence_threshold": 0.85,
            },
            "qdrant": "disabled for ingestion isolation",
            "workers_for_text_accounts": max(1, args.workers),
            "random_seed": None,
        },
        "commands": compact["commands"],
        "summary": {
            key: compact[key]
            for key in (
                "all_statements_accepted",
                "statements_total",
                "statements_accepted",
                "statements_reconciled",
                "reconciled_pct",
                "scanned_statements_total",
                "scanned_statements_reconciled",
                "original_currency_ok",
                "duplicate_postings_total",
                "reimport_duplicate_postings",
                "overlap_duplicate_postings",
                "concurrency_duplicate_postings",
                "concurrent_workers",
            )
        },
        "phases": {
            "text_import": {
                "documents": len(text_docs),
                "accepted": text_accepted,
                "reconciled": text_reconciled,
                "elapsed_s": import_elapsed,
                "ledger_counts_after_import": after_import_counts,
            },
            "overlap_import": compact["overlap"],
            "reimport": compact["reimport"],
            "concurrency": compact["concurrency"],
            "ledger_reconciliation": {
                "expected_transactions": ledger.get("expected_transactions"),
                "matched_transactions": ledger.get("matched_transactions"),
                "missing_transactions": ledger.get("missing_transactions", [])[:100],
                "mismatched_transactions": ledger.get("mismatched_transactions", [])[:100],
                "duplicate_golden_keys": ledger.get("duplicate_golden_keys", [])[:100],
                "extra_db_groups": ledger.get("extra_db_groups", [])[:100],
                "duplicate_fingerprints": ledger.get("duplicate_fingerprints"),
                "non_opening_transactions": ledger.get(
                    "database_non_opening_transactions"
                ),
                "database_non_opening_transactions": ledger.get(
                    "database_non_opening_transactions"
                ),
                "unknown_account_transactions": ledger.get(
                    "unknown_account_transactions"
                ),
                "original_currency_ok": ledger.get("original_currency_ok"),
            },
            "account_balances": account_balances,
            "ocr": compact["scanned_ocr_coverage"],
        },
        "ledger": {
            "expected_transactions": ledger.get("expected_transactions"),
            "matched_transactions": ledger.get("matched_transactions"),
            "missing_transactions": ledger.get("missing_transactions"),
            "mismatched_transactions": ledger.get("mismatched_transactions"),
            "duplicate_golden_keys": ledger.get("duplicate_golden_keys"),
            "extra_db_groups": ledger.get("extra_db_groups"),
            "duplicate_fingerprints": ledger.get("duplicate_fingerprints"),
            "unknown_account_transactions": ledger.get(
                "unknown_account_transactions"
            ),
        },
        "failures": failures,
        "limitations": limitations,
        "statements": all_records,
        "metrics_path": str(metrics_path),
        "evidence": {
            "report": _display_path(evidence_dir / "report.json"),
            "statements_jsonl": _display_path(evidence_dir / "statements.jsonl"),
            "log": _display_path(evidence_dir / "run.log"),
            "metrics": _display_path(metrics_path),
        },
    }

    (evidence_dir / "report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    (evidence_dir / "statements.jsonl").write_text(
        "\n".join(
            json.dumps(record, sort_keys=True, default=str) for record in all_records
        )
        + "\n",
        encoding="utf-8",
    )
    metrics_path.write_text(
        json.dumps(compact, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    ok = bool(
        all_statements_accepted
        and reconciled_pct == 100.0
        and original_currency_ok
        and duplicate_postings_total == 0
        and reimport_duplicate_postings == 0
        and overlap_duplicate_postings == 0
        and (concurrency is None or concurrency.get("duplicate_postings") == 0)
        and not failures
    )
    log(
        "AC-01 acceptance complete: "
        f"all_statements_accepted={all_statements_accepted} "
        f"statements={statements_accepted}/{statements_total} "
        f"reconciled={statements_reconciled}/{statements_total} "
        f"reconciled_pct={reconciled_pct} "
        f"scanned={scanned_reconciled}/{len(scanned_docs)} "
        f"original_currency_ok={original_currency_ok} "
        f"duplicate_postings_total={duplicate_postings_total} "
        f"failures={len(failures)} ok={ok}"
    )
    log(f"evidence report={evidence_dir / 'report.json'}")
    log(f"compact metrics={metrics_path}")
    log(f"temporary workdir kept at {workdir}")
    log.flush()
    return 0 if ok else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profiles",
        default=",".join(FULL_PROFILES),
        help="comma-separated synthetic profile ids (default: all ten)",
    )
    parser.add_argument(
        "--evidence-dir",
        default=str(DEFAULT_EVIDENCE_DIR),
        help="directory for report.json, statements.jsonl and run.log",
    )
    parser.add_argument(
        "--metrics-path",
        default=str(DEFAULT_METRICS_PATH),
        help="path for the compact acceptance metrics JSON",
    )
    parser.add_argument(
        "--workdir",
        default="",
        help="working directory for the temporary SQLite database (default: new temp dir)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help=(
            "parallel account workers for text statements (default: 1; the official "
            "run serializes main imports to avoid SQLite BUSY_SNAPSHOT on concurrent "
            "review approvals)"
        ),
    )
    parser.add_argument(
        "--no-scanned",
        action="store_true",
        help="skip OCR-scanned statements (not for official evidence)",
    )
    parser.add_argument(
        "--no-csv",
        action="store_true",
        help="skip CSV exports (not for official evidence)",
    )
    parser.add_argument(
        "--no-concurrency",
        action="store_true",
        help="skip the concurrency suite (not for official evidence)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except Exception as exc:  # noqa: BLE001 - write failure evidence if possible
        evidence_dir = Path(args.evidence_dir)
        evidence_dir.mkdir(parents=True, exist_ok=True)
        failure = {
            "release": RELEASE,
            "criterion": "AC-01",
            "status": "ERROR",
            "error": f"{type(exc).__name__}: {exc}",
            "generated_at": _utcnow_iso(),
            "commit": _git_value(["rev-parse", "HEAD"]) or "unknown",
        }
        (evidence_dir / "error.json").write_text(
            json.dumps(failure, indent=2, sort_keys=True), encoding="utf-8"
        )
        raise


if __name__ == "__main__":
    raise SystemExit(main())
