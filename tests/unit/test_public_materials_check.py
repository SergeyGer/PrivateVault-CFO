"""Tests for the public-materials hygiene check (links/private paths/language)."""

from __future__ import annotations

from pathlib import Path

from scripts import check_public_materials as check


def test_safe_public_materials_pass(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "tests" / "e2e").mkdir(parents=True)
    (tmp_path / "README.md").write_text(
        "# Demo\n\n[Demo](docs/demo.md) · [YouTube](https://youtu.be/G3Ae4k0_Zo0) · "
        "[Wiki](Roadmap)\n\nLoopback: `http://127.0.0.1:28000`.\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "demo.md").write_text(
        "# Demo\n\nUse `make demo-up`; see [README](../README.md).\n"
        "Placeholder tunnel example: `<quick-tunnel>.trycloudflare.com`.\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "e2e" / "_probe.mjs").write_text(
        "const u = process.env.RC3_VIDEO_URL;\n// Example: <quick-tunnel>.trycloudflare.com\n",
        encoding="utf-8",
    )
    assert check.scan(tmp_path) == []


def test_bad_materials_are_reported_without_echoing_values(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_text(
        "# Bad\n\n"
        "Private: `/root/private/secret.txt`\n"
        "Tunnel: `https://abc-def.trycloudflare.com/`\n"
        "Host: `vmd123456`\n"
        "Russian: Привет\n"
        "Broken: [missing](docs/missing.md)\n",
        encoding="utf-8",
    )
    findings = check.scan(tmp_path)
    rules = {finding.rule for finding in findings}
    assert {
        "private-absolute-path",
        "ephemeral-tunnel-default",
        "vps-hostname",
        "cyrillic-in-public-docs",
        "broken-relative-link",
    } <= rules
    rendered = "\n".join(str(finding) for finding in findings)
    assert "abc-def" not in rendered
    assert "vmd123456" not in rendered
    assert "Привет" not in rendered
    assert "secret.txt" not in rendered


def test_node_modules_and_historical_evidence_are_out_of_scope(tmp_path: Path) -> None:
    (tmp_path / "tests" / "e2e" / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "tests" / "e2e" / "node_modules" / "pkg" / "README.md").write_text(
        "Private: /root/should/be/ignored\n", encoding="utf-8"
    )
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence" / "old.json").write_text(
        '{"path": "/root/historical/evidence", "url": "https://old.trycloudflare.com/"}',
        encoding="utf-8",
    )
    assert check.scan(tmp_path) == []


def test_public_repo_check_cli_has_no_findings() -> None:
    root = Path(__file__).resolve().parents[2]
    findings = check.scan(root)
    assert findings == [], [f"{f.path}:{f.line}:{f.rule}" for f in findings]
