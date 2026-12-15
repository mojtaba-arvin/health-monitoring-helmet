//! Deterministic, vendor-neutral hardware profile compatibility resolution.
//!
//! This resolver evaluates declarations only. It does not probe hardware,
//! validate PCB routing, measure rails, or establish electrical acceptance.
//! Unknown required facts are indeterminate and block startup.

use super::profile_validation::{
    CompatibilityReport, CompatibilityStatus, Diagnostic, DiagnosticCode, DiagnosticSeverity,
};
use super::{
    validate_profile, CapabilitySet, HardwareProfile, PlatformCapability, ProfileRequirements,
    ProfileValidationError,
};

/// Hardware interface declared by a profile or device requirement.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Interface {
    /// Serial peripheral interface.
    Spi,
    /// Inter-integrated circuit.
    I2c,
    /// Improved inter-integrated circuit.
    I3c,
    /// Universal asynchronous receiver/transmitter.
    Uart,
    /// Universal serial bus.
    Usb,
    /// Bluetooth Low Energy.
    Ble,
    /// Infrared Data Association serial infrared.
    IrdaSir,
    /// General-purpose input/output.
    Gpio,
    /// A vendor-specific interface without a more specific HAL type.
    Other,
}

/// One bus exposed by a board-support package.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct BusDescriptor<'a> {
    /// Stable profile-local bus identifier.
    pub id: &'a str,
    /// Interface exposed by this bus.
    pub interface: Interface,
    /// Declared maximum bus frequency; unknown remains None.
    pub max_frequency_hz: Option<u32>,
}

/// One physical pin assignment in the profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PinAssignment<'a> {
    /// Physical or logical pin identifier.
    pub pin_id: &'a str,
    /// Device role that owns the assignment.
    pub owner_role: &'a str,
    /// Signal routed through the pin.
    pub signal: &'a str,
    /// Declared voltage domain.
    pub voltage_domain: &'a str,
}

/// One clock domain exposed by a board-support package.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ClockDomain<'a> {
    /// Stable profile-local clock identifier.
    pub id: &'a str,
    /// Declared frequency; unknown remains None.
    pub frequency_hz: Option<u32>,
}

/// One declared power rail and its compatibility-relevant properties.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PowerRail<'a> {
    /// Stable profile-local rail identifier.
    pub id: &'a str,
    /// Nominal rail voltage in millivolts; unknown remains None.
    pub voltage_mv: Option<u32>,
    /// Minimum supported logic voltage in millivolts.
    pub logic_min_mv: Option<u32>,
    /// Maximum supported logic voltage in millivolts.
    pub logic_max_mv: Option<u32>,
    /// Power-on sequence order; lower values are enabled earlier.
    pub sequence_order: Option<u8>,
    /// Whether required isolation is declared.
    pub isolated: Option<bool>,
}

/// Resource limits declared for a profile or application.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct ResourceBudget {
    /// Required RAM in bytes.
    pub required_ram_bytes: Option<u32>,
    /// Available RAM in bytes.
    pub available_ram_bytes: Option<u32>,
    /// Required nonvolatile storage in bytes.
    pub required_flash_bytes: Option<u32>,
    /// Available nonvolatile storage in bytes.
    pub available_flash_bytes: Option<u32>,
}

/// Additional requirements for one application device role.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DeviceRequirement<'a> {
    /// Project-owned device role.
    pub role: &'a str,
    /// Whether absence of this role is permitted.
    pub optional: bool,
    /// Required bus identifier, when the device uses a declared bus.
    pub bus_id: Option<&'a str>,
    /// Required bus interface.
    pub interface: Option<Interface>,
    /// Minimum acceptable bus frequency.
    pub min_bus_frequency_hz: Option<u32>,
    /// Required clock-domain identifier.
    pub clock_id: Option<&'a str>,
    /// Minimum acceptable clock frequency.
    pub min_clock_frequency_hz: Option<u32>,
    /// Whether timer capture is required.
    pub requires_timer_capture: bool,
    /// Whether DMA is required.
    pub requires_dma: bool,
    /// Required power-rail identifier.
    pub rail_id: Option<&'a str>,
    /// Minimum acceptable nominal rail voltage in millivolts.
    pub min_rail_voltage_mv: Option<u32>,
    /// Maximum acceptable nominal rail voltage in millivolts.
    pub max_rail_voltage_mv: Option<u32>,
    /// Minimum logic voltage supported by the device.
    pub min_logic_voltage_mv: Option<u32>,
    /// Maximum logic voltage supported by the device.
    pub max_logic_voltage_mv: Option<u32>,
    /// Minimum required rail sequence order.
    pub minimum_power_sequence: Option<u8>,
    /// Whether the device requires an isolated rail.
    pub requires_isolation: bool,
}

