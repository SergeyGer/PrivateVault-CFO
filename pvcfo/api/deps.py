"""FastAPI dependencies: settings, database session, auth, CSRF and demo guards."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from pvcfo.api.auth import AuthContext, authenticate_request, require_csrf
from pvcfo.config import Settings
from pvcfo.core.errors import DemoRestrictedError
from pvcfo.db.session import get_sessionmaker


def app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_session(request: Request) -> Iterator[Session]:
    settings: Settings = request.app.state.settings
    factory = get_sessionmaker(settings)
    session = factory()
    try:
        yield session
    finally:
        session.close()


def auth_context(request: Request, settings: Settings = Depends(app_settings)) -> AuthContext:
    context = authenticate_request(request, settings, required=True)
    assert context is not None
    return context


def auth_optional(request: Request, settings: Settings = Depends(app_settings)) -> AuthContext | None:
    return authenticate_request(request, settings, required=False)


def auth_with_csrf(
    request: Request,
    context: AuthContext = Depends(auth_context),
) -> AuthContext:
    require_csrf(request, context)
    return context


def service_or_user(context: AuthContext = Depends(auth_context)) -> AuthContext:
    return context


def service_only(context: AuthContext = Depends(auth_context)) -> AuthContext:
    if not context.is_service:
        from pvcfo.core.errors import ForbiddenError

        raise ForbiddenError("This endpoint requires a service token", code="SERVICE_TOKEN_REQUIRED")
    return context


def not_demo(settings: Settings = Depends(app_settings)) -> None:
    if settings.demo_mode:
        raise DemoRestrictedError("This operation is disabled in the synthetic public demo")


def workspace_id(context: AuthContext = Depends(auth_context)) -> str:
    return context.workspace_id
