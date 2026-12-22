"""API-level ingestion smoke test (multipart upload → worker → review)."""

from __future__ import annotations

import json

from pvcfo.db.session import session_scope
from pvcfo.ingestion import service
from tests.fixtures.ingestion import helpers as h


def _auth(settings) -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.api_token}"}


def _create_account(settings) -> str:
    with session_scope(settings) as session:
        return h.make_account(session).id


def test_import_upload_processing_listing_and_review_api(client, settings):
    headers = _auth(settings)
    account_id = _create_account(settings)
    mapping = h.mapping_de()
    csv_data = h.csv_bytes(
        [("05.01.2026", "05.01.2026", "Rheinmarkt", "Purchase", "R-1", "-24,50")],
        opening="100,00",
        closing="75,50",
    )
    response = client.post(
        "/v1/imports",
        headers=headers,
        files={"file": ("statement.csv", csv_data, "text/csv")},
        data={
            "kind": "csv",
            "account_id": account_id,
            "mapping": json.dumps(mapping),
            "auto_commit": "true",
        },
    )
    assert response.status_code == 202
    submitted = response.json()
    assert submitted["created"] is True
    job_id = submitted["job_id"]
    assert submitted["status"] == "RECEIVED"
    assert client.get(f"/v1/imports/{job_id}", headers=headers).status_code == 200

    assert service.process_import_job(settings, job_id) == "INDEX_PENDING"
    detail = client.get(f"/v1/imports/{job_id}", headers=headers).json()
    assert detail["status"] == "INDEX_PENDING"
    assert detail["statement"]["template"] == "generic_csv"
    assert detail["rows"][0]["amount_formatted"] == "-24.50 EUR"
    assert len(detail["transactions_committed"]) == 2
    assert detail["document"]["source_url"] is None

    listing = client.get("/v1/imports", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["count"] == 1
    assert listing.json()["items"][0]["id"] == job_id

    file_response = client.get(
        f"/v1/documents/{detail['document_id']}/file", headers=headers
    )
    assert file_response.status_code == 200
    assert file_response.content == csv_data
    assert "attachment" in file_response.headers["content-disposition"]
    page_response = client.get(
        f"/v1/documents/{detail['document_id']}/pages/1", headers=headers
    )
    assert page_response.status_code == 404

    # A job with a reconciliation mismatch can be corrected and approved via
    # the review endpoint; approving before correction is a 409.
    mismatch_data = h.csv_bytes(
        [("06.02.2026", "06.02.2026", "Rheinmarkt", "Purchase", "R-2", "-10,00")],
        opening="75,50",
        closing="60,00",
    )
    response = client.post(
        "/v1/imports",
        headers=headers,
        files={"file": ("mismatch.csv", mismatch_data, "text/csv")},
        data={
            "kind": "csv",
            "account_id": account_id,
            "mapping": json.dumps(mapping),
            "auto_commit": "true",
        },
    )
    assert response.status_code == 202
    mismatch_job = response.json()["job_id"]
    assert service.process_import_job(settings, mismatch_job) == "REVIEW_REQUIRED"
    mismatch_detail = client.get(f"/v1/imports/{mismatch_job}", headers=headers).json()
    assert [reason["code"] for reason in mismatch_detail["review_reasons"]] == [
        "CLOSING_BALANCE_MISMATCH"
    ]
    conflict = client.post(
        f"/v1/imports/{mismatch_job}/review",
        headers=headers,
        json={"action": "approve", "reason": "too early"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "RECONCILIATION_MISMATCH"

    corrected = client.post(
        f"/v1/imports/{mismatch_job}/review",
        headers=headers,
        json={
            "action": "correct",
            "closing_balance": "65.50",
            "reason": "correct closing balance",
        },
    )
    assert corrected.status_code == 200
    assert corrected.json()["status"] == "RECONCILED"
    approved = client.post(
        f"/v1/imports/{mismatch_job}/review",
        headers=headers,
        json={"action": "approve", "reason": "verified"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "INDEX_PENDING"

    retry = client.post(f"/v1/imports/{mismatch_job}/retry", headers=headers)
    assert retry.status_code == 409
    assert retry.json()["error"]["code"] == "IMPORT_NOT_REVIEWABLE"
