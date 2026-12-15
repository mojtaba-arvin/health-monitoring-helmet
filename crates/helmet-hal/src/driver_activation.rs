//! Fail-closed, build-time driver activation policy.
//!
//! This module validates immutable package pins and trusted provenance metadata.
//! It never loads, links, or executes code. Firmware drivers remain statically
//! linked or selected at build time; arbitrary Gateway uploads are not executable.

use crate::platform::driver_catalog::{DriverDependency, DriverVersion, VersionRange};

/// State produced by the trusted manifest-verification boundary.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SignatureStatus {
    /// A configured verifier checked the detached signature against the named root.
    Verified,
    /// The signature was checked and rejected.
    Invalid,
    /// No verifier or trust material was available.
    Unavailable,
}

/// A trusted public-key identity pinned by the build or Gateway policy.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DriverTrustRoot {
    /// Stable local key identifier; never a user-controlled filesystem path.
    pub key_id: &'static str,
    /// SHA-256 fingerprint of the canonical public-key encoding.
    pub public_key_fingerprint: [u8; 32],
    /// Revoked roots are rejected even when a package pin still references them.
    pub active: bool,
}

/// An immutable package pin admitted by the build-time allowlist.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DriverPackagePin {
    /// Exact driver identifier.
    pub driver_id: &'static str,
    /// Exact semantic version; no latest-version fallback is permitted.
    pub version: DriverVersion,
    /// Immutable upstream source revision.
    pub source_revision: &'static str,
    /// SHA-256 digest of the package bytes.
    pub package_sha256: [u8; 32],
    /// Trust root authorized to sign this driver.
    pub trust_root_id: &'static str,
    /// Accepted hardware-profile schema range.
    pub profile_schema: VersionRange,
    /// Accepted firmware version range.
    pub firmware_compatibility: VersionRange,
    /// Accepted Rust toolchain version range.
    pub toolchain_compatibility: VersionRange,
    /// Exact, ordered transitive package dependencies.
    pub dependencies: &'static [DriverDependency],
}

/// Minimum accepted version for one driver, preventing rollback to old pins.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DriverVersionFloor {
    /// Driver identifier governed by this floor.
    pub driver_id: &'static str,
    /// Lowest version accepted by the current policy.
    pub minimum: DriverVersion,
}

/// Facts supplied by the profile/build pipeline for one activation decision.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DriverActivationRequest<'a> {
    /// Exact driver identifier.
    pub driver_id: &'a str,
    /// Requested exact semantic version.
    pub version: DriverVersion,
    /// Immutable source revision from the signed manifest.
    pub source_revision: &'a str,
    /// Observed package digest, computed before build-time admission.
    pub package_sha256: &'a [u8; 32],
    /// Trust-root identity used by the signature verifier.
    pub trust_root_id: &'a str,
    /// Fingerprint of the key that verified the detached signature.
    pub trust_root_fingerprint: &'a [u8; 32],
    /// Signature-verification result from the trusted verification boundary.
    pub signature_status: SignatureStatus,
    /// Hardware-profile schema version.
    pub profile_schema_version: u16,
    /// Firmware version used by this build.
    pub firmware_version: DriverVersion,
    /// Rust toolchain version used by this build.
    pub toolchain_version: DriverVersion,
    /// Exact dependencies resolved from the signed manifest.
    pub dependencies: &'a [DriverDependency],
}

/// Fail-closed driver activation policy backed by immutable allowlists.
pub struct DriverActivationPolicy<'a> {
    trust_roots: &'a [DriverTrustRoot],
    package_pins: &'a [DriverPackagePin],
    version_floors: &'a [DriverVersionFloor],
}

/// Reason a driver package was not admitted.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DriverActivationError {
    /// Driver is not present in the allowlist.
    DriverNotAllowlisted,
    /// Requested version is not an exact allowlisted version.
    VersionNotPinned,
    /// Requested version is below the configured anti-rollback floor.
    DowngradeRejected,
    /// Package bytes do not match the immutable SHA-256 pin.
    PackageHashMismatch,
    /// Source revision differs from the signed/pinned revision.
    SourceRevisionMismatch,
    /// The trust root is missing, inactive, or has a different fingerprint.
    UntrustedRoot,
    /// Signature verification rejected the package.
    InvalidSignature,
    /// Signature verification was unavailable; fail closed.
    SignatureUnavailable,
    /// Profile schema is outside the pinned range.
    ProfileSchemaIncompatible,
    /// Firmware version is outside the pinned range.
    FirmwareIncompatible,
    /// Toolchain version is outside the pinned range.
    ToolchainIncompatible,
    /// Dependency identities or versions differ from the exact pin.
    DependencyMismatch,
    /// Policy contains an invalid duplicate or empty identity.
    InvalidPolicy,
}

impl<'a> DriverActivationPolicy<'a> {
    /// Construct a policy over immutable, caller-owned static tables.
    pub const fn new(
        trust_roots: &'a [DriverTrustRoot],
        package_pins: &'a [DriverPackagePin],
        version_floors: &'a [DriverVersionFloor],
    ) -> Self {
        Self {
            trust_roots,
            package_pins,
            version_floors,
        }
    }

