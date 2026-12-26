"""Release-signing policy and fail-closed identity resolution."""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit


SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
PLAINTEXT_KEY_ENV = ("COSIGN_PRIVATE_KEY", "MINISIGN_PRIVATE_KEY", "SIGNING_PRIVATE_KEY")


class SigningPolicyError(ValueError):
    """The release-signing policy or selected identity is invalid."""


class SigningMode(str, Enum):
    KEYLESS = "keyless"
    PROTECTED_KEY = "protected-key"
    TEST = "test"


@dataclass(frozen=True)
class SigningPolicy:
    cosign_version: str
    trusted_root_path: Path
    trusted_root_sha256: str
    trusted_root_source_commit: str
    oidc_issuer: str
    allowed_identities: tuple[str, ...]
    protected_key_schemes: tuple[str, ...]
    mainline_ref: str
    mainline_verification_reason: str


@dataclass(frozen=True)
class SigningConfig:
    mode: SigningMode
    key_ref: str | None = None
    identity: str | None = None
    issuer: str | None = None


def load_policy(path: Path | None = None, *, repo_root: Path | None = None) -> SigningPolicy:
    policy_path = (path or Path(__file__).with_name("policy.json")).resolve()
    root = (repo_root or Path(__file__).resolve().parents[2]).resolve()
    try:
        raw = json.loads(policy_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SigningPolicyError(f"cannot load release-signing policy: {exc}") from exc
    if raw.get("schema_version") != 1:
        raise SigningPolicyError("unsupported release-signing policy schema")
    trusted = raw.get("trusted_root") or {}
    relative = Path(str(trusted.get("path", "")))
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise SigningPolicyError("trusted-root path must be a confined repository-relative path")
    trusted_path = (root / relative).resolve()
    if root not in trusted_path.parents:
        raise SigningPolicyError("trusted-root path escapes the repository")
    digest = str(trusted.get("sha256", ""))
    source_commit = str(trusted.get("source_commit", ""))
    if not SHA256.fullmatch(digest) or not SHA40.fullmatch(source_commit):
        raise SigningPolicyError("trusted-root digest or source commit is invalid")
    cosign_version = str(raw.get("cosign_version", ""))
    if not re.fullmatch(r"\d+\.\d+\.\d+", cosign_version):
        raise SigningPolicyError("cosign_version must be an exact semantic version")
    oidc_issuer = str(raw.get("oidc_issuer", ""))
    if oidc_issuer != "https://token.actions.githubusercontent.com":
        raise SigningPolicyError("OIDC issuer must be the pinned GitHub Actions issuer")
    identities = raw.get("allowed_identities")
    if not isinstance(identities, list) or not identities or any(not isinstance(x, str) or not x.startswith("https://github.com/") for x in identities):
        raise SigningPolicyError("at least one exact GitHub workflow identity is required")
    keys = raw.get("protected_key_schemes")
    if not isinstance(keys, list) or not keys:
        raise SigningPolicyError("protected KMS key schemes must be explicit")
    mainline = raw.get("mainline_commit_verification") or {}
    if mainline.get("required") is not True or not mainline.get("ref") or not mainline.get("verification_reason"):
        raise SigningPolicyError("protected mainline signature verification policy must be explicit")
    return SigningPolicy(
        cosign_version=cosign_version,
        trusted_root_path=trusted_path,
        trusted_root_sha256=digest,
        trusted_root_source_commit=source_commit,
        oidc_issuer=oidc_issuer,
        allowed_identities=tuple(identities),
        protected_key_schemes=tuple(str(x) for x in keys),
        mainline_ref=str(mainline.get("ref", "")),
        mainline_verification_reason=str(mainline.get("verification_reason", "")),
    )


def verify_trusted_root(policy: SigningPolicy) -> Path:
    """Verify the vendored Sigstore trust root against its independently pinned SHA-256."""
    try:
        payload = policy.trusted_root_path.read_bytes()
    except OSError as exc:
        raise SigningPolicyError(f"pinned Sigstore trusted root is unavailable: {exc}") from exc
    actual = hashlib.sha256(payload).hexdigest()
    if actual != policy.trusted_root_sha256:
        raise SigningPolicyError("pinned Sigstore trusted-root SHA-256 mismatch")
    try:
        document = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise SigningPolicyError("pinned Sigstore trusted root is not valid JSON") from exc
    if not str(document.get("mediaType", "")).startswith("application/vnd.dev.sigstore.trustedroot+json"):
        raise SigningPolicyError("pinned trust root has an unexpected media type")
    if not document.get("tlogs") or not document.get("certificateAuthorities"):
        raise SigningPolicyError("pinned trust root is missing transparency-log or certificate-authority roots")
    return policy.trusted_root_path


def validate_signing_identity(policy: SigningPolicy, identity: str, issuer: str) -> None:
    if identity not in policy.allowed_identities:
        raise SigningPolicyError("certificate identity is not in the exact release-signing allowlist")
    if issuer != policy.oidc_issuer:
        raise SigningPolicyError("OIDC issuer does not match the pinned release-signing policy")


def validate_protected_key_ref(key_ref: str, policy: SigningPolicy) -> str:
    if not isinstance(key_ref, str) or not key_ref.strip():
        raise SigningPolicyError("protected key reference is required")
    parsed = urlsplit(key_ref)
    if parsed.scheme not in policy.protected_key_schemes:
        raise SigningPolicyError("protected key reference must use an approved KMS or PKCS#11 URI scheme")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise SigningPolicyError("protected key references cannot embed credentials, query parameters, or fragments")
    if re.search(r"(?i)(pin-value|password|secret|private[_-]?key)\s*=", key_ref):
        raise SigningPolicyError("protected key reference appears to contain plaintext secret material")
    if parsed.scheme == "pkcs11":
        if not parsed.path or not parsed.path.strip("/"):
            raise SigningPolicyError("PKCS#11 reference must identify a protected token object")
    elif not parsed.netloc and not parsed.path:
        raise SigningPolicyError("protected KMS reference must identify a key")
    return key_ref


def resolve_signing_config(
    env: Mapping[str, str] | None = None,
    *,
    policy: SigningPolicy | None = None,
) -> SigningConfig:
    """Resolve keyless/KMS/test mode without reading or returning private-key bytes."""
    environment = os.environ if env is None else env
    selected_policy = policy or load_policy()
    for name in PLAINTEXT_KEY_ENV:
        if environment.get(name):
            raise SigningPolicyError(f"{name} is forbidden; use GitHub OIDC or a protected KMS key reference")

    mode = str(environment.get("RELEASE_SIGNING_MODE", "")).strip().lower()
    if mode == SigningMode.TEST.value:
        if environment.get("RELEASE_SIGNING_TEST_MODE") != "1":
            raise SigningPolicyError("test signing requires RELEASE_SIGNING_TEST_MODE=1")
        return SigningConfig(SigningMode.TEST)

    key_ref = environment.get("COSIGN_KEY_REF", "").strip()
    if mode == SigningMode.PROTECTED_KEY.value or (not mode and key_ref):
        return SigningConfig(SigningMode.PROTECTED_KEY, key_ref=validate_protected_key_ref(key_ref, selected_policy))
    if mode not in ("", SigningMode.KEYLESS.value):
        raise SigningPolicyError("RELEASE_SIGNING_MODE must be keyless, protected-key, or test")

    github_oidc = (
        environment.get("GITHUB_ACTIONS") == "true"
        and bool(environment.get("ACTIONS_ID_TOKEN_REQUEST_URL"))
        and bool(environment.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN"))
    )
    local_oidc = bool(environment.get("SIGSTORE_ID_TOKEN"))
    if not (github_oidc or local_oidc):
        raise SigningPolicyError("keyless signing requires a short-lived GitHub OIDC or Sigstore identity token")
    identity = str(environment.get("COSIGN_CERTIFICATE_IDENTITY", "")).strip()
    workflow_ref = str(environment.get("GITHUB_WORKFLOW_REF", "")).strip()
    if not identity and workflow_ref:
        identity = "https://github.com/" + workflow_ref
    issuer = str(environment.get("COSIGN_CERTIFICATE_OIDC_ISSUER", selected_policy.oidc_issuer)).strip()
    if not identity:
        raise SigningPolicyError("an exact allowlisted workflow certificate identity is required")
    validate_signing_identity(selected_policy, identity, issuer)
    return SigningConfig(SigningMode.KEYLESS, identity=identity, issuer=issuer)


def verify_mainline_commit_record(
    record: Mapping[str, object],
    *,
    expected_sha: str,
    protected_ref: str,
    policy: SigningPolicy | None = None,
) -> dict[str, str]:
    """Require GitHub's cryptographic verification result for the protected mainline merge commit."""
    selected_policy = policy or load_policy()
    if protected_ref != selected_policy.mainline_ref:
        raise SigningPolicyError("commit verification is only valid for the protected mainline ref")
    if not SHA40.fullmatch(expected_sha) or record.get("sha") != expected_sha:
        raise SigningPolicyError("GitHub commit record does not match the exact expected source SHA")
    commit = record.get("commit")
    verification = commit.get("verification") if isinstance(commit, Mapping) else None
    if not isinstance(verification, Mapping):
        raise SigningPolicyError("GitHub commit verification record is missing")
    if verification.get("verified") is not True or verification.get("reason") != selected_policy.mainline_verification_reason:
        raise SigningPolicyError("protected mainline commit is not cryptographically verified by GitHub")
    if not verification.get("signature") or not verification.get("payload") or not verification.get("verified_at"):
        raise SigningPolicyError("GitHub commit verification evidence is incomplete")
    return {"ref": protected_ref, "sha": expected_sha, "verification": "verified"}
