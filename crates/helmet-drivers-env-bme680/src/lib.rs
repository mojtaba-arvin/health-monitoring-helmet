#![no_std]
//! Project-owned, raw-register BME680 environmental driver.
//!
//! The driver supports only the BME680 low-gas variant (variant ID 0x00).
//! It preserves raw temperature, pressure, humidity, and gas ADC counts plus
//! the gas-valid/heater-stable flags. It does not calculate compensated values,
//! gas resistance in ohms, IAQ, VOC, or any health interpretation.

use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
use helmet_hal::bus::{
    BusError, I2cAddress, I2cBus, OperationBounds, SpiBus, SpiConfig, SpiMode,
};
use helmet_hal::peripherals::MonotonicClock;
use helmet_hal::{
    EnvironmentalPort, EnvironmentalSample, RawGasResistance, SampleMetadata, SampleRead,
};

const REG_CHIP_ID: u8 = 0xD0;
const REG_VARIANT_ID: u8 = 0xF0;
const REG_SOFT_RESET: u8 = 0xE0;
const REG_COEFF1: u8 = 0x8A;
const REG_COEFF2: u8 = 0xE1;
const REG_COEFF3: u8 = 0x00;
const REG_FIELD0: u8 = 0x1D;
const REG_RES_HEAT0: u8 = 0x5A;
const REG_GAS_WAIT0: u8 = 0x64;
const REG_CTRL_GAS_1: u8 = 0x71;
const REG_CTRL_HUM: u8 = 0x72;
const REG_CTRL_MEAS: u8 = 0x74;
const REG_CONFIG: u8 = 0x75;
const SPI_MEM_PAGE_ADDRESS: u8 = 0x73;

const EXPECTED_CHIP_ID: u8 = 0x61;
const EXPECTED_VARIANT_ID: u8 = 0x00;
const RESET_COMMAND: u8 = 0xB6;
const FIELD_LENGTH: usize = 17;
const CALIBRATION_LENGTH: usize = 42;
const COEFF1_LENGTH: usize = 23;
const COEFF2_LENGTH: usize = 14;
const COEFF3_LENGTH: usize = 5;
const MAX_REGISTER_READ_BYTES: usize = COEFF1_LENGTH;
const MAX_CONVERSION_TIMEOUT_US: u64 = 5_000_000;
const MAX_POLL_ATTEMPTS: u16 = 5_000;
const MAX_POLL_INTERVAL_US: u32 = 100_000;
const MAX_BUS_TIMEOUT_US: u32 = 100_000;
const MAX_I2C_FREQUENCY_HZ: u32 = 3_400_000;
const MAX_SPI_FREQUENCY_HZ: u32 = 10_000_000;
const MAX_HEATER_DURATION_MS: u16 = 4_032;
const MIN_HEATER_TEMPERATURE_C: u16 = 200;
const MAX_HEATER_TEMPERATURE_C: u16 = 400;
const MIN_AMBIENT_TEMPERATURE_C: i16 = -40;
const MAX_AMBIENT_TEMPERATURE_C: i16 = 85;
const NEW_DATA_MASK: u8 = 0x80;
const GAS_MEASURING_MASK: u8 = 0x40;
const MEASURING_MASK: u8 = 0x20;
const GAS_VALID_MASK: u8 = 0x20;
const HEATER_STABLE_MASK: u8 = 0x10;

/// BME680 register-access interface used by the driver and its bus adapters.
pub trait RegisterIo {
    /// Adapter-specific transport error.
    type Error;

    /// Read a contiguous register block using a bounded transaction.
    fn read_registers(
        &mut self,
        register: u8,
        output: &mut [u8],
    ) -> Result<(), BusError<Self::Error>>;

    /// Write one register byte using a bounded transaction.
    fn write_registers(
        &mut self,
        register: u8,
        bytes: &[u8],
    ) -> Result<(), BusError<Self::Error>>;

    /// Wait for a bounded number of microseconds.
    fn delay_us(&mut self, delay_us: u32);
}

/// Delay provider used by the I2C and SPI adapters.
pub trait DelayUs {
    /// Wait for the requested number of microseconds.
    fn delay_us(&mut self, delay_us: u32);
}

/// Supported BME680 oversampling ratios.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Oversampling {
    /// Channel disabled; not accepted by this all-channel raw driver.
    Skipped,
    /// One sample per conversion.
    X1,
    /// Two samples per conversion.
    X2,
    /// Four samples per conversion.
    X4,
    /// Eight samples per conversion.
    X8,
    /// Sixteen samples per conversion.
    X16,
}

