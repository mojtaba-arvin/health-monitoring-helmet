"""Release artifact signing and provenance helpers."""
from .cosign import CosignClient, CosignCommandError, TestOnlySigner
from .manifest import (
    ReleaseManifestError,
    build_release_manifest,
    digest_file,
    sha256_file,
    validate_release_manifest,
    verify_manifest_signatures,
)
from .policy import (
    SigningConfig,
    SigningMode,
    SigningPolicy,
    SigningPolicyError,
    load_policy,
    resolve_signing_config,
    validate_protected_key_ref,
    validate_signing_identity,
    verify_mainline_commit_record,
    verify_trusted_root,
)
from .provenance import ProvenanceError, create_provenance, verify_provenance

__all__ = [
    "CosignClient",
    "CosignCommandError",
    "ProvenanceError",
    "ReleaseManifestError",
    "SigningConfig",
    "SigningMode",
    "SigningPolicy",
    "SigningPolicyError",
    "TestOnlySigner",
    "build_release_manifest",
    "create_provenance",
    "digest_file",
    "load_policy",
    "resolve_signing_config",
    "sha256_file",
    "validate_protected_key_ref",
    "validate_release_manifest",
    "validate_signing_identity",
    "verify_mainline_commit_record",
    "verify_manifest_signatures",
    "verify_provenance",
    "verify_trusted_root",
]
