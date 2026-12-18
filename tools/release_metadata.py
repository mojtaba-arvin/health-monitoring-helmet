#!/usr/bin/env python3
"""Fail-closed validation and manifest generation for product releases."""
from __future__ import annotations
import argparse
import json
import re
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SEMVER = re.compile(r"^(0|[1-9][0-9]*)[.](0|[1-9][0-9]*)[.](0|[1-9][0-9]*)(?:-(dev|alpha|beta|rc)[.](0|[1-9][0-9]*))?$")
SHA = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")


class ReleaseMetadataError(ValueError):
    """Release metadata is incomplete or internally inconsistent."""


def pep440_version(version: str) -> str:
    match = SEMVER.fullmatch(version)
    if not match:
        raise ReleaseMetadataError("version must use MAJOR.MINOR.PATCH with optional dev.N, alpha.N, beta.N, or rc.N")
    major, minor, patch, channel, sequence = match.groups()
    base = f"{major}.{minor}.{patch}"
    if channel is None:
        return base
    assert sequence is not None
    suffix = {"dev": ".dev", "alpha": "a", "beta": "b", "rc": "rc"}[channel]
    return f"{base}{suffix}{sequence}"


def _version_from_root(root: Path) -> str:
    version_path = root / "VERSION"
    project_path = root / "pyproject.toml"
    changelog_path = root / "CHANGELOG.md"
    if not version_path.is_file() or not project_path.is_file() or not changelog_path.is_file():
        raise ReleaseMetadataError("VERSION, pyproject.toml, and CHANGELOG.md are required")
    version = version_path.read_text(encoding="utf-8").strip()
    if not SEMVER.fullmatch(version):
        raise ReleaseMetadataError("VERSION must be valid SemVer without a leading v")
    try:
        project: dict[str, Any] = tomllib.loads(project_path.read_text(encoding="utf-8"))
        package_version = project["project"]["version"]
    except (tomllib.TOMLDecodeError, KeyError, TypeError) as exc:
        raise ReleaseMetadataError("pyproject.toml must define project.version") from exc
    package_expected = pep440_version(version)
    if package_version != package_expected:
        raise ReleaseMetadataError(
            f"VERSION ({version}) requires pyproject.toml project.version ({package_expected}), got ({package_version})"
        )
    return version


def _notes_for_version(root: Path, version: str) -> str:
    content = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    heading = f"## [{version}] - "
    start = content.find(heading)
    if start < 0:
        raise ReleaseMetadataError(f"CHANGELOG.md has no dated section for {version}")
    line_end = content.find(chr(10), start)
    heading_line = content[start:line_end if line_end >= 0 else len(content)]
    prefix = f"## [{version}] - "
    date = heading_line.removeprefix(prefix)
    if not heading_line.startswith(prefix) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date):
        raise ReleaseMetadataError(f"CHANGELOG heading for {version} must include an ISO date")
    body_start = line_end + 1 if line_end >= 0 else len(content)
    next_section = re.search(r"^## ", content[body_start:], re.MULTILINE)
    notes = content[body_start:body_start + next_section.start() if next_section else len(content)].strip()
    if not notes or not re.search(r"^### (Added|Changed|Fixed|Deprecated|Removed|Security|Known limitations)$", notes, re.MULTILINE):
        raise ReleaseMetadataError(f"CHANGELOG section for {version} is empty or uncategorized")
    return notes


def validate_release(root: Path, tag: str) -> dict[str, Any]:
    version = _version_from_root(root)
    expected_tag = "v" + version
    if tag != expected_tag:
        raise ReleaseMetadataError(f"tag {tag!r} must equal canonical tag {expected_tag!r}")
    return {"version": version, "tag": expected_tag, "prerelease": "-" in version, "notes": _notes_for_version(root, version)}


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
        "source": {"repository": "https://github.com/mojtaba-arvin/health-monitoring-helmet", "commit": args.source_sha},
        "oci": {"image": args.image, "digest": args.digest, "platform": args.platform},
        "published_at": datetime.now(timezone.utc).isoformat(),
    }
    Path(args.output).write_text(json.dumps(manifest, indent=2, sort_keys=True) + chr(10), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT))
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate")
    validate.add_argument("--tag", required=True)
    notes = commands.add_parser("notes")
    notes.add_argument("--tag", required=True)
    notes.add_argument("--output", required=True)
    manifest = commands.add_parser("manifest")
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
            Path(args.output).write_text(metadata["notes"] + chr(10), encoding="utf-8")
        else:
            _write_manifest(args)
    except (OSError, ReleaseMetadataError) as exc:
        print(f"release metadata error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
