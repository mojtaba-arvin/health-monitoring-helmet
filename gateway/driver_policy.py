"""Fail-closed trust and package-integrity policy for metadata-only drivers.

The Gateway verifies detached Ed25519 signatures with the system OpenSSL
provider, then checks exact immutable package pins. This module never imports,
loads, or executes driver code. If OpenSSL or a trust root is unavailable,
verification fails closed.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

MAX_MANIFEST_BYTES = 1_000_000
MAX_PACKAGE_BYTES = 32_000_000
MAX_PACKAGE_FILES = 128
MAX_KEY_BYTES = 16_384
IDENTIFIER = re.compile(r"^[a-z0-9]+([._-][a-z0-9]+)*$")
VERSION = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
ARTIFACT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class DriverPolicyError(ValueError):
    """A driver package failed the configured trust or compatibility policy."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class DriverTrustRoot:
    key_id: str
    public_key_pem: bytes
    authorized_driver_ids: frozenset[str]
    active: bool = True


@dataclass(frozen=True)
class DriverPackagePin:
    driver_id: str
    version: str
    source_revision: str
    package_sha256: str
    trust_root_id: str
    profile_schema_minimum: int
    profile_schema_maximum: int
    firmware_minimum: str
    firmware_maximum: str
    toolchain_minimum: str
    toolchain_maximum: str
    dependencies: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class DriverTrustPolicy:
    trust_roots: Mapping[str, DriverTrustRoot]
    package_pins: Mapping[tuple[str, str], DriverPackagePin]
    minimum_versions: Mapping[str, str]
    revision: int = 1


@dataclass(frozen=True)
class DriverAdminPrincipal:
    actor_id: str
    role: str
    purposes: frozenset[str]


