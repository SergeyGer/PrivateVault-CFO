"""Acceptance coverage for AC-01 ingestion evidence and OCR reference parsing."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
METRICS = ROOT / "evidence" / "v1.0.0-rc.3" / "metrics" / "ingestion_acceptance.json"
MANIFEST = ROOT / "datasets" / "synthetic" / "corpus_v1" / "manifest.json"


def _statement_text(reference: str) -> str:
    return "\n".join(
        [
            "ATLAS BANK PLC",
            "CREDIT CARD STATEMENT",
            "Account holder: Synthetic Test",
            "IBAN: GB29 ATLS 6016 1331 9268 19",
            "BIC: ATLSGB2LXXX",
            "Account number: 31926819",
            "Statement period: 01 Jun 2026 - 30 Jun 2026",
            "Currency: EUR",
            "Previous balance: 1,079.44 EUR",
            "Closing balance: 1,048.84 EUR",
            f"15 Jun 2026 | 15 Jun 2026 | TaxiFunk | Transport | Ref: {reference} | 30.60",
            "End of statement",
        ]
    )


def test_ocr_reference_digit_whitespace_is_normalized():
    from pvcfo.ingestion import parsers

    ocr_text = _statement_text("ATL-CC-2026-0001 84")
    pages = [
        parsers.SourcePage(
            number=1, text=ocr_text, method="ocr", confidence=0.95, start=0
        )
    ]
    draft = parsers.parse_statement(
        pages, "atlas_credit", full_text=ocr_text, confidence=0.95
    )
    assert draft.supported
    assert [row.reference for row in draft.rows] == ["ATL-CC-2026-000184"]

    text_pages = [
        parsers.SourcePage(
            number=1, text=ocr_text, method="text", confidence=1.0, start=0
        )
    ]
    text_draft = parsers.parse_statement(
        text_pages, "atlas_credit", full_text=ocr_text, confidence=1.0
    )
    assert text_draft.rows[0].reference == "ATL-CC-2026-0001 84"


def test_official_ingestion_acceptance_metrics():
    assert METRICS.is_file(), (
        "AC-01 evidence is missing; run scripts/run_acceptance_ingestion.py "
        "for the official rc.3 acceptance"
    )
    metrics = json.loads(METRICS.read_text(encoding="utf-8"))
    assert metrics["all_statements_accepted"] is True
    assert metrics["statements_total"] == 859
    assert metrics["statements_accepted"] == 859
    assert metrics["statements_reconciled"] == 859
    assert metrics["reconciled_pct"] == 100.0
    assert metrics["scanned_statements_total"] == 23
    assert metrics["scanned_statements_reconciled"] == 23
    assert metrics["original_currency_ok"] is True
    assert metrics["duplicate_postings_total"] == 0
    assert metrics["reimport_duplicate_postings"] == 0
    assert metrics["overlap_duplicate_postings"] == 0
    assert metrics["concurrency_duplicate_postings"] == 0
    assert metrics["failures"] == []
    assert metrics["text_statements_total"] == 816
    assert metrics["csv_exports_total"] == 20
    assert metrics["all_statement_like_documents_accepted"] is True
    assert metrics["ledger_transactions_expected"] == 8636
    assert metrics["ledger_transactions_matched"] == 8636
    assert metrics["scanned_ocr_coverage"]["ocr_coverage_pct"] == 100.0
    expected_manifest = hashlib.sha256(MANIFEST.read_bytes()).hexdigest()
    assert metrics["corpus_manifest_sha256"] == expected_manifest
    assert len(str(metrics["commit"])) == 40
    for key in ("concurrency", "reimport", "overlap"):
        assert metrics[key]
    assert metrics["concurrency"]["ok"] is True
    assert (ROOT / "evidence/v1.0.0-rc.3/acceptance/ingestion/report.json").is_file()


@pytest.mark.slow
def test_acceptance_ingestion_mini_profile_p06(tmp_path):
    evidence_dir = tmp_path / "evidence"
    metrics_path = tmp_path / "metrics.json"
    command = [
        sys.executable,
        str(SCRIPTS / "run_acceptance_ingestion.py"),
        "--profiles",
        "P06",
        "--no-scanned",
        "--evidence-dir",
        str(evidence_dir),
        "--metrics-path",
        str(metrics_path),
        "--workers",
        "1",
    ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, (
        result.stdout[-4000:] + "\n" + result.stderr[-4000:]
    )
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert metrics["all_statements_accepted"] is True
    assert metrics["statements_total"] == 50
    assert metrics["statements_accepted"] == 50
    assert metrics["statements_reconciled"] == 50
    assert metrics["scanned_statements_total"] == 0
    assert metrics["duplicate_postings_total"] == 0
    assert metrics["failures"] == []
    assert metrics["concurrency"]["ok"] is True
    assert (evidence_dir / "report.json").is_file()
    assert (evidence_dir / "statements.jsonl").is_file()
    assert (evidence_dir / "run.log").is_file()
