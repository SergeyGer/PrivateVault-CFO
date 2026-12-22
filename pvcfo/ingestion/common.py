"""Shared ingestion constants, status names, storage and evidence helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pvcfo.config import Settings
from pvcfo.core.errors import ImportInvalidFileError, ImportTooLargeError, NotFoundError
from pvcfo.core.timeutil import parse_date

# ---------------------------------------------------------------------------
# Status / kind constants (see docs/ingestion.md)
# ---------------------------------------------------------------------------

RECEIVED = "RECEIVED"
QUARANTINED = "QUARANTINED"
PROCESSING = "PROCESSING"
EXTRACTED = "EXTRACTED"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
RECONCILED = "RECONCILED"
COMMITTED = "COMMITTED"
INDEX_PENDING = "INDEX_PENDING"
INDEXED = "INDEXED"
REJECTED = "REJECTED"
FAILED = "FAILED"

TERMINAL_STATUSES = frozenset({REJECTED, FAILED, INDEXED})
REVIEWABLE_STATUSES = frozenset({REVIEW_REQUIRED, RECONCILED})

KIND_STATEMENT = "statement"
KIND_RECEIPT = "receipt"
KIND_CSV = "csv"
ALLOWED_KINDS = frozenset({KIND_STATEMENT, KIND_RECEIPT, KIND_CSV})
KIND_BY_MIME = {
    "application/pdf": KIND_STATEMENT,
    "image/png": KIND_RECEIPT,
    "image/jpeg": KIND_RECEIPT,
    "text/csv": KIND_CSV,
    "text/plain": KIND_CSV,
}
KIND_MIMES = {
    KIND_STATEMENT: frozenset({"application/pdf"}),
    KIND_RECEIPT: frozenset({"application/pdf", "image/png", "image/jpeg"}),
    KIND_CSV: frozenset({"text/csv", "text/plain"}),
}

# Review reasons that an explicit ``approve`` may override.  Everything else
# must be eliminated with ``correct`` first (or fails with 409).
OVERRIDABLE_REASONS = frozenset({"LOW_CONFIDENCE", "OVERLAPPING_STATEMENT"})

REASON_MESSAGES: dict[str, str] = {
    "UNSUPPORTED_TEMPLATE": "The document template is not supported",
    "LOW_CONFIDENCE": "Extraction confidence is below the review threshold",
    "ROW_PARSE_ERROR": "One or more rows could not be parsed",
    "DUPLICATE_ROWS": "Duplicate rows were detected within the statement",
    "OVERLAPPING_STATEMENT": "The statement overlaps already committed transactions",
    "OPENING_BALANCE_MISMATCH": "The statement opening balance does not match the ledger",
    "CLOSING_BALANCE_MISMATCH": "Opening balance plus rows does not equal the closing balance",
    "ACCOUNT_CURRENCY_MISMATCH": "The statement currency does not match the account currency",
    "ACCOUNT_KIND_MISMATCH": "The statement account kind does not match the account kind",
    "ACCOUNT_UNRESOLVED": "No account could be resolved for the statement",
    "MISSING_BALANCES": "Opening and closing balances are required before posting",
    "MISSING_PERIOD": "The statement period is required before posting",
    "MISSING_CURRENCY": "The statement currency is required before posting",
    "MIXED_CURRENCY": "Rows use more than one currency",
    "CSV_MAPPING_ERROR": "The CSV mapping does not match the file",
    "HEADER_PARSE_ERROR": "A statement header field could not be parsed",
    "OUT_OF_ORDER_STATEMENT": "The statement ends before already committed transactions",
    "RECEIPT_INCOMPLETE": "Receipt merchant, date, total or currency is missing",
    "RECEIPT_NO_MATCH": "No matching expense transaction was found",
    "RECEIPT_AMBIGUOUS_MATCH": "More than one expense transaction could match the receipt",
}


def make_reason(code: str, message: str | None = None, field: str | None = None) -> dict[str, Any]:
    reason: dict[str, Any] = {"code": code, "message": message or REASON_MESSAGES.get(code, code)}
    if field:
        reason["field"] = field
    return reason


def reason_codes(reasons: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for reason in reasons:
        code = str(reason.get("code"))
        if code not in seen:
            seen.append(code)
    return seen


# ---------------------------------------------------------------------------
# File validation helpers
# ---------------------------------------------------------------------------

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"
_HTML_PREFIX_RE = re.compile(r"^\s*(?:<!doctype\s+html|<html\b|<script\b|<\?xml)", re.I)
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._()\[\] \-]+")


def detect_mime(data: bytes) -> str:
    """Detect the MIME type from magic bytes (never from the filename)."""
    if not data:
        raise ImportInvalidFileError("Uploaded file is empty")
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(_PNG_SIGNATURE):
        return "image/png"
    if data.startswith(_JPEG_SIGNATURE):
        return "image/jpeg"
    if b"\x00" in data[:8192]:
        raise ImportInvalidFileError("Unsupported binary file type")
    try:
        text = data.decode("utf-8-sig")
    except (UnicodeDecodeError, ValueError) as exc:
        raise ImportInvalidFileError("Unsupported file type") from exc
    sample = text[:8192]
    if not sample.strip():
        raise ImportInvalidFileError("Uploaded file is empty")
    control = sum(1 for ch in sample if ord(ch) < 32 and ch not in "\t\n\r")
    if control > max(1, int(len(sample) * 0.01)):
        raise ImportInvalidFileError("Unsupported binary file type")
    if _HTML_PREFIX_RE.match(sample):
        raise ImportInvalidFileError("HTML/XML uploads are not accepted as CSV")
    return "text/csv"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_filename(name: str | None, *, fallback: str = "upload", max_length: int = 200) -> str:
    """Return a path-free, printable filename safe for storage and headers."""
    raw = (name or "").replace("\\", "/").split("/")[-1]
    raw = "".join(ch for ch in raw if ch.isprintable() and ch not in "\x00\r\n")
    raw = raw.strip().strip(".")
    cleaned = _UNSAFE_FILENAME_RE.sub("_", raw).strip(" .")
    if not cleaned:
        cleaned = fallback
    if len(cleaned) > max_length:
        stem, dot, suffix = cleaned.rpartition(".")
        if dot and 0 < len(suffix) <= 12:
            keep = max(1, max_length - len(suffix) - 1)
            cleaned = f"{stem[:keep]}.{suffix}"
        else:
            cleaned = cleaned[:max_length]
    return cleaned or fallback


def safe_path_component(value: str, *, fallback: str = "default") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", str(value or "").strip())
    cleaned = cleaned.strip(".")
    if not cleaned or cleaned in {".", ".."}:
        return fallback
    return cleaned[:80]


# ---------------------------------------------------------------------------
# Content-addressed storage
# ---------------------------------------------------------------------------

STORAGE_PREFIX = "uploads"


def storage_relative_path(workspace_id: str, sha256: str) -> str:
    return f"{STORAGE_PREFIX}/{safe_path_component(workspace_id)}/{sha256}"


def resolve_storage_path(settings: Settings, relative: str | None) -> Path:
    if not relative:
        raise NotFoundError("Document has no stored file")
    base = settings.data_path.resolve()
    candidate = (base / relative).resolve()
    if not candidate.is_relative_to(base):
        raise NotFoundError("Document storage path is invalid")
    return candidate


def store_upload(settings: Settings, workspace_id: str, sha256: str, data: bytes) -> str:
    """Store bytes content-addressed; returns the data-relative storage path."""
    relative = storage_relative_path(workspace_id, sha256)
    root = settings.data_path.resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Invalid upload storage path")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target.parent, 0o700)
    except OSError:  # pragma: no cover - best effort on exotic filesystems
        pass
    if target.exists():
        try:
            if target.stat().st_size == len(data):
                return relative
        except OSError:  # pragma: no cover
            pass
    tmp = target.parent / f".{sha256}.{uuid.uuid4().hex}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, target)
        try:
            os.chmod(target, 0o600)
        except OSError:  # pragma: no cover
            pass
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:  # pragma: no cover
                pass
    return relative


def check_size_limit(settings: Settings, size: int) -> None:
    if size > int(settings.import_max_mb) * 1024 * 1024:
        raise ImportTooLargeError("File exceeds the configured import limit")


# ---------------------------------------------------------------------------
# Extraction metadata and evidence helpers
# ---------------------------------------------------------------------------


def iso_date(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def iso_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.replace(microsecond=0).isoformat() + "Z"


def parse_flexible_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for candidate in (text, " ".join(text.split())):
        try:
            return date.fromisoformat(candidate)
        except ValueError:
            pass
        try:
            return parse_date(candidate)
        except (TypeError, ValueError):
            pass
    from pvcfo.ingestion.parsers import parse_any_date

    return parse_any_date(text)


def load_extract_notes(notes: str | None) -> dict[str, Any]:
    if not notes:
        return {}
    try:
        value = json.loads(notes)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def dump_extract_notes(notes: dict[str, Any]) -> str:
    return json.dumps(notes, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def merge_extraction_meta(existing: dict | None, updates: dict | None) -> dict:
    """JSON-safe shallow merge preserving keys required for retry."""
    merged: dict[str, Any] = {}
    if isinstance(existing, dict):
        merged.update(existing)
    if isinstance(updates, dict):
        merged.update(updates)
    return merged


def chunk_masked_text(text: str, *, limit: int = 700) -> list[str]:
    """Split masked text into deterministic ~``limit`` character chunks."""
    if not text or not text.strip():
        return []
    chunks: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        candidate = current.strip()
        if candidate:
            chunks.append(candidate)
        current = ""

    for line in text.splitlines():
        line = line.rstrip()
        if not line.strip():
            flush()
            continue
        if len(line) > limit:
            flush()
            words = line.split(" ")
            piece = ""
            for word in words:
                if len(word) > limit:
                    if piece:
                        chunks.append(piece.strip())
                        piece = ""
                    for start in range(0, len(word), limit):
                        part = word[start : start + limit].strip()
                        if part:
                            chunks.append(part)
                    continue
                if len(piece) + len(word) + 1 > limit:
                    if piece.strip():
                        chunks.append(piece.strip())
                    piece = word
                else:
                    piece = word if not piece else f"{piece} {word}"
            if piece.strip():
                chunks.append(piece.strip())
            continue
        candidate = line if not current else f"{current}\n{line}"
        if len(candidate) > limit:
            flush()
            current = line
        else:
            current = candidate
    flush()
    return chunks
