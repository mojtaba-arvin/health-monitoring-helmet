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


def _read_policy_document(path: Path) -> Mapping[str, object]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SigningPolicyError("cannot read the release-signing policy document") from exc
    if not isinstance(document, Mapping) or document.get("schema_version") != 1:
        raise SigningPolicyError("unsupported release-signing policy schema")
    return document


def _trusted_root_settings(raw: Mapping[str, object], root: Path) -> tuple[Path, str, str]:
    trusted = raw.get("trusted_root")
    if not isinstance(trusted, Mapping):
        raise SigningPolicyError("trusted-root settings are missing")
    relative = Path(str(trusted.get("path", "")))
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise SigningPolicyError("trusted-root path must be a confined repository-relative path")
    resolved = (root / relative).resolve()
    if root not in resolved.parents:
        raise SigningPolicyError("trusted-root path escapes the repository")
    digest = str(trusted.get("sha256", ""))
    source_commit = str(trusted.get("source_commit", ""))
    if not SHA256.fullmatch(digest) or not SHA40.fullmatch(source_commit):
        raise SigningPolicyError("trusted-root digest or source commit is invalid")
    return resolved, digest, source_commit


def _identity_settings(raw: Mapping[str, object]) -> tuple[str, str, tuple[str, ...]]:
    version = str(raw.get("cosign_version", ""))
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SigningPolicyError("cosign_version must be an exact semantic version")
    issuer = str(raw.get("oidc_issuer", ""))
    if issuer != "https://token.actions.githubusercontent.com":
        raise SigningPolicyError("OIDC issuer must be the pinned GitHub Actions issuer")
    identities = raw.get("allowed_identities")
    valid = isinstance(identities, list) and bool(identities)
    if not valid or any(not isinstance(item, str) or not item.startswith("https://github.com/") for item in identities):
        raise SigningPolicyError("at least one exact GitHub workflow identity is required")
    if len(set(identities)) != len(identities):
        raise SigningPolicyError("allowed workflow identities must be unique")
    return version, issuer, tuple(identities)


def _protected_key_schemes(raw: Mapping[str, object]) -> tuple[str, ...]:
    schemes = raw.get("protected_key_schemes")
    if not isinstance(schemes, list) or not schemes:
        raise SigningPolicyError("protected KMS key schemes must be explicit")
    if any(not isinstance(item, str) or not item for item in schemes):
        raise SigningPolicyError("protected KMS key schemes must be non-empty strings")
    return tuple(schemes)


def _mainline_settings(raw: Mapping[str, object]) -> tuple[str, str]:
    settings = raw.get("mainline_commit_verification")
    if not isinstance(settings, Mapping):
        raise SigningPolicyError("protected mainline verification settings are missing")
    ref = str(settings.get("ref", ""))
    reason = str(settings.get("verification_reason", ""))
    if settings.get("required") is not True or not ref or not reason:
        raise SigningPolicyError("protected mainline signature verification policy must be explicit")
    return ref, reason


def load_policy(path: Path | None = None, *, repo_root: Path | None = None) -> SigningPolicy:
    policy_path = (path or Path(__file__).with_name("policy.json")).resolve()
    root = (repo_root or Path(__file__).resolve().parents[2]).resolve()
    raw = _read_policy_document(policy_path)
    trusted_path, digest, source_commit = _trusted_root_settings(raw, root)
    version, issuer, identities = _identity_settings(raw)
    schemes = _protected_key_schemes(raw)
    mainline_ref, reason = _mainline_settings(raw)
    return SigningPolicy(
        cosign_version=version,
        trusted_root_path=trusted_path,
        trusted_root_sha256=digest,
        trusted_root_source_commit=source_commit,
        oidc_issuer=issuer,
        allowed_identities=identities,
        protected_key_schemes=schemes,
        mainline_ref=mainline_ref,
        mainline_verification_reason=reason,
    )


