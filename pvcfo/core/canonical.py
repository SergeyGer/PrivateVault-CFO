"""Canonical serialization, hashing and signed short-lived tokens.

The gateway, compiler, audit chain and tests all rely on one canonical JSON
representation so that digests are stable across processes and SQLite /
PostgreSQL deployments.  Tokens are compact, HMAC-SHA256 signed, base64url
encoded JSON envelopes (not JWTs) with explicit ``iat``/``exp`` claims.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from pvcfo.core.errors import PVCError

_NAMESPACE = uuid.UUID("6f1e5f3a-6f4f-4f4f-9f0e-7b5a3c2d1e00")


class TokenError(PVCError):
    code = "TOKEN_INVALID"
    status_code = 401


def canonical_json(value: Any) -> str:
    """Deterministic JSON: sorted keys, compact separators, no NaN/Infinity."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_hex(canonical_json(value))


def hmac_sha256_hex(key: str | bytes, data: str | bytes) -> str:
    if isinstance(key, str):
        key = key.encode("utf-8")
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hmac.new(key, data, hashlib.sha256).hexdigest()


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    try:
        return base64.urlsafe_b64decode(text + padding)
    except Exception as exc:  # noqa: BLE001 - normalize all decode failures
        raise TokenError("Malformed token encoding") from exc


def sign_token(payload: dict[str, Any], secret: str, ttl_seconds: int, *, now: datetime | None = None) -> str:
    """Create a signed envelope.  The caller supplies stable business claims.

    ``jti`` is added when absent; ``iat``/``exp`` are always derived from the
    server clock (never from client input).
    """
    if not secret:
        raise TokenError("Signing secret is not configured")
    issued = now or datetime.now(UTC).replace(tzinfo=None)
    body = dict(payload)
    body.setdefault("jti", secrets.token_hex(16))
    body["iat"] = int(issued.replace(tzinfo=UTC).timestamp())
    body["exp"] = body["iat"] + int(ttl_seconds)
    encoded = b64url_encode(canonical_json(body).encode("utf-8"))
    signature = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{b64url_encode(signature)}"


def verify_token(
    token: str,
    secret: str,
    *,
    now: datetime | None = None,
    allow_expired: bool = False,
) -> dict[str, Any]:
    if not token or "." not in token or not secret:
        raise TokenError("Missing or malformed token")
    encoded, signature = token.rsplit(".", 1)
    expected = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
    try:
        provided = b64url_decode(signature)
    except TokenError as exc:
        raise TokenError("Malformed token signature") from exc
    if not hmac.compare_digest(expected, provided):
        raise TokenError("Invalid token signature")
    try:
        payload = json.loads(b64url_decode(encoded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise TokenError("Malformed token payload") from exc
    if not isinstance(payload, dict):
        raise TokenError("Malformed token payload")
    now_ts = int((now or datetime.now(UTC).replace(tzinfo=None)).replace(tzinfo=UTC).timestamp())
    exp = payload.get("exp")
    if not isinstance(exp, int):
        raise TokenError("Token is missing an expiry")
    if not allow_expired and now_ts >= exp:
        raise TokenError("Token expired", code="TOKEN_EXPIRED")
    return payload


def stable_uuid(*parts: str) -> str:
    """Deterministic UUIDv5 used for Qdrant point IDs and dedupe keys."""
    return str(uuid.uuid5(_NAMESPACE, "|".join(str(p) for p in parts)))


def new_id() -> str:
    return str(uuid.uuid4())


def new_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)