impl Oversampling {
    const fn register_bits(self) -> u8 {
        match self {
            Self::Skipped => 0,
            Self::X1 => 1,
            Self::X2 => 2,
            Self::X4 => 3,
            Self::X8 => 4,
            Self::X16 => 5,
        }
    }

    const fn measurement_cycles(self) -> u64 {
        match self {
            Self::Skipped => 0,
            Self::X1 => 1,
            Self::X2 => 2,
            Self::X4 => 4,
            Self::X8 => 8,
            Self::X16 => 16,
        }
    }
}

/// Caller-selected heater settings for one forced-mode gas conversion.
///
/// No heater target or duration is selected by the driver. The caller must
/// provide an ambient-temperature estimate for the Bosch heater-resistance
/// calculation; the driver rejects values outside the documented bounds.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct HeaterConfig {
    /// Requested heater target temperature in degrees Celsius.
    pub target_temperature_c: u16,
    /// Requested heater duration in milliseconds.
    pub duration_ms: u16,
    /// Caller-provided ambient temperature in degrees Celsius.
    pub ambient_temperature_c: i16,
}

impl HeaterConfig {
    const fn is_valid(self) -> bool {
        self.target_temperature_c >= MIN_HEATER_TEMPERATURE_C
            && self.target_temperature_c <= MAX_HEATER_TEMPERATURE_C
            && self.duration_ms > 0
            && self.duration_ms <= MAX_HEATER_DURATION_MS
            && self.ambient_temperature_c >= MIN_AMBIENT_TEMPERATURE_C
            && self.ambient_temperature_c <= MAX_AMBIENT_TEMPERATURE_C
    }
}

/// BME680 acquisition configuration; all channels and conversion bounds are explicit.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Bme680Config {
    /// Temperature-channel oversampling.
    pub temperature: Oversampling,
    /// Pressure-channel oversampling.
    pub pressure: Oversampling,
    /// Humidity-channel oversampling.
    pub humidity: Oversampling,
    /// Caller-supplied heater configuration; there is no implicit default.
    pub heater: HeaterConfig,
    /// Delay between bounded forced-mode status polls, in microseconds.
    pub poll_interval_us: u32,
    /// Maximum number of status polls for one conversion.
    pub max_poll_attempts: u16,
    /// Stable identifier for this acquisition configuration.
    pub configuration_id: u32,
}

impl Bme680Config {
    fn minimum_conversion_us(self) -> u64 {
        let cycles = self.temperature.measurement_cycles()
            + self.pressure.measurement_cycles()
            + self.humidity.measurement_cycles();
        let tph_and_gas_overhead = cycles * 1_963 + (477 * 4) + (477 * 5) + 1_000;
        tph_and_gas_overhead + u64::from(self.heater.duration_ms) * 1_000
    }

    fn is_valid(self) -> bool {
        if matches!(self.temperature, Oversampling::Skipped)
            || matches!(self.pressure, Oversampling::Skipped)
            || matches!(self.humidity, Oversampling::Skipped)
            || !self.heater.is_valid()
            || self.poll_interval_us == 0
            || self.poll_interval_us > MAX_POLL_INTERVAL_US
            || self.max_poll_attempts == 0
            || self.max_poll_attempts > MAX_POLL_ATTEMPTS
        {
            return false;
        }
        let maximum_wait = u64::from(self.poll_interval_us) * u64::from(self.max_poll_attempts);
        maximum_wait >= self.minimum_conversion_us()
            && maximum_wait <= MAX_CONVERSION_TIMEOUT_US
    }

    const fn ctrl_meas_sleep(self) -> u8 {
        (self.temperature.register_bits() << 5) | (self.pressure.register_bits() << 2)
    }

    const fn ctrl_meas_forced(self) -> u8 {
        self.ctrl_meas_sleep() | 0x01
    }
}