def verify_trusted_root(policy: SigningPolicy) -> Path:
    """Verify the vendored Sigstore trust root against its independently pinned SHA-256."""
    try:
        payload = policy.trusted_root_path.read_bytes()
    except OSError as exc:
        raise SigningPolicyError("pinned Sigstore trusted root is unavailable") from exc
    if hashlib.sha256(payload).hexdigest() != policy.trusted_root_sha256:
        raise SigningPolicyError("pinned Sigstore trusted-root SHA-256 mismatch")
    try:
        document = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise SigningPolicyError("pinned Sigstore trusted root is not valid JSON") from exc
    media_type = str(document.get("mediaType", ""))
    if not media_type.startswith("application/vnd.dev.sigstore.trustedroot+json"):
        raise SigningPolicyError("pinned trust root has an unexpected media type")
    if not document.get("tlogs") or not document.get("certificateAuthorities"):
        raise SigningPolicyError("pinned trust root lacks transparency-log or certificate-authority roots")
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
    if parsed.scheme == "pkcs11" and not parsed.path.strip("/"):
        raise SigningPolicyError("PKCS#11 reference must identify a protected token object")
    if parsed.scheme != "pkcs11" and not (parsed.netloc or parsed.path):
        raise SigningPolicyError("protected KMS reference must identify a key")
    return key_ref


def _reject_plaintext_key_environment(environment: Mapping[str, str]) -> None:
    for name in PLAINTEXT_KEY_ENV:
        if environment.get(name):
            raise SigningPolicyError(f"{name} is forbidden; use GitHub OIDC or a protected KMS key reference")


def _resolve_test_mode(environment: Mapping[str, str]) -> SigningConfig:
    if environment.get("RELEASE_SIGNING_TEST_MODE") != "1":
        raise SigningPolicyError("test signing requires RELEASE_SIGNING_TEST_MODE=1")
    return SigningConfig(SigningMode.TEST)


def _resolve_keyless(environment: Mapping[str, str], policy: SigningPolicy) -> SigningConfig:
    github_oidc = (
        environment.get("GITHUB_ACTIONS") == "true"
        and bool(environment.get("ACTIONS_ID_TOKEN_REQUEST_URL"))
        and bool(environment.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN"))
    )
    if not (github_oidc or environment.get("SIGSTORE_ID_TOKEN")):
        raise SigningPolicyError("keyless signing requires a short-lived GitHub OIDC or Sigstore identity token")
    identity = str(environment.get("COSIGN_CERTIFICATE_IDENTITY", "")).strip()
    workflow_ref = str(environment.get("GITHUB_WORKFLOW_REF", "")).strip()
    if not identity and workflow_ref:
        identity = "https://github.com/" + workflow_ref
    issuer = str(environment.get("COSIGN_CERTIFICATE_OIDC_ISSUER", policy.oidc_issuer)).strip()
    if not identity:
        raise SigningPolicyError("an exact allowlisted workflow certificate identity is required")
    validate_signing_identity(policy, identity, issuer)
    return SigningConfig(SigningMode.KEYLESS, identity=identity, issuer=issuer)


def resolve_signing_config(
    env: Mapping[str, str] | None = None,
    *,
    policy: SigningPolicy | None = None,
) -> SigningConfig:
    """Resolve keyless/KMS/test mode without reading or returning private-key bytes."""
    environment = os.environ if env is None else env
    selected_policy = policy or load_policy()
    _reject_plaintext_key_environment(environment)
    mode = str(environment.get("RELEASE_SIGNING_MODE", "")).strip().lower()
    if mode == SigningMode.TEST.value:
        return _resolve_test_mode(environment)
    key_ref = str(environment.get("COSIGN_KEY_REF", "")).strip()
    if mode == SigningMode.PROTECTED_KEY.value or (not mode and key_ref):
        return SigningConfig(
            SigningMode.PROTECTED_KEY,
            key_ref=validate_protected_key_ref(key_ref, selected_policy),
        )
    if mode not in ("", SigningMode.KEYLESS.value):
        raise SigningPolicyError("RELEASE_SIGNING_MODE must be keyless, protected-key, or test")
    return _resolve_keyless(environment, selected_policy)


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
