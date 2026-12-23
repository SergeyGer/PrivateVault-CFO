"""Session authentication, CSRF and service-token helpers.

Browser sessions use an HMAC-signed, HttpOnly cookie plus a double-submit CSRF
cookie bound to the session.  Automation uses a static bearer service token.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import Request, Response

from pvcfo.config import Settings
from pvcfo.core.canonical import new_token, sha256_hex, sign_token, verify_token
from pvcfo.core.crypto import verify_password
from pvcfo.core.errors import AuthError, CSRFError
from pvcfo.core.timeutil import utcnow
from pvcfo.privacy.policy import effective_provider, provider_label

SESSION_COOKIE = "pvcfo_session"
CSRF_COOKIE = "pvcfo_csrf"
CSRF_HEADER = "X-CSRF-Token"


@dataclass(frozen=True)
class AuthContext:
    username: str
    actor: str
    workspace_id: str
    is_service: bool
    csrf_hash: str | None = None


class SlidingWindowLimiter:
    """Small in-process sliding-window limiter (single API process)."""

    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = limit
        self.window = window_seconds
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, *, limit: int | None = None, cost: int = 1) -> bool:
        cap = self.limit if limit is None else limit
        now = time.monotonic()
        with self._lock:
            bucket = self._events.setdefault(key, deque())
            cutoff = now - self.window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) + cost > cap:
                return False
            bucket.extend([now] * cost)
            # Opportunistic cleanup so a demo cannot grow memory unboundedly.
            if len(self._events) > 2048:
                stale = [k for k, v in self._events.items() if not v or v[-1] <= cutoff]
                for k in stale[:1024]:
                    self._events.pop(k, None)
            return True

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


_login_limiter = SlidingWindowLimiter(limit=10)
# keyed by (limit, window) for request-level limiting
_request_limiters: dict[int, SlidingWindowLimiter] = {}


def login_limiter(settings: Settings) -> SlidingWindowLimiter:
    # Tests may change the limit between app instances; key by effective limit.
    limiter = _login_limiter
    limiter.limit = settings.login_rate_limit_per_minute
    return limiter


def request_limiter(settings: Settings) -> SlidingWindowLimiter:
    limit = settings.demo_rate_limit_per_minute if settings.demo_mode else settings.rate_limit_per_minute
    limiter = _request_limiters.get(limit)
    if limiter is None:
        limiter = SlidingWindowLimiter(limit=limit)
        _request_limiters[limit] = limiter
    return limiter


def reset_limiters() -> None:
    _login_limiter.reset()
    for limiter in _request_limiters.values():
        limiter.reset()


def client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _extract_bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    token = request.headers.get("x-service-token")
    if token:
        return token.strip()
    return None


def parse_session(request: Request, settings: Settings) -> AuthContext | None:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        return None
    try:
        claims = verify_token(raw, settings.session_secret)
    except Exception:  # noqa: BLE001 - any invalid cookie means anonymous
        return None
    if claims.get("typ") != "session":
        return None
    username = str(claims.get("username") or "")
    workspace_id = str(claims.get("workspace_id") or settings.workspace_id)
    if not username or workspace_id != settings.workspace_id:
        return None
    return AuthContext(
        username=username,
        actor=str(claims.get("actor") or "local-user"),
        workspace_id=workspace_id,
        is_service=False,
        csrf_hash=claims.get("csrf_hash"),
    )


def authenticate_request(request: Request, settings: Settings, *, required: bool = True) -> AuthContext | None:
    bearer = _extract_bearer(request)
    if bearer is not None:
        if verify_password(bearer, settings.api_token):
            return AuthContext(
                username="service",
                actor="service",
                workspace_id=settings.workspace_id,
                is_service=True,
            )
        if required:
            raise AuthError("Invalid service token", code="AUTH_INVALID")
        return None
    context = parse_session(request, settings)
    if context is not None:
        return context
    if required:
        raise AuthError("Authentication is required", code="AUTH_REQUIRED")
    return None


def require_csrf(request: Request, context: AuthContext) -> None:
    if context.is_service:
        return
    header = request.headers.get(CSRF_HEADER)
    cookie = request.cookies.get(CSRF_COOKIE)
    if not header or not cookie or not context.csrf_hash:
        raise CSRFError("CSRF token is missing")
    if not (header == cookie and sha256_hex(header) == context.csrf_hash):
        raise CSRFError("CSRF token is invalid")


def issue_session(
    settings: Settings,
    *,
    username: str,
    actor: str = "local-user",
    now: datetime | None = None,
) -> tuple[str, str]:
    csrf = new_token(24)
    token = sign_token(
        {
            "typ": "session",
            "username": username,
            "actor": actor,
            "workspace_id": settings.workspace_id,
            "csrf_hash": sha256_hex(csrf),
        },
        settings.session_secret,
        settings.session_ttl_minutes * 60,
        now=now,
    )
    return token, csrf


def set_session_cookies(response: Response, settings: Settings, *, session_token: str, csrf: str) -> None:
    max_age = settings.session_ttl_minutes * 60
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=settings.cookie_secure, samesite="lax")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=settings.cookie_secure, samesite="lax")


def authenticate_user(settings: Settings, username: str, password: str) -> bool:
    return verify_password(username, settings.ui_username) and verify_password(password, settings.ui_password)


def _provider_is_live(settings: Settings) -> bool:
    """Whether a real cloud provider destination is selected (key gated by gateway)."""
    return effective_provider(settings) != "mock"


def _provider_label(settings: Settings) -> str:
    return provider_label(settings)


def current_session_dict(
    context: AuthContext | None, settings: Settings, *, csrf_token: str | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "authenticated": context is not None,
        "profile": settings.profile,
        "mode": settings.mode,
        "effective_mode": settings.effective_mode,
        "hybrid_enabled": settings.hybrid_enabled,
        "live_cloud_enabled": _provider_is_live(settings),
        "cloud_provider": settings.cloud_provider,
        "provider_label": _provider_label(settings),
        "demo_mode": settings.demo_mode,
        "as_of": settings.as_of.isoformat(),
        "server_time": utcnow().isoformat() + "Z",
    }
    if context is not None:
        payload.update(
            {
                "user": {"username": context.username if not context.is_service else "service", "actor": context.actor},
                "workspace": {
                    "id": context.workspace_id,
                    "name": settings.workspace_name,
                    "base_currency": settings.base_currency,
                    "risk_profile": settings.risk_profile,
                    "synthetic_data": True,
                    "is_demo": settings.demo_mode,
                },
                "csrf_token": csrf_token,
            }
        )
    return payload

