#![no_std]
//! ICM-42686-P six-axis IMU driver.
//!
//! Register behavior and limits are based on TDK InvenSense datasheet
//! DS-000348 Rev 1.4 (2024-11-19). The driver exposes signed raw accelerometer
//! and gyroscope counts only; it does not apply mounting transforms, estimate
//! orientation, classify falls, or derive domain alerts.
//!
//! The HAL `ImuSample` contract carries signed 16-bit axes, so this driver
//! explicitly selects the sensor's 16-bit FIFO packet format. The 20-bit FIFO
//! format is not silently truncated. FIFO timestamps use the sensor's 16-us
//! nominal delta mode with the datasheet's 32/30 clock scaling and are anchored
//! to the host monotonic clock for the first packet of each acquisition epoch.

use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
use helmet_hal::bus::{
    BusError, I2cAddress, I2cBus, OperationBounds, SpiBitOrder, SpiBus, SpiConfig, SpiMode,
};
use helmet_hal::peripherals::MonotonicClock;
use helmet_hal::{ImuPort, ImuSample, SampleMetadata, SampleRead};

/// Datasheet revision implemented by this driver.
pub const ICM42686_DATASHEET_REVISION: &str = "DS-000348 Rev 1.4 (2024-11-19)";
/// Expected WHO_AM_I register value.
pub const ICM42686_WHO_AM_I: u8 = 0x44;
/// AD0-low seven-bit I2C address.
pub const ICM42686_I2C_ADDRESS_AD0_LOW: u8 = 0x68;
/// AD0-high seven-bit I2C address.
pub const ICM42686_I2C_ADDRESS_AD0_HIGH: u8 = 0x69;
/// Maximum supported I2C clock frequency.
pub const ICM42686_MAX_I2C_FREQUENCY_HZ: u32 = 1_000_000;
/// Maximum supported four-wire SPI clock frequency.
pub const ICM42686_MAX_SPI_FREQUENCY_HZ: u32 = 24_000_000;
/// Physical FIFO capacity in bytes.
pub const ICM42686_FIFO_CAPACITY_BYTES: usize = 2_048;
/// Six-axis 16-bit FIFO packet size, including temperature and timestamp.
pub const ICM42686_FIFO_PACKET_BYTES: usize = 16;
/// Maximum complete 16-bit FIFO packets.
pub const ICM42686_FIFO_PACKET_CAPACITY: usize =
    ICM42686_FIFO_CAPACITY_BYTES / ICM42686_FIFO_PACKET_BYTES;
/// Nominal sensor timestamp resolution selected by this driver.
pub const ICM42686_TIMESTAMP_RESOLUTION_US: u32 = 16;
/// Timestamp scaling numerator for 16-us FIFO ticks in internal-clock mode.
pub const ICM42686_TIMESTAMP_SCALE_NUMERATOR: u32 = 16 * 32;
/// Timestamp scaling denominator for 16-us FIFO ticks in internal-clock mode.
pub const ICM42686_TIMESTAMP_SCALE_DENOMINATOR: u32 = 30;
/// Minimum accelerometer start-up interval.
pub const ICM42686_ACCEL_STARTUP_US: u64 = 10_000;
/// Minimum gyro start-up interval before FIFO acquisition is enabled.
pub const ICM42686_GYRO_STARTUP_US: u64 = 45_000;
/// Minimum register-write guard after powering the sensors on.
pub const ICM42686_REGISTER_WRITE_GUARD_US: u64 = 200;
/// Required wait after a soft reset before the next register access.
pub const ICM42686_SOFT_RESET_GUARD_US: u64 = 1_000;

/// Device configuration register.
pub const REG_DEVICE_CONFIG: u8 = 0x11;
/// Drive configuration register.
pub const REG_DRIVE_CONFIG: u8 = 0x13;
/// Interrupt pin configuration register.
pub const REG_INT_CONFIG: u8 = 0x14;
/// FIFO mode register.
pub const REG_FIFO_CONFIG: u8 = 0x16;
/// Interrupt status register; reading clears latched status bits.
pub const REG_INT_STATUS: u8 = 0x2D;
/// FIFO count high byte.
pub const REG_FIFO_COUNTH: u8 = 0x2E;
/// FIFO count low byte; reading latches the high and low count bytes.
pub const REG_FIFO_COUNTL: u8 = 0x2F;
/// FIFO data port.
pub const REG_FIFO_DATA: u8 = 0x30;
/// Signal path reset and FIFO flush register.
pub const REG_SIGNAL_PATH_RESET: u8 = 0x4B;
/// Interface configuration 0 register.
pub const REG_INTF_CONFIG0: u8 = 0x4C;
/// RTC configuration register; bit 2 selects the external RTC mode.
pub const REG_RTC_CONFIG: u8 = 0x4D;
/// Power management register.
pub const REG_PWR_MGMT0: u8 = 0x4E;
/// Gyroscope full-scale and ODR register.
pub const REG_GYRO_CONFIG0: u8 = 0x4F;
/// Accelerometer full-scale and ODR register.
pub const REG_ACCEL_CONFIG0: u8 = 0x50;
/// Sensor timestamp configuration register.
pub const REG_TMST_CONFIG: u8 = 0x54;
/// FIFO packet-content configuration register.
pub const REG_FIFO_CONFIG1: u8 = 0x5F;
/// FIFO watermark low byte.
pub const REG_FIFO_CONFIG2: u8 = 0x60;
/// FIFO watermark high byte.
pub const REG_FIFO_CONFIG3: u8 = 0x61;
/// Interrupt configuration 1 register.
pub const REG_INT_CONFIG1: u8 = 0x64;
/// Interrupt source routing register 0.
pub const REG_INT_SOURCE0: u8 = 0x65;
/// FIFO lost-packet counter low byte.
pub const REG_FIFO_LOST_PKT0: u8 = 0x6C;
/// FIFO lost-packet counter high byte.
pub const REG_FIFO_LOST_PKT1: u8 = 0x6D;
/// Self-test control register.
pub const REG_SELF_TEST_CONFIG: u8 = 0x70;
/// Device identity register.
pub const REG_WHO_AM_I: u8 = 0x75;
/// Register bank selector.
pub const REG_BANK_SEL: u8 = 0x76;

/// Bank-1 interface configuration 4 register.
pub const BANK1_REG_INTF_CONFIG4: u8 = 0x7A;
/// Bank-1 interface configuration 6 register.
pub const BANK1_REG_INTF_CONFIG6: u8 = 0x7C;
/// Bank-1 X gyro factory self-test reference byte.
pub const BANK1_REG_XG_ST_DATA: u8 = 0x5F;
/// Bank-2 X accelerometer factory self-test reference byte.
pub const BANK2_REG_XA_ST_DATA: u8 = 0x3B;

/// FIFO full interrupt status bit.
pub const INT_STATUS_FIFO_FULL: u8 = 1 << 1;
/// FIFO watermark interrupt status bit.
pub const INT_STATUS_FIFO_WATERMARK: u8 = 1 << 2;
/// Soft-reset command bit.
pub const DEVICE_CONFIG_SOFT_RESET: u8 = 1;
/// FIFO stream mode value.
pub const FIFO_MODE_STREAM: u8 = 0x40;
/// FIFO packet contains temperature, gyro, and accel; 16-bit mode and ODR timestamp.
pub const FIFO_CONFIG_16BIT_ACCEL_GYRO_TEMP: u8 = 0x07;
/// Power accelerometer and gyro in low-noise mode.
pub const PWR_MGMT0_ACCEL_GYRO_LOW_NOISE: u8 = 0x0F;
/// FIFO flush command bit.
pub const SIGNAL_PATH_RESET_FIFO_FLUSH: u8 = 1 << 1;
/// FIFO full and watermark interrupts routed to INT1.
pub const INT_SOURCE0_FIFO_FULL_AND_WATERMARK_INT1: u8 = 0x06;

/// Sensor interface selected by the board wiring.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Icm42686Interface {
    /// I2C selected by the AP_CS board strap.
    I2c,
    /// Four-wire SPI selected by chip select.
    Spi,
}

/// Accelerometer full-scale selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AccelFullScale {
    /// ±2 g.
    G2,
    /// ±4 g.
    G4,
    /// ±8 g.
    G8,
    /// ±16 g.
    G16,
    /// ±32 g.
    G32,
}

impl AccelFullScale {
    /// Return the ACCEL_CONFIG0 FSR register bits.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::G32 => 0,
            Self::G16 => 1,
            Self::G8 => 2,
            Self::G4 => 3,
            Self::G2 => 4,
        }
    }

    /// Return the nominal full-scale range in g.
    pub const fn full_scale_g(self) -> u8 {
        match self {
            Self::G2 => 2,
            Self::G4 => 4,
            Self::G8 => 8,
            Self::G16 => 16,
            Self::G32 => 32,
        }
    }
}

/// Gyroscope full-scale selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum GyroFullScale {
    /// ±31.25 degrees per second.
    Dps31_25,
    /// ±62.5 degrees per second.
    Dps62_5,
    /// ±125 degrees per second.
    Dps125,
    /// ±250 degrees per second.
    Dps250,
    /// ±500 degrees per second.
    Dps500,
    /// ±1000 degrees per second.
    Dps1000,
    /// ±2000 degrees per second.
    Dps2000,
    /// ±4000 degrees per second.
    Dps4000,
}

