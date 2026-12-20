#!/usr/bin/env python3
"""Create a package-level SPDX 2.3 SBOM from the repository Cargo workspaces."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.firmware_matrix import MatrixError, build_spdx, canonical_json, sha256_bytes

SHA40 = re.compile(r"^[0-9a-f]{40}$")


def run_metadata(root: Path, manifest: Path) -> dict[str, Any]:
    command = [
        "cargo", "+stable", "metadata", "--format-version", "1",
        "--manifest-path", str(manifest.relative_to(root)), "--locked",
    ]
    result = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False, timeout=240)
    if result.returncode:
        raise RuntimeError(f"cargo metadata failed for {manifest}: {result.stderr[-6000:]}")
    return json.loads(result.stdout)


def create_source_sbom(root: Path, manifests: list[Path], source_sha: str) -> dict[str, Any]:
    if not SHA40.fullmatch(source_sha):
        raise ValueError("source SHA must be a full lowercase Git commit SHA")
    created_result = subprocess.run(
        ["git", "show", "-s", "--format=%cI", source_sha],
        cwd=root, capture_output=True, text=True, check=False, timeout=30,
    )
    if created_result.returncode or not created_result.stdout.strip():
        raise RuntimeError("unable to read exact source commit timestamp")
    created = created_result.stdout.strip().replace("+00:00", "Z")
    packages: dict[str, dict[str, Any]] = {}
    relationships: set[tuple[str, str, str]] = set()
    for manifest in manifests:
        resolved = manifest.resolve()
        if root.resolve() not in resolved.parents or not resolved.is_file():
            raise ValueError(f"Cargo manifest is missing or outside repository: {manifest}")
        part = build_spdx(run_metadata(root, resolved), created)
        for package in part["packages"]:
            key = str(package["SPDXID"])
            existing = packages.get(key)
            if existing is not None and existing != package:
                raise ValueError(f"conflicting Cargo package identity in SBOM: {key}")
            packages[key] = package
        for relation in part["relationships"]:
            relationships.add((
                str(relation["spdxElementId"]),
                str(relation["relationshipType"]),
                str(relation["relatedSpdxElement"]),
            ))
    document: dict[str, Any] = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": "health-monitoring-helmet-source-cargo-dependencies",
        "creationInfo": {
            "created": created,
            "creators": ["Tool: helmet-source-cargo-sbom"],
        },
        "documentNamespace": "",
        "packages": sorted(packages.values(), key=lambda item: str(item["SPDXID"])),
        "relationships": [
            {
                "spdxElementId": source,
                "relationshipType": relation,
                "relatedSpdxElement": target,
            }
            for source, relation, target in sorted(relationships)
        ],
    }
    digest = sha256_bytes(canonical_json({key: value for key, value in document.items() if key != "documentNamespace"}))
    document["documentNamespace"] = f"https://spdx.org/spdxdocs/health-monitoring-helmet-cargo-{digest}"
    return document


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root-manifest", type=Path, default=Path("Cargo.toml"))
    parser.add_argument("--firmware-manifest", type=Path, default=Path("firmware/Cargo.toml"))
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        sbom = create_source_sbom(ROOT, [ROOT / args.root_manifest, ROOT / args.firmware_manifest], args.source_sha)
        args.output.write_text(json.dumps(sbom, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, MatrixError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Generated SPDX-2.3 Cargo dependency SBOM with {len(sbom['packages'])} packages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
