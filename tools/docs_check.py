#!/usr/bin/env python3
"""Validate required engineering documents, key sections and local Markdown links."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {
    "AGENTS.md": ("# Agent contract", "## Current phase", "## Git", "## Done"),
    "README.md": ("## Start here (new agent)", "canonical", "## Current phase and implementation boundary"),
    "docs/STATUS.md": ("## Current truth", "## Milestones", "## Unverified / blocked"),
    "docs/spec/ENGINEERING.md": (
        "# Software Engineering Specification",
        "## 3. Twelve system components",
        "## 8. Telemetry protocol and channel contract",
        "## 11. Safety, hazard analysis, privacy, and security",
        "## 13. CI tiers and engineering automation",
        "## 15. Scientific evidence and publication integrity",
        "## 18. Agent execution contract and first-arrival checklist",
        "## 20. Change control for this specification",
    ),
    "docs/spec/ENGINEERING-CONTRACT.md": ("## 1. Purpose", "## 8. Safety"),
    "docs/spec/AGENT-READINESS.md": ("## 1. Authority", "## 2. Current phase boundary", "## 7. Definition of Done"),
    "docs/spec/ACCEPTANCE.md": ("## Documentation and specification completeness", "## M0", "## M5"),
    "docs/spec/COVERAGE-MATRIX.md": ("## Canonical specification section coverage", "## Coverage rules"),
    "docs/spec/HUMAN-GATES.md": ("## Approval record format",),
}

LINK_RE = re.compile(r"!??\[[^\]]*\]\((?:<([^>]+)>|([^\s)]+))(?:\s+[^)]*)?\)")


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)


def main() -> int:
    errors = 0
    for relative, markers in REQUIRED.items():
        path = ROOT / relative
        if not path.is_file():
            fail(f"required document missing: {relative}")
            errors += 1
            continue
        content = path.read_text(encoding="utf-8")
        for marker in markers:
            if marker not in content:
                fail(f"{relative}: required section/marker missing: {marker}")
                errors += 1

    markdown_files = sorted(ROOT.rglob("*.md"))
    for document in markdown_files:
        if any(part in {".git", ".venv", "target", "node_modules"} for part in document.parts):
            continue
        content = document.read_text(encoding="utf-8")
        for match in LINK_RE.finditer(content):
            target = match.group(1) or match.group(2) or ""
            parsed = urlsplit(target)
            if not target or parsed.scheme or parsed.netloc or target.startswith("#"):
                continue
            decoded = unquote(parsed.path)
            if not decoded:
                continue
            resolved = (document.parent / decoded).resolve()
            try:
                resolved.relative_to(ROOT.resolve())
            except ValueError:
                fail(f"{document.relative_to(ROOT)}: link escapes repository: {target}")
                errors += 1
                continue
            if not resolved.exists():
                fail(f"{document.relative_to(ROOT)}: broken local link: {target}")
                errors += 1

    if errors:
        print(f"Documentation validation failed: {errors} error(s).")
        return 1
    print(f"Documentation validation passed: {len(REQUIRED)} required documents and local links in {len(markdown_files)} Markdown files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
