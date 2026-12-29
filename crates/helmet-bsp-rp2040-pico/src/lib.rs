#![cfg_attr(not(test), no_std)]
//! Compile-only BSP contract for the Raspberry Pi Pico family (RP2040).
//!
//! The descriptor is based on public board and SoC documentation. It does not
//! identify a physical unit, install sensors, initialize hardware on the host,
//! or claim that a UF2 image has been flashed or accepted by physical HIL.

use helmet_bsp_contract::{
    BspBuildMetadata, BspBuildProfile, BspContract, BspContractError,
    BspDescriptor, BspEvidenceLevel, BspInitializationReport,
    BspInitializationState, BspPhysicalStatus, BspSupportMaturity, SecureBootDescriptor,
};
use helmet_hal::platform::{
    validate_profile, CapabilitySet, ComponentIdentity, HardwareProfile,
    PlatformCapability, ProfileRequirements, ProfileValidationError,
    HARDWARE_PROFILE_SCHEMA_VERSION,
};

/// Stable profile ID used by downstream firmware tooling.
pub const PROFILE_ID: &str = "rp2040-pico-compile-only";

/// Build maturity remains unverified until the exact-head target build passes.
pub const SUPPORT_MATURITY: BspSupportMaturity = BspSupportMaturity::Unverified;

/// A physical Pico board and its silkscreen revision have not been inspected.
pub const PHYSICAL_STATUS: BspPhysicalStatus = BspPhysicalStatus::Unverified;

/// Secure-boot status; no physical root-of-trust evidence is claimed.
pub const SECURE_BOOT: SecureBootDescriptor = SecureBootDescriptor::unsupported();

/// Facilities documented for the RP2040/Pico reference design.
/// These are compile-time capabilities, not proof of runtime behavior.
pub const BOARD_CAPABILITIES: CapabilitySet = CapabilitySet::EMPTY
    .with(PlatformCapability::Spi)
    .with(PlatformCapability::I2c)
    .with(PlatformCapability::Uart)
    .with(PlatformCapability::GpioInput)
    .with(PlatformCapability::GpioOutput)
    .with(PlatformCapability::TimerCapture)
    .with(PlatformCapability::TimerOutput)
    .with(PlatformCapability::Dma)
    .with(PlatformCapability::Watchdog)
    .with(PlatformCapability::Adc)
    .with(PlatformCapability::Pwm)
    .with(PlatformCapability::Usb)
    .with(PlatformCapability::Interrupt)
    .with(PlatformCapability::MonotonicClock);

/// Vendor-neutral hardware profile. No installed sensors are declared.
pub const PROFILE: HardwareProfile<'static> = HardwareProfile {
    schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
    profile_id: PROFILE_ID,
    board: ComponentIdentity {
        vendor: "Raspberry Pi",
        model: "Pico",
        revision: None,
    },
    processor: ComponentIdentity {
        vendor: "Raspberry Pi",
        model: "RP2040",
        revision: None,
    },
    capabilities: BOARD_CAPABILITIES,
    devices: &[],
};

/// Minimum compile-time facilities exercised by the no-sensor example.
pub const REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
    platform_capabilities: CapabilitySet::EMPTY
        .with(PlatformCapability::GpioOutput)
        .with(PlatformCapability::MonotonicClock),
    device_roles: &[],
};

/// Build provenance. The all-zero revision is a local, unprovenanced fallback.
pub const BUILD_METADATA: BspBuildMetadata<'static> = BspBuildMetadata {
    schema_version: 1,
    target_triple: "thumbv6m-none-eabi",
    rust_toolchain: "1.88.0",
    source_revision: match option_env!("GIT_COMMIT_SHA") {
        Some(value) => value,
        None => "0000000000000000000000000000000000000000",
    },
    build_profile: BspBuildProfile::Release,
    evidence_level: BspEvidenceLevel::None,
    features: &[
        "rp2040",
        "rt",
        "platform-cortex-m",
        "executor-thread",
        "boot2-w25q080",
        "time-driver",
        "critical-section-impl",
        "defmt",
    ],
};

