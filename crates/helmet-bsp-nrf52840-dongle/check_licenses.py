#!/usr/bin/env python3
"""Fail closed when the nRF52840 Dongle BSP resolves an unapproved dependency license."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ALLOWED = {
    "MIT",
    "Apache-2.0",
    "MIT OR Apache-2.0",
    "Apache-2.0 OR MIT",
    "Unlicense OR MIT",
    "MIT/Apache-2.0",
    "(MIT OR Apache-2.0) AND Unicode-3.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "Apache-2.0 / MIT",
    "BSD-2-Clause OR Apache-2.0 OR MIT",
    "ISC",
    "Zlib",
    "Zlib OR Apache-2.0 OR MIT",
    "Unicode-3.0",
    "CC0-1.0",
    "0BSD",
    "MPL-2.0",
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest-path", type=Path, default=Path("Cargo.toml"))
    parser.add_argument("--locked", action="store_true")
    parser.add_argument("--features", default="nrf52840-dongle")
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
        if not license_expression or license_expression not in ALLOWED:
            violations.append(
                f"{package.get('name')} {package.get('version')}: "
                f"unapproved or missing license {license_expression!r}"
            )
    if violations:
        print("\n".join(violations), file=sys.stderr)
        return 1
    print("nRF52840 Dongle dependency license allowlist: passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