/// One required or optional application feature.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FeatureRequirement<'a> {
    /// Stable feature name used in diagnostics.
    pub name: &'a str,
    /// Platform capability that implements the feature.
    pub capability: PlatformCapability,
    /// Whether absence of this feature is permitted.
    pub optional: bool,
}

/// Full declarative hardware description used by the resolver.
#[derive(Clone, Copy, Debug)]
pub struct CompatibilityProfile<'a> {
    /// Existing vendor-neutral HAL profile.
    pub hardware: &'a HardwareProfile<'a>,
    /// Declared buses and their limits.
    pub buses: &'a [BusDescriptor<'a>],
    /// Declared physical pin assignments.
    pub pins: &'a [PinAssignment<'a>],
    /// Declared clock domains.
    pub clocks: &'a [ClockDomain<'a>],
    /// Declared power rails.
    pub rails: &'a [PowerRail<'a>],
    /// Available profile resources, if declared.
    pub resources: Option<ResourceBudget>,
}

/// Application-side requirements evaluated against a profile.
#[derive(Clone, Copy, Debug)]
pub struct ApplicationRequirements<'a> {
    /// Base HAL capabilities and mandatory device roles.
    pub base: ProfileRequirements<'a>,
    /// Device-specific bus, clock, power, and isolation requirements.
    pub devices: &'a [DeviceRequirement<'a>],
    /// Required and optional platform features.
    pub features: &'a [FeatureRequirement<'a>],
    /// Application resource demand, if declared.
    pub resources: Option<ResourceBudget>,
}

/// Resolve all declared application requirements against a profile.
///
/// The report is deterministic for the same ordered inputs. No hardware is
/// initialized by this function; callers must pass the report to the startup
/// gate before creating hardware-dependent tasks.
pub fn resolve_compatibility<'a, const N: usize>(
    profile: &CompatibilityProfile<'a>,
    requirements: &ApplicationRequirements<'a>,
) -> CompatibilityReport<'a, N> {
    let mut report = CompatibilityReport::new();

    if let Err(error) = validate_profile(profile.hardware, &requirements.base) {
        let code = match error {
            ProfileValidationError::MissingRequiredPlatformCapability => {
                DiagnosticCode::MissingRequiredCapability
            }
            ProfileValidationError::MissingRequiredDeviceRole => {
                DiagnosticCode::MissingRequiredRole
            }
            _ => DiagnosticCode::InvalidBaseProfile,
        };
        report.push(Diagnostic::new(code, DiagnosticSeverity::Error, None, None));
        return report;
    }

    check_duplicate_buses(profile, &mut report);
    check_duplicate_clocks(profile, &mut report);
    check_duplicate_rails(profile, &mut report);
    check_pin_conflicts(profile, &mut report);

    for device in requirements.devices {
        let present = profile
            .hardware
            .devices
            .iter()
            .any(|item| item.role == device.role);
        if !present {
            report.push(Diagnostic::new(
                if device.optional {
                    DiagnosticCode::OptionalRoleUnavailable
                } else {
                    DiagnosticCode::MissingRequiredRole
                },
                if device.optional {
                    DiagnosticSeverity::Warning
                } else {
                    DiagnosticSeverity::Error
                },
                Some(device.role),
                None,
            ));
            continue;
        }
        check_device_bus(profile, device, &mut report);
        check_device_clock(profile, device, &mut report);
        check_device_capabilities(profile, device, &mut report);
        check_device_power(profile, device, &mut report);
    }

    for feature in requirements.features {
        let required = CapabilitySet::EMPTY.with(feature.capability);
        if !profile.hardware.capabilities.contains(required) {
            report.push(Diagnostic::new(
                if feature.optional {
                    DiagnosticCode::OptionalFeatureUnavailable
                } else {
                    DiagnosticCode::MissingRequiredFeature
                },
                if feature.optional {
                    DiagnosticSeverity::Warning
                } else {
                    DiagnosticSeverity::Error
                },
                None,
                Some(feature.name),
            ));
        }
    }

    check_resource_budget(profile.resources, requirements.resources, &mut report);
    report
}

