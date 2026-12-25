#!/usr/bin/env python3
"""Rotate the deterministic masking salt and optionally remask the workspace.

The ``rotate`` subcommand:

* generates a strong random salt (never printed),
* backs up the old env file with mode 0600,
* atomically replaces ``MASKING_SALT`` in the env file,
* verifies that masking tokens and identifier hashes for the same inputs change,
* reports only fingerprints/hashes (no secrets).

The ``reindex`` subcommand runs against the configured database (workspace
default).  It remasks document text and chunks with the current salt, updates
IBAN identifier hashes, rebuilds the local Qdrant index, appends a sanitized
audit event and verifies the existing + new audit chain.  It does not delete
audit events and does not modify the frozen corpus.

Typical live operation::

    .venv/bin/python scripts/rotate_masking_salt.py rotate
    # restart masking-api, privacy-gateway and api
    docker compose cp scripts/rotate_masking_salt.py pvcfo-api:/tmp/rotate_masking_salt.py
    docker compose exec -T api python /tmp/rotate_masking_salt.py reindex

Persist the JSON printed by each step as evidence/v1.0.0-rc.4/security/salt_rotation.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:
    _SCRIPT_PATH = Path(__file__).resolve()
except NameError:  # pragma: no cover - executed through `docker compose exec python -`
    _SCRIPT_PATH = Path("/app/scripts/rotate_masking_salt.py")
ROOT = _SCRIPT_PATH.parents[1]
for _candidate in (ROOT, Path("/app")):
    if (_candidate / "pvcfo").is_dir():
        if str(_candidate) not in sys.path:
            sys.path.insert(0, str(_candidate))
        break

DEFAULT_ENV = ROOT / ".env"
DEFAULT_BACKUP_DIR = ROOT / "data" / "backups" / "env"
RELEASE = "v1.0.0-rc.4"
TOKEN_RE = re.compile(r"\[([A-Z_]+)_([A-Z2-7]{10})\]")
_SALT_LINE_RE = re.compile(r"^(?P<prefix>\s*(?:export\s+)?)(?P<name>MASKING_SALT)\s*=\s*(?P<value>.*)$")
_SAMPLE_TEXTS = (
    "Account number: 31926819",
    "IBAN: DE89 3704 0044 0532 0130 00",
    "Kontoinhaber: Max Mustermann",
    "E-Mail: max.mustermann@example.org",
)
_SAMPLE_IBAN = "DE04999100010101001001"


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _short_hash(value: str | None) -> str | None:
    if value is None:
        return None
    return _sha(str(value))[:16]


def _parse_env_text(text: str) -> tuple[list[str], str | None]:
    lines = text.splitlines()
    for line in lines:
        match = _SALT_LINE_RE.match(line)
        if match:
            value = match.group("value").strip().strip("'\"")
            return lines, value
    return lines, None


def _backup_env(env_path: Path, backup_dir: Path, content: str) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(backup_dir, 0o700)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_path = backup_dir / f"{env_path.name}.{stamp}.bak"
    fd, temp_name = tempfile.mkstemp(prefix=".env-backup-", dir=str(backup_dir))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, backup_path)
        os.chmod(backup_path, 0o600)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return backup_path


def _write_env_atomic(env_path: Path, content: str) -> None:
    original_mode = env_path.stat().st_mode & 0o777 if env_path.exists() else 0o600
    fd, temp_name = tempfile.mkstemp(prefix=".env-rotate-", dir=str(env_path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, original_mode)
        os.replace(temp_name, env_path)
        try:
            directory_fd = os.open(str(env_path.parent), os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            pass
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def _mask_summary(text: str, salt: str) -> dict[str, Any]:
    from pvcfo.masking.masking import mask_text

    result = mask_text(text, salt)
    tokens = [entity.token for entity in result.entities]
    return {
        "entity_types": sorted({entity.entity_type for entity in result.entities}),
        "token_sha256": sorted(_short_hash(token) for token in tokens),
        "masked_text_sha256": _short_hash(result.masked_text),
    }


def rotate(
    env_path: Path,
    *,
    backup_dir: Path,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Rotate MASKING_SALT in env_path and return a secret-free report."""

    if not env_path.is_file():
        raise FileNotFoundError(f"env file not found: {env_path}")
    original = env_path.read_text(encoding="utf-8")
    lines, old_salt = _parse_env_text(original)
    if not old_salt:
        raise ValueError(f"MASKING_SALT not found in {env_path}")
    new_salt = secrets.token_urlsafe(48)
    if new_salt == old_salt or len(new_salt) < 32:
        raise RuntimeError("generated salt failed validation")
    # Generate new lines while preserving comments/order/other values.
    new_lines: list[str] = []
    replaced = False
    for line in lines:
        match = _SALT_LINE_RE.match(line)
        if match and not replaced:
            new_lines.append(f"{match.group('prefix')}MASKING_SALT={new_salt}")
            replaced = True
        else:
            new_lines.append(line)
    if not replaced:
        raise RuntimeError("failed to locate MASKING_SALT line")
    newline = "\n" if original.endswith("\n") else ""
    new_content = "\n".join(new_lines) + newline

    from pvcfo.masking.detectors import iban_fingerprint

    before_samples = [_mask_summary(text, old_salt) for text in _SAMPLE_TEXTS]
    after_samples = [_mask_summary(text, new_salt) for text in _SAMPLE_TEXTS]
    token_changes = []
    for index, (before, after) in enumerate(zip(before_samples, after_samples, strict=True)):
        differs = before["token_sha256"] != after["token_sha256"]
        token_changes.append(
            {
                "sample": index,
                "entity_types": after["entity_types"],
                "before_token_sha256": before["token_sha256"],
                "after_token_sha256": after["token_sha256"],
                "tokens_differ": differs,
            }
        )
    if not all(item["tokens_differ"] for item in token_changes if item["after_token_sha256"]):
        raise RuntimeError("old/new masking tokens did not differ for a populated sample")
    before_identifier = iban_fingerprint(_SAMPLE_IBAN, old_salt)
    after_identifier = iban_fingerprint(_SAMPLE_IBAN, new_salt)
    if before_identifier == after_identifier:
        raise RuntimeError("old/new identifier hashes did not differ")

    report: dict[str, Any] = {
        "schema_version": "1.0",
        "release": RELEASE,
        "generated_at": datetime.now(UTC).isoformat(),
        "action": "masking_salt_rotation",
        "applied": False,
        "env_file": str(env_path),
        "salt_fingerprint_before": _short_hash(old_salt),
        "salt_fingerprint_after": _short_hash(new_salt),
        "salt_length_before": len(old_salt),
        "salt_length_after": len(new_salt),
        "token_hashes": {
            "before": before_samples,
            "after": after_samples,
            "changes": token_changes,
            "all_populated_samples_differ": True,
        },
        "identifier_hash_sha256_before": _short_hash(before_identifier),
        "identifier_hash_sha256_after": _short_hash(after_identifier),
        "identifier_hashes_differ": before_identifier != after_identifier,
    }
    if dry_run:
        report["dry_run"] = True
        return report
    backup_path = _backup_env(env_path, backup_dir, original)
    _write_env_atomic(env_path, new_content)
    report.update(
        {
            "applied": True,
            "dry_run": False,
            "backup_path": str(backup_path),
            "backup_mode": oct(backup_path.stat().st_mode & 0o777),
            "env_mode": oct(env_path.stat().st_mode & 0o777),
            "git_ignored": _git_ignored(env_path.parent, env_path.name),
        }
    )
    return report


