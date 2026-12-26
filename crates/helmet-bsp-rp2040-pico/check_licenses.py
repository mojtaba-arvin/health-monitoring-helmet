#!/usr/bin/env python3
"""Audit the exact RP2040 target dependency graph against the repository license policy."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).resolve().parent / "Cargo.toml"
LICENSE_POLICY = json.loads(
    (ROOT / "security" / "license-policy.json").read_text(encoding="utf-8")
)
ALLOWED_IDS = set(LICENSE_POLICY["allowed_spdx_ids"])
ALLOWED_EXCEPTIONS = set(LICENSE_POLICY.get("allowed_spdx_exceptions", []))


def is_allowed_license_expression(expression: str) -> bool:
    """Accept only expressions composed of repository-approved SPDX IDs.

    Historical Cargo metadata sometimes uses slash-separated alternatives;
    every license ID on either side must still be approved.
    """
    if not isinstance(expression, str) or not expression.strip():
        return False
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9.+-]*", expression)
    if not tokens:
        return False
    for index, token in enumerate(tokens):
        if token in {"AND", "OR"}:
            continue
        if token == "WITH":
            if (
                index == 0
                or index + 1 >= len(tokens)
                or tokens[index + 1] not in ALLOWED_EXCEPTIONS
            ):
                return False
            continue
        if token not in ALLOWED_IDS and token not in ALLOWED_EXCEPTIONS:
            return False
    return True


command = [
    "cargo", "+1.88.0", "metadata", "--locked", "--format-version", "1",
    "--manifest-path", str(MANIFEST), "--features", "rp2040",
    "--filter-platform", "thumbv6m-none-eabi",
]
result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
if result.returncode:
    sys.stderr.write(result.stdout + result.stderr)
    raise SystemExit(result.returncode)

metadata = json.loads(result.stdout)
bad = []
for package in metadata["packages"]:
    license_value = package.get("license")
    if not is_allowed_license_expression(license_value):
        bad.append((package["name"], package["version"], license_value))

if bad:
    for name, version, license_value in bad:
        print(f"UNAPPROVED {name} {version}: {license_value}")
    raise SystemExit(1)

print(f"Audited {len(metadata['packages'])} target packages; all license expressions follow the repository policy.")
