"""Ingestion service: submission, worker processing, review and file access.

Public entry points are re-exported from :mod:`pvcfo.ingestion` and used by the
API routes and the background worker.  Functions that accept a ``session``
participate in the caller's transaction and never commit; the worker entry
points (:func:`process_pending_imports`, :func:`process_import_job`) open their
own sessions.  Raw document text and PII never appear in logs or audit
metadata.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pvcfo.audit.service import append_audit_event
from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import new_id
from pvcfo.core.categories import ALL_CATEGORIES, label_for, normalise_category
from pvcfo.core.errors import (
    ConflictError,
    IdempotencyConflictError,
    ImportEncryptedError,
    ImportError_,
    ImportInvalidFileError,
    ImportMalformedError,
    ImportNotReviewableError,
    ImportTooLargeError,
    ImportTooManyPagesError,
    NotFoundError,
    ReconciliationError,
    ValidationError,
)
from pvcfo.core.money import format_minor, normalise_currency
from pvcfo.core.timeutil import utcnow
from pvcfo.db.models import (
    Account,
    Correction,
    Document,
    DocumentChunk,
    IdempotencyKey,
    ImportJob,
    StagingTransaction,
    StatementExtract,
    Transaction,
    Workspace,
)
from pvcfo.db.session import session_scope
from pvcfo.ingestion import adapters, parsers, pipeline
from pvcfo.ingestion.common import (
    ALLOWED_KINDS,
    FAILED,
    INDEX_PENDING,
    INDEXED,
    KIND_CSV,
    KIND_MIMES,
    KIND_RECEIPT,
    KIND_STATEMENT,
    PROCESSING,
    RECEIVED,
    RECONCILED,
    REJECTED,
    REVIEW_REQUIRED,
    REVIEWABLE_STATUSES,
    check_size_limit,
    chunk_masked_text,
    detect_mime,
    dump_extract_notes,
    iso_date,
    iso_datetime,
    load_extract_notes,
    make_reason,
    parse_flexible_date,
    reason_codes,
    resolve_storage_path,
    safe_filename,
    sha256_bytes,
    store_upload,
)
from pvcfo.ingestion.errors import ImportFileMissingError, ImportMaliciousPdfError
from pvcfo.ingestion.parsers import CSV_TEMPLATE, RECEIPT_TEMPLATE
from pvcfo.ledger.service import create_user_account, get_account_by_identifier

logger = logging.getLogger("pvcfo.ingestion")

SYSTEM_ACTOR = "system:ingestion"
IDEMPOTENCY_ENDPOINT = "imports.submit"
RETRYABLE_STATUSES = frozenset({FAILED, REJECTED})


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _audit(
    session: Session,
    settings: Settings,
    job: ImportJob,
    event_type: str,
    *,
    actor: str,
    payload: dict[str, Any] | None = None,
) -> None:
    append_audit_event(
        session,
        job.workspace_id,
        event_type,
        correlation_id=job.id,
        actor=actor,
        payload=dict(payload or {}),
        settings=settings,
    )


def _coerce_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _clean_reason(value: str | None, *, max_length: int = 500) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) > max_length:
        raise ValidationError(f"Reason must be at most {max_length} characters")
    return text


def _validate_actor(actor: str) -> str:
    text = str(actor or "").strip()
    if not text or len(text) > 60:
        raise ValidationError("actor must be a non-empty string of at most 60 characters")
    return text


def _parent_segment(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:max(0, min(len(text), 200))] or None


def _clip(value: Any, length: int) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:length]


def _get_user_account(session: Session, workspace_id: str, account_id: str | None) -> Account | None:
    if not account_id:
        return None
    account = session.get(Account, account_id)
    if (
        account is None
        or account.workspace_id != workspace_id
        or account.is_system
        or account.kind not in {"asset", "liability"}
    ):
        return None
    return account


def _validate_user_account(session: Session, workspace_id: str, account_id: str | None) -> Account | None:
    account = _get_user_account(session, workspace_id, account_id)
    if account_id and account is None:
        raise ValidationError("account_id must reference a user account in this workspace")
    return account


def _submission_response(job: ImportJob, document: Document, created: bool) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "document_id": document.id,
        "status": job.status,
        "created": created,
        "status_url": f"/v1/imports/{job.id}",
    }


def _job_order(session: Session, *, descending: bool) -> tuple[Any, Any]:
    """Order by created_at and a deterministic insertion-order tie breaker.

    ``utcnow`` has one-second resolution, so jobs created in the same second
    tie on created_at.  SQLite exposes ``rowid``; other databases fall back to
    the UUID (ties remain theoretically possible there, but ordering by the
    timestamp is preserved).
    """
    primary = ImportJob.created_at.desc() if descending else ImportJob.created_at.asc()
    try:
        dialect = session.get_bind().dialect.name
    except Exception:  # noqa: BLE001 - defensive for unusual session bindings
        dialect = ""
    if dialect == "sqlite":
        direction = "DESC" if descending else "ASC"
        tie: Any = text(f"import_jobs.rowid {direction}")
    else:
        tie = ImportJob.id.desc() if descending else ImportJob.id.asc()
    return primary, tie


# ---------------------------------------------------------------------------
# Submission validation
# ---------------------------------------------------------------------------


def _validate_mapping(session: Session, workspace_id: str, mapping: Any) -> dict[str, Any]:
    if isinstance(mapping, str):
        try:
            mapping = json.loads(mapping)
        except Exception as exc:  # noqa: BLE001
            raise ValidationError("mapping must be valid JSON") from exc
    if not isinstance(mapping, dict):
        raise ValidationError("mapping must be a JSON object")
    normalized = dict(mapping)
    delimiter = normalized.get("delimiter")
    if not isinstance(delimiter, str) or len(delimiter) != 1:
        raise ValidationError("mapping.delimiter must be a single character")
    locale = str(normalized.get("locale", "en")).strip().lower()
    if locale.startswith("de"):
        locale = "de"
    elif locale.startswith("en"):
        locale = "en"
    else:
        raise ValidationError("mapping.locale must be 'de' or 'en'")
    normalized["locale"] = locale
    date_format = normalized.get("date_format")
    if not isinstance(date_format, str) or "%" not in date_format:
        raise ValidationError("mapping.date_format is required")
    columns = normalized.get("columns")
    if not isinstance(columns, dict) or not columns:
        raise ValidationError("mapping.columns must be a non-empty object")
    if "booking_date" not in columns or "amount" not in columns:
        raise ValidationError("mapping.columns must include booking_date and amount")
    for logical, target in columns.items():
        if isinstance(target, bool) or not isinstance(target, (str, int)):
            raise ValidationError(
                f"mapping.columns.{logical} must be a column name or a column index"
            )
    account_kind = normalized.get("account_kind")
    if account_kind is not None:
        account_kind = str(account_kind).strip().lower()
        if account_kind not in {"asset", "liability"}:
            raise ValidationError("mapping.account_kind must be asset or liability")
        normalized["account_kind"] = account_kind
    currency = normalized.get("currency")
    if currency is not None:
        try:
            normalized["currency"] = normalise_currency(str(currency))
        except ValueError as exc:
            raise ValidationError("mapping.currency is not supported") from exc
    account_id = normalized.get("account_id")
    if account_id is not None:
        if _get_user_account(session, workspace_id, str(account_id)) is None:
            raise ValidationError(
                "mapping.account_id must reference a user account in this workspace"
            )
        normalized["account_id"] = str(account_id)
    if "institution" in normalized:
        normalized["institution"] = str(normalized.get("institution") or "")[:160]
    if "account_subtype" in normalized:
        normalized["account_subtype"] = str(normalized.get("account_subtype") or "")[:30]
    # Persist only the documented mapping keys; anything else supplied by the
    # client is ignored rather than stored in JSON metadata.
    allowed_keys = (
        "delimiter",
        "locale",
        "date_format",
        "columns",
        "account_id",
        "account_kind",
        "account_subtype",
        "currency",
        "institution",
    )
    return {key: normalized[key] for key in allowed_keys if key in normalized}


def _resolve_kind_and_mime(kind: str | None, mime: str) -> tuple[str, bool]:
    if kind is None:
        if mime == "application/pdf":
            return KIND_STATEMENT, False
        if mime in {"text/csv", "text/plain"}:
            return KIND_CSV, False
        if mime in {"image/png", "image/jpeg"}:
            return KIND_RECEIPT, False
        raise ImportInvalidFileError("Unsupported file type")
    normalized = str(kind).strip().lower()
    if normalized not in ALLOWED_KINDS:
        raise ValidationError("kind must be one of statement, receipt or csv")
    if mime not in KIND_MIMES[normalized]:
        raise ImportInvalidFileError("File content does not match the declared kind")
    return normalized, True


def submit_import(
    session: Session,
    settings: Settings,
    *,
    workspace_id: str,
    filename: str,
    data: bytes,
    declared_mime: str | None = None,
    kind: str | None = None,
    account_id: str | None = None,
    mapping: dict | str | None = None,
    auto_commit: bool | None = None,
    idempotency_key: str | None = None,
    actor: str = "local-user",
    source: str = "upload",
) -> dict[str, Any]:
    """Validate and store an upload; create a RECEIVED job (no parsing)."""
    settings = settings or get_settings()
    _ = declared_mime  # never trusted; MIME is detected from magic bytes
    if session.get(Workspace, workspace_id) is None:
        raise ValidationError("Unknown workspace")
    if not data:
        raise ImportInvalidFileError("Uploaded file is empty")
    check_size_limit(settings, len(data))
    mime = detect_mime(data)
    resolved_kind, kind_explicit = _resolve_kind_and_mime(kind, mime)

    normalized_mapping: dict[str, Any] | None = None
    if resolved_kind == KIND_CSV:
        if mapping is None:
            raise ValidationError("CSV imports require a mapping")
        normalized_mapping = _validate_mapping(session, workspace_id, mapping)
    requested_account_id: str | None = None
    if account_id is not None:
        account = _get_user_account(session, workspace_id, str(account_id))
        if account is None:
            raise ValidationError("account_id must reference a user account in this workspace")
        requested_account_id = account.id
    if normalized_mapping and normalized_mapping.get("account_id"):
        requested_account_id = requested_account_id or str(normalized_mapping["account_id"])

    key: str | None = None
    if idempotency_key is not None:
        candidate = str(idempotency_key).strip()
        if candidate:
            if len(candidate) > 120:
                raise ValidationError("Idempotency-Key must be at most 120 characters")
            key = candidate
    auto = _coerce_bool(auto_commit, bool(settings.import_auto_commit))
    safe_name = safe_filename(filename, fallback="upload")
    sha = sha256_bytes(data)

    # --- idempotency record / historical key checks ----------------------
    def _existing_by_idempotency() -> ImportJob | None:
        if not key:
            return None
        record = session.scalars(
            select(IdempotencyKey).where(
                IdempotencyKey.workspace_id == workspace_id,
                IdempotencyKey.endpoint == IDEMPOTENCY_ENDPOINT,
                IdempotencyKey.key == key,
            )
        ).first()
        if record is not None:
            if record.request_hash != sha:
                raise IdempotencyConflictError(
                    "Idempotency-Key was already used for a different document",
                    details={"job_id": record.response.get("job_id") if isinstance(record.response, dict) else None},
                )
            job_id = record.response.get("job_id") if isinstance(record.response, dict) else None
            job = session.get(ImportJob, job_id) if job_id else None
            if job is None or job.workspace_id != workspace_id:
                raise ConflictError("Idempotency record references a missing import job")
            return job
        job = session.scalars(
            select(ImportJob)
            .where(
                ImportJob.workspace_id == workspace_id,
                ImportJob.idempotency_key == key,
            )
            .order_by(ImportJob.created_at.asc(), ImportJob.id.asc())
        ).first()
        if job is not None:
            existing_document = session.get(Document, job.document_id)
            if existing_document is not None and existing_document.sha256 != sha:
                raise IdempotencyConflictError(
                    "Idempotency-Key was already used for a different document",
                    details={"job_id": job.id},
                )
            return job
        return None

    existing_idem_job = _existing_by_idempotency()
    if existing_idem_job is not None:
        existing_document = session.get(Document, existing_idem_job.document_id)
        if existing_document is None:
            raise ConflictError("Import job references a missing document")
        return _submission_response(existing_idem_job, existing_document, False)

    # --- dedupe by (workspace, sha256) ----------------------------------
    existing_document = session.scalars(
        select(Document).where(
            Document.workspace_id == workspace_id, Document.sha256 == sha
        )
    ).first()
    if existing_document is not None:
        existing_job = session.scalars(
            select(ImportJob)
            .where(ImportJob.document_id == existing_document.id)
            .order_by(ImportJob.created_at.asc(), ImportJob.id.asc())
        ).first()
        if existing_job is not None:
            if key:
                _remember_idempotency(
                    session, workspace_id, key, sha, existing_job
                )
            return _submission_response(existing_job, existing_document, False)

    # --- persist new upload ---------------------------------------------
    storage_path = store_upload(settings, workspace_id, sha, data)
    doc_id = new_id()
    job_id = new_id()
    initial_meta: dict[str, Any] = {
        "requested_account_id": requested_account_id,
        "kind_explicit": kind_explicit,
        "source": str(source or "upload")[:40],
    }
    if normalized_mapping is not None:
        initial_meta["csv_mapping"] = normalized_mapping
    document = Document(
        id=doc_id,
        workspace_id=workspace_id,
        kind=resolved_kind,
        filename=safe_name,
        mime_type=mime,
        size_bytes=len(data),
        sha256=sha,
        storage_path=storage_path,
        status=RECEIVED,
        parser_version=settings.pdf_parser_version,
        revision=1,
        extraction_meta=initial_meta,
    )
    job = ImportJob(
        id=job_id,
        workspace_id=workspace_id,
        document_id=doc_id,
        kind=resolved_kind,
        status=RECEIVED,
        auto_commit=auto,
        idempotency_key=key,
        correlation_id=job_id,
        attempts=0,
        error_code=None,
        error_message=None,
        result={},
        review_reasons=[],
    )
    try:
        with session.begin_nested():
            session.add(document)
            session.add(job)
            session.flush()
            if key:
                session.add(
                    IdempotencyKey(
                        id=new_id(),
                        workspace_id=workspace_id,
                        endpoint=IDEMPOTENCY_ENDPOINT,
                        key=key,
                        request_hash=sha,
                        status_code=202,
                        response={
                            "job_id": job.id,
                            "document_id": document.id,
                            "status": job.status,
                        },
                    )
                )
                session.flush()
            append_audit_event(
                session,
                workspace_id,
                "import.received",
                correlation_id=job.id,
                actor=actor,
                payload={
                    "job_id": job.id,
                    "document_id": document.id,
                    "sha256": sha,
                    "bytes": len(data),
                    "kind": resolved_kind,
                    "mime_type": mime,
                    "auto_commit": auto,
                    "source": initial_meta["source"],
                },
                settings=settings,
            )
    except IntegrityError:
        # A concurrent request inserted the same document, or the same
        # idempotency key with different content.  Roll back only this
        # savepoint and return the winning job.
        session.expire_all()
        if key:
            record = session.scalars(
                select(IdempotencyKey).where(
                    IdempotencyKey.workspace_id == workspace_id,
                    IdempotencyKey.endpoint == IDEMPOTENCY_ENDPOINT,
                    IdempotencyKey.key == key,
                )
            ).first()
            if record is not None and record.request_hash != sha:
                raise IdempotencyConflictError(
                    "Idempotency-Key was already used for a different document",
                    details={"job_id": record.response.get("job_id") if isinstance(record.response, dict) else None},
                ) from None
        existing_document = session.scalars(
            select(Document).where(
                Document.workspace_id == workspace_id, Document.sha256 == sha
            )
        ).first()
        if existing_document is not None:
            existing_job = session.scalars(
                select(ImportJob).where(ImportJob.document_id == existing_document.id)
            ).first()
            if existing_job is not None:
                if key:
                    _remember_idempotency(session, workspace_id, key, sha, existing_job)
                return _submission_response(existing_job, existing_document, False)
        raise
    return _submission_response(job, document, True)


def _remember_idempotency(
    session: Session, workspace_id: str, key: str, sha: str, job: ImportJob
) -> None:
    """Record an idempotency key for an existing job without failing on races."""
    existing = session.scalars(
        select(IdempotencyKey).where(
            IdempotencyKey.workspace_id == workspace_id,
            IdempotencyKey.endpoint == IDEMPOTENCY_ENDPOINT,
            IdempotencyKey.key == key,
        )
    ).first()
    if existing is not None:
        if existing.request_hash != sha:
            raise IdempotencyConflictError(
                "Idempotency-Key was already used for a different document",
                details={"job_id": job.id},
            )
        return
    try:
        with session.begin_nested():
            session.add(
                IdempotencyKey(
                    id=new_id(),
                    workspace_id=workspace_id,
                    endpoint=IDEMPOTENCY_ENDPOINT,
                    key=key,
                    request_hash=sha,
                    status_code=202,
                    response={
                        "job_id": job.id,
                        "document_id": job.document_id,
                        "status": job.status,
                    },
                )
            )
            session.flush()
    except IntegrityError:
        session.expire_all()
        record = session.scalars(
            select(IdempotencyKey).where(
                IdempotencyKey.workspace_id == workspace_id,
                IdempotencyKey.endpoint == IDEMPOTENCY_ENDPOINT,
                IdempotencyKey.key == key,
            )
        ).first()
        if record is not None and record.request_hash != sha:
            raise IdempotencyConflictError(
                "Idempotency-Key was already used for a different document",
                details={"job_id": job.id},
            ) from None


# ---------------------------------------------------------------------------
# Extraction preparation
# ---------------------------------------------------------------------------


@dataclass
class _Extraction:
    full_text: str
    pages: list[parsers.SourcePage]
    page_count: int | None
    confidence: float
    method: str
    ocr_used: bool
    warnings: list[str]
    pages_meta: list[dict[str, Any]] = field(default_factory=list)


def _pdf_module() -> Any | None:
    try:
        import pymupdf  # type: ignore[import-not-found]

        return pymupdf
    except Exception:  # noqa: BLE001
        try:
            import fitz  # type: ignore[import-not-found]

            return fitz
        except Exception:  # noqa: BLE001
            return None


def _precheck_pdf(settings: Settings, path: Any) -> int | None:
    module = _pdf_module()
    if module is None:  # pragma: no cover - dependency is declared
        return None
    try:
        doc = module.open(str(path))
    except Exception as exc:  # noqa: BLE001
        raise ImportMalformedError("The PDF document could not be parsed") from exc
    try:
        if bool(getattr(doc, "needs_pass", False)) or bool(getattr(doc, "is_encrypted", False)):
            raise ImportEncryptedError("Encrypted PDF documents are not supported")
        count = int(getattr(doc, "page_count", 0) or 0)
        if count <= 0:
            raise ImportMalformedError("The PDF document has no pages")
        if count > int(settings.import_max_pages):
            raise ImportTooManyPagesError("The PDF exceeds the configured page limit")
        return count
    finally:
        try:
            doc.close()
        except Exception:  # noqa: BLE001 - best effort
            pass


def _page_attr(page: Any, name: str, default: Any = None) -> Any:
    if isinstance(page, dict):
        return page.get(name, default)
    return getattr(page, name, default)


def _page_offsets(full_text: str, texts: list[str]) -> list[int]:
    offsets: list[int] = []
    cursor = 0
    for page_text in texts:
        if not page_text:
            offsets.append(min(cursor, len(full_text)))
            continue
        index = full_text.find(page_text, cursor)
        if index < 0:
            index = full_text.find(page_text)
        if index < 0:
            index = min(cursor, len(full_text))
        offsets.append(index)
        cursor = index + len(page_text)
    return offsets


def _extraction_from_output(output: Any, settings: Settings) -> _Extraction:
    if bool(getattr(output, "encrypted", False)):
        raise ImportEncryptedError("Encrypted PDF documents are not supported")
    if getattr(output, "safe", True) is False:
        raise ImportMaliciousPdfError("The PDF contains active content and was quarantined")
    page_count = getattr(output, "page_count", None)
    if page_count is not None and int(page_count) > int(settings.import_max_pages):
        raise ImportTooManyPagesError("The PDF exceeds the configured page limit")
    raw_pages = list(getattr(output, "pages", None) or [])
    raw_text = getattr(output, "text", None)
    full_text = raw_text if isinstance(raw_text, str) else "\n".join(
        str(_page_attr(page, "text", "") or "") for page in raw_pages
    )
    if not raw_pages and full_text:
        raw_pages = [
            type(
                "FallbackPage",
                (),
                {"page": 1, "text": full_text, "method": "text", "confidence": 1.0},
            )()
        ]
    numbers: list[int] = []
    texts: list[str] = []
    methods: list[str] = []
    confidences: list[float] = []
    for index, page in enumerate(raw_pages):
        number = _page_attr(page, "page", index + 1)
        try:
            number = int(number)
        except (TypeError, ValueError):
            number = index + 1
        numbers.append(number)
        texts.append(str(_page_attr(page, "text", "") or ""))
        methods.append(str(_page_attr(page, "method", "text") or "text"))
        try:
            confidences.append(float(_page_attr(page, "confidence", 1.0)))
        except (TypeError, ValueError):
            confidences.append(0.0)
    offsets = _page_offsets(full_text, texts)
    pages = [
        parsers.SourcePage(
            number=numbers[i],
            text=texts[i],
            method=methods[i],
            confidence=confidences[i],
            start=offsets[i],
        )
        for i in range(len(texts))
    ]
    ocr_used = bool(getattr(output, "ocr_used", False)) or any(
        method == "ocr" for method in methods
    )
    method = "ocr" if ocr_used else (methods[0] if methods else "text")
    confidence = min(confidences) if confidences else 0.0
    warnings_raw = getattr(output, "warnings", None) or []
    try:
        warnings = [str(item)[:200] for item in warnings_raw][:20]
    except TypeError:
        warnings = []
    pages_meta = [
        {"page": pages[i].number, "method": pages[i].method, "confidence": round(pages[i].confidence, 4)}
        for i in range(len(pages))
    ]
    return _Extraction(
        full_text=full_text,
        pages=pages,
        page_count=int(page_count) if page_count is not None else len(pages),
        confidence=round(float(confidence), 4),
        method=method,
        ocr_used=ocr_used,
        warnings=warnings,
        pages_meta=pages_meta,
    )


def _extract_csv(data: bytes) -> _Extraction:
    try:
        text = data.decode("utf-8-sig")
    except (UnicodeDecodeError, ValueError) as exc:
        raise ImportMalformedError("CSV file is not valid UTF-8") from exc
    return _Extraction(
        full_text=text,
        pages=[parsers.SourcePage(number=1, text=text, method="csv", confidence=1.0, start=0)],
        page_count=None,
        confidence=1.0,
        method="csv",
        ocr_used=False,
        warnings=[],
        pages_meta=[{"page": 1, "method": "csv", "confidence": 1.0}],
    )


def _extract_media(settings: Settings, path: Any, mime: str) -> _Extraction:
    if mime == "application/pdf":
        _precheck_pdf(settings, path)
    output = adapters.extract_document(settings, path, mime)
    return _extraction_from_output(output, settings)


# ---------------------------------------------------------------------------
# Artifacts / metadata
# ---------------------------------------------------------------------------


def _reset_derived(session: Session, document_id: str) -> None:
    session.execute(
        delete(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .execution_options(synchronize_session=False)
    )
    session.execute(
        delete(StagingTransaction)
        .where(StagingTransaction.document_id == document_id)
        .execution_options(synchronize_session=False)
    )
    session.execute(
        delete(StatementExtract)
        .where(StatementExtract.document_id == document_id)
        .execution_options(synchronize_session=False)
    )


def _write_artifacts(
    session: Session,
    settings: Settings,
    document: Document,
    extraction: _Extraction,
    *,
    known_names: list[str] | None = None,
    known_values: list[tuple[str, str]] | None = None,
) -> int:
    """Store raw/masked text and masked chunks for RAG indexing."""
    document.extracted_text = extraction.full_text
    masked_pages: list[str] = []
    if extraction.pages:
        for page in extraction.pages:
            masked_pages.append(
                adapters.apply_known_value_masking(
                    adapters.mask_text_value(page.text, settings, known_names=known_names),
                    settings,
                    known_values,
                )
            )
    else:
        masked_pages.append(
            adapters.apply_known_value_masking(
                adapters.mask_text_value(extraction.full_text, settings, known_names=known_names),
                settings,
                known_values,
            )
        )
    document.extracted_text_masked = "\n".join(masked_pages)
    chunk_index = 0
    for page_index, page_text in enumerate(masked_pages):
        page_number = (
            extraction.pages[page_index].number
            if extraction.pages and page_index < len(extraction.pages)
            else None
        )
        chunks = chunk_masked_text(page_text, limit=700)
        for chunk in chunks:
            session.add(
                DocumentChunk(
                    id=new_id(),
                    workspace_id=document.workspace_id,
                    document_id=document.id,
                    chunk_index=chunk_index,
                    page=page_number,
                    text_masked=chunk,
                    content_hash=sha256_bytes(chunk.encode("utf-8")),
                )
            )
            chunk_index += 1
    return chunk_index


def _prepare_document(
    session: Session,
    settings: Settings,
    job: ImportJob,
    document: Document,
    extraction: _Extraction,
    *,
    kind: str,
    template: str | None,
) -> None:
    document.kind = kind
    job.kind = kind
    document.template = template
    document.page_count = extraction.page_count
    document.confidence = extraction.confidence
    document.parser_version = settings.pdf_parser_version
    document.error_code = None
    document.review_reasons = []
    document.extracted_text = extraction.full_text or None
    session.flush()


def _guess_holder(text: str) -> str | None:
    match = re.search(
        r"^\s*(?:Kontoinhaber|Account\s+holder)\s*:\s*(.+?)\s*$",
        text,
        re.I | re.M,
    )
    if not match:
        return None
    value = match.group(1).strip()
    return value[:200] or None


_IBAN_LIKE_RE = re.compile(
    r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?(?![A-Z0-9])"
)


def _sensitive_values_from_text(text: str) -> list[tuple[str, str]]:
    """Extract identifier-like header values for defense-in-depth masking."""
    values: list[tuple[str, str]] = []
    for pattern, entity_type in (
        (r"(?im)^\s*IBAN\s*:\s*([A-Z0-9 ]{10,50})\s*$", "IBAN"),
        (r"(?im)^\s*BIC\s*:\s*([A-Z0-9]{8,11})\s*$", "SWIFT"),
        (
            r"(?im)^\s*(?:Account\s+number|Kontonummer)\s*:\s*([A-Za-z0-9 -]{4,40})\s*$",
            "ACCOUNT_NUMBER",
        ),
    ):
        for match in re.finditer(pattern, text):
            value = match.group(1).strip()
            if value:
                values.append((value, entity_type))
    for match in _IBAN_LIKE_RE.finditer(text):
        value = match.group(0).strip()
        if len(value.replace(" ", "")) >= 15:
            values.append((value, "IBAN"))
    return values


def _draft_sensitive_values(draft: parsers.StatementDraft) -> list[tuple[str, str]]:
    values: list[tuple[str, str]] = []
    if draft.account_ref:
        compact = adapters.normalise_iban_value(draft.account_ref)
        entity = "IBAN" if re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", compact or "") else "ACCOUNT_NUMBER"
        values.append((draft.account_ref, entity))
    if draft.iban:
        values.append((draft.iban, "IBAN"))
    if draft.bic:
        values.append((draft.bic, "SWIFT"))
    if draft.account_number:
        values.append((draft.account_number, "ACCOUNT_NUMBER"))
    return values


# ---------------------------------------------------------------------------
# Account resolution
# ---------------------------------------------------------------------------


def _subtype_label(template_key: str, subtype: str) -> str:
    spec = parsers.TEMPLATES.get(template_key)
    if spec is not None:
        return spec.subtype_label
    return {
        "checking": "Current",
        "savings": "Savings",
        "credit_card": "Credit Card",
        "cash": "Cash",
    }.get(subtype, subtype.replace("_", " ").title())


def _resolve_account(
    session: Session,
    settings: Settings,
    *,
    workspace_id: str,
    draft: parsers.StatementDraft,
    mapping: dict[str, Any] | None,
    requested_account_id: str | None,
) -> Account | None:
    if requested_account_id:
        # Explicit requests are validated at submission; if the account has
        # since been deleted or is not a user account the import stays in
        # review rather than silently matching a different account.
        return _get_user_account(session, workspace_id, requested_account_id)
    reference = draft.account_ref
    if not reference:
        return None
    fingerprint = adapters.iban_fingerprint_value(reference, settings.masking_salt)
    if fingerprint:
        found = get_account_by_identifier(session, workspace_id, fingerprint)
        if found is not None and not found.is_system and found.workspace_id == workspace_id:
            return found
    if not draft.currency:
        return None
    if draft.template == CSV_TEMPLATE:
        kind = draft.account_kind if draft.account_kind in {"asset", "liability"} else "asset"
        subtype = draft.account_subtype or (
            "credit_card" if kind == "liability" else "checking"
        )
        bank = str((mapping or {}).get("institution") or "CSV")[:60]
        institution = str((mapping or {}).get("institution") or "CSV import")[:160]
    else:
        spec = parsers.TEMPLATES.get(draft.template)
        if spec is None:
            return None
        kind = spec.account_kind
        subtype = spec.account_subtype
        bank = spec.bank
        institution = spec.institution
    normalized = adapters.normalise_iban_value(reference)
    if not normalized:
        return None
    last4 = normalized[-4:]
    name = f"{bank} {_subtype_label(draft.template, subtype)} ••••{last4}"[:160]
    return create_user_account(
        session,
        workspace_id,
        name=name,
        kind=kind,
        subtype=subtype,
        currency=draft.currency,
        institution=institution,
        asset_class="cash" if kind == "asset" else None,
        identifier_hash=fingerprint,
        identifier_masked=adapters.mask_iban_value(reference),
    )


# ---------------------------------------------------------------------------
# Statement state, staging and evaluation
# ---------------------------------------------------------------------------


def _statement_locale(extract: StatementExtract, mapping: dict[str, Any] | None) -> str:
    if extract.template == CSV_TEMPLATE and mapping:
        return str(mapping.get("locale", "en")).lower()
    spec = parsers.TEMPLATES.get(extract.template)
    return spec.locale if spec is not None else "en"


def _refresh_statement_state(
    session: Session,
    settings: Settings,
    *,
    document: Document,
    extract: StatementExtract,
    rows: list[StagingTransaction],
    mapping: dict[str, Any] | None,
    account_hint: Account | None = None,
    from_review: bool = False,
) -> tuple[pipeline.Evaluation, Account | None]:
    """Normalize account/currency/period state, then evaluate reconciliation."""
    workspace_id = document.workspace_id
    notes = load_extract_notes(extract.notes)
    account = account_hint
    if account is None and extract.account_id:
        account = _get_user_account(session, workspace_id, extract.account_id)
    columns = mapping.get("columns") if isinstance(mapping, dict) else None
    if extract.template == CSV_TEMPLATE:
        if not extract.currency:
            currencies = {row.currency for row in rows if row.currency}
            if len(currencies) == 1:
                extract.currency = next(iter(currencies))
        if account is not None:
            if not extract.currency:
                extract.currency = account.currency
            extract.account_kind = account.kind
            extract.balance_sign = 1 if account.kind == "asset" else -1
            extract.account_subtype = account.subtype
            extract.account_id = account.id
        notes["has_currency"] = bool(extract.currency)
        if extract.currency:
            for row in rows:
                if not row.currency:
                    row.currency = extract.currency
        if not (isinstance(columns, dict) and ("period_start" in columns or "period_end" in columns)):
            dates = [row.booking_date for row in rows if row.booking_date]
            if dates:
                extract.period_start = min(dates)
                extract.period_end = max(dates)
                notes["has_period"] = True
    else:
        if extract.currency:
            for row in rows:
                if not row.currency:
                    row.currency = extract.currency
    if from_review and rows:
        row_currencies = {row.currency for row in rows if row.currency}
        if (
            len(row_currencies) == 1
            and all(row.currency for row in rows)
        ):
            adopted = next(iter(row_currencies))
            if adopted and adopted != extract.currency:
                extract.currency = adopted
                notes["has_currency"] = True
        if extract.template == CSV_TEMPLATE:
            notes["has_currency"] = bool(extract.currency)
    extract.notes = dump_extract_notes(notes)
    pipeline.recompute_row_fingerprints(extract, rows, account)
    evaluation = pipeline.evaluate_statement(
        session,
        settings,
        document=document,
        extract=extract,
        rows=rows,
        account=account,
        mapping=mapping,
    )
    pipeline.apply_evaluation(extract, rows, evaluation)
    return evaluation, account


def _build_statement_extract(
    document: Document, draft: parsers.StatementDraft, settings: Settings
) -> StatementExtract:
    notes = {
        "has_opening": bool(draft.has_opening),
        "has_closing": bool(draft.has_closing),
        "has_period": bool(draft.has_period),
        "has_currency": bool(draft.has_currency) if draft.template == CSV_TEMPLATE else True,
        "header_errors": list(draft.header_errors),
        "source": "csv" if draft.template == CSV_TEMPLATE else "template",
    }
    return StatementExtract(
        id=new_id(),
        workspace_id=document.workspace_id,
        document_id=document.id,
        template=draft.template,
        account_kind=draft.account_kind,
        account_subtype=draft.account_subtype,
        account_ref_masked=adapters.mask_iban_value(draft.account_ref),
        account_ref_hash=adapters.iban_fingerprint_value(draft.account_ref, settings.masking_salt),
        currency=draft.currency or "",
        period_start=draft.period_start,
        period_end=draft.period_end,
        opening_balance_minor=int(draft.opening_minor or 0),
        closing_balance_minor=int(draft.closing_minor or 0),
        balance_sign=int(draft.balance_sign),
        rows_count=0,
        reconciliation_status="pending",
        notes=dump_extract_notes(notes),
        confidence=float(draft.confidence),
        account_id=None,
    )


def _stage_rows(
    session: Session,
    settings: Settings,
    document: Document,
    draft: parsers.StatementDraft,
    known_values: list[tuple[str, str]] | None = None,
) -> list[StagingTransaction]:
    known_names = [draft.holder] if draft.holder else None
    rows: list[StagingTransaction] = []
    for draft_row in draft.rows:
        category, category_confidence, category_source = adapters.classify_row(
            draft_row.counterparty,
            draft_row.description,
            amount_minor=draft_row.amount_minor,
            currency=draft_row.currency or draft.currency,
            settings=settings,
        )
        evidence = dict(draft_row.evidence or {})
        snippet = evidence.get("snippet")
        if snippet and "masked_snippet" not in evidence:
            evidence["masked_snippet"] = adapters.apply_known_value_masking(
                adapters.mask_text_value(str(snippet), settings, known_names=known_names),
                settings,
                known_values,
            )
        raw = dict(draft_row.raw or {})
        raw["category_source"] = category_source
        row = StagingTransaction(
            id=new_id(),
            workspace_id=document.workspace_id,
            document_id=document.id,
            row_index=draft_row.row_index,
            booking_date=draft_row.booking_date,
            value_date=draft_row.value_date,
            amount_minor=draft_row.amount_minor,
            currency=draft_row.currency or draft.currency or None,
            counterparty=_clip(draft_row.counterparty, 240),
            reference=_clip(draft_row.reference, 160),
            description=_clip(draft_row.description, 4000),
            category=normalise_category(category),
            category_confidence=category_confidence if category != "uncategorized" else 0.0,
            confidence=float(draft_row.confidence),
            external_tx_id=_clip(draft_row.external_tx_id, 120),
            fingerprint=None,
            evidence=evidence,
            raw=raw,
            status=draft_row.status,
            revision=1,
        )
        session.add(row)
        rows.append(row)
    return rows


def _mark_review(
    session: Session,
    settings: Settings,
    job: ImportJob,
    document: Document,
    reasons: list[dict[str, Any]],
    *,
    actor: str,
    extract: StatementExtract | None = None,
    rows_total: int = 0,
    extra: dict[str, Any] | None = None,
) -> str:
    job.status = REVIEW_REQUIRED
    job.review_reasons = list(reasons)
    job.error_code = None
    job.error_message = None
    document.status = REVIEW_REQUIRED
    document.review_reasons = list(reasons)
    document.error_code = None
    session.flush()
    payload: dict[str, Any] = {
        "job_id": job.id,
        "document_id": document.id,
        "reasons": reason_codes(reasons),
        "template": extract.template if extract is not None else document.template,
        "rows_total": rows_total,
    }
    if extra:
        payload.update(extra)
    _audit(session, settings, job, "import.review_required", actor=actor, payload=payload)
    return REVIEW_REQUIRED


def _audit_extracted(
    session: Session,
    settings: Settings,
    job: ImportJob,
    document: Document,
    extraction: _Extraction,
    *,
    template: str | None,
    rows_total: int,
    chunk_count: int,
    kind: str,
    actor: str,
    account_resolved: bool = False,
    extra: dict[str, Any] | None = None,
) -> None:
    payload: dict[str, Any] = {
        "job_id": job.id,
        "document_id": document.id,
        "kind": kind,
        "template": template,
        "pages": len(extraction.pages),
        "chunks": chunk_count,
        "rows_total": rows_total,
        "confidence": round(float(extraction.confidence), 4),
        "method": extraction.method,
        "ocr_used": extraction.ocr_used,
        "account_resolved": account_resolved,
        "document_sha256": document.sha256,
    }
    if extra:
        payload.update(extra)
    _audit(session, settings, job, "import.extracted", actor=actor, payload=payload)


def _finalize_statement(
    session: Session,
    settings: Settings,
    *,
    job: ImportJob,
    document: Document,
    extraction: _Extraction,
    draft: parsers.StatementDraft,
    mapping: dict[str, Any] | None,
    base_meta: dict[str, Any],
    actor: str,
) -> tuple[str, list[StagingTransaction]]:
    statement_kind = KIND_CSV if draft.template == CSV_TEMPLATE else KIND_STATEMENT
    if not draft.supported:
        template = None
        _prepare_document(session, settings, job, document, extraction, kind=statement_kind, template=template)
        names = _guess_holder(extraction.full_text)
        sensitive = _draft_sensitive_values(draft) + _sensitive_values_from_text(
            extraction.full_text
        )
        chunk_count = _write_artifacts(
            session,
            settings,
            document,
            extraction,
            known_names=[names] if names else None,
            known_values=sensitive,
        )
        meta = {
            **base_meta,
            "template": "unsupported",
            "header_errors": list(draft.header_errors),
            "method": extraction.method,
            "ocr_used": extraction.ocr_used,
            "pages": extraction.pages_meta,
            "warnings": extraction.warnings,
            "chunk_count": chunk_count,
        }
        document.extraction_meta = meta
        reasons = [make_reason("UNSUPPORTED_TEMPLATE")]
        _audit_extracted(
            session,
            settings,
            job,
            document,
            extraction,
            template=None,
            rows_total=0,
            chunk_count=chunk_count,
            kind=statement_kind,
            actor=actor,
            extra={"unsupported_template": True},
        )
        status = _mark_review(
            session, settings, job, document, reasons, actor=actor, rows_total=0
        )
        return status, []

    _prepare_document(
        session,
        settings,
        job,
        document,
        extraction,
        kind=statement_kind,
        template=draft.template,
    )
    sensitive = _draft_sensitive_values(draft) + _sensitive_values_from_text(
        extraction.full_text
    )
    chunk_count = _write_artifacts(
        session,
        settings,
        document,
        extraction,
        known_names=[draft.holder] if draft.holder else None,
        known_values=sensitive,
    )
    meta = {
        **base_meta,
        "template": draft.template,
        "header_errors": list(draft.header_errors),
        "opening_evidence": draft.opening_evidence,
        "closing_evidence": draft.closing_evidence,
        "method": extraction.method,
        "ocr_used": extraction.ocr_used,
        "pages": extraction.pages_meta,
        "warnings": extraction.warnings,
        "chunk_count": chunk_count,
    }
    document.extraction_meta = meta
    extract = _build_statement_extract(document, draft, settings)
    session.add(extract)
    session.flush()
    rows = _stage_rows(session, settings, document, draft, sensitive)
    session.flush()

    requested_account_id = base_meta.get("requested_account_id") or (
        mapping.get("account_id") if isinstance(mapping, dict) else None
    )
    account = _resolve_account(
        session,
        settings,
        workspace_id=job.workspace_id,
        draft=draft,
        mapping=mapping,
        requested_account_id=str(requested_account_id) if requested_account_id else None,
    )
    extract.account_id = account.id if account is not None else None
    evaluation, account = _refresh_statement_state(
        session,
        settings,
        document=document,
        extract=extract,
        rows=rows,
        mapping=mapping,
        account_hint=account,
    )
    document.extraction_meta = {**meta, "account_resolved": account is not None}
    _audit_extracted(
        session,
        settings,
        job,
        document,
        extraction,
        template=draft.template,
        rows_total=len(rows),
        chunk_count=chunk_count,
        kind=statement_kind,
        actor=actor,
        account_resolved=account is not None,
    )

    if evaluation.clean:
        if job.auto_commit:
            job_id, document_id = job.id, document.id
            try:
                with session.begin_nested():
                    pipeline.commit_statement(
                        session,
                        settings,
                        job=job,
                        document=document,
                        extract=extract,
                        rows=rows,
                        account=account,
                        allow_existing=False,
                        actor=actor,
                    )
                return INDEX_PENDING, rows
            except ReconciliationError as exc:
                details = exc.details if isinstance(exc.details, dict) else {}
                reasons = details.get("reasons") if isinstance(details.get("reasons"), list) else []
                if not reasons:
                    reasons = [make_reason("CLOSING_BALANCE_MISMATCH", field="closing_balance")]
                session.expire_all()
                job = session.get(ImportJob, job_id, populate_existing=True)
                document = session.get(Document, document_id, populate_existing=True)
                extract = session.scalars(
                    select(StatementExtract).where(StatementExtract.document_id == document_id)
                ).first()
                rows = list(
                    session.scalars(
                        select(StagingTransaction)
                        .where(StagingTransaction.document_id == document_id)
                        .order_by(StagingTransaction.row_index.asc())
                    )
                )
                if extract is not None:
                    extract.reconciliation_status = "mismatch"
                status = _mark_review(
                    session,
                    settings,
                    job,
                    document,
                    list(reasons),
                    actor=actor,
                    extract=extract,
                    rows_total=len(rows),
                    extra={"commit_verification_failed": True},
                )
                return status, rows
        job.status = RECONCILED
        job.review_reasons = []
        document.status = RECONCILED
        document.review_reasons = []
        session.flush()
        return RECONCILED, rows

    status = _mark_review(
        session,
        settings,
        job,
        document,
        list(evaluation.reasons),
        actor=actor,
        extract=extract,
        rows_total=len(rows),
    )
    return status, rows


def _receipt_reasons(
    draft: parsers.ReceiptDraft, confidence_threshold: float
) -> list[dict[str, Any]]:
    reasons: list[dict[str, Any]] = []
    missing: list[str] = []
    if not draft.merchant:
        missing.append("merchant")
    if draft.date is None:
        missing.append("date")
    if draft.total_minor is None:
        missing.append("total")
    if not draft.currency:
        missing.append("currency")
    if missing:
        reasons.append(
            make_reason(
                "RECEIPT_INCOMPLETE",
                f"Receipt field(s) missing: {', '.join(missing)}",
                field=missing[0],
            )
        )
    if float(draft.confidence) < confidence_threshold:
        reasons.append(make_reason("LOW_CONFIDENCE", field="confidence"))
    return reasons


def _finalize_receipt(
    session: Session,
    settings: Settings,
    *,
    job: ImportJob,
    document: Document,
    extraction: _Extraction,
    draft: parsers.ReceiptDraft,
    base_meta: dict[str, Any],
    actor: str,
) -> str:
    _prepare_document(
        session,
        settings,
        job,
        document,
        extraction,
        kind=KIND_RECEIPT,
        template=RECEIPT_TEMPLATE,
    )
    chunk_count = _write_artifacts(session, settings, document, extraction)
    evidence = dict(draft.evidence or {})
    snippet = evidence.get("snippet")
    if snippet and "masked_snippet" not in evidence:
        evidence["masked_snippet"] = adapters.mask_text_value(str(snippet), settings)
    meta = {
        **base_meta,
        "template": RECEIPT_TEMPLATE,
        "method": extraction.method,
        "ocr_used": extraction.ocr_used,
        "pages": extraction.pages_meta,
        "warnings": extraction.warnings,
        "chunk_count": chunk_count,
        "receipt_evidence": evidence,
    }
    receipt: dict[str, Any] = {
        "merchant": draft.merchant,
        "date": iso_date(draft.date),
        "total_minor": draft.total_minor,
        "currency": draft.currency,
        "reference": draft.reference,
        "matched_transaction_ids": [],
        "linked_transaction_id": None,
        "status": "incomplete",
        "confidence": round(float(draft.confidence), 4),
    }
    reasons = _receipt_reasons(draft, float(settings.review_confidence_threshold))
    complete = bool(
        draft.merchant and draft.date is not None and draft.total_minor is not None and draft.currency
    )
    candidates: list[Transaction] = []
    if complete:
        candidates = pipeline.find_receipt_candidates(
            session,
            workspace_id=job.workspace_id,
            document_id=document.id,
            merchant=draft.merchant,
            receipt_date=draft.date,
            total_minor=draft.total_minor,
            currency=draft.currency,
        )
        receipt["matched_transaction_ids"] = [tx.id for tx in candidates]
        if not candidates:
            reasons.append(make_reason("RECEIPT_NO_MATCH"))
            receipt["status"] = "no_match"
        elif len(candidates) > 1:
            reasons.append(make_reason("RECEIPT_AMBIGUOUS_MATCH"))
            receipt["status"] = "ambiguous"
        else:
            receipt["status"] = "matched"
    meta["receipt"] = receipt
    document.extraction_meta = meta
    _audit_extracted(
        session,
        settings,
        job,
        document,
        extraction,
        template=RECEIPT_TEMPLATE,
        rows_total=0,
        chunk_count=chunk_count,
        kind=KIND_RECEIPT,
        actor=actor,
        extra={"receipt_candidates": len(candidates)},
    )
    if not reasons:
        if job.auto_commit and len(candidates) == 1:
            job_id, document_id = job.id, document.id
            try:
                with session.begin_nested():
                    pipeline.commit_receipt_link(
                        session,
                        settings,
                        job=job,
                        document=document,
                        transaction=candidates[0],
                        method="auto",
                        actor=actor,
                    )
                return INDEX_PENDING
            except (ValidationError, ReconciliationError) as exc:
                session.expire_all()
                job = session.get(ImportJob, job_id, populate_existing=True)
                document = session.get(Document, document_id, populate_existing=True)
                if job is None or document is None:
                    raise
                receipt_now = dict(
                    (document.extraction_meta or {}).get("receipt") or {}
                )
                receipt_now["status"] = "no_match"
                meta_now = dict(document.extraction_meta or {})
                meta_now["receipt"] = receipt_now
                document.extraction_meta = meta_now
                conflict = make_reason(
                    "RECEIPT_LINK_CONFLICT",
                    "The candidate transaction is no longer linkable",
                    field="link_transaction_id",
                )
                status = _mark_review(
                    session,
                    settings,
                    job,
                    document,
                    [conflict],
                    actor=actor,
                    rows_total=0,
                    extra={"link_error": getattr(exc, "code", None)},
                )
                return status
        job.status = RECONCILED
        job.review_reasons = []
        document.status = RECONCILED
        document.review_reasons = []
        session.flush()
        return RECONCILED

    status = _mark_review(
        session, settings, job, document, reasons, actor=actor, rows_total=0
    )
    return status


# ---------------------------------------------------------------------------
# Worker processing
# ---------------------------------------------------------------------------


def _extract_for_job(
    settings: Settings,
    path: Any,
    kind: str,
    kind_explicit: bool,
    mapping: dict[str, Any] | None,
    data: bytes,
) -> tuple[str, _Extraction]:
    mime = detect_mime(data)
    if kind == KIND_CSV:
        if not isinstance(mapping, dict):
            raise ImportError_("CSV mapping is missing", code="IMPORT_MAPPING_MISSING")
        return KIND_CSV, _extract_csv(data)
    extraction = _extract_media(settings, path, mime)
    final_kind = kind
    if (
        kind == KIND_STATEMENT
        and not kind_explicit
        and extraction.full_text
        and parsers.detect_statement_template(extraction.full_text) is None
        and parsers.looks_like_receipt(extraction.full_text)
    ):
        final_kind = KIND_RECEIPT
    return final_kind, extraction


def _finalize(
    settings: Settings,
    *,
    job_id: str,
    document_id: str,
    kind: str,
    kind_explicit: bool,
    mapping: dict[str, Any] | None,
    extraction: _Extraction,
    actor: str = SYSTEM_ACTOR,
) -> str:
    with session_scope(settings) as session:
        job = session.get(ImportJob, job_id)
        document = session.get(Document, document_id)
        if job is None or document is None:
            return FAILED
        if job.status != PROCESSING:
            return job.status
        base_meta = dict(document.extraction_meta or {})
        base_meta.pop("receipt", None)
        base_meta.pop("receipt_evidence", None)
        _reset_derived(session, document.id)
        if kind == KIND_CSV:
            draft = parsers.parse_csv(extraction.full_text, mapping or {})
            status, _ = _finalize_statement(
                session,
                settings,
                job=job,
                document=document,
                extraction=extraction,
                draft=draft,
                mapping=mapping,
                base_meta=base_meta,
                actor=actor,
            )
        elif kind == KIND_RECEIPT:
            draft_receipt = parsers.parse_receipt(
                extraction.pages, confidence=extraction.confidence
            )
            status = _finalize_receipt(
                session,
                settings,
                job=job,
                document=document,
                extraction=extraction,
                draft=draft_receipt,
                base_meta=base_meta,
                actor=actor,
            )
        else:
            template = parsers.detect_statement_template(extraction.full_text)
            if template is None:
                draft = parsers.unsupported_statement(
                    None, confidence=extraction.confidence, method=extraction.method
                )
            else:
                draft = parsers.parse_statement(
                    extraction.pages,
                    template,
                    full_text=extraction.full_text,
                    confidence=extraction.confidence,
                )
            status, _ = _finalize_statement(
                session,
                settings,
                job=job,
                document=document,
                extraction=extraction,
                draft=draft,
                mapping=mapping,
                base_meta=base_meta,
                actor=actor,
            )
        return status


def _process_claimed(settings: Settings, job_id: str) -> str:
    with session_scope(settings) as session:
        job = session.get(ImportJob, job_id)
        if job is None or job.status != PROCESSING:
            return job.status if job is not None else FAILED
        document = session.get(Document, job.document_id)
        if document is None:
            raise ImportFileMissingError("Import document is missing")
        workspace_id = job.workspace_id
        document_id = document.id
        kind = job.kind
        storage_path = document.storage_path
        expected_sha = document.sha256
        meta = dict(document.extraction_meta or {})
        kind_explicit = bool(meta.get("kind_explicit", True))
        mapping = meta.get("csv_mapping") if isinstance(meta.get("csv_mapping"), dict) else None
    path = resolve_storage_path(settings, storage_path)
    if not path.is_file():
        raise ImportFileMissingError("Stored document file is missing")
    data = path.read_bytes()
    if sha256_bytes(data) != expected_sha:
        raise ImportError_("Stored document checksum mismatch", code="IMPORT_FILE_CORRUPT")
    check_size_limit(settings, len(data))
    final_kind, extraction = _extract_for_job(
        settings, path, kind, kind_explicit, mapping, data
    )
    status = _finalize(
        settings,
        job_id=job_id,
        document_id=document_id,
        kind=final_kind,
        kind_explicit=kind_explicit,
        mapping=mapping,
        extraction=extraction,
    )
    if status == INDEX_PENDING and final_kind != KIND_RECEIPT:
        try:
            with session_scope(settings) as recurring_session:
                pipeline.refresh_recurring_best_effort(
                    recurring_session, settings, workspace_id
                )
        except Exception as exc:  # noqa: BLE001 - best effort
            logger.warning("recurring_refresh_failed type=%s", type(exc).__name__)
    return status


def _current_job_status(settings: Settings, job_id: str) -> str:
    with session_scope(settings) as session:
        job = session.get(ImportJob, job_id)
        if job is None:
            raise NotFoundError("Import job not found")
        return job.status


def _claim_job(settings: Settings, job_id: str) -> bool:
    with session_scope(settings) as session:
        result = session.execute(
            update(ImportJob)
            .where(ImportJob.id == job_id, ImportJob.status == RECEIVED)
            .values(
                status=PROCESSING,
                attempts=ImportJob.attempts + 1,
                updated_at=utcnow(),
            )
            .execution_options(synchronize_session=False)
        )
        return (getattr(result, "rowcount", 0) or 0) == 1


_SAFE_ERROR_MESSAGES = {
    "IMPORT_INVALID_FILE": "The file type is not supported",
    "IMPORT_TOO_LARGE": "The file exceeds the configured import limit",
    "IMPORT_TOO_MANY_PAGES": "The document exceeds the configured page limit",
    "IMPORT_ENCRYPTED": "Encrypted PDF documents are not supported",
    "IMPORT_MALFORMED": "The document could not be parsed",
    "IMPORT_MALICIOUS_PDF": "The PDF contains active content and was quarantined",
    "IMPORT_FILE_MISSING": "The stored document file is missing",
    "IMPORT_FILE_CORRUPT": "The stored document failed its integrity check",
    "IMPORT_MAPPING_MISSING": "The CSV mapping is missing",
}
_REJECT_CODES = {
    "IMPORT_INVALID_FILE",
    "IMPORT_TOO_LARGE",
    "IMPORT_TOO_MANY_PAGES",
    "IMPORT_ENCRYPTED",
    "IMPORT_MALFORMED",
    "IMPORT_MALICIOUS_PDF",
}


def _classify_failure(exc: BaseException) -> tuple[str, str]:
    code = getattr(exc, "code", None)
    if not isinstance(code, str):
        code = type(exc).__name__.upper()
    if code in _REJECT_CODES or isinstance(
        exc,
        (
            ImportInvalidFileError,
            ImportTooLargeError,
            ImportTooManyPagesError,
            ImportEncryptedError,
            ImportMalformedError,
            ImportMaliciousPdfError,
        ),
    ):
        return REJECTED, str(code)
    if str(code).startswith("IMPORT_"):
        return FAILED, str(code)
    return FAILED, "IMPORT_PROCESSING_FAILED"


def _fail_job(settings: Settings, job_id: str, exc: BaseException) -> str:
    terminal, code = _classify_failure(exc)
    message = _SAFE_ERROR_MESSAGES.get(code, "Import processing failed")
    try:
        with session_scope(settings) as session:
            job = session.get(ImportJob, job_id)
            if job is None:
                return terminal
            document = session.get(Document, job.document_id)
            job.status = terminal
            job.error_code = code
            job.error_message = message
            job.review_reasons = []
            if document is not None:
                document.status = terminal
                document.error_code = code
                document.review_reasons = []
                append_audit_event(
                    session,
                    job.workspace_id,
                    "import.failed",
                    correlation_id=job.id,
                    actor=SYSTEM_ACTOR,
                    payload={
                        "job_id": job.id,
                        "document_id": job.document_id,
                        "error_code": code,
                        "status": terminal,
                        "attempts": job.attempts,
                    },
                    settings=settings,
                )
            return terminal
    except Exception as inner:  # noqa: BLE001 - failure reporting must not crash worker
        logger.warning("import_failure_mark_failed type=%s", type(inner).__name__)
        return terminal


def process_import_job(settings: Settings | None, job_id: str) -> str:
    """Claim and process one import job in its own DB session; return final status."""
    settings = settings or get_settings()
    status, _claimed = _process_job(settings, job_id)
    return status


def _process_job(settings: Settings, job_id: str) -> tuple[str, bool]:
    if not _claim_job(settings, job_id):
        return _current_job_status(settings, job_id), False
    try:
        status = _process_claimed(settings, job_id)
    except Exception as exc:  # noqa: BLE001 - worker must not crash on one job
        logger.warning("import_job_failed job_type=%s", type(exc).__name__)
        status = _fail_job(settings, job_id, exc)
    return status, True


def process_pending_imports(settings: Settings | None = None, *, limit: int = 5) -> int:
    """Claim up to ``limit`` RECEIVED jobs atomically and process each."""
    settings = settings or get_settings()
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError):
        limit = 5
    processed = 0
    while processed < limit:
        with session_scope(settings) as session:
            job_ids = list(
                session.scalars(
                    select(ImportJob.id)
                    .where(ImportJob.status == RECEIVED)
                    .order_by(*_job_order(session, descending=False))
                    .limit(limit - processed)
                )
            )
        if not job_ids:
            break
        claimed_any = False
        for job_id in job_ids:
            if processed >= limit:
                break
            _status, claimed = _process_job(settings, job_id)
            if claimed:
                processed += 1
                claimed_any = True
        if not claimed_any:
            break
    return processed


# ---------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------


def _row_snapshot(row: StagingTransaction) -> dict[str, Any]:
    return {
        "booking_date": iso_date(row.booking_date),
        "value_date": iso_date(row.value_date),
        "amount_minor": row.amount_minor,
        "currency": row.currency,
        "counterparty": row.counterparty,
        "reference": row.reference,
        "description": row.description,
        "category": row.category,
        "external_tx_id": row.external_tx_id,
        "fingerprint": row.fingerprint,
        "status": row.status,
    }


def _statement_snapshot(extract: StatementExtract) -> dict[str, Any]:
    return {
        "account_id": extract.account_id,
        "opening_balance_minor": extract.opening_balance_minor,
        "closing_balance_minor": extract.closing_balance_minor,
        "has_opening": bool(load_extract_notes(extract.notes).get("has_opening", True)),
        "has_closing": bool(load_extract_notes(extract.notes).get("has_closing", True)),
    }


def _parse_review_amount(
    value: Any, *, locale: str, currency: str | None
) -> int | None:
    """Parse a reviewer-entered amount.

    Reviewers normally submit canonical decimal strings with a dot (as in the
    API examples), while documents may use a comma decimal locale.  Try the
    document locale first and then the other supported locale; the strict
    parser rejects malformed separator groupings instead of guessing silently.
    """
    if value is None or isinstance(value, (bool, float)):
        return None
    text = str(value).strip()
    if not text:
        return None
    secondary = "en" if locale != "en" else "de"
    for candidate_locale in (locale, secondary):
        parsed = parsers.parse_amount_minor(
            text, locale=candidate_locale, currency=currency
        )
        if parsed is not None:
            return parsed
    return None


def _parse_major_amount(value: Any, *, locale: str, currency: str | None) -> int | None:
    return _parse_review_amount(value, locale=locale, currency=currency)


def _validate_category(value: Any) -> str:
    if not isinstance(value, str):
        raise ValidationError("category must be a string")
    candidate = value.strip().lower().replace("-", "_").replace(" ", "_")
    if candidate not in ALL_CATEGORIES:
        raise ValidationError("category is not part of the taxonomy")
    return candidate


def _apply_review_changes(
    session: Session,
    settings: Settings,
    *,
    document: Document,
    extract: StatementExtract,
    rows: list[StagingTransaction],
    mapping: dict[str, Any] | None,
    account: Account | None,
    current_account: Account | None,
    account_id: str | None,
    opening_balance: Any,
    closing_balance: Any,
    corrections: list[dict[str, Any]] | None,
    actor: str,
    reason: str,
    locale: str,
) -> tuple[int, int, Account | None]:
    """Apply reviewer overrides/corrections and write Correction rows.

    Returns ``(row_changes, statement_changes, account)``.  Never evaluates or
    posts; the caller re-evaluates after this returns.
    """
    if corrections is not None and not isinstance(corrections, list):
        raise ValidationError("corrections must be a list")
    row_changes = 0
    statement_changes = 0
    resolved_account = current_account
    new_account: Account | None = current_account
    notes = load_extract_notes(extract.notes)
    statement_before = _statement_snapshot(extract)

    if account_id is not None:
        target = _get_user_account(session, document.workspace_id, str(account_id))
        if target is None:
            raise ValidationError("account_id must reference a user account in this workspace")
        new_account = target
        if extract.account_id != target.id:
            extract.account_id = target.id
        if extract.template == CSV_TEMPLATE:
            extract.account_kind = target.kind
            extract.balance_sign = 1 if target.kind == "asset" else -1
            extract.account_subtype = target.subtype
        resolved_account = target

    currency = extract.currency or None
    if opening_balance is not None:
        parsed = _parse_major_amount(opening_balance, locale=locale, currency=currency)
        if parsed is None:
            raise ValidationError("opening_balance is not a valid amount")
        if parsed != extract.opening_balance_minor or not notes.get("has_opening", True):
            extract.opening_balance_minor = parsed
            notes["has_opening"] = True
    if closing_balance is not None:
        parsed = _parse_major_amount(closing_balance, locale=locale, currency=currency)
        if parsed is None:
            raise ValidationError("closing_balance is not a valid amount")
        if parsed != extract.closing_balance_minor or not notes.get("has_closing", True):
            extract.closing_balance_minor = parsed
            notes["has_closing"] = True

    extract.notes = dump_extract_notes(notes)
    statement_after = _statement_snapshot(extract)
    statement_diff = [
        key
        for key in statement_before
        if statement_before[key] != statement_after.get(key)
    ]
    if statement_diff:
        session.add(
            Correction(
                id=new_id(),
                workspace_id=document.workspace_id,
                document_id=document.id,
                target_type="statement_extract",
                target_id=extract.id,
                actor=actor,
                reason=reason,
                previous=statement_before,
                corrected=statement_after,
            )
        )
        document.revision = max(int(document.revision or 1), 1) + 1
        statement_changes = len(statement_diff)

    rows_by_id = {row.id: row for row in rows}
    for item in corrections or []:
        if not isinstance(item, dict):
            raise ValidationError("Each correction must be an object")
        row_id = item.get("row_id")
        if not isinstance(row_id, str) or row_id not in rows_by_id:
            raise ValidationError("Correction references an unknown row")
        unknown = set(item.keys()) - {
            "row_id",
            "booking_date",
            "value_date",
            "amount",
            "amount_minor",
            "currency",
            "counterparty",
            "reference",
            "description",
            "category",
            "external_tx_id",
        }
        if unknown:
            raise ValidationError("Correction contains unsupported fields")
        if len(item.keys()) == 1:
            raise ValidationError("Correction does not change any row field")
        row = rows_by_id[row_id]
        previous = _row_snapshot(row)
        raw = dict(row.raw or {})
        category_source_changed = False
        previous_category = row.category

        if "booking_date" in item:
            parsed = parse_flexible_date(item["booking_date"])
            if parsed is None:
                raise ValidationError("booking_date is not a valid date")
            row.booking_date = parsed
        if "value_date" in item:
            if item["value_date"] is None or item["value_date"] == "":
                row.value_date = None
            else:
                parsed = parse_flexible_date(item["value_date"])
                if parsed is None:
                    raise ValidationError("value_date is not a valid date")
                row.value_date = parsed
        if "currency" in item:
            try:
                row.currency = normalise_currency(str(item["currency"] or ""))
            except ValueError as exc:
                raise ValidationError("Unsupported currency") from exc
        if "amount_minor" in item:
            value = item["amount_minor"]
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValidationError("amount_minor must be an integer")
            row.amount_minor = value
        elif "amount" in item:
            value = item["amount"]
            if isinstance(value, (bool, float)):
                raise ValidationError("amount must be a decimal string")
            currency_for_parse = row.currency or currency
            parsed_amount = _parse_review_amount(
                value, locale=locale, currency=currency_for_parse
            )
            if parsed_amount is None:
                raise ValidationError("amount is not a valid amount")
            row.amount_minor = parsed_amount
        if "category" in item:
            new_category = _validate_category(item["category"])
            if new_category != previous_category:
                row.category = new_category
                category_source_changed = True
        for field_name, max_len in (
            ("counterparty", 240),
            ("reference", 160),
            ("description", 4000),
            ("external_tx_id", 120),
        ):
            if field_name in item:
                value = item[field_name]
                setattr(row, field_name, _clip(value, max_len) if value is not None else None)
        if category_source_changed:
            raw["category_source"] = "user"
            raw["category_confidence"] = 1.0
            row.category_confidence = 1.0
        row.raw = raw
        if row.booking_date is not None and row.amount_minor is not None:
            row.status = "candidate"
        else:
            row.status = "needs_review"
        if row.value_date is None and row.booking_date is not None and "value_date" not in item:
            row.value_date = row.booking_date
        if resolved_account is not None:
            row.fingerprint = pipeline.compute_row_fingerprint(extract, row, resolved_account)
        corrected = _row_snapshot(row)
        diff = {key for key in previous if previous[key] != corrected.get(key)}
        # Ignore transient fingerprint-only differences caused by sign sync.
        if diff - {"fingerprint"}:
            row.revision = int(row.revision or 1) + 1
            session.add(
                Correction(
                    id=new_id(),
                    workspace_id=document.workspace_id,
                    document_id=document.id,
                    target_type="staging_row",
                    target_id=row.id,
                    actor=actor,
                    reason=reason,
                    previous=previous,
                    corrected=corrected,
                )
            )
            row_changes += 1
    return row_changes, statement_changes, new_account


def _apply_evaluation_to_job(
    session: Session,
    settings: Settings,
    job: ImportJob,
    document: Document,
    evaluation: pipeline.Evaluation,
    extract: StatementExtract,
) -> None:
    if evaluation.reasons:
        job.status = REVIEW_REQUIRED
        job.review_reasons = list(evaluation.reasons)
        document.status = REVIEW_REQUIRED
        document.review_reasons = list(evaluation.reasons)
    else:
        job.status = RECONCILED
        job.review_reasons = []
        document.status = RECONCILED
        document.review_reasons = []
    job.error_code = None
    job.error_message = None
    document.error_code = None
    session.flush()
    extract.reconciliation_status = evaluation.reconciliation_status
    session.flush()


def review_import(
    session: Session,
    settings: Settings,
    workspace_id: str,
    job_id: str,
    *,
    action: str,
    corrections: list[dict[str, Any]] | None = None,
    account_id: str | None = None,
    opening_balance: Any = None,
    closing_balance: Any = None,
    reason: str | None = None,
    link_transaction_id: str | None = None,
    actor: str = "local-user",
) -> dict[str, Any]:
    """Apply a review action (approve/correct/reject/link) inside the caller's session."""
    settings = settings or get_settings()
    actor = _validate_actor(actor)
    if action not in {"approve", "correct", "reject", "link"}:
        raise ValidationError("Unsupported review action")
    job = session.scalars(
        select(ImportJob).where(
            ImportJob.id == job_id, ImportJob.workspace_id == workspace_id
        )
    ).first()
    if job is None:
        raise NotFoundError("Import job not found")
    document = session.get(Document, job.document_id)
    if document is None or document.workspace_id != workspace_id:
        raise NotFoundError("Import document not found")
    if job.status not in REVIEWABLE_STATUSES:
        raise ImportNotReviewableError(
            "Import job is not in a reviewable state",
            details={"status": job.status},
        )
    clean_reason = _clean_reason(reason)
    kind = job.kind
    meta = dict(document.extraction_meta or {})
    mapping = meta.get("csv_mapping") if isinstance(meta.get("csv_mapping"), dict) else None

    if action == "reject":
        job.status = REJECTED
        document.status = REJECTED
        job.error_code = None
        job.error_message = clean_reason or "Rejected during review"
        job.result = {
            **(job.result or {}),
            "review": {"action": "reject", "actor": actor},
            "rejection_reason": clean_reason,
        }
        session.flush()
        _audit(
            session,
            settings,
            job,
            "import.rejected",
            actor=actor,
            payload={
                "job_id": job.id,
                "document_id": document.id,
                "reason": clean_reason,
            },
        )
        return get_import_detail(session, settings, workspace_id, job_id)

    if action == "link":
        if kind != KIND_RECEIPT:
            raise ValidationError("link is only valid for receipts")
        if not link_transaction_id:
            raise ValidationError("link_transaction_id is required")
        receipt = meta.get("receipt") if isinstance(meta.get("receipt"), dict) else None
        if not receipt:
            raise ValidationError("Receipt metadata is not available")
        receipt_date = parse_flexible_date(receipt.get("date"))
        transaction = pipeline.validate_receipt_link(
            session,
            workspace_id=workspace_id,
            document_id=document.id,
            transaction_id=str(link_transaction_id),
            currency=receipt.get("currency"),
            total_minor=receipt.get("total_minor"),
            receipt_date=receipt_date,
            merchant=receipt.get("merchant"),
            require_merchant=False,
        )
        pipeline.commit_receipt_link(
            session,
            settings,
            job=job,
            document=document,
            transaction=transaction,
            method="manual",
            actor=actor,
            review_meta={"action": "link", "actor": actor, "reason": clean_reason},
        )
        session.flush()
        return get_import_detail(session, settings, workspace_id, job_id)

    if kind == KIND_RECEIPT:
        if action == "approve":
            raise ValidationError("Receipts must be linked with action=link")
        raise ValidationError("Receipt corrections are not supported; link or reject the receipt")

    extract = session.scalars(
        select(StatementExtract).where(
            StatementExtract.document_id == document.id,
            StatementExtract.workspace_id == workspace_id,
        )
    ).first()
    if extract is None:
        raise ImportNotReviewableError(
            "This import can only be rejected", details={"status": job.status}
        )
    rows = list(
        session.scalars(
            select(StagingTransaction)
            .where(
                StagingTransaction.document_id == document.id,
                StagingTransaction.workspace_id == workspace_id,
            )
            .order_by(StagingTransaction.row_index.asc())
        )
    )
    if action == "correct" and not clean_reason:
        raise ValidationError("A reason is required for corrections")
    current_account = _get_user_account(
        session, workspace_id, extract.account_id
    ) if extract.account_id else None
    locale = _statement_locale(extract, mapping)

    has_changes = bool(corrections) or account_id is not None or opening_balance is not None or closing_balance is not None
    if has_changes:
        a, b, c = _apply_review_changes(
            session,
            settings,
            document=document,
            extract=extract,
            rows=rows,
            mapping=mapping,
            account=current_account,
            current_account=current_account,
            account_id=account_id,
            opening_balance=opening_balance,
            closing_balance=closing_balance,
            corrections=corrections,
            actor=actor,
            reason=clean_reason or ("Approved with corrections" if action == "approve" else "Correction"),
            locale=locale,
        )
        row_changes, statement_changes, new_account = a, b, c
        current_account = new_account if account_id is not None else current_account
    else:
        row_changes = 0
        statement_changes = 0

    evaluation, account = _refresh_statement_state(
        session,
        settings,
        document=document,
        extract=extract,
        rows=rows,
        mapping=mapping,
        account_hint=current_account,
        from_review=True,
    )

    if action == "approve" and (row_changes or statement_changes):
        _audit(
            session,
            settings,
            job,
            "import.corrected",
            actor=actor,
            payload={
                "job_id": job.id,
                "document_id": document.id,
                "row_changes": row_changes,
                "statement_changes": statement_changes,
                "reason_codes_after": evaluation.codes,
                "status": "pending_approval",
                "reason": clean_reason,
            },
        )
        session.flush()

    if action == "correct":
        _apply_evaluation_to_job(session, settings, job, document, evaluation, extract)
        _audit(
            session,
            settings,
            job,
            "import.corrected",
            actor=actor,
            payload={
                "job_id": job.id,
                "document_id": document.id,
                "row_changes": row_changes,
                "statement_changes": statement_changes,
                "reason_codes_after": evaluation.codes,
                "status": job.status,
                "reason": clean_reason,
            },
        )
        session.flush()
        return get_import_detail(session, settings, workspace_id, job_id)

    # action == approve
    blocking = evaluation.blocking_reasons()
    if blocking:
        raise ReconciliationError(
            "Statement does not reconcile",
            details={
                "reasons": blocking,
                "computed_closing_balance_minor": evaluation.computed_closing_minor,
            },
        )
    codes = evaluation.codes
    allow_existing = "OVERLAPPING_STATEMENT" in codes
    review_meta = {
        "action": "approve",
        "actor": actor,
        "overrides": [code for code in codes if code in {"LOW_CONFIDENCE", "OVERLAPPING_STATEMENT"}],
        "low_confidence_override": "LOW_CONFIDENCE" in codes,
        "overlapping": allow_existing,
    }
    if clean_reason:
        review_meta["reason"] = clean_reason
    if account is None:
        raise ReconciliationError(
            "Statement does not reconcile",
            details={"reasons": [make_reason("ACCOUNT_UNRESOLVED", field="account_id")]},
        )
    with session.begin_nested():
        result = pipeline.commit_statement(
            session,
            settings,
            job=job,
            document=document,
            extract=extract,
            rows=rows,
            account=account,
            allow_existing=allow_existing,
            actor=actor,
            review_meta=review_meta,
        )
    if result.get("transactions_committed"):
        pipeline.refresh_recurring_best_effort(session, settings, workspace_id)
    session.flush()
    return get_import_detail(session, settings, workspace_id, job_id)