@dataclass(frozen=True)
class VerifiedDriverPackage:
    driver_id: str
    version: str
    source_revision: str
    package_sha256: str
    manifest_sha256: str
    trust_root_id: str
    profile_schema_version: int
    dependencies: tuple[tuple[str, str], ...]


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DriverPolicyError("DUPLICATE_JSON_KEY", f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise DriverPolicyError("NON_FINITE_JSON", f"non-finite JSON value is forbidden: {value}")


def canonical_manifest(value: Mapping[str, Any] | bytes) -> tuple[dict[str, Any], bytes]:
    if isinstance(value, bytes):
        if not value or len(value) > MAX_MANIFEST_BYTES:
            raise DriverPolicyError("MANIFEST_SIZE", "manifest is empty or exceeds the size limit")
        try:
            document = json.loads(
                value.decode("utf-8"),
                object_pairs_hook=_unique_object,
                parse_constant=_reject_constant,
            )
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DriverPolicyError("MANIFEST_JSON", "manifest must be strict UTF-8 JSON") from exc
    elif isinstance(value, Mapping):
        try:
            document = json.loads(
                json.dumps(value, ensure_ascii=False, allow_nan=False),
                object_pairs_hook=_unique_object,
                parse_constant=_reject_constant,
            )
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            if isinstance(exc, DriverPolicyError):
                raise
            raise DriverPolicyError("MANIFEST_JSON", "manifest must contain finite JSON values") from exc
    else:
        raise DriverPolicyError("MANIFEST_TYPE", "manifest must be a mapping or UTF-8 JSON bytes")
    if not isinstance(document, dict):
        raise DriverPolicyError("MANIFEST_TYPE", "manifest must be a JSON object")
    encoded = json.dumps(
        document, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    if len(encoded) > MAX_MANIFEST_BYTES:
        raise DriverPolicyError("MANIFEST_SIZE", "canonical manifest exceeds the size limit")
    return document, encoded


def _version(value: Any, field: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise DriverPolicyError("INVALID_VERSION", f"{field} must be an exact semantic version")
    return tuple(int(part) for part in value.split("."))  # type: ignore[return-value]


def _require_manifest(document: Mapping[str, Any]) -> None:
    required = {
        "schema_version", "driver_id", "version", "vendor", "model", "source",
        "device_roles", "supported_interfaces", "required_capabilities",
        "minimum_bus_frequency_hz", "profile_schema", "firmware_compatibility",
        "toolchain_compatibility", "license", "firmware_blobs", "redistribution",
        "dependencies", "conformance_level", "known_limitations",
    }
    if set(document) - (required | {"metadata"}) or not required <= set(document):
        raise DriverPolicyError("MANIFEST_FIELDS", "manifest contains missing or unknown fields")
    if type(document["schema_version"]) is not int or document["schema_version"] != 1:
        raise DriverPolicyError("SCHEMA_VERSION", "only driver manifest schema version 1 is supported")
    driver_id = document["driver_id"]
    if not isinstance(driver_id, str) or not IDENTIFIER.fullmatch(driver_id):
        raise DriverPolicyError("DRIVER_ID", "driver identifier is invalid")
    _version(document["version"], "version")
    source = document["source"]
    if not isinstance(source, dict) or set(source) != {"url", "revision"}:
        raise DriverPolicyError("SOURCE", "source must contain only url and revision")
    if not isinstance(source["url"], str) or not source["url"] or not isinstance(source["revision"], str):
        raise DriverPolicyError("SOURCE", "source URL and immutable revision are required")
    if len(source["revision"]) < 7 or len(source["revision"]) > 128:
        raise DriverPolicyError("SOURCE_REVISION", "source revision must be immutable and bounded")
    for field in ("firmware_compatibility", "toolchain_compatibility"):
        bounds = document[field]
        if not isinstance(bounds, dict) or set(bounds) != {"minimum", "maximum"}:
            raise DriverPolicyError("VERSION_RANGE", f"{field} must have exact minimum and maximum")
        if _version(bounds["minimum"], field) > _version(bounds["maximum"], field):
            raise DriverPolicyError("VERSION_RANGE", f"{field} minimum exceeds maximum")
    schema = document["profile_schema"]
    if (
        not isinstance(schema, dict)
        or set(schema) != {"minimum", "maximum"}
        or type(schema["minimum"]) is not int
        or type(schema["maximum"]) is not int
        or schema["minimum"] < 1
        or schema["minimum"] > schema["maximum"]
    ):
        raise DriverPolicyError("PROFILE_SCHEMA_RANGE", "profile schema range is invalid")
    if not isinstance(document["firmware_blobs"], list):
        raise DriverPolicyError("FIRMWARE_BLOBS", "firmware_blobs must be an array")
    if not isinstance(document["dependencies"], list):
        raise DriverPolicyError("DEPENDENCIES", "dependencies must be an array")


def package_digest(artifacts: Mapping[str, bytes]) -> str:
    if not isinstance(artifacts, Mapping) or len(artifacts) > MAX_PACKAGE_FILES:
        raise DriverPolicyError("PACKAGE_FILES", "package file count exceeds the limit")
    if any(not isinstance(name, str) or not ARTIFACT_NAME.fullmatch(name) for name in artifacts):
        raise DriverPolicyError("ARTIFACT_NAME", "artifact names must be safe simple filenames")
    total = 0
    digest = hashlib.sha256()
    for name in sorted(artifacts):
        content = artifacts[name]
        if not isinstance(content, bytes):
            raise DriverPolicyError("ARTIFACT_TYPE", "artifact contents must be bytes")
        total += len(content)
        if total > MAX_PACKAGE_BYTES:
            raise DriverPolicyError("PACKAGE_SIZE", "package exceeds the total byte limit")
        encoded_name = name.encode("ascii")
        digest.update(len(encoded_name).to_bytes(4, "big"))
        digest.update(encoded_name)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def _verify_ed25519(
    public_key_pem: bytes,
    message: bytes,
    signature: bytes,
    *,
    openssl_binary: str,
) -> None:
    if not public_key_pem or len(public_key_pem) > MAX_KEY_BYTES:
        raise DriverPolicyError("TRUST_KEY", "trusted public key is missing or oversized")
    if not signature or len(signature) != 64 or len(message) > MAX_MANIFEST_BYTES:
        raise DriverPolicyError("SIGNATURE_FORMAT", "Ed25519 signature or message size is invalid")
    with tempfile.TemporaryDirectory(prefix="helmet-driver-verify-") as directory:
        root = Path(directory)
        key_path = root / "trusted-key.pem"
        message_path = root / "manifest.json"
        signature_path = root / "manifest.sig"
        key_path.write_bytes(public_key_pem)
        message_path.write_bytes(message)
        signature_path.write_bytes(signature)
        try:
            result = subprocess.run(
                [
                    openssl_binary, "pkeyutl", "-verify", "-pubin", "-inkey", str(key_path),
                    "-rawin", "-in", str(message_path), "-sigfile", str(signature_path),
                ],
                check=False,
                capture_output=True,
                timeout=5,
                shell=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DriverPolicyError(
                "SIGNATURE_VERIFIER_UNAVAILABLE", "OpenSSL Ed25519 verification is unavailable"
            ) from exc
        if result.returncode != 0:
            raise DriverPolicyError("INVALID_SIGNATURE", "driver manifest signature is invalid")


def verify_driver_package(
    manifest: Mapping[str, Any] | bytes,
    signature: bytes,
    key_id: str,
    artifacts: Mapping[str, bytes],
    policy: DriverTrustPolicy,
    *,
    profile_schema_version: int,
    firmware_version: str,
    toolchain_version: str,
    installed_versions: Mapping[str, str] | None = None,
    openssl_binary: str = "openssl",
) -> VerifiedDriverPackage:
    document, canonical = canonical_manifest(manifest)
    _require_manifest(document)
    if type(profile_schema_version) is not int or profile_schema_version < 1:
        raise DriverPolicyError("PROFILE_SCHEMA_VERSION", "profile schema version must be positive")
    firmware = _version(firmware_version, "firmware_version")
    toolchain = _version(toolchain_version, "toolchain_version")
    driver_id = document["driver_id"]
    version = document["version"]
    source_revision = document["source"]["revision"]
    root = policy.trust_roots.get(key_id)
    if root is None or root.key_id != key_id or not root.active:
        raise DriverPolicyError("UNTRUSTED_ROOT", "signing key is unknown or revoked")
    if driver_id not in root.authorized_driver_ids:
        raise DriverPolicyError("ROOT_NOT_AUTHORIZED", "signing key is not authorized for this driver")
    pin = policy.package_pins.get((driver_id, version))
    if pin is None:
        raise DriverPolicyError("DRIVER_NOT_ALLOWLISTED", "driver version is not allowlisted")
    if pin.driver_id != driver_id or pin.version != version:
        raise DriverPolicyError("DRIVER_NOT_ALLOWLISTED", "package pin identity is inconsistent")
    if not re.fullmatch(r"[a-f0-9]{64}", pin.package_sha256):
        raise DriverPolicyError("PACKAGE_PIN", "package pin must be a lowercase SHA-256 digest")
    if pin.trust_root_id != key_id:
        raise DriverPolicyError("TRUST_ROOT_MISMATCH", "package pin requires a different trust root")
    if pin.source_revision != source_revision:
        raise DriverPolicyError("SOURCE_REVISION_MISMATCH", "source revision differs from the immutable pin")

    _verify_ed25519(root.public_key_pem, canonical, signature, openssl_binary=openssl_binary)

    blobs = document["firmware_blobs"]
    expected_names: set[str] = set()
    for blob in blobs:
        if not isinstance(blob, dict) or set(blob) != {
            "name", "sha256", "license_spdx", "redistribution_allowed"
        }:
            raise DriverPolicyError("FIRMWARE_BLOB_FIELDS", "firmware blob manifest entry is invalid")
        name, expected_hash = blob["name"], blob["sha256"]
        if not isinstance(name, str) or not ARTIFACT_NAME.fullmatch(name):
            raise DriverPolicyError("ARTIFACT_NAME", "firmware blob name is invalid")
        if name in expected_names or not isinstance(expected_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_hash):
            raise DriverPolicyError("FIRMWARE_BLOB_HASH", "firmware blob hash is invalid or duplicated")
        expected_names.add(name)
    if set(artifacts) != expected_names:
        raise DriverPolicyError("PACKAGE_CONTENTS", "package contents differ from the signed manifest")
    for name, content in artifacts.items():
        if hashlib.sha256(content).hexdigest() != next(blob["sha256"] for blob in blobs if blob["name"] == name):
            raise DriverPolicyError("ARTIFACT_HASH_MISMATCH", f"firmware blob hash mismatch: {name}")

    actual_package_hash = package_digest(artifacts)
    if actual_package_hash != pin.package_sha256:
        raise DriverPolicyError("PACKAGE_HASH_MISMATCH", "package digest differs from the immutable pin")
    schema = document["profile_schema"]
    if not schema["minimum"] <= profile_schema_version <= schema["maximum"]:
        raise DriverPolicyError("PROFILE_SCHEMA_INCOMPATIBLE", "profile schema is outside manifest support")
    if not pin.profile_schema_minimum <= profile_schema_version <= pin.profile_schema_maximum:
        raise DriverPolicyError("PROFILE_SCHEMA_INCOMPATIBLE", "profile schema is outside the package pin")

    firmware_range = document["firmware_compatibility"]
    toolchain_range = document["toolchain_compatibility"]
    if not (_version(firmware_range["minimum"], "firmware minimum") <= firmware <= _version(firmware_range["maximum"], "firmware maximum")):
        raise DriverPolicyError("FIRMWARE_INCOMPATIBLE", "firmware version is outside manifest support")
    if not (_version(pin.firmware_minimum, "pin firmware minimum") <= firmware <= _version(pin.firmware_maximum, "pin firmware maximum")):
        raise DriverPolicyError("FIRMWARE_INCOMPATIBLE", "firmware version is outside the package pin")
    if not (_version(toolchain_range["minimum"], "toolchain minimum") <= toolchain <= _version(toolchain_range["maximum"], "toolchain maximum")):
        raise DriverPolicyError("TOOLCHAIN_INCOMPATIBLE", "toolchain version is outside manifest support")
    if not (_version(pin.toolchain_minimum, "pin toolchain minimum") <= toolchain <= _version(pin.toolchain_maximum, "pin toolchain maximum")):
        raise DriverPolicyError("TOOLCHAIN_INCOMPATIBLE", "toolchain version is outside the package pin")

    dependencies: list[tuple[str, str]] = []
    for dependency in document["dependencies"]:
        if not isinstance(dependency, dict) or set(dependency) != {"driver_id", "version"}:
            raise DriverPolicyError("DEPENDENCY_FIELDS", "dependency entry must contain driver_id and version")
        dependency_id = dependency["driver_id"]
        dependency_version = dependency["version"]
        if not isinstance(dependency_id, str) or not IDENTIFIER.fullmatch(dependency_id):
            raise DriverPolicyError("DEPENDENCY_ID", "dependency identifier is invalid")
        _version(dependency_version, "dependency version")
        if (dependency_id, dependency_version) not in policy.package_pins:
            raise DriverPolicyError("DEPENDENCY_NOT_ALLOWLISTED", "dependency version is not allowlisted")
        dependencies.append((dependency_id, dependency_version))
    exact_dependencies = tuple(sorted(dependencies))
    if exact_dependencies != tuple(sorted(pin.dependencies)):
        raise DriverPolicyError("DEPENDENCY_MISMATCH", "dependency set differs from the immutable package pin")

    floor = policy.minimum_versions.get(driver_id)
    if floor is not None and _version(version, "version") < _version(floor, "minimum version"):
        raise DriverPolicyError("DOWNGRADE_REJECTED", "driver version is below the configured anti-rollback floor")
    installed = (installed_versions or {}).get(driver_id)
    if installed is not None and _version(version, "version") < _version(installed, "installed version"):
        raise DriverPolicyError("DOWNGRADE_REJECTED", "driver version would roll back the installed version")

    return VerifiedDriverPackage(
        driver_id=driver_id,
        version=version,
        source_revision=source_revision,
        package_sha256=actual_package_hash,
        manifest_sha256=hashlib.sha256(canonical).hexdigest(),
        trust_root_id=key_id,
        profile_schema_version=profile_schema_version,
        dependencies=exact_dependencies,
    )


def authorize_trust_root_change(
    policy: DriverTrustPolicy,
    principal: DriverAdminPrincipal,
    *,
    replacement: DriverTrustRoot,
    expected_revision: int,
    approval_id: str,
    audit: Callable[[Mapping[str, Any]], None],
) -> DriverTrustPolicy:
    """Return a new trust policy only after an explicit, audited admin approval.

    The caller must persist the returned policy atomically. The audit callback
    runs before the new policy is returned; an audit failure aborts the change.
    """
    if principal.role != "admin" or "manage_driver_trust" not in principal.purposes:
        raise DriverPolicyError("ADMIN_REQUIRED", "trust-root changes require the admin trust-management scope")
    if not principal.actor_id or not approval_id or len(approval_id) > 128:
        raise DriverPolicyError("APPROVAL_REQUIRED", "actor identity and explicit approval ID are required")
    if expected_revision != policy.revision:
        raise DriverPolicyError("TRUST_POLICY_CONFLICT", "trust policy revision changed")
    if not replacement.key_id or not replacement.public_key_pem or len(replacement.public_key_pem) > MAX_KEY_BYTES:
        raise DriverPolicyError("TRUST_KEY", "trust root identity or key size is invalid")
    previous = policy.trust_roots.get(replacement.key_id)
    roots = dict(policy.trust_roots)
    roots[replacement.key_id] = replacement
    event = {
        "event": "driver_trust_root_changed",
        "actor_id": principal.actor_id,
        "approval_id": approval_id,
        "key_id": replacement.key_id,
        "previous_fingerprint": hashlib.sha256(previous.public_key_pem).hexdigest() if previous else None,
        "new_fingerprint": hashlib.sha256(replacement.public_key_pem).hexdigest(),
        "active": replacement.active,
        "previous_revision": policy.revision,
        "new_revision": policy.revision + 1,
    }
    audit(event)
    return DriverTrustPolicy(
        trust_roots=roots,
        package_pins=policy.package_pins,
        minimum_versions=policy.minimum_versions,
        revision=policy.revision + 1,
    )