impl GyroFullScale {
    /// Return the GYRO_CONFIG0 FSR register bits.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Dps4000 => 0,
            Self::Dps2000 => 1,
            Self::Dps1000 => 2,
            Self::Dps500 => 3,
            Self::Dps250 => 4,
            Self::Dps125 => 5,
            Self::Dps62_5 => 6,
            Self::Dps31_25 => 7,
        }
    }

    /// Return the nominal full-scale range in hundredths of degrees per second.
    pub const fn full_scale_dps_x100(self) -> u32 {
        match self {
            Self::Dps31_25 => 3_125,
            Self::Dps62_5 => 6_250,
            Self::Dps125 => 12_500,
            Self::Dps250 => 25_000,
            Self::Dps500 => 50_000,
            Self::Dps1000 => 100_000,
            Self::Dps2000 => 200_000,
            Self::Dps4000 => 400_000,
        }
    }
}

/// Common accel/gyro output data rate.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OutputDataRate {
    /// 12.5 Hz.
    Hz12_5,
    /// 25 Hz.
    Hz25,
    /// 50 Hz.
    Hz50,
    /// 100 Hz.
    Hz100,
    /// 200 Hz.
    Hz200,
    /// 500 Hz.
    Hz500,
    /// 1 kHz.
    Hz1k,
    /// 2 kHz.
    Hz2k,
    /// 4 kHz.
    Hz4k,
    /// 8 kHz.
    Hz8k,
    /// 16 kHz.
    Hz16k,
    /// 32 kHz.
    Hz32k,
}

impl OutputDataRate {
    /// Return the GYRO_CONFIG0/ACCEL_CONFIG0 ODR register bits.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Hz12_5 => 0xB,
            Self::Hz25 => 0xA,
            Self::Hz50 => 0x9,
            Self::Hz100 => 0x8,
            Self::Hz200 => 0x7,
            Self::Hz500 => 0xF,
            Self::Hz1k => 0x6,
            Self::Hz2k => 0x5,
            Self::Hz4k => 0x4,
            Self::Hz8k => 0x3,
            Self::Hz16k => 0x2,
            Self::Hz32k => 0x1,
        }
    }

    /// Whether the interrupt pulse/deassert timing must be shortened for ODR >= 4 kHz.
    pub const fn requires_fast_interrupts(self) -> bool {
        matches!(self, Self::Hz4k | Self::Hz8k | Self::Hz16k | Self::Hz32k)
    }

    /// Return the configured output data rate in millihertz, preserving 12.5 Hz.
    pub const fn millihertz(self) -> u32 {
        match self {
            Self::Hz12_5 => 12_500,
            Self::Hz25 => 25_000,
            Self::Hz50 => 50_000,
            Self::Hz100 => 100_000,
            Self::Hz200 => 200_000,
            Self::Hz500 => 500_000,
            Self::Hz1k => 1_000_000,
            Self::Hz2k => 2_000_000,
            Self::Hz4k => 4_000_000,
            Self::Hz8k => 8_000_000,
            Self::Hz16k => 16_000_000,
            Self::Hz32k => 32_000_000,
        }
    }
}

/// Explicit acquisition configuration for the six-axis FIFO.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Icm42686Config {
    /// Stable identifier assigned by the selected hardware profile.
    pub configuration_id: u32,
    /// Accelerometer full-scale range.
    pub accel_full_scale: AccelFullScale,
    /// Gyroscope full-scale range.
    pub gyro_full_scale: GyroFullScale,
    /// Shared accel/gyro output data rate.
    pub odr: OutputDataRate,
    /// FIFO watermark in bytes; must be a nonzero multiple of one packet.
    pub fifo_watermark_bytes: u16,
}

impl Icm42686Config {
    /// Validate profile identity and the bounded FIFO watermark.
    pub const fn is_valid(self) -> bool {
        self.configuration_id != 0
            && self.fifo_watermark_bytes >= ICM42686_FIFO_PACKET_BYTES as u16
            && self.fifo_watermark_bytes <= ICM42686_FIFO_CAPACITY_BYTES as u16
            && self.fifo_watermark_bytes % ICM42686_FIFO_PACKET_BYTES as u16 == 0
    }

    /// Return the register value for GYRO_CONFIG0.
    pub const fn gyro_config0(self) -> u8 {
        (self.gyro_full_scale.register_bits() << 5) | self.odr.register_bits()
    }

    /// Return the register value for ACCEL_CONFIG0.
    pub const fn accel_config0(self) -> u8 {
        (self.accel_full_scale.register_bits() << 5) | self.odr.register_bits()
    }

    /// Return immutable configuration metadata without applying unit conversion.
    pub const fn metadata(self) -> Icm42686ConfigMetadata {
        Icm42686ConfigMetadata {
            configuration_id: self.configuration_id,
            accel_full_scale_g: self.accel_full_scale.full_scale_g(),
            gyro_full_scale_dps_x100: self.gyro_full_scale.full_scale_dps_x100(),
            odr_millihz: self.odr.millihertz(),
            fifo_watermark_bytes: self.fifo_watermark_bytes,
            fifo_packet_bytes: ICM42686_FIFO_PACKET_BYTES as u8,
            fifo_capacity_bytes: ICM42686_FIFO_CAPACITY_BYTES as u16,
            timestamp_resolution_us: ICM42686_TIMESTAMP_RESOLUTION_US as u8,
            timestamp_scale_numerator: ICM42686_TIMESTAMP_SCALE_NUMERATOR as u16,
            timestamp_scale_denominator: ICM42686_TIMESTAMP_SCALE_DENOMINATOR as u8,
            accel_startup_us: ICM42686_ACCEL_STARTUP_US as u32,
            gyro_startup_us: ICM42686_GYRO_STARTUP_US as u32,
            register_write_guard_us: ICM42686_REGISTER_WRITE_GUARD_US as u32,
            max_i2c_frequency_hz: ICM42686_MAX_I2C_FREQUENCY_HZ,
            max_spi_frequency_hz: ICM42686_MAX_SPI_FREQUENCY_HZ,
        }
    }
}

/// Immutable metadata for the active ICM-42686 configuration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Icm42686ConfigMetadata {
    /// Profile-owned configuration identity.
    pub configuration_id: u32,
    /// Accelerometer full-scale range in g.
    pub accel_full_scale_g: u8,
    /// Gyroscope full-scale range in hundredths of degrees per second.
    pub gyro_full_scale_dps_x100: u32,
    /// Shared accel/gyro ODR in millihertz.
    pub odr_millihz: u32,
    /// FIFO watermark in bytes.
    pub fifo_watermark_bytes: u16,
    /// FIFO packet size in bytes.
    pub fifo_packet_bytes: u8,
    /// Hardware FIFO capacity in bytes.
    pub fifo_capacity_bytes: u16,
    /// Nominal sensor timestamp resolution in microseconds.
    pub timestamp_resolution_us: u8,
    /// Numerator applied to nominal FIFO timestamp ticks.
    pub timestamp_scale_numerator: u16,
    /// Denominator applied to nominal FIFO timestamp ticks.
    pub timestamp_scale_denominator: u8,
    /// Accelerometer start-up interval in microseconds.
    pub accel_startup_us: u32,
    /// Gyroscope start-up interval in microseconds.
    pub gyro_startup_us: u32,
    /// Minimum register-write guard after power-on in microseconds.
    pub register_write_guard_us: u32,
    /// Maximum supported I2C clock frequency.
    pub max_i2c_frequency_hz: u32,
    /// Maximum supported SPI clock frequency.
    pub max_spi_frequency_hz: u32,
}

/// Device identity returned by WHO_AM_I probing.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Icm42686Identity {
    /// Raw WHO_AM_I value.
    pub who_am_i: u8,
    /// Physical transport selected by board wiring.
    pub interface: Icm42686Interface,
    /// Declared physical bus frequency in hertz.
    pub bus_frequency_hz: u32,
}

/// Per-device factory self-test reference bytes.
///
/// These bytes are exposed without inventing universal pass/fail thresholds.
/// The caller may compare them with board-approved test procedures.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SelfTestFactoryTrim {
    /// X/Y/Z accelerometer factory self-test reference bytes.
    pub accel: [u8; 3],
    /// X/Y/Z gyroscope factory self-test reference bytes.
    pub gyro: [u8; 3],
}

/// Driver and transport failure.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DriverFault {
    /// I2C address is not one of the documented ICM-42686 addresses.
    InvalidI2cAddress,
    /// SPI settings exceed the documented interface contract.
    InvalidSpiConfiguration,
    /// Bus bounds cannot contain the largest supported transaction.
    InvalidBounds,
    /// The monotonic clock is unavailable.
    ClockUnavailable,
    /// No supported device was found at WHO_AM_I.
    WrongDevice,
    /// Probe has not completed.
    NotProbed,
    /// An explicit sensor configuration is required.
    NotConfigured,
    /// The driver is already acquiring or warming up.
    Busy,
    /// The supplied configuration is invalid.
    InvalidConfiguration,
    /// Bus operation timed out.
    BusTimeout,
    /// Bus operation was cancelled.
    BusCancelled,
    /// Bus operation is unsupported.
    BusUnsupported,
    /// Bus rejected an argument.
    BusInvalidArgument,
    /// Bus is busy.
    BusBusy,
    /// Bus transport returned an implementation-specific failure.
    BusTransport,
    /// Transfer exceeded the declared bounds.
    TransferTooLarge,
    /// The device did not complete its bounded reset.
    ResetTimeout,
    /// The clock did not advance within the bounded wait.
    ClockStalled,
    /// A FIFO packet or count was malformed.
    InvalidFifoPacket,
    /// FIFO reported lost packets or full status.
    FifoOverrun,
    /// Host timestamp arithmetic overflowed.
    TimestampOverflow,
    /// Sequence number arithmetic overflowed.
    SequenceOverflow,
}

