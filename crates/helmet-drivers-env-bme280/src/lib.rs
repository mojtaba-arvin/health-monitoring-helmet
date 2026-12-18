#![no_std]
//! Bosch BME280 raw environmental driver.
//!
//! Datasheet: BST-BME280-DS001-24 Rev 1.24 (2024-02).
//! https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf
//!
//! This driver exposes raw ADC values and the identity of the factory
//! calibration coefficients. It does not derive altitude, weather, heat-stress,
//! physiological values, or any clinical/safety conclusion. Both I2C and SPI
//! adapters use the HAL's explicit transaction bounds. Physical board support
//! remains a separate profile-bound HIL decision.

use core::convert::TryFrom;

use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
use helmet_hal::{
    bus::{
        BusError, I2cAddress, I2cBus, OperationBounds, SpiBus, SpiConfig, SpiMode,
    },
    peripherals::MonotonicClock,
    EnvironmentalPort, EnvironmentalSample, SampleMetadata, SampleRead,
};

/// BME280 chip identifier register.
pub const REG_ID: u8 = 0xD0;
/// BME280 chip identifier value; BMP280 uses a different identifier.
pub const CHIP_ID: u8 = 0x60;
/// Soft-reset register.
pub const REG_RESET: u8 = 0xE0;
/// Soft-reset command.
pub const RESET_COMMAND: u8 = 0xB6;
/// Status register.
pub const REG_STATUS: u8 = 0xF3;
/// Humidity control register.
pub const REG_CTRL_HUM: u8 = 0xF2;
/// Measurement control register.
pub const REG_CTRL_MEAS: u8 = 0xF4;
/// Configuration register.
pub const REG_CONFIG: u8 = 0xF5;
/// First pressure data register.
pub const REG_PRESS_MSB: u8 = 0xF7;
/// First temperature calibration register.
pub const REG_CALIB_T1: u8 = 0x88;
/// First humidity calibration register.
pub const REG_CALIB_H2: u8 = 0xE1;
/// Maximum contiguous register read used by the calibration decoder.
pub const MAX_REGISTER_READ_BYTES: usize = 26;
/// Default BME280 I2C address when SDO is low.
pub const I2C_ADDRESS_LOW: u8 = 0x76;
/// Default BME280 I2C address when SDO is high.
pub const I2C_ADDRESS_HIGH: u8 = 0x77;
/// Maximum supported four-wire SPI clock from the selected datasheet revision.
pub const MAX_I2C_FREQUENCY_HZ: u32 = 3_400_000;
/// Maximum supported four-wire SPI clock from the selected datasheet revision.
pub const MAX_SPI_FREQUENCY_HZ: u32 = 10_000_000;
/// Datasheet identifier implemented by this driver.
pub const DATASHEET_REVISION: &str = "BST-BME280-DS001-24 Rev 1.24";

/// Delay provider supplied by the selected BSP or deterministic host fixture.
pub trait DelayUs {
    /// Wait for at least the requested number of microseconds.
    fn delay_us(&mut self, delay_us: u32);
}

/// Register transport used by the BME280 driver.
pub trait RegisterIo {
    /// Adapter-specific transport error.
    type Error;

    /// Read one contiguous register range within the supplied operation bound.
    fn read_registers(
        &mut self,
        register: u8,
        output: &mut [u8],
    ) -> Result<(), BusError<Self::Error>>;

    /// Write one contiguous register range within the adapter's operation bound.
    fn write_registers(
        &mut self,
        register: u8,
        bytes: &[u8],
    ) -> Result<(), BusError<Self::Error>>;

    /// Delay using the BSP's bounded monotonic timing facility.
    fn delay_us(&mut self, delay_us: u32);
}

/// Bounded I2C register adapter for BME280.
pub struct I2cAdapter<B, D> {
    bus: B,
    delay: D,
    address: I2cAddress,
    bounds: OperationBounds,
}

