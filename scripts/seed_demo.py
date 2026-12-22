#!/usr/bin/env python3
"""Host-side wrapper around ``python -m pvcfo.demo.seed``.

In the Compose stack run::

    docker compose exec api python -m pvcfo.demo.seed --profile P10 --mode import
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.demo.seed import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