# ---------------------------------------------------------------------------
# Read / retry / file access
# ---------------------------------------------------------------------------


def _currency_or_none(value: str | None) -> str | None:
    return value or None


def _document_payload(document: Document) -> dict[str, Any]:
    renderable = document.mime_type in {"application/pdf", "image/png", "image/jpeg"}
    return {
        "id": document.id,
        "filename": document.filename,
        "mime_type": document.mime_type,
        "size_bytes": document.size_bytes,
        "sha256": document.sha256,
        "kind": document.kind,
        "template": document.template,
        "page_count": document.page_count,
        "confidence": document.confidence,
        "status": document.status,
        "revision": document.revision,
        "source_url": f"/v1/documents/{document.id}/pages/1.png" if renderable else None,
    }


def _statement_payload(
    extract: StatementExtract | None, rows: list[StagingTransaction]
) -> dict[str, Any] | None:
    if extract is None:
        return None
    notes = load_extract_notes(extract.notes)
    computed = notes.get("computed_closing_minor")
    if computed is None:
        has_opening = notes.get("has_opening", True)
        if has_opening and all(row.amount_minor is not None for row in rows):
            computed = int(extract.opening_balance_minor) + sum(
                int(row.amount_minor or 0) for row in rows
            )
        else:
            computed = None
    return {
        "template": extract.template,
        "account_ref_masked": extract.account_ref_masked,
        "account_id": extract.account_id,
        "currency": _currency_or_none(extract.currency),
        "period_start": iso_date(extract.period_start),
        "period_end": iso_date(extract.period_end),
        "opening_balance_minor": extract.opening_balance_minor,
        "closing_balance_minor": extract.closing_balance_minor,
        "balance_sign": extract.balance_sign,
        "rows_count": extract.rows_count,
        "reconciliation_status": extract.reconciliation_status,
        "confidence": extract.confidence,
        "computed_closing_balance_minor": computed,
    }