impl<B, D> I2cAdapter<B, D>
where
    B: I2cBus,
    D: DelayUs,
{
    /// Construct an adapter for address 0x76 or 0x77 and explicit bounds.
    pub fn new(
        bus: B,
        delay: D,
        address: u8,
        bus_frequency_hz: u32,
        bounds: OperationBounds,
    ) -> Result<Self, DriverFault> {
        if (address != I2C_ADDRESS_LOW && address != I2C_ADDRESS_HIGH)
            || bus_frequency_hz == 0
            || bus_frequency_hz > MAX_I2C_FREQUENCY_HZ
        {
            return Err(DriverFault::InvalidTransportConfig);
        }
        if bounds.max_bytes < MAX_REGISTER_READ_BYTES || bounds.timeout_us == 0 {
            return Err(DriverFault::InvalidTransportConfig);
        }
        let address =
            I2cAddress::seven_bit(address).ok_or(DriverFault::InvalidTransportConfig)?;
        Ok(Self {
            bus,
            delay,
            address,
            bounds,
        })
    }

    /// Consume the adapter and return its bus and delay provider.
    pub fn into_parts(self) -> (B, D) {
        (self.bus, self.delay)
    }
}

impl<B, D> RegisterIo for I2cAdapter<B, D>
where
    B: I2cBus,
    D: DelayUs,
{
    type Error = B::Error;

    fn read_registers(
        &mut self,
        register: u8,
        output: &mut [u8],
    ) -> Result<(), BusError<Self::Error>> {
        if output.len() > MAX_REGISTER_READ_BYTES
            || self.bounds.validate_transfer(1, output.len()).is_err()
        {
            return Err(BusError::TransferTooLarge);
        }
        self.bus
            .write_read(self.address, &[register], output, self.bounds)
    }

    fn write_registers(
        &mut self,
        register: u8,
        bytes: &[u8],
    ) -> Result<(), BusError<Self::Error>> {
        if bytes.len() != 1 || self.bounds.validate_transfer(2, 0).is_err() {
            return Err(BusError::TransferTooLarge);
        }
        let message = [register, bytes[0]];
        self.bus.write(self.address, &message, self.bounds)
    }

    fn delay_us(&mut self, delay_us: u32) {
        self.delay.delay_us(delay_us);
    }
}

/// Bounded four-wire SPI register adapter for BME280.
pub struct SpiAdapter<B, D> {
    bus: B,
    delay: D,
    chip_select: u16,
    bounds: OperationBounds,
}

impl<B, D> SpiAdapter<B, D>
where
    B: SpiBus,
    D: DelayUs,
{
    /// Configure an explicit four-wire SPI mode 0 or 3 transaction path.
    pub fn new(
        mut bus: B,
        delay: D,
        chip_select: u16,
        config: SpiConfig,
        bounds: OperationBounds,
    ) -> Result<Self, DriverFault> {
        if !config.is_valid()
            || config.frequency_hz > MAX_SPI_FREQUENCY_HZ
            || !matches!(config.mode, SpiMode::Mode0 | SpiMode::Mode3)
            || !config.chip_select_active_low
            || config.chip_select_setup_us == 0
            || config.chip_select_hold_us == 0
            || bounds.max_bytes < MAX_REGISTER_READ_BYTES + 1
            || bounds.timeout_us == 0
        {
            return Err(DriverFault::InvalidTransportConfig);
        }
        bus.configure(config, bounds).map_err(map_bus_error)?;
        Ok(Self {
            bus,
            delay,
            chip_select,
            bounds,
        })
    }

    /// Consume the adapter and return its bus and delay provider.
    pub fn into_parts(self) -> (B, D) {
        (self.bus, self.delay)
    }
}

