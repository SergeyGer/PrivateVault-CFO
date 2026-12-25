"""PV-1202: SHA-256 integrity digests in evidence are not credentials."""

from __future__ import annotations

import hashlib

from scripts import scan_secrets

DIGEST = hashlib.sha256(b"privatevault-cfo-integrity-digest").hexdigest()


def test_sha256_field_is_classified_as_integrity_hash(tmp_path) -> None:
    path = tmp_path / "config-hashes.json"
    path.write_text(f'{{"keys_sha256": "{DIGEST}", "sha256": "{DIGEST}"}}\n', encoding="utf-8")
    classification, active = scan_secrets._classify(str(path), DIGEST, {}, line=1)
    assert classification == "integrity_hash"
    assert active is None


def test_same_digest_under_non_hash_field_is_not_exempt(tmp_path) -> None:
    # tmp_path contains "test_", so the generic classifier may call this a
    # fixture; the important invariant is that the hash exemption is field-bound.
    path = tmp_path / "other.json"
    path.write_text(f'{{"value": "{DIGEST}"}}\n', encoding="utf-8")
    classification, active = scan_secrets._classify(str(path), DIGEST, {}, line=1)
    assert classification != "integrity_hash"
    assert active is None
