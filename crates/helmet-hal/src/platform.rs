//! Vendor-neutral hardware profile and platform-capability contracts.
//!
//! Board-support packages publish a static profile describing the processor,
//! board, available platform facilities and installed device-driver instances.
//! Application code validates required roles/capabilities against this profile
//! and continues to depend on the stable sensor ports, not vendor identities.

/// Schema version understood by this HAL release.
pub const HARDWARE_PROFILE_SCHEMA_VERSION: u16 = 1;

/// Structured diagnostics for profile compatibility checks.
#[path = "profile_validation.rs"]
pub mod profile_validation;

/// Deterministic compatibility resolution for declared hardware constraints.
#[path = "compatibility.rs"]
pub mod compatibility;

/// Version-pinned, metadata-only driver catalog and discovery.
#[path = "driver_catalog.rs"]
pub mod driver_catalog;

/// A hardware facility exposed by a board-support package.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[repr(u8)]
pub enum PlatformCapability {
    /// Synchronous serial peripheral interface.
    Spi = 0,
    /// Inter-integrated circuit bus.
    I2c = 1,
    /// Improved inter-integrated circuit bus.
    I3c = 2,
    /// Asynchronous serial interface.
    Uart = 3,
    /// General-purpose digital input.
    GpioInput = 4,
    /// General-purpose digital output.
    GpioOutput = 5,
    /// Hardware timer edge capture.
    TimerCapture = 6,
    /// Hardware timer output/compare.
    TimerOutput = 7,
    /// Direct memory access.
    Dma = 8,
    /// Hardware watchdog.
    Watchdog = 9,
    /// Nonvolatile storage access.
    NonvolatileStorage = 10,
    /// Controlled power rail or load switching.
    PowerControl = 11,
    /// Analog-to-digital conversion.
    Adc = 12,
    /// Pulse-width modulation.
    Pwm = 13,
    /// USB device or host controller.
    Usb = 14,
    /// Bluetooth Low Energy radio.
    BleRadio = 15,
}

impl PlatformCapability {
    const fn mask(self) -> u32 {
        1_u32 << self as u8
    }
}

/// A compact, allocation-free set of platform capabilities.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct CapabilitySet(u32);

impl CapabilitySet {
    /// Empty capability set.
    pub const EMPTY: Self = Self(0);

    /// Construct a set from known capability bits; unknown bits are rejected.
    pub const fn from_bits(bits: u32) -> Option<Self> {
        if bits & !Self::KNOWN_BITS == 0 {
            Some(Self(bits))
        } else {
            None
        }
    }

    /// All capability bits currently defined by this schema.
    pub const KNOWN_BITS: u32 = (1_u32 << 16) - 1;

    /// Return the raw, schema-versioned capability bitmap.
    pub const fn bits(self) -> u32 {
        self.0
    }

    /// Return a copy with one capability added.
    pub const fn with(self, capability: PlatformCapability) -> Self {
        Self(self.0 | capability.mask())
    }

    /// Return whether every capability in `required` is present.
    pub const fn contains(self, required: Self) -> bool {
        self.0 & required.0 == required.0
    }

    /// Return the union of two capability sets.
    pub const fn union(self, other: Self) -> Self {
        Self(self.0 | other.0)
    }
}

/// Vendor/model identity for a board, processor or peripheral.
///
/// Revision is optional for design-time profiles. Physical HIL manifests must
/// independently bind the exact observed revisions and assembly identity.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ComponentIdentity {
    /// Manufacturer or open-hardware project name.
    pub vendor: &'static str,
    /// Commercial model, board name or project-owned design identifier.
    pub model: &'static str,
    /// Optional documented hardware revision; unknown is not fabricated.
    pub revision: Option<&'static str>,
}

impl ComponentIdentity {
    const fn is_valid(self) -> bool {
        !self.vendor.is_empty() && !self.model.is_empty()
    }
}

/// One device instance hosted by a hardware profile.
///
/// Multiple instances may implement the same role. The instance ID, rather
/// than the role or part number, is the unique key within one profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DeviceDescriptor {
    /// Stable profile-local instance key, e.g. `ppg-front`.
    pub instance_id: &'static str,
    /// Project-owned device role, e.g. `ppg`, `imu` or `irda-link`.
    pub role: &'static str,
    /// Actual vendor/model identity of this implementation.
    pub identity: ComponentIdentity,
    /// Driver implementation identifier, independent of the vendor name.
    pub driver_id: &'static str,
    /// Driver version or source revision identifier.
    pub driver_version: &'static str,
    /// Platform facilities required by this driver.
    pub required_capabilities: CapabilitySet,
}