/// Ensure a report is compatible before a hardware-dependent task starts.
pub fn startup_gate<'a, const N: usize>(
    report: &CompatibilityReport<'a, N>,
) -> Result<(), CompatibilityStatus> {
    super::profile_validation::require_compatible(report)
}

fn check_duplicate_buses<'a, const N: usize>(
    profile: &CompatibilityProfile<'a>,
    report: &mut CompatibilityReport<'a, N>,
) {
    for (index, bus) in profile.buses.iter().enumerate() {
        if profile.buses[..index]
            .iter()
            .any(|previous| previous.id == bus.id)
        {
            report.push(Diagnostic::new(
                DiagnosticCode::DuplicateBusId,
                DiagnosticSeverity::Error,
                None,
                Some(bus.id),
            ));
        }
    }
}

fn check_duplicate_clocks<'a, const N: usize>(
    profile: &CompatibilityProfile<'a>,
    report: &mut CompatibilityReport<'a, N>,
) {
    for (index, clock) in profile.clocks.iter().enumerate() {
        if profile.clocks[..index]
            .iter()
            .any(|previous| previous.id == clock.id)
        {
            report.push(Diagnostic::new(
                DiagnosticCode::DuplicateClockId,
                DiagnosticSeverity::Error,
                None,
                Some(clock.id),
            ));
        }
    }
}

fn check_duplicate_rails<'a, const N: usize>(
    profile: &CompatibilityProfile<'a>,
    report: &mut CompatibilityReport<'a, N>,
) {
    for (index, rail) in profile.rails.iter().enumerate() {
        if profile.rails[..index]
            .iter()
            .any(|previous| previous.id == rail.id)
        {
            report.push(Diagnostic::new(
                DiagnosticCode::DuplicatePowerRailId,
                DiagnosticSeverity::Error,
                None,
                Some(rail.id),
            ));
        }
    }
}

fn check_pin_conflicts<'a, const N: usize>(
    profile: &CompatibilityProfile<'a>,
    report: &mut CompatibilityReport<'a, N>,
) {
    for (index, pin) in profile.pins.iter().enumerate() {
        if profile.pins[..index]
            .iter()
            .any(|previous| previous.pin_id == pin.pin_id)
        {
            report.push(Diagnostic::new(
                DiagnosticCode::PinConflict,
                DiagnosticSeverity::Error,
                Some(pin.owner_role),
                Some(pin.pin_id),
            ));
        }
    }
}

fn check_device_bus<'a, const N: usize>(
    profile: &CompatibilityProfile<'a>,
    device: &DeviceRequirement<'a>,
    report: &mut CompatibilityReport<'a, N>,
) {
    if device.interface == Some(Interface::Other) {
        report.push(Diagnostic::new(
            DiagnosticCode::UnknownInterface,
            DiagnosticSeverity::Indeterminate,
            Some(device.role),
            device.bus_id,
        ));
        return;
    }
    let Some(bus_id) = device.bus_id else {
        if device.interface.is_some() {
            report.push(Diagnostic::new(
                DiagnosticCode::BusAssignmentUnknown,
                DiagnosticSeverity::Indeterminate,
                Some(device.role),
                None,
            ));
        }
        return;
    };
    let Some(bus) = profile
        .buses
        .iter()
        .find(|candidate| candidate.id == bus_id)
    else {
        report.push(Diagnostic::new(
            DiagnosticCode::MissingBus,
            DiagnosticSeverity::Error,
            Some(device.role),
            Some(bus_id),
        ));
        return;
    };
    if let Some(interface) = device.interface {
        if bus.interface != interface {
            report.push(Diagnostic::new(
                DiagnosticCode::UnsupportedBusInterface,
                DiagnosticSeverity::Error,
                Some(device.role),
                Some(bus_id),
            ));
        }
    }
    if let Some(minimum) = device.min_bus_frequency_hz {
        match bus.max_frequency_hz {
            Some(available) if available < minimum => report.push(Diagnostic::new(
                DiagnosticCode::BusFrequencyInsufficient,
                DiagnosticSeverity::Error,
                Some(device.role),
                Some(bus_id),
            )),
            None => report.push(Diagnostic::new(
                DiagnosticCode::BusFrequencyUnknown,
                DiagnosticSeverity::Indeterminate,
                Some(device.role),
                Some(bus_id),
            )),
            _ => {}
        }
    }
}

