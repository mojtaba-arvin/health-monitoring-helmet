//! Fail-closed firmware update lifecycle contracts.
//!
//! The target must provide an audited cryptographic verifier and a durable
//! boot-control backend. There is deliberately no permissive/default verifier:
//! this module cannot authorize an update unless the platform verifies the
//! manifest signature and artifact digest before staging it.

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FirmwareUpdateManifest<'a> {
    pub schema_version: u16,
    pub board_id: &'a str,
    pub profile_id: &'a str,
    pub mcu_id: &'a str,
    pub bootloader_version: &'a str,
    pub driver_set_sha256: &'a str,
    pub firmware_version: u64,
    pub artifact_sha256: &'a str,
    pub signature: &'a [u8],
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FirmwareUpdateTarget<'a> {
    pub board_id: &'a str,
    pub profile_id: &'a str,
    pub mcu_id: &'a str,
    pub bootloader_version: &'a str,
    pub driver_set_sha256: &'a str,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PendingUpdate {
    pub firmware_version: u64,
    /// Number of unconfirmed boot attempts already recorded durably.
    pub boot_attempts: u8,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RecoveryOutcome {
    NoPendingUpdate,
    AwaitingFirstBoot,
    RolledBackToLastKnownGood,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum UpdateError<E> {
    InvalidManifest,
    IncompatibleTarget,
    Downgrade,
    SignatureOrDigestRejected,
    NoPendingUpdate,
    PendingVersionMismatch,
    Backend(E),
}

/// Implement with a cryptographic signature verifier and a digest calculated
/// over the exact artifact bytes and canonical manifest payload.
pub trait FirmwareArtifactVerifier {
    fn verify(
        &self,
        manifest: &FirmwareUpdateManifest<'_>,
        artifact: &[u8],
    ) -> bool;
}

/// Durable storage/bootloader operations. Implementations must make
/// stage/activate/confirm/rollback crash-safe and retain the last known-good
/// image until confirmation is durably recorded.
pub trait FirmwareUpdateBackend {
    type Error;

    fn stage(&mut self, version: u64, artifact: &[u8]) -> Result<(), Self::Error>;
    fn mark_pending(&mut self, version: u64) -> Result<(), Self::Error>;
    fn pending_update(&self) -> Option<PendingUpdate>;
    fn confirm(&mut self, version: u64) -> Result<(), Self::Error>;
    fn rollback_to_last_known_good(&mut self) -> Result<(), Self::Error>;
}

fn valid_sha256(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|byte| byte.is_ascii_hexdigit())
}

fn validate_manifest(
    manifest: &FirmwareUpdateManifest<'_>,
    target: &FirmwareUpdateTarget<'_>,
    current_version: u64,
) -> Result<(), UpdateError<core::convert::Infallible>> {
    if manifest.schema_version != 1
        || manifest.board_id.is_empty()
        || manifest.profile_id.is_empty()
        || manifest.mcu_id.is_empty()
        || manifest.bootloader_version.is_empty()
        || manifest.driver_set_sha256.is_empty()
        || manifest.signature.is_empty()
        || !valid_sha256(manifest.driver_set_sha256)
        || !valid_sha256(manifest.artifact_sha256)
    {
        return Err(UpdateError::InvalidManifest);
    }
    if manifest.board_id != target.board_id
        || manifest.profile_id != target.profile_id
        || manifest.mcu_id != target.mcu_id
        || manifest.bootloader_version != target.bootloader_version
        || manifest.driver_set_sha256 != target.driver_set_sha256
    {
        return Err(UpdateError::IncompatibleTarget);
    }
    if manifest.firmware_version <= current_version {
        return Err(UpdateError::Downgrade);
    }
    Ok(())
}

