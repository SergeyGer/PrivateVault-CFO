"""Short-lived, digest-bound consent tokens (HMAC signed, not JWT)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import sign_token, verify_token
from pvcfo.core.errors import ConsentError


def issue_consent_token(claims: dict[str, Any], settings: Settings | None = None,
                        *, now: datetime | None = None) -> str:
    settings = settings or get_settings()
    payload = dict(claims)
    payload["typ"] = "consent"
    return sign_token(payload, settings.consent_secret, settings.consent_ttl_seconds, now=now)


def verify_consent_token(token: str, settings: Settings | None = None,
                         *, now: datetime | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    try:
        claims = verify_token(token, settings.consent_secret, now=now)
    except Exception as exc:  # noqa: BLE001 - normalize all token failures
        raise ConsentError("Consent token is invalid or expired", code="CONSENT_INVALID") from exc
    if claims.get("typ") != "consent":
        raise ConsentError("Consent token has the wrong type", code="CONSENT_INVALID")
    required = (
        "jti",
        "workspace_id",
        "policy_id",
        "policy_version",
        "policy_digest",
        "mode",
        "purpose",
        "destination_id",
        "intent",
        "dto_digest",
        "snapshot_digest",
    )
    missing = [key for key in required if not claims.get(key)]
    if missing:
        raise ConsentError("Consent token is missing required claims", details={"missing": missing})
    return claims
