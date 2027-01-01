//! Command bridge for the shared Rust core validator and protocol codec.

use std::fmt::Write as _;
use std::io::{self, BufRead};

use helmet_core::{
    validate_observation, validate_sequence, validate_timestamp, InputStatus, SampleCursor,
    SequenceNumber, TimestampMicros,
};
use helmet_hal::{ImuSample, PpgSample, SampleMetadata, SampleRead};
use helmet_proto::{decode_frame, encode_frame, FrameHeader, MAX_FRAME_LEN, MAX_PAYLOAD_LEN};

fn input_status(code: u8) -> Option<InputStatus> {
    match code {
        0 => Some(InputStatus::Valid),
        1 => Some(InputStatus::Fault),
        2 => Some(InputStatus::Missing),
        3 => Some(InputStatus::Stale),
        4 => Some(InputStatus::Saturated),
        5 => Some(InputStatus::Invalid),
        6 => Some(InputStatus::TransportFault),
        7 => Some(InputStatus::DeviceFault),
        8 => Some(InputStatus::FifoOverrun),
        _ => None,
    }
}

fn status_code(status: InputStatus) -> u8 {
    match status {
        InputStatus::Valid => 0,
        InputStatus::Fault => 1,
        InputStatus::Missing => 2,
        InputStatus::Stale => 3,
        InputStatus::Saturated => 4,
        InputStatus::Invalid => 5,
        InputStatus::TransportFault => 6,
        InputStatus::DeviceFault => 7,
        InputStatus::FifoOverrun => 8,
    }
}

fn error_code(error: helmet_core::ProcessingError) -> i32 {
    match error {
        helmet_core::ProcessingError::InputFault(status) => {
            let code = match status {
                InputStatus::Valid => 0,
                InputStatus::Fault => 1,
                InputStatus::Missing => 2,
                InputStatus::Stale => 3,
                InputStatus::Saturated => 4,
                InputStatus::Invalid => 5,
                InputStatus::TransportFault => 6,
                InputStatus::DeviceFault => 7,
                InputStatus::FifoOverrun => 8,
            };
            100 + code
        }
        helmet_core::ProcessingError::NonMonotonicTimestamp => 20,
        helmet_core::ProcessingError::NonIncreasingSequence => 21,
    }
}

fn evaluate_line(line: &str) -> i32 {
    let mut fields = line.split_ascii_whitespace();

    let mode = match fields.next() {
        Some("v1") => false,
        Some("t1") => true,
        _ => return -1,
    };

    let has_previous = match fields.next().and_then(|value| value.parse::<u8>().ok()) {
        Some(value @ 0..=1) => value == 1,
        _ => return -1,
    };
    let previous_timestamp = match fields.next().and_then(|value| value.parse::<u64>().ok()) {
        Some(value) => value,
        None => return -1,
    };
    let previous_sequence = match fields.next().and_then(|value| value.parse::<u64>().ok()) {
        Some(value) => value,
        None => return -1,
    };
    let current_timestamp = match fields.next().and_then(|value| value.parse::<u64>().ok()) {
        Some(value) => value,
        None => return -1,
    };
    let current_sequence = match fields.next().and_then(|value| value.parse::<u64>().ok()) {
        Some(value) => value,
        None => return -1,
    };
    let status_code = match fields.next().and_then(|value| value.parse::<u8>().ok()) {
        Some(value) => value,
        None => return -1,
    };

    if fields.next().is_some() {
        return -1;
    }

    let status = match input_status(status_code) {
        Some(status) => status,
        None => return -1,
    };
    let previous = if has_previous {
        Some(SampleCursor {
            timestamp: TimestampMicros(previous_timestamp),
            sequence: SequenceNumber(previous_sequence),
        })
    } else {
        None
    };
    let current = SampleCursor {
        timestamp: TimestampMicros(current_timestamp),
        sequence: SequenceNumber(current_sequence),
    };

    // Trace replay validates ordering for every row, including rows whose
    // InputStatus is non-valid. The existing v1 command retains its historical
    // fault-first behavior for compatibility.
    if mode {
        if let Some(previous) = previous {
            if validate_timestamp(previous.timestamp, current.timestamp).is_err() {
                return 20;
            }
            if validate_sequence(previous.sequence, current.sequence).is_err() {
                return 21;
            }
        }
    }

    match validate_observation(previous, current, status) {
        Ok(()) => 0,
        Err(error) => error_code(error),
    }
}

fn replay_line(line: &str) -> Option<String> {
    let mut fields = line.split_ascii_whitespace();
    if fields.next()? != "r1" {
        return None;
    }
    let modality = fields.next()?;
    let read_kind = fields.next()?;
    let timestamp = fields.next()?.parse::<u64>().ok()?;
    let sequence = fields.next()?.parse::<u64>().ok()?;
    let status = input_status(fields.next()?.parse::<u8>().ok()?)?;
    let configuration_id = fields.next()?.parse::<u32>().ok()?;

    match (modality, read_kind) {
        ("ppg", "sample") => {
            let channel_id = fields.next()?.parse::<u8>().ok()?;
            let led_slot_id = fields.next()?.parse::<u8>().ok()?;
            let raw_count = fields.next()?.parse::<u32>().ok()?;
            if fields.next().is_some() {
                return None;
            }
            let read = SampleRead::Sample(PpgSample {
                metadata: SampleMetadata {
                    timestamp: TimestampMicros(timestamp),
                    sequence: SequenceNumber(sequence),
                    status,
                },
                channel_id,
                led_slot_id,
                raw_count,
                configuration_id,
            });
            match read {
                SampleRead::Sample(sample) => Some(format!(
                    "ok ppg sample {} {} {} {} {} {} {}",
                    sample.metadata.timestamp.0,
                    sample.metadata.sequence.0,
                    status_code(sample.metadata.status),
                    sample.configuration_id,
                    sample.channel_id,
                    sample.led_slot_id,
                    sample.raw_count,
                )),
                SampleRead::Unavailable(_) => None,
            }
        }
        ("ppg", "unavailable") => {
            if status == InputStatus::Valid || fields.next().is_some() {
                return None;
            }
            let read: SampleRead<PpgSample> = SampleRead::Unavailable(status);
            match read {
                SampleRead::Unavailable(actual) => Some(format!(
                    "ok ppg unavailable {timestamp} {sequence} {} {configuration_id}",
                    status_code(actual),
                )),
                SampleRead::Sample(_) => None,
            }
        }
        ("imu", "sample") => {
            let acceleration_counts = [
                fields.next()?.parse::<i16>().ok()?,
                fields.next()?.parse::<i16>().ok()?,
                fields.next()?.parse::<i16>().ok()?,
            ];
            let angular_rate_counts = [
                fields.next()?.parse::<i16>().ok()?,
                fields.next()?.parse::<i16>().ok()?,
                fields.next()?.parse::<i16>().ok()?,
            ];
            if fields.next().is_some() {
                return None;
            }
            let read = SampleRead::Sample(ImuSample {
                metadata: SampleMetadata {
                    timestamp: TimestampMicros(timestamp),
                    sequence: SequenceNumber(sequence),
                    status,
                },
                acceleration_counts,
                angular_rate_counts,
                configuration_id,
            });
            match read {
                SampleRead::Sample(sample) => Some(format!(
                    "ok imu sample {} {} {} {} {} {} {} {} {} {}",
                    sample.metadata.timestamp.0,
                    sample.metadata.sequence.0,
                    status_code(sample.metadata.status),
                    sample.configuration_id,
                    sample.acceleration_counts[0],
                    sample.acceleration_counts[1],
                    sample.acceleration_counts[2],
                    sample.angular_rate_counts[0],
                    sample.angular_rate_counts[1],
                    sample.angular_rate_counts[2],
                )),
                SampleRead::Unavailable(_) => None,
            }
        }
        ("imu", "unavailable") => {
            if status == InputStatus::Valid || fields.next().is_some() {
                return None;
            }
            let read: SampleRead<ImuSample> = SampleRead::Unavailable(status);
            match read {
                SampleRead::Unavailable(actual) => Some(format!(
                    "ok imu unavailable {timestamp} {sequence} {} {configuration_id}",
                    status_code(actual),
                )),
                SampleRead::Sample(_) => None,
            }
        }
        _ => None,
    }
}

fn parse_hex(value: &str, max_bytes: usize) -> Option<Vec<u8>> {
    if value.is_empty() || value.len() % 2 != 0 || value.len() / 2 > max_bytes {
        return None;
    }
    let mut bytes = Vec::with_capacity(value.len() / 2);
    for pair in value.as_bytes().chunks_exact(2) {
        let pair = core::str::from_utf8(pair).ok()?;
        bytes.push(u8::from_str_radix(pair, 16).ok()?);
    }
    Some(bytes)
}

fn encode_hex(bytes: &[u8]) -> String {
    let mut output = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        let _ = write!(&mut output, "{byte:02x}");
    }
    output
}

fn protocol_line(line: &str) -> Option<String> {
    let mut fields = line.split_ascii_whitespace();
    match fields.next()? {
        "encode" => {
            let key: [u8; 32] = parse_hex(fields.next()?, 32)?.try_into().ok()?;
            let device_id = fields.next()?.parse::<u64>().ok()?;
            let key_epoch = fields.next()?.parse::<u32>().ok()?;
            let sequence = fields.next()?.parse::<u64>().ok()?;
            let monotonic_timestamp_us = fields.next()?.parse::<u64>().ok()?;
            let payload = parse_hex(fields.next()?, MAX_PAYLOAD_LEN)?;
            if fields.next().is_some() {
                return None;
            }
            let header = FrameHeader {
                device_id,
                key_epoch,
                sequence,
                monotonic_timestamp_us,
            };
            let mut frame = [0u8; MAX_FRAME_LEN];
            let length = encode_frame(&key, header, &payload, &mut frame).ok()?;
            Some(format!("ok:{}", encode_hex(&frame[..length])))
        }
        "decode" => {
            let key: [u8; 32] = parse_hex(fields.next()?, 32)?.try_into().ok()?;
            let frame = parse_hex(fields.next()?, MAX_FRAME_LEN)?;
            if fields.next().is_some() {
                return None;
            }
            let mut plaintext = [0u8; MAX_PAYLOAD_LEN];
            let decoded = decode_frame(&key, &frame, &mut plaintext).ok()?;
            Some(format!(
                "ok:{}:{}:{}:{}:{}:{}",
                decoded.header.device_id,
                decoded.header.key_epoch,
                decoded.header.sequence,
                decoded.header.monotonic_timestamp_us,
                decoded.message_type,
                encode_hex(decoded.payload),
            ))
        }
        _ => None,
    }
}

const RESOLVER_SCHEMA_VERSION: u64 = 1;
const RESOLVER_VERSION: &str = "1.1.0";
const MAX_RESOLVER_REQUEST_BYTES: u64 = 1_000_000;
const MAX_RESOLVER_RESPONSE_BYTES: usize = 64_000;
const MAX_RESOLVER_ITEMS: usize = 256;
const MAX_RESOLVER_DIAGNOSTICS: usize = 64;

fn required_value<'a>(
    value: &'a serde_json::Value,
    key: &str,
) -> Result<&'a serde_json::Value, String> {
    value
        .get(key)
        .ok_or_else(|| format!("missing field: {key}"))
}

