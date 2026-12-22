"""Thin container/dev entry point for the PrivateVault CFO API.

The FastAPI application factory lives in ``pvcfo.api.app``.  This module only
resolves import paths, selects the listen address from the environment and
hands the app to uvicorn.  In containers it listens on 0.0.0.0:8000; run it
directly for local development with ``make dev-api`` (127.0.0.1:8000).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pvcfo.api.app import app, create_app  # noqa: E402

__all__ = ["app", "create_app", "main"]


def main() -> None:
    import uvicorn

    host = os.environ.get("PVC_FO_API_HOST", "0.0.0.0")
    port = int(os.environ.get("PVC_FO_API_PORT", "8000"))
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level=os.environ.get("PVC_FO_LOG_LEVEL", "info").lower(),
        access_log=False,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
