#!/usr/bin/env python3
"""Fail closed when the STM32H753ZI BSP resolves an unapproved dependency license."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest-path", type=Path, default=Path("Cargo.toml"))
    parser.add_argument("--locked", action="store_true")
    parser.add_argument("--features", default="stm32h753zi")
    parser.add_argument("--toolchain", default=None)
    args = parser.parse_args()
    command = ["cargo"]
    if args.toolchain:
        command.append(f"+{args.toolchain}")
    command.extend([
        "metadata", "--format-version", "1",
        "--manifest-path", str(args.manifest_path),
        "--features", args.features,
    ])
    if args.locked:
        command.append("--locked")
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=180)
    except subprocess.TimeoutExpired:
        print("license audit failed: cargo metadata exceeded 180 seconds", file=sys.stderr)
        return 2
    if result.returncode:
        print(result.stderr.strip() or "cargo metadata failed", file=sys.stderr)
        return result.returncode
    metadata = json.loads(result.stdout)
    violations = []
    for package in metadata.get("packages", []):
        if package.get("source") is None:
            continue
        license_expression = package.get("license")
        if not is_allowed_license_expression(license_expression):
            violations.append(
                f"{package.get('name')} {package.get('version')}: "
                f"unapproved or missing license {license_expression!r}"
            )
    if violations:
        print("\n".join(violations), file=sys.stderr)
        return 1
    print("STM32H753ZI dependency license policy: passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