fn required_string<'a>(value: &'a serde_json::Value, key: &str) -> Result<&'a str, String> {
    required_value(value, key)?
        .as_str()
        .filter(|item| !item.is_empty())
        .ok_or_else(|| format!("field {key} must be a non-empty string"))
}

fn optional_string<'a>(value: &'a serde_json::Value, key: &str) -> Result<Option<&'a str>, String> {
    match value.get(key) {
        None | Some(serde_json::Value::Null) => Ok(None),
        Some(item) => item
            .as_str()
            .map(Some)
            .ok_or_else(|| format!("field {key} must be a string when present")),
    }
}

fn optional_u32(value: &serde_json::Value, key: &str) -> Result<Option<u32>, String> {
    match value.get(key) {
        None | Some(serde_json::Value::Null) => Ok(None),
        Some(item) => item
            .as_u64()
            .and_then(|number| u32::try_from(number).ok())
            .map(Some)
            .ok_or_else(|| format!("field {key} must be a non-negative 32-bit integer")),
    }
}

fn optional_bool(value: &serde_json::Value, key: &str) -> Result<bool, String> {
    match value.get(key) {
        None => Ok(false),
        Some(item) => item
            .as_bool()
            .ok_or_else(|| format!("field {key} must be a boolean")),
    }
}

fn array_field<'a>(
    value: &'a serde_json::Value,
    key: &str,
) -> Result<&'a [serde_json::Value], String> {
    let array = required_value(value, key)?
        .as_array()
        .ok_or_else(|| format!("field {key} must be an array"))?;
    if array.len() > MAX_RESOLVER_ITEMS {
        return Err(format!("field {key} exceeds the item limit"));
    }
    Ok(array.as_slice())
}

fn optional_array<'a>(
    value: &'a serde_json::Value,
    key: &str,
) -> Result<&'a [serde_json::Value], String> {
    match value.get(key) {
        None => Ok(&[]),
        Some(item) => {
            let array = item
                .as_array()
                .ok_or_else(|| format!("field {key} must be an array"))?;
            if array.len() > MAX_RESOLVER_ITEMS {
                return Err(format!("field {key} exceeds the item limit"));
            }
            Ok(array.as_slice())
        }
    }
}

fn has_only_keys(value: &serde_json::Value, allowed: &[&str]) -> bool {
    value
        .as_object()
        .map(|object| object.keys().all(|key| allowed.contains(&key.as_str())))
        .unwrap_or(false)
}

fn parse_revision(value: &serde_json::Value) -> Option<&str> {
    let revision = value.get("revision")?;
    if revision.get("state")?.as_str()? == "KNOWN" {
        revision.get("value")?.as_str()
    } else {
        None
    }
}

fn parse_identity(
    value: &serde_json::Value,
) -> Result<helmet_hal::platform::ComponentIdentity<'_>, String> {
    Ok(helmet_hal::platform::ComponentIdentity {
        vendor: required_string(value, "vendor")?,
        model: required_string(value, "model")?,
        revision: parse_revision(value),
    })
}

fn parse_interface(value: &str) -> Result<helmet_hal::platform::compatibility::Interface, String> {
    use helmet_hal::platform::compatibility::Interface;
    match value {
        "spi" => Ok(Interface::Spi),
        "i2c" => Ok(Interface::I2c),
        "i3c" => Ok(Interface::I3c),
        "uart" => Ok(Interface::Uart),
        "usb" => Ok(Interface::Usb),
        "ble" => Ok(Interface::Ble),
        "irda_sir" => Ok(Interface::IrdaSir),
        "gpio" => Ok(Interface::Gpio),
        "other" => Ok(Interface::Other),
        _ => Ok(Interface::Other),
    }
}

fn parse_driver_version(
    value: &str,
    field: &str,
) -> Result<helmet_hal::platform::driver_catalog::DriverVersion, String> {
    use helmet_hal::platform::driver_catalog::DriverVersion;
    let parts: Vec<&str> = value.split('.').collect();
    if parts.len() != 3
        || parts
            .iter()
            .any(|part| part.is_empty() || (part.len() > 1 && part.starts_with('0')))
    {
        return Err(format!(
            "{field} must be an exact three-part numeric version"
        ));
    }
    let major = parts[0]
        .parse::<u16>()
        .map_err(|_| format!("{field} major version is out of range"))?;
    let minor = parts[1]
        .parse::<u16>()
        .map_err(|_| format!("{field} minor version is out of range"))?;
    let patch = parts[2]
        .parse::<u16>()
        .map_err(|_| format!("{field} patch version is out of range"))?;
    Ok(DriverVersion::new(major, minor, patch))
}

fn driver_interface_name(value: &helmet_hal::platform::compatibility::Interface) -> &'static str {
    use helmet_hal::platform::compatibility::Interface;
    match value {
        Interface::Spi => "spi",
        Interface::I2c => "i2c",
        Interface::I3c => "i3c",
        Interface::Uart => "uart",
        Interface::Usb => "usb",
        Interface::Ble => "ble",
        Interface::IrdaSir => "irda_sir",
        Interface::Gpio => "gpio",
        Interface::Other => "other",
    }
}

fn driver_conformance_name(
    value: &helmet_hal::platform::driver_catalog::DriverConformance,
) -> &'static str {
    use helmet_hal::platform::driver_catalog::DriverConformance;
    match value {
        DriverConformance::Unverified => "UNVERIFIED",
        DriverConformance::InterfaceContract => "INTERFACE_CONTRACT",
        DriverConformance::HostTested => "HOST_TESTED",
        DriverConformance::TargetTested => "TARGET_TESTED",
    }
}

fn parse_driver_conformance(
    value: &str,
) -> Result<helmet_hal::platform::driver_catalog::DriverConformance, String> {
    use helmet_hal::platform::driver_catalog::DriverConformance;
    match value {
        "UNVERIFIED" => Ok(DriverConformance::Unverified),
        "INTERFACE_CONTRACT" => Ok(DriverConformance::InterfaceContract),
        "HOST_TESTED" => Ok(DriverConformance::HostTested),
        "TARGET_TESTED" => Ok(DriverConformance::TargetTested),
        _ => Err("minimum_conformance is invalid".to_owned()),
    }
}

fn parse_capability(value: &str) -> Result<helmet_hal::platform::PlatformCapability, String> {
    use helmet_hal::platform::PlatformCapability as Capability;
    match value {
        "spi" => Ok(Capability::Spi),
        "i2c" => Ok(Capability::I2c),
        "i3c" => Ok(Capability::I3c),
        "uart" => Ok(Capability::Uart),
        "gpio_input" => Ok(Capability::GpioInput),
        "gpio_output" => Ok(Capability::GpioOutput),
        "interrupt" => Ok(Capability::Interrupt),
        "timer_capture" => Ok(Capability::TimerCapture),
        "timer_compare" => Ok(Capability::TimerOutput),
        "dma" => Ok(Capability::Dma),
        "monotonic_clock" => Ok(Capability::MonotonicClock),
        "watchdog" => Ok(Capability::Watchdog),
        "nonvolatile_storage" => Ok(Capability::NonvolatileStorage),
        "power_control" => Ok(Capability::PowerControl),
        "adc" => Ok(Capability::Adc),
        "pwm" => Ok(Capability::Pwm),
        "usb" => Ok(Capability::Usb),
        "ble_radio" => Ok(Capability::BleRadio),
        "irda_sir" => Ok(Capability::IrdaSir),
        _ => Err(format!("unsupported platform capability: {value}")),
    }
}

fn capability_set(
    values: &[serde_json::Value],
) -> Result<helmet_hal::platform::CapabilitySet, String> {
    let mut result = helmet_hal::platform::CapabilitySet::EMPTY;
    for value in values {
        let name = value
            .as_str()
            .ok_or_else(|| "capability names must be strings".to_owned())?;
        result = result.with(parse_capability(name)?);
    }
    Ok(result)
}

fn interface_capability(
    interface: helmet_hal::platform::compatibility::Interface,
    direction: Option<&str>,
) -> helmet_hal::platform::CapabilitySet {
    use helmet_hal::platform::compatibility::Interface;
    use helmet_hal::platform::{CapabilitySet, PlatformCapability as Capability};
    match interface {
        Interface::Spi => CapabilitySet::EMPTY.with(Capability::Spi),
        Interface::I2c => CapabilitySet::EMPTY.with(Capability::I2c),
        Interface::I3c => CapabilitySet::EMPTY.with(Capability::I3c),
        Interface::Uart => CapabilitySet::EMPTY.with(Capability::Uart),
        Interface::Usb => CapabilitySet::EMPTY.with(Capability::Usb),
        Interface::Ble => CapabilitySet::EMPTY.with(Capability::BleRadio),
        Interface::IrdaSir => CapabilitySet::EMPTY.with(Capability::IrdaSir),
        Interface::Gpio => match direction {
            Some("input") => CapabilitySet::EMPTY.with(Capability::GpioInput),
            Some("output") => CapabilitySet::EMPTY.with(Capability::GpioOutput),
            _ => CapabilitySet::EMPTY
                .with(Capability::GpioInput)
                .with(Capability::GpioOutput),
        },
        Interface::Other => CapabilitySet::EMPTY,
    }
}

fn volts_to_millivolts(value: Option<&serde_json::Value>) -> Option<u32> {
    let volts = value?.as_f64()?;
    if !volts.is_finite() || volts <= 0.0 || volts > 4_294_967.0 {
        return None;
    }
    let millivolts = volts * 1_000.0;
    let rounded = millivolts.round();
    if (millivolts - rounded).abs() > 0.001 {
        return None;
    }
    Some(rounded as u32)
}

fn isolation_for_rail(profile: &serde_json::Value, rail_id: &str) -> Result<Option<bool>, String> {
    for domain in optional_array(profile, "isolation_domains")? {
        let members = optional_array(domain, "members")?;
        if members
            .iter()
            .any(|member| member.as_str() == Some(rail_id))
        {
            return Ok(Some(optional_bool(domain, "isolation_required")?));
        }
    }
    Ok(None)
}