/// Complete BME680 factory calibration set and its stable raw-byte identity.
///
/// The calibration_id is a non-cryptographic FNV-1a identity over all 42 bytes.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Bme680Calibration {
    /// Complete factory calibration bytes in the 23 + 14 + 5 register-block order.
    pub raw_bytes: [u8; CALIBRATION_LENGTH],
    /// Temperature calibration coefficient T1.
    pub par_t1: u16,
    /// Temperature calibration coefficient T2.
    pub par_t2: i16,
    /// Temperature calibration coefficient T3.
    pub par_t3: i8,
    /// Pressure calibration coefficient P1.
    pub par_p1: u16,
    /// Pressure calibration coefficient P2.
    pub par_p2: i16,
    /// Pressure calibration coefficient P3.
    pub par_p3: i8,
    /// Pressure calibration coefficient P4.
    pub par_p4: i16,
    /// Pressure calibration coefficient P5.
    pub par_p5: i16,
    /// Pressure calibration coefficient P6.
    pub par_p6: i8,
    /// Pressure calibration coefficient P7.
    pub par_p7: i8,
    /// Pressure calibration coefficient P8.
    pub par_p8: i16,
    /// Pressure calibration coefficient P9.
    pub par_p9: i16,
    /// Pressure calibration coefficient P10.
    pub par_p10: u8,
    /// Humidity calibration coefficient H1.
    pub par_h1: u16,
    /// Humidity calibration coefficient H2.
    pub par_h2: u16,
    /// Humidity calibration coefficient H3.
    pub par_h3: i8,
    /// Humidity calibration coefficient H4.
    pub par_h4: i8,
    /// Humidity calibration coefficient H5.
    pub par_h5: i8,
    /// Humidity calibration coefficient H6.
    pub par_h6: u8,
    /// Humidity calibration coefficient H7.
    pub par_h7: i8,
    /// Gas-heater calibration coefficient GH1.
    pub par_gh1: i8,
    /// Gas-heater calibration coefficient GH2.
    pub par_gh2: i16,
    /// Gas-heater calibration coefficient GH3.
    pub par_gh3: i8,
    /// Factory heater resistance value.
    pub res_heat_val: i8,
    /// Factory heater resistance range.
    pub res_heat_range: u8,
    /// Factory range-switch error coefficient.
    pub range_sw_err: i8,
    /// Stable non-cryptographic identity of all 42 raw calibration bytes.
    pub calibration_id: u32,
}

impl Bme680Calibration {
    /// Decode and validate the complete 42-byte factory calibration image.
    pub fn decode(raw_bytes: [u8; CALIBRATION_LENGTH]) -> Result<Self, DriverFault> {
        if raw_bytes.iter().all(|byte| *byte == 0)
            || raw_bytes.iter().all(|byte| *byte == 0xFF)
        {
            return Err(DriverFault::InvalidCalibration);
        }

        let par_t1 = u16::from_le_bytes([raw_bytes[31], raw_bytes[32]]);
        let par_p1 = u16::from_le_bytes([raw_bytes[4], raw_bytes[5]]);
        let par_gh1 = raw_bytes[35] as i8;
        let par_gh2 = i16::from_le_bytes([raw_bytes[33], raw_bytes[34]]);
        let par_gh3 = raw_bytes[36] as i8;
        if par_t1 == 0 || par_p1 == 0 || (par_gh1 == 0 && par_gh2 == 0 && par_gh3 == 0) {
            return Err(DriverFault::InvalidCalibration);
        }

        let range_sw_err = ((raw_bytes[41] & 0xF0) as i8) >> 4;
        Ok(Self {
            raw_bytes,
            par_t1,
            par_t2: i16::from_le_bytes([raw_bytes[0], raw_bytes[1]]),
            par_t3: raw_bytes[2] as i8,
            par_p1,
            par_p2: i16::from_le_bytes([raw_bytes[6], raw_bytes[7]]),
            par_p3: raw_bytes[8] as i8,
            par_p4: i16::from_le_bytes([raw_bytes[10], raw_bytes[11]]),
            par_p5: i16::from_le_bytes([raw_bytes[12], raw_bytes[13]]),
            par_p6: raw_bytes[15] as i8,
            par_p7: raw_bytes[14] as i8,
            par_p8: i16::from_le_bytes([raw_bytes[18], raw_bytes[19]]),
            par_p9: i16::from_le_bytes([raw_bytes[20], raw_bytes[21]]),
            par_p10: raw_bytes[22],
            par_h1: (u16::from(raw_bytes[25]) << 4) | u16::from(raw_bytes[24] & 0x0F),
            par_h2: (u16::from(raw_bytes[23]) << 4) | u16::from(raw_bytes[24] >> 4),
            par_h3: raw_bytes[26] as i8,
            par_h4: raw_bytes[27] as i8,
            par_h5: raw_bytes[28] as i8,
            par_h6: raw_bytes[29],
            par_h7: raw_bytes[30] as i8,
            par_gh1,
            par_gh2,
            par_gh3,
            res_heat_val: raw_bytes[37] as i8,
            res_heat_range: (raw_bytes[39] & 0x30) >> 4,
            range_sw_err,
            calibration_id: fnv1a_32(&raw_bytes),
        })
    }
}

