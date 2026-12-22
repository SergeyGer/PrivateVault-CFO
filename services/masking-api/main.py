"""Runnable entry point for the local PrivateVault CFO masking service.

Run from the repository root with either of:

    .venv/bin/python services/masking-api/main.py
    .venv/bin/uvicorn --app-dir services/masking-api main:app --host 127.0.0.1 --port 8001

The directory name ``masking-api`` contains a hyphen, so the service is not an
importable package; this script adds the repository root to ``sys.path`` and
re-exports ``pvcfo.masking.api.app``.  It binds to ``127.0.0.1`` by default and
reads the shared ``PVC_FO_*`` settings from the environment / ``.env``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pvcfo.masking.api import app  # noqa: E402

__all__ = ["app"]


def main() -> None:
    import uvicorn

    host = os.environ.get("PVC_FO_MASKING_HOST", "127.0.0.1")
    port = int(os.environ.get("PVC_FO_MASKING_PORT", "8001"))
    uvicorn.run(app, host=host, port=port, log_level=os.environ.get("PVC_FO_LOG_LEVEL", "info").lower())


if __name__ == "__main__":
    main()
