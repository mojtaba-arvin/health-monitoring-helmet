"""Release inventory and digest-bound signature-manifest validation."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from .policy import SigningPolicyError, validate_protected_key_ref, validate_signing_identity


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


def build_release_manifest(
    *,
    repository: str,
    source_sha: str,
    declared_artifacts: Iterable[str],
    artifacts: Iterable[Mapping[str, Any]],
    provenance: Mapping[str, Any] | None = None,
    policy: Any | None = None,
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
    policy: Any | None = None,
) -> None:
    if manifest.get("schema_version") != 1 or manifest.get("document_type") != "release-signing-manifest":
        raise ReleaseManifestError("unsupported release-signing manifest schema")
    repository = manifest.get("repository")
    if not isinstance(repository, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ReleaseManifestError("repository must be owner/name")
    source_sha = str(manifest.get("source_sha", ""))
    if not SHA40.fullmatch(source_sha):
        raise ReleaseManifestError("source_sha must be a full lowercase Git commit SHA")

    declared = list(declared_artifacts)
    if not declared or any(not isinstance(name, str) or not name.strip() for name in declared):
        raise ReleaseManifestError("declared artifact names must be non-empty strings")
    if len(set(declared)) != len(declared):
        raise ReleaseManifestError("declared artifact names must be unique")

    records = manifest.get("artifacts")
    if not isinstance(records, list):
        raise ReleaseManifestError("artifacts must be a list")
    names = [item.get("name") for item in records if isinstance(item, Mapping)]
    if len(names) != len(records) or len(set(names)) != len(names):
        raise ReleaseManifestError("artifact records must be objects with unique names")
    if set(names) != set(declared):
        missing = sorted(set(declared) - set(names))
        extra = sorted(set(names) - set(declared))
        raise ReleaseManifestError(f"artifact inventory mismatch; missing={missing}, extra={extra}")

    for artifact in records:
        name = str(artifact.get("name", ""))
        kind = artifact.get("kind")
        if kind not in ARTIFACT_KINDS:
            raise ReleaseManifestError(f"{name}: unsupported artifact kind")
        digest = str(artifact.get("digest", ""))
        if not digest.startswith("sha256:") or not SHA256.fullmatch(digest.removeprefix("sha256:")):
            raise ReleaseManifestError(f"{name}: artifact digest must be sha256:<64 lowercase hex>")
        subject = artifact.get("subject")
        if not isinstance(subject, str) or not subject.strip():
            raise ReleaseManifestError(f"{name}: exact artifact subject is required")
        if kind == "oci-image":
            if "@sha256:" not in subject or not subject.endswith(digest):
                raise ReleaseManifestError(f"{name}: OCI subject must be pinned to the declared digest")
        else:
            _safe_relative_path(subject, f"{name} artifact")
            if manifest_root is not None:
                root = manifest_root.resolve()
                path = (root / subject).resolve()
                if root not in path.parents or not path.is_file():
                    raise ReleaseManifestError(f"{name}: artifact file is missing or escapes manifest root")
                if digest_file(path) != digest:
                    raise ReleaseManifestError(f"{name}: artifact file digest does not match the manifest")

        signature = artifact.get("signature")
        if not isinstance(signature, Mapping):
            raise ReleaseManifestError(f"{name}: signature state must be explicit")
        status = signature.get("status")
        if status == "unsigned":
            if not isinstance(signature.get("reason"), str) or not signature["reason"].strip():
                raise ReleaseManifestError(f"{name}: unsigned artifact requires an explicit reason")
            continue
        if status == "test-only":
            if not allow_test_only or not isinstance(signature.get("reason"), str) or not signature["reason"].strip():
                raise ReleaseManifestError(f"{name}: test-only signing is not valid for production release manifests")
            if signature.get("subject_digest") != digest:
                raise ReleaseManifestError(f"{name}: test-only record does not bind the artifact digest")
            continue
        if status != "signed":
            raise ReleaseManifestError(f"{name}: signature status must be signed, unsigned, or test-only")
        if signature.get("subject_digest") != digest:
            raise ReleaseManifestError(f"{name}: signature subject digest does not bind the artifact digest")
        if kind == "oci-image":
            payload_path = _safe_relative_path(signature.get("payload"), f"{name} OCI digest payload")
            payload_hash = str(signature.get("payload_sha256", ""))
            if not SHA256.fullmatch(payload_hash):
                raise ReleaseManifestError(f"{name}: OCI digest payload SHA-256 is required")
            if manifest_root is not None:
                root = manifest_root.resolve()
                resolved_payload = (root / payload_path).resolve()
                if root not in resolved_payload.parents or not resolved_payload.is_file():
                    raise ReleaseManifestError(f"{name}: OCI digest payload is missing or escapes manifest root")
                if sha256_file(resolved_payload) != payload_hash:
                    raise ReleaseManifestError(f"{name}: OCI digest payload SHA-256 does not match")
                if resolved_payload.read_text(encoding="utf-8") != subject + "\n":
                    raise ReleaseManifestError(f"{name}: OCI digest payload does not contain the exact immutable image reference")
        bundle_path = _safe_relative_path(signature.get("bundle"), f"{name} signature bundle")
        bundle_hash = str(signature.get("bundle_sha256", ""))
        if not SHA256.fullmatch(bundle_hash):
            raise ReleaseManifestError(f"{name}: signature bundle SHA-256 is required")
        if manifest_root is not None:
            root = manifest_root.resolve()
            resolved_bundle = (root / bundle_path).resolve()
            if root not in resolved_bundle.parents or not resolved_bundle.is_file():
                raise ReleaseManifestError(f"{name}: signature bundle is missing or escapes manifest root")
            if sha256_file(resolved_bundle) != bundle_hash:
                raise ReleaseManifestError(f"{name}: signature bundle digest does not match")
        method = signature.get("method")
        if method == "cosign-keyless":
            if not signature.get("identity") or not signature.get("oidc_issuer"):
                raise ReleaseManifestError(f"{name}: keyless signature requires exact identity and OIDC issuer")
            if policy is not None:
                try:
                    validate_signing_identity(policy, str(signature["identity"]), str(signature["oidc_issuer"]))
                except SigningPolicyError as exc:
                    raise ReleaseManifestError(f"{name}: {exc}") from exc
        elif method == "cosign-kms":
            if policy is None:
                raise ReleaseManifestError(f"{name}: KMS signature validation requires the pinned signing policy")
            try:
                validate_protected_key_ref(str(signature.get("key_ref", "")), policy)
            except SigningPolicyError as exc:
                raise ReleaseManifestError(f"{name}: {exc}") from exc
            key_path = _safe_relative_path(signature.get("verification_key"), f"{name} public verification key")
            if manifest_root is not None:
                root = manifest_root.resolve()
                resolved_key = (root / key_path).resolve()
                if root not in resolved_key.parents or not resolved_key.is_file():
                    raise ReleaseManifestError(f"{name}: public verification key is missing or escapes manifest root")
                if b"PRIVATE KEY" in resolved_key.read_bytes()[:512]:
                    raise ReleaseManifestError(f"{name}: verification key path contains private-key material")
        else:
            raise ReleaseManifestError(f"{name}: unsupported signature method")


def verify_manifest_signatures(
    manifest: Mapping[str, Any],
    *,
    manifest_root: Path,
    cosign_client: Any,
    policy: Any,
    require_all_signed: bool = True,
) -> None:
    validate_release_manifest(
        manifest,
        manifest.get("declared_artifacts", []),
        manifest_root=manifest_root,
        allow_test_only=False,
        policy=policy,
    )
    for artifact in manifest["artifacts"]:
        signature = artifact["signature"]
        if signature["status"] == "unsigned":
            if require_all_signed:
                raise ReleaseManifestError(f"{artifact['name']}: unsigned artifact is not permitted by this verification run")
            continue
        bundle = (manifest_root / signature["bundle"]).resolve()
        subject = artifact["subject"]
        if artifact["kind"] == "oci-image":
            if signature["method"] == "cosign-keyless":
                cosign_client.verify_oci_image(
                    subject,
                    payload_path=manifest_root / signature["payload"],
                    bundle_path=bundle,
                    identity=str(signature["identity"]),
                    issuer=str(signature["oidc_issuer"]),
                )
            else:
                cosign_client.verify_oci_image_with_key(
                    subject,
                    payload_path=manifest_root / signature["payload"],
                    bundle_path=bundle,
                    public_key_path=manifest_root / signature["verification_key"],
                )
        elif signature["method"] == "cosign-keyless":
            cosign_client.verify_blob(
                manifest_root / subject,
                bundle_path=bundle,
                identity=str(signature["identity"]),
                issuer=str(signature["oidc_issuer"]),
            )
        else:
            cosign_client.verify_blob_with_key(
                manifest_root / subject,
                bundle_path=bundle,
                public_key_path=manifest_root / signature["verification_key"],
            )
