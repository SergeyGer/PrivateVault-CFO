"""Thin entry point for the isolated Financial Privacy Gateway service.

Run with ``uvicorn pvcfo.gateway.app:app`` or
``python services/privacy-gateway/main.py``.  The gateway only reads gateway
configuration (gateway DB, capture dir, service token, consent secret, policy
and provider settings) and has no ledger database access.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pvcfo.gateway.app import app, create_app  # noqa: E402

__all__ = ["app", "create_app", "main"]


def main() -> None:
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("PVC_FO_GATEWAY_HOST", "127.0.0.1"),
        port=int(os.environ.get("PVC_FO_GATEWAY_PORT", "8002")),
        log_level=os.environ.get("PVC_FO_LOG_LEVEL", "info").lower(),
        access_log=False,
        proxy_headers=False,
    )


if __name__ == "__main__":  # pragma: no cover - process entry point
    main()
