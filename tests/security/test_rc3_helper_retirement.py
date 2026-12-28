"""v1.0.1: the non-running rc.3 review helper is retired from the current branch.

The immutable original remains in tag v1.0.0-rc.3; current-branch rc.3 evidence
keeps a RETIRED note and checksums/manifests updated for the current composition.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RC3 = ROOT / "evidence" / "v1.0.0-rc.3"
VIDEO = RC3 / "video"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_rc3_range_server_absent_and_not_instructed() -> None:
    assert not (VIDEO / "range-server.py").exists()
    retired = (VIDEO / "RETIRED.md").read_text(encoding="utf-8")
    assert "v1.0.0-rc.3" in retired
    assert "312eb1a47efb4498983173a6d028d5e9288b8d19de9aabddeff67e321631e815" in retired
    readme = (VIDEO / "README.md").read_text(encoding="utf-8")
    assert "python3 evidence/v1.0.0-rc.3/video/range-server.py" not in readme
    assert "RETIRED.md" in readme


def test_rc3_checksums_and_manifest_match_current_composition() -> None:
    video_checksums = (VIDEO / "checksums.sha256").read_text(encoding="utf-8").splitlines()
    listed = {}
    for line in video_checksums:
        digest, rel = line.split("  ", 1)
        listed[rel] = digest
    assert "range-server.py" not in listed
    assert "RETIRED.md" in listed
    for rel, digest in listed.items():
        assert _sha256(VIDEO / rel) == digest, rel

    root_checksums = (RC3 / "checksums.sha256").read_text(encoding="utf-8").splitlines()
    root_listed = {}
    for line in root_checksums:
        digest, rel = line.split("  ", 1)
        root_listed[rel] = digest
    assert "video/range-server.py" not in root_listed
    assert "video/RETIRED.md" in root_listed
    for rel in ("video/README.md", "video/manifest.json", "video/RETIRED.md"):
        assert _sha256(RC3 / rel) == root_listed[rel], rel

    manifest = json.loads((VIDEO / "manifest.json").read_text(encoding="utf-8"))
    paths = {item["path"] for item in manifest["files"]}
    assert "range-server.py" not in paths
    assert "RETIRED.md" in paths
    assert any("retired" in note.lower() for note in manifest.get("notes", []))


def test_rc4_allowlisted_helper_remains_supported() -> None:
    assert (ROOT / "evidence" / "v1.0.0-rc.4" / "video" / "range-server.py").is_file()
    # The supported rc.4 regression suite still loads and tests the fixed allowlist.
    from tests.security.test_final_security_review import _load_range_server

    server = _load_range_server()
    assert server.resolve_request_path("/index.html") is not None
    assert server.resolve_request_path("/../README.md") is None