fn diagnostic_code(code: helmet_hal::platform::profile_validation::DiagnosticCode) -> &'static str {
    use helmet_hal::platform::profile_validation::DiagnosticCode as Code;
    match code {
        Code::InvalidBaseProfile => "INVALID_BASE_PROFILE",
        Code::MissingRequiredCapability => "MISSING_REQUIRED_CAPABILITY",
        Code::MissingRequiredRole => "MISSING_REQUIRED_ROLE",
        Code::OptionalRoleUnavailable => "OPTIONAL_ROLE_UNAVAILABLE",
        Code::MissingBus => "MISSING_BUS",
        Code::UnsupportedBusInterface => "UNSUPPORTED_BUS_INTERFACE",
        Code::UnknownInterface => "UNKNOWN_INTERFACE",
        Code::BusFrequencyUnknown => "BUS_FREQUENCY_UNKNOWN",
        Code::BusFrequencyInsufficient => "BUS_FREQUENCY_INSUFFICIENT",
        Code::DuplicateBusId => "DUPLICATE_BUS_ID",
        Code::PinConflict => "PIN_CONFLICT",
        Code::MissingClock => "MISSING_CLOCK",
        Code::ClockFrequencyUnknown => "CLOCK_FREQUENCY_UNKNOWN",
        Code::ClockFrequencyInsufficient => "CLOCK_FREQUENCY_INSUFFICIENT",
        Code::MissingTimerCapture => "MISSING_TIMER_CAPTURE",
        Code::MissingDma => "MISSING_DMA",
        Code::MissingPowerRail => "MISSING_POWER_RAIL",
        Code::RailVoltageUnknown => "RAIL_VOLTAGE_UNKNOWN",
        Code::RailVoltageOutOfRange => "RAIL_VOLTAGE_OUT_OF_RANGE",
        Code::LogicLevelUnknown => "LOGIC_LEVEL_UNKNOWN",
        Code::LogicLevelIncompatible => "LOGIC_LEVEL_INCOMPATIBLE",
        Code::PowerSequenceUnknown => "POWER_SEQUENCE_UNKNOWN",
        Code::PowerSequenceInsufficient => "POWER_SEQUENCE_INSUFFICIENT",
        Code::IsolationUnknown => "ISOLATION_UNKNOWN",
        Code::IsolationMissing => "ISOLATION_MISSING",
        Code::MissingRequiredFeature => "MISSING_REQUIRED_FEATURE",
        Code::OptionalFeatureUnavailable => "OPTIONAL_FEATURE_UNAVAILABLE",
        Code::DuplicateClockId => "DUPLICATE_CLOCK_ID",
        Code::DuplicatePowerRailId => "DUPLICATE_POWER_RAIL_ID",
        Code::ResourceBudgetExceeded => "RESOURCE_BUDGET_EXCEEDED",
        Code::ResourceBudgetUnknown => "RESOURCE_BUDGET_UNKNOWN",
        Code::BusAssignmentUnknown => "BUS_ASSIGNMENT_UNKNOWN",
        Code::PowerRailAssignmentUnknown => "POWER_RAIL_ASSIGNMENT_UNKNOWN",
    }
}

