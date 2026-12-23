"""Egress-policy and market-adapter active-path tests.

The live Docker suite is opt-in (``PVC_FO_RUN_ACTIVE_EGRESS=1``) because it
executes network probes from the running Compose network namespaces.  The
remaining tests are deterministic and require no Docker or external network.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from pvcfo.core.errors import MarketDataError
from pvcfo.market import service as market_service

pytestmark = pytest.mark.integration


def test_default_market_provider_is_fixture(settings) -> None:
    assert settings.market_provider == "fixture"


def test_ecb_refresh_requires_explicit_market_proxy(settings, db_session) -> None:
    hybrid = settings.model_copy(
        update={"profile": "hybrid", "market_provider": "ecb", "market_proxy_url": ""}
    )
    with pytest.raises(MarketDataError, match="PVC_FO_MARKET_PROXY_URL"):
        market_service.refresh_public_market_data(
            db_session, provider="ecb", settings=hybrid
        )


def test_ecb_refresh_uses_allowlisted_proxy_and_disables_ambient_env(
    settings, db_session, monkeypatch
) -> None:
    hybrid = settings.model_copy(
        update={
            "profile": "hybrid",
            "market_provider": "ecb",
            "market_proxy_url": "http://egress-proxy:3128",
        }
    )
    seen: dict[str, object] = {}

    class FakeClient:
        def __init__(self, **kwargs: object) -> None:
            seen.update(kwargs)

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def get(self, url: str, headers: dict[str, str]):
            raise RuntimeError("network disabled in unit test")

    monkeypatch.setattr(market_service.httpx, "Client", FakeClient)
    with pytest.raises(MarketDataError):
        market_service.refresh_public_market_data(
            db_session, provider="ecb", settings=hybrid
        )
    assert seen["proxy"] == "http://egress-proxy:3128"
    assert seen["trust_env"] is False
    assert seen["follow_redirects"] is False


def test_market_proxy_env_is_read(monkeypatch) -> None:
    from pvcfo.config import get_settings, reload_settings

    monkeypatch.setenv("PVC_FO_MARKET_PROXY_URL", "http://egress-proxy:3128")
    reload_settings()
    try:
        assert get_settings().market_proxy_url == "http://egress-proxy:3128"
    finally:
        reload_settings()


@pytest.mark.skipif(
    os.environ.get("PVC_FO_RUN_ACTIVE_EGRESS") != "1",
    reason="set PVC_FO_RUN_ACTIVE_EGRESS=1 with a running Compose stack",
)
def test_active_egress_suite_passes_against_live_stack() -> None:
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    proc = subprocess.run(
        [sys.executable, "scripts/active_egress_tests.py", "--json"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    payload = json.loads(proc.stdout or "{}")
    assert payload.get("checks"), proc.stderr
    assert payload["summary"]["fail"] == 0, [
        check for check in payload["checks"] if check["status"] == "FAIL"
    ]
