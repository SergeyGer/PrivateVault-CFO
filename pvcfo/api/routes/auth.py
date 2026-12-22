"""Authentication routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from pvcfo.api import auth as auth_lib
from pvcfo.api.auth import (
    CSRF_COOKIE,
    clear_session_cookies,
    client_key,
    current_session_dict,
    issue_session,
    login_limiter,
    set_session_cookies,
)
from pvcfo.api.deps import app_settings, auth_context, auth_optional
from pvcfo.config import Settings
from pvcfo.core.errors import InvalidCredentialsError, RateLimitedError

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)


@router.get("/v1/auth/session")
async def session(request: Request, settings: Settings = Depends(app_settings)) -> dict:
    context = auth_optional(request, settings)
    csrf = request.cookies.get(CSRF_COOKIE) if context is not None and not context.is_service else None
    return current_session_dict(context, settings, csrf_token=csrf)


@router.post("/v1/auth/login")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(app_settings),
) -> dict:
    limiter = login_limiter(settings)
    if not limiter.check(client_key(request)):
        raise RateLimitedError("Too many login attempts; try again later", code="AUTH_RATE_LIMITED")
    if not auth_lib.authenticate_user(settings, payload.username, payload.password):
        # Generic error: do not distinguish unknown user from wrong password.
        raise InvalidCredentialsError("Invalid username or password")
    session_token, csrf = issue_session(settings, username=settings.ui_username)
    set_session_cookies(response, settings, session_token=session_token, csrf=csrf)
    auth_lib.parse_session(request, settings)
    # Build the same shape as the session endpoint, with the new token supplied.
    payload_dict = current_session_dict(
        auth_lib.AuthContext(
            username=settings.ui_username,
            actor="local-user",
            workspace_id=settings.workspace_id,
            is_service=False,
            csrf_hash=None,
        ),
        settings,
        csrf_token=csrf,
    )
    return payload_dict


@router.post("/v1/auth/logout")
async def logout(
    request: Request,
    response: Response,
    context=Depends(auth_context),
    settings: Settings = Depends(app_settings),
) -> dict:
    # Logout is cookie-bound and CSRF-protected unless called with a service token.
    from pvcfo.api.auth import require_csrf

    require_csrf(request, context)
    clear_session_cookies(response, settings)
    return {"authenticated": False}
