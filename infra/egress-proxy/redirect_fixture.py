#!/usr/bin/env python3
"""Minimal controlled redirector used by the isolated egress lab.

Serves HTTP 302 to ``REDIRECT_LOCATION`` for every request.  It is only used on
an isolated Docker network to prove that an allowlisted host's redirect cannot
bypass the CONNECT destination allowlist.
"""

from __future__ import annotations

import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class RedirectHandler(BaseHTTPRequestHandler):
    location = os.environ.get("REDIRECT_LOCATION", "https://example.com/")

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _redirect(self) -> None:
        self.send_response(302)
        self.send_header("Location", self.location)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        self._redirect()

    def do_HEAD(self) -> None:  # noqa: N802
        self._redirect()


def main() -> int:
    server = ThreadingHTTPServer(("0.0.0.0", 8080), RedirectHandler)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