/// Driver faults are explicit and fail closed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DriverFault {
    /// Caller supplied an unsupported address, clock, heater, or timeout configuration.
    InvalidConfiguration,
    /// The bus transaction exceeded its deadline.
    TransportTimeout,
    /// The bus transaction was cancelled.
    TransportCancelled,
    /// The bus target does not implement the requested operation.
    TransportUnsupported,
    /// The bus rejected an invalid address or transaction shape.
    TransportInvalidArgument,
    /// The bus could not be acquired.
    TransportBusy,
    /// The requested transfer exceeded its declared bound.
    TransferTooLarge,
    /// The bus reported an implementation-specific transport failure.
    TransportFailure,
    /// The responding device did not identify as BME680.
    WrongDevice(u8),
    /// The device variant is not the supported BME680 low-gas variant.
    UnsupportedVariant(u8),
    /// Factory calibration data was incomplete or invalid.
    InvalidCalibration,
    /// Forced-mode conversion did not complete within the configured bound.
    ConversionTimeout,
    /// A completed conversion did not provide a new data field.
    NoNewData,
    /// A raw channel contained a sensor-defined invalid sentinel.
    InvalidSample,
    /// Forced-mode data reported an unexpected heater profile index.
    UnexpectedGasProfile(u8),
    /// The monotonic clock has no usable frequency.
    ClockUnavailable,
    /// Timestamp conversion exceeded the supported integer range.
    TimestampOverflow,
    /// The monotonic timestamp did not advance.
    NonMonotonicClock,
    /// The per-device sample sequence overflowed.
    SequenceOverflow,
    /// Reset command, delay, or post-reset probe failed.
    ResetFailed,
    /// Recovery could not restore a probed, calibrated, configured device.
    RecoveryFailed,
    /// A required probe has not completed.
    NotProbed,
    /// Factory calibration has not been loaded.
    NotCalibrated,
    /// The sensor has not been configured.
    NotConfigured,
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
            _ => InputStatus::DeviceFault,
        }
    }
}

/// Bounded I2C register adapter for BME680 addresses 0x76 and 0x77.
pub struct I2cAdapter<B, D> {
    bus: B,
    delay: D,
    address: I2cAddress,
    bounds: OperationBounds,
}

impl<B: I2cBus, D: DelayUs> I2cAdapter<B, D> {
    /// Create an I2C adapter with an explicit address, bus rate, and operation bound.
    pub fn new(
        bus: B,
        delay: D,
        address: u8,
        bus_frequency_hz: u32,
        bounds: OperationBounds,
    ) -> Result<Self, DriverFault> {
        if (address != 0x76 && address != 0x77)
            || bus_frequency_hz == 0
            || bus_frequency_hz > MAX_I2C_FREQUENCY_HZ
            || bounds.max_bytes < MAX_REGISTER_READ_BYTES
            || bounds.timeout_us == 0
            || bounds.timeout_us > MAX_BUS_TIMEOUT_US
        {
            return Err(DriverFault::InvalidConfiguration);
        }
        Ok(Self {
            bus,
            delay,
            address: I2cAddress::SevenBit(address),
            bounds,
        })
    }

    /// Recover the owned bus and delay provider.
    pub fn into_parts(self) -> (B, D) {
        (self.bus, self.delay)
    }
}

impl<B: I2cBus, D: DelayUs> RegisterIo for I2cAdapter<B, D> {
    type Error = B::Error;

    fn read_registers(
        &mut self,
        register: u8,
        output: &mut [u8],
    ) -> Result<(), BusError<Self::Error>> {
        if output.is_empty() {
            return Err(BusError::InvalidArgument);
        }
        if output.len() > MAX_REGISTER_READ_BYTES {
            return Err(BusError::TransferTooLarge);
        }
        self.bus.write_read(self.address, &[register], output, self.bounds)
    }

    fn write_registers(
        &mut self,
        register: u8,
        bytes: &[u8],
    ) -> Result<(), BusError<Self::Error>> {
        if bytes.len() != 1 {
            return Err(BusError::InvalidArgument);
        }
        let message = [register, bytes[0]];
        self.bus.write(self.address, &message, self.bounds)
    }

