#!/usr/bin/env python3
"""Audit the exact RP2040 target dependency graph against the repository allowlist."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).resolve().parent / "Cargo.toml"
ALLOW = {
    "Apache-2.0",
    "Apache-2.0 OR MIT",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "MIT",
    "MIT OR Apache-2.0",
    "MPL-2.0",
    "Unlicense OR MIT",
    "Zlib",
    "Zlib OR Apache-2.0 OR MIT",
}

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
    if not license_value or license_value not in ALLOW:
        bad.append((package["name"], package["version"], license_value))

if bad:
    for name, version, license_value in bad:
        print(f"UNAPPROVED {name} {version}: {license_value}")
    raise SystemExit(1)

print(f"Audited {len(metadata['packages'])} target packages; all license expressions are allowlisted.")
