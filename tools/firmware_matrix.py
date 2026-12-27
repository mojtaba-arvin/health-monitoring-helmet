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
import tomllib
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

# Matrix profiles are loaded from firmware/build-matrix.yaml after path helpers.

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


def load_build_config(root: Path) -> dict[str, Any]:
    path = confined_file(root, "firmware/build-matrix.yaml", "build matrix")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise MatrixError(f"build matrix is not valid JSON-compatible YAML: {error}") from error
    if config.get("schema_version") != 1 or config.get("document_type") != "firmware_build_matrix_config":
        raise MatrixError("unsupported firmware build-matrix configuration")
    if not isinstance(config.get("profiles"), list) or not config["profiles"]:
        raise MatrixError("firmware build matrix must declare profiles")
    if not isinstance(config.get("source_proposal_coverage"), dict):
        raise MatrixError("firmware build matrix must bind source-proposal coverage")
    return config


def git_blob_sha(path: Path) -> str:
    content = path.read_bytes()
    header = b"blob " + str(len(content)).encode("ascii") + bytes([0])
    return hashlib.sha1(header + content).hexdigest()


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
PROFILE_BUILDS = tuple(load_build_config(REPOSITORY_ROOT)["profiles"])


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
        return

    try:
        document = json.loads(source_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise MatrixError(f"profile source is not valid JSON: {profile['profile_source']}: {error}") from error
    target = document.get("target", {})
    board = document.get("board", {})
    identity = board.get("identity")
    if document.get("profile_id") != profile["profile_id"]:
        raise MatrixError(f"profile ID does not match build matrix: {profile['profile_id']}")
    if document.get("physical_status") != "UNVERIFIED":
        raise MatrixError(f"{profile['profile_id']} must remain physically UNVERIFIED")
    if document.get("support_maturity") not in {"UNVERIFIED", "TARGET_BUILD_VERIFIED"}:
        raise MatrixError(f"{profile['profile_id']} has an unsupported support_maturity state")
    if target.get("target_triple") != profile["target_triple"]:
        raise MatrixError(f"{profile['profile_id']} target triple differs from its profile")
    if profile["toolchain"] not in str(target.get("toolchain", "")):
        raise MatrixError(f"{profile['profile_id']} toolchain differs from its profile")
    if profile.get("hal") and target.get("hal") != profile["hal"]:
        raise MatrixError(f"{profile['profile_id']} HAL version differs from its profile")
    if profile.get("mcu") and target.get("mcu") != profile["mcu"]:
        raise MatrixError(f"{profile['profile_id']} MCU identity differs from its profile")
    if target.get("feature") not in profile["features"]:
        raise MatrixError(f"{profile['profile_id']} feature differs from its profile")
    if profile.get("board_selected") is not None:
        if board.get("selected") is not profile["board_selected"]:
            raise MatrixError(f"{profile['profile_id']} board selection differs from its profile")
        if profile["board_selected"]:
            if not isinstance(identity, dict) or identity.get("model") != profile.get("board_model"):
                raise MatrixError(f"{profile['profile_id']} selected board identity differs from its profile")
        elif identity is not None:
            raise MatrixError(f"{profile['profile_id']} must not select a carrier board")
    device_ids = sorted(
        item.get("instance_id", "") for item in document.get("devices", [])
        if isinstance(item, dict)
    )
    if device_ids != sorted(profile.get("profile_device_ids", [])):
        raise MatrixError(f"{profile['profile_id']} profile device descriptors differ from the build matrix")
    not_claimed = set(document.get("explicitly_not_claimed", []))
    required_not_claimed = set(profile.get("required_not_claimed", []))
    if not required_not_claimed.issubset(not_claimed):
        missing = sorted(required_not_claimed - not_claimed)
        raise MatrixError(f"{profile['profile_id']} omits explicit limitations: {', '.join(missing)}")


def validate_profile(root: Path, source: dict[str, Any]) -> dict[str, Any]:
    required = (
        "profile_id", "profile_source", "manifest_path", "target_triple",
        "toolchain", "cargo_toolchain", "toolchain_kind", "toolchain_version",
        "features", "artifact_glob", "driver_ids", "physical_status",
        "installed_devices", "build_kind", "cargo_target_kind",
        "build_std_components", "emulator_status", "emulator_reason",
        "profile_device_ids", "required_not_claimed",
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
    if source["toolchain_kind"] not in {"stable", "esp"}:
        raise MatrixError("toolchain_kind must be stable or esp")
    if not source["toolchain_version"] or not source["cargo_toolchain"]:
        raise MatrixError("toolchain version and cargo toolchain alias are required")
    if source["toolchain_kind"] == "stable":
        if source["toolchain"] != source["toolchain_version"] or source["cargo_toolchain"] != source["toolchain_version"]:
            raise MatrixError("stable profile toolchain and cargo alias must be pinned to the same version")
        if source.get("toolchain_installer") or source.get("toolchain_installer_version") or source["build_std_components"]:
            raise MatrixError("stable toolchains must not declare Espressif installer or build-std settings")
    else:
        if source["toolchain"] != f"esp-{source['toolchain_version']}" or source["cargo_toolchain"] != "esp":
            raise MatrixError("Espressif toolchain alias/version is not pinned correctly")
        if source.get("toolchain_installer") != "espup" or not source.get("toolchain_installer_version"):
            raise MatrixError("Espressif profiles require a pinned espup installer")
        if source["build_std_components"] != ["core", "alloc"]:
            raise MatrixError("Espressif profile must pin build-std components core,alloc")
    if source["emulator_status"] not in {"SUPPORTED", "UNSUPPORTED"} or not source["emulator_reason"].strip():
        raise MatrixError("every profile must explicitly declare emulator availability and its reason")
    if source["cargo_target_kind"] not in {"default", "bin", "example", "lib"}:
        raise MatrixError("cargo_target_kind must be default, bin, example, or lib")
    if source["cargo_target_kind"] in {"bin", "example"} and not source.get("cargo_target_name"):
        raise MatrixError("bin and example targets require cargo_target_name")
    if source["build_kind"] not in {"firmware-binary", "bsp-example-binary", "bsp-library"}:
        raise MatrixError("unsupported build_kind")
    manifest = confined_file(root, source["manifest_path"], "manifest_path")
    profile_source = confined_file(root, source["profile_source"], "profile_source")
    lockfile = manifest.parent / "Cargo.lock"
    if not lockfile.is_file() or lockfile.stat().st_size == 0:
        raise MatrixError(f"locked build requires a non-empty {lockfile.relative_to(root)}")
    try:
        manifest_data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        lock_data = tomllib.loads(lockfile.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise MatrixError(f"Cargo manifest/lockfile is invalid for {source['profile_id']}: {error}") from error
    package_name = manifest_data.get("package", {}).get("name")
    locked_names = {item.get("name") for item in lock_data.get("package", [])}
    if not package_name or package_name not in locked_names:
        raise MatrixError(f"{source['profile_id']} Cargo.lock does not contain its root package {package_name!r}")
    pattern = Path(source["artifact_glob"])
    if pattern.is_absolute() or ".." in pattern.parts:
        raise MatrixError("artifact_glob must be relative to the Cargo manifest directory")
    _validate_profile_source(root, source)
    normalized = dict(source)
    normalized["manifest_path"] = Path(source["manifest_path"]).as_posix()
    normalized["profile_source"] = Path(source["profile_source"]).as_posix()
    normalized["features"] = sorted(set(source["features"]))
    normalized["driver_ids"] = sorted(set(source["driver_ids"]))
    normalized["profile_device_ids"] = sorted(set(source["profile_device_ids"]))
    normalized["required_not_claimed"] = sorted(set(source["required_not_claimed"]))
    normalized["profile_sha256"] = sha256_file(profile_source)
    normalized["cargo_lock_sha256"] = sha256_file(lockfile)
    config_keys = (
        "profile_id", "profile_source", "manifest_path", "target_triple", "toolchain",
        "cargo_toolchain", "toolchain_kind", "toolchain_version", "toolchain_installer",
        "toolchain_installer_version", "build_std_components", "features", "artifact_glob",
        "driver_ids", "physical_status", "installed_devices", "build_kind",
        "cargo_target_kind", "cargo_target_name", "emulator_status", "emulator_reason",
        "hal", "mcu", "board_selected", "board_model", "profile_device_ids",
        "required_not_claimed",
    )
    normalized["config_sha256"] = sha256_bytes(canonical_json({
        key: normalized.get(key) for key in config_keys
    }))
    return normalized


def build_plan(root: Path, source_sha: str) -> dict[str, Any]:
    if not SHA40.fullmatch(source_sha):
        raise MatrixError("source_sha must be a full lowercase Git commit SHA")
    config = load_build_config(root)
    coverage_config = config["source_proposal_coverage"]
    coverage_path = confined_file(root, coverage_config["map_path"], "source-proposal coverage map")
    coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    section = next(
        (item for item in coverage.get("delivery_stages", []) if item.get("id") == coverage_config["section_id"]),
        None,
    )
    if section is None or coverage_config["issue"] not in section.get("issues", []):
        raise MatrixError("firmware matrix is no longer covered by the configured source-proposal delivery stage")

    task_plan_path = confined_file(root, "docs/plan/tasks/m4-post-1090-firmware.json", "firmware task plan")
    task_plan = json.loads(task_plan_path.read_text(encoding="utf-8"))
    task = next(
        (item for item in task_plan.get("tasks", []) if item.get("issue") == coverage_config["issue"]),
        None,
    )
    if task is None or task.get("id") != coverage_config.get("task_id"):
        raise MatrixError("firmware matrix task ID does not match the maintained task plan")
    required_acceptance = {
        "test_firmware_matrix_covers_every_supported_proposal_board",
        "test_matrix_pins_target_toolchain_and_feature_set",
        "test_cross_builds_are_deterministic_and_use_locked_dependencies",
        "test_unsupported_runtime_emulator_is_reported_not_skipped_silently",
        "test_ci_artifacts_record_source_profile_and_toolchain_sha",
        "test_firmware_matrix_signing_verification_runs_for_each_release_profile",
    }
    if not required_acceptance.issubset(set(task.get("acceptance", []))):
        raise MatrixError("firmware matrix task acceptance tests are incomplete")

    catalog_path = confined_file(root, "docs/hardware/supported-matrix.yaml", "supported-board matrix")
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog_profiles = catalog.get("profiles", [])
    buildable = [item for item in catalog_profiles if item.get("buildable") is True]
    catalog_ids = {item.get("build_profile_id") for item in buildable}
    config_ids = {item.get("profile_id") for item in config["profiles"]}
    if None in catalog_ids or catalog_ids != config_ids:
        raise MatrixError("firmware/build-matrix.yaml must cover exactly every buildable supported-matrix profile")

    catalog_by_id = {item["build_profile_id"]: item for item in buildable}
    profiles = []
    for source in config["profiles"]:
        catalog_profile = catalog_by_id[source["profile_id"]]
        if catalog_profile.get("source", {}).get("path") != source["profile_source"]:
            raise MatrixError(f"{source['profile_id']} source path differs from supported-matrix catalog")
        if catalog_profile.get("emulator_status") != source["emulator_status"] or catalog_profile.get("emulator_reason") != source["emulator_reason"]:
            raise MatrixError(f"{source['profile_id']} emulator disposition differs from supported-matrix catalog")
        source_path = confined_file(root, source["profile_source"], "profile_source")
        actual_blob_sha = git_blob_sha(source_path)
        if catalog_profile.get("source", {}).get("sha") != actual_blob_sha:
            raise MatrixError(f"{source['profile_id']} supported-matrix source SHA is not the Git blob SHA")
        normalized = validate_profile(root, source)
        normalized["profile_source_blob_sha"] = actual_blob_sha
        profiles.append(normalized)
    profiles.sort(key=lambda item: item["profile_id"])
    return {
        "schema_version": SCHEMA_VERSION,
        "document_type": "firmware_build_matrix",
        "source_sha": source_sha,
        "source_proposal_coverage": coverage_config,
        "supported_matrix_version": catalog.get("catalog_version"),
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


def _run(command: list[str], root: Path, env: dict[str, str] | None = None) -> None:
    result = subprocess.run(
        command, cwd=root, env=env, capture_output=True, text=True, check=False, timeout=3600,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout)[-8000:]
        raise MatrixError(f"command failed ({result.returncode}): {' '.join(command)}\n{detail}")


def build_command(root: Path, profile: dict[str, Any]) -> list[str]:
    manifest = root / profile["manifest_path"]
    command = [
        "cargo", f"+{profile['cargo_toolchain']}", "build",
        "--manifest-path", str(manifest), "--locked",
    ]
    components = profile.get("build_std_components", [])
    if components:
        command.append("-Zbuild-std=" + ",".join(components))
    command.extend([
        "--target", profile["target_triple"],
        "--features", ",".join(profile["features"]),
    ])
    target_kind = profile["cargo_target_kind"]
    if target_kind == "bin":
        command.extend(["--bin", profile["cargo_target_name"]])
    elif target_kind == "example":
        command.extend(["--example", profile["cargo_target_name"]])
    elif target_kind == "lib":
        command.append("--lib")
    elif target_kind != "default":
        raise MatrixError(f"unsupported Cargo target kind: {target_kind}")
    command.append("--release")
    return command


def toolchain_fingerprint(profile: dict[str, Any], rustc_report: str) -> str:
    identity = {
        "toolchain": profile["toolchain"],
        "cargo_toolchain": profile["cargo_toolchain"],
        "toolchain_kind": profile["toolchain_kind"],
        "toolchain_version": profile["toolchain_version"],
        "toolchain_installer": profile.get("toolchain_installer"),
        "toolchain_installer_version": profile.get("toolchain_installer_version"),
        "target_triple": profile["target_triple"],
        "rustc_report": rustc_report.strip(),
    }
    return sha256_bytes(canonical_json(identity))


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
    toolchain_report: str | None = None,
    toolchain_sha256: str | None = None,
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
    report = toolchain_report or "rustc report not supplied (test fixture)"
    fingerprint = toolchain_sha256 or toolchain_fingerprint(profile, report)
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
            "profile_source_blob_sha": profile.get("profile_source_blob_sha"),
            "configuration_sha256": profile["config_sha256"],
            "physical_status": "UNVERIFIED",
            "installed_devices": [],
            "driver_ids": [],
            "emulator": {
                "status": profile["emulator_status"],
                "reason": profile["emulator_reason"],
            },
        },
        "build": {
            "manifest_path": profile["manifest_path"],
            "cargo_lock_sha256": profile["cargo_lock_sha256"],
            "toolchain": profile["toolchain"],
            "cargo_toolchain": profile["cargo_toolchain"],
            "toolchain_kind": profile["toolchain_kind"],
            "toolchain_version": profile["toolchain_version"],
            "toolchain_installer": profile.get("toolchain_installer"),
            "toolchain_installer_version": profile.get("toolchain_installer_version"),
            "toolchain_sha256": fingerprint,
            "rustc_report": report,
            "target_triple": profile["target_triple"],
            "features": profile["features"],
            "cargo_target_kind": profile["cargo_target_kind"],
            "cargo_target_name": profile.get("cargo_target_name"),
            "build_std_components": profile.get("build_std_components", []),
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
            "runtime_emulation": profile["emulator_status"].lower(),
            "runtime_emulation_reason": profile["emulator_reason"],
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

    build_env = os.environ.copy()
    build_env["GIT_COMMIT_SHA"] = source_sha
    rustc_result = subprocess.run(
        ["rustc", f"+{profile['cargo_toolchain']}", "--version", "--verbose"],
        cwd=root, env=build_env, capture_output=True, text=True, check=False, timeout=90,
    )
    if rustc_result.returncode:
        raise MatrixError("cannot identify pinned Rust toolchain: " + rustc_result.stderr[-8000:])
    rustc_report = rustc_result.stdout.strip()
    toolchain_sha = toolchain_fingerprint(profile, rustc_report)

    manifest = root / profile["manifest_path"]
    manifest_dir = manifest.parent
    command = build_command(root, profile)
    _run(command, root, env=build_env)
    metadata_command = [
        "cargo", f"+{profile['cargo_toolchain']}", "metadata", "--format-version", "1",
        "--manifest-path", profile["manifest_path"], "--locked",
        "--filter-platform", profile["target_triple"], "--features", ",".join(profile["features"]),
    ]
    metadata_result = subprocess.run(
        metadata_command, cwd=root, env=build_env, capture_output=True, text=True,
        check=False, timeout=240,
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
        notices_manifest_path, notices_markdown_path, rustc_report, toolchain_sha,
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
    if not SHA40.fullmatch(str(profile.get("profile_source_blob_sha") or "")):
        errors.append("manifest profile source blob SHA is missing or invalid")
    emulator = profile.get("emulator", {})
    if emulator.get("status") not in {"SUPPORTED", "UNSUPPORTED"} or not str(emulator.get("reason", "")).strip():
        errors.append("manifest must record explicit emulator disposition and reason")
    build = manifest.get("build", {})
    if build.get("locked") is not True or build.get("result") != "passed":
        errors.append("manifest does not record a successful locked build")
    if "--locked" not in build.get("command", []):
        errors.append("manifest build command does not contain --locked")
    report = str(build.get("rustc_report") or "").strip()
    fingerprint_payload = {
        "toolchain": build.get("toolchain"),
        "cargo_toolchain": build.get("cargo_toolchain"),
        "toolchain_kind": build.get("toolchain_kind"),
        "toolchain_version": build.get("toolchain_version"),
        "toolchain_installer": build.get("toolchain_installer"),
        "toolchain_installer_version": build.get("toolchain_installer_version"),
        "target_triple": build.get("target_triple"),
        "rustc_report": report,
    }
    expected_toolchain_sha = sha256_bytes(canonical_json(fingerprint_payload))
    if not re.fullmatch(r"[0-9a-f]{64}", str(build.get("toolchain_sha256") or "")) or build.get("toolchain_sha256") != expected_toolchain_sha:
        errors.append("manifest toolchain SHA-256 does not match the pinned toolchain report")
    if not report:
        errors.append("manifest does not include rustc --version --verbose output")
    verification = manifest.get("verification", {})
    if verification.get("runtime_emulation") != str(emulator.get("status", "")).lower():
        errors.append("manifest emulator verification status differs from profile disposition")
    if verification.get("runtime_emulation_reason") != emulator.get("reason"):
        errors.append("manifest emulator reason differs from profile disposition")
    if verification.get("physical_acceptance") != "not_claimed":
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
                if sha256_file(notice_path) != notices.get(hash_key):
                    errors.append(f"third-party notices SHA-256 does not match: {path_key}")
            except MatrixError as error:
                errors.append(str(error))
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