impl<B, D> RegisterIo for SpiAdapter<B, D>
where
    B: SpiBus,
    D: DelayUs,
{
    type Error = B::Error;

    fn read_registers(
        &mut self,
        register: u8,
        output: &mut [u8],
    ) -> Result<(), BusError<Self::Error>> {
        let transfer_len = output.len().saturating_add(1);
        if output.len() > MAX_REGISTER_READ_BYTES
            || self.bounds.validate_transfer(transfer_len, transfer_len).is_err()
        {
            return Err(BusError::TransferTooLarge);
        }
        let mut tx = [0u8; MAX_REGISTER_READ_BYTES + 1];
        let mut rx = [0u8; MAX_REGISTER_READ_BYTES + 1];
        tx[0] = register | 0x80;
        self.bus.transfer(
            self.chip_select,
            &tx[..transfer_len],
            &mut rx[..transfer_len],
            self.bounds,
        )?;
        output.copy_from_slice(&rx[1..transfer_len]);
        Ok(())
    }

    fn write_registers(
        &mut self,
        register: u8,
        bytes: &[u8],
    ) -> Result<(), BusError<Self::Error>> {
        if bytes.len() != 1 || self.bounds.validate_transfer(2, 0).is_err() {
            return Err(BusError::TransferTooLarge);
        }
        let tx = [register & 0x7f, bytes[0]];
        self.bus
            .transfer(self.chip_select, &tx, &mut [], self.bounds)
    }

    fn delay_us(&mut self, delay_us: u32) {
        self.delay.delay_us(delay_us);
    }
}

/// Oversampling selection copied from the BME280 register encoding.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Oversampling {
    /// Disable this measurement channel.
    Skipped,
    /// One sample.
    X1,
    /// Two samples.
    X2,
    /// Four samples.
    X4,
    /// Eight samples.
    X8,
    /// Sixteen samples.
    X16,
}

impl Oversampling {
    const fn bits(self) -> u8 {
        match self {
            Self::Skipped => 0,
            Self::X1 => 1,
            Self::X2 => 2,
            Self::X4 => 3,
            Self::X8 => 4,
            Self::X16 => 5,
        }
    }
}

/// IIR filter coefficient selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Filter {
    /// Disable the IIR filter.
    Off,
    /// Coefficient 2.
    X2,
    /// Coefficient 4.
    X4,
    /// Coefficient 8.
    X8,
    /// Coefficient 16.
    X16,
}

impl Filter {
    const fn bits(self) -> u8 {
        match self {
            Self::Off => 0,
            Self::X2 => 1,
            Self::X4 => 2,
            Self::X8 => 3,
            Self::X16 => 4,
        }
    }
}

/// Caller-supplied measurement configuration and bounded conversion polling.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Bme280Config {
    /// Temperature oversampling; required when pressure or humidity is enabled.
    pub temperature: Oversampling,
    /// Pressure oversampling.
    pub pressure: Oversampling,
    /// Humidity oversampling.
    pub humidity: Oversampling,
    /// Pressure IIR filter setting.
    pub filter: Filter,
    /// Delay between bounded measuring-status polls, in microseconds.
    pub poll_interval_us: u32,
    /// Maximum number of measuring-status polls for one forced conversion.
    pub max_poll_attempts: u16,
    /// Stable profile-assigned acquisition configuration identity.
    pub configuration_id: u32,
}

impl Bme280Config {
    /// Validate channel dependencies and finite polling bounds.
    pub const fn is_valid(self) -> bool {
        let any_channel = !matches!(self.temperature, Oversampling::Skipped)
            || !matches!(self.pressure, Oversampling::Skipped)
            || !matches!(self.humidity, Oversampling::Skipped);
        let temperature_required = (!matches!(self.pressure, Oversampling::Skipped)
            || !matches!(self.humidity, Oversampling::Skipped))
            && matches!(self.temperature, Oversampling::Skipped);
        any_channel
            && !temperature_required
            && self.poll_interval_us > 0
            && self.max_poll_attempts > 0
    }

    const fn ctrl_hum(self) -> u8 {
        self.humidity.bits()
    }

    const fn ctrl_meas_forced(self) -> u8 {
        (self.temperature.bits() << 5) | (self.pressure.bits() << 2) | 0b01
    }

    const fn ctrl_meas_sleep(self) -> u8 {
        (self.temperature.bits() << 5) | (self.pressure.bits() << 2)
    }

    const fn config(self) -> u8 {
        self.filter.bits() << 2
    }
}

