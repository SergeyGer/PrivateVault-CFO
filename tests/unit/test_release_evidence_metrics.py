"""Unit tests for the release evidence/metrics scripts (no OCR execution)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import check_evidence_integrity as integrity  # noqa: E402


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(f"pvcfo_script_{name}", SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ocr = _load_script("evaluate_ocr_accuracy")
classification = _load_script("evaluate_classification")
acceptance = _load_script("acceptance_matrix")


def _row(**overrides):
    base = {
        "booking_date": "2025-03-01",
        "value_date": "2025-03-01",
        "amount_minor": -120822,
        "currency": "EUR",
        "counterparty": "Wohnbau AG",
        "description": "Lastschrift",
        "reference": "NB-2025-000287",
    }
    base.update(overrides)
    return base


def test_row_alignment_matches_order_and_reports_missing_rows() -> None:
    expected = [_row(), _row(reference="NB-2025-000288", amount_minor=-6556)]
    predicted = [_row()]
    pairs, unmatched_expected, unmatched_predicted = ocr.align_rows(expected, predicted)
    assert pairs == [(0, 0)]
    assert unmatched_expected == [1]
    assert unmatched_predicted == []


def test_missing_monetary_field_counts_as_error() -> None:
    expected = [_row()]
    predicted = [_row(amount_minor=None)]
    pairs, unmatched_expected, unmatched_predicted = ocr.align_rows(expected, predicted)
    assert pairs == [(0, 0)] and not unmatched_expected and not unmatched_predicted
    counts = ocr._empty_counts()
    ocr._accumulate_alignment(counts, expected, predicted, pairs, [], [])
    summary = ocr.summarise_counts(counts)
    amount = summary["fields"]["amount_minor"]
    assert amount["tp"] == 0 and amount["fn"] == 1 and amount["fp"] == 0
    assert amount["recall"] == 0.0 and amount["precision"] == 0.0
    assert summary["rows"]["exact_matches"] == 0


def test_text_comparison_normalises_whitespace_and_case() -> None:
    assert ocr.values_equal("counterparty", "  Café   Nord ", "café nord")
    assert not ocr.values_equal("reference", "NB-1", "NB-2")


def test_summarise_counts_computes_row_level_and_group_metrics() -> None:
    expected = [_row(reference="NB-1"), _row(reference="NB-2")]
    predicted = [_row(reference="NB-1"), _row(reference="NB-3")]
    pairs, unmatched_expected, unmatched_predicted = ocr.align_rows(expected, predicted)
    counts = ocr._empty_counts()
    ocr._accumulate_alignment(counts, expected, predicted, pairs, unmatched_expected, unmatched_predicted)
    summary = ocr.summarise_counts(counts)
    assert summary["rows"]["expected"] == 2
    assert summary["rows"]["exact_matches"] == 1
    assert summary["rows"]["exact_match_rate"] == 0.5
    assert summary["fields"]["amount_minor"]["precision"] == 1.0
    assert summary["fields"]["reference"]["tp"] == 1
    assert summary["fields"]["reference"]["fp"] == 1
    assert summary["groups"]["monetary"]["recall"] == 1.0


def test_classification_metrics_treat_abstention_as_miss() -> None:
    metrics = classification.compute_metrics(
        ["a", "a", "b", "b", "c"],
        ["a", "b", "b", "b", "uncategorized"],
    )
    assert metrics["n"] == 5
    assert metrics["accuracy"] == 0.6
    assert metrics["unknown_rate"] == 0.2
    assert metrics["coverage"] == 0.8
    assert metrics["macro_f1_supported_labels"] == pytest.approx((2 / 3 + 0.8 + 0.0) / 3, abs=1e-6)
    assert metrics["macro_f1"] == pytest.approx((2 / 3 + 0.8 + 0.0 + 0.0) / 4, abs=1e-6)
    classes = {item["label"]: item for item in metrics["per_class"]}
    assert classes["uncategorized"]["support"] == 0
    assert classes["uncategorized"]["f1"] == 0.0
    assert sum(sum(row) for row in metrics["confusion_matrix"]) == metrics["n"]


def test_checksum_verification_detects_mismatch(tmp_path: Path) -> None:
    target = tmp_path / "artifact.txt"
    target.write_text("content", encoding="utf-8")
    (tmp_path / "checksums.sha256").write_text("0" * 64 + "  artifact.txt\n", encoding="utf-8")
    result = integrity._verify_checksum_file(tmp_path / "checksums.sha256", tmp_path)
    assert result["exists"] is True
    assert result["mismatches"] == ["artifact.txt"]
    assert result["missing"] == []


def test_fixture_check_verifies_each_listed_file_hash(tmp_path: Path) -> None:
    item = tmp_path / "statement.txt"
    item.write_text("synthetic", encoding="utf-8")
    manifest = {
        "corpus_version": "test_v1",
        "files": [{"path": "statement.txt", "sha256": integrity._sha256(item), "bytes": item.stat().st_size}],
        "counts": {"documents": 1},
    }
    (tmp_path / "manifest.json").write_text(integrity.json.dumps(manifest), encoding="utf-8")
    result = integrity.check_fixture(tmp_path, None)
    assert result["files_verified"] == 1
    assert result["files_listed"] == 1
    assert result["files_mismatched_count"] == 0
    item.write_text("tampered", encoding="utf-8")
    result = integrity.check_fixture(tmp_path, None)
    assert result["files_verified"] == 0
    assert result["files_mismatched_count"] == 1


def test_artifact_checks_detect_missing_and_bad_bytes(tmp_path: Path) -> None:
    payload = tmp_path / "junit.xml"
    payload.write_text("<testsuites/>", encoding="utf-8")
    manifest = {
        "artifacts": [
            {"path": "junit.xml", "sha256": integrity._sha256(payload), "bytes": payload.stat().st_size},
            {"path": "missing.txt", "sha256": "0" * 64, "bytes": 1},
        ]
    }
    result = integrity._artifact_checks(tmp_path, manifest)
    assert result["declared"] == 2
    assert result["mismatches"] == [{"path": "missing.txt", "reason": "missing"}]


def test_playwright_log_parsing_and_command_display(tmp_path: Path) -> None:
    log = tmp_path / "stdout.log"
    log.write_text("Running 10 tests using 1 worker\n\n  10 passed (2.7m)\n", encoding="utf-8")
    parsed = acceptance._parse_playwright_log(log)
    assert parsed == {"running": 10, "passed": 10, "failed": None}
    rendered = acceptance._command_display([[str(ROOT / ".venv" / "bin" / "python"), "scripts/run_benchmark.py"]])
    assert rendered == [".venv/bin/python scripts/run_benchmark.py"]
