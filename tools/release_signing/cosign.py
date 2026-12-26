"""Pinned Cosign v3 bundle operations for OCI images and release blobs."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Mapping

from .manifest import digest_file
from .policy import (
    PLAINTEXT_KEY_ENV,
    SigningConfig,
    SigningMode,
    SigningPolicy,
    SigningPolicyError,
    validate_protected_key_ref,
    validate_signing_identity,
    verify_trusted_root,
)


IMAGE_DIGEST = re.compile(r"^.+@sha256:[0-9a-f]{64}$")


class CosignCommandError(RuntimeError):
    """Cosign was unavailable, mismatched, or rejected an operation."""


class CosignClient:
    """Run a pinned Cosign binary without exposing key material or OIDC tokens."""

    def __init__(
        self,
        policy: SigningPolicy,
        *,
        binary: str = "cosign",
        runner: Callable[..., Any] = subprocess.run,
        env: Mapping[str, str] | None = None,
    ) -> None:
        if not binary or not isinstance(policy, SigningPolicy) or not callable(runner):
            raise ValueError("pinned policy, cosign binary, and process runner are required")
        self.policy = policy
        self.binary = binary
        self.runner = runner
        self.env = dict(os.environ if env is None else env)
        self._version_checked = False

    def _execute(self, arguments: list[str]) -> str:
        command = [self.binary, *arguments]
        try:
            result = self.runner(
                command,
                check=False,
                capture_output=True,
                text=True,
                env=self.env,
            )
        except OSError as exc:
            raise CosignCommandError("pinned Cosign executable could not be started") from exc
        if getattr(result, "returncode", 1) != 0:
            # Do not echo stderr: subprocess diagnostics can contain credential-bearing URLs.
            raise CosignCommandError(f"Cosign {arguments[0]} failed with exit code {getattr(result, 'returncode', 1)}")
        return str(getattr(result, "stdout", ""))

    def check_version(self) -> None:
        if self._version_checked:
            return
        output = self._execute(["version"])
        match = re.search(r"(?:GitVersion:\s*)?v?(\d+\.\d+\.\d+)", output)
        if not match or match.group(1) != self.policy.cosign_version:
            raise CosignCommandError(f"Cosign version must be exactly {self.policy.cosign_version}")
        self._version_checked = True

    @staticmethod
    def _bundle_path(path: Path) -> Path:
        bundle = Path(path)
        if bundle.exists() and bundle.is_dir():
            raise CosignCommandError("signature bundle path must identify a file")
        bundle.parent.mkdir(parents=True, exist_ok=True)
        return bundle

    @staticmethod
    def _require_file(path: Path, description: str) -> Path:
        resolved = Path(path)
        if not resolved.is_file():
            raise CosignCommandError(f"{description} file is missing")
        return resolved

    def _validate_config(self, config: SigningConfig) -> None:
        if not isinstance(config, SigningConfig):
            raise SigningPolicyError("a validated SigningConfig is required")
        if any(self.env.get(name) for name in PLAINTEXT_KEY_ENV):
            raise SigningPolicyError("plaintext private-key environment variables are forbidden")
        if config.mode is SigningMode.TEST:
            raise CosignCommandError("test-only mode cannot create production Cosign signatures")
        if config.mode is SigningMode.KEYLESS:
            if not config.identity or not config.issuer:
                raise SigningPolicyError("keyless signing requires an exact certificate identity and issuer")
            validate_signing_identity(self.policy, config.identity, config.issuer)
            if not (
                self.env.get("GITHUB_ACTIONS") == "true"
                and self.env.get("ACTIONS_ID_TOKEN_REQUEST_URL")
                and self.env.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
            ) and not self.env.get("SIGSTORE_ID_TOKEN"):
                raise SigningPolicyError("keyless signing requires an ambient short-lived OIDC token")
        elif config.mode is SigningMode.PROTECTED_KEY:
            validate_protected_key_ref(str(config.key_ref or ""), self.policy)
        else:
            raise SigningPolicyError("unsupported signing mode")

    def sign_blob(self, artifact_path: Path, *, bundle_path: Path, config: SigningConfig) -> Path:
        self._validate_config(config)
        artifact = self._require_file(artifact_path, "release artifact")
        bundle = self._bundle_path(bundle_path)
        self.check_version()
        arguments = ["sign-blob", "--yes", "--new-bundle-format", "--bundle", str(bundle)]
        if config.mode is SigningMode.PROTECTED_KEY:
            arguments.extend(["--key", str(config.key_ref)])
        arguments.append(str(artifact))
        self._execute(arguments)
        if not bundle.is_file():
            raise CosignCommandError("Cosign completed without producing the requested signature bundle")
        return bundle

    def sign_oci_image(
        self,
        image_ref: str,
        *,
        bundle_path: Path,
        config: SigningConfig,
        upload: bool = True,
    ) -> Path:
        if not IMAGE_DIGEST.fullmatch(image_ref):
            raise CosignCommandError("OCI image reference must be pinned to an immutable sha256 digest")
        self._validate_config(config)
        bundle = self._bundle_path(bundle_path)
        self.check_version()
        arguments = ["sign", "--yes", "--new-bundle-format", "--bundle", str(bundle)]
        if config.mode is SigningMode.PROTECTED_KEY:
            arguments.extend(["--key", str(config.key_ref)])
        arguments.append("--upload=true" if upload else "--upload=false")
        arguments.append(image_ref)
        self._execute(arguments)
        if not bundle.is_file():
            raise CosignCommandError("Cosign completed without producing the requested OCI signature bundle")
        return bundle

    def verify_blob(
        self,
        artifact_path: Path,
        *,
        bundle_path: Path,
        identity: str,
        issuer: str,
    ) -> None:
        validate_signing_identity(self.policy, identity, issuer)
        artifact = self._require_file(artifact_path, "release artifact")
        bundle = self._require_file(bundle_path, "signature bundle")
        trusted_root = verify_trusted_root(self.policy)
        self.check_version()
        self._execute([
            "verify-blob",
            "--offline",
            "--new-bundle-format",
            "--trusted-root", str(trusted_root),
            "--bundle", str(bundle),
            "--certificate-identity", identity,
            "--certificate-oidc-issuer", issuer,
            str(artifact),
        ])

    def verify_blob_with_key(
        self,
        artifact_path: Path,
        *,
        bundle_path: Path,
        public_key_path: Path,
    ) -> None:
        artifact = self._require_file(artifact_path, "release artifact")
        bundle = self._require_file(bundle_path, "signature bundle")
        public_key = self._require_file(public_key_path, "public verification key")
        if b"PRIVATE KEY" in public_key.read_bytes()[:512]:
            raise CosignCommandError("verification key path contains private-key material")
        self.check_version()
        self._execute([
            "verify-blob",
            "--offline",
            "--new-bundle-format",
            "--bundle", str(bundle),
            "--key", str(public_key),
            str(artifact),
        ])

    def verify_oci_image(
        self,
        image_ref: str,
        *,
        bundle_path: Path,
        identity: str,
        issuer: str,
    ) -> None:
        if not IMAGE_DIGEST.fullmatch(image_ref):
            raise CosignCommandError("OCI image reference must be pinned to an immutable sha256 digest")
        validate_signing_identity(self.policy, identity, issuer)
        bundle = self._require_file(bundle_path, "OCI signature bundle")
        trusted_root = verify_trusted_root(self.policy)
        self.check_version()
        self._execute([
            "verify",
            "--offline",
            "--new-bundle-format",
            "--trusted-root", str(trusted_root),
            "--bundle", str(bundle),
            "--certificate-identity", identity,
            "--certificate-oidc-issuer", issuer,
            image_ref,
        ])

    def verify_oci_image_with_key(
        self,
        image_ref: str,
        *,
        bundle_path: Path,
        public_key_path: Path,
    ) -> None:
        if not IMAGE_DIGEST.fullmatch(image_ref):
            raise CosignCommandError("OCI image reference must be pinned to an immutable sha256 digest")
        bundle = self._require_file(bundle_path, "OCI signature bundle")
        public_key = self._require_file(public_key_path, "public verification key")
        if b"PRIVATE KEY" in public_key.read_bytes()[:512]:
            raise CosignCommandError("verification key path contains private-key material")
        self.check_version()
        self._execute([
            "verify",
            "--offline",
            "--new-bundle-format",
            "--bundle", str(bundle),
            "--key", str(public_key),
            image_ref,
        ])


class TestOnlySigner:
    """Create explicit test-only records; this class never produces a cryptographic signature."""

    @staticmethod
    def sign_blob(artifact_path: Path) -> dict[str, str]:
        artifact = Path(artifact_path)
        if not artifact.is_file():
            raise CosignCommandError("test artifact file is missing")
        return {
            "status": "test-only",
            "subject_digest": digest_file(artifact),
            "reason": "deterministic test-only signer; no cryptographic signature was produced",
        }

    @staticmethod
    def sign_oci_image(image_ref: str) -> dict[str, str]:
        if not IMAGE_DIGEST.fullmatch(image_ref):
            raise CosignCommandError("OCI image reference must be pinned to an immutable sha256 digest")
        return {
            "status": "test-only",
            "subject_digest": "sha256:" + image_ref.rsplit("@sha256:", 1)[1],
            "reason": "deterministic test-only signer; no cryptographic signature was produced",
        }