    fn delay_us(&mut self, delay_us: u32) {
        self.delay.delay_us(delay_us);
    }
}

/// Bounded four-wire SPI register adapter with BME680 memory-page selection.
///
/// Three-wire SPI is deliberately unsupported. The adapter uses mode 0 or 3,
/// an active-low chip select, and the device's SPI memory-page register.
pub struct SpiAdapter<B, D> {
    bus: B,
    delay: D,
    chip_select: u16,
    bounds: OperationBounds,
}

impl<B: SpiBus, D: DelayUs> SpiAdapter<B, D> {
    /// Configure a four-wire SPI adapter with explicit mode, clock, and bounds.
    pub fn new(
        mut bus: B,
        delay: D,
        chip_select: u16,
        config: SpiConfig,
        bounds: OperationBounds,
    ) -> Result<Self, DriverFault> {
        if config.frequency_hz == 0
            || config.frequency_hz > MAX_SPI_FREQUENCY_HZ
            || (config.mode != SpiMode::Mode0 && config.mode != SpiMode::Mode3)
            || !config.chip_select_active_low
            || config.chip_select_setup_us == 0
            || config.chip_select_hold_us == 0
            || bounds.max_bytes < MAX_REGISTER_READ_BYTES + 1
            || bounds.timeout_us == 0
            || bounds.timeout_us > MAX_BUS_TIMEOUT_US
        {
            return Err(DriverFault::InvalidConfiguration);
        }
        bus.configure(config, bounds).map_err(map_bus_error)?;
        Ok(Self {
            bus,
            delay,
            chip_select,
            bounds,
        })
    }

    /// Recover the owned bus and delay provider.
    pub fn into_parts(self) -> (B, D) {
        (self.bus, self.delay)
    }

    fn read_physical(
        &mut self,
        address: u8,
        output: &mut [u8],
    ) -> Result<(), BusError<B::Error>> {
        if output.is_empty() {
            return Err(BusError::InvalidArgument);
        }
        if output.len() > MAX_REGISTER_READ_BYTES {
            return Err(BusError::TransferTooLarge);
        }
        let transfer_len = output.len() + 1;
        let mut tx = [0u8; MAX_REGISTER_READ_BYTES + 1];
        let mut rx = [0u8; MAX_REGISTER_READ_BYTES + 1];
        tx[0] = (address & 0x7F) | 0x80;
        self.bus.transfer(
            self.chip_select,
            &tx[..transfer_len],
            &mut rx[..transfer_len],
            self.bounds,
        )?;
        output.copy_from_slice(&rx[1..transfer_len]);
        Ok(())
    }

    fn write_physical(
        &mut self,
        address: u8,
        value: u8,
    ) -> Result<(), BusError<B::Error>> {
        let tx = [address & 0x7F, value];
        let mut rx = [0u8; 2];
        self.bus.transfer(self.chip_select, &tx, &mut rx, self.bounds)
    }

    fn select_page(&mut self, register: u8) -> Result<(), BusError<B::Error>> {
        let target_page = u8::from(register < 0x80);
        let mut current = [0u8; 1];
        self.read_physical(SPI_MEM_PAGE_ADDRESS, &mut current)?;
        if current[0] & 0x01 != target_page {
            self.write_physical(
                SPI_MEM_PAGE_ADDRESS,
                (current[0] & !0x01) | target_page,
            )?;
        }
        Ok(())
    }
}

impl<B: SpiBus, D: DelayUs> RegisterIo for SpiAdapter<B, D> {
    type Error = B::Error;

    fn read_registers(
        &mut self,
        register: u8,
        output: &mut [u8],
    ) -> Result<(), BusError<Self::Error>> {
        self.select_page(register)?;
        self.read_physical(register & 0x7F, output)
    }

    fn write_registers(
        &mut self,
        register: u8,
        bytes: &[u8],
    ) -> Result<(), BusError<Self::Error>> {
        if bytes.len() != 1 {
            return Err(BusError::InvalidArgument);
        }
        self.select_page(register)?;
        self.write_physical(register & 0x7F, bytes[0])
    }

    fn delay_us(&mut self, delay_us: u32) {
        self.delay.delay_us(delay_us);
    }
}