def _git_ignored(root: Path, name: str) -> bool | None:
    import subprocess

    try:
        proc = subprocess.run(
            ["git", "check-ignore", "-q", name],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return proc.returncode == 0
    except Exception:  # noqa: BLE001
        return None


def _normalise_tokens(text: str) -> str:
    return TOKEN_RE.sub(lambda match: f"[{match.group(1)}_TOKEN]", text)


def _token_pairs(old_masked: str, new_masked: str) -> dict[str, str] | None:
    old_matches = list(TOKEN_RE.finditer(old_masked))
    new_matches = list(TOKEN_RE.finditer(new_masked))
    if len(old_matches) != len(new_matches):
        return None
    mapping: dict[str, str] = {}
    for old_match, new_match in zip(old_matches, new_matches, strict=True):
        if old_match.group(1) != new_match.group(1):
            return None
        mapping[old_match.group(0)] = new_match.group(0)
    return mapping


def _remask_chunks(
    session: Any,
    document: Any,
    *,
    salt: str,
    new_id: Any,
    sha256_bytes: Any,
    mask_text: Any,
    chunk_masked_text: Any,
) -> dict[str, Any]:
    from sqlalchemy import select

    from pvcfo.db.models import DocumentChunk

    raw_text = document.extracted_text or ""
    old_masked = document.extracted_text_masked or ""
    new_masked = mask_text(raw_text, salt).masked_text if raw_text else ""
    chunks = list(
        session.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.chunk_index)
        )
    )
    normalized_same = _normalise_tokens(old_masked) == _normalise_tokens(new_masked)
    mapping = _token_pairs(old_masked, new_masked) if normalized_same else None
    fallback = mapping is None
    updated_chunks = 0
    if fallback:
        for chunk in chunks:
            session.delete(chunk)
        session.flush()
        replacement = chunk_masked_text(new_masked, limit=700)
        for index, text in enumerate(replacement):
            session.add(
                DocumentChunk(
                    id=new_id(),
                    workspace_id=document.workspace_id,
                    document_id=document.id,
                    chunk_index=index,
                    page=None,
                    text_masked=text,
                    content_hash=sha256_bytes(text.encode("utf-8")),
                )
            )
        updated_chunks = len(replacement)
    else:
        for chunk in chunks:
            if mapping:
                chunk.text_masked = TOKEN_RE.sub(
                    lambda match: mapping.get(match.group(0), match.group(0)), chunk.text_masked
                )
            chunk.content_hash = sha256_bytes(chunk.text_masked.encode("utf-8"))
            updated_chunks += 1
    document.extracted_text_masked = new_masked
    return {
        "document_id": document.id,
        "chunks_before": len(chunks),
        "chunks_after": updated_chunks if fallback else len(chunks),
        "fallback_rechunked": fallback,
    }


