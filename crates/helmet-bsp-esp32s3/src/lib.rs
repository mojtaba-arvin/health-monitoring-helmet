#![cfg_attr(not(test), no_std)]
//! Compile-only BSP contract for ESP32-S3-DevKitC-1 v1.1 with N8R8 module.
//!
//! The profile is based on official board/module/SoC documentation. It does
//! not identify a physical unit, install sensors, or claim RF/network or HIL
//! acceptance. Wi-Fi and Bluetooth capabilities are intentionally excluded.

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
pub const PROFILE_ID: &str = "esp32s3-devkitc1-v1_1-n8r8-compile-only";

/// Software support remains unverified until the exact-head target build passes.
pub const SUPPORT_MATURITY: BspSupportMaturity = BspSupportMaturity::Unverified;

/// A physical DevKitC-1 board and its silkscreen revision have not been inspected.
pub const PHYSICAL_STATUS: BspPhysicalStatus = BspPhysicalStatus::Unverified;

/// Secure-boot status; no physical root-of-trust evidence is claimed.
pub const SECURE_BOOT: SecureBootDescriptor = SecureBootDescriptor::unverified();

/// Documented non-radio facilities; RF/network features are deliberately excluded.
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

/// Vendor-neutral board profile. No installed sensors are declared.
pub const PROFILE: HardwareProfile<'static> = HardwareProfile {
    schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
    profile_id: PROFILE_ID,
    board: ComponentIdentity {
        vendor: "Espressif",
        model: "ESP32-S3-DevKitC-1 v1.1 / ESP32-S3-WROOM-1-N8R8",
        revision: Some("v1.1 reference selection; physical board label unverified"),
    },
    processor: ComponentIdentity {
        vendor: "Espressif",
        model: "ESP32-S3",
        revision: None,
    },
    capabilities: BOARD_CAPABILITIES,
    devices: &[],
};

/// Minimum facilities exercised by the GPIO-only no-sensor example.
pub const REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
    platform_capabilities: CapabilitySet::EMPTY
        .with(PlatformCapability::GpioOutput)
        .with(PlatformCapability::MonotonicClock),
    device_roles: &[],
};

/// Build provenance. The all-zero revision is a local, unprovenanced fallback.
pub const BUILD_METADATA: BspBuildMetadata<'static> = BspBuildMetadata {
    schema_version: 1,
    target_triple: "xtensa-esp32s3-none-elf",
    rust_toolchain: "esp-1.100.0.0",
    source_revision: match option_env!("GIT_COMMIT_SHA") {
        Some(value) => value,
        None => "0000000000000000000000000000000000000000",
    },
    build_profile: BspBuildProfile::Release,
    evidence_level: BspEvidenceLevel::None,
    features: &["esp32s3", "esp-hal-1.3.0", "esp-rtos-0.5.0", "embassy", "espup-0.19.0"],
};

/// Descriptor deliberately makes no physical-support or radio claim.
pub const DESCRIPTOR: BspDescriptor<'static> = BspDescriptor {
    hardware_profile: PROFILE,
    build_metadata: BUILD_METADATA,
    support_maturity: SUPPORT_MATURITY,
    physical_status: PHYSICAL_STATUS,
    secure_boot: SECURE_BOOT,
};

/// Stateless host-testable BSP contract implementation.
#[derive(Clone, Copy, Debug, Default)]
pub struct Esp32S3DevKitC1Bsp;

impl BspContract for Esp32S3DevKitC1Bsp {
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

/// Target-only aliases keep ESP-HAL pin types inside this BSP.
#[cfg(all(target_arch = "xtensa", feature = "esp32s3"))]
pub mod target {
    /// GPIO4 is used as a generic output by the compile-only smoke example.
    pub type GenericOutputPin<'a> = esp_hal::peripherals::GPIO4<'a>;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn board_module_and_processor_identity_are_pinned_without_physical_claim() {
        assert!(PROFILE.board.model.contains("ESP32-S3-DevKitC-1 v1.1"));
        assert!(PROFILE.board.model.contains("N8R8"));
        assert_eq!(PROFILE.processor.model, "ESP32-S3");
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
        let mut bsp = Esp32S3DevKitC1Bsp;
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
    fn radio_capabilities_are_not_advertised_as_physical_support() {
        let radio = CapabilitySet::EMPTY.with(PlatformCapability::BleRadio);
        assert!(!BOARD_CAPABILITIES.contains(radio));
    }

    #[test]
    fn target_toolchain_and_source_revision_are_pinned() {
        assert_eq!(BUILD_METADATA.target_triple, "xtensa-esp32s3-none-elf");
        assert_eq!(BUILD_METADATA.rust_toolchain, "esp-1.100.0.0");
        assert_eq!(BUILD_METADATA.source_revision.len(), 40);
        assert!(BUILD_METADATA.source_revision.bytes().all(|byte| byte.is_ascii_hexdigit()));
    }
}