fn resolve_json_request(request: &serde_json::Value) -> Result<serde_json::Value, String> {
    use helmet_hal::platform::compatibility::{
        resolve_compatibility, ApplicationRequirements, BusDescriptor, ClockDomain,
        CompatibilityProfile, DeviceRequirement, FeatureRequirement, PinAssignment, PowerRail,
        ResourceBudget,
    };
    use helmet_hal::platform::driver_catalog::{
        DriverCatalog, DriverQuery, BUILTIN_DRIVER_CATALOG,
    };
    use helmet_hal::platform::profile_validation::{CompatibilityStatus, DiagnosticSeverity};
    use helmet_hal::platform::{
        CapabilitySet, DeviceDescriptor, HardwareProfile, ProfileRequirements,
    };
    use helmet_mock_adapters::{
        DeviceBindingRequest, MockAdapterKind, ProfileMockResolver, ProfileRevisionRef,
    };
    use std::collections::BTreeSet;

    if required_value(request, "schema_version")?.as_u64() != Some(RESOLVER_SCHEMA_VERSION) {
        return Err("unsupported resolver request schema version".to_owned());
    }
    if required_string(request, "resolver_version")? != RESOLVER_VERSION {
        return Err("resolver version mismatch".to_owned());
    }
    let profile_digest = required_string(request, "profile_sha256")?;
    if profile_digest.len() != 64
        || !profile_digest
            .bytes()
            .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
    {
        return Err("profile_sha256 must be a lowercase SHA-256 digest".to_owned());
    }
    let profile = required_value(request, "profile")?;
    if required_value(profile, "schema_version")?.as_u64() != Some(1) {
        return Err("unsupported hardware profile schema version".to_owned());
    }

    let available_capabilities = capability_set(array_field(
        required_value(profile, "capabilities")?,
        "available",
    )?)?;
    let devices_json = array_field(profile, "devices")?;
    let mut device_descriptors = Vec::with_capacity(devices_json.len());
    let mut device_requirements = Vec::new();

    for device in devices_json {
        let driver = required_value(device, "driver")?;
        let interfaces = array_field(device, "interfaces")?;
        if interfaces.is_empty() {
            return Err("every device must declare at least one interface".to_owned());
        }
        let mut required_capabilities = CapabilitySet::EMPTY;
        let role = required_string(device, "role")?;
        let electrical = device.get("electrical");
        let supply = electrical.and_then(|value| value.get("supply_voltage_v"));
        let io_voltage = electrical.and_then(|value| value.get("io_voltage_v"));
        let rail_id = match electrical {
            Some(value) => optional_string(value, "power_rail_id")?,
            None => None,
        };
        let min_rail_voltage_mv = volts_to_millivolts(supply.and_then(|value| value.get("min")));
        let max_rail_voltage_mv = volts_to_millivolts(supply.and_then(|value| value.get("max")));
        let min_logic_voltage_mv =
            volts_to_millivolts(io_voltage.and_then(|value| value.get("min")));
        let max_logic_voltage_mv =
            volts_to_millivolts(io_voltage.and_then(|value| value.get("max")));
        let requires_isolation = match electrical {
            Some(value) => optional_bool(value, "isolation_required")?,
            None => false,
        };

        for (index, interface_value) in interfaces.iter().enumerate() {
            let interface = parse_interface(required_string(interface_value, "kind")?)?;
            let direction = optional_string(interface_value, "direction")?;
            required_capabilities =
                required_capabilities.union(interface_capability(interface, direction));
            device_requirements.push(DeviceRequirement {
                role,
                optional: false,
                bus_id: optional_string(interface_value, "bus_id")?,
                interface: Some(interface),
                min_bus_frequency_hz: optional_u32(interface_value, "clock_hz")?,
                clock_id: None,
                min_clock_frequency_hz: None,
                requires_timer_capture: false,
                requires_dma: false,
                rail_id: if index == 0 { rail_id } else { None },
                min_rail_voltage_mv: if index == 0 {
                    min_rail_voltage_mv
                } else {
                    None
                },
                max_rail_voltage_mv: if index == 0 {
                    max_rail_voltage_mv
                } else {
                    None
                },
                min_logic_voltage_mv: if index == 0 {
                    min_logic_voltage_mv
                } else {
                    None
                },
                max_logic_voltage_mv: if index == 0 {
                    max_logic_voltage_mv
                } else {
                    None
                },
                minimum_power_sequence: None,
                requires_isolation: index == 0 && requires_isolation,
            });
        }

        device_descriptors.push(DeviceDescriptor {
            instance_id: required_string(device, "device_id")?,
            role,
            identity: parse_identity(device)?,
            driver_id: required_string(driver, "id")?,
            driver_version: required_string(driver, "version")?,
            required_capabilities,
        });
    }

    let hardware = HardwareProfile {
        schema_version: u16::try_from(
            required_value(profile, "schema_version")?
                .as_u64()
                .unwrap_or(0),
        )
        .map_err(|_| "hardware profile schema version is out of range".to_owned())?,
        profile_id: required_string(profile, "profile_id")?,
        board: parse_identity(required_value(profile, "board")?)?,
        processor: parse_identity(required_value(profile, "processor")?)?,
        capabilities: available_capabilities,
        devices: &device_descriptors,
    };

    let mut buses = Vec::new();
    for bus in array_field(profile, "bus_topology")? {
        buses.push(BusDescriptor {
            id: required_string(bus, "bus_id")?,
            interface: parse_interface(required_string(bus, "kind")?)?,
            max_frequency_hz: optional_u32(bus, "frequency_hz")?,
        });
    }

    let mut pins = Vec::new();
    for pin in array_field(profile, "pin_assignments")? {
        pins.push(PinAssignment {
            pin_id: required_string(pin, "pin_id")?,
            owner_role: "profile",
            signal: required_string(pin, "signal")?,
            voltage_domain: required_string(pin, "voltage_domain")?,
        });
    }

    let mut clocks = Vec::new();
    for clock in array_field(profile, "clock_domains")? {
        clocks.push(ClockDomain {
            id: required_string(clock, "clock_id")?,
            frequency_hz: optional_u32(clock, "frequency_hz")?,
        });
    }

    let mut rails = Vec::new();
    for rail in array_field(profile, "power_rails")? {
        let rail_id = required_string(rail, "rail_id")?;
        let sequence_order =
            optional_u32(rail, "sequence_order")?.and_then(|value| u8::try_from(value).ok());
        rails.push(PowerRail {
            id: rail_id,
            voltage_mv: volts_to_millivolts(rail.get("voltage_v")),
            logic_min_mv: None,
            logic_max_mv: None,
            sequence_order,
            isolated: isolation_for_rail(profile, rail_id)?,
        });
    }

    let requirements_json = request
        .get("requirements")
        .unwrap_or(&serde_json::Value::Null);
    if !requirements_json.is_null()
        && !has_only_keys(
            requirements_json,
            &[
                "required_device_roles",
                "required_capabilities",
                "optional_capabilities",
                "devices",
                "resources",
                "driver_query",
            ],
        )
    {
        return Err("requirements contains unknown fields".to_owned());
    }
    let required_roles_json = optional_array(requirements_json, "required_device_roles")?;
    if required_roles_json.len() > 128 {
        return Err("required_device_roles exceeds the item limit".to_owned());
    }
    let required_roles: Vec<&str> = required_roles_json
        .iter()
        .map(|value| {
            value
                .as_str()
                .ok_or_else(|| "required device roles must be strings".to_owned())
        })
        .collect::<Result<_, _>>()?;
    let required_capabilities: BTreeSet<&str> =
        array_field(required_value(profile, "capabilities")?, "required")?
            .iter()
            .map(|value| {
                value
                    .as_str()
                    .ok_or_else(|| "required capabilities must be strings".to_owned())
            })
            .collect::<Result<_, _>>()?;
    let requested_required: BTreeSet<&str> =
        optional_array(requirements_json, "required_capabilities")?
            .iter()
            .map(|value| {
                value
                    .as_str()
                    .ok_or_else(|| "required capabilities must be strings".to_owned())
            })
            .collect::<Result<_, _>>()?;
    let optional_capabilities: BTreeSet<&str> =
        array_field(required_value(profile, "capabilities")?, "optional")?
            .iter()
            .map(|value| {
                value
                    .as_str()
                    .ok_or_else(|| "optional capabilities must be strings".to_owned())
            })
            .collect::<Result<_, _>>()?;
    let requested_optional: BTreeSet<&str> =
        optional_array(requirements_json, "optional_capabilities")?
            .iter()
            .map(|value| {
                value
                    .as_str()
                    .ok_or_else(|| "optional capabilities must be strings".to_owned())
            })
            .collect::<Result<_, _>>()?;

    let mut features = Vec::new();
    for name in required_capabilities.union(&requested_required) {
        features.push(FeatureRequirement {
            name,
            capability: parse_capability(name)?,
            optional: false,
        });
    }
    for name in optional_capabilities.union(&requested_optional) {
        if !required_capabilities.contains(name) && !requested_required.contains(name) {
            features.push(FeatureRequirement {
                name,
                capability: parse_capability(name)?,
                optional: true,
            });
        }
    }

    let requested_devices = optional_array(requirements_json, "devices")?;
    if requested_devices.len() > 128 {
        return Err("requirements.devices exceeds the item limit".to_owned());
    }
    for requirement in requested_devices {
        if !has_only_keys(
            requirement,
            &[
                "role",
                "optional",
                "bus_id",
                "interface",
                "min_bus_frequency_hz",
                "clock_id",
                "min_clock_frequency_hz",
                "requires_timer_capture",
                "requires_dma",
                "rail_id",
                "min_rail_voltage_mv",
                "max_rail_voltage_mv",
                "min_logic_voltage_mv",
                "max_logic_voltage_mv",
                "minimum_power_sequence",
                "requires_isolation",
            ],
        ) {
            return Err("device requirement contains unknown fields".to_owned());
        }
        if device_requirements.len() >= MAX_RESOLVER_ITEMS {
            return Err("device requirement count exceeds the item limit".to_owned());
        }
        device_requirements.push(DeviceRequirement {
            role: required_string(requirement, "role")?,
            optional: optional_bool(requirement, "optional")?,
            bus_id: optional_string(requirement, "bus_id")?,
            interface: optional_string(requirement, "interface")?
                .map(parse_interface)
                .transpose()?,
            min_bus_frequency_hz: optional_u32(requirement, "min_bus_frequency_hz")?,
            clock_id: optional_string(requirement, "clock_id")?,
            min_clock_frequency_hz: optional_u32(requirement, "min_clock_frequency_hz")?,
            requires_timer_capture: optional_bool(requirement, "requires_timer_capture")?,
            requires_dma: optional_bool(requirement, "requires_dma")?,
            rail_id: optional_string(requirement, "rail_id")?,
            min_rail_voltage_mv: optional_u32(requirement, "min_rail_voltage_mv")?,
            max_rail_voltage_mv: optional_u32(requirement, "max_rail_voltage_mv")?,
            min_logic_voltage_mv: optional_u32(requirement, "min_logic_voltage_mv")?,
            max_logic_voltage_mv: optional_u32(requirement, "max_logic_voltage_mv")?,
            minimum_power_sequence: optional_u32(requirement, "minimum_power_sequence")?
                .map(|value| {
                    u8::try_from(value).map_err(|_| "minimum_power_sequence exceeds u8".to_owned())
                })
                .transpose()?,
            requires_isolation: optional_bool(requirement, "requires_isolation")?,
        });
    }

    let profile_resources = profile
        .get("extensions")
        .and_then(|extensions| extensions.get("org.health-monitoring-helmet.resource-budget.v1"))
        .map(|value| {
            if !has_only_keys(value, &["available_ram_bytes", "available_flash_bytes"]) {
                return Err("profile resource budget extension contains invalid fields".to_owned());
            }
            Ok(ResourceBudget {
                required_ram_bytes: None,
                available_ram_bytes: optional_u32(value, "available_ram_bytes")?,
                required_flash_bytes: None,
                available_flash_bytes: optional_u32(value, "available_flash_bytes")?,
            })
        })
        .transpose()?;
    let application_resources = requirements_json
        .get("resources")
        .map(|value| {
            if !has_only_keys(value, &["required_ram_bytes", "required_flash_bytes"]) {
                return Err("requirements.resources contains invalid fields".to_owned());
            }
            Ok(ResourceBudget {
                required_ram_bytes: optional_u32(value, "required_ram_bytes")?,
                available_ram_bytes: None,
                required_flash_bytes: optional_u32(value, "required_flash_bytes")?,
                available_flash_bytes: None,
            })
        })
        .transpose()?;

    let base = ProfileRequirements {
        platform_capabilities: CapabilitySet::EMPTY,
        device_roles: &required_roles,
    };
    let application = ApplicationRequirements {
        base,
        devices: &device_requirements,
        features: &features,
        resources: application_resources,
    };
    let compatibility_profile = CompatibilityProfile {
        hardware: &hardware,
        buses: &buses,
        pins: &pins,
        clocks: &clocks,
        rails: &rails,
        resources: profile_resources,
    };
    let catalog = DriverCatalog::new(BUILTIN_DRIVER_CATALOG);
    catalog
        .validate()
        .map_err(|error| format!("driver catalog validation failed: {error:?}"))?;
    let catalog_entries: Vec<serde_json::Value> = BUILTIN_DRIVER_CATALOG
        .iter()
        .map(|manifest| {
            serde_json::json!({
            "driver_id": manifest.driver_id,
            "version": format!("{}.{}.{}", manifest.version.major, manifest.version.minor, manifest.version.patch),
            "vendor": manifest.vendor,
            "model": manifest.model,
            "source_url": manifest.source_url,
            "source_revision": manifest.source_revision,
            "supported_roles": manifest.supported_roles,
            "supported_interfaces": manifest.supported_interfaces.iter().map(driver_interface_name).collect::<Vec<_>>(),
            "license_spdx": manifest.license_spdx,
            "conformance": driver_conformance_name(&manifest.conformance),
            "profile_schema": {"minimum": manifest.profile_schema.minimum, "maximum": manifest.profile_schema.maximum},
            "minimum_bus_frequency_hz": manifest.minimum_bus_frequency_hz,
            "known_limitations": manifest.known_limitations,
            })
        })
        .collect();
    let driver_resolution = if let Some(query_json) = requirements_json.get("driver_query") {
        if !has_only_keys(
            query_json,
            &[
                "driver_id",
                "version",
                "device_role",
                "interface",
                "firmware_version",
                "toolchain_version",
                "minimum_conformance",
                "require_redistributable",
            ],
        ) {
            return Err("driver_query contains unknown fields".to_owned());
        }
        let driver_id = required_string(query_json, "driver_id")?;
        let version =
            parse_driver_version(required_string(query_json, "version")?, "driver version")?;
        let device_role = required_string(query_json, "device_role")?;
        let interface = parse_interface(required_string(query_json, "interface")?)?;
        let firmware_version = parse_driver_version(
            required_string(query_json, "firmware_version")?,
            "firmware version",
        )?;
        let rust_toolchain_version = parse_driver_version(
            required_string(query_json, "toolchain_version")?,
            "toolchain version",
        )?;
        let minimum_conformance =
            parse_driver_conformance(required_string(query_json, "minimum_conformance")?)?;
        let require_redistributable = optional_bool(query_json, "require_redistributable")?;
        let query = DriverQuery {
            driver_id,
            version,
            device_role,
            interface,
            profile_schema_version: hardware.schema_version,
            firmware_version,
            rust_toolchain_version,
            minimum_conformance,
            require_redistributable,
        };
        match catalog.resolve(&query, &compatibility_profile) {
            Ok(resolution) => serde_json::json!({
                "status": "resolved",
                "bus_id": resolution.bus_id,
                "driver_id": resolution.manifest.driver_id,
                "version": format!("{}.{}.{}", resolution.manifest.version.major, resolution.manifest.version.minor, resolution.manifest.version.patch),
                "source_revision": resolution.manifest.source_revision,
                "source_url": resolution.manifest.source_url,
                "conformance": driver_conformance_name(&resolution.manifest.conformance),
                "license_spdx": resolution.manifest.license_spdx,
            }),
            Err(error) => serde_json::json!({
                "status": if BUILTIN_DRIVER_CATALOG.is_empty() { "catalog_empty" } else { "not_resolved" },
                "code": format!("{error:?}"),
            }),
        }
    } else {
        serde_json::Value::Null
    };
    let report =
        resolve_compatibility::<MAX_RESOLVER_DIAGNOSTICS>(&compatibility_profile, &application);

    let profile_revision = request
        .get("profile_revision")
        .and_then(serde_json::Value::as_u64)
        .unwrap_or(1);
    let revision = ProfileRevisionRef {
        profile_id: hardware.profile_id,
        revision: profile_revision,
        sha256: profile_digest,
    };
    let mut mock_requests: Vec<DeviceBindingRequest<'_>> = Vec::new();
    let mut mock_request_error: Option<serde_json::Value> = None;
    for device in devices_json {
        let role = required_string(device, "role")?;
        let instance_id = required_string(device, "device_id")?;
        let adapter_kind = match MockAdapterKind::for_role(role) {
            Ok(kind) => kind,
            Err(error) => {
                mock_request_error = Some(serde_json::json!({
                    "status": "not_resolved",
                    "code": format!("{error:?}"),
                    "message": format!("No built-in mock adapter supports role {role}."),
                }));
                break;
            }
        };
        let driver_query = if adapter_kind.requires_driver() {
            let driver = match device.get("driver").filter(|value| !value.is_null()) {
                Some(value) => value,
                None => {
                    mock_request_error = Some(serde_json::json!({
                        "status": "not_resolved",
                        "code": "MISSING_DRIVER_QUERY",
                        "message": format!("Role {role} requires an exact cataloged driver binding."),
                    }));
                    break;
                }
            };
            let driver_id = required_string(driver, "id")?;
            let driver_version =
                parse_driver_version(required_string(driver, "version")?, "driver version")?;
            let manifest = match BUILTIN_DRIVER_CATALOG.iter().find(|manifest| {
                manifest.driver_id == driver_id && manifest.version == driver_version
            }) {
                Some(manifest) => manifest,
                None => {
                    mock_request_error = Some(serde_json::json!({
                        "status": "not_resolved",
                        "code": "DRIVER_NOT_IN_CATALOG",
                        "message": format!("Driver {driver_id} {driver_version:?} is not in the built-in driver catalog."),
                    }));
                    break;
                }
            };
            let interfaces = array_field(device, "interfaces")?;
            let interface_json = interfaces
                .first()
                .ok_or_else(|| "every mock-bound device must declare an interface".to_owned())?;
            Some(DriverQuery {
                driver_id,
                version: driver_version,
                device_role: role,
                interface: parse_interface(required_string(interface_json, "kind")?)?,
                profile_schema_version: hardware.schema_version,
                firmware_version: manifest.firmware_compatibility.minimum,
                rust_toolchain_version: manifest.toolchain_compatibility.minimum,
                minimum_conformance: manifest.conformance,
                require_redistributable: false,
            })
        } else {
            None
        };
        mock_requests.push(DeviceBindingRequest {
            instance_id,
            role,
            driver_query,
        });
    }
    let mock_adapters = if let Some(error) = mock_request_error {
        error
    } else if !report.is_compatible() {
        serde_json::json!({
            "status": "not_resolved",
            "code": "PROFILE_NOT_COMPATIBLE",
            "message": "Mock bindings require a compatible profile revision; inspect compatibility diagnostics.",
        })
    } else {
        match ProfileMockResolver::new(DriverCatalog::new(BUILTIN_DRIVER_CATALOG)).resolve(
            revision,
            &compatibility_profile,
            &application,
            &mock_requests,
        ) {
            Ok(resolved) => {
                let bindings: Vec<serde_json::Value> = resolved
                    .bindings
                    .iter()
                    .map(|resolved_binding| {
                        let binding = &resolved_binding.binding;
                        let driver = binding.driver.as_ref().map(|driver| {
                            serde_json::json!({
                                "driver_id": driver.driver_id,
                                "version": format!("{}.{}.{}", driver.version.major, driver.version.minor, driver.version.patch),
                                "bus_id": driver.bus_id,
                            })
                        });
                        serde_json::json!({
                            "instance_id": binding.instance_id,
                            "role": binding.role,
                            "adapter_id": binding.adapter_id,
                            "adapter_version": format!("{}.{}.{}", binding.adapter_version.major, binding.adapter_version.minor, binding.adapter_version.patch),
                            "driver": driver,
                            "transport_kind": binding.transport_kind.map(|kind| format!("{kind:?}")),
                            "scenario_id": binding.scenario_id,
                            "evidence_scope": format!("{:?}", binding.evidence_scope),
                            "physical_hil_eligible": binding.physical_hil_eligible,
                        })
                    })
                    .collect();
                serde_json::json!({
                    "status": "resolved",
                    "profile_id": resolved.profile_id,
                    "revision": resolved.revision,
                    "profile_sha256": resolved.sha256,
                    "scenario": {
                        "scenario_id": resolved.scenario.scenario_id,
                        "seed": resolved.scenario.seed,
                        "frame_count": resolved.scenario.frame_count,
                        "timestamp_step_us": resolved.scenario.timestamp_step_us,
                    },
                    "bindings": bindings,
                })
            }
            Err(error) => serde_json::json!({
                "status": "not_resolved",
                "code": format!("{error:?}"),
                "message": "The exact profile revision could not be bound to the built-in mock adapters.",
            }),
        }
    };

    let mut diagnostics = Vec::with_capacity(report.diagnostic_count());
    for index in 0..report.diagnostic_count() {
        if let Some(diagnostic) = report.diagnostic_at(index) {
            let severity = match diagnostic.severity {
                DiagnosticSeverity::Error => "error",
                DiagnosticSeverity::Warning => "warning",
                DiagnosticSeverity::Indeterminate => "indeterminate",
            };
            diagnostics.push(serde_json::json!({
                "code": diagnostic_code(diagnostic.code),
                "severity": severity,
                "role": diagnostic.role,
                "resource": diagnostic.resource,
                "message": diagnostic.message(),
            }));
        }
    }
    let status = match report.status() {
        CompatibilityStatus::Compatible => "compatible",
        CompatibilityStatus::Incompatible => "incompatible",
        CompatibilityStatus::Indeterminate => "indeterminate",
    };
    Ok(serde_json::json!({
        "schema_version": RESOLVER_SCHEMA_VERSION,
        "resolver_version": RESOLVER_VERSION,
        "profile_sha256": profile_digest,
        "status": status,
        "startup_allowed": report.is_compatible(),
        "counts": {
            "errors": report.error_count(),
            "warnings": report.warning_count(),
            "indeterminate": report.indeterminate_count(),
        },
        "overflowed": report.overflowed(),
        "diagnostics": diagnostics,
        "driver_catalog": {
            "status": if BUILTIN_DRIVER_CATALOG.is_empty() { "empty" } else { "available" },
            "entries": catalog_entries,
            "resolution": driver_resolution,
        },
        "mock_adapters": mock_adapters,
    }))
}