/// Project-owned BME680 low-gas environmental driver.
pub struct Bme680Driver<IO, C> {
    io: IO,
    clock: C,
    config: Bme680Config,
    probed: bool,
    configured: bool,
    calibration: Option<Bme680Calibration>,
    status: InputStatus,
    last_fault: Option<DriverFault>,
    last_recovery_cause: Option<DriverFault>,
    next_sequence: u64,
    last_timestamp_us: Option<u64>,
}

impl<IO: RegisterIo, C: MonotonicClock> Bme680Driver<IO, C> {
    /// Construct a driver with explicit acquisition and timeout configuration.
    pub fn new(io: IO, clock: C, config: Bme680Config) -> Result<Self, DriverFault> {
        if !config.is_valid() || clock.frequency_hz() == 0 {
            return Err(if clock.frequency_hz() == 0 {
                DriverFault::ClockUnavailable
            } else {
                DriverFault::InvalidConfiguration
            });
        }
        Ok(Self {
            io,
            clock,
            config,
            probed: false,
            configured: false,
            calibration: None,
            status: InputStatus::Missing,
            last_fault: None,
            last_recovery_cause: None,
            next_sequence: 0,
            last_timestamp_us: None,
        })
    }

    /// Reset the sensor and verify its chip and supported variant identifiers.
    pub fn reset(&mut self) -> Result<(), DriverFault> {
        self.probed = false;
        self.configured = false;
        self.calibration = None;
        self.status = InputStatus::Missing;
        self.last_fault = None;
        if let Err(error) = self.io.write_registers(REG_SOFT_RESET, &[RESET_COMMAND]) {
            self.last_recovery_cause = Some(map_bus_error(error));
            return Err(self.fail(DriverFault::ResetFailed));
        }
        self.io.delay_us(2_000);
        if let Err(cause) = self.probe() {
            self.last_recovery_cause = Some(cause);
            return Err(self.fail(DriverFault::ResetFailed));
        }
        self.last_recovery_cause = None;
        Ok(())
    }

    /// Probe, reset, load all factory calibration blocks, and configure raw acquisition.
    pub fn initialize(&mut self) -> Result<(), DriverFault> {
        let result = (|| {
            self.reset()?;
            self.load_calibration()?;
            self.configure()?;
            Ok(())
        })();
        match result {
            Ok(()) => {
                self.status = InputStatus::Missing;
                self.last_fault = None;
                Ok(())
            }
            Err(fault) => Err(self.fail(fault)),
        }
    }

    /// Attempt a full reset and reinitialization after a fault.
    pub fn recover(&mut self) -> Result<(), DriverFault> {
        self.last_recovery_cause = None;
        match self.initialize() {
            Ok(()) => Ok(()),
            Err(cause) => {
                self.last_recovery_cause = Some(cause);
                Err(self.fail(DriverFault::RecoveryFailed))
            }
        }
    }

    /// Current transport/device status.
    pub const fn status(&self) -> InputStatus {
        self.status
    }

    /// Most recent driver fault, if any.
    pub const fn last_fault(&self) -> Option<DriverFault> {
        self.last_fault
    }

    /// Underlying cause captured when reset or recovery failed.
    pub const fn last_recovery_cause(&self) -> Option<DriverFault> {
        self.last_recovery_cause
    }

    /// Complete decoded calibration image, once successfully loaded.
    pub const fn calibration(&self) -> Option<&Bme680Calibration> {
        self.calibration.as_ref()
    }

    /// Acquire one bounded forced-mode raw environmental observation.
    pub fn read_sample(&mut self) -> Result<EnvironmentalSample, DriverFault> {
        match self.read_sample_inner() {
            Ok(sample) => {
                self.status = InputStatus::Valid;
                self.last_fault = None;
                Ok(sample)
            }
            Err(fault) => Err(self.fail(fault)),
        }
    }

    /// Recover the owned register adapter and clock.
    pub fn into_parts(self) -> (IO, C) {
        (self.io, self.clock)
    }

    fn probe(&mut self) -> Result<(), DriverFault> {
        let mut chip_id = [0u8; 1];
        self.io
            .read_registers(REG_CHIP_ID, &mut chip_id)
            .map_err(map_bus_error)?;
        if chip_id[0] != EXPECTED_CHIP_ID {
            return Err(DriverFault::WrongDevice(chip_id[0]));
        }

        let mut variant_id = [0u8; 1];
        self.io
            .read_registers(REG_VARIANT_ID, &mut variant_id)
            .map_err(map_bus_error)?;
        if variant_id[0] != EXPECTED_VARIANT_ID {
            return Err(DriverFault::UnsupportedVariant(variant_id[0]));
        }
        self.probed = true;
        Ok(())
    }

