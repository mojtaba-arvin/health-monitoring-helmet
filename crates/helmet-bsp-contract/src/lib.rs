#![no_std]
//! Vendor-neutral board-support contracts for capability validation,
//! initialization reporting, build provenance, and evidence boundaries.
//!
//! This crate defines interfaces and validation only. It does not probe
//! hardware, initialize peripherals, or claim runtime/physical acceptance.

use helmet_hal::platform::{
    validate_profile, CapabilitySet, HardwareProfile, ProfileRequirements, ProfileValidationError,
};

/// Schema version for BSP build metadata.
pub const BSP_BUILD_METADATA_SCHEMA_VERSION: u16 = 1;

/// Evidence actually produced by a BSP validation or execution workflow.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BspEvidenceLevel {
    /// No build or execution evidence has been produced.
    None,
    /// The declared target compiles; no target runtime is implied.
    CompileOnly,
    /// Host-side tests passed; no target runtime is implied.
    HostTest,
    /// Code executed on the declared target; physical HIL is not implied.
    TargetRuntime,
    /// Physical hardware-in-the-loop evidence was captured for the declared assembly.
    PhysicalHil,
}

/// Maturity claim made by a board-support package.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BspSupportMaturity {
    /// No verified support claim.
    Unverified,
    /// Target compilation has been verified.
    TargetBuildVerified,
    /// Runtime behavior on the declared target has been verified.
    RuntimeVerified,
    /// The declared physical assembly passed its HIL acceptance protocol.
    PhysicalHilVerified,
}

impl BspSupportMaturity {
    const fn supported_by(self, evidence: BspEvidenceLevel) -> bool {
        match self {
            Self::Unverified => true,
            Self::TargetBuildVerified => matches!(
                evidence,
                BspEvidenceLevel::CompileOnly
                    | BspEvidenceLevel::TargetRuntime
                    | BspEvidenceLevel::PhysicalHil
            ),
            Self::RuntimeVerified => matches!(
                evidence,
                BspEvidenceLevel::TargetRuntime | BspEvidenceLevel::PhysicalHil
            ),
            Self::PhysicalHilVerified => matches!(evidence, BspEvidenceLevel::PhysicalHil),
        }
    }
}

/// Physical assembly status, kept separate from software build evidence.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BspPhysicalStatus {
    /// No physical assembly claim is made.
    Unverified,
    /// A board identity has been recorded, but assembly is not verified.
    Identified,
    /// Assembly/build records exist; HIL acceptance is not established.
    Assembled,
    /// The exact assembly passed its declared HIL protocol.
    HilVerified,
}

/// Build profile used for the pinned BSP artifact.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BspBuildProfile {
    /// Development/debug build.
    Debug,
    /// Optimized release build.
    Release,
}

/// Immutable provenance for a BSP build.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct BspBuildMetadata<'a> {
    /// Metadata schema version.
    pub schema_version: u16,
    /// Exact Rust target triple, e.g. `thumbv7em-none-eabihf`.
    pub target_triple: &'a str,
    /// Exact Rust toolchain identifier used for the build.
    pub rust_toolchain: &'a str,
    /// Full 40-character Git source revision.
    pub source_revision: &'a str,
    /// Cargo build profile.
    pub build_profile: BspBuildProfile,
    /// Highest evidence level actually produced by this build workflow.
    pub evidence_level: BspEvidenceLevel,
    /// Explicit Cargo feature names enabled for this artifact.
    pub features: &'a [&'a str],
}

impl BspBuildMetadata<'_> {
    /// Validate pinned target, toolchain, source revision, and feature metadata.
    pub fn validate(&self) -> Result<(), BspContractError> {
        if self.schema_version != BSP_BUILD_METADATA_SCHEMA_VERSION {
            return Err(BspContractError::UnsupportedMetadataSchema);
        }
        if !is_non_empty_token(self.target_triple) {
            return Err(BspContractError::MissingTargetTriple);
        }
        if !is_non_empty_token(self.rust_toolchain) {
            return Err(BspContractError::MissingRustToolchain);
        }
        if self.source_revision.len() != 40
            || !self
                .source_revision
                .bytes()
                .all(|byte| byte.is_ascii_hexdigit())
        {
            return Err(BspContractError::InvalidSourceRevision);
        }
        for (index, feature) in self.features.iter().enumerate() {
            if !is_non_empty_token(feature) {
                return Err(BspContractError::InvalidFeature);
            }
            if self.features[..index]
                .iter()
                .any(|previous| previous == feature)
            {
                return Err(BspContractError::DuplicateFeature);
            }
        }
        Ok(())
    }
}