def _row_payload(row: StagingTransaction, extract: StatementExtract | None) -> dict[str, Any]:
    currency = row.currency or (extract.currency if extract is not None else None) or None
    amount_formatted = (
        format_minor(int(row.amount_minor), currency)
        if row.amount_minor is not None and currency
        else None
    )
    evidence = dict(row.evidence or {})
    evidence.setdefault("page", None)
    evidence.setdefault("snippet", None)
    evidence.setdefault("masked_snippet", None)
    evidence.setdefault("text_span_start", None)
    evidence.setdefault("text_span_end", None)
    return {
        "id": row.id,
        "row_index": row.row_index,
        "booking_date": iso_date(row.booking_date),
        "value_date": iso_date(row.value_date),
        "amount_minor": row.amount_minor,
        "amount_formatted": amount_formatted,
        "currency": currency,
        "counterparty": row.counterparty,
        "reference": row.reference,
        "external_tx_id": row.external_tx_id,
        "description": row.description,
        "category": row.category,
        "category_label": label_for(row.category),
        "category_confidence": row.category_confidence,
        "confidence": row.confidence,
        "status": row.status,
        "revision": row.revision,
        "fingerprint": row.fingerprint,
        "evidence": evidence,
    }


def _receipt_payload(document: Document, job: ImportJob) -> dict[str, Any] | None:
    if job.kind != KIND_RECEIPT:
        return None
    meta = document.extraction_meta if isinstance(document.extraction_meta, dict) else {}
    receipt = meta.get("receipt")
    if not isinstance(receipt, dict):
        return None
    return {
        "merchant": receipt.get("merchant"),
        "date": receipt.get("date"),
        "total_minor": receipt.get("total_minor"),
        "currency": receipt.get("currency"),
        "reference": receipt.get("reference"),
        "matched_transaction_ids": list(receipt.get("matched_transaction_ids") or []),
        "linked_transaction_id": receipt.get("linked_transaction_id"),
        "status": receipt.get("status"),
        "confidence": receipt.get("confidence"),
    }


