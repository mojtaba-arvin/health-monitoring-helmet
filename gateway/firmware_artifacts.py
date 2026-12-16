"""Fail-closed validation for signed firmware artifact manifests."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any


_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED = (
    "schema_version",
    "board_id",
    "profile_id",
    "mcu_id",
    "bootloader_version",
    "driver_set_sha256",
    "firmware_version",
    "artifact_sha256",
    "signature",
)
_TARGET_FIELDS = (
    "board_id",
    "profile_id",
    "mcu_id",
    "bootloader_version",
    "driver_set_sha256",
)


class FirmwareArtifactError(ValueError):
    """Raised when a firmware manifest or artifact fails closed validation."""


@dataclass(frozen=True)
class VerifiedFirmwareArtifact:
    manifest: Mapping[str, Any]
    artifact_sha256: str


def canonical_signed_payload(manifest: Mapping[str, Any]) -> bytes:
    """Return canonical JSON for every signed field except the signature."""
    unsigned = {key: value for key, value in manifest.items() if key != "signature"}
    return json.dumps(
        unsigned,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")


def verify_firmware_artifact(
    manifest: Mapping[str, Any],
    artifact: bytes,
    target: Mapping[str, str],
    current_version: int,
    signature_verifier: Callable[[bytes, bytes], bool] | None,
) -> VerifiedFirmwareArtifact:
    """Validate target, anti-rollback, digest and signature before staging.

    The verifier is deliberately injected by the platform integration. There
    is no default key, permissive verifier, or boolean supplied by the manifest.
    """
    if not isinstance(manifest, Mapping) or not isinstance(artifact, bytes):
        raise FirmwareArtifactError("manifest and artifact bytes are required")
    if any(key not in manifest for key in _REQUIRED):
        raise FirmwareArtifactError("firmware manifest is incomplete")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise FirmwareArtifactError("unsupported firmware manifest schema")
    if type(manifest["firmware_version"]) is not int or manifest["firmware_version"] <= 0:
        raise FirmwareArtifactError("firmware version must be a positive integer")
    if type(current_version) is not int or current_version < 0:
        raise FirmwareArtifactError("current firmware version is invalid")
    if manifest["firmware_version"] <= current_version:
        raise FirmwareArtifactError("firmware downgrade or replay rejected")
    if not artifact:
        raise FirmwareArtifactError("firmware artifact is empty")
    for key in _REQUIRED:
        if key in ("schema_version", "firmware_version"):
            continue
        value = manifest[key]
        if not isinstance(value, str) or not value:
            raise FirmwareArtifactError(f"manifest field {key} is invalid")
    for key in _TARGET_FIELDS:
        if not isinstance(target, Mapping) or manifest[key] != target.get(key):
            raise FirmwareArtifactError(f"firmware target mismatch: {key}")
    if not _SHA256.fullmatch(manifest["driver_set_sha256"]):
        raise FirmwareArtifactError("driver-set digest is invalid")
    if not _SHA256.fullmatch(manifest["artifact_sha256"]):
        raise FirmwareArtifactError("artifact digest is invalid")
    actual_digest = hashlib.sha256(artifact).hexdigest()
    if actual_digest != manifest["artifact_sha256"]:
        raise FirmwareArtifactError("firmware artifact digest mismatch")
    if signature_verifier is None:
        raise FirmwareArtifactError("no trusted firmware signature verifier is configured")
    try:
        signature = base64.b64decode(manifest["signature"], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise FirmwareArtifactError("firmware signature encoding is invalid") from exc
    if not signature or not signature_verifier(canonical_signed_payload(manifest), signature):
        raise FirmwareArtifactError("firmware signature verification failed")
    return VerifiedFirmwareArtifact(dict(manifest), actual_digest)