/// Verify compatibility, monotonic version, signature and digest before the
/// backend is allowed to stage or activate an artifact.
pub fn prepare_update<V, B>(
    manifest: &FirmwareUpdateManifest<'_>,
    target: &FirmwareUpdateTarget<'_>,
    current_version: u64,
    artifact: &[u8],
    verifier: &V,
    backend: &mut B,
) -> Result<(), UpdateError<B::Error>>
where
    V: FirmwareArtifactVerifier,
    B: FirmwareUpdateBackend,
{
    validate_manifest(manifest, target, current_version)
        .map_err(|error| match error {
            UpdateError::InvalidManifest => UpdateError::InvalidManifest,
            UpdateError::IncompatibleTarget => UpdateError::IncompatibleTarget,
            UpdateError::Downgrade => UpdateError::Downgrade,
            _ => UpdateError::InvalidManifest,
        })?;
    if artifact.is_empty() || !verifier.verify(manifest, artifact) {
        return Err(UpdateError::SignatureOrDigestRejected);
    }
    backend
        .stage(manifest.firmware_version, artifact)
        .map_err(UpdateError::Backend)?;
    backend
        .mark_pending(manifest.firmware_version)
        .map_err(UpdateError::Backend)
}

/// Confirm only the exact pending version after the platform has completed its
/// boot-health checks and persisted that result.
pub fn confirm_boot<B: FirmwareUpdateBackend>(
    version: u64,
    backend: &mut B,
) -> Result<(), UpdateError<B::Error>> {
    let pending = backend
        .pending_update()
        .ok_or(UpdateError::NoPendingUpdate)?;
    if pending.firmware_version != version {
        return Err(UpdateError::PendingVersionMismatch);
    }
    backend.confirm(version).map_err(UpdateError::Backend)
}