/// Register-level transport abstraction shared by I2C and SPI adapters.
pub trait RegisterIo {
    /// Transport selected by the board.
    const INTERFACE: Icm42686Interface;

    /// Declared physical bus frequency.
    fn bus_frequency_hz(&self) -> u32;
    /// Configure the underlying peripheral when required.
    fn initialize(&mut self) -> Result<(), DriverFault>;
    /// Read a contiguous register range.
    fn read_registers(&mut self, register: u8, output: &mut [u8]) -> Result<(), DriverFault>;
    /// Write one register.
    fn write_register(&mut self, register: u8, value: u8) -> Result<(), DriverFault>;
}

/// Bounded I2C register transport for the ICM-42686.
pub struct Icm42686I2cTransport<B> {
    bus: B,
    address: I2cAddress,
    bus_frequency_hz: u32,
    bounds: OperationBounds,
}

impl<B> Icm42686I2cTransport<B> {
    /// Construct an I2C transport using address 0x68 or 0x69.
    ///
    /// The board support package must configure the physical bus to the
    /// declared frequency; the I2C HAL intentionally does not own bus timing.
    pub fn new(
        bus: B,
        address: I2cAddress,
        bus_frequency_hz: u32,
        bounds: OperationBounds,
    ) -> Result<Self, DriverFault> {
        if !matches!(
            address,
            I2cAddress::SevenBit(ICM42686_I2C_ADDRESS_AD0_LOW)
                | I2cAddress::SevenBit(ICM42686_I2C_ADDRESS_AD0_HIGH)
        ) {
            return Err(DriverFault::InvalidI2cAddress);
        }
        if bus_frequency_hz == 0 || bus_frequency_hz > ICM42686_MAX_I2C_FREQUENCY_HZ {
            return Err(DriverFault::InvalidBounds);
        }
        if bounds.max_bytes < ICM42686_FIFO_PACKET_BYTES || bounds.timeout_us == 0 {
            return Err(DriverFault::InvalidBounds);
        }
        Ok(Self {
            bus,
            address,
            bus_frequency_hz,
            bounds,
        })
    }

    /// Return the configured seven-bit I2C address.
    pub const fn address(&self) -> I2cAddress {
        self.address
    }

    /// Return the I2C frequency declared by the board support package.
    pub const fn bus_frequency_hz(&self) -> u32 {
        self.bus_frequency_hz
    }
}

impl<B: I2cBus> RegisterIo for Icm42686I2cTransport<B> {
    const INTERFACE: Icm42686Interface = Icm42686Interface::I2c;

    fn bus_frequency_hz(&self) -> u32 {
        self.bus_frequency_hz
    }

    fn initialize(&mut self) -> Result<(), DriverFault> {
        Ok(())
    }

    fn read_registers(&mut self, register: u8, output: &mut [u8]) -> Result<(), DriverFault> {
        if output.len() > self.bounds.max_bytes {
            return Err(DriverFault::TransferTooLarge);
        }
        self.bus
            .write_read(self.address, &[register], output, self.bounds)
            .map_err(map_bus_error)
    }

    fn write_register(&mut self, register: u8, value: u8) -> Result<(), DriverFault> {
        self.bus
            .write(self.address, &[register, value], self.bounds)
            .map_err(map_bus_error)
    }
}

/// Bounded four-wire SPI register transport for the ICM-42686.
pub struct Icm42686SpiTransport<B> {
    bus: B,
    chip_select: u16,
    config: SpiConfig,
    bounds: OperationBounds,
}

impl<B> Icm42686SpiTransport<B> {
    /// Construct an SPI transport using mode 0 or mode 3, MSB-first, and an
    /// active-low chip select. The device supports up to 24 MHz.
    pub fn new(
        bus: B,
        chip_select: u16,
        config: SpiConfig,
        bounds: OperationBounds,
    ) -> Result<Self, DriverFault> {
        if config.frequency_hz == 0
            || config.frequency_hz > ICM42686_MAX_SPI_FREQUENCY_HZ
            || !matches!(config.mode, SpiMode::Mode0 | SpiMode::Mode3)
            || config.bit_order != SpiBitOrder::MsbFirst
            || !config.chip_select_active_low
        {
            return Err(DriverFault::InvalidSpiConfiguration);
        }
        if bounds.max_bytes < ICM42686_FIFO_PACKET_BYTES + 1 || bounds.timeout_us == 0 {
            return Err(DriverFault::InvalidBounds);
        }
        Ok(Self {
            bus,
            chip_select,
            config,
            bounds,
        })
    }
}

impl<B: SpiBus> RegisterIo for Icm42686SpiTransport<B> {
    const INTERFACE: Icm42686Interface = Icm42686Interface::Spi;

    fn bus_frequency_hz(&self) -> u32 {
        self.config.frequency_hz
    }

    fn initialize(&mut self) -> Result<(), DriverFault> {
        self.bus
            .configure(self.config, self.bounds)
            .map_err(map_bus_error)
    }

    fn read_registers(&mut self, register: u8, output: &mut [u8]) -> Result<(), DriverFault> {
        let transfer_len = output.len() + 1;
        if transfer_len > self.bounds.max_bytes || transfer_len > ICM42686_FIFO_PACKET_BYTES + 1
        {
            return Err(DriverFault::TransferTooLarge);
        }
        let mut tx = [0u8; ICM42686_FIFO_PACKET_BYTES + 1];
        let mut rx = [0u8; ICM42686_FIFO_PACKET_BYTES + 1];
        tx[0] = register | 0x80;
        self.bus
            .transfer(
                self.chip_select,
                &tx[..transfer_len],
                &mut rx[..transfer_len],
                self.bounds,
            )
            .map_err(map_bus_error)?;
        output.copy_from_slice(&rx[1..transfer_len]);
        Ok(())
    }

    fn write_register(&mut self, register: u8, value: u8) -> Result<(), DriverFault> {
        let tx = [register & 0x7F, value];
        let mut rx = [0u8; 2];
        self.bus
            .transfer(self.chip_select, &tx, &mut rx, self.bounds)
            .map_err(map_bus_error)
    }
}

/// Bounded ICM-42686-P driver implementing the shared six-axis IMU port.
pub struct Icm42686Driver<T, C> {
    transport: T,
    clock: C,
    reset_timeout_us: u32,
    identity: Option<Icm42686Identity>,
    config: Option<Icm42686Config>,
    current_bank: u8,
    powered: bool,
    starting: bool,
    started: bool,
    awaiting_odr_change_marker: bool,
    odr_marker_packets_remaining: u8,
    power_on_timestamp_us: Option<u64>,
    startup_deadline_us: Option<u64>,
    status: InputStatus,
    last_fault: Option<DriverFault>,
    last_interrupt_status: u8,
    last_temperature_raw: Option<i8>,
    next_sequence: u64,
    last_timestamp_us: Option<u64>,
    timestamp_remainder: u8,
}

impl<T: RegisterIo, C: MonotonicClock> Icm42686Driver<T, C> {
    /// Construct a driver with an explicit reset timeout.
    pub fn new(
        transport: T,
        clock: C,
        reset_timeout_us: u32,
    ) -> Result<Self, DriverFault> {
        if reset_timeout_us < ICM42686_SOFT_RESET_GUARD_US as u32 {
            return Err(DriverFault::InvalidBounds);
        }
        if clock.frequency_hz() == 0 {
            return Err(DriverFault::ClockUnavailable);
        }
        Ok(Self {
            transport,
            clock,
            reset_timeout_us,
            identity: None,
            config: None,
            current_bank: 0,
            powered: false,
            starting: false,
            started: false,
            awaiting_odr_change_marker: false,
            odr_marker_packets_remaining: 0,
            power_on_timestamp_us: None,
            startup_deadline_us: None,
            status: InputStatus::Missing,
            last_fault: None,
            last_interrupt_status: 0,
            last_temperature_raw: None,
            next_sequence: 0,
            last_timestamp_us: None,
            timestamp_remainder: 0,
        })
    }

    /// Probe WHO_AM_I and configure the documented I2C or four-wire SPI mode.
    ///
    /// For I2C, the board must strap AP_CS high and select address 0x68 or
    /// 0x69. For SPI, AP_CS is the active-low chip-select input.
    pub fn probe(&mut self) -> Result<Icm42686Identity, DriverFault> {
        self.transport.initialize()?;
        self.current_bank = 0;
        let who_am_i = self.read_register(REG_WHO_AM_I)?;
        if who_am_i != ICM42686_WHO_AM_I {
            return Err(DriverFault::WrongDevice);
        }
        self.configure_interface()?;
        let identity = Icm42686Identity {
            who_am_i,
            interface: T::INTERFACE,
            bus_frequency_hz: self.transport.bus_frequency_hz(),
        };
        self.identity = Some(identity);
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(identity)
    }

