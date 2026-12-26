"""Release inventory and digest-bound signature-manifest validation."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from .policy import SigningPolicy, SigningPolicyError, validate_protected_key_ref, validate_signing_identity


SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ARTIFACT_KINDS = {"oci-image", "firmware", "release-manifest", "sbom", "provenance"}


class ReleaseManifestError(ValueError):
    """A release inventory is incomplete, ambiguous, or not digest-bound."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def digest_file(path: Path) -> str:
    return "sha256:" + sha256_file(path)


def _safe_relative_path(value: object, description: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ReleaseManifestError(f"{description} path is required")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ReleaseManifestError(f"{description} path must be confined and relative")
    return path


def _resolve_file(root: Path | None, relative: Path, description: str) -> Path | None:
    if root is None:
        return None
    resolved = (root / relative).resolve()
    if root not in resolved.parents or not resolved.is_file():
        raise ReleaseManifestError(f"{description} is missing or escapes manifest root")
    return resolved


def _check_file_digest(root: Path | None, relative: Path, expected: str, description: str) -> Path | None:
    resolved = _resolve_file(root, relative, description)
    if resolved is not None and digest_file(resolved) != expected:
        raise ReleaseManifestError(f"{description} digest does not match")
    return resolved


def _manifest_records(manifest: Mapping[str, Any], declared_artifacts: Iterable[str]) -> list[Mapping[str, Any]]:
    if manifest.get("schema_version") != 1 or manifest.get("document_type") != "release-signing-manifest":
        raise ReleaseManifestError("unsupported release-signing manifest schema")
    repository = manifest.get("repository")
    if not isinstance(repository, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ReleaseManifestError("repository must be owner/name")
    if not SHA40.fullmatch(str(manifest.get("source_sha", ""))):
        raise ReleaseManifestError("source_sha must be a full lowercase Git commit SHA")
    declared = list(declared_artifacts)
    if not declared or any(not isinstance(name, str) or not name.strip() for name in declared):
        raise ReleaseManifestError("declared artifact names must be non-empty strings")
    if len(set(declared)) != len(declared):
        raise ReleaseManifestError("declared artifact names must be unique")
    records = manifest.get("artifacts")
    if not isinstance(records, list) or any(not isinstance(item, Mapping) for item in records):
        raise ReleaseManifestError("artifacts must be a list of objects")
    names = [item.get("name") for item in records]
    if any(not isinstance(name, str) or not name.strip() for name in names) or len(set(names)) != len(names):
        raise ReleaseManifestError("artifact records must have unique non-empty names")
    if set(names) != set(declared):
        missing = sorted(set(declared) - set(names))
        extra = sorted(set(names) - set(declared))
        raise ReleaseManifestError(f"artifact inventory mismatch; missing={missing}, extra={extra}")
    return records


def _artifact_digest(artifact: Mapping[str, Any], name: str) -> str:
    digest = str(artifact.get("digest", ""))
    if not digest.startswith("sha256:") or not SHA256.fullmatch(digest.removeprefix("sha256:")):
        raise ReleaseManifestError(f"{name}: artifact digest must be sha256:<64 lowercase hex>")
    return digest


def _validate_artifact_subject(
    kind: str,
    subject: object,
    digest: str,
    root: Path | None,
    name: str,
) -> str:
    if not isinstance(subject, str) or not subject.strip():
        raise ReleaseManifestError(f"{name}: exact artifact subject is required")
    if kind == "oci-image":
        if "@sha256:" not in subject or not subject.endswith(digest):
            raise ReleaseManifestError(f"{name}: OCI subject must be pinned to the declared digest")
        return subject
    relative = _safe_relative_path(subject, f"{name} artifact")
    _check_file_digest(root, relative, digest, f"{name} artifact file")
    return subject


def _validate_signature_state(
    signature: Mapping[str, Any],
    name: str,
    digest: str,
    allow_test_only: bool,
) -> bool:
    status = signature.get("status")
    if status == "unsigned":
        reason = signature.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ReleaseManifestError(f"{name}: unsigned artifact requires an explicit reason")
        return False
    if status == "test-only":
        reason = signature.get("reason")
        if not allow_test_only or not isinstance(reason, str) or not reason.strip():
            raise ReleaseManifestError(f"{name}: test-only signing is not valid for production release manifests")
        if signature.get("subject_digest") != digest:
            raise ReleaseManifestError(f"{name}: test-only record does not bind the artifact digest")
        return False
    if status != "signed":
        raise ReleaseManifestError(f"{name}: signature status must be signed, unsigned, or test-only")
    if signature.get("subject_digest") != digest:
        raise ReleaseManifestError(f"{name}: signature subject digest does not bind the artifact digest")
    return True


def _validate_oci_payload(
    signature: Mapping[str, Any],
    subject: str,
    root: Path | None,
    name: str,
) -> None:
    relative = _safe_relative_path(signature.get("payload"), f"{name} OCI digest payload")
    payload_hash = str(signature.get("payload_sha256", ""))
    if not SHA256.fullmatch(payload_hash):
        raise ReleaseManifestError(f"{name}: OCI digest payload SHA-256 is required")
    payload = _check_file_digest(root, relative, "sha256:" + payload_hash, f"{name} OCI digest payload")
    if payload is not None and payload.read_text(encoding="utf-8") != subject + "\n":
        raise ReleaseManifestError(f"{name}: OCI digest payload does not contain the exact immutable image reference")


def _validate_bundle(signature: Mapping[str, Any], root: Path | None, name: str) -> None:
    relative = _safe_relative_path(signature.get("bundle"), f"{name} signature bundle")
    bundle_hash = str(signature.get("bundle_sha256", ""))
    if not SHA256.fullmatch(bundle_hash):
        raise ReleaseManifestError(f"{name}: signature bundle SHA-256 is required")
    _check_file_digest(root, relative, "sha256:" + bundle_hash, f"{name} signature bundle")


def _validate_keyless_signature(
    signature: Mapping[str, Any],
    policy: SigningPolicy | None,
    name: str,
) -> None:
    identity = str(signature.get("identity", ""))
    issuer = str(signature.get("oidc_issuer", ""))
    if not identity or not issuer:
        raise ReleaseManifestError(f"{name}: keyless signature requires exact identity and OIDC issuer")
    if policy is not None:
        try:
            validate_signing_identity(policy, identity, issuer)
        except SigningPolicyError as exc:
            raise ReleaseManifestError(f"{name}: {exc}") from exc


def _validate_kms_signature(
    signature: Mapping[str, Any],
    policy: SigningPolicy | None,
    root: Path | None,
    name: str,
) -> None:
    if policy is None:
        raise ReleaseManifestError(f"{name}: KMS signature validation requires the pinned signing policy")
    try:
        validate_protected_key_ref(str(signature.get("key_ref", "")), policy)
    except SigningPolicyError as exc:
        raise ReleaseManifestError(f"{name}: {exc}") from exc
    relative = _safe_relative_path(signature.get("verification_key"), f"{name} public verification key")
    key_file = _resolve_file(root, relative, f"{name} public verification key")
    if key_file is not None and b"PRIVATE KEY" in key_file.read_bytes()[:512]:
        raise ReleaseManifestError(f"{name}: verification key path contains private-key material")


def _validate_signed_signature(
    signature: Mapping[str, Any],
    kind: str,
    subject: str,
    root: Path | None,
    policy: SigningPolicy | None,
    name: str,
) -> None:
    if kind == "oci-image":
        _validate_oci_payload(signature, subject, root, name)
    _validate_bundle(signature, root, name)
    method = signature.get("method")
    if method == "cosign-keyless":
        _validate_keyless_signature(signature, policy, name)
    elif method == "cosign-kms":
        _validate_kms_signature(signature, policy, root, name)
    else:
        raise ReleaseManifestError(f"{name}: unsupported signature method")


def _validate_artifact_record(
    artifact: Mapping[str, Any],
    root: Path | None,
    allow_test_only: bool,
    policy: SigningPolicy | None,
) -> None:
    name = str(artifact.get("name", ""))
    kind = artifact.get("kind")
    if kind not in ARTIFACT_KINDS:
        raise ReleaseManifestError(f"{name}: unsupported artifact kind")
    digest = _artifact_digest(artifact, name)
    subject = _validate_artifact_subject(kind, artifact.get("subject"), digest, root, name)
    signature = artifact.get("signature")
    if not isinstance(signature, Mapping):
        raise ReleaseManifestError(f"{name}: signature state must be explicit")
    if _validate_signature_state(signature, name, digest, allow_test_only):
        _validate_signed_signature(signature, kind, subject, root, policy, name)


def build_release_manifest(
    *,
    repository: str,
    source_sha: str,
    declared_artifacts: Iterable[str],
    artifacts: Iterable[Mapping[str, Any]],
    provenance: Mapping[str, Any] | None = None,
    policy: SigningPolicy | None = None,
) -> dict[str, Any]:
    manifest = {
        "schema_version": 1,
        "document_type": "release-signing-manifest",
        "repository": repository,
        "source_sha": source_sha,
        "declared_artifacts": list(declared_artifacts),
        "artifacts": [dict(item) for item in artifacts],
    }
    if provenance is not None:
        manifest["provenance"] = dict(provenance)
    validate_release_manifest(
        manifest,
        manifest["declared_artifacts"],
        allow_test_only=True,
        policy=policy,
    )
    return manifest


def validate_release_manifest(
    manifest: Mapping[str, Any],
    declared_artifacts: Iterable[str],
    *,
    manifest_root: Path | None = None,
    allow_test_only: bool = False,
    policy: SigningPolicy | None = None,
) -> None:
    records = _manifest_records(manifest, declared_artifacts)
    root = manifest_root.resolve() if manifest_root is not None else None
    for artifact in records:
        _validate_artifact_record(artifact, root, allow_test_only, policy)


def _verify_one_signature(
    artifact: Mapping[str, Any],
    root: Path,
    cosign_client: Any,
    require_all_signed: bool,
) -> None:
    signature = artifact["signature"]
    if signature["status"] == "unsigned":
        if require_all_signed:
            raise ReleaseManifestError(f"{artifact['name']}: unsigned artifact is not permitted by this verification run")
        return
    bundle = (root / signature["bundle"]).resolve()
    subject = artifact["subject"]
    if artifact["kind"] == "oci-image":
        payload = root / signature["payload"]
        if signature["method"] == "cosign-keyless":
            cosign_client.verify_oci_image(
                subject,
                payload_path=payload,
                bundle_path=bundle,
                identity=str(signature["identity"]),
                issuer=str(signature["oidc_issuer"]),
            )
        else:
            cosign_client.verify_oci_image_with_key(
                subject,
                payload_path=payload,
                bundle_path=bundle,
                public_key_path=root / signature["verification_key"],
            )
    elif signature["method"] == "cosign-keyless":
        cosign_client.verify_blob(
            root / subject,
            bundle_path=bundle,
            identity=str(signature["identity"]),
            issuer=str(signature["oidc_issuer"]),
        )
    else:
        cosign_client.verify_blob_with_key(
            root / subject,
            bundle_path=bundle,
            public_key_path=root / signature["verification_key"],
        )


def verify_manifest_signatures(
    manifest: Mapping[str, Any],
    *,
    manifest_root: Path,
    cosign_client: Any,
    policy: SigningPolicy,
    require_all_signed: bool = True,
) -> None:
    root = manifest_root.resolve()
    validate_release_manifest(
        manifest,
        manifest.get("declared_artifacts", []),
        manifest_root=root,
        allow_test_only=False,
        policy=policy,
    )
    for artifact in manifest["artifacts"]:
        _verify_one_signature(artifact, root, cosign_client, require_all_signed)