fn check_device_clock<'a, const N: usize>(
    profile: &CompatibilityProfile<'a>,
    device: &DeviceRequirement<'a>,
    report: &mut CompatibilityReport<'a, N>,
) {
    let Some(clock_id) = device.clock_id else {
        return;
    };
    let Some(clock) = profile
        .clocks
        .iter()
        .find(|candidate| candidate.id == clock_id)
    else {
        report.push(Diagnostic::new(
            DiagnosticCode::MissingClock,
            DiagnosticSeverity::Error,
            Some(device.role),
            Some(clock_id),
        ));
        return;
    };
    if let Some(minimum) = device.min_clock_frequency_hz {
        match clock.frequency_hz {
            Some(available) if available < minimum => report.push(Diagnostic::new(
                DiagnosticCode::ClockFrequencyInsufficient,
                DiagnosticSeverity::Error,
                Some(device.role),
                Some(clock_id),
            )),
            None => report.push(Diagnostic::new(
                DiagnosticCode::ClockFrequencyUnknown,
                DiagnosticSeverity::Indeterminate,
                Some(device.role),
                Some(clock_id),
            )),
            _ => {}
        }
    }
}

fn check_device_capabilities<'a, const N: usize>(
    profile: &CompatibilityProfile<'a>,
    device: &DeviceRequirement<'a>,
    report: &mut CompatibilityReport<'a, N>,
) {
    if device.requires_timer_capture
        && !profile
            .hardware
            .capabilities
            .contains(CapabilitySet::EMPTY.with(PlatformCapability::TimerCapture))
    {
        report.push(Diagnostic::new(
            DiagnosticCode::MissingTimerCapture,
            DiagnosticSeverity::Error,
            Some(device.role),
            None,
        ));
    }
    if device.requires_dma
        && !profile
            .hardware
            .capabilities
            .contains(CapabilitySet::EMPTY.with(PlatformCapability::Dma))
    {
        report.push(Diagnostic::new(
            DiagnosticCode::MissingDma,
            DiagnosticSeverity::Error,
            Some(device.role),
            None,
        ));
    }
}

fn check_device_power<'a, const N: usize>(
    profile: &CompatibilityProfile<'a>,
    device: &DeviceRequirement<'a>,
    report: &mut CompatibilityReport<'a, N>,
) {
    let Some(rail_id) = device.rail_id else {
        if device.min_rail_voltage_mv.is_some()
            || device.max_rail_voltage_mv.is_some()
            || device.min_logic_voltage_mv.is_some()
            || device.max_logic_voltage_mv.is_some()
            || device.requires_isolation
        {
            report.push(Diagnostic::new(
                DiagnosticCode::PowerRailAssignmentUnknown,
                DiagnosticSeverity::Indeterminate,
                Some(device.role),
                None,
            ));
        }
        return;
    };
    let Some(rail) = profile
        .rails
        .iter()
        .find(|candidate| candidate.id == rail_id)
    else {
        report.push(Diagnostic::new(
            DiagnosticCode::MissingPowerRail,
            DiagnosticSeverity::Error,
            Some(device.role),
            Some(rail_id),
        ));
        return;
    };

    if device.min_rail_voltage_mv.is_some() || device.max_rail_voltage_mv.is_some() {
        match rail.voltage_mv {
            Some(voltage)
                if device
                    .min_rail_voltage_mv
                    .is_some_and(|minimum| voltage < minimum)
                    || device
                        .max_rail_voltage_mv
                        .is_some_and(|maximum| voltage > maximum) =>
            {
                report.push(Diagnostic::new(
                    DiagnosticCode::RailVoltageOutOfRange,
                    DiagnosticSeverity::Error,
                    Some(device.role),
                    Some(rail_id),
                ))
            }
            None => report.push(Diagnostic::new(
                DiagnosticCode::RailVoltageUnknown,
                DiagnosticSeverity::Indeterminate,
                Some(device.role),
                Some(rail_id),
            )),
            _ => {}
        }
    }

    if device.min_logic_voltage_mv.is_some() || device.max_logic_voltage_mv.is_some() {
        match (rail.logic_min_mv, rail.logic_max_mv) {
            (Some(available_min), Some(available_max))
                if device
                    .min_logic_voltage_mv
                    .is_some_and(|required_min| available_min < required_min)
                    || device
                        .max_logic_voltage_mv
                        .is_some_and(|required_max| available_max > required_max) =>
            {
                report.push(Diagnostic::new(
                    DiagnosticCode::LogicLevelIncompatible,
                    DiagnosticSeverity::Error,
                    Some(device.role),
                    Some(rail_id),
                ))
            }
            _ if rail.logic_min_mv.is_none() || rail.logic_max_mv.is_none() => {
                report.push(Diagnostic::new(
                    DiagnosticCode::LogicLevelUnknown,
                    DiagnosticSeverity::Indeterminate,
                    Some(device.role),
                    Some(rail_id),
                ))
            }
            _ => {}
        }
    }

    if let Some(minimum_order) = device.minimum_power_sequence {
        match rail.sequence_order {
            Some(actual) if actual < minimum_order => report.push(Diagnostic::new(
                DiagnosticCode::PowerSequenceInsufficient,
                DiagnosticSeverity::Error,
                Some(device.role),
                Some(rail_id),
            )),
            None => report.push(Diagnostic::new(
                DiagnosticCode::PowerSequenceUnknown,
                DiagnosticSeverity::Indeterminate,
                Some(device.role),
                Some(rail_id),
            )),
            _ => {}
        }
    }

    if device.requires_isolation {
        match rail.isolated {
            Some(false) => report.push(Diagnostic::new(
                DiagnosticCode::IsolationMissing,
                DiagnosticSeverity::Error,
                Some(device.role),
                Some(rail_id),
            )),
            None => report.push(Diagnostic::new(
                DiagnosticCode::IsolationUnknown,
                DiagnosticSeverity::Indeterminate,
                Some(device.role),
                Some(rail_id),
            )),
            Some(true) => {}
        }
    }
}