def _update_identifier_hashes(session: Any, settings: Any, workspace_id: str) -> dict[str, Any]:
    from sqlalchemy import select

    from pvcfo.db.models import Account
    from pvcfo.masking.detectors import iban_fingerprint

    accounts_file = settings.synthetic_path / "accounts.json"
    if not accounts_file.is_file():
        return {"updated": 0, "unresolved": 0, "reason": "accounts.json missing"}
    accounts = json.loads(accounts_file.read_text(encoding="utf-8")).get("accounts") or []
    updated = 0
    unresolved = 0
    changed = []
    for account in session.scalars(
        select(Account).where(
            Account.workspace_id == workspace_id,
            Account.identifier_hash.is_not(None),
        )
    ):
        suffix = re.sub(r"\D", "", account.identifier_masked or "")[-4:]
        if not suffix:
            unresolved += 1
            continue
        candidates = [
            item
            for item in accounts
            if item.get("iban") and re.sub(r"\D", "", item["iban"])[-4:] == suffix
        ]
        matches = [
            item
            for item in candidates
            if item.get("kind") == account.kind and item.get("subtype") == account.subtype
        ]
        match_mode = "kind+subtype+suffix"
        if len(matches) != 1:
            matches = [item for item in candidates if item.get("kind") == account.kind]
            match_mode = "kind+suffix"
        if len(matches) != 1:
            matches = candidates
            match_mode = "suffix-only"
        if len(matches) != 1:
            unresolved += 1
            continue
        old_hash = str(account.identifier_hash)
        new_hash = iban_fingerprint(matches[0]["iban"], settings.masking_salt)
        if new_hash != old_hash:
            account.identifier_hash = new_hash
            updated += 1
            changed.append(
                {
                    "account_id": account.id,
                    "source_account_key": matches[0].get("account_key"),
                    "match_mode": match_mode,
                    "before_sha256": _short_hash(old_hash),
                    "after_sha256": _short_hash(new_hash),
                }
            )
    return {"updated": updated, "unresolved": unresolved, "changes": changed}