/// Factory calibration coefficients read from the exact BME280 silicon.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Bme280Calibration {
    /// Temperature calibration coefficient T1.
    pub dig_t1: u16,
    /// Temperature calibration coefficient T2.
    pub dig_t2: i16,
    /// Temperature calibration coefficient T3.
    pub dig_t3: i16,
    /// Pressure calibration coefficient P1.
    pub dig_p1: u16,
    /// Pressure calibration coefficient P2.
    pub dig_p2: i16,
    /// Pressure calibration coefficient P3.
    pub dig_p3: i16,
    /// Pressure calibration coefficient P4.
    pub dig_p4: i16,
    /// Pressure calibration coefficient P5.
    pub dig_p5: i16,
    /// Pressure calibration coefficient P6.
    pub dig_p6: i16,
    /// Pressure calibration coefficient P7.
    pub dig_p7: i16,
    /// Pressure calibration coefficient P8.
    pub dig_p8: i16,
    /// Pressure calibration coefficient P9.
    pub dig_p9: i16,
    /// Humidity calibration coefficient H1.
    pub dig_h1: u8,
    /// Humidity calibration coefficient H2.
    pub dig_h2: i16,
    /// Humidity calibration coefficient H3.
    pub dig_h3: u8,
    /// Humidity calibration coefficient H4.
    pub dig_h4: i16,
    /// Humidity calibration coefficient H5.
    pub dig_h5: i16,
    /// Humidity calibration coefficient H6.
    pub dig_h6: i8,
    /// Stable hash of all raw factory calibration bytes.
    pub calibration_id: u32,
}

impl Bme280Calibration {
    fn decode(first: &[u8; 26], humidity: &[u8; 7]) -> Result<Self, DriverFault> {
        let u16_at = |offset: usize| u16::from_le_bytes([first[offset], first[offset + 1]]);
        let i16_at = |offset: usize| i16::from_le_bytes([first[offset], first[offset + 1]]);
        let sign_extend_12 = |value: u16| {
            let value = (value & 0x0fff) as i16;
            if value & 0x0800 != 0 {
                value | !0x0fff
            } else {
                value
            }
        };
        let h4 = sign_extend_12(((humidity[3] as u16) << 4) | (humidity[4] as u16 & 0x0f));
        let h5 = sign_extend_12(((humidity[5] as u16) << 4) | ((humidity[4] as u16) >> 4));
        let mut hash = 0x811c9dc5u32;
        for byte in first.iter().chain(humidity.iter()) {
            hash ^= *byte as u32;
            hash = hash.wrapping_mul(0x01000193);
        }
        let calibration = Self {
            dig_t1: u16_at(0),
            dig_t2: i16_at(2),
            dig_t3: i16_at(4),
            dig_p1: u16_at(6),
            dig_p2: i16_at(8),
            dig_p3: i16_at(10),
            dig_p4: i16_at(12),
            dig_p5: i16_at(14),
            dig_p6: i16_at(16),
            dig_p7: i16_at(18),
            dig_p8: i16_at(20),
            dig_p9: i16_at(22),
            dig_h1: first[25],
            dig_h2: i16::from_le_bytes([humidity[0], humidity[1]]),
            dig_h3: humidity[2],
            dig_h4: h4,
            dig_h5: h5,
            dig_h6: humidity[6] as i8,
            calibration_id: hash,
        };
        if calibration.dig_t1 == 0 || calibration.dig_p1 == 0 {
            return Err(DriverFault::CalibrationInvalid);
        }
        Ok(calibration)
    }
}