fn is_non_empty_token(value: &str) -> bool {
    !value.is_empty() && !value.chars().any(char::is_whitespace)
}

/// Secure-boot capability reported by a board-support package.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SecureBootStatus {
    /// A target boot chain is verified with an external trust anchor and rollback protection.
    Supported,
    /// The hardware has no supported immutable secure-boot root in this product profile.
    Unsupported,
    /// The silicon may support a boot chain, but target enforcement is not evidenced.
    Unverified,
}

/// Strongest evidence actually available for a board's secure-boot claim.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum SecureBootEvidenceLevel {
    /// No secure-boot evidence is recorded.
    None,
    /// Host-side policy tests only; this never proves target enforcement.
    HostPolicy,
    /// Exact-target runtime evidence exists.
    TargetRuntime,
    /// Physical hardware-in-the-loop evidence exists.
    PhysicalHil,
}

/// Board-specific secure-boot capability and evidence declaration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SecureBootDescriptor {
    /// Whether this board has a supported, unsupported, or unverified boot chain.
    pub status: SecureBootStatus,
    /// Evidence level supporting the declaration.
    pub evidence_level: SecureBootEvidenceLevel,
    /// Exact bootloader identity when known; absent means no verified bootloader claim.
    pub bootloader: Option<&'static str>,
    /// External public-key trust-anchor reference; never a private key or repository secret.
    pub trust_anchor_ref: Option<&'static str>,
    /// Whether monotonic version/rollback enforcement is proven on this target.
    pub rollback_protection: bool,
}

impl SecureBootDescriptor {
    /// Conservative declaration for targets without target-level secure-boot evidence.
    pub const fn unverified() -> Self {
        Self {
            status: SecureBootStatus::Unverified,
            evidence_level: SecureBootEvidenceLevel::None,
            bootloader: None,
            trust_anchor_ref: None,
            rollback_protection: false,
        }
    }

    /// Declaration for hardware without a supported immutable secure-boot root.
    pub const fn unsupported() -> Self {
        Self {
            status: SecureBootStatus::Unsupported,
            evidence_level: SecureBootEvidenceLevel::None,
            bootloader: None,
            trust_anchor_ref: None,
            rollback_protection: false,
        }
    }

    /// Whether this descriptor is strong enough to claim secure boot is enabled.
    pub fn is_enabled(&self) -> bool {
        self.status == SecureBootStatus::Supported
            && self.evidence_level >= SecureBootEvidenceLevel::TargetRuntime
            && self
                .bootloader
                .is_some_and(|value| !value.trim().is_empty())
            && self.trust_anchor_ref.is_some_and(is_external_trust_anchor)
            && self.rollback_protection
    }

    /// Reject unsupported or evidence-inflated secure-boot declarations.
    pub fn validate(&self) -> Result<(), BspContractError> {
        let valid = match self.status {
            SecureBootStatus::Supported => self.is_enabled(),
            SecureBootStatus::Unsupported => {
                self.evidence_level == SecureBootEvidenceLevel::None
                    && self.bootloader.is_none()
                    && self.trust_anchor_ref.is_none()
                    && !self.rollback_protection
            }
            SecureBootStatus::Unverified => {
                self.evidence_level <= SecureBootEvidenceLevel::HostPolicy
                    && self.trust_anchor_ref.is_none()
                    && !self.rollback_protection
            }
        };
        if valid {
            Ok(())
        } else {
            Err(BspContractError::InvalidSecureBootDescriptor)
        }
    }
}

fn is_external_trust_anchor(value: &str) -> bool {
    ["pkcs11:", "hsm://", "kms://", "secure-element://"]
        .iter()
        .any(|prefix| {
            value.strip_prefix(prefix).is_some_and(|reference| {
                !reference.is_empty() && !reference.chars().any(char::is_whitespace)
            })
        })
}