def get_import_detail(
    session: Session, settings: Settings | None, workspace_id: str, job_id: str
) -> dict[str, Any]:
    settings = settings or get_settings()
    job = session.scalars(
        select(ImportJob).where(
            ImportJob.id == job_id, ImportJob.workspace_id == workspace_id
        )
    ).first()
    if job is None:
        raise NotFoundError("Import job not found")
    document = session.get(Document, job.document_id)
    if document is None or document.workspace_id != workspace_id:
        raise NotFoundError("Import document not found")
    extract = session.scalars(
        select(StatementExtract).where(
            StatementExtract.document_id == document.id,
            StatementExtract.workspace_id == workspace_id,
        )
    ).first()
    rows = list(
        session.scalars(
            select(StagingTransaction)
            .where(
                StagingTransaction.document_id == document.id,
                StagingTransaction.workspace_id == workspace_id,
            )
            .order_by(StagingTransaction.row_index.asc())
        )
    )
    result = dict(job.result or {})
    index_status = None
    if job.status in {INDEX_PENDING, INDEXED}:
        index_status = job.status
    elif document.status in {INDEX_PENDING, INDEXED}:
        index_status = document.status
    reasons = job.review_reasons or document.review_reasons or []
    return {
        "id": job.id,
        "document_id": job.document_id,
        "status": job.status,
        "kind": job.kind,
        "created_at": iso_datetime(job.created_at),
        "updated_at": iso_datetime(job.updated_at),
        "error_code": job.error_code,
        "error_message": job.error_message,
        "auto_commit": job.auto_commit,
        "review_reasons": list(reasons),
        "correlation_id": job.correlation_id,
        "document": _document_payload(document),
        "statement": _statement_payload(extract, rows),
        "rows": [_row_payload(row, extract) for row in rows],
        "receipt": _receipt_payload(document, job),
        "transactions_committed": list(result.get("transactions_committed") or []),
        "index_status": index_status,
        "result": result,
    }


