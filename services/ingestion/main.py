#!/usr/bin/env python3
"""Standalone ingestion worker.

Runs the same ``process_pending_imports`` loop used by the API worker so the
ingestion pipeline can be operated as its own local process.  The worker opens
its own database sessions, claims jobs atomically and never logs raw documents.

Usage:
    .venv/bin/python services/ingestion/main.py            # loop until SIGTERM
    .venv/bin/python services/ingestion/main.py --once     # process and exit
    .venv/bin/python services/ingestion/main.py --limit 10 --once
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.config import get_settings  # noqa: E402
from pvcfo.db.session import bootstrap_database  # noqa: E402
from pvcfo.ingestion.worker import process_pending_imports  # noqa: E402

logger = logging.getLogger("pvcfo.ingestion.worker")


def run_once(settings, *, limit: int) -> int:
    return process_pending_imports(settings, limit=limit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrivateVault CFO ingestion worker")
    parser.add_argument("--once", action="store_true", help="process pending jobs and exit")
    parser.add_argument("--limit", type=int, default=5, help="maximum jobs per tick")
    parser.add_argument("--poll-seconds", type=float, default=None, help="poll interval")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    bootstrap_database(settings)
    poll = args.poll_seconds if args.poll_seconds is not None else float(settings.worker_poll_seconds)

    if args.once:
        processed = run_once(settings, limit=max(1, args.limit))
        logger.info("ingestion_worker_once processed=%s", processed)
        return 0

    stopping = False

    def _stop(_signum, _frame):  # type: ignore[no-untyped-def]
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    logger.info("ingestion_worker_started poll_seconds=%s limit=%s", poll, args.limit)
    while not stopping:
        try:
            processed = run_once(settings, limit=max(1, args.limit))
            if processed:
                logger.info("ingestion_worker_processed count=%s", processed)
        except Exception as exc:  # noqa: BLE001 - keep polling
            logger.warning("ingestion_worker_tick_failed type=%s", type(exc).__name__)
        time.sleep(max(0.2, poll))
    logger.info("ingestion_worker_stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