    /// Reset the device, wait the datasheet guard interval, and restore the
    /// selected physical interface. Any previous acquisition configuration is
    /// invalidated and must be applied again.
    pub fn reset(&mut self) -> Result<(), DriverFault> {
        self.reset_inner()
    }

    /// Apply an explicit range, ODR, and FIFO watermark configuration.
    ///
    /// Both accel and gyro use the same ODR so each FIFO packet is a paired
    /// six-axis observation. Configuration is accepted only while powered off.
    pub fn configure(&mut self, config: Icm42686Config) -> Result<(), DriverFault> {
        if self.identity.is_none() {
            return Err(DriverFault::NotProbed);
        }
        if !config.is_valid() {
            self.latch_fault(DriverFault::InvalidConfiguration);
            return Err(DriverFault::InvalidConfiguration);
        }
        if self.powered || self.starting || self.started {
            return Err(DriverFault::Busy);
        }
        self.apply_config(config)?;
        self.config = Some(config);
        self.next_sequence = 0;
        self.last_timestamp_us = None;
        self.timestamp_remainder = 0;
        self.awaiting_odr_change_marker = false;
        self.odr_marker_packets_remaining = 0;
        self.last_temperature_raw = None;
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(())
    }

    /// Power both sensors in low-noise mode and begin the 45-ms gyro warm-up.
    ///
    /// A 12.5-Hz FIFO stream is configured while the sensors are off to avoid
    /// FIFO overflow during warm-up. The first read after the warm-up deadline
    /// drains those packets and changes only the allowed ODR registers to the
    /// requested rate. No other register is written while the sensors are on.
    pub fn start(&mut self) -> Result<(), DriverFault> {
        if self.identity.is_none() {
            return Err(DriverFault::NotProbed);
        }
        if self.config.is_none() {
            return Err(DriverFault::NotConfigured);
        }
        if self.powered || self.starting || self.started {
            return Err(DriverFault::Busy);
        }
        let config = self.config.ok_or(DriverFault::NotConfigured)?;
        self.write_register(REG_FIFO_CONFIG, 0)?;
        let warmup_gyro = (config.gyro_full_scale.register_bits() << 5)
            | OutputDataRate::Hz12_5.register_bits();
        let warmup_accel = (config.accel_full_scale.register_bits() << 5)
            | OutputDataRate::Hz12_5.register_bits();
        self.write_register(REG_GYRO_CONFIG0, warmup_gyro)?;
        self.write_register(REG_ACCEL_CONFIG0, warmup_accel)?;
        self.flush_fifo()?;
        self.write_register(REG_FIFO_CONFIG, FIFO_MODE_STREAM)?;
        self.write_register(REG_PWR_MGMT0, PWR_MGMT0_ACCEL_GYRO_LOW_NOISE)?;
        let now_us = self.now_us()?;
        self.power_on_timestamp_us = Some(now_us);
        self.startup_deadline_us = Some(
            now_us
                .checked_add(ICM42686_GYRO_STARTUP_US)
                .ok_or(DriverFault::TimestampOverflow)?,
        );
        self.powered = true;
        self.starting = true;
        self.started = false;
        self.awaiting_odr_change_marker = false;
        self.odr_marker_packets_remaining = 0;
        self.last_timestamp_us = None;
        self.timestamp_remainder = 0;
        self.last_temperature_raw = None;
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(())
    }

    /// Stop FIFO acquisition and power down the accel/gyro blocks.
    ///
    /// If called inside the 200-us register-write guard after startup, this
    /// method returns Busy without issuing a register write.
    pub fn stop(&mut self) -> Result<(), DriverFault> {
        if !self.powered {
            self.starting = false;
            self.started = false;
            self.awaiting_odr_change_marker = false;
            self.odr_marker_packets_remaining = 0;
            self.last_timestamp_us = None;
            self.timestamp_remainder = 0;
            self.status = InputStatus::Missing;
            return Ok(());
        }
        if !self.write_guard_elapsed()? {
            return Err(DriverFault::Busy);
        }
        self.write_register(REG_PWR_MGMT0, 0)?;
        self.powered = false;
        self.starting = false;
        self.started = false;
        self.awaiting_odr_change_marker = false;
        self.odr_marker_packets_remaining = 0;
        self.power_on_timestamp_us = None;
        self.startup_deadline_us = None;
        self.last_timestamp_us = None;
        self.timestamp_remainder = 0;
        self.status = InputStatus::Missing;
        Ok(())
    }

    /// Reset, restore the active configuration, and restart acquisition.
    ///
    /// Sequence numbers remain monotonic across recovery. Sensor timestamp
    /// deltas are re-anchored to the host clock after the reset.
    pub fn recover(&mut self) -> Result<(), DriverFault> {
        let config = self.config.ok_or(DriverFault::NotConfigured)?;
        self.reset_inner()?;
        self.apply_config(config)?;
        self.config = Some(config);
        self.start()
    }

    /// Read the per-device factory self-test reference bytes.
    ///
    /// The datasheet provides factory trim/reference values but does not define
    /// universal application pass/fail thresholds. This method returns those
    /// bytes unchanged and does not claim that a self-test was executed.
    pub fn read_factory_self_test_trim(
        &mut self,
    ) -> Result<SelfTestFactoryTrim, DriverFault> {
        if self.identity.is_none() {
            return Err(DriverFault::NotProbed);
        }
        if self.powered || self.starting || self.started {
            return Err(DriverFault::Busy);
        }
        let mut gyro = [0u8; 3];
        let mut accel = [0u8; 3];
        self.select_bank(1)?;
        self.read_registers(BANK1_REG_XG_ST_DATA, &mut gyro)?;
        self.select_bank(2)?;
        self.read_registers(BANK2_REG_XA_ST_DATA, &mut accel)?;
        self.select_bank(0)?;
        Ok(SelfTestFactoryTrim { accel, gyro })
    }

    /// Return the probed device identity, if available.
    pub const fn identity(&self) -> Option<Icm42686Identity> {
        self.identity
    }

    /// Return active configuration metadata, if configured.
    pub const fn configuration_metadata(&self) -> Option<Icm42686ConfigMetadata> {
        match self.config {
            Some(config) => Some(config.metadata()),
            None => None,
        }
    }

    /// Return the most recently read raw interrupt status byte.
    pub const fn last_interrupt_status(&self) -> u8 {
        self.last_interrupt_status
    }

    /// Return the most recently read signed raw temperature byte.
    pub const fn last_temperature_raw(&self) -> Option<i8> {
        self.last_temperature_raw
    }

    /// Return the most recent latched driver fault.
    pub const fn last_fault(&self) -> Option<DriverFault> {
        self.last_fault
    }

    /// Whether the sensor is still inside its non-blocking start-up interval.
    pub const fn startup_pending(&self) -> bool {
        self.starting
    }

    /// Whether FIFO acquisition is active.
    pub const fn is_started(&self) -> bool {
        self.started
    }

    fn apply_config(&mut self, config: Icm42686Config) -> Result<(), DriverFault> {
        self.select_bank(0)?;
        self.write_register(REG_PWR_MGMT0, 0)?;
        self.write_register(REG_INTF_CONFIG0, 0x30)?;
        let rtc_config = self.read_register(REG_RTC_CONFIG)? & !(1 << 2);
        self.write_register(REG_RTC_CONFIG, rtc_config)?;
        self.write_register(REG_TMST_CONFIG, 0x0D)?;
        self.write_register(REG_GYRO_CONFIG0, config.gyro_config0())?;
        self.write_register(REG_ACCEL_CONFIG0, config.accel_config0())?;
        self.write_register(REG_FIFO_CONFIG, 0)?;
        self.write_register(
            REG_FIFO_CONFIG1,
            FIFO_CONFIG_16BIT_ACCEL_GYRO_TEMP,
        )?;
        self.write_register(
            REG_FIFO_CONFIG2,
            config.fifo_watermark_bytes as u8,
        )?;
        self.write_register(
            REG_FIFO_CONFIG3,
            (config.fifo_watermark_bytes >> 8) as u8,
        )?;
        let interrupt_timing = if config.odr.requires_fast_interrupts() {
            0x60
        } else {
            0x00
        };
        self.write_register(REG_INT_CONFIG1, interrupt_timing)?;
        self.write_register(
            REG_INT_SOURCE0,
            INT_SOURCE0_FIFO_FULL_AND_WATERMARK_INT1,
        )?;
        Ok(())
    }

    fn configure_interface(&mut self) -> Result<(), DriverFault> {
        self.select_bank(1)?;
        match T::INTERFACE {
            Icm42686Interface::I2c => {
                self.write_register(BANK1_REG_INTF_CONFIG6, 0x10)?;
                self.write_register(BANK1_REG_INTF_CONFIG4, 0x02)?;
                self.select_bank(0)?;
                self.write_register(REG_DRIVE_CONFIG, 0x09)?;
            }
            Icm42686Interface::Spi => {
                self.write_register(BANK1_REG_INTF_CONFIG6, 0x13)?;
                self.write_register(BANK1_REG_INTF_CONFIG4, 0x02)?;
                self.select_bank(0)?;
                self.write_register(REG_DRIVE_CONFIG, 0x05)?;
            }
        }
        self.select_bank(0)
    }

