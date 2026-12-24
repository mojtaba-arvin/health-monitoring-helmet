#![no_std]
//! Version-pinned u-blox M10 GNSS UART provider.
//!
//! Reference tuple: MAX-M10S-00B-01 / ROM SPG 5.10 / UBX protocol 34.10,
//! evaluated through EVK-M101-00-02. The EVK uses 38400 baud; the bare module
//! data-sheet default is 9600 baud. The adapter never assumes those profiles
//! are interchangeable.
//!
//! Sources: MAX-M10S data sheet UBX-20035208 R08, M10 SPG 5.10 interface
//! description UBX-21035062 R03, and EVK-M101 user guide UBX-21003949 R05.
//! Only original project code is included; no vendor source or firmware is
//! redistributed. Host conformance does not establish target or physical
//! acceptance.

use core::str;

use helmet_hal::bus::{BusError, OperationBounds, UartBus, UartConfig};
use helmet_location::{
    CoordinateReference, EvidenceClass, GeographicPosition, LocationEstimate, LocationFreshness,
    LocationPosition, LocationProvider, LocationSource, UnknownReason, UtcTimestampMicros,
};

/// Exact receiver module type number implemented by this adapter.
pub const MODULE_TYPE_NUMBER: &str = "MAX-M10S-00B-01";
/// Reference evaluation kit type number.
pub const EVALUATION_KIT_TYPE: &str = "EVK-M101-00-02";
/// Receiver firmware pin.
pub const FIRMWARE_VERSION: &str = "ROM SPG 5.10";
/// UBX protocol version pin.
pub const UBX_PROTOCOL_VERSION: &str = "34.10";
/// Manufacturer interface-description revision.
pub const INTERFACE_DESCRIPTION_REVISION: &str = "UBX-21035062 R03";
/// EVK-M101 default UART baud rate.
pub const EVK_M101_UART_BAUD: u32 = 38_400;
/// Bare MAX-M10S module data-sheet default UART baud rate.
pub const MODULE_DEFAULT_UART_BAUD: u32 = 9_600;
/// Maximum bytes read from the UART in one bounded operation.
pub const MAX_READ_BYTES: usize = 128;
/// Maximum bounded UART read operations performed by one provider poll.
pub const MAX_POLL_READS: usize = 2;
/// Maximum NMEA line/frame size accepted by the parser.
pub const MAX_NMEA_FRAME_BYTES: usize = 128;
/// Maximum complete UBX frame accepted by the bounded parser.
pub const MAX_FRAME_BYTES: usize = 256;
/// UBX-NAV-PVT payload size for protocol 34.10.
pub const UBX_NAV_PVT_PAYLOAD_BYTES: usize = 92;
/// Complete UBX-NAV-PVT frame size, including sync, header and checksum.
pub const UBX_NAV_PVT_FRAME_BYTES: usize = 100;
/// UBX-NAV-PVT message class.
pub const UBX_NAV_CLASS: u8 = 0x01;
/// UBX-NAV-PVT message identifier.
pub const UBX_NAV_PVT_ID: u8 = 0x07;
/// Default software freshness limit for a 1 Hz navigation stream.
pub const DEFAULT_MAX_FIX_AGE_US: u64 = 5_000_000;

/// UART framing used by the EVK-M101 reference profile.
pub const EVK_M101_UART_CONFIG: UartConfig = UartConfig {
    baud_rate: EVK_M101_UART_BAUD,
    data_bits: 8,
    stop_bits_half: 2,
    parity_enabled: false,
};
/// UART framing used by the bare MAX-M10S module data-sheet default.
pub const MODULE_DEFAULT_UART_CONFIG: UartConfig = UartConfig {
    baud_rate: MODULE_DEFAULT_UART_BAUD,
    data_bits: 8,
    stop_bits_half: 2,
    parity_enabled: false,
};

/// Typed failure from parsing or using the bounded GNSS UART adapter.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DriverFault {
    /// UART framing, timeout, or transfer bounds are invalid.
    InvalidTransportConfig,
    /// UART operation exceeded its supplied deadline.
    Timeout,
    /// UART operation was cancelled.
    Cancelled,
    /// UART implementation does not support the requested operation.
    Unsupported,
    /// UART resource is busy.
    Busy,
    /// UART transfer exceeded its declared bound.
    TransferTooLarge,
    /// UART adapter reported a transport-specific failure.
    Transport,
    /// NMEA or UBX checksum did not match the frame contents.
    ChecksumMismatch,
    /// Frame shape, field count, or protocol payload length is invalid.
    MalformedFrame,
    /// Frame exceeded the fixed parser capacity.
    FrameTooLong,
    /// Coordinate, timestamp, or epoch pairing is invalid.
    InvalidObservation,
}