/// Recover an interrupted update. A pending image with a recorded boot attempt
/// but no durable confirmation is rolled back; an image not yet attempted stays
/// pending for its first boot. This function never promotes an image itself.
pub fn recover_after_interrupted_boot<B: FirmwareUpdateBackend>(
    backend: &mut B,
) -> Result<RecoveryOutcome, UpdateError<B::Error>> {
    match backend.pending_update() {
        None => Ok(RecoveryOutcome::NoPendingUpdate),
        Some(pending) if pending.boot_attempts == 0 => {
            Ok(RecoveryOutcome::AwaitingFirstBoot)
        }
        Some(_) => {
            backend
                .rollback_to_last_known_good()
                .map_err(UpdateError::Backend)?;
            Ok(RecoveryOutcome::RolledBackToLastKnownGood)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const DRIVER_HASH: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const ARTIFACT_HASH: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

    struct TestVerifier {
        accepted: bool,
    }

    impl FirmwareArtifactVerifier for TestVerifier {
        fn verify(&self, _manifest: &FirmwareUpdateManifest<'_>, artifact: &[u8]) -> bool {
            self.accepted && artifact == b"signed-firmware"
        }
    }

    #[derive(Default)]
    struct TestBackend {
        staged_version: Option<u64>,
        pending: Option<PendingUpdate>,
        confirmed: Option<u64>,
        rolled_back: bool,
    }

    impl FirmwareUpdateBackend for TestBackend {
        type Error = ();

        fn stage(&mut self, version: u64, artifact: &[u8]) -> Result<(), Self::Error> {
            if artifact.is_empty() {
                return Err(());
            }
            self.staged_version = Some(version);
            Ok(())
        }

        fn mark_pending(&mut self, version: u64) -> Result<(), Self::Error> {
            if self.staged_version != Some(version) {
                return Err(());
            }
            self.pending = Some(PendingUpdate {
                firmware_version: version,
                boot_attempts: 0,
            });
            Ok(())
        }

        fn pending_update(&self) -> Option<PendingUpdate> {
            self.pending
        }

        fn confirm(&mut self, version: u64) -> Result<(), Self::Error> {
            if self.pending.map(|pending| pending.firmware_version) != Some(version) {
                return Err(());
            }
            self.confirmed = Some(version);
            self.pending = None;
            Ok(())
        }

        fn rollback_to_last_known_good(&mut self) -> Result<(), Self::Error> {
            self.rolled_back = true;
            self.pending = None;
            Ok(())
        }
    }

    fn manifest() -> FirmwareUpdateManifest<'static> {
        FirmwareUpdateManifest {
            schema_version: 1,
            board_id: "board-a",
            profile_id: "profile-a",
            mcu_id: "mcu-a",
            bootloader_version: "1.2.0",
            driver_set_sha256: DRIVER_HASH,
            firmware_version: 8,
            artifact_sha256: ARTIFACT_HASH,
            signature: b"signature",
        }
    }

    fn target() -> FirmwareUpdateTarget<'static> {
        FirmwareUpdateTarget {
            board_id: "board-a",
            profile_id: "profile-a",
            mcu_id: "mcu-a",
            bootloader_version: "1.2.0",
            driver_set_sha256: DRIVER_HASH,
        }
    }

    #[test]
    fn rejects_downgrade_before_staging() {
        let mut backend = TestBackend::default();
        let result = prepare_update(
            &manifest(), &target(), 8, b"signed-firmware",
            &TestVerifier { accepted: true }, &mut backend,
        );
        assert_eq!(result, Err(UpdateError::Downgrade));
        assert_eq!(backend.staged_version, None);
    }

    #[test]
    fn rejects_incompatible_board_or_profile() {
        let mut backend = TestBackend::default();
        let mut wrong_target = target();
        wrong_target.board_id = "other-board";
        let result = prepare_update(
            &manifest(), &wrong_target, 7, b"signed-firmware",
            &TestVerifier { accepted: true }, &mut backend,
        );
        assert_eq!(result, Err(UpdateError::IncompatibleTarget));
        assert_eq!(backend.staged_version, None);
    }

    #[test]
    fn rejects_tampered_or_unverified_artifact_before_staging() {
        let mut backend = TestBackend::default();
        let result = prepare_update(
            &manifest(), &target(), 7, b"tampered",
            &TestVerifier { accepted: false }, &mut backend,
        );
        assert_eq!(result, Err(UpdateError::SignatureOrDigestRejected));
        assert_eq!(backend.staged_version, None);
    }

    #[test]
    fn stages_marks_pending_and_confirms_exact_version() {
        let mut backend = TestBackend::default();
        assert_eq!(
            prepare_update(
                &manifest(), &target(), 7, b"signed-firmware",
                &TestVerifier { accepted: true }, &mut backend,
            ),
            Ok(())
        );
        assert_eq!(backend.staged_version, Some(8));
        assert_eq!(
            backend.pending_update(),
            Some(PendingUpdate { firmware_version: 8, boot_attempts: 0 })
        );
        assert_eq!(confirm_boot(8, &mut backend), Ok(()));
        assert_eq!(backend.confirmed, Some(8));
        assert_eq!(backend.pending_update(), None);
    }

    #[test]
    fn interrupted_unconfirmed_boot_rolls_back_last_known_good() {
        let mut backend = TestBackend {
            pending: Some(PendingUpdate { firmware_version: 8, boot_attempts: 1 }),
            ..TestBackend::default()
        };
        assert_eq!(
            recover_after_interrupted_boot(&mut backend),
            Ok(RecoveryOutcome::RolledBackToLastKnownGood)
        );
        assert!(backend.rolled_back);
        assert_eq!(backend.pending_update(), None);
    }

    #[test]
    fn update_not_yet_attempted_remains_pending() {
        let mut backend = TestBackend {
            pending: Some(PendingUpdate { firmware_version: 8, boot_attempts: 0 }),
            ..TestBackend::default()
        };
        assert_eq!(
            recover_after_interrupted_boot(&mut backend),
            Ok(RecoveryOutcome::AwaitingFirstBoot)
        );
        assert!(!backend.rolled_back);
    }
}