    fn reset_inner(&mut self) -> Result<(), DriverFault> {
        if self.identity.is_none() {
            return Err(DriverFault::NotProbed);
        }
        if self.powered && !self.write_guard_elapsed()? {
            return Err(DriverFault::Busy);
        }
        self.select_bank(0)?;
        if self.powered {
            self.write_register(REG_PWR_MGMT0, 0)?;
        }
        self.write_register(REG_DEVICE_CONFIG, DEVICE_CONFIG_SOFT_RESET)?;
        self.wait_elapsed_us(ICM42686_SOFT_RESET_GUARD_US)?;
        self.current_bank = 0;
        self.config = None;
        self.powered = false;
        self.starting = false;
        self.started = false;
        self.power_on_timestamp_us = None;
        self.startup_deadline_us = None;
        self.last_timestamp_us = None;
        self.timestamp_remainder = 0;
        self.last_temperature_raw = None;
        self.last_interrupt_status = 0;
        self.configure_interface()?;
        let who_am_i = self.read_register(REG_WHO_AM_I)?;
        if who_am_i != ICM42686_WHO_AM_I {
            return Err(DriverFault::WrongDevice);
        }
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(())
    }

    fn finish_startup_if_ready(&mut self) -> Result<bool, DriverFault> {
        if !self.starting {
            return Ok(self.started);
        }
        let deadline = self.startup_deadline_us.ok_or(DriverFault::ClockStalled)?;
        if self.now_us()? < deadline {
            return Ok(false);
        }
        self.drain_fifo()?;
        let config = self.config.ok_or(DriverFault::NotConfigured)?;
        if config.odr == OutputDataRate::Hz12_5 {
            self.awaiting_odr_change_marker = false;
            self.odr_marker_packets_remaining = 0;
        } else {
            self.write_register(REG_GYRO_CONFIG0, config.gyro_config0())?;
            self.write_register(REG_ACCEL_CONFIG0, config.accel_config0())?;
            self.awaiting_odr_change_marker = true;
            self.odr_marker_packets_remaining = 4;
        }
        self.starting = false;
        self.started = true;
        self.last_timestamp_us = None;
        self.timestamp_remainder = 0;
        self.status = InputStatus::Missing;
        Ok(true)
    }

    fn drain_fifo(&mut self) -> Result<(), DriverFault> {
        for _ in 0..=ICM42686_FIFO_PACKET_CAPACITY {
            let interrupt_status = self.read_register(REG_INT_STATUS)?;
            self.last_interrupt_status = interrupt_status;
            let lost_low = self.read_register(REG_FIFO_LOST_PKT0)?;
            let lost_high = self.read_register(REG_FIFO_LOST_PKT1)?;
            if u16::from_le_bytes([lost_low, lost_high]) != 0
                || interrupt_status & INT_STATUS_FIFO_FULL != 0
            {
                return Err(DriverFault::FifoOverrun);
            }
            let count_low = self.read_register(REG_FIFO_COUNTL)?;
            let count_high = self.read_register(REG_FIFO_COUNTH)?;
            let fifo_count = u16::from_be_bytes([count_high, count_low]) as usize;
            if fifo_count > ICM42686_FIFO_CAPACITY_BYTES {
                return Err(DriverFault::InvalidFifoPacket);
            }
            if fifo_count < ICM42686_FIFO_PACKET_BYTES {
                return Ok(());
            }
            let mut discard = [0u8; ICM42686_FIFO_PACKET_BYTES];
            self.read_registers(REG_FIFO_DATA, &mut discard)?;
        }
        Err(DriverFault::FifoOverrun)
    }

    fn flush_fifo(&mut self) -> Result<(), DriverFault> {
        self.write_register(REG_SIGNAL_PATH_RESET, SIGNAL_PATH_RESET_FIFO_FLUSH)?;
        for _ in 0..64 {
            if self.read_register(REG_SIGNAL_PATH_RESET)? & SIGNAL_PATH_RESET_FIFO_FLUSH == 0 {
                return Ok(());
            }
        }
        Err(DriverFault::ResetTimeout)
    }

    fn write_guard_elapsed(&self) -> Result<bool, DriverFault> {
        let Some(power_on_us) = self.power_on_timestamp_us else {
            return Ok(true);
        };
        let guard_deadline = power_on_us
            .checked_add(ICM42686_REGISTER_WRITE_GUARD_US)
            .ok_or(DriverFault::TimestampOverflow)?;
        Ok(self.now_us()? >= guard_deadline)
    }

    fn wait_elapsed_us(&self, duration_us: u64) -> Result<(), DriverFault> {
        let frequency = self.clock.frequency_hz() as u64;
        if frequency == 0 {
            return Err(DriverFault::ClockUnavailable);
        }
        if duration_us > self.reset_timeout_us as u64 {
            return Err(DriverFault::ResetTimeout);
        }
        let required_ticks = frequency
            .saturating_mul(duration_us)
            .saturating_add(999_999)
            / 1_000_000;
        let start = self.clock.now_ticks();
        let max_polls = required_ticks.saturating_mul(2).max(10_000).min(10_000_000);
        for _ in 0..max_polls {
            let now = self.clock.now_ticks();
            let elapsed = now.checked_sub(start).ok_or(DriverFault::ClockStalled)?;
            if elapsed >= required_ticks {
                return Ok(());
            }
        }
        Err(DriverFault::ClockStalled)
    }

    fn now_us(&self) -> Result<u64, DriverFault> {
        let frequency = self.clock.frequency_hz() as u128;
        if frequency == 0 {
            return Err(DriverFault::ClockUnavailable);
        }
        let ticks = self.clock.now_ticks() as u128;
        let micros = ticks
            .checked_mul(1_000_000)
            .ok_or(DriverFault::TimestampOverflow)?
            / frequency;
        u64::try_from(micros).map_err(|_| DriverFault::TimestampOverflow)
    }

    fn select_bank(&mut self, bank: u8) -> Result<(), DriverFault> {
        if bank > 4 {
            return Err(DriverFault::InvalidConfiguration);
        }
        if self.current_bank != bank {
            self.transport.write_register(REG_BANK_SEL, bank)?;
            self.current_bank = bank;
        }
        Ok(())
    }

    fn read_register(&mut self, register: u8) -> Result<u8, DriverFault> {
        let mut value = [0u8; 1];
        self.read_registers(register, &mut value)?;
        Ok(value[0])
    }

    fn read_registers(&mut self, register: u8, output: &mut [u8]) -> Result<(), DriverFault> {
        self.transport.read_registers(register, output)
    }

    fn write_register(&mut self, register: u8, value: u8) -> Result<(), DriverFault> {
        self.transport.write_register(register, value)
    }

    fn latch_fault(&mut self, fault: DriverFault) {
        self.started = false;
        self.starting = false;
        self.status = status_for_fault(fault);
        self.last_fault = Some(fault);
    }

    fn unavailable(&mut self, fault: DriverFault) -> SampleRead<ImuSample> {
        self.latch_fault(fault);
        SampleRead::Unavailable(self.status)
    }