fn resolver_error(code: &str, message: &str) -> serde_json::Value {
    serde_json::json!({
        "schema_version": RESOLVER_SCHEMA_VERSION,
        "resolver_version": RESOLVER_VERSION,
        "status": "invalid_request",
        "error": {"code": code, "message": message},
    })
}

fn run_resolver_cli() {
    use std::io::Read;
    let mut input = Vec::new();
    let read = io::stdin()
        .take(MAX_RESOLVER_REQUEST_BYTES + 1)
        .read_to_end(&mut input);
    let response = match read {
        Err(_) => resolver_error("REQUEST_READ_FAILED", "unable to read resolver request"),
        Ok(_) if input.is_empty() => resolver_error("EMPTY_REQUEST", "resolver request is empty"),
        Ok(_) if input.len() as u64 > MAX_RESOLVER_REQUEST_BYTES => resolver_error(
            "REQUEST_TOO_LARGE",
            "resolver request exceeds the byte limit",
        ),
        Ok(_) => match serde_json::from_slice::<serde_json::Value>(&input) {
            Err(_) => resolver_error("INVALID_JSON", "resolver request is not valid JSON"),
            Ok(request) => match resolve_json_request(&request) {
                Ok(response) => response,
                Err(message) => resolver_error("INVALID_REQUEST", &message),
            },
        },
    };
    let encoded = serde_json::to_vec(&response).unwrap_or_else(|_| {
        b"{\"status\":\"invalid_request\",\"error\":{\"code\":\"SERIALIZATION_FAILED\"}}".to_vec()
    });
    if encoded.len() > MAX_RESOLVER_RESPONSE_BYTES {
        println!(
            r#"{{"schema_version":1,"resolver_version":"1.1.0","status":"invalid_request","error":{{"code":"RESPONSE_TOO_LARGE"}}}}"#
        );
    } else {
        println!("{}", String::from_utf8_lossy(&encoded));
    }
}

const TRANSPORT_SELECTOR_VERSION: &str = "1.0.0";
const MAX_TRANSPORT_SELECTOR_REQUEST_BYTES: u64 = 64 * 1024;
const MAX_TRANSPORT_SELECTOR_RESPONSE_BYTES: usize = 32 * 1024;

fn selector_error(code: &str, message: &str) -> serde_json::Value {
    serde_json::json!({
        "schema_version": 1,
        "selector_version": TRANSPORT_SELECTOR_VERSION,
        "status": "invalid_request",
        "error": { "code": code, "message": message }
    })
}

fn validate_json_fields(
    value: &serde_json::Value,
    required: &[&str],
    allowed: &[&str],
) -> Result<(), String> {
    let object = value
        .as_object()
        .ok_or_else(|| "expected an object".to_owned())?;
    for field in required {
        if !object.contains_key(*field) {
            return Err(format!("missing required field: {field}"));
        }
    }
    for field in object.keys() {
        if !allowed.contains(&field.as_str()) {
            return Err(format!("unknown field: {field}"));
        }
    }
    Ok(())
}

fn parse_transport_kind(
    value: &serde_json::Value,
) -> Result<helmet_transport::TransportKind, String> {
    match value.as_str() {
        Some("ble") => Ok(helmet_transport::TransportKind::Ble),
        Some("wifi") => Ok(helmet_transport::TransportKind::Wifi),
        Some("lte") => Ok(helmet_transport::TransportKind::Lte),
        Some("lora") => Ok(helmet_transport::TransportKind::Lora),
        _ => Err("transport must be one of ble, wifi, lte, or lora".to_owned()),
    }
}

fn transport_index(kind: helmet_transport::TransportKind) -> usize {
    match kind {
        helmet_transport::TransportKind::Ble => 0,
        helmet_transport::TransportKind::Wifi => 1,
        helmet_transport::TransportKind::Lte => 2,
        helmet_transport::TransportKind::Lora => 3,
    }
}

fn parse_u32(value: &serde_json::Value, field: &str) -> Result<u32, String> {
    value
        .as_u64()
        .and_then(|number| u32::try_from(number).ok())
        .ok_or_else(|| format!("{field} must be a non-negative 32-bit integer"))
}

fn parse_optional_u32(value: &serde_json::Value, field: &str) -> Result<Option<u32>, String> {
    if value.is_null() {
        Ok(None)
    } else {
        parse_u32(value, field).map(Some)
    }
}

fn parse_optional_u8(value: &serde_json::Value, field: &str) -> Result<Option<u8>, String> {
    if value.is_null() {
        return Ok(None);
    }
    value
        .as_u64()
        .and_then(|number| u8::try_from(number).ok())
        .filter(|number| *number <= 100)
        .map(Some)
        .ok_or_else(|| format!("{field} must be an integer from 0 to 100 or null"))
}

fn parse_score_array(value: &serde_json::Value, field: &str) -> Result<[u32; 4], String> {
    let values = value
        .as_array()
        .ok_or_else(|| format!("{field} must be an array of four integers"))?;
    if values.len() != 4 {
        return Err(format!("{field} must contain exactly four integers"));
    }
    let parsed = values
        .iter()
        .enumerate()
        .map(|(index, item)| parse_u32(item, &format!("{field}[{index}]")))
        .collect::<Result<Vec<_>, _>>()?;
    parsed
        .try_into()
        .map_err(|_| format!("{field} must contain exactly four integers"))
}

fn parse_priority(
    value: &serde_json::Value,
) -> Result<[helmet_transport::TransportKind; 4], String> {
    let values = value
        .as_array()
        .ok_or_else(|| "priority must be an array of four transport kinds".to_owned())?;
    if values.len() != 4 {
        return Err("priority must contain exactly four transport kinds".to_owned());
    }
    let parsed = values
        .iter()
        .map(parse_transport_kind)
        .collect::<Result<Vec<_>, _>>()?;
    let priority: [helmet_transport::TransportKind; 4] = parsed
        .try_into()
        .map_err(|_| "priority must contain exactly four transport kinds".to_owned())?;
    for (index, kind) in priority.iter().enumerate() {
        if priority[..index].contains(kind) {
            return Err("priority must contain each transport exactly once".to_owned());
        }
    }
    Ok(priority)
}

fn parse_preference(
    value: &serde_json::Value,
) -> Result<helmet_transport::selector::SelectionPreference, String> {
    use helmet_transport::selector::SelectionPreference;
    match value.as_str() {
        Some("configured_order") => Ok(SelectionPreference::ConfiguredOrder),
        Some("lowest_cost") => Ok(SelectionPreference::LowestCost),
        Some("lowest_power") => Ok(SelectionPreference::LowestPower),
        Some("lowest_latency") => Ok(SelectionPreference::LowestLatency),
        Some("highest_bandwidth") => Ok(SelectionPreference::HighestBandwidth),
        Some("highest_quality") => Ok(SelectionPreference::HighestQuality),
        _ => Err("preference is not a supported selection objective".to_owned()),
    }
}

#[derive(Clone, Copy)]
struct TransportFixture {
    kind: helmet_transport::TransportKind,
    quality_percent: u8,
    confidence_percent: u8,
    latency_ms: u32,
    bandwidth_kbps: u32,
    max_payload_bytes: usize,
    seed: u64,
    scenario_id: u32,
}

fn build_transport_statuses() -> Result<Vec<helmet_transport::TransportStatus>, String> {
    use helmet_transport::{SimulatedTransport, SimulatedTransportConfig, TransportProvider};

    // These are intentionally synthetic dashboard fixtures, not measured radio specifications.
    let fixtures = [
        TransportFixture {
            kind: helmet_transport::TransportKind::Ble,
            quality_percent: 87,
            confidence_percent: 82,
            latency_ms: 18,
            bandwidth_kbps: 256,
            max_payload_bytes: 256,
            seed: 101,
            scenario_id: 1,
        },
        TransportFixture {
            kind: helmet_transport::TransportKind::Wifi,
            quality_percent: 91,
            confidence_percent: 88,
            latency_ms: 24,
            bandwidth_kbps: 1024,
            max_payload_bytes: 512,
            seed: 202,
            scenario_id: 2,
        },
        TransportFixture {
            kind: helmet_transport::TransportKind::Lte,
            quality_percent: 78,
            confidence_percent: 80,
            latency_ms: 82,
            bandwidth_kbps: 768,
            max_payload_bytes: 1024,
            seed: 303,
            scenario_id: 3,
        },
        TransportFixture {
            kind: helmet_transport::TransportKind::Lora,
            quality_percent: 72,
            confidence_percent: 76,
            latency_ms: 160,
            bandwidth_kbps: 32,
            max_payload_bytes: 64,
            seed: 404,
            scenario_id: 4,
        },
    ];
    let mut statuses = Vec::with_capacity(fixtures.len());
    for fixture in fixtures {
        let mut config = SimulatedTransportConfig::fixture(fixture.seed, fixture.scenario_id);
        config.initially_connected = true;
        config.distance_m = 8;
        config.range_limit_m = 40;
        config.signal_quality_percent = fixture.quality_percent;
        config.quality_confidence_percent = fixture.confidence_percent;
        config.packet_loss_permille = 0;
        config.base_latency_ms = fixture.latency_ms;
        config.latency_jitter_ms = 0;
        config.bandwidth_kbps = fixture.bandwidth_kbps;
        config.capabilities.max_payload_bytes = fixture.max_payload_bytes;
        let provider = SimulatedTransport::new(fixture.kind, config)
            .map_err(|_| "built-in simulation fixture is invalid".to_owned())?;
        statuses.push(provider.status());
    }
    Ok(statuses)
}
fn rejection_code(reason: helmet_transport::selector::RejectionReason) -> &'static str {
    use helmet_transport::selector::RejectionReason;
    match reason {
        RejectionReason::ProfileIncompatible => "profile_incompatible",
        RejectionReason::Unavailable => "unavailable",
        RejectionReason::DegradedNotAllowed => "degraded_not_allowed",
        RejectionReason::QualityBelowMinimum => "quality_below_minimum",
        RejectionReason::ConfidenceBelowMinimum => "confidence_below_minimum",
        RejectionReason::BandwidthBelowMinimum => "bandwidth_below_minimum",
        RejectionReason::LatencyAboveMaximum => "latency_above_maximum",
        RejectionReason::PayloadUnsupported => "payload_unsupported",
    }
}

