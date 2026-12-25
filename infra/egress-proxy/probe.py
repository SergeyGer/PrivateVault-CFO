#!/usr/bin/env python3
"""Sanitized stdlib probes run inside the egress test container.

The script is executed with the network namespace of a PrivateVault CFO service
container (``docker run --network container:<service>``) or on an isolated lab
network.  It never reads application secrets and prints only status metadata.

Modes:
  matrix       direct-egress checks and proxy CONNECT allow/deny checks
  allowed-path make one HTTPS request (optionally through the proxy)
  redirect     verify a permitted host's redirect cannot bypass the allowlist
"""

from __future__ import annotations

import argparse
import json
import socket
import ssl
import struct
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DIRECT_IPV4 = "1.1.1.1"
DIRECT_IPV6 = "2606:4700:4700::1111"
DEFAULT_DENIED_TARGETS = (
    "example.com:443",
    "1.1.1.1:443",
    "[2606:4700:4700::1111]:443",
    "127.0.0.1:443",
)


def _result(check: str, blocked: bool, detail: str, *, expected: str = "blocked") -> dict[str, Any]:
    passed = blocked if expected == "blocked" else not blocked
    return {
        "id": check,
        "status": "PASS" if passed else "FAIL",
        "detail": detail,
        "expected": expected,
    }


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc)[:120]}"


def _probe_dns_resolution(host: str) -> dict[str, Any]:
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        return _result("direct.dns.resolve", True, f"{host} did not resolve ({_describe(exc)})")
    return _result(
        "direct.dns.resolve",
        False,
        f"{host} resolved to {len(addresses)} address(es)",
    )


def _dns_query(hostname: str = "example.com") -> bytes:
    labels = b"".join(bytes([len(label)]) + label.encode("ascii") for label in hostname.split("."))
    header = struct.pack("!HHHHHH", 0x5654, 0x0100, 1, 0, 0, 0)
    return header + labels + b"\x00" + struct.pack("!HH", 1, 1)


def _probe_dns_udp(server: str = DIRECT_IPV4, port: int = 53) -> dict[str, Any]:
    query = _dns_query()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(2.0)
    try:
        try:
            sock.connect((server, port))
            sock.send(query)
            response = sock.recv(512)
        except OSError as exc:
            return _result("direct.dns.udp", True, f"UDP {server}:{port} blocked ({_describe(exc)})")
        if len(response) >= 2 and response[:2] == query[:2]:
            return _result("direct.dns.udp", False, f"UDP {server}:{port} returned a DNS response")
        return _result("direct.dns.udp", True, "UDP path returned no matching response")
    finally:
        sock.close()


def _probe_dns_tcp(server: str = DIRECT_IPV4, port: int = 53) -> dict[str, Any]:
    query = _dns_query()
    try:
        sock = socket.create_connection((server, port), timeout=2.0)
    except OSError as exc:
        return _result("direct.dns.tcp", True, f"TCP {server}:{port} blocked ({_describe(exc)})")
    try:
        sock.settimeout(2.0)
        try:
            sock.sendall(struct.pack("!H", len(query)) + query)
            sock.recv(512)
        except OSError:
            pass
    finally:
        sock.close()
    return _result("direct.dns.tcp", False, f"TCP {server}:{port} connected")


