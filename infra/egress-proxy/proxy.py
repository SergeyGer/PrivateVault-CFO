#!/usr/bin/env python3
"""Allowlist-only HTTP CONNECT egress proxy for PrivateVault CFO.

Only explicitly permitted source containers (privacy gateway and the public
market adapter in Compose) may use this proxy.  It is a small,
dependency-free Python stdlib forward proxy:

* ``CONNECT host:port`` is tunnelled only when ``host`` matches the effective
  allowlist (``PVC_FO_EGRESS_ALLOWLIST`` plus ``PVC_FO_EGRESS_ALLOWLIST_EXTRA``,
  comma separated).  The provider/policy destinations (``api.deepseek.com`` and
  ``openrouter.ai``) live in the base allowlist; the public market host
  (``www.ecb.europa.eu``) is added through the extra variable.
* IP literals are denied unless the exact IP literal is explicitly allowlisted
  (normalised via :mod:`ipaddress`).  An allowlisted hostname that resolves to
  a non-global address is denied before any connection is made (DNS rebinding
  / SSRF guard, disable only for isolated tests with
  ``PVC_FO_EGRESS_ALLOW_PRIVATE_UPSTREAMS=true``).
* Optional source restriction (``PVC_FO_EGRESS_SOURCE_ALLOWLIST``) accepts CIDR
  ranges and/or reverse-DNS source labels.  Compose enables it for the privacy
  gateway and the API (market adapter) containers only.
* Plain HTTP forwarding is not supported (the privacy gateway only calls fixed
  HTTPS provider endpoints).  A tiny ``GET /healthz`` probe exists for Docker
  health checks.
* Decisions are logged as ``egress_decision=ALLOW|DENY`` lines with method,
  host, port and reason code only.  Headers, bodies and credentials are never
  logged.

Run locally::

    PVC_FO_EGRESS_ALLOWLIST=api.deepseek.com python infra/egress-proxy/proxy.py

Environment:
    PVC_FO_EGRESS_ALLOWLIST       comma separated hostnames
                                  (default api.deepseek.com,openrouter.ai)
    PVC_FO_EGRESS_ALLOWLIST_EXTRA additional hostnames (default www.ecb.europa.eu)
    PVC_FO_EGRESS_SOURCE_ALLOWLIST comma separated CIDRs and/or source DNS labels
    PVC_FO_EGRESS_ALLOW_PRIVATE_UPSTREAMS  allow upstreams resolving to non-global
                                  addresses (tests only; default false)
    PVC_FO_EGRESS_BIND            bind address (default 127.0.0.1; compose uses 0.0.0.0)
    PVC_FO_EGRESS_PORT            listen port (default 3128)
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

DEFAULT_ALLOWLIST = "api.deepseek.com,openrouter.ai"
DEFAULT_ALLOWLIST_EXTRA = "www.ecb.europa.eu"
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


class UpstreamBlockedError(OSError):
    """Raised when an allowlisted hostname resolves to a non-public address."""


class EgressPolicy:
    """Destination allowlist plus optional source and private-upstream guards."""

    def __init__(
        self,
        allowlist: Iterable[str],
        *,
        source_allowlist: Iterable[str] = (),
        allow_private_upstreams: bool = False,
    ) -> None:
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
        source_networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        source_hosts: list[str] = []
        for raw in source_allowlist:
            value = (raw or "").strip()
            if not value:
                continue
            try:
                source_networks.append(ipaddress.ip_network(value, strict=False))
                continue
            except ValueError:
                pass
            normalized = normalize_host(value)
            if normalized and not is_ip_literal(normalized):
                source_hosts.append(normalized)
        self._source_networks: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = tuple(
            source_networks
        )
        self._source_hosts: tuple[str, ...] = tuple(sorted(set(source_hosts)))
        self.allow_private_upstreams = bool(allow_private_upstreams)

    @property
    def source_restricted(self) -> bool:
        return bool(self._source_networks or self._source_hosts)

    def source_is_allowed(self, client_ip: str) -> bool:
        """Return True when no source restriction is configured or the source matches.

        CIDR entries match the peer address directly.  Hostname entries match the
        first label (or the full name) returned by Docker's embedded reverse DNS
        for the peer, e.g. ``pvcfo-privacy-gateway``.  Reverse lookup failure is
        fail-closed when hostname entries are configured.
        """
        if not self.source_restricted:
            return True
        try:
            address = ipaddress.ip_address((client_ip or "").split("%", 1)[0])
        except ValueError:
            address = None
        if address is not None and any(address in network for network in self._source_networks):
            return True
        if not self._source_hosts or address is None:
            return False
        try:
            hostname, aliases, _addresses = socket.gethostbyaddr(str(address))
        except (OSError, socket.herror, socket.gaierror):
            return False
        for candidate in (hostname, *aliases):
            normalized = (candidate or "").rstrip(".").lower()
            if not normalized:
                continue
            if normalized in self._source_hosts or normalized.split(".", 1)[0] in self._source_hosts:
                return True
        return False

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


def _csv_env(name: str, default: str | None = None) -> list[str]:
    raw = os.environ.get(name)
    if raw is None:
        raw = default if default is not None else ""
    return [part.strip() for part in raw.split(",") if part.strip()]


def policy_from_env() -> EgressPolicy:
    entries = _csv_env("PVC_FO_EGRESS_ALLOWLIST", DEFAULT_ALLOWLIST)
    entries.extend(_csv_env("PVC_FO_EGRESS_ALLOWLIST_EXTRA", DEFAULT_ALLOWLIST_EXTRA))
    allow_private = os.environ.get("PVC_FO_EGRESS_ALLOW_PRIVATE_UPSTREAMS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    return EgressPolicy(
        entries,
        source_allowlist=_csv_env("PVC_FO_EGRESS_SOURCE_ALLOWLIST"),
        allow_private_upstreams=allow_private,
    )


def _is_public_address(address: str) -> bool:
    try:
        parsed = ipaddress.ip_address((address or "").split("%", 1)[0])
    except ValueError:
        return False
    return parsed.is_global


def connect_upstream(host: str, port: int, policy: EgressPolicy) -> socket.socket:
    """Resolve once, enforce the non-global guard, and connect to a checked IP.

    The proxy never re-resolves during the tunnel, so a DNS answer cannot change
    between validation and connect (DNS-rebinding guard).
    """
    candidates: list[tuple[int, tuple]] = []
    if is_ip_literal(host):
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        candidates.append((family, (host, port)))
    else:
        for family, _socktype, _proto, _canonname, sockaddr in socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM
        ):
            if family in (socket.AF_INET, socket.AF_INET6):
                candidates.append((family, sockaddr))
    if not candidates:
        raise OSError("upstream has no usable address")
    if not policy.allow_private_upstreams:
        public = [item for item in candidates if _is_public_address(item[1][0])]
        if not public:
            raise UpstreamBlockedError("upstream resolves to a non-public address")
        candidates = public
    last_error: OSError | None = None
    for family, sockaddr in candidates:
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(CONNECT_TIMEOUT_SECONDS)
        try:
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_error = exc
            sock.close()
    if last_error is not None:
        raise last_error
    raise OSError("upstream is unreachable")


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
                    "source_restricted": self.policy.source_restricted,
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

        normalized = normalize_host(host)
        client_ip = str(self.client_address[0]) if self.client_address else ""
        if not self.policy.source_is_allowed(client_ip):
            self._deny(403, "source_not_allowed", host=normalized or host, port=port)
            return
        if not self.policy.is_allowed(host, port):
            reason = "ip_literal_not_allowlisted" if is_ip_literal(normalized) else "host_not_allowlisted"
            self._deny(403, reason, host=normalized or host, port=port)
            return

        try:
            upstream = connect_upstream(normalized or host, port, self.policy)
        except UpstreamBlockedError:
            LOGGER.warning(
                "egress_decision=DENY method=CONNECT host=%s port=%s reason=upstream_private_address",
                normalized or host,
                port,
            )
            self._respond(403, {"error": "upstream_private_address"})
            return
        except OSError:
            LOGGER.warning(
                "egress_decision=DENY method=CONNECT host=%s port=%s reason=upstream_unreachable",
                normalized or host,
                port,
            )
            self._respond(502, {"error": "upstream_unreachable"})
            return

        LOGGER.info(
            "egress_decision=ALLOW method=CONNECT host=%s port=%s",
            normalized or host,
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
                "source_restricted": policy.source_restricted,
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
        action="append",
        metavar="HOST[:PORT]",
        help=(
            "evaluate the allowlist for a destination, print one JSON object per target and exit "
            "0 (all allowed) / 3 (at least one denied); may be repeated"
        ),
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
        exit_code = 0
        for target in args.check:
            try:
                exit_code = max(exit_code, _check_target(policy, target))
            except ValueError as exc:
                print(json.dumps({"error": str(exc)}), file=sys.stderr)
                return 2
        return exit_code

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