    /// Validate policy table identities and reject duplicate exact pins.
    pub fn validate(&self) -> Result<(), DriverActivationError> {
        for (index, root) in self.trust_roots.iter().enumerate() {
            if root.key_id.is_empty()
                || self.trust_roots[..index]
                    .iter()
                    .any(|previous| previous.key_id == root.key_id)
            {
                return Err(DriverActivationError::InvalidPolicy);
            }
        }
        for (index, pin) in self.package_pins.iter().enumerate() {
            if pin.driver_id.is_empty()
                || pin.source_revision.is_empty()
                || pin.trust_root_id.is_empty()
                || pin.profile_schema.minimum > pin.profile_schema.maximum
                || pin.firmware_compatibility.minimum > pin.firmware_compatibility.maximum
                || pin.toolchain_compatibility.minimum > pin.toolchain_compatibility.maximum
                || self.package_pins[..index].iter().any(|previous| {
                    previous.driver_id == pin.driver_id && previous.version == pin.version
                })
            {
                return Err(DriverActivationError::InvalidPolicy);
            }
        }
        for (index, floor) in self.version_floors.iter().enumerate() {
            if floor.driver_id.is_empty()
                || self.version_floors[..index]
                    .iter()
                    .any(|previous| previous.driver_id == floor.driver_id)
            {
                return Err(DriverActivationError::InvalidPolicy);
            }
        }
        Ok(())
    }

    /// Admit one exact package only when every trust, hash, version, and
    /// dependency condition matches. This returns metadata approval only;
    /// it never loads or executes driver code.
    pub fn evaluate(
        &self,
        request: &DriverActivationRequest<'_>,
    ) -> Result<&'a DriverPackagePin, DriverActivationError> {
        self.validate()?;

        match request.signature_status {
            SignatureStatus::Verified => {}
            SignatureStatus::Invalid => return Err(DriverActivationError::InvalidSignature),
            SignatureStatus::Unavailable => {
                return Err(DriverActivationError::SignatureUnavailable)
            }
        }

        let root = self
            .trust_roots
            .iter()
            .find(|root| root.key_id == request.trust_root_id)
            .ok_or(DriverActivationError::UntrustedRoot)?;
        if !root.active || root.public_key_fingerprint != *request.trust_root_fingerprint {
            return Err(DriverActivationError::UntrustedRoot);
        }

        let pin = self
            .package_pins
            .iter()
            .find(|pin| pin.driver_id == request.driver_id && pin.version == request.version)
            .ok_or_else(|| {
                if self
                    .package_pins
                    .iter()
                    .any(|pin| pin.driver_id == request.driver_id)
                {
                    DriverActivationError::VersionNotPinned
                } else {
                    DriverActivationError::DriverNotAllowlisted
                }
            })?;

