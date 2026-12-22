#!/usr/bin/env python3
"""Run the frozen privacy–utility benchmark (FR-19) against corpus_v1.

Usage:
  .venv/bin/python scripts/run_benchmark.py
  .venv/bin/python scripts/run_benchmark.py --quick
  .venv/bin/python scripts/run_benchmark.py --no-retrieval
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


def _summary(report: dict) -> dict:
    if not report.get("available", True):
        return report
    return {
        "generated_at": report.get("generated_at"),
        "label": report.get("label"),
        "live_status": report.get("live_status"),
        "corpus_version": report.get("corpus_version"),
        "corpus_manifest_sha256": report.get("corpus_manifest_sha256"),
        "task_counts": report.get("task_counts"),
        "arms": [
            {
                "arm": arm.get("arm"),
                "utility": arm.get("utility"),
                "numeric_accuracy": arm.get("numeric_accuracy"),
                "proposal_validity": arm.get("proposal_validity"),
                "evidence_consistency": arm.get("evidence_consistency"),
                "leakage_events": arm.get("leakage_events"),
                "canary_leak_rate": arm.get("canary_leak_rate"),
                "failures": arm.get("failures"),
                "p50_latency_ms": arm.get("p50_latency_ms"),
                "p95_latency_ms": arm.get("p95_latency_ms"),
            }
            for arm in report.get("arms", [])
        ],
        "retrieval": {
            key: report.get("metrics", {}).get("retrieval", {}).get(key)
            for key in (
                "status",
                "reason",
                "transaction_recall_at_10",
                "transaction_citation_precision",
                "document_status",
                "document_reason",
                "transaction_queries",
            )
        },
        "forecast": {
            "status": report.get("metrics", {}).get("forecast", {}).get("status"),
            "baseline": report.get("metrics", {}).get("forecast", {}).get("baseline", {}).get("overall"),
            "ets": report.get("metrics", {}).get("forecast", {}).get("ets", {}).get("status"),
            "ets_reason": report.get("metrics", {}).get("forecast", {}).get("ets", {}).get("reason"),
            "baseline_vs_ets": report.get("metrics", {}).get("forecast", {}).get("baseline_vs_ets"),
        },
        "ac09": report.get("ac09"),
        "files": report.get("files"),
        "failures": report.get("failures"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="return stored report instead of re-seeding")
    parser.add_argument("--no-retrieval", action="store_true", help="skip Qdrant retrieval evaluation")
    parser.add_argument(
        "--profile-db",
        default=None,
        help="optional ingestion-seeded SQLite DB with Document/DocumentChunk rows for document recall",
    )
    parser.add_argument("--json", action="store_true", help="print the full report JSON")
    args = parser.parse_args(argv)
    settings = reload_settings()
    if args.quick:
        from pvcfo.benchmark.lab import run_benchmark

        report = run_benchmark(settings, quick=True)
    else:
        from pvcfo.benchmark.harness import run_full_benchmark

        report = run_full_benchmark(
            settings,
            include_retrieval=not args.no_retrieval,
            profile_db=args.profile_db,
        )
        report.setdefault("available", True)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(json.dumps(_summary(report), indent=2))
    return 0 if report.get("available", True) else 2


if __name__ == "__main__":
    raise SystemExit(main())