fn transport_status_json(status: &helmet_transport::TransportStatus) -> serde_json::Value {
    serde_json::json!({
        "transport": status.kind.as_str(),
        "availability": status.availability.as_str(),
        "quality_percent": status.signal_quality.quality_percent,
        "confidence_percent": status.signal_quality.confidence_percent,
        "latency_ms": status.performance.latency_ms,
        "bandwidth_kbps": status.performance.bandwidth_kbps,
        "max_payload_bytes": status.capabilities.max_payload_bytes,
        "evidence_scope": status.evidence_scope.as_str(),
        "scenario_id": status.scenario_id
    })
}

fn rejected_alternatives_json(
    rejected: &[Option<helmet_transport::selector::RejectedAlternative>; 4],
) -> Vec<serde_json::Value> {
    rejected
        .iter()
        .flatten()
        .map(|alternative| {
            serde_json::json!({
                "transport": alternative.kind.as_str(),
                "reason_code": rejection_code(alternative.reason)
            })
        })
        .collect()
}

fn select_transport_request(request: &serde_json::Value) -> Result<serde_json::Value, String> {
    use helmet_transport::selector::{select_transport, SelectionOutcome, SelectionPolicy};
    use helmet_transport::TransportKind;

    validate_json_fields(
        request,
        &[
            "schema_version",
            "scope",
            "mode",
            "requested_transport",
            "profile_compatibility",
            "policy",
        ],
        &[
            "schema_version",
            "scope",
            "mode",
            "requested_transport",
            "profile_compatibility",
            "policy",
        ],
    )?;
    if request
        .get("schema_version")
        .and_then(serde_json::Value::as_u64)
        != Some(1)
    {
        return Err("schema_version must equal 1".to_owned());
    }
    if request.get("scope").and_then(serde_json::Value::as_str) != Some("simulation") {
        return Err("scope must explicitly equal simulation".to_owned());
    }
    let mode = request
        .get("mode")
        .and_then(serde_json::Value::as_str)
        .ok_or_else(|| "mode must be auto or manual".to_owned())?;
    if mode != "auto" && mode != "manual" {
        return Err("mode must be auto or manual".to_owned());
    }
    let requested = match request.get("requested_transport") {
        Some(value) if !value.is_null() => Some(parse_transport_kind(value)?),
        _ => None,
    };
    if mode == "manual" && requested.is_none() {
        return Err("manual mode requires requested_transport".to_owned());
    }
    if mode == "auto" && requested.is_some() {
        return Err("auto mode must not set requested_transport".to_owned());
    }

    let supported_values = request
        .get("profile_compatibility")
        .and_then(serde_json::Value::as_array)
        .ok_or_else(|| "profile_compatibility must be an array".to_owned())?;
    let mut supported = [false; 4];
    for value in supported_values {
        let kind = parse_transport_kind(value)?;
        let index = transport_index(kind);
        if supported[index] {
            return Err("profile_compatibility must not contain duplicates".to_owned());
        }
        supported[index] = true;
    }

    let policy_value = request
        .get("policy")
        .ok_or_else(|| "policy is required".to_owned())?;
    validate_json_fields(
        policy_value,
        &[
            "version",
            "priority",
            "preference",
            "allow_degraded",
            "minimum_quality_percent",
            "minimum_confidence_percent",
            "minimum_bandwidth_kbps",
            "maximum_latency_ms",
            "required_payload_bytes",
            "cost_scores",
            "power_scores",
        ],
        &[
            "version",
            "priority",
            "preference",
            "allow_degraded",
            "minimum_quality_percent",
            "minimum_confidence_percent",
            "minimum_bandwidth_kbps",
            "maximum_latency_ms",
            "required_payload_bytes",
            "cost_scores",
            "power_scores",
        ],
    )?;
    let version = parse_u32(&policy_value["version"], "policy.version")?;
    let priority = parse_priority(&policy_value["priority"])?;
    let preference = parse_preference(&policy_value["preference"])?;
    let allow_degraded = policy_value["allow_degraded"]
        .as_bool()
        .ok_or_else(|| "policy.allow_degraded must be boolean".to_owned())?;
    let required_payload_bytes = policy_value["required_payload_bytes"]
        .as_u64()
        .and_then(|number| usize::try_from(number).ok())
        .filter(|number| *number > 0 && *number <= 64 * 1024)
        .ok_or_else(|| "policy.required_payload_bytes must be from 1 to 65536".to_owned())?;
    let mut profile_compatible = supported;
    if let Some(selected) = requested {
        for kind in TransportKind::ALL {
            profile_compatible[transport_index(kind)] &= kind == selected;
        }
    }
    let policy = SelectionPolicy {
        version,
        priority,
        preference,
        profile_compatible,
        allow_degraded,
        minimum_quality_percent: parse_optional_u8(
            &policy_value["minimum_quality_percent"],
            "policy.minimum_quality_percent",
        )?,
        minimum_confidence_percent: parse_optional_u8(
            &policy_value["minimum_confidence_percent"],
            "policy.minimum_confidence_percent",
        )?,
        minimum_bandwidth_kbps: parse_optional_u32(
            &policy_value["minimum_bandwidth_kbps"],
            "policy.minimum_bandwidth_kbps",
        )?,
        maximum_latency_ms: parse_optional_u32(
            &policy_value["maximum_latency_ms"],
            "policy.maximum_latency_ms",
        )?,
        required_payload_bytes,
        cost_scores: parse_score_array(&policy_value["cost_scores"], "policy.cost_scores")?,
        power_scores: parse_score_array(&policy_value["power_scores"], "policy.power_scores")?,
    };
    let statuses = build_transport_statuses()?;
    let outcome = select_transport(&statuses, policy)
        .map_err(|_| "selection policy is invalid or ambiguous".to_owned())?;
    let provider_statuses = statuses
        .iter()
        .map(transport_status_json)
        .collect::<Vec<_>>();
    let supported_names = TransportKind::ALL
        .iter()
        .filter(|kind| supported[transport_index(**kind)])
        .map(|kind| kind.as_str())
        .collect::<Vec<_>>();
    let requested_name = requested.map(|kind| kind.as_str());
    let response = match outcome {
        SelectionOutcome::Selected(selected) => {
            let status = statuses
                .iter()
                .find(|status| status.kind == selected.kind)
                .ok_or_else(|| "selected provider status is missing".to_owned())?;
            serde_json::json!({
                "schema_version": 1,
                "selector_version": TRANSPORT_SELECTOR_VERSION,
                "status": "selected",
                "scope": "SOFTWARE_SIMULATION_ONLY",
                "mode": mode,
                "requested_transport": requested_name,
                "profile_compatibility": supported_names,
                "policy_version": selected.policy_version,
                "reason_code": selected.reason,
                "selected": transport_status_json(status),
                "rejected_alternatives": rejected_alternatives_json(&selected.rejected),
                "provider_statuses": provider_statuses,
                "physical_support": "NOT_ESTABLISHED",
                "hardware_activation": "NOT_PERFORMED"
            })
        }
        SelectionOutcome::StoreAndForward(fallback) => serde_json::json!({
            "schema_version": 1,
            "selector_version": TRANSPORT_SELECTOR_VERSION,
            "status": "store_and_forward",
            "scope": "SOFTWARE_SIMULATION_ONLY",
            "mode": mode,
            "requested_transport": requested_name,
            "profile_compatibility": supported_names,
            "policy_version": fallback.policy_version,
            "reason_code": fallback.reason,
            "selected": serde_json::Value::Null,
            "rejected_alternatives": rejected_alternatives_json(&fallback.rejected),
            "provider_statuses": provider_statuses,
            "physical_support": "NOT_ESTABLISHED",
            "hardware_activation": "NOT_PERFORMED"
        }),
    };
    Ok(response)
}

