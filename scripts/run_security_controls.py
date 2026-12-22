#!/usr/bin/env python3
"""Run the ST-01..ST-16 security-control matrix and write evidence files.

Usage:
  .venv/bin/python scripts/run_security_controls.py
  .venv/bin/python scripts/run_security_controls.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.config import reload_settings  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the full control matrix JSON")
    args = parser.parse_args(argv)
    settings = reload_settings()
    from pvcfo.benchmark.security_lab import run_controls

    result = run_controls(settings)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for control in result["controls"]:
            print(f"{control['id']} {control['status']:7} {control['name']}")
        print(json.dumps(result["summary"], indent=2))
        print(f"evidence: {result.get('evidence_path')}")
    failed = result["summary"].get("fail", 0)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
