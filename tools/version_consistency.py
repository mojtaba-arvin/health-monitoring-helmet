#!/usr/bin/env python3
"""Fail-closed validation of product, firmware, API, and app version sources."""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tomllib
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from tools import release_metadata

ROOT = Path(__file__).resolve().parents[1]
SEMVER_CORE = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
SEMVER = re.compile(
    rf"^{SEMVER_CORE}(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    rf"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
DART_VERSION = re.compile(
    rf"^(?P<version>{SEMVER_CORE}(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)"
    r"\+(?P<build>0|[1-9][0-9]*)$"
)
FIRMWARE_REGISTRY_VERSION = re.compile(
    rf"^(?P<version>{SEMVER_CORE}(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)"
    r"\+build\.(?P<build>0|[1-9][0-9]*)$"
)
API_MAJOR = re.compile(r"^(0|[1-9][0-9]*)$")


class VersionConsistencyError(ValueError):
    """A component version source is missing, malformed, or inconsistent."""


def _required_file(root: Path, relative: str) -> Path:
    path = root / relative
    if not path.is_file():
        raise VersionConsistencyError(f"required version source is missing: {relative}")
    return path


def _load_toml(path: Path, description: str) -> dict[str, Any]:
    try:
        value = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise VersionConsistencyError(f"{description} is not valid TOML: {exc}") from exc
    if not isinstance(value, dict):
        raise VersionConsistencyError(f"{description} must be a TOML object")
    return value


def _semver(value: Any, description: str) -> str:
    if not isinstance(value, str) or SEMVER.fullmatch(value) is None:
        raise VersionConsistencyError(f"{description} must be a valid SemVer 2.0.0 value")
    return value


def validate_firmware_registry_version(value: str) -> dict[str, Any]:
    """Validate the registry identity MAJOR.MINOR.PATCH+build.N."""
    if not isinstance(value, str):
        raise VersionConsistencyError("firmware registry version must be text")
    match = FIRMWARE_REGISTRY_VERSION.fullmatch(value)
    if match is None:
        raise VersionConsistencyError(
            "firmware registry version must be MAJOR.MINOR.PATCH+build.N"
        )
    return {
        "value": value,
        "version": match.group("version"),
        "build": int(match.group("build")),
    }


def _api_constants(path: Path) -> dict[str, Any]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError) as exc:
        raise VersionConsistencyError(f"API version source cannot be parsed: {exc}") from exc
    names = {
        "API_VERSION",
        "API_PREFIX",
        "DEPRECATION_EPOCH",
        "SUNSET_DATE",
        "SUNSET_HTTP_DATE",
    }
    result: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    try:
                        result[target.id] = ast.literal_eval(node.value)
                    except (ValueError, TypeError) as exc:
                        raise VersionConsistencyError(
                            f"api/versioning.py {target.id} must be a literal constant"
                        ) from exc
    missing = names - result.keys()
    if missing:
        raise VersionConsistencyError(
            "api/versioning.py is missing constants: " + ", ".join(sorted(missing))
        )
    return result


def _validate_api(root: Path) -> dict[str, Any]:
    values = _api_constants(_required_file(root, "api/versioning.py"))
    major = values["API_VERSION"]
    if not isinstance(major, str) or API_MAJOR.fullmatch(major) is None:
        raise VersionConsistencyError("API_VERSION must be a canonical non-negative major string")
    expected_prefix = f"/api/v{major}"
    if values["API_PREFIX"] != expected_prefix:
        raise VersionConsistencyError(
            f"API_PREFIX must match API_VERSION: expected {expected_prefix}"
        )
    epoch = values["DEPRECATION_EPOCH"]
    if type(epoch) is not int or epoch <= 0:
        raise VersionConsistencyError("DEPRECATION_EPOCH must be a positive UTC Unix timestamp")
    try:
        deprecation_date = datetime.fromtimestamp(epoch, timezone.utc).date()
        sunset_date = date.fromisoformat(values["SUNSET_DATE"])
        sunset_http = datetime.strptime(
            values["SUNSET_HTTP_DATE"], "%a, %d %b %Y %H:%M:%S GMT"
        ).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, OverflowError) as exc:
        raise VersionConsistencyError("API deprecation dates must be valid UTC dates") from exc
    if sunset_http.date() != sunset_date or sunset_http.time().isoformat() != "00:00:00":
        raise VersionConsistencyError("SUNSET_DATE and SUNSET_HTTP_DATE must identify the same UTC midnight")
    window_days = (sunset_date - deprecation_date).days
    if not 180 <= window_days <= 184:
        raise VersionConsistencyError(
            f"API deprecation window must be 180-184 days, got {window_days}"
        )
    return {
        "major": major,
        "semver": f"{major}.0.0",
        "prefix": expected_prefix,
        "deprecation_epoch": epoch,
        "deprecation_date": deprecation_date.isoformat(),
        "sunset_date": sunset_date.isoformat(),
        "window_days": window_days,
    }


