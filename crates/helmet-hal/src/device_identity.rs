//! Per-device identity binding and opaque key-provider lifecycle contracts.
//!
//! A device ID is a stable pseudonymous lookup key, not a secret or proof of
//! possession. Private key bytes never appear in these types. Concrete secure
//! element providers own key generation, attestation, rotation, revocation,
//! destruction, and any target-specific isolation guarantees.

use crate::platform::HardwareProfile;

/// Immutable hardware/profile/assembly binding for one device identity.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DeviceIdentityBinding<'a> {
    /// Stable profile-local device instance identifier.
    pub device_instance_id: &'a str,
    /// Stable hardware profile identifier.
    pub profile_id: &'a str,
    /// SHA-256 digest of the immutable profile revision used at provisioning.
    pub profile_revision_sha256: [u8; 32],
    /// Stable assembly identifier; unknown assembly must not be fabricated.
    pub assembly_id: &'a str,
}

impl DeviceIdentityBinding<'_> {
    /// Validate the binding against the selected profile and assembly.
    pub fn validate_against(
        &self,
        profile: &HardwareProfile<'_>,
        expected_assembly_id: &str,
    ) -> Result<(), DeviceIdentityError> {
        if self.device_instance_id.is_empty() || self.profile_id.is_empty() || self.assembly_id.is_empty() {
            return Err(DeviceIdentityError::InvalidBinding);
        }
        if self.profile_id != profile.profile_id {
            return Err(DeviceIdentityError::ProfileMismatch);
        }
        if self.assembly_id != expected_assembly_id {
            return Err(DeviceIdentityError::AssemblyMismatch);
        }
        if self.profile_revision_sha256.iter().all(|byte| *byte == 0) {
            return Err(DeviceIdentityError::InvalidProfileRevision);
        }
        if !profile.devices.iter().any(|device| device.instance_id == self.device_instance_id) {
            return Err(DeviceIdentityError::DeviceInstanceMissing);
        }
        Ok(())
    }
}

/// Lifecycle state for one provisioned device identity.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DeviceIdentityState {
    /// New key is active and accepted by the current trust registry.
    Active,
    /// A new key is active while an older provider handle still needs revocation.
    RotationPending,
    /// Recovery is required before this identity may authenticate.
    RecoveryRequired,
    /// Identity is revoked and cannot authenticate.
    Revoked,
    /// Factory reset has decommissioned the identity and all associated handles.
    FactoryReset,
}

/// Public metadata for one provisioned device identity.
///
/// This record contains only opaque provider handles and public digests. It
/// deliberately has no private-key, secret, password, seed, or raw credential
/// field.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DeviceIdentity<'a> {
    /// Stable pseudonymous device lookup key; not a secret.
    pub device_id: &'a str,
    /// Immutable device/profile/assembly binding.
    pub binding: DeviceIdentityBinding<'a>,
    /// Current authenticated key epoch.
    pub key_epoch: u32,
    /// Identifier of the selected key-provider implementation.
    pub provider_id: &'a str,
    /// Opaque provider-local handle; not key material.
    pub key_handle_id: &'a str,
    /// SHA-256 digest of the public key.
    pub public_key_sha256: [u8; 32],
    /// SHA-256 digest of the verified attestation statement.
    pub attestation_sha256: [u8; 32],
    /// Current lifecycle state.
    pub state: DeviceIdentityState,
}

impl DeviceIdentity<'_> {
    /// Validate record metadata and its immutable profile/assembly binding.
    pub fn validate_against(
        &self,
        profile: &HardwareProfile<'_>,
        expected_assembly_id: &str,
    ) -> Result<(), DeviceIdentityError> {
        self.binding.validate_against(profile, expected_assembly_id)?;
        if self.device_id.is_empty() || self.provider_id.is_empty() || self.key_handle_id.is_empty() {
            return Err(DeviceIdentityError::InvalidIdentity);
        }
        if self.key_epoch == 0
            || self.public_key_sha256.iter().all(|byte| *byte == 0)
            || self.attestation_sha256.iter().all(|byte| *byte == 0)
        {
            return Err(DeviceIdentityError::InvalidKeyMetadata);
        }
        Ok(())
    }

    /// Whether this record currently authorizes the supplied provider handle/epoch.
    pub const fn authorizes_key(&self, key_epoch: u32, key_handle_id: &str) -> bool {
        matches!(self.state, DeviceIdentityState::Active)
            && self.key_epoch == key_epoch
            && self.key_handle_id.as_bytes().len() == key_handle_id.as_bytes().len()
            && self.key_handle_id.as_bytes() == key_handle_id.as_bytes()
    }
}

