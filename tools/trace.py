#!/usr/bin/env python3
"""Validate requirement/hazard identifiers and executable links using stdlib only."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQ_FILE = ROOT / "docs/requirements/requirements.yaml"
HAZ_FILE = ROOT / "docs/safety/hazards.yaml"
ID = re.compile(r"^\s+- id: ([A-Z]+-\d+)\s*$", re.MULTILINE)
LIST = re.compile(r"^\s+(hazards|requirements): \[([^]]*)\]\s*$", re.MULTILINE)
STATUS = re.compile(r"^\s+status: (\w+)\s*$", re.MULTILINE)
VERIFY = re.compile(r"^\s+verification: (.+)$", re.MULTILINE)


def blocks(source: str) -> list[str]:
    return re.split(r"(?=^\s+- id: )", source, flags=re.MULTILINE)[1:]


def ids(source: str) -> list[str]:
    return ID.findall(source)


def main() -> int:
    errors: list[str] = []
    req_text = REQ_FILE.read_text(encoding="utf-8")
    haz_text = HAZ_FILE.read_text(encoding="utf-8")
    req_ids, haz_ids = ids(req_text), ids(haz_text)
    if len(req_ids) != len(set(req_ids)):
        errors.append("duplicate requirement identifiers")
    if len(haz_ids) != len(set(haz_ids)):
        errors.append("duplicate hazard identifiers")
    req_set, haz_set = set(req_ids), set(haz_ids)

    for block in blocks(req_text):
        ident_match = ID.search(block)
        if not ident_match:
            continue
        ident = ident_match.group(1)
        links = LIST.search(block)
        if not links or links.group(1) != "hazards":
            errors.append(f"{ident}: missing hazard links")
        else:
            for hazard in re.findall(r"HAZ-\d+", links.group(2)):
                if hazard not in haz_set:
                    errors.append(f"{ident}: references unknown {hazard}")
        status = STATUS.search(block)
        if status and status.group(1) == "implemented":
            verify = VERIFY.search(block)
            if not verify:
                errors.append(f"{ident}: implemented requirement has no verification")
            else:
                path_match = re.search(r"(?:in|at) ([\w./-]+)", verify.group(1))
                if not path_match:
                    errors.append(f"{ident}: verification must name a repository path")
                else:
                    test_path = ROOT / path_match.group(1)
                    if not test_path.is_file():
                        errors.append(f"{ident}: verification path does not exist: {test_path.relative_to(ROOT)}")
                    elif f"REQ: {ident}" not in test_path.read_text(encoding="utf-8"):
                        errors.append(f"{ident}: verification file lacks REQ marker")

    for block in blocks(haz_text):
        ident_match = ID.search(block)
        if not ident_match:
            continue
        ident = ident_match.group(1)
        links = LIST.search(block)
        if not links or links.group(1) != "requirements":
            errors.append(f"{ident}: missing requirement links")
        else:
            for requirement in re.findall(r"(?:SYS|FR|NFR)-\d+", links.group(2)):
                if requirement not in req_set:
                    errors.append(f"{ident}: references unknown {requirement}")

    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"trace: {len(req_ids)} requirements, {len(haz_ids)} hazards; identifiers and links valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
