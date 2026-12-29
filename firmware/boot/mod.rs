//! Evidence-gated secure-boot policy contract.
//!
//! This module does not claim that a board has an immutable hardware root of
//! trust. A boot is accepted only when the BSP declares target-verified support,
//! the artifact matches the board and anti-rollback policy, and an injected
//! verifier authenticates both the firmware signature and protected-release
//! provenance using an external trust-anchor reference.

use crate::update::FirmwareUpdateManifest;
use helmet_bsp_contract::{SecureBootDescriptor, SecureBootEvidenceLevel};

/// Exact protected workflow identity permitted to publish firmware artifacts.
pub const PROTECTED_FIRMWARE_RELEASE_WORKFLOW: &str =
    "https://github.com/mojtaba-arvin/health-monitoring-helmet/.github/workflows/firmware-matrix.yml@refs/heads/main";

/// Firmware OTA and secure-boot artifact signature algorithm.
pub const FIRMWARE_SIGNATURE_ALGORITHM: &str = "Ed25519";

/// Board-specific boot policy. Trust-anchor material is referenced externally;
/// private keys and repository secrets are never represented here.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SecureBootPolicy<'a> {
    /// BSP capability and evidence declaration.
    pub capability: SecureBootDescriptor,
    /// Stable board identity.
    pub board_id: &'a str,
    /// Exact profile identity.
    pub profile_id: &'a str,
    /// Exact MCU identity.
    pub mcu_id: &'a str,
    /// Exact bootloader version expected by this target.
    pub bootloader_version: &'a str,
    /// SHA-256 of the board's driver set.
    pub driver_set_sha256: &'a str,
    /// Protected release workflow identity.
    pub release_workflow_ref: &'a str,
    /// External trust-anchor reference, such as a PKCS#11 or secure-element URI.
    pub trust_anchor_ref: &'a str,
    /// Signature algorithm shared with the OTA manifest.
    pub signature_algorithm: &'a str,
    /// Minimum firmware version accepted by this boot policy.
    pub minimum_firmware_version: u64,
    /// Whether monotonic rollback enforcement is enabled by the target boot chain.
    pub rollback_protection: bool,
}

impl SecureBootPolicy<'_> {
    /// Validate the policy without promoting host-only evidence to secure boot.
    pub fn validate(&self) -> Result<(), SecureBootError> {
        if !self.capability.is_enabled()
            || self.capability.validate().is_err()
            || self.capability.evidence_level < SecureBootEvidenceLevel::TargetRuntime
        {
            return Err(SecureBootError::CapabilityNotVerified);
        }
        if self.board_id.trim().is_empty()
            || self.profile_id.trim().is_empty()
            || self.mcu_id.trim().is_empty()
            || self.bootloader_version.trim().is_empty()
            || !is_sha256(self.driver_set_sha256)
            || self.release_workflow_ref != PROTECTED_FIRMWARE_RELEASE_WORKFLOW
            || !is_external_trust_anchor(self.trust_anchor_ref)
            || self.capability.bootloader != Some(self.bootloader_version)
            || self.capability.trust_anchor_ref != Some(self.trust_anchor_ref)
            || self.signature_algorithm != FIRMWARE_SIGNATURE_ALGORITHM
            || self.minimum_firmware_version == 0
            || !self.rollback_protection
            || !self.capability.rollback_protection
        {
            return Err(SecureBootError::InvalidPolicy);
        }
        Ok(())
    }
}

/// Protected-release evidence bound to one exact firmware artifact.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProtectedReleaseEvidence<'a> {
    /// Exact GitHub Actions workflow identity.
    pub workflow_ref: &'a str,
    /// Unique run ID of the protected release workflow.
    pub workflow_run_id: u64,
    /// Full source commit SHA attested by the workflow.
    pub source_sha: &'a str,
    /// SHA-256 of the exact firmware artifact.
    pub artifact_sha256: &'a str,
    /// SHA-256 of the verified build provenance statement.
    pub provenance_sha256: &'a str,
    /// SHA-256 of the Sigstore signature bundle.
    pub signature_bundle_sha256: &'a str,
}

/// Cryptographic operations supplied by the target's secure boot integration.
///
/// Implementations must retrieve public verification material through the
/// external trust-anchor reference. They must verify the actual artifact bytes,
/// the Ed25519 OTA manifest signature, and the Sigstore/provenance evidence
/// from the exact protected workflow. A boolean in the manifest is not proof.
pub trait SecureBootVerifier {
    /// Verify the artifact bytes against the manifest's SHA-256 digest.
    fn verify_artifact_digest(
        &self,
        manifest: &FirmwareUpdateManifest,
        artifact: &[u8],
    ) -> bool;

