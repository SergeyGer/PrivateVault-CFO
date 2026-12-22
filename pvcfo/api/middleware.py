"""HTTP middleware: security headers, body limits and request rate limiting."""

from __future__ import annotations

import hashlib
import json

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from pvcfo.api.auth import client_key, request_limiter

API_PREFIXES = ("/v1/", "/health/")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        csp = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        if request.url.path.startswith("/v1/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


class RequestGuardMiddleware(BaseHTTPMiddleware):
    """Reject oversized JSON bodies and apply the per-client rate limit."""

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        settings = request.app.state.settings
        path = request.url.path
        if path.startswith("/v1/"):
            key = client_key(request)
            auth_header = request.headers.get("authorization", "")
            if auth_header:
                key = "tok:" + hashlib.sha256(auth_header.encode("utf-8")).hexdigest()[:16]
            limiter = request_limiter(settings)
            if not limiter.check(key):
                body = json.dumps({"error": {"code": "RATE_LIMITED", "message": "Too many requests"}})
                return Response(
                    content=body,
                    status_code=429,
                    media_type="application/json",
                    headers={"Retry-After": "60"},
                )
            content_type = request.headers.get("content-type", "")
            try:
                length = int(request.headers.get("content-length") or 0)
            except ValueError:
                length = 0
            if "multipart/form-data" in content_type:
                # Generous transport cap for uploads; the endpoint enforces the
                # configured 20 MB file limit on the decoded file stream.
                cap = int(settings.import_max_mb * 1024 * 1024 * 1.35) + 65536
            else:
                cap = settings.request_max_bytes
            if length > cap:
                body = json.dumps(
                    {
                        "error": {
                            "code": "PAYLOAD_TOO_LARGE",
                            "message": "Request body exceeds the configured limit",
                        }
                    }
                )
                return Response(content=body, status_code=413, media_type="application/json")
        return await call_next(request)