fn run_transport_selector_cli() {
    use std::io::Read;
    let mut input = Vec::new();
    let read = io::stdin()
        .take(MAX_TRANSPORT_SELECTOR_REQUEST_BYTES + 1)
        .read_to_end(&mut input);
    let response = match read {
        Err(_) => selector_error("REQUEST_READ_FAILED", "unable to read selector request"),
        Ok(_) if input.is_empty() => selector_error("EMPTY_REQUEST", "selector request is empty"),
        Ok(_) if input.len() as u64 > MAX_TRANSPORT_SELECTOR_REQUEST_BYTES => selector_error(
            "REQUEST_TOO_LARGE",
            "selector request exceeds the byte limit",
        ),
        Ok(_) => match serde_json::from_slice::<serde_json::Value>(&input) {
            Err(_) => selector_error("INVALID_JSON", "selector request is not valid JSON"),
            Ok(request) => match select_transport_request(&request) {
                Ok(response) => response,
                Err(message) => selector_error("INVALID_REQUEST", &message),
            },
        },
    };
    let encoded = serde_json::to_vec(&response).unwrap_or_else(|_| {
        b"{\"schema_version\":1,\"selector_version\":\"1.0.0\",\"status\":\"invalid_request\",\"error\":{\"code\":\"SERIALIZATION_FAILED\"}}".to_vec()
    });
    if encoded.len() > MAX_TRANSPORT_SELECTOR_RESPONSE_BYTES {
        println!(
            r#"{{"schema_version":1,"selector_version":"1.0.0","status":"invalid_request","error":{{"code":"RESPONSE_TOO_LARGE"}}}}"#
        );
    } else {
        println!("{}", String::from_utf8_lossy(&encoded));
    }
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some("select-transport-json") {
        run_transport_selector_cli();
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("resolve-json") {
        run_resolver_cli();
        return;
    }
    let stdin = io::stdin();
    for line in stdin.lock().lines() {
        match line {
            Ok(line) if line.starts_with("encode ") || line.starts_with("decode ") => {
                println!(
                    "{}",
                    protocol_line(&line).unwrap_or_else(|| "-1".to_owned())
                );
            }
            Ok(line) if line.starts_with("r1 ") => {
                println!("{}", replay_line(&line).unwrap_or_else(|| "-1".to_owned()));
            }
            Ok(line) => println!("{}", evaluate_line(&line)),
            Err(_) => {
                println!("-1");
                break;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const KEY: [u8; 32] = [
        0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
        25, 26, 27, 28, 29, 30, 31,
    ];
    const PAYLOAD: &str = "a2000101a100187b";

    #[test]
    fn accepts_valid_observations() {
        assert_eq!(evaluate_line("v1 0 0 0 1 1 0"), 0);
        assert_eq!(evaluate_line("v1 1 10 10 11 11 0"), 0);
    }

    #[test]
    fn preserves_core_error_codes() {
        assert_eq!(evaluate_line("v1 1 10 10 11 11 3"), 103);
        assert_eq!(evaluate_line("v1 1 10 10 10 11 0"), 20);
        assert_eq!(evaluate_line("v1 1 10 10 11 10 0"), 21);
    }

    #[test]
    fn rejects_malformed_or_unknown_protocol_values() {
        assert_eq!(evaluate_line("v2 0 0 0 1 1 0"), -1);
        assert_eq!(evaluate_line("v1 2 0 0 1 1 0"), -1);
        assert_eq!(evaluate_line("v1 0 0 0 1 1 9"), -1);
        assert_eq!(evaluate_line("v1 0 0 0 1 1 0 extra"), -1);
    }

    #[test]
    fn replay_cli_materializes_shared_hal_sample_and_unavailable_variants() {
        assert_eq!(
            replay_line("r1 ppg sample 10 1 0 7 1 2 1234"),
            Some("ok ppg sample 10 1 0 7 1 2 1234".to_owned()),
        );
        assert_eq!(
            replay_line("r1 ppg unavailable 20 2 2 7"),
            Some("ok ppg unavailable 20 2 2 7".to_owned()),
        );
        assert_eq!(
            replay_line("r1 imu sample 11 1 3 7 1 2 3 4 5 6"),
            Some("ok imu sample 11 1 3 7 1 2 3 4 5 6".to_owned()),
        );
        assert_eq!(
            replay_line("r1 imu unavailable 22 2 6 7"),
            Some("ok imu unavailable 22 2 6 7".to_owned()),
        );
        assert!(replay_line("r1 imu unavailable 22 2 0 7").is_none());
        assert!(replay_line("r1 ppg sample 10 1 0 7 1 2 1234 extra").is_none());
    }

    #[test]
    fn protocol_cli_round_trips_one_authenticated_frame() {
        let encoded = protocol_line(&format!(
            "encode {} 72623859790382856 1 1 123456789 {PAYLOAD}",
            encode_hex(&KEY)
        ))
        .unwrap();
        assert!(encoded.starts_with("ok:"));
        let decoded =
            protocol_line(&format!("decode {} {}", encode_hex(&KEY), &encoded[3..])).unwrap();
        assert_eq!(
            decoded,
            "ok:72623859790382856:1:1:123456789:1:a2000101a100187b"
        );
    }

    #[test]
    fn protocol_cli_rejects_oversized_and_malformed_input() {
        assert!(protocol_line("encode 00 1 1 1 1 00").is_none());
        assert!(protocol_line("decode 0000 00").is_none());
        assert!(protocol_line("encode 0000 1 1 1 1 00 extra").is_none());
    }

    fn native_resolver_request(bus_id: Option<&str>) -> serde_json::Value {
        let interface = match bus_id {
            Some(id) => serde_json::json!({
                "interface_id": "ppg-spi",
                "kind": "spi",
                "bus_id": id,
                "clock_hz": 1_000_000,
                "pins": ["P0.01"],
            }),
            None => serde_json::json!({
                "interface_id": "ppg-spi",
                "kind": "spi",
                "clock_hz": 1_000_000,
                "pins": ["P0.01"],
            }),
        };
        let buses = if bus_id == Some("spi-0") {
            serde_json::json!([{
                "bus_id": "spi-0",
                "kind": "spi",
                "frequency_hz": 8_000_000,
                "optional": false,
            }])
        } else {
            serde_json::json!([])
        };
        serde_json::json!({
            "schema_version": 1,
            "resolver_version": "1.1.0",
            "profile_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "profile": {
                "schema_version": 1,
                "profile_id": "resolver-test-profile",
                "board": {
                    "vendor": "Example",
                    "model": "Reference board",
                    "revision": {"state": "UNVERIFIED", "reason": "Not inspected."}
                },
                "processor": {
                    "vendor": "Example",
                    "model": "Reference MCU",
                    "revision": {"state": "UNVERIFIED", "reason": "Not inspected."}
                },
                "devices": [{
                    "device_id": "ppg-front",
                    "role": "ppg",
                    "vendor": "Example",
                    "model": "PPG sensor",
                    "hardware_revision": {"state": "UNVERIFIED", "reason": "Not inspected."},
                    "driver": {
                        "id": "example-ppg",
                        "version": "1.0.0",
                        "source": "https://example.invalid/driver",
                        "license": "Apache-2.0"
                    },
                    "interfaces": [interface],
                    "capabilities": ["spi"]
                }],
                "bus_topology": buses,
                "pin_assignments": [{
                    "pin_id": "P0.01",
                    "signal": "CS",
                    "direction": "output",
                    "voltage_domain": "1v8"
                }],
                "clock_domains": [],
                "power_rails": [],
                "isolation_domains": [],
                "capabilities": {
                    "available": ["spi"],
                    "required": ["spi"],
                    "optional": []
                }
            },
            "requirements": {
                "required_device_roles": ["ppg"],
                "required_capabilities": [],
                "optional_capabilities": []
            }
        })
    }

    #[test]
    fn driver_catalog_metadata_uses_schema_identifiers() {
        use helmet_hal::platform::compatibility::Interface;
        use helmet_hal::platform::driver_catalog::DriverConformance;

        assert_eq!(driver_interface_name(&Interface::IrdaSir), "irda_sir");
        assert_eq!(
            driver_conformance_name(&DriverConformance::InterfaceContract),
            "INTERFACE_CONTRACT"
        );
    }

    #[test]
    fn native_resolver_returns_exact_revision_bound_mock_adapter_and_scenario() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["profile_revision"] = serde_json::json!(3);
        request["profile"]["devices"][0]["driver"]["id"] = serde_json::json!("adi.max86141.ppg");
        request["profile"]["devices"][0]["driver"]["version"] = serde_json::json!("0.1.0");

        let response = resolve_json_request(&request).unwrap();
        let mock = &response["mock_adapters"];
        assert_eq!(mock["status"], "resolved");
        assert_eq!(mock["profile_id"], "resolver-test-profile");
        assert_eq!(mock["revision"], 3);
        assert_eq!(mock["profile_sha256"], request["profile_sha256"]);
        assert_eq!(mock["scenario"]["frame_count"], 64);
        assert_eq!(mock["scenario"]["timestamp_step_us"], 10000);
        assert_eq!(mock["bindings"][0]["instance_id"], "ppg-front");
        assert_eq!(mock["bindings"][0]["role"], "ppg");
        assert_eq!(mock["bindings"][0]["adapter_id"], "org.openhelmet.mock.ppg");
        assert_eq!(mock["bindings"][0]["physical_hil_eligible"], false);
        assert_eq!(
            mock["bindings"][0]["driver"]["driver_id"],
            "adi.max86141.ppg"
        );
    }

    #[test]
    fn native_resolver_fails_closed_for_unsupported_mock_roles_and_drivers() {
        let mut unsupported_role = native_resolver_request(Some("spi-0"));
        unsupported_role["profile"]["devices"][0]["role"] = serde_json::json!("unknown-role");
        let response = resolve_json_request(&unsupported_role).unwrap();
        assert_eq!(response["mock_adapters"]["code"], "UnsupportedAdapterRole");

        let mut unsupported_driver = native_resolver_request(Some("spi-0"));
        unsupported_driver["profile"]["devices"][0]["driver"]["id"] =
            serde_json::json!("not-in-the-built-in-catalog");
        let response = resolve_json_request(&unsupported_driver).unwrap();
        assert_eq!(response["mock_adapters"]["code"], "DRIVER_NOT_IN_CATALOG");
    }

    #[test]
    fn native_driver_catalog_lists_reviewed_and_unverified_candidates_without_promotion() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["profile"]["devices"][0]["vendor"] = serde_json::json!("Analog Devices");
        request["profile"]["devices"][0]["model"] = serde_json::json!("MAX86141");
        request["profile"]["devices"][0]["driver"]["id"] = serde_json::json!("adi.max86141.ppg");
        request["profile"]["devices"][0]["driver"]["version"] = serde_json::json!("0.1.0");
        request["profile"]["devices"][0]["driver"]["source"] = serde_json::json!(
            "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/31d18acc59ffd8c06dc5d198f17e54b7e9e9d566/crates/helmet-drivers-ppg-max86141"
        );
        request["profile"]["devices"][0]["driver"]["license"] = serde_json::json!("MPL-2.0");

        let response = resolve_json_request(&request).unwrap();
        assert_eq!(response["driver_catalog"]["status"], "available");
        assert_eq!(
            response["driver_catalog"]["entries"]
                .as_array()
                .unwrap()
                .len(),
            6
        );
        assert_eq!(
            response["driver_catalog"]["entries"][0]["driver_id"],
            "adi.max86141.ppg"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][0]["conformance"],
            "HOST_TESTED"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][1]["driver_id"],
            "bosch.bme280.environment"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][1]["conformance"],
            "HOST_TESTED"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][2]["driver_id"],
            "bosch.bme680.environment"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][2]["conformance"],
            "INTERFACE_CONTRACT"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][3]["driver_id"],
            "invensense.mpu6050.imu"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][3]["conformance"],
            "INTERFACE_CONTRACT"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][4]["driver_id"],
            "tdk.icm42686.imu"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][4]["conformance"],
            "HOST_TESTED"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][5]["driver_id"],
            "ublox.max-m10s.gnss"
        );
        assert_eq!(
            response["driver_catalog"]["entries"][5]["conformance"],
            "UNVERIFIED"
        );
        assert!(response["driver_catalog"]["resolution"].is_null());

        request["requirements"]["driver_query"] = serde_json::json!({
            "driver_id": "adi.max86141.ppg",
            "version": "0.1.0",
            "device_role": "ppg",
            "interface": "spi",
            "firmware_version": "0.1.0",
            "toolchain_version": "1.88.0",
            "minimum_conformance": "HOST_TESTED",
            "require_redistributable": true,
        });
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(
            response["driver_catalog"]["resolution"]["status"],
            "resolved"
        );
        assert_eq!(
            response["driver_catalog"]["resolution"]["driver_id"],
            "adi.max86141.ppg"
        );
        assert_eq!(response["driver_catalog"]["resolution"]["bus_id"], "spi-0");

        request["requirements"]["driver_query"]["version"] = serde_json::json!("0.1.1");
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(
            response["driver_catalog"]["resolution"]["status"],
            "not_resolved"
        );
        assert_eq!(
            response["driver_catalog"]["resolution"]["code"],
            "VersionNotFound"
        );

        request["profile"]["devices"][0]["role"] = serde_json::json!("imu");
        request["profile"]["devices"][0]["vendor"] = serde_json::json!("TDK InvenSense");
        request["profile"]["devices"][0]["model"] = serde_json::json!("ICM-42686-P");
        request["profile"]["devices"][0]["driver"]["id"] = serde_json::json!("tdk.icm42686.imu");
        request["profile"]["devices"][0]["driver"]["source"] = serde_json::json!(
            "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/31d18acc59ffd8c06dc5d198f17e54b7e9e9d566/crates/helmet-drivers-imu-icm42686"
        );
        request["profile"]["devices"][0]["driver"]["license"] = serde_json::json!("MPL-2.0");
        request["profile"]["devices"][0]["interfaces"][0]["interface_id"] =
            serde_json::json!("imu-i2c");
        request["profile"]["devices"][0]["interfaces"][0]["kind"] = serde_json::json!("i2c");
        request["profile"]["devices"][0]["interfaces"][0]["bus_id"] = serde_json::json!("i2c-0");
        request["profile"]["devices"][0]["capabilities"] = serde_json::json!(["i2c"]);
        request["profile"]["bus_topology"] = serde_json::json!([{
            "bus_id": "i2c-0",
            "kind": "i2c",
            "frequency_hz": 400_000,
            "optional": false,
        }]);
        request["profile"]["capabilities"]["available"] = serde_json::json!(["i2c"]);
        request["profile"]["capabilities"]["required"] = serde_json::json!(["i2c"]);
        request["requirements"]["required_device_roles"] = serde_json::json!(["imu"]);
        request["requirements"]["driver_query"] = serde_json::json!({
            "driver_id": "tdk.icm42686.imu",
            "version": "0.1.0",
            "device_role": "imu",
            "interface": "i2c",
            "firmware_version": "0.1.0",
            "toolchain_version": "1.88.0",
            "minimum_conformance": "HOST_TESTED",
            "require_redistributable": true,
        });
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(
            response["driver_catalog"]["resolution"]["status"],
            "resolved"
        );
        assert_eq!(
            response["driver_catalog"]["resolution"]["driver_id"],
            "tdk.icm42686.imu"
        );
        assert_eq!(response["driver_catalog"]["resolution"]["bus_id"], "i2c-0");

        request["profile"]["devices"][0]["interfaces"][0]["interface_id"] =
            serde_json::json!("imu-spi");
        request["profile"]["devices"][0]["interfaces"][0]["kind"] = serde_json::json!("spi");
        request["profile"]["devices"][0]["interfaces"][0]["bus_id"] = serde_json::json!("spi-0");
        request["profile"]["devices"][0]["capabilities"] = serde_json::json!(["spi"]);
        request["profile"]["bus_topology"] = serde_json::json!([{
            "bus_id": "spi-0",
            "kind": "spi",
            "frequency_hz": 8_000_000,
            "optional": false,
        }]);
        request["profile"]["capabilities"]["available"] = serde_json::json!(["spi"]);
        request["profile"]["capabilities"]["required"] = serde_json::json!(["spi"]);
        request["requirements"]["driver_query"]["interface"] = serde_json::json!("spi");
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(
            response["driver_catalog"]["resolution"]["status"],
            "resolved"
        );
        assert_eq!(
            response["driver_catalog"]["resolution"]["driver_id"],
            "tdk.icm42686.imu"
        );
        assert_eq!(response["driver_catalog"]["resolution"]["bus_id"], "spi-0");
    }

    #[test]
    fn native_resolver_emits_compatible_report_for_matching_profile() {
        let response = resolve_json_request(&native_resolver_request(Some("spi-0"))).unwrap();
        assert_eq!(response["status"], "compatible");
        assert!(response["startup_allowed"].as_bool().unwrap());
        assert_eq!(
            response["profile_sha256"],
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        );
    }

    #[test]
    fn native_resolver_emits_incompatible_report_for_missing_bus() {
        let response = resolve_json_request(&native_resolver_request(Some("missing-spi"))).unwrap();
        assert_eq!(response["status"], "incompatible");
        assert!(!response["startup_allowed"].as_bool().unwrap());
        assert_eq!(response["diagnostics"][0]["code"], "MISSING_BUS");
    }

    #[test]
    fn native_resolver_emits_indeterminate_report_for_unassigned_bus() {
        let response = resolve_json_request(&native_resolver_request(None)).unwrap();
        assert_eq!(response["status"], "indeterminate");
        assert_eq!(response["startup_allowed"], false);
        assert_eq!(response["diagnostics"][0]["code"], "BUS_ASSIGNMENT_UNKNOWN");
    }

    #[test]
    fn native_resolver_rejects_version_and_digest_contract_mismatch() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["resolver_version"] = serde_json::json!("0.9.0");
        assert!(resolve_json_request(&request).is_err());

        let mut request = native_resolver_request(Some("spi-0"));
        request["profile_sha256"] = serde_json::json!("not-a-digest");
        assert!(resolve_json_request(&request).is_err());
    }

    #[test]
    fn native_resolver_reports_missing_application_role() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["requirements"]["required_device_roles"] = serde_json::json!(["imu"]);
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(response["status"], "incompatible");
        assert_eq!(response["diagnostics"][0]["code"], "MISSING_REQUIRED_ROLE");
    }

    #[test]
    fn native_resolver_reports_missing_application_capability() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["requirements"]["required_capabilities"] = serde_json::json!(["usb"]);
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(response["status"], "incompatible");
        assert_eq!(
            response["diagnostics"][0]["code"],
            "MISSING_REQUIRED_FEATURE"
        );
    }

    #[test]
    fn native_resolver_reports_clock_frequency_mismatch() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["profile"]["clock_domains"] = serde_json::json!([{
            "clock_id": "sensor-clock",
            "frequency_hz": 32_000_000,
        }]);
        request["requirements"]["devices"] = serde_json::json!([{
            "role": "ppg",
            "clock_id": "sensor-clock",
            "min_clock_frequency_hz": 64_000_000,
        }]);
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(response["status"], "incompatible");
        assert_eq!(
            response["diagnostics"][0]["code"],
            "CLOCK_FREQUENCY_INSUFFICIENT"
        );
    }

    #[test]
    fn native_resolver_reports_pin_conflicts() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["profile"]["pin_assignments"]
            .as_array_mut()
            .unwrap()
            .push(serde_json::json!({
                "pin_id": "P0.01",
                "signal": "MISO",
                "direction": "input",
                "voltage_domain": "1v8",
            }));
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(response["status"], "incompatible");
        assert_eq!(response["diagnostics"][0]["code"], "PIN_CONFLICT");
    }

    #[test]
    fn native_resolver_preserves_unknown_power_facts_as_indeterminate() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["profile"]["devices"][0]["electrical"] = serde_json::json!({
            "power_rail_id": "sensor-rail",
            "supply_voltage_v": {"min": 1.8, "max": 3.3},
        });
        request["profile"]["power_rails"] = serde_json::json!([{
            "rail_id": "sensor-rail",
            "voltage_v": null,
        }]);
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(response["status"], "indeterminate");
        assert_eq!(response["diagnostics"][0]["code"], "RAIL_VOLTAGE_UNKNOWN");
    }

    #[test]
    fn native_resolver_enforces_resource_limits() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["profile"]["extensions"] = serde_json::json!({
            "org.health-monitoring-helmet.resource-budget.v1": {
                "available_ram_bytes": 1024,
                "available_flash_bytes": 4096,
            }
        });
        request["requirements"]["resources"] = serde_json::json!({
            "required_ram_bytes": 2048,
            "required_flash_bytes": 2048,
        });
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(response["status"], "incompatible");
        assert_eq!(
            response["diagnostics"][0]["code"],
            "RESOURCE_BUDGET_EXCEEDED"
        );
    }

    #[test]
    fn native_resolver_reports_unknown_resource_capacity_as_indeterminate() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["requirements"]["resources"] = serde_json::json!({
            "required_ram_bytes": 1024,
        });
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(response["status"], "indeterminate");
        assert_eq!(
            response["diagnostics"][0]["code"],
            "RESOURCE_BUDGET_UNKNOWN"
        );
    }

    #[test]
    fn native_resolver_preserves_unknown_interface_as_indeterminate() {
        let mut request = native_resolver_request(Some("spi-0"));
        request["profile"]["devices"][0]["interfaces"][0]["kind"] =
            serde_json::json!("unrecognized-interface");
        request["profile"]["bus_topology"][0]["kind"] = serde_json::json!("unrecognized-interface");
        let response = resolve_json_request(&request).unwrap();
        assert_eq!(response["status"], "indeterminate");
        assert_eq!(response["diagnostics"][0]["code"], "UNKNOWN_INTERFACE");
    }
}

