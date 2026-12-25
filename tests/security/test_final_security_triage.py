"""Regression tests for the final v1.0.0 security triage fixes.

* bootstrap_n8n persists local n8n credentials by design; secret-bearing files
  must be created owner-only (0600) before content is written, and neither the
  API key nor the key label is echoed to stdout.
* the egress probe must explicitly require TLS >= 1.2 with certificate and
  hostname verification.
"""

from __future__ import annotations

import importlib.util
import stat
from pathlib import Path

from scripts import bootstrap_n8n

ROOT = Path(__file__).resolve().parents[2]


def _load_probe():
    path = ROOT / "infra/egress-proxy/probe.py"
    spec = importlib.util.spec_from_file_location("egress_probe", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_update_env_file_creates_private_file(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    bootstrap_n8n.update_env_file(env_path, "N8N_API_KEY", "synthetic-value")
    assert env_path.read_text(encoding="utf-8").strip() == "N8N_API_KEY=synthetic-value"
    assert stat.S_IMODE(env_path.stat().st_mode) == 0o600
    assert not (tmp_path / ".env.tmp").exists()


class _FakeResponse:
    status = 201

    def __init__(self, key: str) -> None:
        self._key = key

    def json(self) -> dict:
        return {"data": {"rawApiKey": self._key}}


def test_create_api_key_is_private_and_not_logged(tmp_path: Path, monkeypatch, capsys) -> None:
    key = "n8n-test-local-api-key-value"
    env_path = tmp_path / ".env"
    key_file = tmp_path / "keys" / "n8n_api_key"
    monkeypatch.setattr(
        bootstrap_n8n, "http_request", lambda *args, **kwargs: _FakeResponse(key)
    )
    returned = bootstrap_n8n._create_api_key(
        "http://127.0.0.1:5678", "n8n-auth=test", key_file, env_path
    )
    assert returned == key
    assert key_file.read_text(encoding="utf-8") == key
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    assert "N8N_API_KEY=" + key in env_path.read_text(encoding="utf-8")
    captured = capsys.readouterr().out
    assert key not in captured
    assert "owner-only permissions" in captured


def test_probe_https_context_requires_modern_tls() -> None:
    import ssl

    probe = _load_probe()
    context = probe._https_context()
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
