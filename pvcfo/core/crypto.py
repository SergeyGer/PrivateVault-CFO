"""Keyed pseudonyms, local encryption and credential helpers.

Design notes
------------
* Deterministic masking tokens are keyed pseudonyms: ``HMAC-SHA256(salt,
  type || value)`` encoded as uppercase base32.  They are stable across
  documents within a deployment (needed for RAG and stable evidence) and do not
  embed the raw value.
* Reversible values (account identifiers, token vault entries) are encrypted
  locally with Fernet.  The gateway never receives the key or the vault.
* Passwords configured through the environment are compared in constant time.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from collections.abc import Iterable

from cryptography.fernet import Fernet, InvalidToken

from pvcfo.core.errors import PVCError


class DecryptionError(PVCError):
    code = "DECRYPTION_FAILED"
    status_code = 500


def _fernet(secret: str) -> Fernet:
    if not secret:
        raise ValueError("Encryption secret is empty")
    key = base64.urlsafe_b64encode(hashlib.sha256(("pvcfo-enc:" + secret).encode("utf-8")).digest())
    return Fernet(key)


def encrypt_text(value: str, secret: str) -> str:
    return _fernet(secret).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_text(token: str, secret: str) -> str:
    try:
        return _fernet(secret).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
        raise DecryptionError("Stored encrypted value could not be decrypted") from exc


def keyed_hash(value: str, salt: str, *, domain: str = "id") -> str:
    """Hex HMAC used for equality matching without storing the raw value."""
    message = f"{domain}:{value}".encode()
    return hmac.new(("pvcfo-hash:" + salt).encode("utf-8"), message, hashlib.sha256).hexdigest()


def masking_token(entity_type: str, value: str, salt: str) -> str:
    """Deterministic, non-reversible pseudonym such as ``[IBAN_7KQ2M4XW]``."""
    entity = entity_type.strip().upper()
    digest = hmac.new(
        ("pvcfo-mask:" + salt).encode("utf-8"),
        f"{entity}:{value}".encode(),
        hashlib.sha256,
    ).digest()
    encoded = base64.b32encode(digest).decode("ascii").rstrip("=")
    return f"[{entity}_{encoded[:10]}]"


def verify_password(candidate: str, expected: str) -> bool:
    if not candidate or not expected:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def generate_secret(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def redact_secret(value: str, keep: int = 4) -> str:
    if not value:
        return ""
    if len(value) <= keep:
        return "***"
    return value[:keep] + "***"


def redact_headers(headers: dict[str, str], secret_values: Iterable[str] = ()) -> dict[str, str]:
    sensitive = {"authorization", "x-api-key", "api-key", "cookie", "set-cookie", "proxy-authorization"}
    redacted: dict[str, str] = {}
    for key, value in headers.items():
        lower = key.lower()
        if lower in sensitive:
            redacted[key] = "***REDACTED***"
            continue
        candidate = value
        for secret in secret_values:
            if secret:
                candidate = candidate.replace(secret, "***REDACTED***")
        redacted[key] = candidate
    return redacted
