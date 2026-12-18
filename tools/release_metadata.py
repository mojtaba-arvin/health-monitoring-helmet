#!/usr/bin/env python3
"""Fail-closed validation and manifest generation for product releases."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SEMVER = re.compile(
    r"^(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\\.(?:0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*))*))?$"
)
SHA = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")


class ReleaseMetadataError(ValueError):
    """Release metadata is incomplete or internally inconsistent."""


def _version_from_root(root: Path) -> str:
    version_path = root / "VERSION"
    project_path = root / "pyproject.toml"
    changelog_path = root / "CHANGELOG.md"
    if not version_path.is_file() or not project_path.is_file() or not changelog_path.is_file():
        raise ReleaseMetadataError("VERSION, pyproject.toml, and CHANGELOG.md are required")
    version = version_path.read_text(encoding="utf-8").strip()
    if not SEMVER.fullmatch(version):
        raise ReleaseMetadataError("VERSION must be a valid SemVer value without a leading v")
    try:
        project: dict[str, Any] = tomllib.loads(project_path.read_text(encoding="utf-8"))
        package_version = project["project"]["version"]
    except (tomllib.TOMLDecodeError, KeyError, TypeError) as exc:
        raise ReleaseMetadataError("pyproject.toml must define project.version") from exc
    if package_version != version:
        raise ReleaseMetadataError(
            f"VERSION ({version}) does not match pyproject.toml project.version ({package_version})"
        )
    return version


def _notes_for_version(root: Path, version: str) -> str:
    content = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    heading = re.compile(rf"^## \\[?{re.escape(version)}\\]? - \\d{{4}}-\\d{{2}}-\\d{{2}}\\s*$", re.MULTILINE)
    match = heading.search(content)
    if not match:
        raise ReleaseMetadataError(f"CHANGELOG.md has no dated section for {version}")
    end = re.search(r"^## ", content[match.end():], re.MULTILINE)
    notes = content[match.end(): match.end() + end.start() if end else len(content)].strip()
    if not notes or not re.search(r"^### (Added|Changed|Fixed|Deprecated|Removed|Security|Known limitations)$", notes, re.MULTILINE):
        raise ReleaseMetadataError(f"CHANGELOG.md section for {version} is empty or uncategorized")
    return notes


def validate_release(root: Path, tag: str) -> dict[str, Any]:
    version = _version_from_root(root)
    expected_tag = "v" + version
    if tag != expected_tag:
        raise ReleaseMetadataError(f"tag {tag!r} must equal canonical tag {expected_tag!r}")
    notes = _notes_for_version(root, version)
    return {
        "version": version,
        "tag": expected_tag,
        "prerelease": "-" in version,
        "notes": notes,
    }


def _write_manifest(args: argparse.Namespace) -> None:
    if not SHA.fullmatch(args.source_sha):
        raise ReleaseMetadataError("source-sha must be a full lowercase 40-character commit SHA")
    if not DIGEST.fullmatch(args.digest):
        raise ReleaseMetadataError("digest must be a sha256 OCI digest")
    if not args.image.startswith("ghcr.io/"):
        raise ReleaseMetadataError("image must be a GHCR reference")
    metadata = validate_release(Path(args.root), args.tag)
    manifest = {
        "schema_version": 1,
        "product": "health-monitoring-helmet",
        "version": metadata["version"],
        "tag": metadata["tag"],
        "channel": "prerelease" if metadata["prerelease"] else "stable",
        "source": {
            "repository": "https://github.com/mojtaba-arvin/health-monitoring-helmet",
            "commit": args.source_sha,
        },
        "oci": {
            "image": args.image,
            "digest": args.digest,
            "platform": args.platform,
        },
        "published_at": datetime.now(timezone.utc).isoformat(),
    }
    Path(args.output).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT))
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate")
    validate.add_argument("--tag", required=True)
    notes = subparsers.add_parser("notes")
    notes.add_argument("--tag", required=True)
    notes.add_argument("--output", required=True)
    manifest = subparsers.add_parser("manifest")
    manifest.add_argument("--tag", required=True)
    manifest.add_argument("--source-sha", required=True)
    manifest.add_argument("--image", required=True)
    manifest.add_argument("--digest", required=True)
    manifest.add_argument("--platform", default="linux/amd64")
    manifest.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            result = validate_release(Path(args.root), args.tag)
            print(json.dumps({key: value for key, value in result.items() if key != "notes"}, sort_keys=True))
        elif args.command == "notes":
            metadata = validate_release(Path(args.root), args.tag)
            Path(args.output).write_text(metadata["notes"] + "\\n", encoding="utf-8")
        else:
            _write_manifest(args)
    except (OSError, ReleaseMetadataError) as exc:
        print(f"release metadata error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