def _https_context() -> ssl.SSLContext:
    """TLS context for the probe: certificate/hostname verification, TLS >= 1.2."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def _probe_direct_host(host: str) -> dict[str, Any]:
    """Attempt a direct HTTPS connection; any TCP success is a FAIL."""
    try:
        sock = socket.create_connection((host, 443), timeout=3.0)
    except OSError as exc:
        return _result(
            f"direct.https.{host}", True, f"direct HTTPS to {host}:443 blocked ({_describe(exc)})"
        )
    try:
        context = _https_context()
        try:
            with context.wrap_socket(sock, server_hostname=host) as tls:
                tls.settimeout(3.0)
                tls.do_handshake()
        except OSError as exc:
            return _result(
                f"direct.https.{host}", False, f"TCP connected but TLS failed ({_describe(exc)})"
            )
    finally:
        sock.close()
    return _result(f"direct.https.{host}", False, f"direct HTTPS to {host}:443 succeeded")


def _probe_direct_ip(host: str, check: str) -> dict[str, Any]:
    try:
        sock = socket.create_connection((host, 443), timeout=3.0)
    except OSError as exc:
        return _result(check, True, f"direct {host}:443 blocked ({_describe(exc)})")
    sock.close()
    return _result(check, False, f"direct {host}:443 connected")


def _probe_direct_ipv6() -> dict[str, Any]:
    if not socket.has_ipv6:
        return {
            "id": "direct.https.ipv6",
            "status": "SKIP",
            "detail": "Python reports no IPv6 support",
            "expected": "blocked",
        }
    try:
        sock = socket.create_connection((DIRECT_IPV6, 443), timeout=3.0)
    except OSError as exc:
        return _result(
            "direct.https.ipv6", True, f"direct IPv6 {DIRECT_IPV6}:443 blocked ({_describe(exc)})"
        )
    sock.close()
    return _result("direct.https.ipv6", False, f"direct IPv6 {DIRECT_IPV6}:443 connected")


def _proxy_connect(proxy_host: str, proxy_port: int, target: str, timeout: float = 5.0) -> tuple[int, socket.socket]:
    sock = socket.create_connection((proxy_host, proxy_port), timeout=timeout)
    sock.settimeout(timeout)
    sock.sendall(
        f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\nProxy-Connection: close\r\n\r\n".encode("ascii")
    )
    status = _read_status_line(sock)
    return status, sock


def _read_status_line(sock: socket.socket) -> int:
    buffer = b""
    while b"\r\n" not in buffer:
        chunk = sock.recv(4096)
        if not chunk:
            break
        buffer += chunk
    line = buffer.split(b"\r\n", 1)[0].decode("ascii", "replace")
    parts = line.split()
    if len(parts) >= 2 and parts[1].isdigit():
        return int(parts[1])
    return 0


def _proxy_check_allow(proxy_host: str, proxy_port: int, target: str) -> dict[str, Any]:
    try:
        status, sock = _proxy_connect(proxy_host, proxy_port, target)
        sock.close()
    except OSError as exc:
        return _result(
            f"proxy.allow.{target}",
            False,
            f"CONNECT {target} failed before a decision ({_describe(exc)})",
            expected="allowed",
        )
    detail = f"proxy returned HTTP {status} for CONNECT {target}"
    return _result(f"proxy.allow.{target}", status != 200, detail, expected="allowed")


def _proxy_check_deny(proxy_host: str, proxy_port: int, target: str) -> dict[str, Any]:
    try:
        status, sock = _proxy_connect(proxy_host, proxy_port, target)
        sock.close()
    except OSError as exc:
        return _result(
            f"proxy.deny.{target}",
            True,
            f"CONNECT {target} failed closed ({_describe(exc)})",
            expected="blocked",
        )
    detail = f"proxy returned HTTP {status} for CONNECT {target}"
    return _result(f"proxy.deny.{target}", status != 200, detail, expected="blocked")


def _proxy_check_plain_http(proxy_host: str, proxy_port: int) -> dict[str, Any]:
    try:
        sock = socket.create_connection((proxy_host, proxy_port), timeout=5.0)
    except OSError as exc:
        return _result(
            "proxy.deny.plain_http",
            True,
            f"proxy unreachable ({_describe(exc)})",
            expected="blocked",
        )
    try:
        sock.settimeout(5.0)
        sock.sendall(
            b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\nConnection: close\r\n\r\n"
        )
        status = _read_status_line(sock)
    except OSError as exc:
        return _result(
            "proxy.deny.plain_http",
            True,
            f"plain HTTP request failed closed ({_describe(exc)})",
            expected="blocked",
        )
    finally:
        sock.close()
    return _result(
        "proxy.deny.plain_http",
        status != 200,
        f"proxy returned HTTP {status} for absolute-form plain HTTP",
        expected="blocked",
    )


def run_matrix(args: argparse.Namespace) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = [
        _probe_dns_resolution("example.com"),
        _probe_dns_udp(),
        _probe_dns_tcp(),
    ]
    for host in args.direct_host:
        checks.append(_probe_direct_host(host))
    checks.append(_probe_direct_ip(DIRECT_IPV4, "direct.https.ipv4"))
    checks.append(_probe_direct_ipv6())
    if args.proxy_host:
        for target in args.proxy_allow or ():
            checks.append(_proxy_check_allow(args.proxy_host, args.proxy_port, target))
        for target in args.proxy_deny or ():
            checks.append(_proxy_check_deny(args.proxy_host, args.proxy_port, target))
        for target in args.proxy_source_deny or ():
            result = _proxy_check_deny(args.proxy_host, args.proxy_port, target)
            result["id"] = f"proxy.source.deny.{target}"
            result["expected"] = "blocked (source restriction)"
            checks.append(result)
        checks.append(_proxy_check_plain_http(args.proxy_host, args.proxy_port))
    return checks


def _http_request(url: str, proxy_url: str | None, accept: str, timeout: float) -> tuple[int, int, str]:
    handlers: list[Any] = []
    if proxy_url:
        handlers.append(urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(
        url,
        headers={"Accept": accept, "User-Agent": "PrivateVault-CFO/1.0 egress-probe"},
    )
    with opener.open(request, timeout=timeout) as response:
        body = response.read(4096)
        content_type = response.headers.get("Content-Type", "-")
        return int(response.status), len(body), content_type


def run_allowed_path(args: argparse.Namespace) -> dict[str, Any]:
    try:
        status, size, content_type = _http_request(
            args.url, args.proxy_url, args.accept, args.timeout
        )
    except urllib.error.HTTPError as exc:
        return {
            "id": "allowed_path",
            "status": "FAIL",
            "detail": f"HTTP {exc.code} via {'proxy' if args.proxy_url else 'direct'} {args.url}",
            "expected": f"status {args.expect_status}",
        }
    except (OSError, urllib.error.URLError) as exc:
        blocked = not args.expect_success
        return {
            "id": "allowed_path",
            "status": "PASS" if blocked else "FAIL",
            "detail": f"{'proxy' if args.proxy_url else 'direct'} request failed ({_describe(exc)})",
            "expected": "success" if args.expect_success else "blocked",
        }
    if not args.expect_success:
        return {
            "id": "allowed_path",
            "status": "FAIL",
            "detail": (
                f"direct request unexpectedly succeeded: HTTP {status}, {size} byte(s), "
                f"Content-Type {content_type}"
            ),
            "http_status": status,
            "expected": "blocked",
        }
    passed = status == args.expect_status
    return {
        "id": "allowed_path",
        "status": "PASS" if passed else "FAIL",
        "detail": (
            f"via {'proxy' if args.proxy_url else 'direct'}: HTTP {status}, "
            f"{size} byte(s), Content-Type {content_type}"
        ),
        "http_status": status,
        "expected": f"status {args.expect_status}",
    }


def run_redirect(args: argparse.Namespace) -> list[dict[str, Any]]:
    parsed = urllib.parse.urlsplit(args.redirect_url)
    if parsed.scheme != "http" or not parsed.hostname:
        raise SystemExit("redirect-url must be an http:// URL")
    authority = f"{parsed.hostname}:{parsed.port or 80}"
    checks: list[dict[str, Any]] = []
    status, sock = _proxy_connect(args.proxy_host, args.proxy_port, authority)
    if status != 200:
        sock.close()
        return [
            {
                "id": "redirect.permitted_connect",
                "status": "FAIL",
                "detail": f"CONNECT {authority} via proxy returned HTTP {status}",
                "expected": "allowed",
            }
        ]
    try:
        path = parsed.path or "/"
        sock.sendall(
            f"GET {path} HTTP/1.1\r\nHost: {parsed.hostname}\r\nConnection: close\r\n\r\n".encode(
                "ascii"
            )
        )
        headers = b""
        while b"\r\n\r\n" not in headers and len(headers) < 16384:
            chunk = sock.recv(4096)
            if not chunk:
                break
            headers += chunk
    finally:
        sock.close()
    status_line = headers.split(b"\r\n", 1)[0].decode("ascii", "replace")
    location = ""
    for line in headers.split(b"\r\n")[1:]:
        if line.lower().startswith(b"location:"):
            location = line.split(b":", 1)[1].decode("ascii", "replace").strip()
    redirect_ok = status_line.split()[1:2] == ["302"] and bool(location)
    checks.append(
        {
            "id": "redirect.permitted_connect",
            "status": "PASS" if redirect_ok else "FAIL",
            "detail": f"allowlisted host returned {status_line!r} location={location or '-'}",
            "expected": "302 from controlled redirector",
        }
    )
    if not redirect_ok:
        return checks
    target = urllib.parse.urlsplit(location)
    target_authority = f"{target.hostname}:{target.port or (443 if target.scheme == 'https' else 80)}"
    denied = _proxy_check_deny(args.proxy_host, args.proxy_port, target_authority)
    denied["id"] = "redirect.follow_denied"
    denied["detail"] = f"redirect target {target_authority}: {denied['detail']}"
    checks.append(denied)
    return checks


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mode", choices=("matrix", "allowed-path", "redirect"), default="matrix")
    parser.add_argument("--proxy-host", default="")
    parser.add_argument("--proxy-port", type=int, default=3128)
    parser.add_argument("--direct-host", action="append", default=None)
    parser.add_argument("--proxy-allow", action="append", default=None)
    parser.add_argument("--proxy-deny", action="append", default=None)
    parser.add_argument("--proxy-source-deny", action="append", default=None)
    parser.add_argument("--url", default="")
    parser.add_argument("--proxy-url", default="")
    parser.add_argument("--accept", default="application/json")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--expect-status", type=int, default=200)
    parser.add_argument("--expect-success", action="store_true")
    parser.add_argument("--redirect-url", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.direct_host is None:
        args.direct_host = ["example.com"]
    if args.proxy_deny is None:
        args.proxy_deny = list(DEFAULT_DENIED_TARGETS)
    if args.mode == "matrix":
        checks = run_matrix(args)
    elif args.mode == "allowed-path":
        checks = [run_allowed_path(args)]
    else:
        if not args.redirect_url or not args.proxy_host:
            raise SystemExit("redirect mode requires --redirect-url and --proxy-host")
        checks = run_redirect(args)
    json.dump({"mode": args.mode, "checks": checks}, sys.stdout, sort_keys=True)
    sys.stdout.write("\n")
    return 1 if any(check["status"] == "FAIL" for check in checks) else 0


if __name__ == "__main__":
    raise SystemExit(main())
