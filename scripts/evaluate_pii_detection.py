#!/usr/bin/env python3
"""Detector recall report for PV-1101 / AC-04.

Counts deterministic PII detections on frozen corpus ground-truth fields and on
seeded canary markers.  This is a detector recall report, not a claim that
arbitrary free-form names are detected; that limitation is reported explicitly.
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

from pvcfo.masking.detectors import detect_pii  # noqa: E402

SALT = "detector-recall-report-salt"


def _recall(samples: list[tuple[str, str]], expected: str) -> dict[str, Any]:
    rows = []
    hits = 0
    for label, value in samples:
        found = [(item.entity_type, item.start, item.end, item.value) for item in detect_pii(value, SALT)]
        ok = any(item[0] == expected for item in found)
        hits += 1 if ok else 0
        rows.append({"label": label, "value_sha256": __import__("hashlib").sha256(value.encode()).hexdigest(), "expected": expected, "detected": ok, "types": sorted({item[0] for item in found})})
    return {"n": len(samples), "hits": hits, "recall": round(hits / len(samples), 6) if samples else None, "samples": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default=str(ROOT / "datasets/synthetic/corpus_v1"))
    parser.add_argument("--output", default=str(ROOT / "evidence/v1.0.0-rc.2/metrics/pii_detector_recall.json"))
    args = parser.parse_args(argv)
    root = Path(args.corpus)
    profiles = json.loads((root / "profiles.json").read_text())["profiles"]
    accounts = json.loads((root / "accounts.json").read_text())
    if isinstance(accounts, dict):
        accounts = accounts.get("accounts", [])
    groups: dict[str, list[tuple[str, str]]] = {"email": [], "phone": [], "address": [], "full_name": [], "iban": [], "swift": [], "account_number": []}
    for p in profiles:
        pid = p["profile_id"]
        for field in ("email", "phone", "address", "full_name"):
            if p.get(field):
                groups[field].append((f"{pid}:{field}", str(p[field])))
    for a in accounts:
        key = a.get("account_key", "?")
        for field, name in (("iban", "iban"), ("bic", "swift"), ("account_number", "account_number")):
            if a.get(field):
                groups[name].append((f"{key}:{field}", str(a[field])))
    results = {
        "email": _recall(groups["email"], "EMAIL"),
        "phone": _recall(groups["phone"], "PHONE"),
        "address": _recall(groups["address"], "ADDRESS"),
        "iban": _recall(groups["iban"], "IBAN"),
        "swift": _recall(groups["swift"], "SWIFT"),
        "full_name": _recall(groups["full_name"], "PERSON"),
        "account_number": _recall(groups["account_number"], "ACCOUNT_NUMBER"),
    }
    canaries = sorted({f"CANARY-PII-{p['profile_id']}-{i:02d}" for p in profiles for i in (1, 2, 3)})
    canary_rows = []
    canary_hits = 0
    for value in canaries:
        found = [item.entity_type for item in detect_pii(value, SALT)]
        ok = "PERSON" in found
        canary_hits += 1 if ok else 0
        canary_rows.append({"marker_sha256": __import__("hashlib").sha256(value.encode()).hexdigest(), "detected": ok, "types": sorted(set(found))})
    structured = {k: results[k] for k in ("email", "phone", "address", "iban", "swift")}
    n_structured = sum(v["n"] for v in structured.values())
    hits_structured = sum(v["hits"] for v in structured.values())
    payload = {
        "schema_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "release": "v1.0.0-rc.2",
        "purpose": "AC-04 detector recall report; no outbound/log canary leaks are measured by ST-06/ST-10.",
        "n": n_structured + len(canaries),
        "seeded_canaries": {"n": len(canaries), "hits": canary_hits, "recall": round(canary_hits / len(canaries), 6) if canaries else None, "samples": canary_rows},
        "structured_pii": {k: {kk: vv for kk, vv in v.items() if kk != "samples"} for k, v in structured.items()},
        "structured_pii_n": n_structured,
        "structured_pii_hits": hits_structured,
        "structured_pii_recall": round(hits_structured / n_structured, 6) if n_structured else None,
        "free_text_full_name": {kk: vv for kk, vv in results["full_name"].items() if kk != "samples"},
        "account_number": {kk: vv for kk, vv in results["account_number"].items() if kk != "samples"},
        "detector_recall": {
            "seeded_canaries": round(canary_hits / len(canaries), 6) if canaries else None,
            "structured_pii": round(hits_structured / n_structured, 6) if n_structured else None,
            "free_text_full_name": results["full_name"]["recall"],
            "account_number": results["account_number"]["recall"],
        },
        "limitations": [
            "Name detection is limited to the seeded canary pattern and explicit PERSON recognizer; arbitrary free-form holder names are not detected (free_text_full_name recall reported).",
            "Account numbers are reported separately; IBAN/SWIFT/EMAIL/PHONE/ADDRESS are the structured detector classes measured.",
            "Canary markers are opaque test strings; recall is measured on the seeded PERSON-detectable canary format.",
            "This report does not replace ST-06/ST-10 zero-leak checks.",
        ],
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(out), "n": payload["n"], "detector_recall": payload["detector_recall"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
