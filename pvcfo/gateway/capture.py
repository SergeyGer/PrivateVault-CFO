"""Outbound capture storage (actual serialized provider body + fixed headers).

Captures are written to ``settings.capture_path/<run_id>.json`` with a TTL
(default 24h).  Authorization and any other sensitive header values are
redacted before the file is written; the raw provider body (which contains
only the fixed template and the approved DTO) is preserved byte-for-byte.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pvcfo.config import Settings
from pvcfo.core.canonical import sha256_hex, sha256_json
from pvcfo.core.crypto import redact_headers
from pvcfo.gateway.clock import iso_utc, to_naive_utc
from pvcfo.gateway.validation import JSONReject, parse_json_strict


class CaptureError(OSError):
    """Capture could not be written or read safely."""


def capture_file(settings: Settings, run_id: str) -> Path:
    base = settings.capture_path
    candidate = (base / f"{run_id}.json").resolve()
    base_resolved = base.resolve()
    if candidate.parent != base_resolved:
        raise CaptureError("Unsafe capture path")
    return candidate


def compute_capture_digest(*, method: str, url: str, headers: dict[str, str], body_raw: str) -> str:
    return sha256_json({"method": method, "url": url, "headers": headers, "body_raw": body_raw})


def write_capture(
    settings: Settings,
    *,
    run_id: str,
    method: str,
    url: str,
    headers: dict[str, str],
    body_text: str,
    now: datetime,
    ttl_seconds: int,
    secret_values: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Write the exact outbound body and redacted headers; return metadata."""
    timestamp = to_naive_utc(now)
    expires = timestamp + timedelta(seconds=int(ttl_seconds))
    redacted = redact_headers(dict(headers), [value for value in secret_values if value])
    # Authorization is always redacted regardless of the actual credential.
    for key in list(redacted.keys()):
        if key.lower() in {"authorization", "x-api-key", "api-key", "cookie"}:
            redacted[key] = "***REDACTED***"
    try:
        parsed_body = parse_json_strict(body_text)
    except JSONReject as exc:
        raise CaptureError("Capture body is not valid JSON") from exc
    body_sha256 = sha256_hex(body_text)
    capture_digest = compute_capture_digest(
        method=method, url=url, headers=redacted, body_raw=body_text
    )
    content = {
        "run_id": run_id,
        "method": method,
        "url": url,
        "headers": redacted,
        "body": parsed_body,
        "body_raw": body_text,
        "body_sha256": body_sha256,
        "capture_digest": capture_digest,
        "requested_at": iso_utc(timestamp),
        "expires_at": iso_utc(expires),
    }
    path = capture_file(settings, run_id)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=f".{run_id}.", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(content, handle, ensure_ascii=False, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
        except Exception:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
            raise
    except OSError as exc:
        raise CaptureError("Capture could not be written") from exc
    return {
        "capture_digest": capture_digest,
        "capture_expires_at": expires,
        "body_sha256": body_sha256,
        "requested_at": timestamp,
        "expires_at": expires,
    }


def delete_capture(settings: Settings, run_id: str) -> None:
    with contextlib.suppress(OSError, CaptureError):
        capture_file(settings, run_id).unlink(missing_ok=True)


def read_capture(
    settings: Settings,
    run_id: str,
    *,
    now: datetime,
    expires_at: datetime | None = None,
) -> tuple[dict[str, Any], bool]:
    """Return ``(capture_view, capture_expired)``, cleaning expired files."""
    timestamp = to_naive_utc(now)
    path = capture_file(settings, run_id)
    if expires_at is not None and timestamp >= to_naive_utc(expires_at):
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
        return {"available": False, "reason": "capture_expired"}, True
    if not path.is_file():
        return {"available": False, "reason": "capture_missing"}, False
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"available": False, "reason": "capture_unreadable"}, False
    if not isinstance(content, dict):
        return {"available": False, "reason": "capture_unreadable"}, False
    stored_expiry = content.get("expires_at")
    if isinstance(stored_expiry, str):
        try:
            from pvcfo.core.timeutil import utcfromiso

            if timestamp >= utcfromiso(stored_expiry):
                with contextlib.suppress(OSError):
                    path.unlink(missing_ok=True)
                return {"available": False, "reason": "capture_expired"}, True
        except ValueError:
            pass
    method = content.get("method")
    url = content.get("url")
    headers = content.get("headers")
    body_raw = content.get("body_raw")
    body = content.get("body")
    stored_digest = content.get("capture_digest")
    if not isinstance(method, str) or not isinstance(url, str) or not isinstance(headers, dict):
        return {"available": False, "reason": "capture_unreadable"}, False
    if not isinstance(body_raw, str):
        return {"available": False, "reason": "capture_unreadable"}, False
    computed_digest = compute_capture_digest(
        method=method, url=url, headers=headers, body_raw=body_raw
    )
    if isinstance(stored_digest, str) and stored_digest != computed_digest:
        return {"available": False, "reason": "capture_unreadable"}, False
    view = {
        "available": True,
        "requested_at": content.get("requested_at"),
        "expires_at": content.get("expires_at"),
        "method": method,
        "url": url,
        "headers": headers,
        "body": body,
        "body_raw": body_raw,
        "body_sha256": content.get("body_sha256") or sha256_hex(body_raw),
        "capture_digest": stored_digest or computed_digest,
    }
    return view, False