    fn load_calibration(&mut self) -> Result<(), DriverFault> {
        if !self.probed {
            return Err(self.fail(DriverFault::NotProbed));
        }
        let mut raw = [0u8; CALIBRATION_LENGTH];
        self.io
            .read_registers(REG_COEFF1, &mut raw[..COEFF1_LENGTH])
            .map_err(map_bus_error)?;
        self.io
            .read_registers(
                REG_COEFF2,
                &mut raw[COEFF1_LENGTH..COEFF1_LENGTH + COEFF2_LENGTH],
            )
            .map_err(map_bus_error)?;
        self.io
            .read_registers(REG_COEFF3, &mut raw[COEFF1_LENGTH + COEFF2_LENGTH..])
            .map_err(map_bus_error)?;
        let calibration = Bme680Calibration::decode(raw)
            .map_err(|_| DriverFault::InvalidCalibration)?;
        self.calibration = Some(calibration);
        Ok(())
    }

    fn configure(&mut self) -> Result<(), DriverFault> {
        if !self.probed {
            return Err(self.fail(DriverFault::NotProbed));
        }
        if self.calibration.is_none() {
            return Err(self.fail(DriverFault::NotCalibrated));
        }
        // Filter disabled and SPI3W_EN clear: this driver uses raw samples and 4-wire SPI.
        self.write_byte(REG_CONFIG, 0)?;
        self.write_byte(REG_CTRL_HUM, self.config.humidity.register_bits())?;
        self.write_byte(REG_CTRL_MEAS, self.config.ctrl_meas_sleep())?;
        self.configured = true;
        Ok(())
    }

    fn read_sample_inner(&mut self) -> Result<EnvironmentalSample, DriverFault> {
        if !self.probed {
            return Err(DriverFault::NotProbed);
        }
        if !self.configured {
            return Err(DriverFault::NotConfigured);
        }
        let calibration = self.calibration.ok_or(DriverFault::NotCalibrated)?;
        let heater_resistance = calculate_heater_resistance(calibration, self.config.heater)?;
        let gas_wait = encode_gas_wait(self.config.heater.duration_ms);

        // CTRL_HUM must be written before CTRL_MEAS latches the humidity setting.
        self.write_byte(REG_CTRL_HUM, self.config.humidity.register_bits())?;
        self.write_byte(REG_RES_HEAT0, heater_resistance)?;
        self.write_byte(REG_GAS_WAIT0, gas_wait)?;
        self.write_byte(REG_CTRL_GAS_1, 0x10)?;
        self.write_byte(REG_CTRL_MEAS, self.config.ctrl_meas_forced())?;

        // Read the complete field on every poll: reading FIELD0 status separately
        // can consume the new-data indication before the payload is captured.
        let mut field = [0u8; FIELD_LENGTH];
        let mut ready = false;
        for _ in 0..self.config.max_poll_attempts {
            self.io.delay_us(self.config.poll_interval_us);
            self.io
                .read_registers(REG_FIELD0, &mut field)
                .map_err(map_bus_error)?;
            if field[0] & NEW_DATA_MASK != 0
                && field[0] & (MEASURING_MASK | GAS_MEASURING_MASK) == 0
            {
                ready = true;
                break;
            }
        }
        if !ready {
            return Err(DriverFault::ConversionTimeout);
        }
        if field[0] & NEW_DATA_MASK == 0 {
            return Err(DriverFault::NoNewData);
        }
        if field[0] & (MEASURING_MASK | GAS_MEASURING_MASK) != 0 {
            return Err(DriverFault::ConversionTimeout);
        }
        let gas_profile = field[0] & 0x0F;
        if gas_profile != 0 {
            return Err(DriverFault::UnexpectedGasProfile(gas_profile));
        }

        let raw_pressure =
            (u32::from(field[2]) << 12) | (u32::from(field[3]) << 4) | (u32::from(field[4]) >> 4);
        let raw_temperature =
            (u32::from(field[5]) << 12) | (u32::from(field[6]) << 4) | (u32::from(field[7]) >> 4);
        let raw_humidity = (u16::from(field[8]) << 8) | u16::from(field[9]);
        if raw_pressure == 0x8_0000 || raw_temperature == 0x8_0000 || raw_humidity == 0x8000 {
            return Err(DriverFault::InvalidSample);
        }

        let gas_adc = (u16::from(field[13]) << 2) | (u16::from(field[14]) >> 6);
        let gas_range = field[14] & 0x0F;
        let raw_gas_resistance = RawGasResistance {
            adc: gas_adc,
            range: gas_range,
            gas_valid: field[14] & GAS_VALID_MASK != 0,
            heater_stable: field[14] & HEATER_STABLE_MASK != 0,
        };
        if !raw_gas_resistance.is_well_formed() {
            return Err(DriverFault::InvalidSample);
        }

        let timestamp = self.timestamp_micros()?;
        if self.last_timestamp_us.is_some_and(|last| timestamp <= last) {
            return Err(DriverFault::NonMonotonicClock);
        }
        let sequence = self.next_sequence;
        self.next_sequence = self
            .next_sequence
            .checked_add(1)
            .ok_or(DriverFault::SequenceOverflow)?;
        self.last_timestamp_us = Some(timestamp);

        Ok(EnvironmentalSample {
            metadata: SampleMetadata {
                timestamp: TimestampMicros(timestamp),
                sequence: SequenceNumber(sequence),
                // This marks acquisition validity; gas channel usability remains
                // separately represented by gas_valid and heater_stable.
                status: InputStatus::Valid,
            },
            raw_temperature: Some(raw_temperature),
            raw_pressure: Some(raw_pressure),
            raw_humidity: Some(raw_humidity),
            raw_gas_resistance: Some(raw_gas_resistance),
            calibration_id: calibration.calibration_id,
            configuration_id: self.config.configuration_id,
        })
    }