    fn read_next_sample(&mut self) -> SampleRead<ImuSample> {
        let interrupt_status = match self.read_register(REG_INT_STATUS) {
            Ok(value) => value,
            Err(fault) => return self.unavailable(fault),
        };
        self.last_interrupt_status = interrupt_status;
        let lost_low = match self.read_register(REG_FIFO_LOST_PKT0) {
            Ok(value) => value,
            Err(fault) => return self.unavailable(fault),
        };
        let lost_high = match self.read_register(REG_FIFO_LOST_PKT1) {
            Ok(value) => value,
            Err(fault) => return self.unavailable(fault),
        };
        let lost_packets = u16::from_le_bytes([lost_low, lost_high]);
        if lost_packets != 0 || interrupt_status & INT_STATUS_FIFO_FULL != 0 {
            return self.unavailable(DriverFault::FifoOverrun);
        }
        let count_low = match self.read_register(REG_FIFO_COUNTL) {
            Ok(value) => value,
            Err(fault) => return self.unavailable(fault),
        };
        let count_high = match self.read_register(REG_FIFO_COUNTH) {
            Ok(value) => value,
            Err(fault) => return self.unavailable(fault),
        };
        let fifo_count = u16::from_be_bytes([count_high, count_low]) as usize;
        if fifo_count > ICM42686_FIFO_CAPACITY_BYTES {
            return self.unavailable(DriverFault::InvalidFifoPacket);
        }
        if fifo_count < ICM42686_FIFO_PACKET_BYTES {
            self.status = InputStatus::Missing;
            return SampleRead::Unavailable(InputStatus::Missing);
        }
        let mut packet = [0u8; ICM42686_FIFO_PACKET_BYTES];
        if let Err(fault) = self.read_registers(REG_FIFO_DATA, &mut packet) {
            return self.unavailable(fault);
        }
        let decoded = match decode_fifo_packet(&packet) {
            Ok(decoded) => decoded,
            Err(fault) => return self.unavailable(fault),
        };
        if self.awaiting_odr_change_marker {
            if decoded.odr_change_flags != 0 {
                self.awaiting_odr_change_marker = false;
                self.odr_marker_packets_remaining = 0;
            } else if self.odr_marker_packets_remaining > 0 {
                self.odr_marker_packets_remaining -= 1;
            } else {
                return self.unavailable(DriverFault::InvalidFifoPacket);
            }
            self.status = InputStatus::Missing;
            return SampleRead::Unavailable(InputStatus::Missing);
        }
        if decoded.odr_change_flags != 0 {
            self.status = InputStatus::Missing;
            return SampleRead::Unavailable(InputStatus::Missing);
        }
        self.last_temperature_raw = Some(decoded.temperature_raw);
        let timestamp_us = match self.next_timestamp(decoded.timestamp_delta_ticks) {
            Ok(timestamp) => timestamp,
            Err(fault) => return self.unavailable(fault),
        };
        let sequence = self.next_sequence;
        self.next_sequence = match self.next_sequence.checked_add(1) {
            Some(next) => next,
            None => return self.unavailable(DriverFault::SequenceOverflow),
        };
        let sample_status = classify_sample_status(
            decoded.acceleration_counts,
            decoded.angular_rate_counts,
        );
        let sample = ImuSample {
            metadata: SampleMetadata {
                timestamp: TimestampMicros(timestamp_us),
                sequence: SequenceNumber(sequence),
                status: sample_status,
            },
            acceleration_counts: decoded.acceleration_counts,
            angular_rate_counts: decoded.angular_rate_counts,
            configuration_id: self.config.map_or(0, |config| config.configuration_id),
        };
        self.last_timestamp_us = Some(timestamp_us);
        self.status = sample_status;
        SampleRead::Sample(sample)
    }

    fn next_timestamp(&mut self, delta_ticks: u16) -> Result<u64, DriverFault> {
        match self.last_timestamp_us {
            Some(previous) => {
                if delta_ticks == 0 {
                    return Err(DriverFault::InvalidFifoPacket);
                }
                let scaled_ticks = (delta_ticks as u64)
                    .checked_mul(ICM42686_TIMESTAMP_SCALE_NUMERATOR as u64)
                    .and_then(|value| value.checked_add(self.timestamp_remainder as u64))
                    .ok_or(DriverFault::TimestampOverflow)?;
                let delta_us = scaled_ticks / ICM42686_TIMESTAMP_SCALE_DENOMINATOR as u64;
                self.timestamp_remainder =
                    (scaled_ticks % ICM42686_TIMESTAMP_SCALE_DENOMINATOR as u64) as u8;
                previous
                    .checked_add(delta_us)
                    .ok_or(DriverFault::TimestampOverflow)
            }
            None => {
                self.timestamp_remainder = 0;
                self.now_us()
            }
        }
    }
}

impl<T: RegisterIo, C: MonotonicClock> ImuPort for Icm42686Driver<T, C> {
    fn status(&self) -> InputStatus {
        self.status
    }

