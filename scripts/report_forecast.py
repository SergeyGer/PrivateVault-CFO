#!/usr/bin/env python3
"""Report forecast accuracy by currency, horizon, profile and scenario (PV-1106).

Usage:
  .venv/bin/python scripts/report_forecast.py
  .venv/bin/python scripts/report_forecast.py --output evidence/v1.0.0-rc.2/metrics/forecast_by_dimension.json
  .venv/bin/python scripts/report_forecast.py --json

The JSON retains all existing aggregate forecast keys and adds additive
breakdowns (``by_currency``, ``by_horizon``, ``by_profile``, ``by_scenario``,
``mae_unit``, ``nominal_coverage`` and ``coverage_definition``).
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

from pvcfo.benchmark.corpus import load_corpus  # noqa: E402
from pvcfo.benchmark.forecast import evaluate_forecast  # noqa: E402
from pvcfo.config import reload_settings  # noqa: E402

DEFAULT_OUTPUT = "evidence/v1.0.0-rc.2/metrics/forecast_by_dimension.json"


def _fmt(value: object, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _readable(report: dict) -> str:
    lines = [
        "# Forecast accuracy by dimension",
        "",
        f"- Corpus: {report.get('corpus_version') or 'n/a'}",
        f"- Holdout horizon: {report.get('holdout_horizon_months')} months",
        f"- Base currency: {report.get('base_currency')}",
        f"- MAE unit: {report.get('mae_unit')} (base-currency minor units; EUR cents for corpus_v1)",
        "- WAPE: unitless ratio",
        f"- Nominal coverage: {report.get('nominal_coverage')} (empirical coverage vs nominal)",
        f"- Coverage definition: {report.get('coverage_definition')}",
        f"- Coverage calibrated: {report.get('coverage_is_calibrated')}",
        "",
    ]
    baseline = report.get("baseline", {}).get("overall") or {}
    lines.extend(
        [
            "## Overall baseline (deployed model)",
            f"- MAE: {_fmt(baseline.get('mae_minor'))} {report.get('base_currency')} cents",
            f"- WAPE: {_fmt(baseline.get('wape'))}",
            f"- Empirical coverage: {_fmt(baseline.get('coverage'))} at nominal "
            f"{_fmt(report.get('nominal_coverage'), 2)}",
            f"- Origins: {baseline.get('n_origins')}; errors: {baseline.get('n_errors')}",
            "",
            "## By currency",
        ]
    )
    for currency, entry in (report.get("by_currency") or {}).items():
        overall = entry.get("baseline") or {}
        lines.append(
            f"- {currency}: baseline MAE {_fmt(overall.get('mae_minor'))} {currency} cents, "
            f"WAPE {_fmt(overall.get('wape'))}, coverage {_fmt(overall.get('coverage'))} "
            f"({entry.get('scope')})"
        )
    lines.append("")
    lines.append("## By horizon")
    for horizon, entry in (report.get("by_horizon") or {}).items():
        overall = entry.get("baseline") or {}
        marker = " (frozen holdout)" if entry.get("is_frozen_holdout_horizon") else ""
        lines.append(
            f"- {horizon} month(s){marker}: status {entry.get('status')}, "
            f"MAE {_fmt(overall.get('mae_minor'))}, WAPE {_fmt(overall.get('wape'))}, "
            f"coverage {_fmt(overall.get('coverage'))}, origins {overall.get('n_origins', 'n/a')}"
        )
    lines.append("")
    lines.append("## By profile")
    for profile_id, entry in (report.get("by_profile") or {}).items():
        model = entry.get("baseline") or {}
        ets = entry.get("ets") or {}
        lines.append(
            f"- {profile_id} ({entry.get('split')}): baseline MAE {_fmt(model.get('mae_minor'))}, "
            f"WAPE {_fmt(model.get('wape'))}, coverage {_fmt(model.get('coverage'))}; "
            f"ETS MAE {_fmt(ets.get('mae_minor'))}"
        )
    lines.append("")
    lines.append("## By scenario")
    scenario = report.get("by_scenario") or {}
    lines.append(
        f"- {scenario.get('definition')} "
        f"({scenario.get('checks_passed')}/{scenario.get('checks_total')} checks passed)"
    )
    for scenario_id, entry in (scenario.get("scenarios") or {}).items():
        oracle = entry.get("deterministic_scenario_oracle") or {}
        statistical = entry.get("statistical_forecast_accuracy") or {}
        lines.append(
            f"- {scenario_id}: deterministic oracle {oracle.get('checks_passed')}/"
            f"{oracle.get('checks_total')} passed={oracle.get('passed')}; "
            f"statistical accuracy status={statistical.get('status')} "
            f"({statistical.get('reason')})"
        )
    lines.append("")
    lines.append("## Dimension coverage")
    for dimension, entry in (report.get("dimension_coverage") or {}).items():
        lines.append(f"- {dimension}: {json.dumps(entry, sort_keys=True)}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="JSON output path")
    parser.add_argument("--json", action="store_true", help="print the full JSON report")
    parser.add_argument("--no-write", action="store_true", help="do not write the JSON file")
    args = parser.parse_args(argv)

    settings = reload_settings()
    corpus = load_corpus(settings)
    report = evaluate_forecast(settings, corpus.forecast_holdouts)
    report["corpus_version"] = corpus.manifest.get("corpus_version", "corpus_v1")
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
        print(_readable(report))
    return 0 if report.get("status") == "RAN" else 2


if __name__ == "__main__":
    raise SystemExit(main())
