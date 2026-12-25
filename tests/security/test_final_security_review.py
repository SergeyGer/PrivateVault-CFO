"""Release-finalization security review regressions.

Covers the four reviewed CodeQL findings:
* video review range-server path handling (allowlist; no traversal);
* DEV-ONLY mock API no longer logs the login password;
* masking detector canary/account regexes stay linear-time on untrusted text;
* dev static-check failure output redacts provider-token-shaped values.
"""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

from scripts import dev_static_checks
from scripts.dev_static_checks import SECRET_PATTERNS, redact_secret_values

ROOT = Path(__file__).resolve().parents[2]


def _load_range_server():
    path = ROOT / "evidence/v1.0.0-rc.4/video/range-server.py"
    spec = importlib.util.spec_from_file_location("rc4_range_server", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_range_server_allowlist_rejects_traversal() -> None:
    server = _load_range_server()
    assert server.resolve_request_path("/") is not None
    assert server.resolve_request_path("/index.html") is not None
    assert server.resolve_request_path("/privatevault-cfo-60s.mp4") is not None
    for bad in (
        "/../README.md",
        "/..%2fREADME.md",
        "/%2e%2e/README.md",
        "/privatevault/../../pyproject.toml",
        "/README.md",
        "/etc/passwd",
        "/evidence/v1.0.0-rc.4/security/openrouter_privacy.json",
        "//etc/passwd",
        "/index.html/../../pyproject.toml",
        "/privatevault-cfo-60s.mp4\x00.txt",
    ):
        assert server.resolve_request_path(bad) is None, bad


def test_mock_api_does_not_log_login_password() -> None:
    source = (ROOT / "apps/web/mock/mock-api.mjs").read_text(encoding="utf-8")
    log_lines = [line for line in source.splitlines() if "console.log(" in line]
    assert any("[mock] login configured" in line for line in log_lines)
    # No process-environment-derived value is interpolated into startup logs.
    assert not any("${" in line for line in log_lines)
    # The mock is DEV-ONLY and not part of the production web bundle/server.
    assert "DEV-ONLY MOCK API" in source
    assert "never shipped in the build" in source


def test_detector_canary_and_account_checks_are_linear() -> None:
    from pvcfo.masking import detectors

    # Canary pattern: bounded, unambiguous, matches normal markers.
    assert detectors._CANARY_RE.fullmatch("CANARY-PII-P09-01")
    assert not detectors._CANARY_RE.search("xCANARY-PII-P09-01y")
    adversarial = "CANARY-PII-" + ("A-" * 20000) + "!"
    started = time.perf_counter()
    matches = list(detectors._CANARY_RE.finditer(adversarial))
    assert matches
    assert time.perf_counter() - started < 1.0

    # Account negative-label helper replaces the polynomial regex.
    assert detectors._account_negative_label("Invoice no. ") is True
    assert detectors._account_negative_label("account reference: ") is True
    assert detectors._account_negative_label("amount: ") is True
    assert detectors._account_negative_label("hello world ") is False
    assert detectors._account_negative_label("x" * 48) is False
    started = time.perf_counter()
    for _ in range(2000):
        detectors._account_negative_label(("invoice no. " * 20)[:48])
    assert time.perf_counter() - started < 1.0


def test_dev_static_failure_output_redacts_tokens(capsys) -> None:
    token = "sk-" + "or-v1-" + ("A" * 24)
    message = f"possible secret in line {token}"
    assert token not in redact_secret_values(message)
    assert "[REDACTED]" in redact_secret_values(message)
    result = dev_static_checks.CheckResult()
    result.fail(message)
    captured = capsys.readouterr().out
    assert token not in captured
    assert "[REDACTED]" in captured
    assert any(pattern.search(token) for label, pattern in SECRET_PATTERNS if label == "provider API key")
