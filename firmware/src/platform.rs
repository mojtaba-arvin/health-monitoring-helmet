//! Simulator/reference platform profile used by the current Renode firmware target.
//!
//! This descriptor is not a physical board selection or proof of installed
//! peripherals. Physical BSPs must publish their own profile and pass the same
//! validation boundary before starting hardware-dependent tasks.

use helmet_hal::platform::{
    validate_profile, CapabilitySet, ComponentIdentity, DeviceDescriptor, HardwareProfile,
    PlatformCapability, ProfileRequirements, ProfileValidationError,
    HARDWARE_PROFILE_SCHEMA_VERSION,
};

const RENODE_IMU_DEVICE: DeviceDescriptor<'static> = DeviceDescriptor {
    instance_id: "imu-primary",
    role: "imu",
    identity: ComponentIdentity {
        vendor: "TDK InvenSense",
        model: "ICM-42686-P",
        revision: Some("DS-000348 Rev 1.4 (2024-11-19)"),
    },
    driver_id: "helmet-drivers-imu-icm42686",
    driver_version: "0.1.0",
    required_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::I2c),
};

/// Static profile for the Renode nRF52840 DK simulation target only.
pub const RENODE_NRF52840_DK_PROFILE: HardwareProfile<'static> = HardwareProfile {
    schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
    profile_id: "renode-nrf52840-dk-simulator",
    board: ComponentIdentity {
        vendor: "Renode",
        model: "nRF52840 DK simulator model",
        revision: None,
    },
    processor: ComponentIdentity {
        vendor: "Nordic Semiconductor",
        model: "nRF52840",
        revision: None,
    },
    capabilities: CapabilitySet::EMPTY
        .with(PlatformCapability::GpioOutput)
        .with(PlatformCapability::I2c),
    devices: &[RENODE_IMU_DEVICE],
};

/// Requirements for the simulator-only LED demonstration.
#[cfg(not(feature = "renode-sensor-test"))]
pub const FIRMWARE_REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
    platform_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::GpioOutput),
    device_roles: &[],
};

/// Additional fail-closed requirements for the Renode sensor-channel test.
#[cfg(feature = "renode-sensor-test")]
pub const FIRMWARE_REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
    platform_capabilities: CapabilitySet::EMPTY
        .with(PlatformCapability::GpioOutput)
        .with(PlatformCapability::I2c),
    device_roles: &["imu"],
};

/// Validate the selected simulator profile before initializing peripherals.
pub fn validate_selected_profile() -> Result<(), ProfileValidationError> {
    validate_profile(&RENODE_NRF52840_DK_PROFILE, &FIRMWARE_REQUIREMENTS)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn renode_profile_satisfies_current_simulator_requirements() {
        assert_eq!(validate_selected_profile(), Ok(()));
        assert_eq!(RENODE_NRF52840_DK_PROFILE.devices.len(), 1);
        assert_eq!(RENODE_NRF52840_DK_PROFILE.devices[0].role, "imu");
        assert_eq!(
            RENODE_NRF52840_DK_PROFILE.devices[0].driver_id,
            "helmet-drivers-imu-icm42686"
        );
        assert_eq!(
            RENODE_NRF52840_DK_PROFILE.capabilities.bits(),
            CapabilitySet::EMPTY
                .with(PlatformCapability::GpioOutput)
                .with(PlatformCapability::I2c)
                .bits()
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

    #[test]
    fn renode_sensor_requirements_reject_a_profile_without_imu() {
        let profile_without_imu = HardwareProfile {
            devices: &[],
            ..RENODE_NRF52840_DK_PROFILE
        };
        let requirements = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY
                .with(PlatformCapability::GpioOutput)
                .with(PlatformCapability::I2c),
            device_roles: &["imu"],
        };
        assert_eq!(
            validate_profile(&profile_without_imu, &requirements),
            Err(ProfileValidationError::MissingRequiredDeviceRole)
        );
    }
}