def list_imports(
    session: Session, workspace_id: str, *, limit: int = 50, offset: int = 0
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 50), 500))
    offset = max(0, int(offset or 0))
    rows = session.execute(
        select(ImportJob, Document)
        .join(Document, ImportJob.document_id == Document.id)
        .where(ImportJob.workspace_id == workspace_id)
        .order_by(*_job_order(session, descending=True))
        .limit(limit)
        .offset(offset)
    ).all()
    items: list[dict[str, Any]] = []
    for job, document in rows:
        items.append(
            {
                "id": job.id,
                "document_id": job.document_id,
                "filename": document.filename,
                "kind": job.kind,
                "status": job.status,
                "created_at": iso_datetime(job.created_at),
                "updated_at": iso_datetime(job.updated_at),
                "error_code": job.error_code,
                "review_reasons": list(job.review_reasons or document.review_reasons or []),
                "template": document.template,
                "confidence": document.confidence,
            }
        )
    return items


def retry_import(
    session: Session,
    settings: Settings,
    workspace_id: str,
    job_id: str,
    *,
    actor: str = "local-user",
) -> dict[str, Any]:
    settings = settings or get_settings()
    actor = _validate_actor(actor)
    job = session.scalars(
        select(ImportJob).where(
            ImportJob.id == job_id, ImportJob.workspace_id == workspace_id
        )
    ).first()
    if job is None:
        raise NotFoundError("Import job not found")
    if job.status not in RETRYABLE_STATUSES:
        raise ImportNotReviewableError(
            "Only failed or rejected imports can be retried",
            details={"status": job.status},
        )
    document = session.get(Document, job.document_id)
    if document is None or document.workspace_id != workspace_id:
        raise NotFoundError("Import document not found")
    previous_status = job.status
    meta = dict(document.extraction_meta or {})
    preserved = {
        key: meta[key]
        for key in ("requested_account_id", "kind_explicit", "source", "csv_mapping")
        if key in meta
    }
    _reset_derived(session, document.id)
    job.status = RECEIVED
    job.error_code = None
    job.error_message = None
    job.review_reasons = []
    job.result = {}
    document.status = RECEIVED
    document.error_code = None
    document.review_reasons = []
    document.template = None
    document.page_count = None
    document.confidence = None
    document.extracted_text = None
    document.extracted_text_masked = None
    document.extraction_meta = preserved
    document.revision = 1
    session.flush()
    _audit(
        session,
        settings,
        job,
        "import.retried",
        actor=actor,
        payload={
            "job_id": job.id,
            "document_id": document.id,
            "previous_status": previous_status,
            "attempts": job.attempts,
        },
    )
    session.flush()
    return get_import_detail(session, settings, workspace_id, job_id)