    /// Verify the OTA manifest signature using the external trust anchor.
    fn verify_manifest_signature(
        &self,
        manifest: &FirmwareUpdateManifest,
        trust_anchor_ref: &str,
    ) -> bool;

    /// Verify the protected workflow identity, signature bundle, and provenance.
    fn verify_release_provenance(
        &self,
        evidence: &ProtectedReleaseEvidence<'_>,
        expected_workflow_ref: &str,
        trust_anchor_ref: &str,
    ) -> bool;
}

/// Result that is safe to hand to a target boot coordinator.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct VerifiedBootArtifact<'a> {
    /// Board identity authenticated by the policy.
    pub board_id: &'a str,
    /// Profile identity authenticated by the policy.
    pub profile_id: &'a str,
    /// Firmware version accepted by the anti-rollback policy.
    pub firmware_version: u64,
    /// Artifact digest authenticated by the verifier.
    pub artifact_sha256: &'a str,
    /// Protected workflow run that produced the artifact.
    pub workflow_run_id: u64,
}

/// Fail-closed secure-boot verification failures.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SecureBootError {
    /// Board capability is unsupported or lacks target-level evidence.
    CapabilityNotVerified,
    /// The board policy is incomplete or uses a non-external trust anchor.
    InvalidPolicy,
    /// Manifest board, profile, or MCU does not match the selected target.
    WrongTarget,
    /// Manifest bootloader identity does not match the target policy.
    BootloaderMismatch,
    /// Manifest driver-set digest does not match the target policy.
    DriverSetMismatch,
    /// Firmware version is below the minimum or not newer than the installed image.
    RollbackRejected,
    /// Artifact bytes do not match the manifest digest.
    ArtifactDigestMismatch,
    /// OTA manifest signature is invalid or uses an untrusted key.
    SignatureRejected,
    /// Release evidence is malformed or does not bind to this artifact.
    InvalidReleaseEvidence,
    /// Release workflow identity does not match the protected workflow.
    ReleaseWorkflowMismatch,
    /// Protected workflow signature/provenance verification failed.
    UntrustedRelease,
}

/// Explicit boot outcome. Every verification error selects the recovery path.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BootDecision<'a> {
    /// The exact artifact passed target, signature, provenance, and rollback checks.
    Boot(VerifiedBootArtifact<'a>),
    /// The target must remain in its documented recovery/safe state.
    RecoveryRequired(SecureBootError),
}

/// Verify an artifact before execution; no unverified fallback is permitted.
pub fn verify_boot_artifact<'a, V: SecureBootVerifier>(
    policy: &SecureBootPolicy<'_>,
    manifest: &'a FirmwareUpdateManifest,
    evidence: &ProtectedReleaseEvidence<'_>,
    artifact: &[u8],
    current_firmware_version: u64,
    verifier: &V,
) -> Result<VerifiedBootArtifact<'a>, SecureBootError> {
    policy.validate()?;
    if manifest.board_id != policy.board_id
        || manifest.profile_id != policy.profile_id
        || manifest.mcu_id != policy.mcu_id
    {
        return Err(SecureBootError::WrongTarget);
    }
    if manifest.bootloader_version != policy.bootloader_version {
        return Err(SecureBootError::BootloaderMismatch);
    }
    if manifest.driver_set_sha256 != policy.driver_set_sha256 {
        return Err(SecureBootError::DriverSetMismatch);
    }
    if manifest.firmware_version < policy.minimum_firmware_version
        || manifest.firmware_version <= current_firmware_version
    {
        return Err(SecureBootError::RollbackRejected);
    }
    if evidence.workflow_ref != policy.release_workflow_ref {
        return Err(SecureBootError::ReleaseWorkflowMismatch);
    }
    if evidence.workflow_run_id == 0
        || !is_sha1(evidence.source_sha)
        || !is_sha256(&manifest.artifact_sha256)
        || !is_sha256(evidence.artifact_sha256)
        || evidence.artifact_sha256 != manifest.artifact_sha256
        || !is_sha256(evidence.provenance_sha256)
        || !is_sha256(evidence.signature_bundle_sha256)
        || manifest.signature.is_empty()
        || manifest.signing_key_id.trim().is_empty()
    {
        return Err(SecureBootError::InvalidReleaseEvidence);
    }
    if !verifier.verify_artifact_digest(manifest, artifact) {
        return Err(SecureBootError::ArtifactDigestMismatch);
    }
    if !verifier.verify_manifest_signature(manifest, policy.trust_anchor_ref) {
        return Err(SecureBootError::SignatureRejected);
    }
    if !verifier.verify_release_provenance(
        evidence,
        policy.release_workflow_ref,
        policy.trust_anchor_ref,
    ) {
        return Err(SecureBootError::UntrustedRelease);
    }
    Ok(VerifiedBootArtifact {
        board_id: &manifest.board_id,
        profile_id: &manifest.profile_id,
        firmware_version: manifest.firmware_version,
        artifact_sha256: &manifest.artifact_sha256,
        workflow_run_id: evidence.workflow_run_id,
    })
}