/// Explicit driver fault classification; faults never become valid samples.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DriverFault {
    /// Transport bounds, address, or SPI mode are invalid.
    InvalidTransportConfig,
    /// The observed silicon ID is not a BME280.
    WrongDevice(u8),
    /// A bounded register transport timed out.
    TransportTimeout,
    /// A bounded register transport was cancelled.
    TransportCancelled,
    /// The selected BSP does not implement the requested operation.
    TransportUnsupported,
    /// The bus adapter rejected an argument.
    TransportInvalidArgument,
    /// The bus resource was busy.
    TransportBusy,
    /// The register transfer exceeded the declared bound.
    TransferTooLarge,
    /// The platform adapter returned an implementation-specific failure.
    TransportFailure,
    /// Reset did not finish within the bounded poll count.
    ResetTimeout,
    /// Factory calibration registers were malformed or invalid.
    CalibrationInvalid,
    /// A method requiring a successful identity probe was called too early.
    NotProbed,
    /// Calibration has not been loaded.
    NotCalibrated,
    /// The measurement configuration is invalid.
    InvalidConfiguration,
    /// The forced conversion did not finish within the bounded poll count.
    ConversionTimeout,
    /// The platform monotonic clock is unavailable.
    ClockUnavailable,
    /// Timestamp conversion overflowed.
    TimestampOverflow,
    /// The monotonic timestamp did not strictly advance.
    NonMonotonicClock,
    /// The per-device sample sequence overflowed.
    SequenceOverflow,
}

impl DriverFault {
    const fn input_status(self) -> InputStatus {
        match self {
            Self::TransportTimeout
            | Self::TransportCancelled
            | Self::TransportUnsupported
            | Self::TransportInvalidArgument
            | Self::TransportBusy
            | Self::TransferTooLarge
            | Self::TransportFailure => InputStatus::TransportFault,
            Self::InvalidConfiguration => InputStatus::Invalid,
            Self::WrongDevice(_)
            | Self::ResetTimeout
            | Self::CalibrationInvalid
            | Self::NotProbed
            | Self::NotCalibrated
            | Self::ConversionTimeout
            | Self::ClockUnavailable
            | Self::TimestampOverflow
            | Self::NonMonotonicClock
            | Self::SequenceOverflow
            | Self::InvalidTransportConfig => InputStatus::DeviceFault,
        }
    }
}

fn map_bus_error<E>(error: BusError<E>) -> DriverFault {
    match error {
        BusError::Timeout => DriverFault::TransportTimeout,
        BusError::Cancelled => DriverFault::TransportCancelled,
        BusError::Unsupported => DriverFault::TransportUnsupported,
        BusError::InvalidArgument => DriverFault::TransportInvalidArgument,
        BusError::Busy => DriverFault::TransportBusy,
        BusError::TransferTooLarge => DriverFault::TransferTooLarge,
        BusError::Transport(_) => DriverFault::TransportFailure,
    }
}

/// BME280 driver over either bounded I2C or four-wire SPI register adapters.
pub struct Bme280Driver<IO, C> {
    io: IO,
    clock: C,
    config: Bme280Config,
    calibration: Option<Bme280Calibration>,
    status: InputStatus,
    last_fault: Option<DriverFault>,
    next_sequence: u64,
    last_timestamp_us: Option<u64>,
    probed: bool,
    configured: bool,
}

