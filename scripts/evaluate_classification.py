#!/usr/bin/env python3
"""Evaluate the deterministic transaction classifier on the frozen corpus.

The production entry point ``pvcfo.rag.classify.classify_transaction`` is called
with the local Ollama path explicitly disabled, so the evaluation measures the
deterministic rules only and never contacts a model.  Ground-truth labels are
the ``category`` field of ``transactions.jsonl``.  The primary evaluation uses
the profile-disjoint held-out split from ``splits.json`` (P09/P10 in
``corpus_v1``); every held-out row is scored.

Outputs the full classification report (accuracy, macro-F1, per-class
precision/recall/F1, confusion matrix, abstention/unknown rate, coverage, label
source) and a sanitized log.  Only category identifiers and aggregate counts
are written.

Usage::

    .venv/bin/python scripts/evaluate_classification.py
    .venv/bin/python scripts/evaluate_classification.py --split dev
    .venv/bin/python scripts/evaluate_classification.py --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.config import get_settings  # noqa: E402
from pvcfo.core.categories import TAXONOMY_VERSION  # noqa: E402
from pvcfo.rag.classify import RULE_MODEL_ID, classify_transaction  # noqa: E402

DEFAULT_CORPUS = ROOT / "datasets" / "synthetic" / "corpus_v1"
DEFAULT_RELEASE = "v1.0.0-rc.4"
DEFAULT_OUTPUT = ROOT / "evidence" / DEFAULT_RELEASE / "metrics" / "classification.json"
UNKNOWN = "uncategorized"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_info() -> dict[str, Any]:
    def git(*args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
            )
        except OSError:
            return None
        return proc.stdout.strip() if proc.returncode == 0 else None

    return {"commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain"))}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _safe_message(value: object) -> str:
    text = str(value).replace("\r", " ").replace("\n", " ").strip()
    return text[:200]


def safe_div(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def compute_metrics(
    true_labels: list[str], predicted_labels: list[str]
) -> dict[str, Any]:
    """Compute accuracy, macro-F1, per-class scores and a confusion matrix."""

    if len(true_labels) != len(predicted_labels):
        raise ValueError("true and predicted label lists must have the same length")
    n = len(true_labels)
    if n == 0:
        raise ValueError("metrics require at least one labelled row")
    labels = sorted(set(true_labels) | set(predicted_labels))
    matrix = [[0 for _ in labels] for _ in labels]
    index = {label: position for position, label in enumerate(labels)}
    for truth, predicted in zip(true_labels, predicted_labels, strict=True):
        matrix[index[truth]][index[predicted]] += 1

    per_class: list[dict[str, Any]] = []
    for label in labels:
        position = index[label]
        tp = matrix[position][position]
        support = sum(matrix[position])
        predicted = sum(row[position] for row in matrix)
        fp = predicted - tp
        fn = support - tp
        precision = safe_div(tp, predicted)
        recall = safe_div(tp, support)
        f1 = safe_div(2 * precision * recall, precision + recall)
        per_class.append(
            {
                "label": label,
                "support": support,
                "predicted": predicted,
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "precision": round(precision, 6),
                "recall": round(recall, 6),
                "f1": round(f1, 6),
            }
        )
    true_label_set = set(true_labels)
    supported = [item["f1"] for item in per_class if item["label"] in true_label_set]
    all_f1 = [item["f1"] for item in per_class]
    correct = sum(1 for truth, predicted in zip(true_labels, predicted_labels, strict=True) if truth == predicted)
    unknown = sum(1 for predicted in predicted_labels if predicted == UNKNOWN)
    true_unknown = sum(1 for truth in true_labels if truth == UNKNOWN)
    label_counts = Counter(true_labels)
    majority_accuracy = safe_div(max(label_counts.values()), n)
    return {
        "n": n,
        "accuracy": round(correct / n, 6),
        "macro_f1": round(sum(all_f1) / len(all_f1), 6),
        "macro_f1_supported_labels": round(sum(supported) / len(supported), 6) if supported else 0.0,
        "labels": labels,
        "label_count": len(labels),
        "per_class": per_class,
        "confusion_matrix": matrix,
        "coverage": round(safe_div(n - unknown, n), 6),
        "unknown_rate": round(unknown / n, 6),
        "unknown_predictions": unknown,
        "unknown_labels": true_unknown,
        "majority_class_baseline_accuracy": round(majority_accuracy, 6),
        "correct": correct,
    }


def _log_line(timestamp: str, message: str) -> str:
    return f"[{timestamp}] {_safe_message(message)}"


def _select_rows(
    corpus: Path, split_name: str
) -> tuple[list[dict[str, Any]], list[str], dict[str, Any]]:
    splits_path = corpus / "splits.json"
    splits_payload = json.loads(splits_path.read_text(encoding="utf-8"))
    splits = splits_payload.get("splits") or {}
    if split_name == "all":
        profiles = sorted({str(row.get("profile_id")) for row in _read_jsonl(corpus / "transactions.jsonl")})
        split_source = "all"
    elif split_name in splits:
        profiles = [str(item) for item in splits[split_name]]
        split_source = f"splits.json:{split_name}"
    else:
        raise SystemExit(f"split {split_name!r} is not present in {splits_path}")
    rows = _read_jsonl(corpus / "transactions.jsonl")
    selected = [row for row in rows if str(row.get("profile_id")) in set(profiles)]
    metadata = {
        "split": split_name,
        "split_source": split_source,
        "profiles": profiles,
        "split_policy": splits_payload.get("policy"),
        "corpus_version": splits_payload.get("corpus_version"),
        "splits": splits,
    }
    return selected, profiles, metadata


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", default=str(DEFAULT_CORPUS), help="frozen synthetic corpus directory")
    parser.add_argument("--release", default=DEFAULT_RELEASE, help="release identifier under evidence/")
    parser.add_argument("--output", default=None, help="JSON output path (default: evidence/<release>/metrics/classification.json)")
    parser.add_argument("--log", default=None, help="sanitized log path (default: alongside JSON)")
    parser.add_argument(
        "--split",
        default="test",
        choices=("test", "dev", "train", "all"),
        help="profile split to evaluate (default: held-out test)",
    )
    parser.add_argument("--dry-run", action="store_true", help="show the selection and label counts without classifying")
    args = parser.parse_args(argv)

    corpus = Path(args.corpus).resolve()
    output = Path(args.output).resolve() if args.output else (ROOT / "evidence" / args.release / "metrics" / "classification.json").resolve()
    log_path = Path(args.log).resolve() if args.log else output.with_suffix(".log")
    rows, profiles, split_metadata = _select_rows(corpus, args.split)
    if not rows:
        print("no labelled transactions matched the selection", file=sys.stderr)
        return 2
    label_counts = Counter(str(row.get("category")) for row in rows)
    if args.dry_run:
        print(
            json.dumps(
                {
                    "corpus": str(corpus),
                    "corpus_version": split_metadata["corpus_version"],
                    "split": split_metadata["split"],
                    "profiles": profiles,
                    "n": len(rows),
                    "labels": dict(sorted(label_counts.items())),
                    "label_source": "transactions.jsonl:category",
                    "split_source": split_metadata["split_source"],
                    "output": str(output),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    settings = get_settings().model_copy(update={"local_llm_provider": "none"})
    started_at = _now()
    started = time.perf_counter()
    true_labels: list[str] = []
    predicted_labels: list[str] = []
    source_counts: Counter[str] = Counter()
    model_ids: Counter[str] = Counter()
    taxonomy_versions: Counter[str] = Counter()
    above_threshold = 0
    errors: list[dict[str, Any]] = []
    for row in rows:
        truth = str(row.get("category"))
        if not truth:
            errors.append(
                {
                    "tx_key": row.get("tx_key"),
                    "code": "missing_label",
                    "message": "transaction has no category label",
                }
            )
            continue
        try:
            result = classify_transaction(
                row.get("counterparty"),
                row.get("description"),
                amount_minor=row.get("statement_amount_minor"),
                currency=row.get("currency"),
                settings=settings,
            )
        except Exception as exc:  # noqa: BLE001 - failures are reported, never dropped silently
            errors.append(
                {
                    "tx_key": row.get("tx_key"),
                    "code": type(exc).__name__,
                    "message": _safe_message(exc),
                }
            )
            continue
        predicted = str(result.category)
        true_labels.append(truth)
        predicted_labels.append(predicted)
        source_counts[str(result.source)] += 1
        model_ids[str(result.model_id)] += 1
        taxonomy_versions[str(result.taxonomy_version)] += 1
        if float(result.confidence) >= 0.70:
            above_threshold += 1
    runtime = time.perf_counter() - started
    if not true_labels:
        print("classifier produced no scored rows", file=sys.stderr)
        return 2
    metrics = compute_metrics(true_labels, predicted_labels)
    n = metrics["n"]
    non_rule = sum(count for source, count in source_counts.items() if source != "rule")
    report = {
        "schema_version": "1.0",
        "generated_at": _now(),
        "release": args.release,
        "metric": "transaction_classification",
        "status": "completed" if not errors else "completed_with_errors",
        "classifier": {
            "entry_point": "pvcfo.rag.classify.classify_transaction",
            "deterministic_only": True,
            "local_llm_provider": settings.local_llm_provider,
            "model_ids": dict(sorted(model_ids.items())),
            "taxonomy_versions": dict(sorted(taxonomy_versions.items())),
            "rule_model_id": RULE_MODEL_ID,
            "taxonomy_version": TAXONOMY_VERSION,
            "source_counts": dict(sorted(source_counts.items())),
        },
        "label_source": {
            "path": "transactions.jsonl",
            "field": "category",
            "description": "frozen synthetic corpus ground-truth category label",
        },
        "split": split_metadata,
        "corpus": {
            "path": str(corpus.relative_to(ROOT)) if corpus.is_relative_to(ROOT) else str(corpus),
            "version": split_metadata["corpus_version"],
            "manifest_sha256": _sha256_file(corpus / "manifest.json"),
        },
        "label_distribution": dict(sorted(label_counts.items())),
        "n_rows_selected": len(rows),
        "n_rows_scored": n,
        "rows_skipped": len(rows) - n,
        "errors": errors,
        "metrics": metrics,
        "confidence": {
            "rows_at_or_above_0_70": above_threshold,
            "share_at_or_above_0_70": round(above_threshold / n, 6),
        },
        "criteria": {
            "ac03": {
                "threshold_macro_f1": 0.90,
                "macro_f1": metrics["macro_f1"],
                "macro_f1_supported_labels": metrics["macro_f1_supported_labels"],
                "met": metrics["macro_f1"] >= 0.90,
                "note": (
                    "macro-F1 is averaged over the union of true and predicted labels; "
                    "predicted-only labels (including uncategorized abstentions) contribute F1=0"
                ),
            }
        },
        "runtime_seconds": round(runtime, 3),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "git": _git_info(),
            "command": ["python", *[str(arg).replace(sys.executable, "python") for arg in sys.argv[1:]]],
            "sanitized": True,
            "note": "Only category identifiers and aggregate counts are stored; no transaction text.",
        },
    }
    if non_rule:
        report["status"] = "failed"
        report["errors"].append(
            {
                "code": "non_rule_classification",
                "message": f"{non_rule} rows were classified by a non-rule source despite the deterministic-only setting",
            }
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    log_lines = [
        _log_line(started_at, "classification evaluation start"),
        _log_line(
            started_at,
            " ".join(
                [
                    f"corpus={split_metadata['corpus_version']}",
                    f"split={split_metadata['split']}",
                    f"profiles={','.join(profiles)}",
                    f"n={n}",
                    "label_source=transactions.jsonl:category",
                    f"local_llm_provider={settings.local_llm_provider}",
                ]
            ),
        ),
        _log_line(
            _now(),
            " ".join(
                [
                    "summary",
                    f"accuracy={metrics['accuracy']}",
                    f"macro_f1={metrics['macro_f1']}",
                    f"macro_f1_supported_labels={metrics['macro_f1_supported_labels']}",
                    f"coverage={metrics['coverage']}",
                    f"unknown_rate={metrics['unknown_rate']}",
                    f"errors={len(errors)}",
                    f"runtime_seconds={round(runtime, 3)}",
                ]
            ),
        ),
    ]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(output),
                "log": str(log_path),
                "split": split_metadata["split"],
                "profiles": profiles,
                "n": n,
                "accuracy": metrics["accuracy"],
                "macro_f1": metrics["macro_f1"],
                "macro_f1_supported_labels": metrics["macro_f1_supported_labels"],
                "coverage": metrics["coverage"],
                "unknown_rate": metrics["unknown_rate"],
                "runtime_seconds": round(runtime, 3),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