/// Static hardware configuration published by a board-support package.
///
/// This is a software configuration descriptor, not proof of physical
/// possession, assembly identity, electrical compatibility or HIL acceptance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct HardwareProfile {
    /// Profile schema version.
    pub schema_version: u16,
    /// Stable, project-owned profile identifier.
    pub profile_id: &'static str,
    /// Physical board or carrier identity.
    pub board: ComponentIdentity,
    /// Processor identity (MCU, MPU, SoC or other compute target).
    pub processor: ComponentIdentity,
    /// Facilities actually exposed by the selected BSP.
    pub capabilities: CapabilitySet,
    /// Installed device instances; repeated roles are permitted.
    pub devices: &'static [DeviceDescriptor],
}

/// Capabilities and device roles required by an application configuration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProfileRequirements {
    /// Facilities the application requires from the BSP.
    pub platform_capabilities: CapabilitySet,
    /// At least one device instance for each required role.
    pub device_roles: &'static [&'static str],
}

/// Fail-closed hardware-profile validation result.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ProfileValidationError {
    /// The profile schema version is not supported.
    UnsupportedSchemaVersion,
    /// The profile ID is empty.
    EmptyProfileId,
    /// The board or processor identity is incomplete.
    InvalidPlatformIdentity,
    /// A device instance key or role is empty.
    EmptyDeviceInstanceOrRole,
    /// A device vendor/model identity is incomplete.
    InvalidDeviceIdentity,
    /// Driver ID or version is empty.
    InvalidDriverIdentity,
    /// Two devices use the same instance key.
    DuplicateDeviceInstanceId,
    /// A device requires a platform capability not exposed by the BSP.
    DeviceRequiresUnavailableCapability,
    /// The application requires a capability not exposed by the BSP.
    MissingRequiredPlatformCapability,
    /// The application requires a device role absent from the profile.
    MissingRequiredDeviceRole,
}

