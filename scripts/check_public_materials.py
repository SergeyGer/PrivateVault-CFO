#!/usr/bin/env python3
"""Check public documentation/tooling for broken links and private material.

Public-safety checks (exit 1 on findings, never echo matched private values):

* forbidden developer-local absolute paths, Windows user paths and default
  ephemeral tunnel URLs (placeholder ``<...>.trycloudflare.com`` is allowed);
* real-VPS-style hostnames (generic pattern only; the actual value is not
  stored in this public script) and Cyrillic text in English public docs;
* relative Markdown links/images that do not resolve to a repository file.

Scope is the current public documentation and e2e tooling only. Historical
release evidence, the frozen synthetic dataset and benchmark result payloads are
excluded here and are covered by the private owner audit/residual plan; they are
not silently treated as cleared. The public list contains no real forbidden
addresses or host values.

Usage::

    python scripts/check_public_materials.py --root .
    python scripts/check_public_materials.py --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT_DEFAULT = Path(__file__).resolve().parents[1]
PUBLIC_TOP_FILES = (
    "README.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "AGENTS.md",
    "CHANGELOG.md",
)
TEXT_SUFFIXES = {".md", ".svg", ".html", ".txt", ".rst", ".srt", ".vtt", ".mjs"}
PRIVATE_PATH_RE = re.compile(r"(?<![\w.])/(?:root|home|Users)/[^\s`\"')]+")
WINDOWS_USER_PATH_RE = re.compile(r"[A-Za-z]:\\\\Users\\\\[^\s`\"')]+")
TUNNEL_DEFAULT_RE = re.compile(r"(?<!<)(?<![\w-])(?:https?://)?[a-z0-9-]+\.trycloudflare\.com")
VPS_HOSTNAME_RE = re.compile(r"\bvmd[0-9]{5,}\b")
CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
WIKI_PAGE_LIKE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    detail: str


def _iter_public_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for name in PUBLIC_TOP_FILES:
        candidate = root / name
        if candidate.is_file():
            files.append(candidate)
    for base in (root / "docs", root / "tests" / "e2e"):
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if "node_modules" in path.parts or ".git" in path.parts:
                continue
            if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES and not path.is_symlink():
                files.append(path)
    return sorted(set(files))


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _check_patterns(root: Path, files: list[Path]) -> list[Finding]:
    findings: list[Finding] = []
    rules = (
        ("private-absolute-path", PRIVATE_PATH_RE),
        ("windows-user-path", WINDOWS_USER_PATH_RE),
        ("ephemeral-tunnel-default", TUNNEL_DEFAULT_RE),
        ("vps-hostname", VPS_HOSTNAME_RE),
        ("cyrillic-in-public-docs", CYRILLIC_RE),
    )
    for path in files:
        if path.suffix.lower() in {".mjs"} and path.parent.name == "e2e":
            # e2e usage examples may mention placeholder tunnels, but not real defaults.
            pass
        text = path.read_text(encoding="utf-8", errors="replace")
        for rule, pattern in rules:
            for match in pattern.finditer(text):
                findings.append(
                    Finding(
                        path.relative_to(root).as_posix(),
                        _line_number(text, match.start()),
                        rule,
                        "matched category (value not printed)",
                    )
                )
    return findings


def _check_links(root: Path, files: list[Path]) -> list[Finding]:
    findings: list[Finding] = []
    for path in files:
        if path.suffix.lower() != ".md":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in MD_LINK_RE.finditer(text):
            target = match.group(1).strip().split("#", 1)[0]
            if not target or target.startswith(("http://", "https://", "mailto:")):
                continue
            target = target.strip("<>")
            if not target:
                continue
            if "/" not in target and "." not in target:
                # GitHub Wiki page links (e.g. Roadmap) are resolved by the Wiki.
                if WIKI_PAGE_LIKE.fullmatch(target):
                    continue
            candidates = [root / target, (path.parent / target).resolve()]
            if any(candidate.exists() for candidate in candidates):
                continue
            findings.append(
                Finding(
                    path.relative_to(root).as_posix(),
                    _line_number(text, match.start()),
                    "broken-relative-link",
                    target,
                )
            )
    return findings


def scan(root: Path | str = ROOT_DEFAULT) -> list[Finding]:
    root = Path(root).resolve()
    files = _iter_public_files(root)
    return sorted(
        [*_check_patterns(root, files), *_check_links(root, files)],
        key=lambda item: (item.path, item.line, item.rule),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(ROOT_DEFAULT), help="repository root")
    parser.add_argument("--json", action="store_true", help="print JSON findings")
    args = parser.parse_args(argv)
    findings = scan(args.root)
    if args.json:
        print(
            json.dumps(
                {"root": str(Path(args.root).resolve()), "findings": [asdict(f) for f in findings]},
                indent=2,
                sort_keys=True,
            )
        )
    else:
        for finding in findings:
            print(f"{finding.path}:{finding.line}: {finding.rule}: {finding.detail}")
        print(
            f"public material check: {len(findings)} finding(s) across "
            f"{len(_iter_public_files(Path(args.root).resolve()))} public text files"
        )
        if findings:
            print(
                "Note: value not printed. Historical evidence, datasets and "
                "benchmark result payloads are outside this check and tracked "
                "separately in the owner audit.",
                file=sys.stderr,
            )
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
