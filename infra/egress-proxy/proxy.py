#!/usr/bin/env python3
"""Allowlist-only HTTP CONNECT egress proxy for PrivateVault CFO.

The privacy gateway is the only service allowed to use this proxy.  It is a
small, dependency-free Python stdlib forward proxy:

* ``CONNECT host:port`` is tunnelled only when ``host`` matches
  ``PVC_FO_EGRESS_ALLOWLIST`` (comma separated, default ``api.deepseek.com``).
* IP literals are denied unless the exact IP literal is explicitly allowlisted
  (normalised via :mod:`ipaddress`).
* Plain HTTP forwarding is not supported (the privacy gateway only calls fixed
  HTTPS provider endpoints).  A tiny ``GET /healthz`` probe exists for Docker
  health checks.
* Decisions are logged as ``egress_decision=ALLOW|DENY`` lines with method,
  host, port and reason code only.  Headers, bodies and credentials are never
  logged.

Run locally::

    PVC_FO_EGRESS_ALLOWLIST=api.deepseek.com python infra/egress-proxy/proxy.py

Environment:
    PVC_FO_EGRESS_ALLOWLIST  comma separated hostnames (default api.deepseek.com)
    PVC_FO_EGRESS_BIND       bind address (default 127.0.0.1; compose uses 0.0.0.0)
    PVC_FO_EGRESS_PORT       listen port (default 3128)
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import logging
import os
import select
import socket
import sys
from collections.abc import Iterable
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_ALLOWLIST = "api.deepseek.com"
DEFAULT_BIND = "127.0.0.1"
DEFAULT_PORT = 3128
CONNECT_TIMEOUT_SECONDS = 10.0
IDLE_TIMEOUT_SECONDS = 300.0
RELAY_CHUNK_BYTES = 65536

LOGGER = logging.getLogger("pvcfo.egress_proxy")


def normalize_host(host: str) -> str:
    """Return a canonical lowercase hostname or IP literal ('' when invalid)."""
    value = (host or "").strip().strip("[]").rstrip(".")
    if not value:
        return ""
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        pass
    try:
        return value.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return ""


def is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address((host or "").strip("[]"))
    except ValueError:
        return False
    return True


def parse_authority(authority: str) -> tuple[str, int]:
    """Parse ``host:port`` / ``[v6]:port`` (port defaults to 443)."""
    raw = (authority or "").strip()
    if not raw:
        raise ValueError("empty authority")
    explicit_port = ""
    if raw.startswith("["):
        host, sep, rest = raw[1:].partition("]")
        if not sep:
            raise ValueError("unterminated IPv6 literal")
        rest = rest.strip()
        if rest:
            if not rest.startswith(":"):
                raise ValueError("invalid IPv6 authority")
            explicit_port = rest[1:]
    else:
        if raw.count(":") > 1:
            raise ValueError("IPv6 literals must be bracketed")
        if ":" in raw:
            host, explicit_port = raw.rsplit(":", 1)
        else:
            host = raw
    host = host.strip()
    if not host or any(ch.isspace() or ch in "/\\@" for ch in host):
        raise ValueError("invalid host")
    if explicit_port:
        if not explicit_port.isdigit():
            raise ValueError("invalid port")
        port = int(explicit_port)
    else:
        port = 443
    if not 1 <= port <= 65535:
        raise ValueError("port out of range")
    return host, port


class EgressPolicy:
    """Hostname allowlist policy.  Deny by default, exact match by default."""

    def __init__(self, allowlist: Iterable[str]) -> None:
        entries: list[str] = []
        for raw in allowlist:
            normalized = normalize_host(raw)
            if normalized:
                entries.append(normalized)
        self.allowlist: tuple[str, ...] = tuple(sorted(set(entries)))
        self._exact = set(self.allowlist)
        self._wildcards = tuple(
            entry[2:] for entry in self.allowlist if entry.startswith("*.") and len(entry) > 2
        )

    def is_allowed(self, host: str, port: int = 443) -> bool:
        if not 1 <= int(port) <= 65535:
            return False
        normalized = normalize_host(host)
        if not normalized:
            return False
        if normalized in self._exact:
            return True
        # A wildcard entry is an explicit opt-in for subdomains.  IP literals
        # never match a wildcard; they must be listed verbatim.
        if is_ip_literal(normalized):
            return False
        return any(
            normalized.endswith("." + suffix) and normalized != suffix for suffix in self._wildcards
        )

    def is_explicitly_allowlisted_literal(self, host: str) -> bool:
        normalized = normalize_host(host)
        return is_ip_literal(normalized) and normalized in self._exact


def policy_from_env() -> EgressPolicy:
    raw = os.environ.get("PVC_FO_EGRESS_ALLOWLIST")
    if raw is None:
        raw = DEFAULT_ALLOWLIST
    return EgressPolicy(part.strip() for part in raw.split(",") if part.strip())


def _json_bytes(payload: dict) -> bytes:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


class EgressProxyHandler(BaseHTTPRequestHandler):
    """HTTP handler supporting CONNECT tunnels and the /healthz probe."""

    protocol_version = "HTTP/1.1"
    server_version = "pvcfo-egress-proxy"
    sys_version = ""
    timeout = 60
    policy: EgressPolicy = EgressPolicy([DEFAULT_ALLOWLIST])

    # The default BaseHTTPRequestHandler logger would include the request line.
    # We log our own compact, payload-free decisions instead.
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib signature
        return

    def _respond(self, status: int, payload: dict) -> None:
        body = _json_bytes(payload)
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
        except OSError:
            pass
        self.close_connection = True

    def _deny(self, status: int, reason: str, *, host: str, port: int | str) -> None:
        LOGGER.warning(
            "egress_decision=DENY method=%s host=%s port=%s reason=%s",
            getattr(self, "command", "-"),
            host or "-",
            port or "-",
            reason,
        )
        self._respond(status, {"error": reason})

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            self._respond(
                200,
                {
                    "status": "ok",
                    "service": "pvcfo-egress-proxy",
                    "allowlisted_hosts": len(self.policy.allowlist),
                },
            )
            return
        self._deny(403, "plain_http_forwarding_disabled", host="-", port="-")

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        self._deny(403, "plain_http_forwarding_disabled", host="-", port="-")

    def do_HEAD(self) -> None:  # noqa: N802 - stdlib naming
        self._deny(403, "plain_http_forwarding_disabled", host="-", port="-")

    def do_PUT(self) -> None:  # noqa: N802 - stdlib naming
        self._deny(403, "plain_http_forwarding_disabled", host="-", port="-")

    def do_DELETE(self) -> None:  # noqa: N802 - stdlib naming
        self._deny(403, "plain_http_forwarding_disabled", host="-", port="-")

    def do_OPTIONS(self) -> None:  # noqa: N802 - stdlib naming
        self._deny(403, "plain_http_forwarding_disabled", host="-", port="-")

    def do_PATCH(self) -> None:  # noqa: N802 - stdlib naming
        self._deny(403, "plain_http_forwarding_disabled", host="-", port="-")

    def do_CONNECT(self) -> None:  # noqa: N802 - stdlib naming
        try:
            host, port = parse_authority(self.path)
        except ValueError:
            self._deny(400, "invalid_target", host="-", port="-")
            return

        if not self.policy.is_allowed(host, port):
            normalized = normalize_host(host)
            reason = "ip_literal_not_allowlisted" if is_ip_literal(normalized) else "host_not_allowlisted"
            self._deny(403, reason, host=normalized or host, port=port)
            return

        try:
            upstream = socket.create_connection((host, port), timeout=CONNECT_TIMEOUT_SECONDS)
        except OSError:
            LOGGER.warning(
                "egress_decision=DENY method=CONNECT host=%s port=%s reason=upstream_unreachable",
                normalize_host(host) or host,
                port,
            )
            self._respond(502, {"error": "upstream_unreachable"})
            return

        LOGGER.info(
            "egress_decision=ALLOW method=CONNECT host=%s port=%s",
            normalize_host(host) or host,
            port,
        )
        try:
            self.wfile.write(
                b"HTTP/1.1 200 Connection Established\r\n"
                b"Proxy-Agent: pvcfo-egress-proxy\r\n\r\n"
            )
            self.wfile.flush()
        except OSError:
            upstream.close()
            return

        self.close_connection = True
        try:
            self._relay(self.connection, upstream)
        finally:
            with suppress(OSError):
                upstream.close()

    def _relay(self, client: socket.socket, upstream: socket.socket) -> None:
        """Bidirectional byte relay between the client and provider socket."""
        client.setblocking(True)
        upstream.setblocking(True)
        try:
            while True:
                readable, _, _ = select.select([client, upstream], [], [], IDLE_TIMEOUT_SECONDS)
                if not readable:
                    return
                for source in readable:
                    try:
                        data = source.recv(RELAY_CHUNK_BYTES)
                    except OSError:
                        return
                    if not data:
                        return
                    target = upstream if source is client else client
                    try:
                        target.sendall(data)
                    except OSError:
                        return
        except (OSError, ValueError):
            return


def _handler_for(policy: EgressPolicy) -> type[EgressProxyHandler]:
    class BoundEgressProxyHandler(EgressProxyHandler):
        pass

    BoundEgressProxyHandler.policy = policy
    return BoundEgressProxyHandler


class EgressProxyServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


def build_server(host: str, port: int, policy: EgressPolicy) -> EgressProxyServer:
    return EgressProxyServer((host, port), _handler_for(policy))


def _check_target(policy: EgressPolicy, target: str) -> int:
    host, port = parse_authority(target)
    allowed = policy.is_allowed(host, port)
    print(
        json.dumps(
            {
                "host": normalize_host(host) or host,
                "port": port,
                "allowed": allowed,
                "allowlist": list(policy.allowlist),
            },
            sort_keys=True,
        )
    )
    return 0 if allowed else 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrivateVault CFO allowlist egress proxy")
    parser.add_argument("--host", default=os.environ.get("PVC_FO_EGRESS_BIND", DEFAULT_BIND))
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("PVC_FO_EGRESS_PORT", str(DEFAULT_PORT)))
    )
    parser.add_argument(
        "--allowlist",
        default=None,
        help="comma separated hostnames (default: PVC_FO_EGRESS_ALLOWLIST or api.deepseek.com)",
    )
    parser.add_argument(
        "--check",
        metavar="HOST[:PORT]",
        help="evaluate the allowlist for a destination, print JSON and exit 0 (allowed) / 3 (denied)",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=os.environ.get("PVC_FO_EGRESS_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    if args.allowlist is not None:
        policy = EgressPolicy(part.strip() for part in args.allowlist.split(",") if part.strip())
    else:
        policy = policy_from_env()

    if args.check:
        try:
            return _check_target(policy, args.check)
        except ValueError as exc:
            print(json.dumps({"error": str(exc)}), file=sys.stderr)
            return 2

    server = build_server(args.host, args.port, policy)
    LOGGER.info(
        "egress_proxy_listening bind=%s port=%s allowlist=%s",
        args.host,
        args.port,
        ",".join(policy.allowlist) or "-",
    )
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