/// Origin of a decoded GNSS fix.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum MessageSource {
    /// NMEA GGA and RMC sentences paired for the same UTC epoch.
    Nmea,
    /// UBX-NAV-PVT message, class 0x01 / ID 0x07.
    UbxNavPvt,
}

/// Typed NMEA GGA fix-quality value; unknown values are preserved.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum NmeaFixQuality {
    /// Invalid or no fix.
    Invalid,
    /// Autonomous GNSS fix.
    Autonomous,
    /// Differential GNSS fix.
    Differential,
    /// PPS fix.
    Pps,
    /// RTK fixed solution.
    RtkFixed,
    /// RTK float solution.
    RtkFloat,
    /// Estimated/dead-reckoning solution; not accepted as a GNSS fix.
    Estimated,
    /// Manually entered position; not accepted as a GNSS fix.
    Manual,
    /// Simulated position; not accepted as a physical GNSS fix.
    Simulation,
    /// Future or receiver-specific raw quality value.
    Unknown(u8),
}

impl NmeaFixQuality {
    fn from_raw(value: u8) -> Self {
        match value {
            0 => Self::Invalid,
            1 => Self::Autonomous,
            2 => Self::Differential,
            3 => Self::Pps,
            4 => Self::RtkFixed,
            5 => Self::RtkFloat,
            6 => Self::Estimated,
            7 => Self::Manual,
            8 => Self::Simulation,
            other => Self::Unknown(other),
        }
    }

    fn is_usable(self) -> bool {
        matches!(
            self,
            Self::Autonomous | Self::Differential | Self::Pps | Self::RtkFixed | Self::RtkFloat
        )
    }
}

/// Typed UBX-NAV-PVT fix type; unknown values are preserved.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum UbxFixType {
    /// No fix.
    NoFix,
    /// Dead-reckoning-only solution.
    DeadReckoningOnly,
    /// Two-dimensional position fix.
    TwoDimensional,
    /// Three-dimensional position fix.
    ThreeDimensional,
    /// GNSS plus dead-reckoning combined solution.
    GnssDeadReckoning,
    /// Time-only fix without a usable position.
    TimeOnly,
    /// Future or receiver-specific raw fix type.
    Unknown(u8),
}

impl UbxFixType {
    fn from_raw(value: u8) -> Self {
        match value {
            0 => Self::NoFix,
            1 => Self::DeadReckoningOnly,
            2 => Self::TwoDimensional,
            3 => Self::ThreeDimensional,
            4 => Self::GnssDeadReckoning,
            5 => Self::TimeOnly,
            other => Self::Unknown(other),
        }
    }

    fn is_usable(self) -> bool {
        matches!(
            self,
            Self::TwoDimensional | Self::ThreeDimensional | Self::GnssDeadReckoning
        )
    }
}

/// Quality metadata retained alongside a decoded position.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct GnssQuality {
    /// NMEA or UBX source format.
    pub message_source: MessageSource,
    /// Raw NMEA fix-quality classification, when decoded from GGA.
    pub nmea_fix_quality: Option<NmeaFixQuality>,
    /// Raw UBX fix-type classification, when decoded from NAV-PVT.
    pub ubx_fix_type: Option<UbxFixType>,
    /// Number of satellites used in the navigation solution, when available.
    pub satellites_used: Option<u8>,
    /// NMEA horizontal dilution of precision; not a metre accuracy estimate.
    pub hdop: Option<f64>,
    /// UBX position dilution of precision; not an HDOP or accuracy estimate.
    pub p_dop: Option<f64>,
    /// UBX receiver's GNSS-fix-valid flag.
    pub gnss_fix_ok: bool,
    /// Whether the receiver reports a differential solution.
    pub differential: bool,
}