        if let Some(floor) = self
            .version_floors
            .iter()
            .find(|floor| floor.driver_id == request.driver_id)
        {
            if request.version < floor.minimum {
                return Err(DriverActivationError::DowngradeRejected);
            }
        }
        if request.package_sha256 != &pin.package_sha256 {
            return Err(DriverActivationError::PackageHashMismatch);
        }
        if request.source_revision != pin.source_revision {
            return Err(DriverActivationError::SourceRevisionMismatch);
        }
        if request.trust_root_id != pin.trust_root_id {
            return Err(DriverActivationError::UntrustedRoot);
        }
        if !pin
            .profile_schema
            .contains(DriverVersion::new(request.profile_schema_version, 0, 0))
        {
            return Err(DriverActivationError::ProfileSchemaIncompatible);
        }
        if !pin
            .firmware_compatibility
            .contains(request.firmware_version)
        {
            return Err(DriverActivationError::FirmwareIncompatible);
        }
        if !pin
            .toolchain_compatibility
            .contains(request.toolchain_version)
        {
            return Err(DriverActivationError::ToolchainIncompatible);
        }
        if request.dependencies != pin.dependencies {
            return Err(DriverActivationError::DependencyMismatch);
        }
        Ok(pin)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ROOT_FINGERPRINT: [u8; 32] = [7; 32];
    const PACKAGE_HASH: [u8; 32] = [9; 32];
    const ROOTS: [DriverTrustRoot; 1] = [DriverTrustRoot {
        key_id: "test-root",
        public_key_fingerprint: ROOT_FINGERPRINT,
        active: true,
    }];
    const PINS: [DriverPackagePin; 1] = [DriverPackagePin {
        driver_id: "example.vendor.ppg",
        version: DriverVersion::new(1, 2, 0),
        source_revision: "0123456789abcdef",
        package_sha256: PACKAGE_HASH,
        trust_root_id: "test-root",
        profile_schema: VersionRange {
            minimum: DriverVersion::new(1, 0, 0),
            maximum: DriverVersion::new(1, 0, 0),
        },
        firmware_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 0, 0),
            maximum: DriverVersion::new(1, 5, 0),
        },
        toolchain_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 83, 0),
            maximum: DriverVersion::new(1, 89, 0),
        },
        dependencies: &[],
    }];
    const FLOORS: [DriverVersionFloor; 1] = [DriverVersionFloor {
        driver_id: "example.vendor.ppg",
        minimum: DriverVersion::new(1, 2, 0),
    }];

    fn request() -> DriverActivationRequest<'static> {
        DriverActivationRequest {
            driver_id: "example.vendor.ppg",
            version: DriverVersion::new(1, 2, 0),
            source_revision: "0123456789abcdef",
            package_sha256: &PACKAGE_HASH,
            trust_root_id: "test-root",
            trust_root_fingerprint: &ROOT_FINGERPRINT,
            signature_status: SignatureStatus::Verified,
            profile_schema_version: 1,
            firmware_version: DriverVersion::new(1, 3, 0),
            toolchain_version: DriverVersion::new(1, 88, 0),
            dependencies: &[],
        }
    }

    fn policy() -> DriverActivationPolicy<'static> {
        DriverActivationPolicy::new(&ROOTS, &PINS, &FLOORS)
    }

    #[test]
    fn exact_trusted_package_is_admitted_without_loading_code() {
        assert_eq!(policy().evaluate(&request()), Ok(&PINS[0]));
    }

    #[test]
    fn untrusted_or_unavailable_signatures_fail_closed() {
        let invalid = DriverActivationRequest {
            signature_status: SignatureStatus::Invalid,
            ..request()
        };
        assert_eq!(
            policy().evaluate(&invalid),
            Err(DriverActivationError::InvalidSignature)
        );
        let unavailable = DriverActivationRequest {
            signature_status: SignatureStatus::Unavailable,
            ..request()
        };
        assert_eq!(
            policy().evaluate(&unavailable),
            Err(DriverActivationError::SignatureUnavailable)
        );
    }

    #[test]
    fn unknown_or_revoked_trust_roots_fail_closed() {
        let unknown = DriverActivationRequest {
            trust_root_id: "unknown-root",
            ..request()
        };
        assert_eq!(
            policy().evaluate(&unknown),
            Err(DriverActivationError::UntrustedRoot)
        );
        let revoked_roots = [DriverTrustRoot {
            active: false,
            ..ROOTS[0]
        }];
        assert_eq!(
            DriverActivationPolicy::new(&revoked_roots, &PINS, &FLOORS).evaluate(&request()),
            Err(DriverActivationError::UntrustedRoot)
        );
    }

    #[test]
    fn package_hash_and_source_revision_are_exactly_pinned() {
        let hash = [8; 32];
        let bad_hash = DriverActivationRequest {
            package_sha256: &hash,
            ..request()
        };
        assert_eq!(
            policy().evaluate(&bad_hash),
            Err(DriverActivationError::PackageHashMismatch)
        );
        let bad_revision = DriverActivationRequest {
            source_revision: "latest",
            ..request()
        };
        assert_eq!(
            policy().evaluate(&bad_revision),
            Err(DriverActivationError::SourceRevisionMismatch)
        );
    }

    #[test]
    fn downgrade_and_unpinned_versions_are_rejected() {
        let old_version = DriverActivationRequest {
            version: DriverVersion::new(1, 1, 0),
            ..request()
        };
        assert_eq!(
            policy().evaluate(&old_version),
            Err(DriverActivationError::VersionNotPinned)
        );
        let old_pin = [DriverPackagePin {
            version: DriverVersion::new(1, 1, 0),
            ..PINS[0]
        }];
        let downgrade = DriverActivationRequest {
            version: DriverVersion::new(1, 1, 0),
            ..request()
        };
        assert_eq!(
            DriverActivationPolicy::new(&ROOTS, &old_pin, &FLOORS).evaluate(&downgrade),
            Err(DriverActivationError::DowngradeRejected)
        );
    }

    #[test]
    fn compatibility_and_dependency_mismatches_are_rejected() {
        let wrong_firmware = DriverActivationRequest {
            firmware_version: DriverVersion::new(2, 0, 0),
            ..request()
        };
        assert_eq!(
            policy().evaluate(&wrong_firmware),
            Err(DriverActivationError::FirmwareIncompatible)
        );
        let wrong_toolchain = DriverActivationRequest {
            toolchain_version: DriverVersion::new(1, 90, 0),
            ..request()
        };
        assert_eq!(
            policy().evaluate(&wrong_toolchain),
            Err(DriverActivationError::ToolchainIncompatible)
        );
        let dependency = [DriverDependency {
            driver_id: "example.vendor.bus",
            version: DriverVersion::new(1, 0, 0),
        }];
        let wrong_dependencies = DriverActivationRequest {
            dependencies: &dependency,
            ..request()
        };
        assert_eq!(
            policy().evaluate(&wrong_dependencies),
            Err(DriverActivationError::DependencyMismatch)
        );
    }
}