/// Validated hardware profile plus build and physical-evidence provenance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct BspDescriptor<'a> {
    /// Vendor-neutral HAL hardware profile.
    pub hardware_profile: HardwareProfile<'a>,
    /// Pinned build provenance.
    pub build_metadata: BspBuildMetadata<'a>,
    /// Maturity claim made by this BSP.
    pub support_maturity: BspSupportMaturity,
    /// Physical assembly status, independent of compilation.
    pub physical_status: BspPhysicalStatus,
    /// Secure-boot capability and evidence; host tests never imply hardware enforcement.
    pub secure_boot: SecureBootDescriptor,
}

impl BspDescriptor<'_> {
    /// Validate hardware requirements and reject unsupported evidence promotion.
    pub fn validate(&self, requirements: &ProfileRequirements<'_>) -> Result<(), BspContractError> {
        validate_profile(&self.hardware_profile, requirements)
            .map_err(BspContractError::ProfileValidation)?;
        self.build_metadata.validate()?;
        self.secure_boot.validate()?;
        if !self
            .support_maturity
            .supported_by(self.build_metadata.evidence_level)
        {
            return Err(BspContractError::EvidenceMismatch);
        }
        if self.physical_status == BspPhysicalStatus::HilVerified
            && self.build_metadata.evidence_level != BspEvidenceLevel::PhysicalHil
        {
            return Err(BspContractError::PhysicalEvidenceMismatch);
        }
        if self.support_maturity == BspSupportMaturity::PhysicalHilVerified
            && self.physical_status != BspPhysicalStatus::HilVerified
        {
            return Err(BspContractError::PhysicalEvidenceMismatch);
        }
        Ok(())
    }
}

/// Lifecycle state returned by a BSP initialization implementation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BspInitializationState {
    /// Initialization has not been attempted; compile-only evidence stays here.
    NotAttempted,
    /// All requested capabilities and roles initialized successfully.
    Ready,
    /// Runtime initialization completed with one or more unavailable roles.
    Degraded,
    /// The BSP cannot satisfy the requested initialization.
    Unavailable,
    /// Initialization was attempted and failed.
    Failed,
}

/// Runtime/compile evidence returned by a BSP initializer.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct BspInitializationReport<'a> {
    /// Initialization outcome.
    pub state: BspInitializationState,
    /// Evidence level supporting this report.
    pub evidence_level: BspEvidenceLevel,
    /// Capabilities actually available after initialization.
    pub available_capabilities: CapabilitySet,
    /// Device roles initialized by the BSP.
    pub initialized_roles: &'a [&'a str],
    /// Device roles known to be unavailable.
    pub unavailable_roles: &'a [&'a str],
}

impl BspInitializationReport<'_> {
    /// Check that a report does not overstate compile/runtime evidence or readiness.
    pub fn validate_for(
        &self,
        requirements: &ProfileRequirements<'_>,
    ) -> Result<(), BspContractError> {
        if self.evidence_level == BspEvidenceLevel::CompileOnly
            && (self.state != BspInitializationState::NotAttempted
                || !self.initialized_roles.is_empty())
        {
            return Err(BspContractError::InitializationEvidenceMismatch);
        }
        if self.state == BspInitializationState::NotAttempted && !self.initialized_roles.is_empty()
        {
            return Err(BspContractError::InvalidInitializationState);
        }
        for (index, role) in self.initialized_roles.iter().enumerate() {
            if self.initialized_roles[..index].contains(role)
                || self.unavailable_roles.contains(role)
            {
                return Err(BspContractError::InvalidInitializationState);
            }
        }
        for (index, role) in self.unavailable_roles.iter().enumerate() {
            if self.unavailable_roles[..index].contains(role)
                || self.initialized_roles.contains(role)
            {
                return Err(BspContractError::InvalidInitializationState);
            }
        }
        if self.state == BspInitializationState::Ready {
            if !matches!(
                self.evidence_level,
                BspEvidenceLevel::TargetRuntime | BspEvidenceLevel::PhysicalHil
            ) {
                return Err(BspContractError::InitializationEvidenceMismatch);
            }
            if !self
                .available_capabilities
                .contains(requirements.platform_capabilities)
            {
                return Err(BspContractError::MissingRequiredCapability);
            }
            if !self.unavailable_roles.is_empty() {
                return Err(BspContractError::InvalidInitializationState);
            }
            for required_role in requirements.device_roles {
                if !self.initialized_roles.contains(required_role) {
                    return Err(BspContractError::MissingRequiredRole);
                }
            }
        }
        if self.state == BspInitializationState::Degraded
            && !matches!(
                self.evidence_level,
                BspEvidenceLevel::TargetRuntime | BspEvidenceLevel::PhysicalHil
            )
        {
            return Err(BspContractError::InitializationEvidenceMismatch);
        }
        Ok(())
    }
}