/// Last decoded GNSS observation, including its source-quality metadata.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct GnssFix {
    /// WGS84 position; altitude is present only when its reference is explicit.
    pub position: GeographicPosition,
    /// Receiver observation time, not host read time.
    pub timestamp_utc: UtcTimestampMicros,
    /// Receiver-reported horizontal accuracy, when supplied by UBX-NAV-PVT.
    pub accuracy_m: Option<f64>,
    /// Raw receiver quality fields.
    pub quality: GnssQuality,
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum FixUpdate {
    Fix(GnssFix),
    NoFix {
        timestamp_utc: Option<UtcTimestampMicros>,
        quality: GnssQuality,
    },
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct GgaData {
    time_of_day_ms: u32,
    latitude_deg: f64,
    longitude_deg: f64,
    quality: NmeaFixQuality,
    satellites: u8,
    hdop: Option<f64>,
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct RmcData {
    time_of_day_ms: u32,
    timestamp_utc: Option<UtcTimestampMicros>,
    active: bool,
    latitude_deg: f64,
    longitude_deg: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum NmeaMessage {
    Gga(GgaData),
    Rmc(RmcData),
}

#[derive(Clone, Copy, Debug, Default)]
struct NmeaAccumulator {
    gga: Option<GgaData>,
    rmc: Option<RmcData>,
}

impl NmeaAccumulator {
    fn update(&mut self, message: NmeaMessage) -> Result<Option<FixUpdate>, DriverFault> {
        match message {
            NmeaMessage::Gga(value) => self.gga = Some(value),
            NmeaMessage::Rmc(value) => self.rmc = Some(value),
        }

        let (Some(gga), Some(rmc)) = (self.gga, self.rmc) else {
            return Ok(None);
        };
        if gga.time_of_day_ms != rmc.time_of_day_ms {
            return Ok(None);
        }

        let quality = GnssQuality {
            message_source: MessageSource::Nmea,
            nmea_fix_quality: Some(gga.quality),
            ubx_fix_type: None,
            satellites_used: Some(gga.satellites),
            hdop: gga.hdop,
            p_dop: None,
            gnss_fix_ok: rmc.active && gga.quality.is_usable(),
            differential: matches!(gga.quality, NmeaFixQuality::Differential),
        };

        if !rmc.active || !gga.quality.is_usable() || gga.satellites == 0 {
            return Ok(Some(FixUpdate::NoFix {
                timestamp_utc: rmc.timestamp_utc,
                quality,
            }));
        }

        if (gga.latitude_deg - rmc.latitude_deg).abs() > 0.0001
            || (gga.longitude_deg - rmc.longitude_deg).abs() > 0.0001
        {
            return Err(DriverFault::InvalidObservation);
        }

        let Some(timestamp_utc) = rmc.timestamp_utc else {
            return Ok(Some(FixUpdate::NoFix {
                timestamp_utc: None,
                quality,
            }));
        };

        Ok(Some(FixUpdate::Fix(GnssFix {
            position: GeographicPosition {
                latitude_deg: gga.latitude_deg,
                longitude_deg: gga.longitude_deg,
                altitude_m: None,
                reference: CoordinateReference::Wgs84,
            },
            timestamp_utc,
            accuracy_m: None,
            quality,
        })))
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum FrameMode {
    Idle,
    Nmea,
    Ubx,
}

struct FrameParser {
    buffer: [u8; MAX_FRAME_BYTES],
    length: usize,
    expected_length: usize,
    mode: FrameMode,
    nmea: NmeaAccumulator,
}

impl FrameParser {
    const fn new() -> Self {
        Self {
            buffer: [0; MAX_FRAME_BYTES],
            length: 0,
            expected_length: 0,
            mode: FrameMode::Idle,
            nmea: NmeaAccumulator {
                gga: None,
                rmc: None,
            },
        }
    }

    fn reset_frame(&mut self) {
        self.length = 0;
        self.expected_length = 0;
        self.mode = FrameMode::Idle;
    }

    fn push(&mut self, byte: u8) -> Result<Option<FixUpdate>, DriverFault> {
        if self.mode == FrameMode::Idle {
            match byte {
                b'$' => {
                    self.mode = FrameMode::Nmea;
                    self.buffer[0] = byte;
                    self.length = 1;
                }
                0xB5 => {
                    self.mode = FrameMode::Ubx;
                    self.buffer[0] = byte;
                    self.length = 1;
                }
                _ => {}
            }
            return Ok(None);
        }

        if self.length >= self.buffer.len()
            || (self.mode == FrameMode::Nmea && self.length >= MAX_NMEA_FRAME_BYTES)
        {
            self.reset_frame();
            return Err(DriverFault::FrameTooLong);
        }
        self.buffer[self.length] = byte;
        self.length += 1;

        match self.mode {
            FrameMode::Idle => Ok(None),
            FrameMode::Nmea => {
                if byte == b'$' && self.length > 1 {
                    self.buffer[0] = b'$';
                    self.length = 1;
                    return Ok(None);
                }
                if byte != b'\n' {
                    return Ok(None);
                }
                let line_length = self.length;
                let parsed = parse_nmea_line(&self.buffer[..line_length]);
                self.reset_frame();
                match parsed? {
                    Some(message) => self.nmea.update(message),
                    None => Ok(None),
                }
            }
            FrameMode::Ubx => {
                if self.length == 2 && self.buffer[1] != 0x62 {
                    self.reset_frame();
                    return Err(DriverFault::MalformedFrame);
                }
                if self.length == 6 {
                    let payload_length =
                        u16::from_le_bytes([self.buffer[4], self.buffer[5]]) as usize;
                    self.expected_length = 8 + payload_length;
                    if self.expected_length > self.buffer.len() {
                        self.reset_frame();
                        return Err(DriverFault::FrameTooLong);
                    }
                }
                if self.expected_length != 0 && self.length == self.expected_length {
                    let parsed = parse_ubx_frame(&self.buffer[..self.length]);
                    self.reset_frame();
                    parsed
                } else {
                    Ok(None)
                }
            }
        }
    }
}

/// Bounded, host-testable u-blox M10 UART provider.
pub struct UbloxM10<B: UartBus> {
    bus: B,
    uart_config: UartConfig,
    bounds: OperationBounds,
    max_fix_age_us: u64,
    evidence_class: EvidenceClass,
    parser: FrameParser,
    last_fix: Option<GnssFix>,
    last_quality: Option<GnssQuality>,
    last_no_fix_timestamp: Option<UtcTimestampMicros>,
    no_fix_seen: bool,
    force_stale: bool,
    last_fault: Option<DriverFault>,
}

impl<B: UartBus> UbloxM10<B> {
    /// Configure an explicit UART profile and finite read bounds.
    pub fn new(
        mut bus: B,
        uart_config: UartConfig,
        bounds: OperationBounds,
        max_fix_age_us: u64,
        evidence_class: EvidenceClass,
    ) -> Result<Self, DriverFault> {
        if !uart_config.is_valid()
            || uart_config.data_bits != 8
            || uart_config.stop_bits_half != 2
            || uart_config.parity_enabled
            || bounds.max_bytes < MAX_READ_BYTES
            || bounds.timeout_us == 0
            || max_fix_age_us == 0
        {
            return Err(DriverFault::InvalidTransportConfig);
        }
        bus.configure(uart_config, bounds).map_err(map_bus_error)?;
        Ok(Self {
            bus,
            uart_config,
            bounds,
            max_fix_age_us,
            evidence_class,
            parser: FrameParser::new(),
            last_fix: None,
            last_quality: None,
            last_no_fix_timestamp: None,
            no_fix_seen: false,
            force_stale: false,
            last_fault: None,
        })
    }

    /// Construct the EVK-M101 reference profile at its documented 38400 baud.
    pub fn evk_m101(
        bus: B,
        bounds: OperationBounds,
        evidence_class: EvidenceClass,
    ) -> Result<Self, DriverFault> {
        Self::new(
            bus,
            EVK_M101_UART_CONFIG,
            bounds,
            DEFAULT_MAX_FIX_AGE_US,
            evidence_class,
        )
    }

    /// Construct the bare MAX-M10S module data-sheet default at 9600 baud.
    pub fn module_default(
        bus: B,
        bounds: OperationBounds,
        evidence_class: EvidenceClass,
    ) -> Result<Self, DriverFault> {
        Self::new(
            bus,
            MODULE_DEFAULT_UART_CONFIG,
            bounds,
            DEFAULT_MAX_FIX_AGE_US,
            evidence_class,
        )
    }

    /// Read and parse at most MAX_READ_BYTES within the configured deadline.
    pub fn poll(&mut self) -> Result<Option<GnssFix>, DriverFault> {
        let mut latest_fix = None;
        for read_index in 0..MAX_POLL_READS {
            let mut bytes = [0u8; MAX_READ_BYTES];
            let count = match self.bus.read(&mut bytes, self.bounds) {
                Ok(count) => count,
                Err(BusError::Timeout) if read_index > 0 => break,
                Err(error) => return Err(map_bus_error(error)),
            };
            if count > bytes.len() || count > self.bounds.max_bytes {
                return Err(DriverFault::TransferTooLarge);
            }
            if count == 0 {
                break;
            }

            for byte in bytes.iter().take(count) {
                if let Some(update) = self.parser.push(*byte)? {
                    match update {
                        FixUpdate::Fix(fix) => {
                            self.last_fix = Some(fix);
                            self.last_quality = Some(fix.quality);
                            self.last_no_fix_timestamp = None;
                            self.no_fix_seen = false;
                            self.force_stale = false;
                            self.last_fault = None;
                            latest_fix = Some(fix);
                        }
                        FixUpdate::NoFix {
                            timestamp_utc,
                            quality,
                        } => {
                            self.last_quality = Some(quality);
                            self.last_no_fix_timestamp = timestamp_utc;
                            self.no_fix_seen = true;
                            self.last_fault = None;
                        }
                    }
                }
            }
            if count < MAX_READ_BYTES {
                break;
            }
        }
        Ok(latest_fix)
    }

    /// Reconfigure UART and reset partial parser state after a transport fault.
    ///
    /// The last valid position is retained only as stale last-known evidence;
    /// recovery never replays it as a new observation.
    pub fn recover(&mut self) -> Result<(), DriverFault> {
        self.bus
            .configure(self.uart_config, self.bounds)
            .map_err(map_bus_error)?;
        self.parser = FrameParser::new();
        self.force_stale = true;
        self.last_fault = None;
        Ok(())
    }

    /// Last parsed quality fields, including raw NMEA/UBX fix classification.
    pub const fn last_quality(&self) -> Option<GnssQuality> {
        self.last_quality
    }

    /// Most recent parser or transport fault, if any.
    pub const fn last_fault(&self) -> Option<DriverFault> {
        self.last_fault
    }

    /// Consume the provider and return the underlying UART adapter.
    pub fn into_bus(self) -> B {
        self.bus
    }

    fn estimate_from_state(&self, now_utc: UtcTimestampMicros) -> LocationEstimate {
        if let Some(fix) = self.last_fix {
            let age_us = if now_utc.0 >= fix.timestamp_utc.0 {
                now_utc.0 - fix.timestamp_utc.0
            } else {
                u64::MAX
            };
            let fresh = !self.force_stale && !self.no_fix_seen && age_us <= self.max_fix_age_us;
            return LocationEstimate {
                position: LocationPosition::Geographic(fix.position),
                source: LocationSource::Gnss,
                evidence_class: self.evidence_class,
                accuracy_m: fix.accuracy_m,
                confidence: None,
                timestamp_utc: Some(fix.timestamp_utc),
                freshness: if fresh {
                    LocationFreshness::Fresh
                } else {
                    LocationFreshness::Stale
                },
            };
        }

        if let Some(timestamp) = self.last_no_fix_timestamp {
            return LocationEstimate::unknown(
                LocationSource::Gnss,
                self.evidence_class,
                UnknownReason::NoFix,
                timestamp,
            );
        }

        let reason = if self.last_fault.is_some() || !self.no_fix_seen {
            UnknownReason::ProviderUnavailable
        } else {
            UnknownReason::NoFix
        };
        LocationEstimate::missing(LocationSource::Gnss, self.evidence_class, reason)
    }
}

impl<B: UartBus> LocationProvider for UbloxM10<B> {
    fn source(&self) -> LocationSource {
        LocationSource::Gnss
    }

    fn estimate(&mut self, now_utc: UtcTimestampMicros) -> LocationEstimate {
        if let Err(fault) = self.poll() {
            self.last_fault = Some(fault);
        }
        self.estimate_from_state(now_utc)
    }
}

fn map_bus_error<E>(error: BusError<E>) -> DriverFault {
    match error {
        BusError::Timeout => DriverFault::Timeout,
        BusError::Cancelled => DriverFault::Cancelled,
        BusError::Unsupported => DriverFault::Unsupported,
        BusError::InvalidArgument => DriverFault::InvalidTransportConfig,
        BusError::Busy => DriverFault::Busy,
        BusError::TransferTooLarge => DriverFault::TransferTooLarge,
        BusError::Transport(_) => DriverFault::Transport,
    }
}

fn parse_nmea_line(line: &[u8]) -> Result<Option<NmeaMessage>, DriverFault> {
    let mut end = line.len();
    while end > 0 && (line[end - 1] == b'\n' || line[end - 1] == b'\r') {
        end -= 1;
    }
    if end < 7 || line[0] != b'$' {
        return Err(DriverFault::MalformedFrame);
    }
    let star = line[..end]
        .iter()
        .position(|byte| *byte == b'*')
        .ok_or(DriverFault::ChecksumMismatch)?;
    if star + 3 != end {
        return Err(DriverFault::MalformedFrame);
    }
    let expected = parse_hex_byte(&line[star + 1..star + 3])?;
    let actual = line[1..star].iter().fold(0u8, |sum, byte| sum ^ byte);
    if expected != actual {
        return Err(DriverFault::ChecksumMismatch);
    }

    let body = str::from_utf8(&line[1..star]).map_err(|_| DriverFault::MalformedFrame)?;
    let mut fields = body.split(',');
    let sentence = fields.next().ok_or(DriverFault::MalformedFrame)?;
    if sentence.len() < 5 {
        return Err(DriverFault::MalformedFrame);
    }

    if sentence.ends_with("GGA") {
        let time = parse_time(fields.next().unwrap_or(""))?;
        let latitude_field = fields.next().unwrap_or("");
        let latitude_hemisphere = fields.next().unwrap_or("");
        let longitude_field = fields.next().unwrap_or("");
        let longitude_hemisphere = fields.next().unwrap_or("");
        let quality = NmeaFixQuality::from_raw(parse_u8(fields.next().unwrap_or(""))?);
        let satellites = parse_u8(fields.next().unwrap_or(""))?;
        let hdop = parse_optional_decimal(fields.next().unwrap_or(""), 100);
        let (latitude, longitude) = if quality.is_usable() {
            (
                parse_coordinate(latitude_field, latitude_hemisphere, true)?,
                parse_coordinate(longitude_field, longitude_hemisphere, false)?,
            )
        } else {
            (0.0, 0.0)
        };
        return Ok(Some(NmeaMessage::Gga(GgaData {
            time_of_day_ms: time.0,
            latitude_deg: latitude,
            longitude_deg: longitude,
            quality,
            satellites,
            hdop,
        })));
    }

    if sentence.ends_with("RMC") {
        let time = parse_time(fields.next().unwrap_or(""))?;
        let status = fields.next().unwrap_or("");
        let latitude_field = fields.next().unwrap_or("");
        let latitude_hemisphere = fields.next().unwrap_or("");
        let longitude_field = fields.next().unwrap_or("");
        let longitude_hemisphere = fields.next().unwrap_or("");
        let _speed_knots = fields.next().unwrap_or("");
        let _course_degrees = fields.next().unwrap_or("");
        let date_field = fields.next().unwrap_or("");
        let timestamp = if date_field.is_empty() {
            None
        } else {
            let date = parse_date(date_field)?;
            Some(timestamp_from_parts(
                date.0,
                date.1,
                date.2,
                time.1,
                time.2,
                time.3,
                (time.4 as i32) * 1_000_000,
            )?)
        };
        let (latitude, longitude) = if status == "A" {
            (
                parse_coordinate(latitude_field, latitude_hemisphere, true)?,
                parse_coordinate(longitude_field, longitude_hemisphere, false)?,
            )
        } else {
            (0.0, 0.0)
        };
        return Ok(Some(NmeaMessage::Rmc(RmcData {
            time_of_day_ms: time.0,
            timestamp_utc: timestamp,
            active: status == "A",
            latitude_deg: latitude,
            longitude_deg: longitude,
        })));
    }

    Ok(None)
}

fn parse_ubx_frame(frame: &[u8]) -> Result<Option<FixUpdate>, DriverFault> {
    if frame.len() < 8 || frame[0] != 0xB5 || frame[1] != 0x62 {
        return Err(DriverFault::MalformedFrame);
    }
    let payload_length = u16::from_le_bytes([frame[4], frame[5]]) as usize;
    if frame.len() != 8 + payload_length {
        return Err(DriverFault::MalformedFrame);
    }
    let mut ck_a = 0u8;
    let mut ck_b = 0u8;
    for byte in &frame[2..(6 + payload_length)] {
        ck_a = ck_a.wrapping_add(*byte);
        ck_b = ck_b.wrapping_add(ck_a);
    }
    if frame[frame.len() - 2] != ck_a || frame[frame.len() - 1] != ck_b {
        return Err(DriverFault::ChecksumMismatch);
    }
    if frame[2] != UBX_NAV_CLASS || frame[3] != UBX_NAV_PVT_ID {
        return Ok(None);
    }
    if payload_length != UBX_NAV_PVT_PAYLOAD_BYTES {
        return Err(DriverFault::MalformedFrame);
    }
    decode_nav_pvt(&frame[6..(6 + payload_length)]).map(Some)
}

fn decode_nav_pvt(payload: &[u8]) -> Result<FixUpdate, DriverFault> {
    if payload.len() != UBX_NAV_PVT_PAYLOAD_BYTES {
        return Err(DriverFault::MalformedFrame);
    }
    let valid = payload[11];
    let timestamp = if valid & 0x03 == 0x03 {
        let year = read_u16(payload, 4)? as i32;
        let month = payload[6] as u32;
        let day = payload[7] as u32;
        let hour = payload[8] as u32;
        let minute = payload[9] as u32;
        let second = payload[10] as u32;
        let nano = read_i32(payload, 16)?;
        Some(timestamp_from_parts(
            year, month, day, hour, minute, second, nano,
        )?)
    } else {
        None
    };

    let fix_type_raw = payload[20];
    let flags = payload[21];
    let gnss_fix_ok = flags & 0x01 != 0;
    let fix_type = UbxFixType::from_raw(fix_type_raw);
    let satellites = payload[23];
    let p_dop_raw = read_u16(payload, 76)?;
    let quality = GnssQuality {
        message_source: MessageSource::UbxNavPvt,
        nmea_fix_quality: None,
        ubx_fix_type: Some(fix_type),
        satellites_used: Some(satellites),
        hdop: None,
        p_dop: Some(p_dop_raw as f64 / 100.0),
        gnss_fix_ok,
        differential: flags & 0x02 != 0,
    };

    if !gnss_fix_ok || !fix_type.is_usable() || satellites == 0 {
        return Ok(FixUpdate::NoFix {
            timestamp_utc: timestamp,
            quality,
        });
    }
    let Some(timestamp_utc) = timestamp else {
        return Ok(FixUpdate::NoFix {
            timestamp_utc: None,
            quality,
        });
    };

    let longitude = read_i32(payload, 24)? as f64 / 10_000_000.0;
    let latitude = read_i32(payload, 28)? as f64 / 10_000_000.0;
    let height_m = read_i32(payload, 32)? as f64 / 1000.0;
    let horizontal_accuracy = read_u32(payload, 40)? as f64 / 1000.0;
    let position = GeographicPosition {
        latitude_deg: latitude,
        longitude_deg: longitude,
        altitude_m: Some(height_m),
        reference: CoordinateReference::Wgs84,
    };
    position
        .validate()
        .map_err(|_| DriverFault::InvalidObservation)?;

    Ok(FixUpdate::Fix(GnssFix {
        position,
        timestamp_utc,
        accuracy_m: if horizontal_accuracy > 0.0 {
            Some(horizontal_accuracy)
        } else {
            None
        },
        quality,
    }))
}

fn parse_coordinate(value: &str, hemisphere: &str, latitude: bool) -> Result<f64, DriverFault> {
    let scaled = parse_decimal_scaled(value, 1_000_000).ok_or(DriverFault::InvalidObservation)?;
    if scaled < 0 {
        return Err(DriverFault::InvalidObservation);
    }
    let degrees = scaled / 100_000_000;
    let minutes_scaled = scaled % 100_000_000;
    if minutes_scaled >= 6_000_000_0 {
        return Err(DriverFault::InvalidObservation);
    }
    let mut decimal = degrees as f64 + (minutes_scaled as f64 / 1_000_000.0) / 60.0;
    match (latitude, hemisphere) {
        (true, "N") | (false, "E") => {}
        (true, "S") | (false, "W") => decimal = -decimal,
        _ => return Err(DriverFault::InvalidObservation),
    }
    if (latitude && decimal.abs() > 90.0) || (!latitude && decimal.abs() > 180.0) {
        return Err(DriverFault::InvalidObservation);
    }
    Ok(decimal)
}

fn parse_decimal_scaled(value: &str, scale: i64) -> Option<i64> {
    if value.is_empty() || scale <= 0 {
        return None;
    }
    let bytes = value.as_bytes();
    let mut index = 0usize;
    let negative = bytes.first() == Some(&b'-');
    if negative || bytes.first() == Some(&b'+') {
        index += 1;
    }
    let mut whole = 0i64;
    let mut fractional = 0i64;
    let mut fractional_scale = 1i64;
    let mut seen_dot = false;
    let mut seen_digit = false;
    for byte in bytes.iter().skip(index) {
        match *byte {
            b'.' if !seen_dot => seen_dot = true,
            b'0'..=b'9' => {
                seen_digit = true;
                let digit = (*byte - b'0') as i64;
                if seen_dot {
                    if fractional_scale < scale {
                        fractional = fractional.saturating_mul(10).saturating_add(digit);
                        fractional_scale = fractional_scale.saturating_mul(10);
                    }
                } else {
                    whole = whole.saturating_mul(10).saturating_add(digit);
                }
            }
            _ => return None,
        }
    }
    if !seen_digit {
        return None;
    }
    while fractional_scale < scale {
        fractional = fractional.saturating_mul(10);
        fractional_scale = fractional_scale.saturating_mul(10);
    }
    let result = whole.saturating_mul(scale).saturating_add(fractional);
    Some(if negative { -result } else { result })
}

fn parse_optional_decimal(value: &str, scale: i64) -> Option<f64> {
    if value.is_empty() {
        None
    } else {
        parse_decimal_scaled(value, scale).map(|scaled| scaled as f64 / scale as f64)
    }
}

fn parse_time(value: &str) -> Result<(u32, u32, u32, u32, u32), DriverFault> {
    let bytes = value.as_bytes();
    if bytes.len() < 6 {
        return Err(DriverFault::InvalidObservation);
    }
    let hour = parse_two_digits(&bytes[0..2])?;
    let minute = parse_two_digits(&bytes[2..4])?;
    let second = parse_two_digits(&bytes[4..6])?;
    if hour > 23 || minute > 59 || second > 59 {
        return Err(DriverFault::InvalidObservation);
    }
    let millis = if bytes.len() > 6 {
        if bytes[6] != b'.' {
            return Err(DriverFault::InvalidObservation);
        }
        let mut value = 0u32;
        let mut digits = 0u32;
        for byte in bytes.iter().skip(7) {
            if !byte.is_ascii_digit() {
                return Err(DriverFault::InvalidObservation);
            }
            if digits < 3 {
                value = value * 10 + (*byte - b'0') as u32;
            }
            digits += 1;
        }
        while digits < 3 {
            value *= 10;
            digits += 1;
        }
        value
    } else {
        0
    };
    let time_of_day_ms = ((hour * 3600 + minute * 60 + second) * 1000) + millis;
    Ok((time_of_day_ms, hour, minute, second, millis))
}

fn parse_date(value: &str) -> Result<(i32, u32, u32), DriverFault> {
    let bytes = value.as_bytes();
    if bytes.len() != 6 {
        return Err(DriverFault::InvalidObservation);
    }
    let day = parse_two_digits(&bytes[0..2])?;
    let month = parse_two_digits(&bytes[2..4])?;
    let short_year = parse_two_digits(&bytes[4..6])?;
    let year = if short_year >= 80 {
        1900 + short_year as i32
    } else {
        2000 + short_year as i32
    };
    if day == 0 || day > 31 || month == 0 || month > 12 {
        return Err(DriverFault::InvalidObservation);
    }
    Ok((year, month, day))
}

fn timestamp_from_parts(
    year: i32,
    month: u32,
    day: u32,
    hour: u32,
    minute: u32,
    second: u32,
    nano: i32,
) -> Result<UtcTimestampMicros, DriverFault> {
    if !(1970..=2200).contains(&year)
        || !(-1_000_000_000..=1_000_000_000).contains(&nano)
        || month == 0
        || month > 12
        || day == 0
        || day > days_in_month(year, month)
        || hour > 23
        || minute > 59
        || second > 59
    {
        return Err(DriverFault::InvalidObservation);
    }
    let days = days_from_civil(year, month, day).ok_or(DriverFault::InvalidObservation)?;
    let seconds = days
        .saturating_mul(86_400)
        .saturating_add((hour * 3600 + minute * 60 + second) as i64);
    let micros = seconds
        .saturating_mul(1_000_000)
        .saturating_add((nano as i64) / 1000);
    if micros < 0 {
        return Err(DriverFault::InvalidObservation);
    }
    Ok(UtcTimestampMicros(micros as u64))
}

fn days_from_civil(year: i32, month: u32, day: u32) -> Option<i64> {
    if month == 0 || month > 12 || day == 0 || day > days_in_month(year, month) {
        return None;
    }
    let adjusted_year = year - if month <= 2 { 1 } else { 0 };
    let era = if adjusted_year >= 0 {
        adjusted_year
    } else {
        adjusted_year - 399
    } / 400;
    let year_of_era = adjusted_year - era * 400;
    let month_prime = month as i32 + if month > 2 { -3 } else { 9 };
    let day_of_year = (153 * month_prime + 2) / 5 + day as i32 - 1;
    let day_of_era = year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    Some((era * 146_097 + day_of_era - 719_468) as i64)
}

fn days_in_month(year: i32, month: u32) -> u32 {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if year % 4 == 0 && (year % 100 != 0 || year % 400 == 0) => 29,
        2 => 28,
        _ => 0,
    }
}

fn parse_two_digits(bytes: &[u8]) -> Result<u32, DriverFault> {
    if bytes.len() != 2 || !bytes.iter().all(|byte| byte.is_ascii_digit()) {
        return Err(DriverFault::InvalidObservation);
    }
    Ok(((bytes[0] - b'0') as u32) * 10 + (bytes[1] - b'0') as u32)
}

fn parse_u8(value: &str) -> Result<u8, DriverFault> {
    if value.is_empty() {
        return Err(DriverFault::InvalidObservation);
    }
    value
        .parse::<u8>()
        .map_err(|_| DriverFault::InvalidObservation)
}

fn parse_hex_byte(bytes: &[u8]) -> Result<u8, DriverFault> {
    if bytes.len() != 2 {
        return Err(DriverFault::MalformedFrame);
    }
    let high = hex_nibble(bytes[0]).ok_or(DriverFault::MalformedFrame)?;
    let low = hex_nibble(bytes[1]).ok_or(DriverFault::MalformedFrame)?;
    Ok((high << 4) | low)
}

fn hex_nibble(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'A'..=b'F' => Some(byte - b'A' + 10),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        _ => None,
    }
}

fn read_u16(bytes: &[u8], offset: usize) -> Result<u16, DriverFault> {
    let slice = bytes
        .get(offset..offset + 2)
        .ok_or(DriverFault::MalformedFrame)?;
    Ok(u16::from_le_bytes([slice[0], slice[1]]))
}

fn read_u32(bytes: &[u8], offset: usize) -> Result<u32, DriverFault> {
    let slice = bytes
        .get(offset..offset + 4)
        .ok_or(DriverFault::MalformedFrame)?;
    Ok(u32::from_le_bytes([slice[0], slice[1], slice[2], slice[3]]))
}

fn read_i32(bytes: &[u8], offset: usize) -> Result<i32, DriverFault> {
    let slice = bytes
        .get(offset..offset + 4)
        .ok_or(DriverFault::MalformedFrame)?;
    Ok(i32::from_le_bytes([slice[0], slice[1], slice[2], slice[3]]))
}

#[cfg(test)]
mod tests;
