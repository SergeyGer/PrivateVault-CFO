#!/usr/bin/env python3
"""Tiny capture sink used only by the ``test`` Compose profile.

It accepts JSON/text POSTs on the internal (non-internet) network and stores
each request body plus non-sensitive metadata under ``PVC_FO_CAPTURE_SINK_DIR``
(``/data/captures`` in Compose).  Authorization headers are never stored.
This is a deterministic endpoint for workflow/integration tests; it is not
part of the local or hybrid deployment profiles.
"""

from __future__ import annotations

import base64
import json
import os
import threading
import uuid
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MAX_BODY_BYTES = 2 * 1024 * 1024
REDACTED_HEADERS = {"authorization", "proxy-authorization", "cookie", "set-cookie", "x-api-key"}


def _safe_headers(headers: object) -> dict[str, str]:
    result: dict[str, str] = {}
    for name, value in getattr(headers, "items", lambda: [])():
        lowered = name.lower()
        if lowered in REDACTED_HEADERS:
            result[lowered] = "<redacted>"
        else:
            result[lowered] = str(value)[:512]
    return result


class CaptureSinkHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "pvcfo-capture-sink"
    directory: Path
    lock = threading.Lock()
    counter = 0

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib signature
        return

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        if self.path.split("?", 1)[0] == "/healthz":
            self._send_json(200, {"status": "ok", "service": "pvcfo-capture-sink"})
            return
        if self.path.split("?", 1)[0] == "/captures":
            names = sorted(p.name for p in self.directory.glob("*.json"))
            self._send_json(200, {"count": len(names), "items": names})
            return
        self._send_json(404, {"error": "not_found"})

    def _store(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._send_json(400, {"error": "invalid_content_length"})
            return
        if length < 0 or length > MAX_BODY_BYTES:
            self._send_json(413, {"error": "payload_too_large"})
            return
        body = self.rfile.read(length) if length else b""
        content_type = self.headers.get("Content-Type", "")
        is_text = content_type.startswith(("application/json", "text/")) or not content_type
        record = {
            "received_at": datetime.now(UTC).isoformat(),
            "method": self.command,
            "path": self.path.split("?", 1)[0],
            "content_type": content_type,
            "headers": _safe_headers(self.headers),
            "body_bytes": len(body),
            "body": body.decode("utf-8", "replace") if is_text else None,
            "body_base64": None if is_text else base64.b64encode(body).decode("ascii"),
        }
        with self.lock:
            CaptureSinkHandler.counter += 1
            name = (
                f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%f')}-"
                f"{CaptureSinkHandler.counter:04d}-{uuid.uuid4().hex[:8]}.json"
            )
            self.directory.mkdir(parents=True, exist_ok=True)
            (self.directory / name).write_text(json.dumps(record, indent=2), encoding="utf-8")
        self._send_json(200, {"ok": True, "stored": name, "body_bytes": len(body)})

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        self._store()

    def do_PUT(self) -> None:  # noqa: N802 - stdlib naming
        self._store()


class CaptureSinkServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> int:
    bind = os.environ.get("PVC_FO_CAPTURE_SINK_BIND", "127.0.0.1")
    port = int(os.environ.get("PVC_FO_CAPTURE_SINK_PORT", "8080"))
    directory = Path(os.environ.get("PVC_FO_CAPTURE_SINK_DIR", "/data/captures"))
    directory.mkdir(parents=True, exist_ok=True)
    handler = type("BoundCaptureSinkHandler", (CaptureSinkHandler,), {"directory": directory})
    server = CaptureSinkServer((bind, port), handler)
    print(f"capture sink listening on {bind}:{port}, storing in {directory}", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