/// Descriptor deliberately makes no target-build or physical-support claim yet.
pub const DESCRIPTOR: BspDescriptor<'static> = BspDescriptor {
    hardware_profile: PROFILE,
    build_metadata: BUILD_METADATA,
    support_maturity: SUPPORT_MATURITY,
    physical_status: PHYSICAL_STATUS,
    secure_boot: SECURE_BOOT,
};

/// Stateless host-testable BSP contract implementation.
#[derive(Clone, Copy, Debug, Default)]
pub struct Rp2040PicoBsp;

impl BspContract for Rp2040PicoBsp {
    fn descriptor(&self) -> &BspDescriptor<'_> {
        &DESCRIPTOR
    }

    fn initialize(
        &mut self,
        requirements: &ProfileRequirements<'_>,
    ) -> Result<BspInitializationReport<'_>, BspContractError> {
        DESCRIPTOR.validate(requirements)?;
        let report = BspInitializationReport {
            state: BspInitializationState::NotAttempted,
            evidence_level: BspEvidenceLevel::None,
            available_capabilities: CapabilitySet::EMPTY,
            initialized_roles: &[],
            unavailable_roles: &[],
        };
        report.validate_for(requirements)?;
        Ok(report)
    }
}

/// Validate the declarative board profile without probing physical hardware.
pub fn validate_compile_profile() -> Result<(), ProfileValidationError> {
    validate_profile(&PROFILE, &REQUIREMENTS)
}

/// Target-only aliases keep Embassy pin types inside this BSP.
#[cfg(all(target_arch = "arm", feature = "rp2040"))]
pub mod target {
    /// Raspberry Pi Pico onboard LED connected to GPIO25.
    pub type OnboardLedPin = embassy_rp::peripherals::PIN_25;
}

#[cfg(all(test, not(target_arch = "arm")))]
mod tests {
    use super::*;

    #[test]
    fn board_and_processor_identity_are_explicit_without_physical_revision_claim() {
        assert_eq!(PROFILE.board.vendor, "Raspberry Pi");
        assert_eq!(PROFILE.board.model, "Pico");
        assert!(PROFILE.board.revision.is_none());
        assert_eq!(PROFILE.processor.model, "RP2040");
        assert!(PROFILE.devices.is_empty());
        assert_eq!(PHYSICAL_STATUS, BspPhysicalStatus::Unverified);
        assert_eq!(SUPPORT_MATURITY, BspSupportMaturity::Unverified);
    }

    #[test]
    fn compile_profile_uses_shared_fail_closed_validation() {
        assert_eq!(validate_compile_profile(), Ok(()));
        assert_eq!(DESCRIPTOR.validate(&REQUIREMENTS), Ok(()));
    }

    #[test]
    fn host_initializer_never_promotes_compile_metadata_to_runtime_ready() {
        let mut bsp = Rp2040PicoBsp;
        let report = bsp.initialize(&REQUIREMENTS).expect("valid compile-only report");
        assert_eq!(report.state, BspInitializationState::NotAttempted);
        assert_eq!(report.evidence_level, BspEvidenceLevel::None);
        assert!(report.initialized_roles.is_empty());
        assert!(report.unavailable_roles.is_empty());
    }

    #[test]
    fn uninstalled_sensor_roles_fail_closed() {
        let requirements = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY,
            device_roles: &["imu"],
        };
        assert_eq!(
            validate_profile(&PROFILE, &requirements),
            Err(ProfileValidationError::MissingRequiredDeviceRole)
        );
    }

    #[test]
    fn unknown_capability_bits_are_rejected() {
        assert!(CapabilitySet::from_bits(1 << 31).is_none());
    }

    #[test]
    fn target_toolchain_and_source_revision_are_pinned() {
        assert_eq!(BUILD_METADATA.target_triple, "thumbv6m-none-eabi");
        assert_eq!(BUILD_METADATA.rust_toolchain, "1.88.0");
        assert_eq!(BUILD_METADATA.source_revision.len(), 40);
        assert!(BUILD_METADATA.source_revision.bytes().all(|byte| byte.is_ascii_hexdigit()));
    }
}