    fn read(&mut self) -> SampleRead<ImuSample> {
        if self.starting {
            match self.finish_startup_if_ready() {
                Ok(true) => {}
                Ok(false) => {
                    self.status = InputStatus::Missing;
                    return SampleRead::Unavailable(InputStatus::Missing);
                }
                Err(fault) => return self.unavailable(fault),
            }
        }
        if !self.started {
            return SampleRead::Unavailable(self.status);
        }
        self.read_next_sample()
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct DecodedFifoPacket {
    acceleration_counts: [i16; 3],
    angular_rate_counts: [i16; 3],
    temperature_raw: i8,
    timestamp_delta_ticks: u16,
    odr_change_flags: u8,
}

fn decode_fifo_packet(packet: &[u8; ICM42686_FIFO_PACKET_BYTES]) -> Result<DecodedFifoPacket, DriverFault> {
    let header = packet[0];
    if header & 0x80 != 0
        || header & 0x60 != 0x60
        || header & 0x10 != 0
        || header & 0x0C != 0x08
    {
        return Err(DriverFault::InvalidFifoPacket);
    }
    let acceleration_counts = [
        i16::from_be_bytes([packet[1], packet[2]]),
        i16::from_be_bytes([packet[3], packet[4]]),
        i16::from_be_bytes([packet[5], packet[6]]),
    ];
    let angular_rate_counts = [
        i16::from_be_bytes([packet[7], packet[8]]),
        i16::from_be_bytes([packet[9], packet[10]]),
        i16::from_be_bytes([packet[11], packet[12]]),
    ];
    Ok(DecodedFifoPacket {
        acceleration_counts,
        angular_rate_counts,
        temperature_raw: packet[13] as i8,
        timestamp_delta_ticks: u16::from_be_bytes([packet[14], packet[15]]),
        odr_change_flags: header & 0x03,
    })
}

fn classify_sample_status(
    acceleration_counts: [i16; 3],
    angular_rate_counts: [i16; 3],
) -> InputStatus {
    let axes = [
        acceleration_counts[0],
        acceleration_counts[1],
        acceleration_counts[2],
        angular_rate_counts[0],
        angular_rate_counts[1],
        angular_rate_counts[2],
    ];
    if axes.contains(&i16::MIN) {
        InputStatus::Invalid
    } else if axes.contains(&-32_766) || axes.contains(&i16::MAX) {
        InputStatus::Saturated
    } else {
        InputStatus::Valid
    }
}

fn status_for_fault(fault: DriverFault) -> InputStatus {
    match fault {
        DriverFault::InvalidFifoPacket | DriverFault::InvalidConfiguration => InputStatus::Invalid,
        DriverFault::FifoOverrun => InputStatus::FifoOverrun,
        DriverFault::BusTimeout
        | DriverFault::BusCancelled
        | DriverFault::BusUnsupported
        | DriverFault::BusInvalidArgument
        | DriverFault::BusBusy
        | DriverFault::BusTransport
        | DriverFault::TransferTooLarge => InputStatus::TransportFault,
        DriverFault::NotProbed
        | DriverFault::NotConfigured
        | DriverFault::Busy
        | DriverFault::InvalidI2cAddress
        | DriverFault::InvalidSpiConfiguration
        | DriverFault::InvalidBounds
        | DriverFault::ClockUnavailable
        | DriverFault::WrongDevice
        | DriverFault::ResetTimeout
        | DriverFault::ClockStalled
        | DriverFault::TimestampOverflow
        | DriverFault::SequenceOverflow => InputStatus::DeviceFault,
    }
}

fn map_bus_error<E>(error: BusError<E>) -> DriverFault {
    match error {
        BusError::Timeout => DriverFault::BusTimeout,
        BusError::Cancelled => DriverFault::BusCancelled,
        BusError::Unsupported => DriverFault::BusUnsupported,
        BusError::InvalidArgument => DriverFault::BusInvalidArgument,
        BusError::Busy => DriverFault::BusBusy,
        BusError::TransferTooLarge => DriverFault::TransferTooLarge,
        BusError::Transport(_) => DriverFault::BusTransport,
    }
}


#[cfg(test)]
mod tests {
    use super::*;
    use core::cell::Cell;
    use std::collections::VecDeque;

    #[derive(Debug)]
    struct MockError;

    struct MockDevice {
        banks: [[u8; 256]; 5],
        bank: u8,
        fifo: VecDeque<[u8; ICM42686_FIFO_PACKET_BYTES]>,
        count_latch: u16,
        lost_packets: u16,
        interrupt_status: u8,
        count_override: Option<u16>,
    }

    impl MockDevice {
        fn new() -> Self {
            let mut device = Self {
                banks: [[0; 256]; 5],
                bank: 0,
                fifo: VecDeque::new(),
                count_latch: 0,
                lost_packets: 0,
                interrupt_status: 0,
                count_override: None,
            };
            device.banks[0][REG_WHO_AM_I as usize] = ICM42686_WHO_AM_I;
            device
        }

        fn read_register(&mut self, register: u8) -> Result<u8, BusError<MockError>> {
            match register {
                REG_BANK_SEL => Ok(self.bank),
                REG_FIFO_COUNTL => {
                    self.count_latch = self
                        .count_override
                        .unwrap_or((self.fifo.len() * ICM42686_FIFO_PACKET_BYTES) as u16);
                    Ok(self.count_latch as u8)
                }
                REG_FIFO_COUNTH => Ok((self.count_latch >> 8) as u8),
                REG_FIFO_LOST_PKT0 => Ok(self.lost_packets as u8),
                REG_FIFO_LOST_PKT1 => Ok((self.lost_packets >> 8) as u8),
                REG_INT_STATUS => {
                    let value = self.interrupt_status;
                    self.interrupt_status = 0;
                    Ok(value)
                }
                _ => Ok(self.banks[self.bank as usize][register as usize]),
            }
        }

        fn read_registers(
            &mut self,
            register: u8,
            output: &mut [u8],
        ) -> Result<(), BusError<MockError>> {
            if register == REG_FIFO_DATA {
                let Some(packet) = self.fifo.pop_front() else {
                    return Err(BusError::Busy);
                };
                if output.len() != ICM42686_FIFO_PACKET_BYTES {
                    return Err(BusError::InvalidArgument);
                }
                output.copy_from_slice(&packet);
                return Ok(());
            }
            for (offset, value) in output.iter_mut().enumerate() {
                *value = self.read_register(register.wrapping_add(offset as u8))?;
            }
            Ok(())
        }

        fn write_register(
            &mut self,
            register: u8,
            value: u8,
        ) -> Result<(), BusError<MockError>> {
            match register {
                REG_BANK_SEL => {
                    if value > 4 {
                        return Err(BusError::InvalidArgument);
                    }
                    self.bank = value;
                }
                REG_DEVICE_CONFIG if value & DEVICE_CONFIG_SOFT_RESET != 0 => {
                    let who_am_i = self.banks[0][REG_WHO_AM_I as usize];
                    self.banks = [[0; 256]; 5];
                    self.banks[0][REG_WHO_AM_I as usize] = who_am_i;
                    self.bank = 0;
                    self.fifo.clear();
                    self.lost_packets = 0;
                    self.interrupt_status = 0;
                    self.count_override = None;
                }
                REG_SIGNAL_PATH_RESET if value & SIGNAL_PATH_RESET_FIFO_FLUSH != 0 => {
                    self.fifo.clear();
                    self.banks[self.bank as usize][register as usize] = 0;
                }
                _ => self.banks[self.bank as usize][register as usize] = value,
            }
            Ok(())
        }

        fn push_packet(&mut self, packet: [u8; ICM42686_FIFO_PACKET_BYTES]) {
            self.fifo.push_back(packet);
        }
    }

    struct MockI2c {
        device: MockDevice,
    }

    impl MockI2c {
        fn new() -> Self {
            Self {
                device: MockDevice::new(),
            }
        }
    }

    impl I2cBus for MockI2c {
        type Error = MockError;

        fn read(
            &mut self,
            _address: I2cAddress,
            _output: &mut [u8],
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            Err(BusError::Unsupported)
        }

        fn write(
            &mut self,
            _address: I2cAddress,
            bytes: &[u8],
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            if bytes.len() != 2 {
                return Err(BusError::InvalidArgument);
            }
            self.device.write_register(bytes[0], bytes[1])
        }

        fn write_read(
            &mut self,
            _address: I2cAddress,
            write: &[u8],
            read: &mut [u8],
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            if write.len() != 1 {
                return Err(BusError::InvalidArgument);
            }
            self.device.read_registers(write[0], read)
        }
    }

    struct MockSpi {
        device: MockDevice,
        configured: Option<SpiConfig>,
    }

    impl MockSpi {
        fn new() -> Self {
            Self {
                device: MockDevice::new(),
                configured: None,
            }
        }
    }

    impl SpiBus for MockSpi {
        type Error = MockError;

        fn configure(
            &mut self,
            config: SpiConfig,
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            self.configured = Some(config);
            Ok(())
        }

        fn transfer(
            &mut self,
            _chip_select: u16,
            tx: &[u8],
            rx: &mut [u8],
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            if tx.len() != rx.len() || tx.len() < 2 {
                return Err(BusError::InvalidArgument);
            }
            let register = tx[0] & 0x7F;
            if tx[0] & 0x80 != 0 {
                self.device.read_registers(register, &mut rx[1..])
            } else {
                self.device.write_register(register, tx[1])
            }
        }
    }

    struct MockClock {
        ticks: Cell<u64>,
    }

    impl MockClock {
        fn new() -> Self {
            Self {
                ticks: Cell::new(0),
            }
        }

        fn advance_us(&self, microseconds: u64) {
            self.ticks.set(self.ticks.get().saturating_add(microseconds));
        }
    }

    impl MonotonicClock for MockClock {
        fn now_ticks(&self) -> u64 {
            let now = self.ticks.get();
            self.ticks.set(now.saturating_add(1));
            now
        }

        fn frequency_hz(&self) -> u32 {
            1_000_000
        }
    }

    fn bounds(max_bytes: usize) -> OperationBounds {
        OperationBounds::new(max_bytes, 1_000).expect("valid operation bounds")
    }

    fn config() -> Icm42686Config {
        Icm42686Config {
            configuration_id: 7,
            accel_full_scale: AccelFullScale::G8,
            gyro_full_scale: GyroFullScale::Dps500,
            odr: OutputDataRate::Hz1k,
            fifo_watermark_bytes: 32,
        }
    }

    fn packet(
        acceleration: [i16; 3],
        angular_rate: [i16; 3],
        temperature: i8,
        timestamp_delta_ticks: u16,
    ) -> [u8; ICM42686_FIFO_PACKET_BYTES] {
        let mut bytes = [0u8; ICM42686_FIFO_PACKET_BYTES];
        bytes[0] = 0x68;
        for (index, value) in acceleration.into_iter().enumerate() {
            let encoded = value.to_be_bytes();
            bytes[1 + index * 2] = encoded[0];
            bytes[2 + index * 2] = encoded[1];
        }
        for (index, value) in angular_rate.into_iter().enumerate() {
            let encoded = value.to_be_bytes();
            bytes[7 + index * 2] = encoded[0];
            bytes[8 + index * 2] = encoded[1];
        }
        bytes[13] = temperature as u8;
        bytes[14..16].copy_from_slice(&timestamp_delta_ticks.to_be_bytes());
        bytes
    }

    fn i2c_driver() -> Icm42686Driver<Icm42686I2cTransport<MockI2c>, MockClock> {
        let transport = Icm42686I2cTransport::new(
            MockI2c::new(),
            I2cAddress::SevenBit(ICM42686_I2C_ADDRESS_AD0_LOW),
            ICM42686_MAX_I2C_FREQUENCY_HZ,
            bounds(ICM42686_FIFO_PACKET_BYTES),
        )
        .expect("valid I2C transport");
        Icm42686Driver::new(transport, MockClock::new(), 10_000).expect("valid driver")
    }

    fn start_i2c_driver(
        driver: &mut Icm42686Driver<Icm42686I2cTransport<MockI2c>, MockClock>,
    ) {
        driver.probe().expect("probe");
        driver.configure(config()).expect("configure");
        driver.start().expect("start");
        driver.clock.advance_us(ICM42686_GYRO_STARTUP_US);
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::Missing)
        );
        assert!(driver.is_started());
        let mut odr_marker = packet([0, 0, 0], [0, 0, 0], 0, 62);
        odr_marker[0] |= 0x03;
        driver.transport.bus.device.push_packet(odr_marker);
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::Missing)
        );
        assert!(!driver.awaiting_odr_change_marker);
    }

    #[test]
    fn i2c_probe_and_configuration_preserve_exact_sensor_metadata() {
        let mut driver = i2c_driver();
        let identity = driver.probe().expect("probe");
        assert_eq!(identity.who_am_i, ICM42686_WHO_AM_I);
        assert_eq!(identity.interface, Icm42686Interface::I2c);
        assert_eq!(identity.bus_frequency_hz, ICM42686_MAX_I2C_FREQUENCY_HZ);
        driver.configure(config()).expect("configure");

        let metadata = driver.configuration_metadata().expect("metadata");
        assert_eq!(metadata.configuration_id, 7);
        assert_eq!(metadata.accel_full_scale_g, 8);
        assert_eq!(metadata.gyro_full_scale_dps_x100, 50_000);
        assert_eq!(metadata.odr_millihz, 1_000_000);
        assert_eq!(metadata.fifo_packet_bytes, 16);
        assert_eq!(metadata.fifo_capacity_bytes, 2_048);
        assert_eq!(metadata.timestamp_resolution_us, 16);
        assert_eq!(metadata.timestamp_scale_numerator, 512);
        assert_eq!(metadata.timestamp_scale_denominator, 30);
        assert_eq!(metadata.gyro_startup_us, 45_000);
        assert_eq!(metadata.register_write_guard_us, 200);

        let registers = &driver.transport.bus.device.banks[0];
        assert_eq!(registers[REG_INTF_CONFIG0 as usize], 0x30);
        assert_eq!(registers[REG_DRIVE_CONFIG as usize], 0x09);
        assert_eq!(registers[REG_RTC_CONFIG as usize] & (1 << 2), 0);
        assert_eq!(registers[REG_TMST_CONFIG as usize], 0x0D);
        assert_eq!(registers[REG_GYRO_CONFIG0 as usize], config().gyro_config0());
        assert_eq!(registers[REG_ACCEL_CONFIG0 as usize], config().accel_config0());
        assert_eq!(registers[REG_FIFO_CONFIG1 as usize], 0x07);
        assert_eq!(registers[REG_FIFO_CONFIG2 as usize], 32);
        assert_eq!(registers[REG_FIFO_CONFIG3 as usize], 0);
        assert_eq!(registers[REG_INT_CONFIG1 as usize], 0);
        assert_eq!(registers[REG_INT_SOURCE0 as usize], 0x06);
    }

    #[test]
    fn spi_probe_uses_bounded_mode_zero_transport() {
        let config = SpiConfig {
            frequency_hz: ICM42686_MAX_SPI_FREQUENCY_HZ,
            mode: SpiMode::Mode0,
            bit_order: SpiBitOrder::MsbFirst,
            chip_select_active_low: true,
            setup_time_us: 1,
            hold_time_us: 1,
        };
        let transport = Icm42686SpiTransport::new(
            MockSpi::new(),
            3,
            config,
            bounds(ICM42686_FIFO_PACKET_BYTES + 1),
        )
        .expect("valid SPI transport");
        let mut driver =
            Icm42686Driver::new(transport, MockClock::new(), 10_000).expect("valid driver");
        let identity = driver.probe().expect("SPI probe");
        assert_eq!(identity.interface, Icm42686Interface::Spi);
        assert_eq!(driver.transport.bus.configured, Some(config));
    }

    #[test]
    fn invalid_transport_settings_are_rejected_before_io() {
        assert_eq!(
            Icm42686I2cTransport::new(
                MockI2c::new(),
                I2cAddress::SevenBit(0x67),
                ICM42686_MAX_I2C_FREQUENCY_HZ,
                bounds(16)
            )
            .err(),
            Some(DriverFault::InvalidI2cAddress)
        );

        let invalid_spi = SpiConfig {
            frequency_hz: ICM42686_MAX_SPI_FREQUENCY_HZ + 1,
            mode: SpiMode::Mode0,
            bit_order: SpiBitOrder::MsbFirst,
            chip_select_active_low: true,
            setup_time_us: 1,
            hold_time_us: 1,
        };
        assert_eq!(
            Icm42686SpiTransport::new(
                MockSpi::new(),
                0,
                invalid_spi,
                bounds(17)
            )
            .err(),
            Some(DriverFault::InvalidSpiConfiguration)
        );
    }

    #[test]
    fn fifo_decodes_signed_axes_and_sensor_timestamp_deltas() {
        let mut driver = i2c_driver();
        start_i2c_driver(&mut driver);
        driver.transport.bus.device.push_packet(packet(
            [-100, 200, -300],
            [400, -500, 600],
            -10,
            62,
        ));
        let SampleRead::Sample(first) = driver.read() else {
            panic!("expected first IMU sample");
        };
        assert_eq!(first.acceleration_counts, [-100, 200, -300]);
        assert_eq!(first.angular_rate_counts, [400, -500, 600]);
        assert_eq!(first.configuration_id, 7);
        assert_eq!(first.metadata.sequence.0, 0);
        assert_eq!(first.metadata.status, InputStatus::Valid);
        assert_eq!(driver.last_temperature_raw(), Some(-10));

        driver.transport.bus.device.push_packet(packet(
            [1, 2, 3],
            [4, 5, 6],
            20,
            62,
        ));
        let SampleRead::Sample(second) = driver.read() else {
            panic!("expected second IMU sample");
        };
        assert_eq!(second.metadata.sequence.0, 1);
        assert_eq!(
            second.metadata.timestamp.0 - first.metadata.timestamp.0,
            (62 * ICM42686_TIMESTAMP_SCALE_NUMERATOR as u64)
                / ICM42686_TIMESTAMP_SCALE_DENOMINATOR as u64
        );
    }

    #[test]
    fn invalid_and_saturated_raw_samples_keep_their_explicit_status() {
        let mut driver = i2c_driver();
        start_i2c_driver(&mut driver);

        driver.transport.bus.device.push_packet(packet(
            [i16::MIN, 0, 0],
            [0, 0, 0],
            0,
            62,
        ));
        let SampleRead::Sample(invalid) = driver.read() else {
            panic!("expected invalid raw sample to be preserved");
        };
        assert_eq!(invalid.acceleration_counts[0], i16::MIN);
        assert_eq!(invalid.metadata.status, InputStatus::Invalid);

        driver.transport.bus.device.push_packet(packet(
            [-32_766, 0, 0],
            [0, 0, 0],
            0,
            62,
        ));
        let SampleRead::Sample(saturated) = driver.read() else {
            panic!("expected saturated raw sample to be preserved");
        };
        assert_eq!(saturated.metadata.status, InputStatus::Saturated);
    }

    #[test]
    fn malformed_packet_and_lost_fifo_packets_fail_closed() {
        let mut driver = i2c_driver();
        start_i2c_driver(&mut driver);
        let mut malformed = packet([1, 2, 3], [4, 5, 6], 0, 62);
        malformed[0] = 0x60;
        driver.transport.bus.device.push_packet(malformed);
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::Invalid)
        );
        assert_eq!(driver.last_fault(), Some(DriverFault::InvalidFifoPacket));

        let mut driver = i2c_driver();
        start_i2c_driver(&mut driver);
        driver.transport.bus.device.lost_packets = 1;
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::FifoOverrun)
        );
    }

    #[test]
    fn recovery_discards_fifo_and_preserves_sequence_and_monotonic_time() {
        let mut driver = i2c_driver();
        start_i2c_driver(&mut driver);
        driver.transport.bus.device.push_packet(packet(
            [10, 20, 30],
            [40, 50, 60],
            0,
            62,
        ));
        let SampleRead::Sample(first) = driver.read() else {
            panic!("expected pre-fault sample");
        };
        driver.transport.bus.device.push_packet(packet(
            [70, 80, 90],
            [100, 110, 120],
            0,
            62,
        ));
        driver.transport.bus.device.lost_packets = 1;
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::FifoOverrun)
        );

        driver.recover().expect("recovery");
        driver.clock.advance_us(ICM42686_GYRO_STARTUP_US);
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::Missing)
        );
        let mut odr_marker = packet([0, 0, 0], [0, 0, 0], 0, 62);
        odr_marker[0] |= 0x03;
        driver.transport.bus.device.push_packet(odr_marker);
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::Missing)
        );
        driver.transport.bus.device.push_packet(packet(
            [7, 8, 9],
            [10, 11, 12],
            0,
            62,
        ));
        let SampleRead::Sample(recovered) = driver.read() else {
            panic!("expected post-recovery sample");
        };
        assert_eq!(recovered.metadata.sequence.0, first.metadata.sequence.0 + 1);
        assert!(recovered.metadata.timestamp.0 > first.metadata.timestamp.0);
        assert_eq!(recovered.acceleration_counts, [7, 8, 9]);
    }

    #[test]
    fn startup_guard_prevents_early_stop_register_writes() {
        let mut driver = i2c_driver();
        driver.probe().expect("probe");
        driver.configure(config()).expect("configure");
        driver.start().expect("start");
        assert_eq!(driver.stop(), Err(DriverFault::Busy));
        driver.clock.advance_us(ICM42686_REGISTER_WRITE_GUARD_US);
        driver.stop().expect("stop after guard");
        assert!(!driver.powered);
    }

    #[test]
    fn factory_self_test_reference_bytes_are_reported_without_pass_fail_claims() {
        let mut driver = i2c_driver();
        driver.probe().expect("probe");
        driver.transport.bus.device.banks[1][BANK1_REG_XG_ST_DATA as usize] = 1;
        driver.transport.bus.device.banks[1][BANK1_REG_XG_ST_DATA as usize + 1] = 2;
        driver.transport.bus.device.banks[1][BANK1_REG_XG_ST_DATA as usize + 2] = 3;
        driver.transport.bus.device.banks[2][BANK2_REG_XA_ST_DATA as usize] = 4;
        driver.transport.bus.device.banks[2][BANK2_REG_XA_ST_DATA as usize + 1] = 5;
        driver.transport.bus.device.banks[2][BANK2_REG_XA_ST_DATA as usize + 2] = 6;
        assert_eq!(
            driver.read_factory_self_test_trim().expect("factory trim"),
            SelfTestFactoryTrim {
                accel: [4, 5, 6],
                gyro: [1, 2, 3],
            }
        );
    }

    #[test]
    fn high_odr_selects_short_interrupt_pulse_and_deassertion() {
        let mut driver = i2c_driver();
        driver.probe().expect("probe");
        let mut high_rate = config();
        high_rate.odr = OutputDataRate::Hz4k;
        driver.configure(high_rate).expect("configure high ODR");
        assert_eq!(
            driver.transport.bus.device.banks[0][REG_INT_CONFIG1 as usize],
            0x60
        );
    }

    #[test]
    fn minimum_odr_does_not_wait_for_a_nonexistent_change_marker() {
        let mut driver = i2c_driver();
        driver.probe().expect("probe");
        let mut minimum_rate = config();
        minimum_rate.odr = OutputDataRate::Hz12_5;
        driver.configure(minimum_rate).expect("configure");
        driver.start().expect("start");
        driver.clock.advance_us(ICM42686_GYRO_STARTUP_US);
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::Missing)
        );
        assert!(!driver.awaiting_odr_change_marker);
        driver.transport.bus.device.push_packet(packet(
            [1, 2, 3],
            [4, 5, 6],
            0,
            62,
        ));
        let SampleRead::Sample(sample) = driver.read() else {
            panic!("expected sample at minimum ODR");
        };
        assert_eq!(sample.acceleration_counts, [1, 2, 3]);
    }

    #[test]
    fn fifo_watermark_requires_a_complete_packet_multiple() {
        let mut driver = i2c_driver();
        driver.probe().expect("probe");
        let mut invalid = config();
        invalid.fifo_watermark_bytes = 17;
        assert_eq!(
            driver.configure(invalid),
            Err(DriverFault::InvalidConfiguration)
        );
    }
}
