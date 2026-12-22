"""Shared pytest fixtures for isolated local runs.

Tests never touch the real ``data/`` database, Qdrant production collection or
real secrets.  The environment is overridden per test and the settings/engine
caches are reset before and after.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from pvcfo.api.auth import reset_limiters
from pvcfo.config import get_settings, reload_settings
from pvcfo.db.session import bootstrap_database, reset_engines, session_scope

DEFAULT_ENV = {
    "PVC_FO_PROFILE": "test",
    "PVC_FO_MODE": "local_only",
    "PVC_FO_HYBRID_ENABLED": "false",
    "PVC_FO_DEMO_MODE": "false",
    "PVC_FO_AS_OF_DATE": "2026-12-22",
    "PVC_FO_UI_USERNAME": "admin",
    "PVC_FO_UI_PASSWORD": "test-password-1",
    "PVC_FO_SESSION_SECRET": "test-session-secret",
    "PVC_FO_API_TOKEN": "test-service-token",
    "PVC_FO_CONSENT_SECRET": "test-consent-secret",
    "PVC_FO_GATEWAY_SERVICE_TOKEN": "test-gateway-token",
    "PVC_FO_MASKING_SALT": "test-masking-salt",
    "PVC_FO_WORKER_ENABLED": "false",
    "PVC_FO_CLOUD_PROVIDER": "mock",
    "PVC_FO_LIVE_CLOUD_ENABLED": "false",
    "PVC_FO_EMBEDDING_PROVIDER": "hashing",
    "PVC_FO_MARKET_PROVIDER": "fixture",
    "PVC_FO_LOCAL_LLM_PROVIDER": "none",
    "PVC_FO_QDRANT_COLLECTION": "pvcfo_test_chunks",
}


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch) -> Iterator[object]:
    """Override all security-sensitive settings and use a temp data dir."""
    for key, value in DEFAULT_ENV.items():
        monkeypatch.setenv(key, value)
    data_dir = tmp_path / "data"
    monkeypatch.setenv("PVC_FO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("PVC_FO_DATABASE_URL", f"sqlite:///{data_dir / 'pvcfo.db'}")
    monkeypatch.setenv("PVC_FO_GATEWAY_DATABASE_URL", f"sqlite:///{data_dir / 'gateway.db'}")
    monkeypatch.setenv("PVC_FO_MASKING_DATABASE_URL", f"sqlite:///{data_dir / 'masking.db'}")
    reset_engines()
    reset_limiters()
    reload_settings()
    yield tmp_path
    reset_engines()
    reset_limiters()
    reload_settings()


@pytest.fixture()
def settings(isolated_env):
    current = get_settings()
    bootstrap_database(current)
    return current


@pytest.fixture()
def db_session(settings):
    with session_scope(settings) as session:
        yield session


@pytest.fixture()
def app(settings):
    from pvcfo.api.app import create_app

    return create_app(settings)


@pytest.fixture()
def client(app):
    from fastapi.testclient import TestClient

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