def reindex(workspace_id: str, *, previous_salt_fingerprint: str | None = None) -> dict[str, Any]:
    from sqlalchemy import func, select

    from pvcfo.audit.service import append_audit_event, verify_audit_chain
    from pvcfo.config import get_settings
    from pvcfo.core.canonical import new_id
    from pvcfo.db.models import (
        Account,
        AuditEvent,
        Document,
        DocumentChunk,
        ImportJob,
        OutboxEvent,
        Transaction,
    )
    from pvcfo.db.session import session_scope
    from pvcfo.ingestion.common import chunk_masked_text, sha256_bytes
    from pvcfo.masking.masking import mask_text
    from pvcfo.rag.index import RagIndex

    settings = get_settings()
    salt = settings.masking_salt
    result: dict[str, Any] = {
        "schema_version": "1.0",
        "release": RELEASE,
        "generated_at": datetime.now(UTC).isoformat(),
        "action": "masking_salt_workspace_reindex",
        "workspace_id": workspace_id,
        "salt_fingerprint": _short_hash(salt),
        "previous_salt_fingerprint": previous_salt_fingerprint,
        "documents_remasked": 0,
        "documents_fallback_rechunked": 0,
        "chunks_updated": 0,
        "identifier_hashes": {},
        "index": {},
        "audit": {},
    }
    with session_scope(settings) as session:
        before_audit = verify_audit_chain(session, workspace_id)
        before = {
            "documents": int(
                session.scalar(
                    select(func.count()).select_from(Document).where(Document.workspace_id == workspace_id)
                )
                or 0
            ),
            "chunks": int(
                session.scalar(
                    select(func.count())
                    .select_from(DocumentChunk)
                    .where(DocumentChunk.workspace_id == workspace_id)
                )
                or 0
            ),
            "accounts": int(
                session.scalar(
                    select(func.count()).select_from(Account).where(Account.workspace_id == workspace_id)
                )
                or 0
            ),
            "transactions": int(
                session.scalar(
                    select(func.count())
                    .select_from(Transaction)
                    .where(Transaction.workspace_id == workspace_id)
                )
                or 0
            ),
            "audit_events": int(
                session.scalar(
                    select(func.count()).select_from(AuditEvent).where(AuditEvent.workspace_id == workspace_id)
                )
                or 0
            ),
            "import_jobs": int(
                session.scalar(
                    select(func.count())
                    .select_from(ImportJob)
                    .where(ImportJob.workspace_id == workspace_id)
                )
                or 0
            ),
            "outbox_events": int(
                session.scalar(
                    select(func.count())
                    .select_from(OutboxEvent)
                    .where(OutboxEvent.workspace_id == workspace_id)
                )
                or 0
            ),
        }
        result["before"] = before
        result["audit"]["before"] = {
            "valid": before_audit.get("valid"),
            "event_count": before_audit.get("event_count"),
            "head_seq": before_audit.get("head_seq"),
            "head_hash_sha256": _short_hash(str(before_audit.get("head_hash") or "")),
            "reason": before_audit.get("reason"),
        }
        if not before_audit.get("valid"):
            raise RuntimeError(
                "audit chain is invalid before migration; refusing to append/rebuild"
            )
        documents = list(
            session.scalars(
                select(Document).where(Document.workspace_id == workspace_id).order_by(Document.id)
            )
        )
        for document in documents:
            summary = _remask_chunks(
                session,
                document,
                salt=salt,
                new_id=new_id,
                sha256_bytes=sha256_bytes,
                mask_text=mask_text,
                chunk_masked_text=chunk_masked_text,
            )
            result["documents_remasked"] += 1
            result["documents_fallback_rechunked"] += 1 if summary["fallback_rechunked"] else 0
            result["chunks_updated"] += summary["chunks_after"]
        result["identifier_hashes"] = _update_identifier_hashes(session, settings, workspace_id)
        after_counts = {
            "documents": int(
                session.scalar(
                    select(func.count()).select_from(Document).where(Document.workspace_id == workspace_id)
                )
                or 0
            ),
            "chunks": int(
                session.scalar(
                    select(func.count())
                    .select_from(DocumentChunk)
                    .where(DocumentChunk.workspace_id == workspace_id)
                )
                or 0
            ),
            "accounts": int(
                session.scalar(
                    select(func.count()).select_from(Account).where(Account.workspace_id == workspace_id)
                )
                or 0
            ),
            "transactions": int(
                session.scalar(
                    select(func.count())
                    .select_from(Transaction)
                    .where(Transaction.workspace_id == workspace_id)
                )
                or 0
            ),
        }
        result["after"] = after_counts
        # Rebuild the local index from the remasked authoritative rows.
        try:
            index = RagIndex(settings=settings)
            rebuilt = index.rebuild_index(
                session, workspace_id, recreate_collection=False, verify=True
            )
            result["index"] = {
                "status": "pass",
                "point_count": rebuilt.get("point_count"),
                "upserted": rebuilt.get("upserted"),
                "deleted": rebuilt.get("deleted"),
                "verified": rebuilt.get("verified"),
                "collection": rebuilt.get("collection"),
                "manifest_sha256": _short_hash(
                    json.dumps(rebuilt.get("manifest"), sort_keys=True, default=str)
                ),
            }
        except Exception as exc:  # noqa: BLE001 - report the failure as evidence
            result["index"] = {
                "status": "fail",
                "error": f"{type(exc).__name__}: {str(exc)[:300]}",
            }
        payload = {
            "action": "masking_salt_rotation_workspace_reindex",
            "salt_fingerprint": _short_hash(salt),
            "previous_salt_fingerprint": previous_salt_fingerprint,
            "documents_remasked": result["documents_remasked"],
            "documents_fallback_rechunked": result["documents_fallback_rechunked"],
            "chunks_updated": result["chunks_updated"],
            "identifier_hashes_updated": result["identifier_hashes"].get("updated", 0),
            "identifier_hashes_unresolved": result["identifier_hashes"].get("unresolved", 0),
            "index_status": result["index"].get("status"),
            "index_point_count": result["index"].get("point_count"),
            "index_verified": result["index"].get("verified"),
        }
        append_audit_event(
            session,
            workspace_id,
            "security.masking_salt_rotated",
            actor="operator",
            payload=payload,
        )
        session.flush()
        after_audit = verify_audit_chain(session, workspace_id)
        result["audit"]["after"] = {
            "valid": after_audit.get("valid"),
            "event_count": after_audit.get("event_count"),
            "head_seq": after_audit.get("head_seq"),
            "head_hash_sha256": _short_hash(str(after_audit.get("head_hash") or "")),
            "reason": after_audit.get("reason"),
            "appended_event_type": "security.masking_salt_rotated",
        }
        result["status"] = (
            "pass"
            if result["index"].get("status") == "pass"
            and after_audit.get("valid")
            and before_audit.get("valid")
            else "fail"
        )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    rotate_parser = subparsers.add_parser("rotate", help="rotate MASKING_SALT in the env file")
    rotate_parser.add_argument("--env-file", default=str(DEFAULT_ENV))
    rotate_parser.add_argument("--backup-dir", default=str(DEFAULT_BACKUP_DIR))
    rotate_parser.add_argument("--dry-run", action="store_true")
    rotate_parser.add_argument("--output", default="")
    reindex_parser = subparsers.add_parser(
        "reindex", help="remask documents/chunks, update identifier hashes, rebuild Qdrant, append audit"
    )
    reindex_parser.add_argument("--workspace-id", default="default")
    reindex_parser.add_argument("--previous-salt-fingerprint", default="")
    reindex_parser.add_argument("--output", default="")
    args = parser.parse_args(argv)

    if args.command == "rotate":
        result = rotate(
            Path(args.env_file),
            backup_dir=Path(args.backup_dir),
            dry_run=bool(args.dry_run),
        )
        code = 0
    else:
        result = reindex(
            args.workspace_id,
            previous_salt_fingerprint=args.previous_salt_fingerprint or None,
        )
        code = 0 if result.get("status") == "pass" else 1
    serialized = json.dumps(result, indent=2, sort_keys=True, default=str)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