fn check_resource_budget<'a, const N: usize>(
    available: Option<ResourceBudget>,
    required: Option<ResourceBudget>,
    report: &mut CompatibilityReport<'a, N>,
) {
    let Some(required) = required else {
        return;
    };
    let available = available.unwrap_or_default();
    compare_resource(
        required.required_ram_bytes,
        available.available_ram_bytes,
        "ram_bytes",
        report,
    );
    compare_resource(
        required.required_flash_bytes,
        available.available_flash_bytes,
        "flash_bytes",
        report,
    );
}

fn compare_resource<'a, const N: usize>(
    required: Option<u32>,
    available: Option<u32>,
    name: &'static str,
    report: &mut CompatibilityReport<'a, N>,
) {
    match (required, available) {
        (Some(required), Some(available)) if required > available => report.push(Diagnostic::new(
            DiagnosticCode::ResourceBudgetExceeded,
            DiagnosticSeverity::Error,
            None,
            Some(name),
        )),
        (Some(_), None) => report.push(Diagnostic::new(
            DiagnosticCode::ResourceBudgetUnknown,
            DiagnosticSeverity::Indeterminate,
            None,
            Some(name),
        )),
        _ => {}
    }
}

#[cfg(test)]
mod tests {
    use super::super::profile_validation::require_compatible;
    use super::super::{ComponentIdentity, DeviceDescriptor, HARDWARE_PROFILE_SCHEMA_VERSION};
    use super::*;

