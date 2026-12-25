#!/usr/bin/env python3
"""Build a deterministic, profile-bound firmware matrix and provenance bundle."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import glob
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

try:
    from tools.supply_chain.notices import NoticeError, collect_cargo_notices, verify_notice_bundle
except ModuleNotFoundError:
    from supply_chain.notices import NoticeError, collect_cargo_notices, verify_notice_bundle

SCHEMA_VERSION = 1
SHA40 = re.compile(r"^[0-9a-f]{40}$")
NOASSERTION = "NOASSERTION"

# Compile targets only. Driver selections remain empty until an exact profile
# declares installed devices and the corresponding driver is qualified.
PROFILE_BUILDS: tuple[dict[str, Any], ...] = (
    {
        "profile_id": "nrf52840-dongle-compile-only",
        "profile_source": "firmware/platforms/nrf52840_dongle/profile.json",
        "manifest_path": "crates/helmet-bsp-nrf52840-dongle/Cargo.toml",
        "target_triple": "thumbv7em-none-eabihf",
        "toolchain": "1.88.0",
        "features": ["nrf52840-dongle"],
        "artifact_glob": "target/thumbv7em-none-eabihf/release/no_sensor",
        "driver_ids": [],
        "physical_status": "UNVERIFIED",
        "installed_devices": [],
        "build_kind": "bsp-example-binary",
    },
    {
        "profile_id": "renode-nrf52840-dk-simulator",
        "profile_source": "firmware/src/platform.rs",
        "manifest_path": "firmware/Cargo.toml",
        "target_triple": "thumbv7em-none-eabihf",
        "toolchain": "1.88.0",
        "features": ["nrf52840"],
        "artifact_glob": "target/thumbv7em-none-eabihf/release/helmet-firmware",
        "driver_ids": [],
        "physical_status": "UNVERIFIED",
        "installed_devices": [],
        "build_kind": "firmware-binary",
    },
    {
        "profile_id": "stm32u585ci-compile-only",
        "profile_source": "firmware/platforms/second_vendor/profile.json",
        "manifest_path": "crates/helmet-bsp-second-vendor/Cargo.toml",
        "target_triple": "thumbv8m.main-none-eabihf",
        "toolchain": "1.88.0",
        "features": ["stm32u585ci"],
        "artifact_glob": "target/thumbv8m.main-none-eabihf/release/deps/libhelmet_bsp_second_vendor-*.rlib",
        "driver_ids": [],
        "physical_status": "UNVERIFIED",
        "installed_devices": [],
        "build_kind": "bsp-library",
    },
)


class MatrixError(ValueError):
    """Invalid or unverifiable firmware matrix input."""


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def confined_file(root: Path, relative: str, description: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts or not relative.strip():
        raise MatrixError(f"{description} must be a confined relative path")
    resolved_root = root.resolve()
    resolved = (root / candidate).resolve()
    if resolved_root not in resolved.parents or not resolved.is_file():
        raise MatrixError(f"{description} is missing or escapes its root: {relative}")
    return resolved


def _validate_profile_source(root: Path, profile: dict[str, Any]) -> None:
    source_path = confined_file(root, profile["profile_source"], "profile_source")
    if profile["profile_id"] == "renode-nrf52840-dk-simulator":
        source = source_path.read_text(encoding="utf-8")
        required = (
            'profile_id: "renode-nrf52840-dk-simulator"',
            "devices: &[]",
            "PlatformCapability::GpioOutput",
        )
        if any(fragment not in source for fragment in required):
            raise MatrixError("Renode profile no longer matches the declared simulator-only build")
    elif profile["profile_id"] == "nrf52840-dongle-compile-only":
        document = json.loads(source_path.read_text(encoding="utf-8"))
        target = document.get("target", {})
        board = document.get("board", {})
        identity = board.get("identity", {})
        not_claimed = set(document.get("explicitly_not_claimed", []))
        if document.get("profile_id") != profile["profile_id"]:
            raise MatrixError("nRF52840 Dongle profile ID does not match the build matrix")
        if document.get("physical_status") != "UNVERIFIED" or board.get("selected") is not True:
            raise MatrixError("PCA10059 must identify the board model but remain physically UNVERIFIED")
        if identity.get("model") != "nRF52840 Dongle (PCA10059)" or identity.get("revision") != "UNVERIFIED":
            raise MatrixError("PCA10059 identity or unknown physical revision was changed")
        if document.get("devices") != []:
            raise MatrixError("PCA10059 compile-only profile must not claim installed devices")
        if target.get("mcu") != "nRF52840" or target.get("hal") != "embassy-nrf 0.8.0":
            raise MatrixError("PCA10059 MCU or pinned Embassy HAL differs from the profile")
        if target.get("target_triple") != profile["target_triple"]:
            raise MatrixError("PCA10059 target triple differs from its profile")
        if profile["toolchain"] not in str(target.get("toolchain", "")):
            raise MatrixError("PCA10059 toolchain differs from its profile")
        if target.get("feature") not in profile["features"]:
            raise MatrixError("PCA10059 feature differs from its profile")
        if not {"ble_stack", "usb_dfu_package", "physical_hil", "installed_sensors"}.issubset(not_claimed):
            raise MatrixError("PCA10059 profile must preserve its explicit evidence limitations")
        if document.get("support_maturity") not in {"UNVERIFIED", "TARGET_BUILD_VERIFIED"}:
            raise MatrixError("PCA10059 support maturity is not a recognized evidence state")
    elif profile["profile_id"] == "stm32u585ci-compile-only":
        document = json.loads(source_path.read_text(encoding="utf-8"))
        target = document.get("target", {})
        if document.get("profile_id") != profile["profile_id"]:
            raise MatrixError("second-vendor profile ID does not match the build matrix")
        if document.get("physical_status") != "UNVERIFIED" or document.get("board", {}).get("selected") is not False:
            raise MatrixError("second-vendor profile must remain compile-only and physically unverified")
        if document.get("devices") != []:
            raise MatrixError("second-vendor profile must not claim installed devices")
        if target.get("target_triple") != profile["target_triple"]:
            raise MatrixError("second-vendor target triple differs from its profile")
        if profile["toolchain"] not in str(target.get("toolchain", "")):
            raise MatrixError("second-vendor toolchain differs from its profile")
        if target.get("feature") not in profile["features"]:
            raise MatrixError("second-vendor feature differs from its profile")
    else:
        raise MatrixError(f"unrecognized profile: {profile['profile_id']}")


def validate_profile(root: Path, source: dict[str, Any]) -> dict[str, Any]:
    required = (
        "profile_id", "profile_source", "manifest_path", "target_triple",
        "toolchain", "features", "artifact_glob", "driver_ids",
        "physical_status", "installed_devices", "build_kind",
    )
    missing = [key for key in required if key not in source]
    if missing:
        raise MatrixError(f"profile is missing fields: {', '.join(missing)}")
    if not isinstance(source["profile_id"], str) or not source["profile_id"]:
        raise MatrixError("profile_id must be a non-empty string")
    if source["physical_status"] != "UNVERIFIED":
        raise MatrixError("firmware build profiles must remain physically UNVERIFIED")
    if source["installed_devices"] != []:
        raise MatrixError("no installed sensor/device is established by this build matrix")
    if source["driver_ids"] != []:
        raise MatrixError("driver selections require separately verified installed-device bindings")
    if not isinstance(source["features"], list) or not source["features"]:
        raise MatrixError("each profile requires an explicit non-empty Cargo feature list")
    if any(not isinstance(item, str) or not item for item in source["features"]):
        raise MatrixError("Cargo features must be non-empty strings")
    manifest = confined_file(root, source["manifest_path"], "manifest_path")
    profile_source = confined_file(root, source["profile_source"], "profile_source")
    lockfile = manifest.parent / "Cargo.lock"
    if not lockfile.is_file():
        raise MatrixError(f"locked build requires {lockfile.relative_to(root)}")
    pattern = Path(source["artifact_glob"])
    if pattern.is_absolute() or ".." in pattern.parts:
        raise MatrixError("artifact_glob must be relative to the Cargo manifest directory")
    _validate_profile_source(root, source)
    normalized = dict(source)
    normalized["manifest_path"] = Path(source["manifest_path"]).as_posix()
    normalized["profile_source"] = Path(source["profile_source"]).as_posix()
    normalized["features"] = sorted(set(source["features"]))
    normalized["driver_ids"] = sorted(set(source["driver_ids"]))
    normalized["profile_sha256"] = sha256_file(profile_source)
    normalized["cargo_lock_sha256"] = sha256_file(lockfile)
    normalized["config_sha256"] = sha256_bytes(canonical_json({
        key: normalized[key]
        for key in (
            "profile_id", "profile_source", "manifest_path", "target_triple",
            "toolchain", "features", "artifact_glob", "driver_ids",
            "physical_status", "installed_devices", "build_kind",
        )
    }))
    return normalized


def build_plan(root: Path, source_sha: str) -> dict[str, Any]:
    if not SHA40.fullmatch(source_sha):
        raise MatrixError("source_sha must be a full lowercase Git commit SHA")
    profiles = [validate_profile(root, item) for item in PROFILE_BUILDS]
    profiles.sort(key=lambda item: item["profile_id"])
    return {
        "schema_version": SCHEMA_VERSION,
        "document_type": "firmware_build_matrix",
        "source_sha": source_sha,
        "profiles": profiles,
    }


def _spdx_id(package: dict[str, Any]) -> str:
    identity = "\0".join((
        str(package.get("name", "")),
        str(package.get("version", "")),
        str(package.get("source") or "workspace"),
    ))
    return "SPDXRef-" + sha256_bytes(identity.encode("utf-8"))[:20]


def build_spdx(metadata: dict[str, Any], created: str) -> dict[str, Any]:
    packages = metadata.get("packages")
    if not isinstance(packages, list):
        raise MatrixError("cargo metadata has no packages list")
    package_ids: dict[str, str] = {}
    sbom_packages = []
    for package in sorted(packages, key=lambda item: (
        str(item.get("name", "")), str(item.get("version", "")), str(item.get("id", ""))
    )):
        package_id = str(package.get("id", ""))
        if not package_id:
            raise MatrixError("cargo metadata package is missing its package ID")
        spdx_id = _spdx_id(package)
        package_ids[package_id] = spdx_id
        sbom_packages.append({
            "name": package.get("name", "UNKNOWN"),
            "SPDXID": spdx_id,
            "versionInfo": package.get("version", "UNKNOWN"),
            "downloadLocation": NOASSERTION,
            "filesAnalyzed": False,
            "licenseConcluded": NOASSERTION,
            "licenseDeclared": package.get("license") or NOASSERTION,
            "copyrightText": NOASSERTION,
            "primaryPackagePurpose": "APPLICATION" if any("bin" in target.get("kind", []) for target in package.get("targets", [])) else "LIBRARY",
            "externalRefs": [{
                "referenceCategory": "PACKAGE-MANAGER",
                "referenceType": "purl",
                "referenceLocator": f"pkg:cargo/{quote(str(package.get('name', 'UNKNOWN')), safe='-._~')}@{quote(str(package.get('version', 'UNKNOWN')), safe='.-_~')}",
            }],
        })
    relationships = []
    resolve = metadata.get("resolve") or {}
    root_package = resolve.get("root")
    if root_package in package_ids:
        relationships.append({
            "spdxElementId": "SPDXRef-DOCUMENT",
            "relationshipType": "DESCRIBES",
            "relatedSpdxElement": package_ids[root_package],
        })
    for node in sorted(resolve.get("nodes") or [], key=lambda item: str(item.get("id", ""))):
        source_id = package_ids.get(str(node.get("id", "")))
        if not source_id:
            continue
        for dependency in sorted(node.get("deps") or [], key=lambda item: str(item.get("pkg", ""))):
            target_id = package_ids.get(str(dependency.get("pkg", "")))
            if target_id:
                relationships.append({
                    "spdxElementId": source_id,
                    "relationshipType": "DEPENDS_ON",
                    "relatedSpdxElement": target_id,
                })
    relationships.sort(key=lambda item: (
        item["spdxElementId"], item["relationshipType"], item["relatedSpdxElement"]
    ))
    document = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": "helmet-firmware-cargo-dependencies",
        "creationInfo": {"created": created, "creators": ["Tool: helmet-firmware-matrix"]},
        "documentNamespace": "",
        "packages": sbom_packages,
        "relationships": relationships,
    }
    namespace_digest = sha256_bytes(canonical_json({
        key: value for key, value in document.items() if key != "documentNamespace"
    }))
    document["documentNamespace"] = f"https://spdx.org/spdxdocs/helmet-firmware-{namespace_digest}"
    return document


def _git_created(root: Path, source_sha: str) -> str:
    result = subprocess.run(
        ["git", "show", "-s", "--format=%cI", source_sha],
        cwd=root, capture_output=True, text=True, check=False, timeout=30,
    )
    if result.returncode or not result.stdout.strip():
        raise MatrixError("unable to read the exact source commit timestamp")
    return result.stdout.strip().replace("+00:00", "Z")


def _run(command: list[str], root: Path) -> None:
    result = subprocess.run(
        command, cwd=root, capture_output=True, text=True, check=False, timeout=1800,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout)[-8000:]
        raise MatrixError(f"command failed ({result.returncode}): {' '.join(command)}\n{detail}")


def write_build_manifest(
    output_dir: Path,
    profile: dict[str, Any],
    source_sha: str,
    command: list[str],
    artifact_paths: list[Path],
    sbom_path: Path,
    workflow: dict[str, Any],
    notices_manifest_path: Path | None = None,
    notices_markdown_path: Path | None = None,
) -> Path:
    artifacts = []
    for path in sorted(artifact_paths, key=lambda item: item.name):
        if not path.is_file():
            raise MatrixError(f"artifact is missing: {path}")
        artifacts.append({
            "path": path.name,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "document_type": "firmware_build_provenance",
        "source": {
            "repository": workflow.get("repository") or "UNVERIFIED",
            "commit_sha": source_sha,
        },
        "profile": {
            "profile_id": profile["profile_id"],
            "profile_source": profile["profile_source"],
            "profile_sha256": profile["profile_sha256"],
            "configuration_sha256": profile["config_sha256"],
            "physical_status": "UNVERIFIED",
            "installed_devices": [],
            "driver_ids": [],
        },
        "build": {
            "manifest_path": profile["manifest_path"],
            "cargo_lock_sha256": profile["cargo_lock_sha256"],
            "toolchain": profile["toolchain"],
            "target_triple": profile["target_triple"],
            "features": profile["features"],
            "command": command,
            "locked": True,
            "result": "passed",
        },
        "sbom": {
            "path": sbom_path.name,
            "sha256": sha256_file(sbom_path),
            "format": "SPDX-2.3",
        },
        "artifacts": artifacts,
        "verification": {
            "locked_build": "passed",
            "tests": "not_run_by_this_build_workflow",
            "physical_acceptance": "not_claimed",
            "clinical_validity": "not_claimed",
        },
        "workflow": workflow,
    }
    if notices_manifest_path is not None and notices_markdown_path is not None:
        manifest["notices"] = {
            "manifest_path": notices_manifest_path.name,
            "manifest_sha256": sha256_file(notices_manifest_path),
            "markdown_path": notices_markdown_path.name,
            "markdown_sha256": sha256_file(notices_markdown_path),
        }
    path = output_dir / "build-manifest.json"
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def build_profile(root: Path, profile_id: str, source_sha: str, output_dir: Path) -> Path:
    plan = build_plan(root, source_sha)
    profile = next((item for item in plan["profiles"] if item["profile_id"] == profile_id), None)
    if profile is None:
        raise MatrixError(f"profile is not in the validated matrix: {profile_id}")
    current_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
        text=True, check=False, timeout=30,
    )
    if current_sha.returncode or current_sha.stdout.strip() != source_sha:
        raise MatrixError("checked-out source SHA does not match requested source_sha")
    manifest = root / profile["manifest_path"]
    manifest_dir = manifest.parent
    features = ",".join(profile["features"])
    command = [
        "cargo", f"+{profile['toolchain']}", "build",
        "--manifest-path", str(manifest), "--locked",
        "--target", profile["target_triple"], "--features", features, "--release",
    ]
    _run(command, root)
    metadata_command = [
        "cargo", f"+{profile['toolchain']}", "metadata", "--format-version", "1",
        "--manifest-path", profile["manifest_path"], "--locked",
        "--filter-platform", profile["target_triple"], "--features", features,
    ]
    metadata_result = subprocess.run(
        metadata_command, cwd=root, capture_output=True, text=True,
        check=False, timeout=180,
    )
    if metadata_result.returncode:
        raise MatrixError("cargo metadata failed: " + metadata_result.stderr[-8000:])
    metadata = json.loads(metadata_result.stdout)
    created = _git_created(root, source_sha)
    output_dir.mkdir(parents=True, exist_ok=True)
    sbom = build_spdx(metadata, created)
    sbom_path = output_dir / "sbom.spdx.json"
    sbom_path.write_text(json.dumps(sbom, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    notices_manifest_path, notices_markdown_path = collect_cargo_notices(metadata, output_dir, root)
    pattern = str(manifest_dir / profile["artifact_glob"])
    candidates = sorted(Path(item) for item in glob.glob(pattern))
    if not candidates:
        raise MatrixError(f"build produced no artifact matching {profile['artifact_glob']}")
    copied = []
    for index, candidate in enumerate(candidates):
        if not candidate.is_file():
            continue
        name = candidate.name if len(candidates) == 1 else f"{index:02d}-{candidate.name}"
        destination = output_dir / name
        shutil.copy2(candidate, destination)
        copied.append(destination)
    if not copied:
        raise MatrixError("build artifact glob matched no files")
    workflow = {
        "repository": os.environ.get("GITHUB_REPOSITORY", "local"),
        "workflow": os.environ.get("GITHUB_WORKFLOW", "local"),
        "run_id": os.environ.get("GITHUB_RUN_ID"),
        "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "run_url": (
            f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
            if all(os.environ.get(key) for key in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
            else None
        ),
    }
    return write_build_manifest(
        output_dir, profile, source_sha, command, copied, sbom_path, workflow,
        notices_manifest_path, notices_markdown_path,
    )


def verify_manifest(manifest_path: Path) -> list[str]:
    errors = []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return [f"cannot read build manifest: {error}"]
    if manifest.get("schema_version") != SCHEMA_VERSION:
        errors.append("unsupported manifest schema_version")
    if manifest.get("document_type") != "firmware_build_provenance":
        errors.append("unexpected manifest document_type")
    source_sha = manifest.get("source", {}).get("commit_sha", "")
    if not SHA40.fullmatch(source_sha):
        errors.append("manifest source commit SHA is invalid")
    profile = manifest.get("profile", {})
    if profile.get("physical_status") != "UNVERIFIED":
        errors.append("manifest must preserve physical_status UNVERIFIED")
    if profile.get("installed_devices") != [] or profile.get("driver_ids") != []:
        errors.append("manifest cannot invent installed devices or driver selections")
    build = manifest.get("build", {})
    if build.get("locked") is not True or build.get("result") != "passed":
        errors.append("manifest does not record a successful locked build")
    if manifest.get("verification", {}).get("physical_acceptance") != "not_claimed":
        errors.append("manifest must not claim physical acceptance")
    root = manifest_path.parent
    sbom = manifest.get("sbom", {})
    try:
        sbom_path = confined_file(root, str(sbom.get("path", "")), "SBOM")
        if sha256_file(sbom_path) != sbom.get("sha256"):
            errors.append("SBOM SHA-256 does not match")
    except (MatrixError, NoticeError) as error:
        errors.append(str(error))
    notices = manifest.get("notices")
    if notices is not None:
        for path_key, hash_key in (("manifest_path", "manifest_sha256"), ("markdown_path", "markdown_sha256")):
            try:
                notice_path = confined_file(root, str(notices.get(path_key, "")), "third-party notices")
                if sha256_file(notice_path) != notices.get(hash_key): errors.append(f"third-party notices SHA-256 does not match: {path_key}")
            except MatrixError as error: errors.append(str(error))
        errors.extend(verify_notice_bundle(root / str(notices.get("manifest_path", ""))))
    for artifact in manifest.get("artifacts", []):
        try:
            path = confined_file(root, str(artifact.get("path", "")), "artifact")
        except MatrixError as error:
            errors.append(str(error))
            continue
        if path.stat().st_size != artifact.get("size_bytes"):
            errors.append(f"artifact size does not match: {artifact.get('path')}")
        if sha256_file(path) != artifact.get("sha256"):
            errors.append(f"artifact SHA-256 does not match: {artifact.get('path')}")
    if not manifest.get("artifacts"):
        errors.append("manifest contains no build artifacts")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan_parser = commands.add_parser("plan", help="validate and emit the deterministic profile build matrix")
    plan_parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    plan_parser.add_argument("--source-sha", required=True)
    plan_parser.add_argument("--output", type=Path)
    build_parser = commands.add_parser("build", help="build one exact profile and emit SBOM/provenance")
    build_parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    build_parser.add_argument("--profile-id", required=True)
    build_parser.add_argument("--source-sha", required=True)
    build_parser.add_argument("--output-dir", type=Path, required=True)
    verify_parser = commands.add_parser("verify", help="verify artifact and SBOM hashes in a build manifest")
    verify_parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            document = build_plan(args.repo_root.resolve(), args.source_sha)
            rendered = json.dumps(document, indent=2, sort_keys=True) + "\n"
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(rendered, encoding="utf-8")
            else:
                sys.stdout.write(rendered)
            return 0
        if args.command == "build":
            manifest = build_profile(
                args.repo_root.resolve(), args.profile_id, args.source_sha, args.output_dir.resolve()
            )
            print(manifest)
            return 0
        if args.command == "verify":
            errors = verify_manifest(args.manifest.resolve())
            if errors:
                print("\n".join(errors), file=sys.stderr)
                return 1
            print("firmware artifact manifest and SHA-256 checks: passed")
            return 0
    except (MatrixError, NoticeError, OSError, json.JSONDecodeError, subprocess.TimeoutExpired) as error:
        print(f"firmware-matrix: {error}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
