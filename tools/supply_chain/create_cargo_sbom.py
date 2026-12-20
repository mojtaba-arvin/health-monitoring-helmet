#!/usr/bin/env python3
"""Create a combined SPDX 2.3 SBOM from the repository Cargo workspaces."""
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


def merge_sbom_documents(syft_document: dict[str, Any], cargo_documents: list[dict[str, Any]], created: str) -> dict[str, Any]:
    if syft_document.get("spdxVersion") != "SPDX-2.3" or syft_document.get("SPDXID") != "SPDXRef-DOCUMENT":
        raise ValueError("Syft source inventory must be a valid SPDX-2.3 document")
    packages: dict[str, dict[str, Any]] = {}
    for package in syft_document.get("packages", []):
        if not isinstance(package, dict) or not package.get("SPDXID"):
            raise ValueError("Syft source inventory contains a package without SPDXID")
        packages[str(package["SPDXID"])] = package
    relationships: set[tuple[str, str, str]] = set()
    for relation in syft_document.get("relationships", []):
        relationships.add((
            str(relation["spdxElementId"]),
            str(relation["relationshipType"]),
            str(relation["relatedSpdxElement"]),
        ))
    for part in cargo_documents:
        for package in part["packages"]:
            key = str(package["SPDXID"])
            existing = packages.get(key)
            if existing is not None and existing != package:
                raise ValueError(f"conflicting SPDX package identity while merging source inventory: {key}")
            packages[key] = package
        for relation in part["relationships"]:
            relationships.add((
                str(relation["spdxElementId"]),
                str(relation["relationshipType"]),
                str(relation["relatedSpdxElement"]),
            ))
    document = dict(syft_document)
    document["name"] = "health-monitoring-helmet-source-and-cargo-dependencies"
    document["packages"] = sorted(packages.values(), key=lambda item: str(item["SPDXID"]))
    document["relationships"] = [
        {"spdxElementId": source, "relationshipType": relation, "relatedSpdxElement": target}
        for source, relation, target in sorted(relationships)
    ]
    creation = dict(document.get("creationInfo") or {})
    creation["created"] = created
    creators = list(creation.get("creators") or [])
    if "Tool: helmet-source-cargo-sbom" not in creators:
        creators.append("Tool: helmet-source-cargo-sbom")
    creation["creators"] = creators
    document["creationInfo"] = creation
    document["documentNamespace"] = ""
    digest = sha256_bytes(canonical_json({key: value for key, value in document.items() if key != "documentNamespace"}))
    document["documentNamespace"] = f"https://spdx.org/spdxdocs/health-monitoring-helmet-source-{digest}"
    return document


def create_source_sbom(root: Path, manifests: list[Path], source_sha: str, syft_sbom_path: Path) -> dict[str, Any]:
    if not SHA40.fullmatch(source_sha):
        raise ValueError("source SHA must be a full lowercase Git commit SHA")
    created_result = subprocess.run(
        ["git", "show", "-s", "--format=%cI", source_sha],
        cwd=root, capture_output=True, text=True, check=False, timeout=30,
    )
    if created_result.returncode or not created_result.stdout.strip():
        raise RuntimeError("unable to read exact source commit timestamp")
    created = created_result.stdout.strip().replace("+00:00", "Z")
    syft_document = json.loads(syft_sbom_path.read_text(encoding="utf-8"))
    cargo_documents = []
    for manifest in manifests:
        resolved = manifest.resolve()
        if root.resolve() not in resolved.parents or not resolved.is_file():
            raise ValueError(f"Cargo manifest is missing or outside repository: {manifest}")
        cargo_documents.append(build_spdx(run_metadata(root, resolved), created))
    return merge_sbom_documents(syft_document, cargo_documents, created)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root-manifest", type=Path, default=Path("Cargo.toml"))
    parser.add_argument("--firmware-manifest", type=Path, default=Path("firmware/Cargo.toml"))
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--syft-sbom", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        sbom = create_source_sbom(ROOT, [ROOT / args.root_manifest, ROOT / args.firmware_manifest], args.source_sha, args.syft_sbom)
        args.output.write_text(json.dumps(sbom, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, MatrixError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Generated combined SPDX-2.3 source SBOM with {len(sbom['packages'])} file and Cargo package entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