/// Convert every verification failure into the documented recovery/safe state.
pub fn evaluate_boot<'a, V: SecureBootVerifier>(
    policy: &SecureBootPolicy<'_>,
    manifest: &'a FirmwareUpdateManifest,
    evidence: &ProtectedReleaseEvidence<'_>,
    artifact: &[u8],
    current_firmware_version: u64,
    verifier: &V,
) -> BootDecision<'a> {
    match verify_boot_artifact(
        policy,
        manifest,
        evidence,
        artifact,
        current_firmware_version,
        verifier,
    ) {
        Ok(verified) => BootDecision::Boot(verified),
        Err(error) => BootDecision::RecoveryRequired(error),
    }
}

fn is_external_trust_anchor(value: &str) -> bool {
    ["pkcs11:", "hsm://", "kms://", "secure-element://"]
        .iter()
        .any(|prefix| value.starts_with(prefix))
}

fn is_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn is_sha1(value: &str) -> bool {
    value.len() == 40
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

#[cfg(test)]
mod tests {
    use super::*;
    use alloc::{string::String, vec, vec::Vec};
    use helmet_bsp_contract::{SecureBootEvidenceLevel, SecureBootStatus};

    const TRUST_ANCHOR: &str = "pkcs11:token=helmet;object=boot-root";

    fn policy() -> SecureBootPolicy<'static> {
        SecureBootPolicy {
            capability: SecureBootDescriptor {
                status: SecureBootStatus::Supported,
                evidence_level: SecureBootEvidenceLevel::TargetRuntime,
                bootloader: Some("mcuboot-2.1.0"),
                trust_anchor_ref: Some(TRUST_ANCHOR),
                rollback_protection: true,
            },
            board_id: "nrf52840-dongle",
            profile_id: "nrf52840-dongle-compile-only",
            mcu_id: "nrf52840",
            bootloader_version: "mcuboot-2.1.0",
            driver_set_sha256: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            release_workflow_ref: PROTECTED_FIRMWARE_RELEASE_WORKFLOW,
            trust_anchor_ref: TRUST_ANCHOR,
            signature_algorithm: FIRMWARE_SIGNATURE_ALGORITHM,
            minimum_firmware_version: 10,
            rollback_protection: true,
        }
    }

    fn manifest() -> FirmwareUpdateManifest {
        FirmwareUpdateManifest {
            board_id: String::from("nrf52840-dongle"),
            profile_id: String::from("nrf52840-dongle-compile-only"),
            mcu_id: String::from("nrf52840"),
            bootloader_version: String::from("mcuboot-2.1.0"),
            driver_set_sha256: String::from(
                "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            ),
            firmware_version: 12,
            artifact_sha256: String::from(
                "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            ),
            signature: vec![1, 2, 3],
            signing_key_id: String::from("external-boot-root-v1"),
        }
    }

    fn evidence() -> ProtectedReleaseEvidence<'static> {
        ProtectedReleaseEvidence {
            workflow_ref: PROTECTED_FIRMWARE_RELEASE_WORKFLOW,
            workflow_run_id: 42,
            source_sha: "0123456789abcdef0123456789abcdef01234567",
            artifact_sha256: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            provenance_sha256: "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
            signature_bundle_sha256: "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
        }
    }

    #[derive(Clone, Copy)]
    struct TestVerifier {
        digest_valid: bool,
        signature_valid: bool,
        provenance_valid: bool,
    }

    impl SecureBootVerifier for TestVerifier {
        fn verify_artifact_digest(
            &self,
            _manifest: &FirmwareUpdateManifest,
            _artifact: &[u8],
        ) -> bool {
            self.digest_valid
        }

        fn verify_manifest_signature(
            &self,
            _manifest: &FirmwareUpdateManifest,
            trust_anchor_ref: &str,
        ) -> bool {
            self.signature_valid && trust_anchor_ref == TRUST_ANCHOR
        }

        fn verify_release_provenance(
            &self,
            evidence: &ProtectedReleaseEvidence<'_>,
            expected_workflow_ref: &str,
            trust_anchor_ref: &str,
        ) -> bool {
            self.provenance_valid
                && evidence.workflow_ref == expected_workflow_ref
                && trust_anchor_ref == TRUST_ANCHOR
        }
    }

    fn verifier() -> TestVerifier {
        TestVerifier {
            digest_valid: true,
            signature_valid: true,
            provenance_valid: true,
        }
    }

    #[test]
    fn supported_boot_chain_accepts_only_verified_release_artifacts() {
        let manifest = manifest();
        let verified =
            verify_boot_artifact(&policy(), &manifest, &evidence(), b"firmware", 11, &verifier())
                .expect("valid release artifact should boot");
        assert_eq!(verified.firmware_version, 12);
        assert_eq!(verified.workflow_run_id, 42);
    }

    #[test]
    fn unsigned_tampered_wrong_target_and_downgrade_images_are_rejected() {
        let manifest = manifest();
        let mut bad_signature = verifier();
        bad_signature.signature_valid = false;
        assert_eq!(
            verify_boot_artifact(
                &policy(),
                &manifest,
                &evidence(),
                b"firmware",
                11,
                &bad_signature
            ),
            Err(SecureBootError::SignatureRejected)
        );
        let mut tampered = verifier();
        tampered.digest_valid = false;
        assert_eq!(
            verify_boot_artifact(
                &policy(),
                &manifest,
                &evidence(),
                b"tampered",
                11,
                &tampered
            ),
            Err(SecureBootError::ArtifactDigestMismatch)
        );
        let mut wrong_target = manifest();
        wrong_target.board_id = String::from("different-board");
        assert_eq!(
            verify_boot_artifact(
                &policy(),
                &wrong_target,
                &evidence(),
                b"firmware",
                11,
                &verifier()
            ),
            Err(SecureBootError::WrongTarget)
        );
        assert_eq!(
            verify_boot_artifact(
                &policy(),
                &manifest,
                &evidence(),
                b"firmware",
                12,
                &verifier()
            ),
            Err(SecureBootError::RollbackRejected)
        );
    }

    #[test]
    fn protected_release_workflow_and_provenance_are_mandatory() {
        let manifest = manifest();
        let wrong_workflow = ProtectedReleaseEvidence {
            workflow_ref: "https://github.com/example/repo/.github/workflows/ci.yml@refs/heads/main",
            ..evidence()
        };
        assert_eq!(
            verify_boot_artifact(
                &policy(),
                &manifest,
                &wrong_workflow,
                b"firmware",
                11,
                &verifier()
            ),
            Err(SecureBootError::ReleaseWorkflowMismatch)
        );
        let mut untrusted = verifier();
        untrusted.provenance_valid = false;
        assert_eq!(
            verify_boot_artifact(
                &policy(),
                &manifest,
                &evidence(),
                b"firmware",
                11,
                &untrusted
            ),
            Err(SecureBootError::UntrustedRelease)
        );
    }

    #[test]
    fn unsupported_or_unverified_targets_never_report_secure_boot_enabled() {
        let mut unverified = policy();
        unverified.capability = SecureBootDescriptor::unverified();
        assert_eq!(
            verify_boot_artifact(
                &unverified,
                &manifest(),
                &evidence(),
                b"firmware",
                11,
                &verifier()
            ),
            Err(SecureBootError::CapabilityNotVerified)
        );
        let mut unsupported = policy();
        unsupported.capability = SecureBootDescriptor::unsupported();
        assert_eq!(
            evaluate_boot(
                &unsupported,
                &manifest(),
                &evidence(),
                b"firmware",
                11,
                &verifier()
            ),
            BootDecision::RecoveryRequired(SecureBootError::CapabilityNotVerified)
        );
    }

    #[test]
    fn invalid_external_anchor_and_evidence_are_rejected() {
        let mut invalid_policy = policy();
        invalid_policy.trust_anchor_ref = "repo://secrets/private-key";
        assert_eq!(
            invalid_policy.validate(),
            Err(SecureBootError::InvalidPolicy)
        );
        let invalid_evidence = ProtectedReleaseEvidence {
            source_sha: "not-a-commit",
            ..evidence()
        };
        assert_eq!(
            verify_boot_artifact(
                &policy(),
                &manifest(),
                &invalid_evidence,
                b"firmware",
                11,
                &verifier()
            ),
            Err(SecureBootError::InvalidReleaseEvidence)
        );
    }

    #[test]
    fn ota_and_secure_boot_share_the_ed25519_signature_contract() {
        assert_eq!(FIRMWARE_SIGNATURE_ALGORITHM, "Ed25519");
        assert!(policy().validate().is_ok());
    }
}