/// One-time enrollment/rotation challenge supplied to a key provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProvisioningChallenge<'a> {
    /// Opaque challenge identifier for audit/correlation.
    pub challenge_id: &'a str,
    /// Fresh challenge nonce; never persist or log its raw bytes.
    pub nonce: [u8; 32],
    /// Absolute monotonic expiry supplied by the provisioning authority.
    pub expires_at_ms: u64,
}

impl ProvisioningChallenge<'_> {
    /// Whether this challenge is structurally valid and not expired at now_ms.
    pub const fn is_valid_at(&self, now_ms: u64) -> bool {
        !self.challenge_id.is_empty()
            && self.nonce.iter().any(|byte| *byte != 0)
            && self.expires_at_ms > now_ms
    }
}

/// Public metadata returned by a key provider after key creation and attestation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProviderKeyMetadata<'a> {
    /// Key-provider implementation identifier.
    pub provider_id: &'a str,
    /// Opaque provider-local handle; never key material.
    pub handle_id: &'a str,
    /// Key epoch assigned by the provisioning authority.
    pub key_epoch: u32,
    /// SHA-256 digest of the public key.
    pub public_key_sha256: [u8; 32],
    /// SHA-256 digest of the verified attestation statement.
    pub attestation_sha256: [u8; 32],
    /// True only when the provider verified possession and binding.
    pub attestation_verified: bool,
}

impl ProviderKeyMetadata<'_> {
    /// Validate provider output against the expected provider and key epoch.
    pub fn validate(
        &self,
        expected_provider_id: &str,
        expected_key_epoch: u32,
    ) -> Result<(), DeviceIdentityError> {
        if self.provider_id.is_empty()
            || self.handle_id.is_empty()
            || self.provider_id != expected_provider_id
            || self.key_epoch != expected_key_epoch
            || self.public_key_sha256.iter().all(|byte| *byte == 0)
            || self.attestation_sha256.iter().all(|byte| *byte == 0)
            || !self.attestation_verified
        {
            return Err(DeviceIdentityError::AttestationRejected);
        }
        Ok(())
    }
}

/// Hardware-backed or explicitly test-only key provider boundary.
///
/// Implementations MUST keep private key bytes inside their protected provider
/// boundary and return only opaque handles, public digests, and attestation
/// status. A software test provider is not evidence of secure-element isolation.
pub trait DeviceKeyProvider {
    /// Provider-specific error type.
    type Error;

    /// Create a first per-device key and attest the supplied enrollment challenge.
    fn provision<'a>(
        &'a mut self,
        binding: &DeviceIdentityBinding<'_>,
        challenge: &ProvisioningChallenge<'_>,
    ) -> Result<ProviderKeyMetadata<'a>, Self::Error>;

    /// Create and attest a replacement key without exporting private material.
    fn rotate<'a>(
        &'a mut self,
        binding: &DeviceIdentityBinding<'_>,
        current_handle_id: &str,
        new_key_epoch: u32,
        challenge: &ProvisioningChallenge<'_>,
    ) -> Result<ProviderKeyMetadata<'a>, Self::Error>;

    /// Recover a device identity when the previous provider handle is unavailable.
    fn recover<'a>(
        &'a mut self,
        binding: &DeviceIdentityBinding<'_>,
        new_key_epoch: u32,
        challenge: &ProvisioningChallenge<'_>,
    ) -> Result<ProviderKeyMetadata<'a>, Self::Error>;

    /// Revoke a provider handle so it can no longer authenticate.
    fn revoke(&mut self, handle_id: &str) -> Result<(), Self::Error>;

    /// Destroy a revoked provider handle where the target/provider supports it.
    fn destroy(&mut self, handle_id: &str) -> Result<(), Self::Error>;
}

/// Fail-closed device identity and key lifecycle errors.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DeviceIdentityError {
    /// Device instance, profile, or assembly binding is incomplete.
    InvalidBinding,
    /// The identity profile differs from the selected hardware profile.
    ProfileMismatch,
    /// The identity assembly differs from the selected assembly.
    AssemblyMismatch,
    /// The profile does not contain the bound device instance.
    DeviceInstanceMissing,
    /// The profile revision digest is missing or invalid.
    InvalidProfileRevision,
    /// The public identity record is incomplete.
    InvalidIdentity,
    /// Key epoch, public-key digest, or attestation digest is invalid.
    InvalidKeyMetadata,
    /// Provider identity, epoch, digest, or attestation verification failed.
    AttestationRejected,
}
