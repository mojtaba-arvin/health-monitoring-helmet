//! Simulator/reference platform profile used by the current Renode firmware target.
//!
//! This descriptor is not a physical board selection or proof of installed
//! peripherals. Physical BSPs must publish their own profile and pass the same
//! validation boundary before starting hardware-dependent tasks.

use helmet_hal::platform::{
    validate_profile, CapabilitySet, ComponentIdentity, HardwareProfile,
    PlatformCapability, ProfileRequirements, ProfileValidationError,
    HARDWARE_PROFILE_SCHEMA_VERSION,
};

/// Static profile for the Renode nRF52840 DK simulation target only.
pub const RENODE_NRF52840_DK_PROFILE: HardwareProfile<'static> = HardwareProfile {
    schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
    profile_id: "renode-nrf52840-dk-simulator",
    board: ComponentIdentity<'static> {
        vendor: "Renode",
        model: "nRF52840 DK simulator model",
        revision: None,
    },
    processor: ComponentIdentity<'static> {
        vendor: "Nordic Semiconductor",
        model: "nRF52840",
        revision: None,
    },
    capabilities: CapabilitySet::EMPTY.with(PlatformCapability::GpioOutput),
    devices: &[],
};

/// Capabilities needed by the current simulator-only LED demonstration.
pub const FIRMWARE_REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
    platform_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::GpioOutput),
    device_roles: &[],
};

/// Validate the selected simulator profile before initializing peripherals.
pub fn validate_selected_profile() -> Result<(), ProfileValidationError> {
    validate_profile(&RENODE_NRF52840_DK_PROFILE, &FIRMWARE_REQUIREMENTS)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn renode_profile_satisfies_only_the_current_simulator_requirements() {
        assert_eq!(validate_selected_profile(), Ok(()));
        assert_eq!(RENODE_NRF52840_DK_PROFILE.devices.len(), 0);
        assert_eq!(
            RENODE_NRF52840_DK_PROFILE.capabilities.bits(),
            CapabilitySet::EMPTY.with(PlatformCapability::GpioOutput).bits()
        );
    }

    #[test]
    fn profile_validation_rejects_missing_required_capability() {
        let requirements = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::Spi),
            device_roles: &[],
        };
        assert_eq!(
            validate_profile(&RENODE_NRF52840_DK_PROFILE, &requirements),
            Err(ProfileValidationError::MissingRequiredPlatformCapability)
        );
    }
}
