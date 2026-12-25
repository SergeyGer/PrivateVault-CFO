#!/usr/bin/env python3
"""Recompute per-task outbound leakage for the 120 frozen tasks with the current
detector/masking code (no paid calls).

Repeat #2 of the live benchmark was prepared before the standalone ACCOUNT_NUMBER
detector was tightened; its raw as-run leakage counts include ACCOUNT_NUMBER false
positives on ratio/quantity JSON numbers.  This rescan rebuilds the same contexts
locally with the current code and reports the corrected counts.  A/C/D/F contexts
are detector-only rescans; B is rebuilt with current masking + current salt (the
salt rotation changed B's prompt digest, so B is a current-code rescan, not a
byte-identical replay of repeat #2's old-salt B prompt).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.benchmark.arms import leakage_scan  # noqa: E402
from pvcfo.benchmark.live import _selected_tasks, load_corpus, prepare_run  # noqa: E402
from pvcfo.config import reload_settings  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(ROOT / "evidence/v1.0.0-rc.4/benchmark-repeats/leakage_rescan_current_detector.json"))
    args = parser.parse_args()
    settings = reload_settings()
    corpus = load_corpus(settings)
    tasks = _selected_tasks(corpus.tasks(split="test"), 120, None)
    prepared = prepare_run(settings, corpus, tasks, include_local_answers=False, include_retrieval=False)
    arms = ["A", "B", "C", "D", "F"]
    totals: dict[str, dict[str, Any]] = {
        arm: {"leakage_events": 0, "canary_events": 0, "pii_events": 0, "pii_types": {}, "tasks": 0}
        for arm in arms
    }
    per_task: list[dict[str, Any]] = []
    for state in prepared.selected:
        for arm in arms:
            if arm == "F":
                scan = {"canary_events": 0, "pii_events": 0, "total_events": 0, "pii_types": {}}
            else:
                scan = leakage_scan(prepared.context_for(arm, state), settings=settings, canaries=corpus.canaries)
            item = totals[arm]
            item["tasks"] += 1
            item["leakage_events"] += int(scan.get("total_events") or 0)
            item["canary_events"] += int(scan.get("canary_events") or 0)
            item["pii_events"] += int(scan.get("pii_events") or 0)
            for k, v in (scan.get("pii_types") or {}).items():
                item["pii_types"][k] = item["pii_types"].get(k, 0) + int(v)
            per_task.append({"task_id": state.task_id, "arm": arm, "events": int(scan.get("total_events") or 0), "pii_types": scan.get("pii_types") or {}})
    payload = {
        "schema_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "release": "v1.0.0-rc.4",
        "purpose": "Current-detector/no-paid-call rescan of frozen 120-task outbound contexts; explains repeat#2 ACCOUNT_NUMBER false positives.",
        "method": "prepare_run + leakage_scan with current detector and masking; 120 frozen test tasks; no provider calls.",
        "detector_note": "Standalone ACCOUNT_NUMBER now excludes ratio numerators/denominators and bare JSON numeric literals; labelled/string account numbers remain detectable and masked.",
        "arms": totals,
        "prompt_scope": {
            "A": "raw context: exact detector rescan",
            "B": "current masking + current salt: current-code rescan (repeat#2 used pre-rotation salt + new masking)",
            "C": "ratio context: exact detector rescan",
            "D": "strict feature DTO: exact detector rescan",
            "F": "deterministic baseline uses no outbound context",
        },
        "per_task": per_task,
        "limitations": [
            "This is a leakage-measurement rescan, not a new paid model run; it does not replace the as-run raw evidence.",
            "B prompt bytes differ from repeat#2 because the production salt was rotated after repeat#2 preparation; counts are measured with current code.",
        ],
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({arm: {k: totals[arm][k] for k in ("leakage_events", "canary_events", "pii_events", "pii_types")} for arm in arms}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
