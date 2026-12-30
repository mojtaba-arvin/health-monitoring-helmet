#![no_std]
//! Compile-only second-vendor BSP reference for the STM32U585CI MCU.
//!
//! This crate intentionally publishes no physical board or installed sensor
//! descriptors. It proves that the project-owned profile contract can be
//! validated for a second MCU family and that the pinned Embassy HAL exposes
//! the selected chip feature on the pinned Rust toolchain.

use helmet_bsp_contract::SecureBootDescriptor;
use helmet_hal::platform::{
    validate_profile, CapabilitySet, ComponentIdentity, HardwareProfile, PlatformCapability,
    ProfileRequirements, ProfileValidationError, HARDWARE_PROFILE_SCHEMA_VERSION,
};

/// Candidate profile ID. It does not identify a carrier board or assembly.
pub const PROFILE_ID: &str = "stm32u585ci-compile-only";

/// Current maturity until the exact-head target build succeeds.
pub const SUPPORT_MATURITY: &str = "TARGET_BUILD_VERIFIED";

/// Secure-boot status remains unverified until target enforcement and trust-anchor evidence exist.
pub const SECURE_BOOT: SecureBootDescriptor = SecureBootDescriptor::unverified();

/// No physical board has been selected or verified.
pub const PHYSICAL_STATUS: &str = "UNVERIFIED";

/// Capabilities exposed by the MCU documentation and selected HAL feature.
///
/// These are chip-level compile-time facilities only. They do not prove that
/// a carrier board routes pins, populates sensors, or meets electrical limits.
pub const MCU_CAPABILITIES: CapabilitySet = CapabilitySet::EMPTY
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
    .with(PlatformCapability::Usb);

/// Static compile-only profile. The carrier board is deliberately unselected.
pub const PROFILE: HardwareProfile<'static> = HardwareProfile {
    schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
    profile_id: PROFILE_ID,
    board: ComponentIdentity {
        vendor: "Unselected",
        model: "No carrier board; compile-only MCU profile",
        revision: None,
    },
    processor: ComponentIdentity {
        vendor: "STMicroelectronics",
        model: "STM32U585CI",
        revision: None,
    },
    capabilities: MCU_CAPABILITIES,
    devices: &[],
};

/// Minimum capabilities exercised by this compile-only profile test.
pub const REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
    platform_capabilities: CapabilitySet::EMPTY
        .with(PlatformCapability::Spi)
        .with(PlatformCapability::I2c)
        .with(PlatformCapability::Uart),
    device_roles: &[],
};

/// Validate the compile-only profile using the same fail-closed HAL contract.
pub fn validate_compile_profile() -> Result<(), ProfileValidationError> {
    validate_profile(&PROFILE, &REQUIREMENTS)
}

/// Compile-time aliases for peripheral blocks used by the target integration.
///
/// These aliases keep vendor-specific types inside this BSP crate. No type
/// from Embassy is exported through helmet-core or the shared sensor ports.
#[cfg(all(target_arch = "arm", feature = "stm32u585ci"))]
pub mod target {
    /// ADC peripheral type.
    pub type Adc1 = embassy_stm32::peripherals::ADC1;
    /// I2C peripheral type.
    pub type I2c1 = embassy_stm32::peripherals::I2C1;
    /// SPI peripheral type.
    pub type Spi1 = embassy_stm32::peripherals::SPI1;
    /// General-purpose timer peripheral type.
    pub type Timer2 = embassy_stm32::peripherals::TIM2;
    /// USART peripheral type.
    pub type Usart1 = embassy_stm32::peripherals::USART1;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn secure_boot_is_not_claimed_without_target_evidence() {
        assert_eq!(SECURE_BOOT.validate(), Ok(()));
        assert!(!SECURE_BOOT.is_enabled());
    }

    #[test]
    fn target_build_verified_profile_passes_shared_fail_closed_validation() {
        assert_eq!(validate_compile_profile(), Ok(()));
        assert!(PROFILE.devices.is_empty());
        assert_eq!(SUPPORT_MATURITY, "TARGET_BUILD_VERIFIED");
        assert_eq!(PHYSICAL_STATUS, "UNVERIFIED");
    }

    #[test]
    fn profile_does_not_claim_ble_radio() {
        let requirements = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::BleRadio),
            device_roles: &[],
        };
        assert_eq!(
            validate_profile(&PROFILE, &requirements),
            Err(ProfileValidationError::MissingRequiredPlatformCapability)
        );
    }

    #[test]
    fn profile_does_not_claim_installed_ppg_sensor() {
        let requirements = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY,
            device_roles: &["ppg"],
        };
        assert_eq!(
            validate_profile(&PROFILE, &requirements),
            Err(ProfileValidationError::MissingRequiredDeviceRole)
        );
    }
}