/// Errors from BSP metadata, capability, and initialization validation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BspContractError {
    /// Build metadata schema is unsupported.
    UnsupportedMetadataSchema,
    /// Target triple is absent or malformed.
    MissingTargetTriple,
    /// Rust toolchain identifier is absent or malformed.
    MissingRustToolchain,
    /// Source revision is not a full Git SHA.
    InvalidSourceRevision,
    /// A feature name is empty or contains whitespace.
    InvalidFeature,
    /// A feature name is duplicated.
    DuplicateFeature,
    /// Support maturity exceeds the declared build evidence.
    EvidenceMismatch,
    /// Physical HIL status is not backed by physical HIL evidence.
    PhysicalEvidenceMismatch,
    /// Secure-boot status, evidence, trust anchor, or rollback claim is inconsistent.
    InvalidSecureBootDescriptor,
    /// Compile-only evidence was promoted to runtime initialization.
    InitializationEvidenceMismatch,
    /// Required capability is absent from an initialization report.
    MissingRequiredCapability,
    /// Required device role was not initialized.
    MissingRequiredRole,
    /// Initialization state and role lists are inconsistent.
    InvalidInitializationState,
    /// The underlying HAL hardware profile failed validation.
    ProfileValidation(ProfileValidationError),
}

/// Common interface implemented by concrete board-support packages.
pub trait BspContract {
    /// Return the immutable board/build descriptor published by this BSP.
    fn descriptor(&self) -> &BspDescriptor<'_>;

    /// Initialize requested capabilities and return an evidence-labelled report.
    ///
    /// Implementations must not return `Ready` from compile-only or host-test evidence.
    fn initialize(
        &mut self,
        requirements: &ProfileRequirements<'_>,
    ) -> Result<BspInitializationReport<'_>, BspContractError>;
}

#[cfg(test)]
mod tests {
    use super::*;
    use helmet_hal::platform::{
        ComponentIdentity, DeviceDescriptor, PlatformCapability, HARDWARE_PROFILE_SCHEMA_VERSION,
    };

