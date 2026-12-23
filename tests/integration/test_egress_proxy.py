"""Integration tests for the stdlib allowlist egress proxy.

These tests start the proxy in-process on an ephemeral loopback port; they do
not require Docker or internet access.
"""

from __future__ import annotations

import importlib.util
import socket
import socketserver
import threading
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.integration

PROXY_PATH = Path(__file__).resolve().parents[2] / "infra" / "egress-proxy" / "proxy.py"


def _load_proxy() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pvcfo_egress_proxy_under_test", PROXY_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def proxy_module() -> ModuleType:
    return _load_proxy()


@contextmanager
def _serve_proxy(
    proxy_module: ModuleType,
    allowlist: list[str],
    *,
    source_allowlist: list[str] | None = None,
    allow_private_upstreams: bool = True,
):
    policy = proxy_module.EgressPolicy(
        allowlist,
        source_allowlist=source_allowlist or (),
        allow_private_upstreams=allow_private_upstreams,
    )
    server = proxy_module.build_server("127.0.0.1", 0, policy)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@contextmanager
def _echo_server():
    class _Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            while True:
                data = self.request.recv(4096)
                if not data:
                    return
                self.request.sendall(b"ECHO:" + data)

    class _Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    server = _Server(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@contextmanager
def _redirect_server(location: str = "https://example.com/"):
    class _Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            self.request.recv(8192)
            body = b"redirect"
            self.request.sendall(
                b"HTTP/1.1 302 Found\r\n"
                + f"Location: {location}\r\n".encode()
                + f"Content-Length: {len(body)}\r\n".encode()
                + b"Connection: close\r\n\r\n"
                + body
            )

    class _Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    server = _Server(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _read_headers(sock: socket.socket) -> bytes:
    buffer = b""
    while b"\r\n\r\n" not in buffer:
        chunk = sock.recv(4096)
        if not chunk:
            break
        buffer += chunk
    return buffer


def _status_line(raw_headers: bytes) -> str:
    return raw_headers.split(b"\r\n", 1)[0].decode("ascii", "replace")


def _connect(proxy_port: int, target: str) -> socket.socket:
    sock = socket.create_connection(("127.0.0.1", proxy_port), timeout=5)
    sock.sendall(
        f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\nProxy-Connection: keep-alive\r\n\r\n".encode()
    )
    return sock


def test_policy_normalization_and_ip_rules(proxy_module: ModuleType) -> None:
    policy = proxy_module.EgressPolicy(["API.DeepSeek.com ", "127.0.0.1", "*.example.org"])
    assert policy.is_allowed("api.deepseek.com", 443)
    assert policy.is_allowed("API.DEEPSEEK.COM.", 443)
    # IP literals need an exact allowlist entry.
    assert policy.is_allowed("127.0.0.1", 3128)
    assert not policy.is_allowed("127.0.0.2", 3128)
    assert not policy.is_allowed("8.8.8.8", 443)
    # Hostname wildcard only matches strict subdomains, never the apex.
    assert policy.is_allowed("a.example.org", 443)
    assert not policy.is_allowed("example.org", 443)
    assert not policy.is_allowed("api.deepseek.com.evil.example", 443)
    # Empty / malformed entries never match.
    assert not policy.is_allowed("", 443)
    assert not policy.is_allowed("api.deepseek.com", 0)


def test_health_endpoint_without_allowlist_entry(proxy_module: ModuleType) -> None:
    with _serve_proxy(proxy_module, ["api.deepseek.com"]) as port:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        sock.sendall(b"GET /healthz HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        raw = _read_headers(sock)
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            raw += chunk
        sock.close()
    assert _status_line(raw).startswith("HTTP/1.1 200")
    assert b'"status":"ok"' in raw


def test_connect_allowlisted_hostname_tunnels(proxy_module: ModuleType) -> None:
    with _echo_server() as echo_port, _serve_proxy(proxy_module, ["localhost"]) as proxy_port:
        sock = _connect(proxy_port, f"localhost:{echo_port}")
        headers = _read_headers(sock)
        assert _status_line(headers).startswith("HTTP/1.1 200"), headers
        sock.sendall(b"ping")
        echoed = sock.recv(4096)
        sock.close()
    assert echoed == b"ECHO:ping"


def test_connect_non_allowlisted_host_denied(proxy_module: ModuleType) -> None:
    with _serve_proxy(proxy_module, ["api.deepseek.com"]) as proxy_port:
        sock = _connect(proxy_port, "evil.example:443")
        headers = _read_headers(sock)
        sock.close()
    assert _status_line(headers).startswith("HTTP/1.1 403")


def test_connect_ip_literal_denied_unless_allowlisted(proxy_module: ModuleType) -> None:
    with _echo_server() as echo_port, _serve_proxy(proxy_module, ["localhost"]) as proxy_port:
        sock = _connect(proxy_port, f"127.0.0.1:{echo_port}")
        headers = _read_headers(sock)
        sock.close()
    assert _status_line(headers).startswith("HTTP/1.1 403")


def test_connect_explicitly_allowlisted_ip_literal_tunnels(proxy_module: ModuleType) -> None:
    with _echo_server() as echo_port, _serve_proxy(proxy_module, ["127.0.0.1"]) as proxy_port:
        sock = _connect(proxy_port, f"127.0.0.1:{echo_port}")
        headers = _read_headers(sock)
        assert _status_line(headers).startswith("HTTP/1.1 200"), headers
        sock.sendall(b"hello")
        echoed = sock.recv(4096)
        sock.close()
    assert echoed == b"ECHO:hello"


def test_plain_http_forwarding_is_refused(proxy_module: ModuleType) -> None:
    with _serve_proxy(proxy_module, ["api.deepseek.com"]) as proxy_port:
        sock = socket.create_connection(("127.0.0.1", proxy_port), timeout=5)
        sock.sendall(
            b"GET http://api.deepseek.com/v1/chat/completions HTTP/1.1\r\n"
            b"Host: api.deepseek.com\r\nConnection: close\r\n\r\n"
        )
        headers = _read_headers(sock)
        sock.close()
    assert _status_line(headers).startswith("HTTP/1.1 403")


def test_parse_authority_handles_ipv6_and_invalid_targets(proxy_module: ModuleType) -> None:
    parse = proxy_module.parse_authority
    assert parse("api.deepseek.com:443") == ("api.deepseek.com", 443)
    assert parse("api.deepseek.com") == ("api.deepseek.com", 443)
    assert parse("[2001:db8::1]:8443") == ("2001:db8::1", 8443)
    assert parse("[2001:db8::1]") == ("2001:db8::1", 443)
    for bad in ("", "host:notaport", "host:99999", "2001:db8::1", "bad/host:443"):
        with pytest.raises(ValueError):
            parse(bad)


def test_policy_from_env_default_and_override(proxy_module: ModuleType, monkeypatch) -> None:
    monkeypatch.delenv("PVC_FO_EGRESS_ALLOWLIST", raising=False)
    monkeypatch.delenv("PVC_FO_EGRESS_ALLOWLIST_EXTRA", raising=False)
    assert proxy_module.policy_from_env().allowlist == (
        "api.deepseek.com",
        "openrouter.ai",
        "www.ecb.europa.eu",
    )
    monkeypatch.setenv("PVC_FO_EGRESS_ALLOWLIST", "api.deepseek.com, localhost ,")
    monkeypatch.setenv("PVC_FO_EGRESS_ALLOWLIST_EXTRA", "")
    assert proxy_module.policy_from_env().allowlist == ("api.deepseek.com", "localhost")
    monkeypatch.setenv("PVC_FO_EGRESS_ALLOWLIST", "")
    assert proxy_module.policy_from_env().allowlist == ()


def test_private_upstream_resolution_is_denied_by_default(proxy_module: ModuleType) -> None:
    with _echo_server() as echo_port, _serve_proxy(
        proxy_module, ["localhost"], allow_private_upstreams=False
    ) as proxy_port:
        sock = _connect(proxy_port, f"localhost:{echo_port}")
        headers = _read_headers(sock)
        sock.close()
    assert _status_line(headers).startswith("HTTP/1.1 403")


def test_source_allowlist_blocks_other_sources(proxy_module: ModuleType) -> None:
    with _echo_server() as echo_port, _serve_proxy(
        proxy_module,
        ["localhost"],
        source_allowlist=["not-this-container"],
    ) as proxy_port:
        sock = _connect(proxy_port, f"localhost:{echo_port}")
        headers = _read_headers(sock)
        sock.close()
    assert _status_line(headers).startswith("HTTP/1.1 403")


def test_source_allowlist_cidr_and_reverse_dns(proxy_module: ModuleType, monkeypatch) -> None:
    cidr_policy = proxy_module.EgressPolicy(["api.deepseek.com"], source_allowlist=["172.18.0.0/16"])
    assert cidr_policy.source_is_allowed("172.18.0.5")
    assert not cidr_policy.source_is_allowed("172.19.0.5")

    names = {
        "172.18.0.5": "pvcfo-privacy-gateway.privatevault-cfo_pvcfo-net",
        "172.18.0.9": "pvcfo-api.privatevault-cfo_pvcfo-net",
    }
    monkeypatch.setattr(
        proxy_module.socket,
        "gethostbyaddr",
        lambda address: (names[address], [], [address]),
    )
    dns_policy = proxy_module.EgressPolicy(
        ["api.deepseek.com"], source_allowlist=["pvcfo-privacy-gateway"]
    )
    assert dns_policy.source_is_allowed("172.18.0.5")
    assert not dns_policy.source_is_allowed("172.18.0.9")

    def _unresolved(address: str):
        raise OSError("no reverse name")

    monkeypatch.setattr(proxy_module.socket, "gethostbyaddr", _unresolved)
    assert not dns_policy.source_is_allowed("172.18.0.9")
    assert proxy_module.EgressPolicy(["api.deepseek.com"]).source_is_allowed("172.18.0.9")


def test_redirect_to_non_allowlisted_host_is_denied(proxy_module: ModuleType) -> None:
    with _redirect_server() as redirect_port, _serve_proxy(
        proxy_module, ["localhost"]
    ) as proxy_port:
        sock = _connect(proxy_port, f"localhost:{redirect_port}")
        headers = _read_headers(sock)
        assert _status_line(headers).startswith("HTTP/1.1 200")
        sock.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        response = _read_headers(sock)
        sock.close()
        assert _status_line(response).startswith("HTTP/1.1 302")
        assert b"Location: https://example.com/" in response

        follow = _connect(proxy_port, "example.com:443")
        follow_headers = _read_headers(follow)
        follow.close()
    assert _status_line(follow_headers).startswith("HTTP/1.1 403")


def test_policy_from_env_extra_and_source_settings(proxy_module: ModuleType, monkeypatch) -> None:
    monkeypatch.setenv("PVC_FO_EGRESS_ALLOWLIST", "api.deepseek.com")
    monkeypatch.setenv("PVC_FO_EGRESS_ALLOWLIST_EXTRA", "openrouter.ai,www.ecb.europa.eu")
    monkeypatch.setenv("PVC_FO_EGRESS_SOURCE_ALLOWLIST", "10.0.0.0/8,pvcfo-api")
    monkeypatch.setenv("PVC_FO_EGRESS_ALLOW_PRIVATE_UPSTREAMS", "true")
    policy = proxy_module.policy_from_env()
    assert policy.is_allowed("api.deepseek.com", 443)
    assert policy.is_allowed("openrouter.ai", 443)
    assert policy.is_allowed("www.ecb.europa.eu", 443)
    assert not policy.is_allowed("example.com", 443)
    assert policy.allow_private_upstreams is True
    assert policy.source_restricted


def test_cli_check_supports_multiple_targets(proxy_module: ModuleType, capsys) -> None:
    code = proxy_module.main(
        [
            "--allowlist",
            "api.deepseek.com",
            "--check",
            "api.deepseek.com:443",
            "--check",
            "example.com:443",
        ]
    )
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert code == 3
    assert len(lines) == 2
    assert '"allowed": true' in lines[0]
    assert '"allowed": false' in lines[1]
