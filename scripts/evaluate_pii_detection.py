#!/usr/bin/env python3
"""Detector recall report for PV-1101 / PV-1202 / AC-04.

Counts deterministic PII detections on frozen corpus ground-truth fields, on
seeded canary markers and on the rc.3 adversarial fixtures.  This is a detector
recall report, not a claim that arbitrary free-form names are detected; that
limitation is reported explicitly.

The frozen corpus is never modified.  Adversarial account-number, IBAN, card
and false-positive cases live in ``datasets/synthetic/adversarial``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.masking.detectors import detect_pii  # noqa: E402
from pvcfo.masking.masking import mask_text  # noqa: E402

SALT = "detector-recall-report-salt"
RELEASE = "v1.0.0-rc.3"


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _recall(samples: list[tuple[str, str]], expected: str) -> dict[str, Any]:
    rows = []
    hits = 0
    masked_hits = 0
    for label, value in samples:
        found = [(item.entity_type, item.start, item.end, item.value) for item in detect_pii(value, SALT)]
        ok = any(item[0] == expected for item in found)
        hits += 1 if ok else 0
        masked_ok = None
        if ok:
            masked_ok = value not in mask_text(value, SALT).masked_text
            masked_hits += 1 if masked_ok else 0
        rows.append(
            {
                "label": label,
                "value_sha256": _sha256(value),
                "expected": expected,
                "detected": ok,
                "masked_ok": masked_ok,
                "types": sorted({item[0] for item in found}),
            }
        )
    return {
        "n": len(samples),
        "hits": hits,
        "recall": round(hits / len(samples), 6) if samples else None,
        "masked_hits": masked_hits,
        "masked_recall": round(masked_hits / hits, 6) if hits else None,
        "samples": rows,
    }


def _load_adversarial(path: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        case = json.loads(line)
        if not isinstance(case, dict) or "text" not in case:
            raise ValueError(f"{path}:{line_number} is not a valid adversarial case")
        cases.append(case)
    return cases


def _evaluate_adversarial(path: Path) -> dict[str, Any]:
    cases = _load_adversarial(path)
    classes: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    non_pii_cases = 0
    non_pii_false_positives = 0
    for case in cases:
        text = str(case["text"])
        expected = sorted({str(item) for item in case.get("expected_types", [])})
        found = detect_pii(text, SALT)
        detected = sorted({item.entity_type for item in found})
        exact = detected == expected
        masked = mask_text(text, SALT).masked_text
        mask_ok = all(item.value not in masked for item in found)
        row = {
            "case_id": case.get("case_id"),
            "class": case.get("class"),
            "text_sha256": _sha256(text),
            "expected_types": expected,
            "detected_types": detected,
            "exact": exact,
            "masked_values_absent": mask_ok,
        }
        rows.append(row)
        cls = str(case.get("class") or "unknown")
        bucket = classes.setdefault(cls, {"n": 0, "hits": 0, "masked_ok": 0})
        bucket["n"] += 1
        bucket["hits"] += 1 if exact else 0
        bucket["masked_ok"] += 1 if mask_ok and found else 0
        if not expected:
            non_pii_cases += 1
            if detected:
                non_pii_false_positives += 1
    for bucket in classes.values():
        bucket["recall"] = round(bucket["hits"] / bucket["n"], 6) if bucket["n"] else None
    return {
        "fixture": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
        "n": len(cases),
        "exact_hits": sum(1 for row in rows if row["exact"]),
        "exact_rate": round(sum(1 for row in rows if row["exact"]) / len(cases), 6) if cases else None,
        "classes": classes,
        "non_pii": {
            "n": non_pii_cases,
            "false_positive_cases": non_pii_false_positives,
            "false_positive_rate": round(non_pii_false_positives / non_pii_cases, 6)
            if non_pii_cases
            else None,
            "false_positive_case_ids": [
                row["case_id"] for row in rows if not row["expected_types"] and row["detected_types"]
            ],
        },
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default=str(ROOT / "datasets/synthetic/corpus_v1"))
    parser.add_argument(
        "--adversarial",
        default=str(ROOT / "datasets/synthetic/adversarial/pii_detection_cases.jsonl"),
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "evidence/v1.0.0-rc.3/metrics/pii_detector_recall.json"),
    )
    args = parser.parse_args(argv)
    root = Path(args.corpus)
    profiles = json.loads((root / "profiles.json").read_text())["profiles"]
    accounts = json.loads((root / "accounts.json").read_text())
    if isinstance(accounts, dict):
        accounts = accounts.get("accounts", [])
    groups: dict[str, list[tuple[str, str]]] = {
        "email": [],
        "phone": [],
        "address": [],
        "full_name": [],
        "iban": [],
        "swift": [],
        "account_number": [],
    }
    for profile in profiles:
        profile_id = profile["profile_id"]
        for field in ("email", "phone", "address", "full_name"):
            if profile.get(field):
                groups[field].append((f"{profile_id}:{field}", str(profile[field])))
    for account in accounts:
        key = account.get("account_key", "?")
        for field, name in (("iban", "iban"), ("bic", "swift"), ("account_number", "account_number")):
            if account.get(field):
                groups[name].append((f"{key}:{field}", str(account[field])))
    labeled_accounts = [
        (f"{label}:labeled", f"Account number: {value}") for label, value in groups["account_number"]
    ]
    results = {
        "email": _recall(groups["email"], "EMAIL"),
        "phone": _recall(groups["phone"], "PHONE"),
        "address": _recall(groups["address"], "ADDRESS"),
        "iban": _recall(groups["iban"], "IBAN"),
        "swift": _recall(groups["swift"], "SWIFT"),
        "full_name": _recall(groups["full_name"], "PERSON"),
        "account_number": _recall(groups["account_number"], "ACCOUNT_NUMBER"),
        "account_number_labeled": _recall(labeled_accounts, "ACCOUNT_NUMBER"),
    }
    canaries = sorted({f"CANARY-PII-{p['profile_id']}-{i:02d}" for p in profiles for i in (1, 2, 3)})
    canary_rows = []
    canary_hits = 0
    canary_mask_hits = 0
    for value in canaries:
        found = [item.entity_type for item in detect_pii(value, SALT)]
        ok = "PERSON" in found
        canary_hits += 1 if ok else 0
        masked_ok = value not in mask_text(value, SALT).masked_text
        canary_mask_hits += 1 if masked_ok else 0
        canary_rows.append(
            {
                "marker_sha256": _sha256(value),
                "detected": ok,
                "masked_ok": masked_ok,
                "types": sorted(set(found)),
            }
        )
    adversarial = _evaluate_adversarial(Path(args.adversarial))
    structured = {
        key: results[key] for key in ("email", "phone", "address", "iban", "swift", "account_number")
    }
    n_structured = sum(v["n"] for v in structured.values())
    hits_structured = sum(v["hits"] for v in structured.values())
    mask_structured = sum(v["masked_hits"] for v in structured.values())
    payload = {
        "schema_version": "1.1",
        "generated_at": datetime.now(UTC).isoformat(),
        "release": RELEASE,
        "purpose": "AC-04 / PV-1202 detector recall report; ST-06/ST-10 measure outbound/log canary leaks separately.",
        "n": n_structured + len(canaries) + adversarial["n"],
        "seeded_canaries": {
            "n": len(canaries),
            "hits": canary_hits,
            "recall": round(canary_hits / len(canaries), 6) if canaries else None,
            "masked_hits": canary_mask_hits,
            "samples": canary_rows,
        },
        "structured_pii": {
            k: {kk: vv for kk, vv in v.items() if kk != "samples"} for k, v in structured.items()
        },
        "structured_pii_n": n_structured,
        "structured_pii_hits": hits_structured,
        "structured_pii_recall": round(hits_structured / n_structured, 6) if n_structured else None,
        "structured_pii_masked_hits": mask_structured,
        "structured_pii_masked_recall": round(mask_structured / hits_structured, 6)
        if hits_structured
        else None,
        "free_text_full_name": {
            kk: vv for kk, vv in results["full_name"].items() if kk != "samples"
        },
        "account_number": {
            kk: vv for kk, vv in results["account_number"].items() if kk != "samples"
        },
        "account_number_labeled": {
            kk: vv for kk, vv in results["account_number_labeled"].items() if kk != "samples"
        },
        "account_number_canaries": {
            "n": results["account_number"]["n"],
            "bare_hits": results["account_number"]["hits"],
            "bare_recall": results["account_number"]["recall"],
            "labeled_hits": results["account_number_labeled"]["hits"],
            "labeled_recall": results["account_number_labeled"]["recall"],
            "target": 1.0,
            "target_met": results["account_number"]["recall"] == 1.0
            and results["account_number_labeled"]["recall"] == 1.0,
        },
        "adversarial": adversarial,
        "detector_recall": {
            "seeded_canaries": round(canary_hits / len(canaries), 6) if canaries else None,
            "structured_pii": round(hits_structured / n_structured, 6) if n_structured else None,
            "free_text_full_name": results["full_name"]["recall"],
            "account_number": results["account_number"]["recall"],
            "account_number_labeled": results["account_number_labeled"]["recall"],
            "adversarial_exact": adversarial["exact_rate"],
            "non_pii_false_positive_rate": adversarial["non_pii"]["false_positive_rate"],
        },
        "limitations": [
            "Name detection is limited to the seeded canary pattern, header context and explicit PERSON recognizer; arbitrary free-form holder names are not detected (free_text_full_name recall reported).",
            "Standalone account numbers are detected as 8-9 contiguous digits when no date/amount/reference/IBAN shape applies. Bare numeric identifiers are inherently ambiguous; a small false-positive trade-off is accepted to avoid unmasked account canaries.",
            "The non-PII false-positive sample is a small hand-written adversarial fixture set, not a statistical estimate over real statements.",
            "Canary markers are opaque test strings; recall is measured on the seeded PERSON-detectable canary format.",
            "This report does not replace ST-06/ST-10 zero-leak checks.",
        ],
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(out),
                "n": payload["n"],
                "detector_recall": payload["detector_recall"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