def _worker_app_version(root: Path) -> dict[str, Any]:
    path = _required_file(root, "apps/worker-app/pubspec.yaml")
    content = path.read_text(encoding="utf-8")
    match = re.search(r"^version:\s*(\S+)\s*$", content, re.MULTILINE)
    if match is None:
        raise VersionConsistencyError("worker-app pubspec.yaml must declare version")
    version = match.group(1)
    parsed = DART_VERSION.fullmatch(version)
    if parsed is None:
        raise VersionConsistencyError(
            "worker-app version must be MAJOR.MINOR.PATCH+BUILD with a numeric build"
        )
    return {
        "name": "worker-app",
        "version": parsed.group("version"),
        "build": int(parsed.group("build")),
        "source": "apps/worker-app/pubspec.yaml",
    }


def validate_versions(root: Path = ROOT) -> dict[str, Any]:
    """Return a deterministic report or raise VersionConsistencyError."""
    root = Path(root)
    version_path = _required_file(root, "VERSION")
    product_version = version_path.read_text(encoding="utf-8").strip()
    try:
        release_metadata.validate_release(root, "v" + product_version)
    except (release_metadata.ReleaseMetadataError, OSError) as exc:
        raise VersionConsistencyError(f"product release metadata is inconsistent: {exc}") from exc

    project = _load_toml(_required_file(root, "pyproject.toml"), "pyproject.toml")
    python_version = project.get("project", {}).get("version")
    if python_version != release_metadata.pep440_version(product_version):
        raise VersionConsistencyError("Python package version does not mirror root VERSION")

    components: list[dict[str, Any]] = [
        {"name": "product", "version": product_version, "source": "VERSION"},
        {
            "name": "python-package",
            "version": python_version,
            "source": "pyproject.toml:[project].version",
        },
    ]

    firmware_manifest = _load_toml(
        _required_file(root, "firmware/Cargo.toml"), "firmware/Cargo.toml"
    )
    firmware_package = firmware_manifest.get("package")
    if not isinstance(firmware_package, dict):
        raise VersionConsistencyError("firmware/Cargo.toml must define [package]")
    firmware_version = _semver(
        firmware_package.get("version"), "firmware/Cargo.toml package.version"
    )
    components.append(
        {
            "name": "firmware",
            "version": firmware_version,
            "source": "firmware/Cargo.toml:[package].version",
        }
    )

    crates_root = root / "crates"
    if not crates_root.is_dir():
        raise VersionConsistencyError("crates directory is required for component version checks")
    for manifest_path in sorted(crates_root.rglob("Cargo.toml")):
        manifest = _load_toml(manifest_path, str(manifest_path.relative_to(root)))
        package = manifest.get("package")
        if not isinstance(package, dict):
            continue
        name = package.get("name")
        if not isinstance(name, str) or not name:
            raise VersionConsistencyError(f"{manifest_path.relative_to(root)} has no package.name")
        version = _semver(
            package.get("version"), f"{manifest_path.relative_to(root)} package.version"
        )
        components.append(
            {
                "name": "crate:" + name,
                "version": version,
                "source": str(manifest_path.relative_to(root)) + ":[package].version",
            }
        )

    components.append(_worker_app_version(root))
    api = _validate_api(root)
    components.append(
        {
            "name": "api",
            "version": api["semver"],
            "source": "api/versioning.py:API_VERSION",
            "versioning": "major-only URL; minor and patch are backward-compatible",
        }
    )

    _required_file(root, "dashboard/index.html")
    responder_manifest = _required_file(
        root, "dashboard/responder/manifest.webmanifest"
    )
    try:
        responder = json.loads(responder_manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VersionConsistencyError("Responder PWA manifest must be valid JSON") from exc
    if not isinstance(responder, dict) or "version" in responder:
        raise VersionConsistencyError(
            "Responder PWA must inherit root VERSION and must not define a second version"
        )
    components.extend(
        [
            {
                "name": "dashboard",
                "version": product_version,
                "source": "VERSION (inherited by static Dashboard)",
            },
            {
                "name": "responder-pwa",
                "version": product_version,
                "source": "VERSION (inherited by bundled Responder PWA)",
            },
        ]
    )

    return {
        "schema_version": 1,
        "product_version": product_version,
        "components": components,
        "firmware_registry_version_format": "MAJOR.MINOR.PATCH+build.N",
        "api_deprecation": api,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check",))
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    try:
        report = validate_versions(args.root)
    except VersionConsistencyError as exc:
        print(f"version consistency failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