    fn write_byte(&mut self, register: u8, value: u8) -> Result<(), DriverFault> {
        self.io
            .write_registers(register, &[value])
            .map_err(map_bus_error)
    }

    fn timestamp_micros(&self) -> Result<u64, DriverFault> {
        let frequency = self.clock.frequency_hz();
        if frequency == 0 {
            return Err(DriverFault::ClockUnavailable);
        }
        let micros = (u128::from(self.clock.now_ticks()) * 1_000_000u128)
            / u128::from(frequency);
        u64::try_from(micros).map_err(|_| DriverFault::TimestampOverflow)
    }

    fn fail(&mut self, fault: DriverFault) -> DriverFault {
        self.last_fault = Some(fault);
        self.status = fault.input_status();
        fault
    }
}

impl<IO: RegisterIo, C: MonotonicClock> EnvironmentalPort for Bme680Driver<IO, C> {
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

fn calculate_heater_resistance(
    calibration: Bme680Calibration,
    heater: HeaterConfig,
) -> Result<u8, DriverFault> {
    if !heater.is_valid() {
        return Err(DriverFault::InvalidConfiguration);
    }
    let var1 = ((i64::from(heater.ambient_temperature_c) * i64::from(calibration.par_gh3))
        / 1_000)
        * 256;
    let var2 = (i64::from(calibration.par_gh1) + 784)
        * ((((i64::from(calibration.par_gh2) + 154_009)
            * i64::from(heater.target_temperature_c)
            * 5)
            / 100)
            + 3_276_800)
            / 10;
    let var3 = var1 + (var2 / 2);
    let var4 = var3 / (i64::from(calibration.res_heat_range) + 4);
    let var5 = (131 * i64::from(calibration.res_heat_val)) + 65_536;
    let heat_x100 = ((var4 / var5) - 250) * 34;
    let heat = (heat_x100 + 50) / 100;
    if !(0..=255).contains(&heat) {
        return Err(DriverFault::InvalidCalibration);
    }
    Ok(heat as u8)
}

fn encode_gas_wait(duration_ms: u16) -> u8 {
    if duration_ms >= MAX_HEATER_DURATION_MS {
        return 0xFF;
    }
    let mut duration = duration_ms;
    let mut factor = 0u8;
    while duration > 0x3F {
        duration /= 4;
        factor += 1;
    }
    ((u16::from(factor) * 64) + duration) as u8
}

fn fnv1a_32(bytes: &[u8; CALIBRATION_LENGTH]) -> u32 {
    let mut hash = 0x811C_9DC5u32;
    for byte in bytes {
        hash ^= u32::from(*byte);
        hash = hash.wrapping_mul(0x0100_0193);
    }
    hash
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

#[cfg(test)]
mod tests;
