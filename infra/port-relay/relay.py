#!/usr/bin/env python3
"""Localhost port relay for the PrivateVault CFO internal Docker network.

Why this exists: Docker does not publish ports for containers that only join
an ``internal`` network.  To keep the backend network strictly internal while
still exposing selected UIs on ``127.0.0.1``, a tiny TCP relay joins both the
internal network (to reach ``api``, ``n8n``, ``qdrant`` ...) and a NAT-less
non-internal "edge" network (needed by Docker for host port publishing).  The
edge network disables IP masquerading, so the relay cannot reach the internet;
only ``egress-proxy`` is attached to the masqueraded ``egress-net``.

Host ports are bound to 127.0.0.1 by Compose; this process only relays bytes
and never inspects or logs them.

Environment:
    PVC_FO_PORT_RELAY_MAP          "listen=host:port,..." (default below)
    PVC_FO_PORT_RELAY_BIND         bind address (default 127.0.0.1; compose 0.0.0.0)
    PVC_FO_PORT_RELAY_STATUS_PORT  status/health HTTP port (default 9900)
"""

from __future__ import annotations

import json
import os
import select
import signal
import socket
import socketserver
import sys
import threading
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_MAP = (
    "8000=api:8000,8001=masking-api:8001,8002=privacy-gateway:8002,"
    "5678=n8n:5678,6333=qdrant:6333,8080=capture-sink:8080"
)
DEFAULT_BIND = "127.0.0.1"
DEFAULT_STATUS_PORT = 9900
CONNECT_TIMEOUT_SECONDS = 10.0
IDLE_TIMEOUT_SECONDS = 300.0
RELAY_CHUNK_BYTES = 65536


def parse_map(raw: str) -> list[tuple[int, str, int]]:
    mappings: list[tuple[int, str, int]] = []
    seen: set[int] = set()
    for part in (raw or "").split(","):
        item = part.strip()
        if not item:
            continue
        listen_raw, sep, target = item.partition("=")
        if not sep:
            raise ValueError(f"invalid relay mapping (missing '='): {item!r}")
        host, sep2, port_raw = target.rpartition(":")
        if not sep2 or not host or not port_raw:
            raise ValueError(f"invalid relay target (expected host:port): {item!r}")
        try:
            listen_port = int(listen_raw)
            target_port = int(port_raw)
        except ValueError as exc:
            raise ValueError(f"invalid port in relay mapping: {item!r}") from exc
        if not 1 <= listen_port <= 65535 or not 1 <= target_port <= 65535:
            raise ValueError(f"port out of range in relay mapping: {item!r}")
        if listen_port in seen:
            raise ValueError(f"duplicate listen port {listen_port}")
        seen.add(listen_port)
        mappings.append((listen_port, host, target_port))
    if not mappings:
        raise ValueError("relay map is empty")
    return mappings


class RelayHandler(socketserver.BaseRequestHandler):
    target_host: str = ""
    target_port: int = 0

    def handle(self) -> None:
        client = self.request
        try:
            upstream = socket.create_connection(
                (self.target_host, self.target_port), timeout=CONNECT_TIMEOUT_SECONDS
            )
        except OSError:
            return
        client.setblocking(True)
        upstream.setblocking(True)
        try:
            while True:
                readable, _, _ = select.select(
                    [client, upstream], [], [], IDLE_TIMEOUT_SECONDS
                )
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
        finally:
            with suppress(OSError):
                upstream.close()


class RelayServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


def build_relay(
    listen_port: int, target_host: str, target_port: int, bind: str = DEFAULT_BIND
) -> RelayServer:
    handler = type(
        "BoundRelayHandler",
        (RelayHandler,),
        {"target_host": target_host, "target_port": target_port},
    )
    return RelayServer((bind, listen_port), handler)


class StatusHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    sys_version = ""
    mappings: list[tuple[int, str, int]] = []
    lock: object = threading.Lock()
    counters: dict[int, int] = {}

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib signature
        return

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        if self.path.split("?", 1)[0] != "/healthz":
            self._send(404, {"error": "not_found"})
            return
        listeners = [
            {"listen": listen, "target": f"{host}:{port}"} for listen, host, port in self.mappings
        ]
        self._send(200, {"status": "ok", "service": "pvcfo-port-relay", "listeners": listeners})

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True


class StatusServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main(argv: list[str] | None = None) -> int:
    raw_map = os.environ.get("PVC_FO_PORT_RELAY_MAP", DEFAULT_MAP)
    bind = os.environ.get("PVC_FO_PORT_RELAY_BIND", DEFAULT_BIND)
    status_port = int(os.environ.get("PVC_FO_PORT_RELAY_STATUS_PORT", str(DEFAULT_STATUS_PORT)))
    try:
        mappings = parse_map(raw_map)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    servers: list[RelayServer] = []
    threads: list[threading.Thread] = []
    try:
        for listen_port, host, port in mappings:
            server = build_relay(listen_port, host, port, bind)
            servers.append(server)
            thread = threading.Thread(
                target=server.serve_forever, kwargs={"poll_interval": 0.25}, daemon=True
            )
            thread.start()
            threads.append(thread)
    except OSError as exc:
        print(f"error: could not bind relay listener: {exc}", file=sys.stderr)
        for server in servers:
            server.shutdown()
            server.server_close()
        return 1

    status_handler = type(
        "BoundStatusHandler",
        (StatusHandler,),
        {"mappings": mappings},
    )
    status_server = StatusServer((bind, status_port), status_handler)
    status_thread = threading.Thread(
        target=status_server.serve_forever, kwargs={"poll_interval": 0.25}, daemon=True
    )
    status_thread.start()
    print(
        "port relay listening: "
        + ", ".join(f"{listen}->{host}:{port}" for listen, host, port in mappings)
        + f" (status {bind}:{status_port})",
        flush=True,
    )

    stop = threading.Event()

    def _stop(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    try:
        while not stop.is_set():
            stop.wait(0.5)
    finally:
        status_server.shutdown()
        status_server.server_close()
        for server in servers:
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join(timeout=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
