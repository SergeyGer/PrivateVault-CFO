#!/usr/bin/env python3
"""Report deterministic query-routing accuracy on corpus_v1 (PV-1106).

Usage:
  .venv/bin/python scripts/report_routing.py
  .venv/bin/python scripts/report_routing.py --output evidence/v1.0.0-rc.2/metrics/routing.json

The evaluation uses question text only: advisory task intent labels define the
expected intent/route, and retrieval questions are expected to route to
local_rag/evidence_retrieval.  No model, network or database is used.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.advisor.routing import evaluate_routing  # noqa: E402
from pvcfo.benchmark.corpus import load_corpus  # noqa: E402
from pvcfo.config import reload_settings  # noqa: E402

DEFAULT_OUTPUT = "evidence/v1.0.0-rc.2/metrics/routing.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="JSON output path")
    parser.add_argument("--json", action="store_true", help="print the full JSON report")
    parser.add_argument("--no-write", action="store_true", help="do not write the JSON file")
    args = parser.parse_args(argv)

    settings = reload_settings()
    corpus = load_corpus(settings)
    report = evaluate_routing(
        corpus.advisory_tasks,
        corpus.retrieval_questions,
        corpus_version=corpus.manifest.get("corpus_version", "corpus_v1"),
    )
    report["generated_at"] = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    if not args.no_write:
        output = Path(args.output)
        if not output.is_absolute():
            output = ROOT / output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {output}")
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        tasks = report["advisory_tasks"]
        evidence = report.get("evidence_queries") or {}
        print(
            "routing eval: tasks={total} route_accuracy={route} intent_accuracy={intent} "
            "exact_match={exact}; evidence_queries={ev_total} route_accuracy={ev_route}".format(
                total=tasks["total"],
                route=tasks["route_accuracy"],
                intent=tasks["intent_accuracy"],
                exact=tasks["exact_match_accuracy"],
                ev_total=evidence.get("total", 0),
                ev_route=evidence.get("route_accuracy"),
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