    const DEVICE: DeviceDescriptor<'static> = DeviceDescriptor {
        instance_id: "ppg-front",
        role: "ppg",
        identity: ComponentIdentity {
            vendor: "Example Vendor",
            model: "Optical Sensor",
            revision: None,
        },
        driver_id: "example-ppg",
        driver_version: "0.1.0",
        required_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::Spi),
    };

    const HARDWARE_CAPABILITIES: CapabilitySet = CapabilitySet::EMPTY
        .with(PlatformCapability::Spi)
        .with(PlatformCapability::TimerCapture)
        .with(PlatformCapability::Dma);

    const HARDWARE: HardwareProfile<'static> = HardwareProfile {
        schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
        profile_id: "test-profile",
        board: ComponentIdentity {
            vendor: "Example",
            model: "Reference Board",
            revision: None,
        },
        processor: ComponentIdentity {
            vendor: "Example",
            model: "MCU",
            revision: None,
        },
        capabilities: HARDWARE_CAPABILITIES,
        devices: &[DEVICE],
    };

    const BUSES: [BusDescriptor<'static>; 1] = [BusDescriptor {
        id: "spi1",
        interface: Interface::Spi,
        max_frequency_hz: Some(8_000_000),
    }];
    const PINS: [PinAssignment<'static>; 1] = [PinAssignment {
        pin_id: "PA0",
        owner_role: "ppg",
        signal: "chip-select",
        voltage_domain: "1v8",
    }];
    const CLOCKS: [ClockDomain<'static>; 1] = [ClockDomain {
        id: "sensor-clock",
        frequency_hz: Some(32_000_000),
    }];
    const RAILS: [PowerRail<'static>; 1] = [PowerRail {
        id: "sensor-rail",
        voltage_mv: Some(1800),
        logic_min_mv: Some(1700),
        logic_max_mv: Some(1900),
        sequence_order: Some(2),
        isolated: Some(true),
    }];

    const PROFILE: CompatibilityProfile<'static> = CompatibilityProfile {
        hardware: &HARDWARE,
        buses: &BUSES,
        pins: &PINS,
        clocks: &CLOCKS,
        rails: &RAILS,
        resources: Some(ResourceBudget {
            required_ram_bytes: None,
            available_ram_bytes: Some(32_768),
            required_flash_bytes: None,
            available_flash_bytes: Some(262_144),
        }),
    };

    const BASE_REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
        platform_capabilities: CapabilitySet::EMPTY,
        device_roles: &["ppg"],
    };

    const DEVICE_REQUIREMENTS: [DeviceRequirement<'static>; 1] = [DeviceRequirement {
        role: "ppg",
        optional: false,
        bus_id: Some("spi1"),
        interface: Some(Interface::Spi),
        min_bus_frequency_hz: Some(4_000_000),
        clock_id: Some("sensor-clock"),
        min_clock_frequency_hz: Some(16_000_000),
        requires_timer_capture: true,
        requires_dma: true,
        rail_id: Some("sensor-rail"),
        min_rail_voltage_mv: Some(1700),
        max_rail_voltage_mv: Some(1900),
        min_logic_voltage_mv: Some(1700),
        max_logic_voltage_mv: Some(1900),
        minimum_power_sequence: Some(1),
        requires_isolation: true,
    }];

    const REQUIREMENTS: ApplicationRequirements<'static> = ApplicationRequirements {
        base: BASE_REQUIREMENTS,
        devices: &DEVICE_REQUIREMENTS,
        features: &[],
        resources: None,
    };

    #[test]
    fn compatible_profile_has_deterministic_empty_report() {
        let first = resolve_compatibility::<16>(&PROFILE, &REQUIREMENTS);
        let second = resolve_compatibility::<16>(&PROFILE, &REQUIREMENTS);
        assert_eq!(first, second);
        assert_eq!(first.status(), CompatibilityStatus::Compatible);
        assert_eq!(first.diagnostic_count(), 0);
        assert!(require_compatible(&first).is_ok());
    }

    #[test]
    fn test_profile_resolver_reports_missing_capabilities() {
        let base = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::BleRadio),
            ..BASE_REQUIREMENTS
        };
        let requirements = ApplicationRequirements {
            base,
            ..REQUIREMENTS
        };
        let report = resolve_compatibility::<8>(&PROFILE, &requirements);
        assert!(report.contains_code(DiagnosticCode::MissingRequiredCapability));
        assert_eq!(report.status(), CompatibilityStatus::Incompatible);
    }

    #[test]
    fn test_incompatible_profile_fails_before_initialization() {
        let invalid_hardware = HardwareProfile {
            schema_version: HARDWARE_PROFILE_SCHEMA_VERSION + 1,
            ..HARDWARE
        };
        let invalid_profile = CompatibilityProfile {
            hardware: &invalid_hardware,
            ..PROFILE
        };
        let report = resolve_compatibility::<8>(&invalid_profile, &REQUIREMENTS);
        assert_eq!(report.status(), CompatibilityStatus::Incompatible);
        assert!(require_compatible(&report).is_err());
    }

    #[test]
    fn missing_required_role_is_not_treated_as_optional() {
        let base = ProfileRequirements {
            device_roles: &["imu"],
            ..BASE_REQUIREMENTS
        };
        let requirements = ApplicationRequirements {
            base,
            ..REQUIREMENTS
        };
        let report = resolve_compatibility::<8>(&PROFILE, &requirements);
        assert!(report.contains_code(DiagnosticCode::MissingRequiredRole));
    }

    #[test]
    fn optional_role_and_feature_absence_only_warn() {
        let optional_device = [DeviceRequirement {
            role: "ble-link",
            optional: true,
            bus_id: None,
            interface: None,
            min_bus_frequency_hz: None,
            clock_id: None,
            min_clock_frequency_hz: None,
            requires_timer_capture: false,
            requires_dma: false,
            rail_id: None,
            min_rail_voltage_mv: None,
            max_rail_voltage_mv: None,
            min_logic_voltage_mv: None,
            max_logic_voltage_mv: None,
            minimum_power_sequence: None,
            requires_isolation: false,
        }];
        let features = [FeatureRequirement {
            name: "ble-radio",
            capability: PlatformCapability::BleRadio,
            optional: true,
        }];
        let requirements = ApplicationRequirements {
            devices: &optional_device,
            features: &features,
            ..REQUIREMENTS
        };
        let report = resolve_compatibility::<8>(&PROFILE, &requirements);
        assert_eq!(report.status(), CompatibilityStatus::Compatible);
        assert_eq!(report.warning_count(), 2);
    }

    #[test]
    fn bus_speed_and_pin_conflicts_are_rejected() {
        let slow_buses = [BusDescriptor {
            max_frequency_hz: Some(100_000),
            ..BUSES[0]
        }];
        let conflicting_pins = [
            PINS[0],
            PinAssignment {
                pin_id: "PA0",
                owner_role: "imu",
                signal: "interrupt",
                voltage_domain: "1v8",
            },
        ];
        let profile = CompatibilityProfile {
            buses: &slow_buses,
            pins: &conflicting_pins,
            ..PROFILE
        };
        let report = resolve_compatibility::<16>(&profile, &REQUIREMENTS);
        assert!(report.contains_code(DiagnosticCode::BusFrequencyInsufficient));
        assert!(report.contains_code(DiagnosticCode::PinConflict));
        assert_eq!(report.status(), CompatibilityStatus::Incompatible);
    }

    #[test]
    fn unknown_required_rail_facts_are_indeterminate() {
        let unknown_rails = [PowerRail {
            voltage_mv: None,
            logic_min_mv: None,
            logic_max_mv: None,
            sequence_order: None,
            isolated: None,
            ..RAILS[0]
        }];
        let profile = CompatibilityProfile {
            rails: &unknown_rails,
            ..PROFILE
        };
        let report = resolve_compatibility::<16>(&profile, &REQUIREMENTS);
        assert_eq!(report.status(), CompatibilityStatus::Indeterminate);
        assert!(report.contains_code(DiagnosticCode::RailVoltageUnknown));
        assert!(report.contains_code(DiagnosticCode::IsolationUnknown));
        assert!(require_compatible(&report).is_err());
    }

    #[test]
    fn resource_budget_overrun_is_rejected() {
        let profile = CompatibilityProfile {
            resources: Some(ResourceBudget {
                required_ram_bytes: None,
                available_ram_bytes: Some(32_768),
                required_flash_bytes: None,
                available_flash_bytes: Some(262_144),
            }),
            ..PROFILE
        };
        let requirements = ApplicationRequirements {
            resources: Some(ResourceBudget {
                required_ram_bytes: Some(65_536),
                available_ram_bytes: None,
                required_flash_bytes: None,
                available_flash_bytes: None,
            }),
            ..REQUIREMENTS
        };
        let report = resolve_compatibility::<16>(&profile, &requirements);
        assert!(report.contains_code(DiagnosticCode::ResourceBudgetExceeded));
        assert_eq!(report.status(), CompatibilityStatus::Incompatible);
    }
    #[test]
    fn clock_timer_and_dma_requirements_are_enforced() {
        let reduced_hardware = HardwareProfile {
            capabilities: CapabilitySet::EMPTY.with(PlatformCapability::Spi),
            ..HARDWARE
        };
        let slow_clocks = [ClockDomain {
            frequency_hz: Some(1_000_000),
            ..CLOCKS[0]
        }];
        let profile = CompatibilityProfile {
            hardware: &reduced_hardware,
            clocks: &slow_clocks,
            ..PROFILE
        };
        let report = resolve_compatibility::<16>(&profile, &REQUIREMENTS);
        assert!(report.contains_code(DiagnosticCode::ClockFrequencyInsufficient));
        assert!(report.contains_code(DiagnosticCode::MissingTimerCapture));
        assert!(report.contains_code(DiagnosticCode::MissingDma));
        assert_eq!(report.status(), CompatibilityStatus::Incompatible);
    }

    #[test]
    fn voltage_power_sequence_and_isolation_constraints_are_enforced() {
        let unsafe_rail = [PowerRail {
            voltage_mv: Some(2500),
            logic_min_mv: Some(1500),
            logic_max_mv: Some(2500),
            sequence_order: Some(0),
            isolated: Some(false),
            ..RAILS[0]
        }];
        let profile = CompatibilityProfile {
            rails: &unsafe_rail,
            ..PROFILE
        };
        let report = resolve_compatibility::<16>(&profile, &REQUIREMENTS);
        assert!(report.contains_code(DiagnosticCode::RailVoltageOutOfRange));
        assert!(report.contains_code(DiagnosticCode::LogicLevelIncompatible));
        assert!(report.contains_code(DiagnosticCode::PowerSequenceInsufficient));
        assert!(report.contains_code(DiagnosticCode::IsolationMissing));
        assert_eq!(report.status(), CompatibilityStatus::Incompatible);
    }

    #[test]
    fn diagnostic_capacity_exhaustion_fails_closed() {
        let features = [FeatureRequirement {
            name: "ble-radio",
            capability: PlatformCapability::BleRadio,
            optional: false,
        }];
        let requirements = ApplicationRequirements {
            features: &features,
            ..REQUIREMENTS
        };
        let report = resolve_compatibility::<0>(&PROFILE, &requirements);
        assert!(report.overflowed());
        assert_eq!(report.status(), CompatibilityStatus::Incompatible);
        assert!(require_compatible(&report).is_err());
    }

    #[test]
    fn missing_bus_clock_and_power_rail_are_rejected() {
        let profile = CompatibilityProfile {
            buses: &[],
            clocks: &[],
            rails: &[],
            ..PROFILE
        };
        let report = resolve_compatibility::<16>(&profile, &REQUIREMENTS);
        assert!(report.contains_code(DiagnosticCode::MissingBus));
        assert!(report.contains_code(DiagnosticCode::MissingClock));
        assert!(report.contains_code(DiagnosticCode::MissingPowerRail));
        assert_eq!(report.status(), CompatibilityStatus::Incompatible);
    }

    #[test]
    fn mismatched_bus_interface_is_rejected() {
        let wrong_bus = [BusDescriptor {
            interface: Interface::I2c,
            ..BUSES[0]
        }];
        let profile = CompatibilityProfile {
            buses: &wrong_bus,
            ..PROFILE
        };
        let report = resolve_compatibility::<8>(&profile, &REQUIREMENTS);
        assert!(report.contains_code(DiagnosticCode::UnsupportedBusInterface));
        assert_eq!(report.status(), CompatibilityStatus::Incompatible);
    }

    #[test]
    fn missing_bus_assignment_is_indeterminate() {
        let devices = [DeviceRequirement {
            role: "ppg",
            optional: false,
            bus_id: None,
            interface: Some(Interface::Spi),
            min_bus_frequency_hz: Some(1_000_000),
            clock_id: None,
            min_clock_frequency_hz: None,
            requires_timer_capture: false,
            requires_dma: false,
            rail_id: None,
            min_rail_voltage_mv: None,
            max_rail_voltage_mv: None,
            min_logic_voltage_mv: None,
            max_logic_voltage_mv: None,
            minimum_power_sequence: None,
            requires_isolation: false,
        }];
        let requirements = ApplicationRequirements {
            base: BASE_REQUIREMENTS,
            devices: &devices,
            features: &[],
            resources: None,
        };
        let report = resolve_compatibility::<16>(&PROFILE, &requirements);
        assert_eq!(report.status(), CompatibilityStatus::Indeterminate);
        assert!(report.contains_code(DiagnosticCode::BusAssignmentUnknown));
    }

    #[test]
    fn missing_power_rail_assignment_is_indeterminate() {
        let devices = [DeviceRequirement {
            role: "ppg",
            optional: false,
            bus_id: None,
            interface: None,
            min_bus_frequency_hz: None,
            clock_id: None,
            min_clock_frequency_hz: None,
            requires_timer_capture: false,
            requires_dma: false,
            rail_id: None,
            min_rail_voltage_mv: Some(1_800),
            max_rail_voltage_mv: Some(3_300),
            min_logic_voltage_mv: None,
            max_logic_voltage_mv: None,
            minimum_power_sequence: None,
            requires_isolation: false,
        }];
        let requirements = ApplicationRequirements {
            base: BASE_REQUIREMENTS,
            devices: &devices,
            features: &[],
            resources: None,
        };
        let report = resolve_compatibility::<16>(&PROFILE, &requirements);
        assert_eq!(report.status(), CompatibilityStatus::Indeterminate);
        assert!(report.contains_code(DiagnosticCode::PowerRailAssignmentUnknown));
    }
}
