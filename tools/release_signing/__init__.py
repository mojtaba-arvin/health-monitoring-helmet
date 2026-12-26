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