    const DEVICE: DeviceDescriptor<'static> = DeviceDescriptor {
        instance_id: "sensor-primary",
        role: "ppg",
        identity: ComponentIdentity {
            vendor: "Open Sensor Project",
            model: "Reference PPG",
            revision: None,
        },
        driver_id: "reference-ppg",
        driver_version: "0.1.0",
        required_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::I2c),
    };
    const DEVICES: &[DeviceDescriptor<'static>] = &[DEVICE];
    const PROFILE: HardwareProfile<'static> = HardwareProfile {
        schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
        profile_id: "generic-reference",
        board: ComponentIdentity {
            vendor: "Open Hardware Project",
            model: "Unselected Carrier",
            revision: None,
        },
        processor: ComponentIdentity {
            vendor: "Generic Processor",
            model: "Unselected MCU",
            revision: None,
        },
        capabilities: CapabilitySet::EMPTY
            .with(PlatformCapability::I2c)
            .with(PlatformCapability::GpioInput),
        devices: DEVICES,
    };
    const ROLES: &[&str] = &["ppg"];
    const REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
        platform_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::I2c),
        device_roles: ROLES,
    };
    const FEATURES: &[&str] = &["i2c", "gpio"];
    const SOURCE_REVISION: &str = "0123456789abcdef0123456789abcdef01234567";

    fn metadata(evidence_level: BspEvidenceLevel) -> BspBuildMetadata<'static> {
        BspBuildMetadata {
            schema_version: BSP_BUILD_METADATA_SCHEMA_VERSION,
            target_triple: "thumbv7em-none-eabihf",
            rust_toolchain: "1.83.0",
            source_revision: SOURCE_REVISION,
            build_profile: BspBuildProfile::Release,
            evidence_level,
            features: FEATURES,
        }
    }

    fn descriptor(
        evidence_level: BspEvidenceLevel,
        support_maturity: BspSupportMaturity,
        physical_status: BspPhysicalStatus,
    ) -> BspDescriptor<'static> {
        BspDescriptor {
            hardware_profile: PROFILE,
            build_metadata: metadata(evidence_level),
            support_maturity,
            physical_status,
            secure_boot: SecureBootDescriptor::unverified(),
        }
    }

    #[test]
    fn secure_boot_requires_target_evidence_external_anchor_and_rollback_protection() {
        let supported = SecureBootDescriptor {
            status: SecureBootStatus::Supported,
            evidence_level: SecureBootEvidenceLevel::TargetRuntime,
            bootloader: Some("mcuboot-2.1.0"),
            trust_anchor_ref: Some("pkcs11:token=helmet;object=boot-root"),
            rollback_protection: true,
        };
        assert_eq!(supported.validate(), Ok(()));
        assert!(supported.is_enabled());
        assert_eq!(SecureBootDescriptor::unverified().validate(), Ok(()));
        assert_eq!(SecureBootDescriptor::unsupported().validate(), Ok(()));
        assert!(!SecureBootDescriptor::unverified().is_enabled());
        assert!(!SecureBootDescriptor::unsupported().is_enabled());
    }

    #[test]
    fn secure_boot_rejects_host_only_and_repository_local_trust_anchors() {
        let host_only = SecureBootDescriptor {
            status: SecureBootStatus::Supported,
            evidence_level: SecureBootEvidenceLevel::HostPolicy,
            bootloader: Some("mcuboot-2.1.0"),
            trust_anchor_ref: Some("hsm://tenant/boot-root"),
            rollback_protection: true,
        };
        let repository_secret = SecureBootDescriptor {
            status: SecureBootStatus::Supported,
            evidence_level: SecureBootEvidenceLevel::TargetRuntime,
            bootloader: Some("mcuboot-2.1.0"),
            trust_anchor_ref: Some("repo://secrets/boot-key"),
            rollback_protection: true,
        };
        let empty_anchor = SecureBootDescriptor {
            status: SecureBootStatus::Supported,
            evidence_level: SecureBootEvidenceLevel::TargetRuntime,
            bootloader: Some("mcuboot-2.1.0"),
            trust_anchor_ref: Some("pkcs11:"),
            rollback_protection: true,
        };
        let whitespace_anchor = SecureBootDescriptor {
            status: SecureBootStatus::Supported,
            evidence_level: SecureBootEvidenceLevel::TargetRuntime,
            bootloader: Some("mcuboot-2.1.0"),
            trust_anchor_ref: Some("hsm://   "),
            rollback_protection: true,
        };
        let inflated_unverified = SecureBootDescriptor {
            status: SecureBootStatus::Unverified,
            evidence_level: SecureBootEvidenceLevel::PhysicalHil,
            bootloader: None,
            trust_anchor_ref: None,
            rollback_protection: false,
        };
        assert_eq!(
            host_only.validate(),
            Err(BspContractError::InvalidSecureBootDescriptor)
        );
        assert_eq!(
            repository_secret.validate(),
            Err(BspContractError::InvalidSecureBootDescriptor)
        );
        assert_eq!(
            empty_anchor.validate(),
            Err(BspContractError::InvalidSecureBootDescriptor)
        );
        assert_eq!(
            whitespace_anchor.validate(),
            Err(BspContractError::InvalidSecureBootDescriptor)
        );
        assert_eq!(
            inflated_unverified.validate(),
            Err(BspContractError::InvalidSecureBootDescriptor)
        );
    }

    #[test]
    fn vendor_neutral_contract_reuses_hal_capability_profile() {
        let candidate = descriptor(
            BspEvidenceLevel::CompileOnly,
            BspSupportMaturity::TargetBuildVerified,
            BspPhysicalStatus::Unverified,
        );
        assert_eq!(candidate.validate(&REQUIREMENTS), Ok(()));
        assert!(CapabilitySet::from_bits(1 << 31).is_none());
    }

    #[test]
    fn unknown_board_or_peripheral_capability_fails_closed() {
        let unknown_board = HardwareProfile {
            board: ComponentIdentity {
                vendor: "",
                model: "Unknown",
                revision: None,
            },
            ..PROFILE
        };
        assert_eq!(
            validate_profile(&unknown_board, &REQUIREMENTS),
            Err(ProfileValidationError::InvalidPlatformIdentity)
        );

        let missing_capability = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::BleRadio),
            ..REQUIREMENTS
        };
        assert_eq!(
            validate_profile(&PROFILE, &missing_capability),
            Err(ProfileValidationError::MissingRequiredPlatformCapability)
        );
        assert!(CapabilitySet::from_bits(1 << 31).is_none());
    }

    #[test]
    fn build_metadata_pins_target_toolchain_and_source_revision() {
        assert_eq!(metadata(BspEvidenceLevel::CompileOnly).validate(), Ok(()));

        let invalid_revision = BspBuildMetadata {
            source_revision: "deadbeef",
            ..metadata(BspEvidenceLevel::CompileOnly)
        };
        assert_eq!(
            invalid_revision.validate(),
            Err(BspContractError::InvalidSourceRevision)
        );

        let missing_target = BspBuildMetadata {
            target_triple: "",
            ..metadata(BspEvidenceLevel::CompileOnly)
        };
        assert_eq!(
            missing_target.validate(),
            Err(BspContractError::MissingTargetTriple)
        );

        let missing_toolchain = BspBuildMetadata {
            rust_toolchain: "",
            ..metadata(BspEvidenceLevel::CompileOnly)
        };
        assert_eq!(
            missing_toolchain.validate(),
            Err(BspContractError::MissingRustToolchain)
        );
    }

    #[test]
    fn compile_only_evidence_is_distinct_from_runtime_and_physical_evidence() {
        let runtime_claim = descriptor(
            BspEvidenceLevel::CompileOnly,
            BspSupportMaturity::RuntimeVerified,
            BspPhysicalStatus::Unverified,
        );
        assert_eq!(
            runtime_claim.validate(&REQUIREMENTS),
            Err(BspContractError::EvidenceMismatch)
        );

        let physical_claim = descriptor(
            BspEvidenceLevel::CompileOnly,
            BspSupportMaturity::PhysicalHilVerified,
            BspPhysicalStatus::HilVerified,
        );
        assert_eq!(
            physical_claim.validate(&REQUIREMENTS),
            Err(BspContractError::EvidenceMismatch)
        );

        let report = BspInitializationReport {
            state: BspInitializationState::Ready,
            evidence_level: BspEvidenceLevel::CompileOnly,
            available_capabilities: PROFILE.capabilities,
            initialized_roles: ROLES,
            unavailable_roles: &[],
        };
        assert_eq!(
            report.validate_for(&REQUIREMENTS),
            Err(BspContractError::InitializationEvidenceMismatch)
        );

        let compile_only_report = BspInitializationReport {
            state: BspInitializationState::NotAttempted,
            evidence_level: BspEvidenceLevel::CompileOnly,
            available_capabilities: CapabilitySet::EMPTY,
            initialized_roles: &[],
            unavailable_roles: &[],
        };
        assert_eq!(compile_only_report.validate_for(&REQUIREMENTS), Ok(()));
    }

    #[test]
    fn initialization_report_must_cover_required_capabilities_and_roles() {
        let missing_role = BspInitializationReport {
            state: BspInitializationState::Ready,
            evidence_level: BspEvidenceLevel::TargetRuntime,
            available_capabilities: PROFILE.capabilities,
            initialized_roles: &[],
            unavailable_roles: &[],
        };
        assert_eq!(
            missing_role.validate_for(&REQUIREMENTS),
            Err(BspContractError::MissingRequiredRole)
        );

        let ready = BspInitializationReport {
            state: BspInitializationState::Ready,
            evidence_level: BspEvidenceLevel::TargetRuntime,
            available_capabilities: PROFILE.capabilities,
            initialized_roles: ROLES,
            unavailable_roles: &[],
        };
        assert_eq!(ready.validate_for(&REQUIREMENTS), Ok(()));

        let missing_bus = BspInitializationReport {
            available_capabilities: CapabilitySet::EMPTY,
            ..ready
        };
        assert_eq!(
            missing_bus.validate_for(&REQUIREMENTS),
            Err(BspContractError::MissingRequiredCapability)
        );
    }
}