#[cfg(test)]
mod transport_selector_cli_tests {
    use super::*;

    fn request(mode: &str, requested: serde_json::Value, supported: &[&str]) -> serde_json::Value {
        serde_json::json!({
            "schema_version": 1,
            "scope": "simulation",
            "mode": mode,
            "requested_transport": requested,
            "profile_compatibility": supported,
            "policy": {
                "version": 1,
                "priority": ["ble", "wifi", "lte", "lora"],
                "preference": "configured_order",
                "allow_degraded": true,
                "minimum_quality_percent": null,
                "minimum_confidence_percent": null,
                "minimum_bandwidth_kbps": null,
                "maximum_latency_ms": null,
                "required_payload_bytes": 32,
                "cost_scores": [4, 3, 2, 1],
                "power_scores": [1, 2, 3, 4]
            }
        })
    }

    #[test]
    fn auto_selection_uses_rust_selector_and_returns_simulation_metrics() {
        let response =
            select_transport_request(&request("auto", serde_json::Value::Null, &["ble", "wifi"]))
                .expect("valid auto-selection request");
        assert_eq!(response["status"], "selected");
        assert_eq!(response["selected"]["transport"], "ble");
        assert_eq!(response["reason_code"], "configured_priority");
        assert_eq!(response["scope"], "SOFTWARE_SIMULATION_ONLY");
        assert_eq!(response["physical_support"], "NOT_ESTABLISHED");
        assert_eq!(response["hardware_activation"], "NOT_PERFORMED");
        assert_eq!(
            response["selected"]["evidence_scope"],
            "SOFTWARE_SIMULATION_ONLY"
        );
        assert_eq!(response["provider_statuses"].as_array().unwrap().len(), 4);
    }

    #[test]
    fn manual_selection_never_falls_back_to_another_compatible_provider() {
        let response =
            select_transport_request(&request("manual", serde_json::json!("ble"), &["wifi"]))
                .expect("valid manual-selection request");
        assert_eq!(response["status"], "store_and_forward");
        assert!(response["selected"].is_null());
        assert_eq!(
            response["reason_code"],
            "no_profile_compatible_provider_satisfies_policy"
        );
        let rejected = response["rejected_alternatives"].as_array().unwrap();
        assert!(rejected.iter().any(|item| {
            item["transport"] == "ble" && item["reason_code"] == "profile_incompatible"
        }));
    }

    #[test]
    fn unknown_schema_scope_and_transport_values_are_rejected() {
        let mut unknown_version = request("auto", serde_json::Value::Null, &["ble"]);
        unknown_version["schema_version"] = serde_json::json!(2);
        assert!(select_transport_request(&unknown_version).is_err());

        let mut unknown_scope = request("auto", serde_json::Value::Null, &["ble"]);
        unknown_scope["scope"] = serde_json::json!("physical");
        assert!(select_transport_request(&unknown_scope).is_err());

        let mut unknown_transport = request("auto", serde_json::Value::Null, &["zigbee"]);
        unknown_transport["profile_compatibility"] = serde_json::json!(["zigbee"]);
        assert!(select_transport_request(&unknown_transport).is_err());
    }

    #[test]
    fn unknown_fields_and_duplicate_priorities_fail_closed() {
        let mut unknown_field = request("auto", serde_json::Value::Null, &["ble"]);
        unknown_field["unexpected"] = serde_json::json!(true);
        assert!(select_transport_request(&unknown_field).is_err());

        let mut duplicate_priority = request("auto", serde_json::Value::Null, &["ble"]);
        duplicate_priority["policy"]["priority"] = serde_json::json!(["ble", "ble", "lte", "lora"]);
        assert!(select_transport_request(&duplicate_priority).is_err());
    }
}