def get_document_page(
    session: Session,
    settings: Settings,
    workspace_id: str,
    document_id: str,
    page: int,
) -> tuple[bytes, str]:
    document = session.get(Document, document_id)
    if document is None or document.workspace_id != workspace_id:
        raise NotFoundError("Document not found")
    try:
        page = int(page)
    except (TypeError, ValueError) as exc:
        raise NotFoundError("Page not found") from exc
    if page < 1:
        raise NotFoundError("Page not found")
    if document.mime_type in {"text/csv", "text/plain"}:
        raise NotFoundError("Page rendering is not available for CSV imports")
    path = resolve_storage_path(settings, document.storage_path)
    if not path.is_file():
        raise NotFoundError("Document file not found")
    if document.mime_type in {"image/png", "image/jpeg"}:
        if page != 1:
            raise NotFoundError("Page not found")
        return path.read_bytes(), document.mime_type
    if document.mime_type != "application/pdf":
        raise NotFoundError("Page rendering is not available for this document")
    module = _pdf_module()
    if module is None:  # pragma: no cover - dependency is declared
        raise NotFoundError("PDF rendering is not available")
    try:
        doc = module.open(str(path))
    except Exception as exc:  # noqa: BLE001
        raise NotFoundError("Document could not be rendered") from exc
    try:
        if page > int(doc.page_count):
            raise NotFoundError("Page not found")
        pixmap = doc[page - 1].get_pixmap(dpi=150, alpha=False)
        return pixmap.tobytes("png"), "image/png"
    except NotFoundError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise NotFoundError("Document could not be rendered") from exc
    finally:
        try:
            doc.close()
        except Exception:  # noqa: BLE001
            pass


def get_document_file(
    session: Session,
    settings: Settings,
    workspace_id: str,
    document_id: str,
) -> tuple[bytes, str, str]:
    document = session.get(Document, document_id)
    if document is None or document.workspace_id != workspace_id:
        raise NotFoundError("Document not found")
    path = resolve_storage_path(settings, document.storage_path)
    if not path.is_file():
        raise NotFoundError("Document file not found")
    return path.read_bytes(), document.mime_type, document.filename


__all__ = [
    "get_document_file",
    "get_document_page",
    "get_import_detail",
    "list_imports",
    "process_import_job",
    "process_pending_imports",
    "retry_import",
    "review_import",
    "submit_import",
]