impl<IO, C> Bme280Driver<IO, C>
where
    IO: RegisterIo,
    C: MonotonicClock,
{
    /// Construct a driver with an explicit acquisition configuration.
    pub fn new(io: IO, clock: C, config: Bme280Config) -> Result<Self, DriverFault> {
        if !config.is_valid() || clock.frequency_hz() == 0 {
            return Err(if config.is_valid() {
                DriverFault::ClockUnavailable
            } else {
                DriverFault::InvalidConfiguration
            });
        }
        Ok(Self {
            io,
            clock,
            config,
            calibration: None,
            status: InputStatus::Missing,
            last_fault: None,
            next_sequence: 0,
            last_timestamp_us: None,
            probed: false,
            configured: false,
        })
    }

    /// Probe the exact silicon identifier without changing configuration.
    pub fn probe(&mut self) -> Result<u8, DriverFault> {
        let mut id = [0u8; 1];
        if let Err(error) = self.io.read_registers(REG_ID, &mut id) {
            return self.fail(map_bus_error(error));
        }
        if id[0] != CHIP_ID {
            return self.fail(DriverFault::WrongDevice(id[0]));
        }
        self.probed = true;
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(id[0])
    }

    /// Issue a bounded soft reset and wait for the image-update flag to clear.
    pub fn reset(&mut self) -> Result<(), DriverFault> {
        if !self.probed {
            return self.fail(DriverFault::NotProbed);
        }
        if let Err(error) = self.io.write_registers(
            REG_RESET,
            &[RESET_COMMAND],
        ) {
            return self.fail(map_bus_error(error));
        }
        for _ in 0..20 {
            let mut status = [0u8; 1];
            if let Err(error) =
                self.io
                    .read_registers(REG_STATUS, &mut status)
            {
                return self.fail(map_bus_error(error));
            }
            if status[0] & 0x01 == 0 {
                self.calibration = None;
                self.configured = false;
                self.status = InputStatus::Missing;
                self.last_fault = None;
                return Ok(());
            }
            self.io.delay_us(1_000);
        }
        self.fail(DriverFault::ResetTimeout)
    }

    /// Read and validate all factory temperature, pressure, and humidity coefficients.
    pub fn load_calibration(&mut self) -> Result<Bme280Calibration, DriverFault> {
        if !self.probed {
            return self.fail(DriverFault::NotProbed);
        }
        let mut first = [0u8; 26];
        let mut humidity = [0u8; 7];
        if let Err(error) = self.io.read_registers(
            REG_CALIB_T1,
            &mut first,
        ) {
            return self.fail(map_bus_error(error));
        }
        if let Err(error) = self.io.read_registers(
            REG_CALIB_H2,
            &mut humidity,
        ) {
            return self.fail(map_bus_error(error));
        }
        let calibration = match Bme280Calibration::decode(&first, &humidity) {
            Ok(calibration) => calibration,
            Err(fault) => return self.fail(fault),
        };
        self.calibration = Some(calibration);
        self.last_fault = None;
        Ok(calibration)
    }

    /// Apply caller-supplied oversampling and filter settings while in sleep mode.
    pub fn configure(&mut self) -> Result<(), DriverFault> {
        if !self.probed {
            return self.fail(DriverFault::NotProbed);
        }
        if self.calibration.is_none() {
            return self.fail(DriverFault::NotCalibrated);
        }
        if !self.config.is_valid() {
            return self.fail(DriverFault::InvalidConfiguration);
        }
        self.write_byte(REG_CTRL_HUM, self.config.ctrl_hum())?;
        self.write_byte(REG_CONFIG, self.config.config())?;
        self.write_byte(REG_CTRL_MEAS, self.config.ctrl_meas_sleep())?;
        self.configured = true;
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(())
    }

    /// Probe, reset, load factory calibration, and apply the explicit configuration.
    pub fn initialize(&mut self) -> Result<(), DriverFault> {
        self.probe()?;
        self.reset()?;
        self.load_calibration()?;
        self.configure()
    }

    /// Re-probe, reset, reload factory calibration, and reapply the explicit configuration.
    ///
    /// The sample sequence and last monotonic timestamp are retained across recovery.
    pub fn recover(&mut self) -> Result<(), DriverFault> {
        self.probed = false;
        self.calibration = None;
        self.configured = false;
        self.status = InputStatus::Missing;
        self.last_fault = None;
        self.initialize()
    }

    /// Trigger one forced conversion and return raw ADC counts with provenance.
    pub fn read_sample(&mut self) -> Result<EnvironmentalSample, DriverFault> {
        let result = self.read_sample_inner();
        match result {
            Ok(sample) => {
                self.status = InputStatus::Valid;
                self.last_fault = None;
                Ok(sample)
            }
            Err(fault) => self.fail(fault),
        }
    }

    /// Return the decoded factory calibration coefficients, if loaded.
    pub const fn calibration(&self) -> Option<Bme280Calibration> {
        self.calibration
    }

    /// Return the most recently retained driver fault, if any.
    pub const fn last_fault(&self) -> Option<DriverFault> {
        self.last_fault
    }

    /// Consume the driver and return its register adapter and monotonic clock.
    pub fn into_parts(self) -> (IO, C) {
        (self.io, self.clock)
    }

    fn read_sample_inner(&mut self) -> Result<EnvironmentalSample, DriverFault> {
        if !self.probed {
            return Err(DriverFault::NotProbed);
        }
        let calibration = self.calibration.ok_or(DriverFault::NotCalibrated)?;
        if !self.configured {
            return Err(DriverFault::InvalidConfiguration);
        }
        self.write_byte(REG_CTRL_HUM, self.config.ctrl_hum())?;
        self.write_byte(REG_CTRL_MEAS, self.config.ctrl_meas_forced())?;

        let mut complete = false;
        self.io.delay_us(self.config.poll_interval_us);
        for _ in 0..self.config.max_poll_attempts {
            let mut status = [0u8; 1];
            self.io
                .read_registers(REG_STATUS, &mut status)
                .map_err(map_bus_error)?;
            if status[0] & 0x08 == 0 {
                complete = true;
                break;
            }
            self.io.delay_us(self.config.poll_interval_us);
        }
        if !complete {
            return Err(DriverFault::ConversionTimeout);
        }

        let mut data = [0u8; 8];
        self.io
            .read_registers(REG_PRESS_MSB, &mut data)
            .map_err(map_bus_error)?;
        let raw_pressure =
            (((data[0] as u32) << 12) | ((data[1] as u32) << 4) | ((data[2] as u32) >> 4))
                & 0x000f_ffff;
        let raw_temperature =
            (((data[3] as u32) << 12) | ((data[4] as u32) << 4) | ((data[5] as u32) >> 4))
                & 0x000f_ffff;
        let raw_humidity = u16::from_be_bytes([data[6], data[7]]);

        let now = self.timestamp_micros()?;
        if self.last_timestamp_us.is_some_and(|last| now <= last) {
            return Err(DriverFault::NonMonotonicClock);
        }
        let sequence = self.next_sequence;
        self.next_sequence = self
            .next_sequence
            .checked_add(1)
            .ok_or(DriverFault::SequenceOverflow)?;
        self.last_timestamp_us = Some(now);

        Ok(EnvironmentalSample {
            metadata: SampleMetadata {
                timestamp: TimestampMicros(now),
                sequence: SequenceNumber(sequence),
                status: InputStatus::Valid,
            },
            raw_temperature: if matches!(self.config.temperature, Oversampling::Skipped)
                || raw_temperature == 0x0008_0000
            {
                None
            } else {
                Some(raw_temperature)
            },
            raw_pressure: if matches!(self.config.pressure, Oversampling::Skipped)
                || raw_pressure == 0x0008_0000
            {
                None
            } else {
                Some(raw_pressure)
            },
            raw_humidity: if matches!(self.config.humidity, Oversampling::Skipped)
                || raw_humidity == 0x8000
            {
                None
            } else {
                Some(raw_humidity)
            },
            calibration_id: calibration.calibration_id,
            configuration_id: self.config.configuration_id,
        })
    }

    fn timestamp_micros(&self) -> Result<u64, DriverFault> {
        let frequency = self.clock.frequency_hz();
        if frequency == 0 {
            return Err(DriverFault::ClockUnavailable);
        }
        let micros = (self.clock.now_ticks() as u128)
            .checked_mul(1_000_000)
            .ok_or(DriverFault::TimestampOverflow)?
            / frequency as u128;
        u64::try_from(micros).map_err(|_| DriverFault::TimestampOverflow)
    }

    fn write_byte(&mut self, register: u8, value: u8) -> Result<(), DriverFault> {
        match self.io.write_registers(register, &[value]) {
            Ok(()) => Ok(()),
            Err(error) => self.fail(map_bus_error(error)),
        }
    }

    fn fail<T>(&mut self, fault: DriverFault) -> Result<T, DriverFault> {
        self.status = fault.input_status();
        self.last_fault = Some(fault);
        Err(fault)
    }
}

impl<IO, C> EnvironmentalPort for Bme280Driver<IO, C>
where
    IO: RegisterIo,
    C: MonotonicClock,
{
    fn status(&self) -> InputStatus {
        self.status
    }

    fn read(&mut self) -> SampleRead<EnvironmentalSample> {
        match self.read_sample() {
            Ok(sample) => SampleRead::Sample(sample),
            Err(fault) => SampleRead::Unavailable(fault.input_status()),
        }
    }
}

#[cfg(test)]
mod tests;
