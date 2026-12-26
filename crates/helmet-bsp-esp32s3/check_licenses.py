#!/usr/bin/env python3
"""Audit the exact ESP32-S3 target dependency graph against the repository allowlist."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

MANIFEST = Path(__file__).resolve().parent / "Cargo.toml"
ALLOW = {
    "Apache-2.0",
    "Apache-2.0 OR MIT",
    "Apache-2.0 OR BSL-1.0",
    "Apache-2.0 / MIT",
    "Apache-2.0/MIT",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CC0-1.0",
    "ISC",
    "MIT",
    "MIT OR Apache-2.0",
    "MIT/Apache-2.0",
    "MPL-2.0",
    "Unlicense OR MIT",
    "Zlib",
    "Zlib OR Apache-2.0 OR MIT",
    "(MIT OR Apache-2.0) AND Unicode-3.0",
}

command = [
    "bash", "-lc",
    'source "$HOME/export-esp.sh" && cargo +esp metadata --locked --format-version 1 '
    f'--manifest-path "{MANIFEST}" --features esp32s3 --filter-platform xtensa-esp32s3-none-elf',
]
result = subprocess.run(command, capture_output=True, text=True, check=False)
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

print(f"Audited {len(metadata['packages'])} ESP32-S3 target packages; all license expressions are allowlisted.")