/// Validate a profile before starting hardware-dependent application tasks.
///
/// This checks declarative compatibility only. It does not probe a bus, read a
/// silicon ID, test power rails, validate wiring, or replace physical HIL.
pub fn validate_profile(
    profile: &HardwareProfile,
    requirements: &ProfileRequirements,
) -> Result<(), ProfileValidationError> {
    if profile.schema_version != HARDWARE_PROFILE_SCHEMA_VERSION {
        return Err(ProfileValidationError::UnsupportedSchemaVersion);
    }
    if profile.profile_id.is_empty() {
        return Err(ProfileValidationError::EmptyProfileId);
    }
    if !profile.board.is_valid() || !profile.processor.is_valid() {
        return Err(ProfileValidationError::InvalidPlatformIdentity);
    }

    for (index, device) in profile.devices.iter().enumerate() {
        if device.instance_id.is_empty() || device.role.is_empty() {
            return Err(ProfileValidationError::EmptyDeviceInstanceOrRole);
        }
        if !device.identity.is_valid() {
            return Err(ProfileValidationError::InvalidDeviceIdentity);
        }
        if device.driver_id.is_empty() || device.driver_version.is_empty() {
            return Err(ProfileValidationError::InvalidDriverIdentity);
        }
        if !profile.capabilities.contains(device.required_capabilities) {
            return Err(ProfileValidationError::DeviceRequiresUnavailableCapability);
        }
        if profile.devices[..index]
            .iter()
            .any(|previous| previous.instance_id == device.instance_id)
        {
            return Err(ProfileValidationError::DuplicateDeviceInstanceId);
        }
    }

    if !profile
        .capabilities
        .contains(requirements.platform_capabilities)
    {
        return Err(ProfileValidationError::MissingRequiredPlatformCapability);
    }
    for required_role in requirements.device_roles {
        if !profile
            .devices
            .iter()
            .any(|device| device.role == *required_role)
        {
            return Err(ProfileValidationError::MissingRequiredDeviceRole);
        }
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const BOARD: ComponentIdentity = ComponentIdentity {
        vendor: "Open Hardware Project",
        model: "Reference Carrier",
        revision: None,
    };
    const PROCESSOR: ComponentIdentity = ComponentIdentity {
        vendor: "Nordic Semiconductor",
        model: "nRF52840",
        revision: None,
    };
    const PPG: DeviceDescriptor = DeviceDescriptor {
        instance_id: "ppg-front",
        role: "ppg",
        identity: ComponentIdentity {
            vendor: "Analog Devices",
            model: "MAX86141",
            revision: None,
        },
        driver_id: "adi-max8614x",
        driver_version: "0.1.0",
        required_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::Spi),
    };
    const IMU: DeviceDescriptor = DeviceDescriptor {
        instance_id: "imu-primary",
        role: "imu",
        identity: ComponentIdentity {
            vendor: "TDK InvenSense",
            model: "ICM-42686-P",
            revision: None,
        },
        driver_id: "tdk-icm42686",
        driver_version: "0.1.0",
        required_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::Spi),
    };
    const SECOND_PPG: DeviceDescriptor = DeviceDescriptor {
        instance_id: "ppg-rear",
        ..PPG
    };
    const DUPLICATE_PPG: DeviceDescriptor = DeviceDescriptor {
        instance_id: "ppg-front",
        role: "ppg",
        ..IMU
    };
    const INVALID_DRIVER: DeviceDescriptor = DeviceDescriptor {
        driver_version: "",
        ..PPG
    };
    const MULTI_DEVICES: &[DeviceDescriptor] = &[PPG, SECOND_PPG, IMU];
    const DUPLICATE_DEVICES: &[DeviceDescriptor] = &[PPG, DUPLICATE_PPG];
    const INVALID_DRIVER_DEVICES: &[DeviceDescriptor] = &[INVALID_DRIVER, IMU];
    const DEVICES: &[DeviceDescriptor] = &[PPG, IMU];
    const PROFILE: HardwareProfile = HardwareProfile {
        schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
        profile_id: "reference-lab-profile",
        board: BOARD,
        processor: PROCESSOR,
        capabilities: CapabilitySet::EMPTY
            .with(PlatformCapability::Spi)
            .with(PlatformCapability::GpioInput)
            .with(PlatformCapability::TimerCapture),
        devices: DEVICES,
    };
    const REQUIREMENTS: ProfileRequirements = ProfileRequirements {
        platform_capabilities: CapabilitySet::EMPTY
            .with(PlatformCapability::Spi)
            .with(PlatformCapability::GpioInput),
        device_roles: &["ppg", "imu"],
    };

    #[test]
    fn accepts_mixed_vendor_profile() {
        assert_eq!(validate_profile(&PROFILE, &REQUIREMENTS), Ok(()));
    }

    #[test]
    fn accepts_multiple_instances_for_one_role() {
        let profile = HardwareProfile {
            devices: MULTI_DEVICES,
            ..PROFILE
        };
        assert_eq!(validate_profile(&profile, &REQUIREMENTS), Ok(()));
    }

    #[test]
    fn rejects_duplicate_instance_ids_without_rejecting_duplicate_roles() {
        let profile = HardwareProfile {
            devices: DUPLICATE_DEVICES,
            ..PROFILE
        };
        assert_eq!(
            validate_profile(&profile, &REQUIREMENTS),
            Err(ProfileValidationError::DuplicateDeviceInstanceId)
        );
    }

    #[test]
    fn rejects_device_driver_without_required_bus() {
        let profile = HardwareProfile {
            capabilities: CapabilitySet::EMPTY.with(PlatformCapability::GpioInput),
            ..PROFILE
        };
        assert_eq!(
            validate_profile(&profile, &REQUIREMENTS),
            Err(ProfileValidationError::DeviceRequiresUnavailableCapability)
        );
    }

    #[test]
    fn rejects_missing_application_capability() {
        let requirements = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::BleRadio),
            ..REQUIREMENTS
        };
        assert_eq!(
            validate_profile(&PROFILE, &requirements),
            Err(ProfileValidationError::MissingRequiredPlatformCapability)
        );
    }

    #[test]
    fn rejects_missing_required_role() {
        let requirements = ProfileRequirements {
            device_roles: &["ppg", "temperature"],
            ..REQUIREMENTS
        };
        assert_eq!(
            validate_profile(&PROFILE, &requirements),
            Err(ProfileValidationError::MissingRequiredDeviceRole)
        );
    }

    #[test]
    fn rejects_unknown_capability_bits() {
        assert_eq!(CapabilitySet::from_bits(1 << 31), None);
        assert_eq!(
            CapabilitySet::from_bits(1),
            Some(CapabilitySet::EMPTY.with(PlatformCapability::Spi))
        );
    }

    #[test]
    fn rejects_unsupported_schema_and_incomplete_identity() {
        let wrong_version = HardwareProfile {
            schema_version: 99,
            ..PROFILE
        };
        assert_eq!(
            validate_profile(&wrong_version, &REQUIREMENTS),
            Err(ProfileValidationError::UnsupportedSchemaVersion)
        );

        let empty_board = HardwareProfile {
            board: ComponentIdentity {
                vendor: "",
                model: "Board",
                revision: None,
            },
            ..PROFILE
        };
        assert_eq!(
            validate_profile(&empty_board, &REQUIREMENTS),
            Err(ProfileValidationError::InvalidPlatformIdentity)
        );
    }

    #[test]
    fn rejects_empty_driver_identity() {
        let profile = HardwareProfile {
            devices: INVALID_DRIVER_DEVICES,
            ..PROFILE
        };
        assert_eq!(
            validate_profile(&profile, &REQUIREMENTS),
            Err(ProfileValidationError::InvalidDriverIdentity)
        );
    }
}
