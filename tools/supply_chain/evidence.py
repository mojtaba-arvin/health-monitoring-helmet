#!/usr/bin/env python3
"""Bind a scan report and SPDX SBOM to one exact source and package digest."""
from __future__ import annotations
import argparse, hashlib, json, re, sys
from pathlib import Path
from typing import Any
SHA40 = re.compile(r"^[0-9a-f]{40}$")
PACKAGE_DIGEST = re.compile(r"^(?:sha256:[0-9a-f]{64}|git-tree:[0-9a-f]{40})$")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""): digest.update(chunk)
    return digest.hexdigest()


def _relative_file(path: Path, parent: Path, description: str) -> tuple[str, str]:
    resolved, root = path.resolve(), parent.resolve()
    if resolved != root and root not in resolved.parents: raise ValueError(f"{description} must be inside the evidence manifest directory")
    if not resolved.is_file(): raise ValueError(f"{description} is missing: {path}")
    return resolved.relative_to(root).as_posix(), sha256_file(resolved)


def create_manifest(*, source_sha: str, package_kind: str, package_digest: str, sbom_path: Path, scan_path: Path, scanner_version: str, output_path: Path) -> dict[str, Any]:
    if not SHA40.fullmatch(source_sha): raise ValueError("source SHA must be a full lowercase Git commit SHA")
    if not PACKAGE_DIGEST.fullmatch(package_digest): raise ValueError("package digest must be sha256:<64 hex> or git-tree:<40 hex>")
    if not package_kind.strip() or not scanner_version.strip(): raise ValueError("package kind and scanner version are required")
    sbom_rel, sbom_hash = _relative_file(sbom_path, output_path.parent, "SBOM")
    scan_rel, scan_hash = _relative_file(scan_path, output_path.parent, "scan report")
    sbom = json.loads((output_path.parent / sbom_rel).read_text(encoding="utf-8"))
    if sbom.get("spdxVersion") != "SPDX-2.3": raise ValueError("evidence SBOM must use SPDX-2.3")
    manifest = {"schema_version": 1, "document_type": "supply_chain_scan_evidence", "source_sha": source_sha, "package": {"kind": package_kind, "digest": package_digest}, "sbom": {"path": sbom_rel, "sha256": sbom_hash, "format": "SPDX-2.3"}, "scan": {"path": scan_rel, "sha256": scan_hash, "tool": "grype", "version": scanner_version}}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def verify_manifest(manifest_path: Path, *, expected_source_sha: str | None = None, expected_package_digest: str | None = None) -> list[str]:
    errors: list[str] = []
    try: manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc: return [f"cannot read evidence manifest: {exc}"]
    if manifest.get("schema_version") != 1 or manifest.get("document_type") != "supply_chain_scan_evidence": errors.append("unsupported supply-chain evidence manifest")
    source_sha = str(manifest.get("source_sha", ""))
    if not SHA40.fullmatch(source_sha): errors.append("evidence source SHA is invalid")
    if expected_source_sha is not None and source_sha != expected_source_sha: errors.append("evidence source SHA differs from expected exact source")
    digest = str((manifest.get("package") or {}).get("digest", ""))
    if not PACKAGE_DIGEST.fullmatch(digest): errors.append("evidence package digest is invalid")
    if expected_package_digest is not None and digest != expected_package_digest: errors.append("evidence package digest differs from expected package")
    root = manifest_path.parent.resolve()
    for section in ("sbom", "scan"):
        record = manifest.get(section) or {}; relative = Path(str(record.get("path", "")))
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            errors.append(f"{section} path is not a confined relative path"); continue
        path = (root / relative).resolve()
        if root not in path.parents or not path.is_file():
            errors.append(f"{section} file is missing or escapes evidence root"); continue
        if sha256_file(path) != record.get("sha256"): errors.append(f"{section} SHA-256 does not match")
    if (manifest.get("sbom") or {}).get("format") != "SPDX-2.3": errors.append("evidence must bind an SPDX-2.3 SBOM")
    scan = manifest.get("scan") or {}
    if scan.get("tool") != "grype" or not scan.get("version"): errors.append("evidence must bind a versioned Grype report")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    for name in ("source-sha", "package-kind", "package-digest", "scanner-version"): create.add_argument("--" + name, required=True)
    for name in ("sbom", "scan", "output"): create.add_argument("--" + name, type=Path, required=True)
    verify = commands.add_parser("verify"); verify.add_argument("--manifest", type=Path, required=True)
    verify.add_argument("--expected-source-sha"); verify.add_argument("--expected-package-digest")
    args = parser.parse_args()
    try:
        if args.command == "create":
            create_manifest(source_sha=args.source_sha, package_kind=args.package_kind, package_digest=args.package_digest, sbom_path=args.sbom, scan_path=args.scan, scanner_version=args.scanner_version, output_path=args.output)
            return 0
        errors = verify_manifest(args.manifest, expected_source_sha=args.expected_source_sha, expected_package_digest=args.expected_package_digest)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr); return 2
    if errors:
        for error in errors: print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("Supply-chain evidence manifest verified."); return 0


if __name__ == "__main__": raise SystemExit(main())
