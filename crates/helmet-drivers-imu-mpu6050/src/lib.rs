#![no_std]
//! Bounded raw-data driver for the InvenSense MPU-6050.
//!
//! Register behavior is pinned to RM-MPU-6000A-00 Rev 4.2 (2013-08-19)
//! and electrical/range characteristics to PS-MPU-6000A-00 Rev 3.4.
//! Manufacturer documents: https://product.tdk.com/en/search/sensor/mortion-inertial/imu/info?part_no=MPU-6050
//!
//! This crate supports the MPU-6050 I2C interface only. It exposes raw signed
//! counts and configuration identity; it does not estimate orientation, infer
//! falls, or claim target-board or physical acceptance. Datasheets are linked,
//! not redistributed. The source code is licensed under the workspace MPL-2.0.

use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
use helmet_hal::bus::{BusError, I2cAddress, I2cBus, OperationBounds};
use helmet_hal::peripherals::MonotonicClock;
use helmet_hal::{ImuPort, ImuSample, SampleMetadata, SampleRead};

/// MPU-6050 register-map document revision.
pub const DATASHEET_REGISTER_MAP_REVISION: &str = "RM-MPU-6000A-00 Rev 4.2 (2013-08-19)";
/// MPU-6050 product-specification revision.
pub const DATASHEET_PRODUCT_SPEC_REVISION: &str = "PS-MPU-6000A-00 Rev 3.4 (2013-08-19)";
/// Expected WHO_AM_I value for the MPU-6050.
pub const WHO_AM_I: u8 = 0x68;
/// AD0-low seven-bit I2C address.
pub const I2C_ADDRESS_AD0_LOW: u8 = 0x68;
/// AD0-high seven-bit I2C address.
pub const I2C_ADDRESS_AD0_HIGH: u8 = 0x69;
/// Maximum documented MPU-6050 I2C bus frequency.
pub const MAX_I2C_FREQUENCY_HZ: u32 = 400_000;
/// Physical FIFO capacity in bytes.
pub const FIFO_CAPACITY_BYTES: usize = 1_024;
/// FIFO packet size when accelerometer and all gyro axes are enabled.
pub const FIFO_PACKET_BYTES: usize = 12;
/// Number of complete six-axis FIFO packets that fit in the device FIFO.
pub const FIFO_PACKET_CAPACITY: usize = FIFO_CAPACITY_BYTES / FIFO_PACKET_BYTES;
/// Minimum sensor wake/startup interval before register configuration is applied.
pub const STARTUP_GUARD_US: u64 = 30_000;
/// Number of bytes in the direct accelerometer/temperature/gyro output frame.
pub const OUTPUT_FRAME_BYTES: usize = 14;

/// Three signed raw-axis counts from one sensor.
pub type AxisCounts = [i16; 3];
/// Accelerometer XYZ counts followed by gyroscope XYZ counts.
pub type SixAxisCounts = (AxisCounts, AxisCounts);

/// Sample-rate divider register.
pub const REG_SMPLRT_DIV: u8 = 0x19;
/// Digital low-pass filter register.
pub const REG_CONFIG: u8 = 0x1A;
/// Gyroscope full-scale selection register.
pub const REG_GYRO_CONFIG: u8 = 0x1B;
/// Accelerometer full-scale selection register.
pub const REG_ACCEL_CONFIG: u8 = 0x1C;
/// FIFO source enable register.
pub const REG_FIFO_EN: u8 = 0x23;
/// Interrupt enable register.
pub const REG_INT_ENABLE: u8 = 0x38;
/// Interrupt status register.
pub const REG_INT_STATUS: u8 = 0x3A;
/// First accelerometer output register.
pub const REG_ACCEL_XOUT_H: u8 = 0x3B;
/// FIFO count high register.
pub const REG_FIFO_COUNTH: u8 = 0x72;
/// FIFO count low register.
pub const REG_FIFO_COUNTL: u8 = 0x73;
/// FIFO data register.
pub const REG_FIFO_R_W: u8 = 0x74;
/// Device identity register.
pub const REG_WHO_AM_I: u8 = 0x75;
/// Power management register 1.
pub const REG_PWR_MGMT_1: u8 = 0x6B;
/// User control register.
pub const REG_USER_CTRL: u8 = 0x6A;

/// Data-ready interrupt bit.
pub const INT_DATA_READY: u8 = 1 << 0;
/// FIFO overflow interrupt bit.
pub const INT_FIFO_OVERFLOW: u8 = 1 << 4;
/// FIFO enable bit in USER_CTRL.
pub const USER_CTRL_FIFO_ENABLE: u8 = 1 << 6;
/// FIFO reset bit in USER_CTRL.
pub const USER_CTRL_FIFO_RESET: u8 = 1 << 2;
/// FIFO source bits for X/Y/Z gyroscope and accelerometer.
pub const FIFO_ENABLE_ACCEL_AND_GYRO: u8 = 0x78;

/// MPU-6050 accelerometer full-scale range.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AccelRange {
    /// ±2 g, 16,384 LSB/g.
    G2,
    /// ±4 g, 8,192 LSB/g.
    G4,
    /// ±8 g, 4,096 LSB/g.
    G8,
    /// ±16 g, 2,048 LSB/g.
    G16,
}
impl AccelRange {
    /// AFS_SEL bits in ACCEL_CONFIG.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::G2 => 0,
            Self::G4 => 1,
            Self::G8 => 2,
            Self::G16 => 3,
        }
    }
    /// Sensitivity in raw counts per g.
    pub const fn sensitivity_lsb_per_g(self) -> u16 {
        match self {
            Self::G2 => 16_384,
            Self::G4 => 8_192,
            Self::G8 => 4_096,
            Self::G16 => 2_048,
        }
    }
}

/// MPU-6050 gyroscope full-scale range.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum GyroRange {
    /// ±250 degrees/second, 131 LSB/(degree/second).
    Dps250,
    /// ±500 degrees/second, 65.5 LSB/(degree/second).
    Dps500,
    /// ±1000 degrees/second, 32.8 LSB/(degree/second).
    Dps1000,
    /// ±2000 degrees/second, 16.4 LSB/(degree/second).
    Dps2000,
}
impl GyroRange {
    /// FS_SEL bits in GYRO_CONFIG.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Dps250 => 0,
            Self::Dps500 => 1,
            Self::Dps1000 => 2,
            Self::Dps2000 => 3,
        }
    }
    /// Sensitivity in tenths of raw counts per degree/second, preserving the datasheet's fractional values.
    pub const fn sensitivity_lsb_per_dps_x10(self) -> u16 {
        match self {
            Self::Dps250 => 1_310,
            Self::Dps500 => 655,
            Self::Dps1000 => 328,
            Self::Dps2000 => 164,
        }
    }
}

/// DLPF bandwidth selection; values follow CONFIG.DLPF_CFG.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Dlpf {
    /// 260 Hz gyro / 256 Hz accel bandwidth.
    Hz260,
    /// 184 Hz gyro / 188 Hz accel bandwidth.
    Hz184,
    /// 94 Hz gyro / 98 Hz accel bandwidth.
    Hz94,
    /// 44 Hz gyro / 42 Hz accel bandwidth.
    Hz44,
    /// 21 Hz gyro / 20 Hz accel bandwidth.
    Hz21,
    /// 10 Hz gyro / 10 Hz accel bandwidth.
    Hz10,
    /// 5 Hz gyro / 5 Hz accel bandwidth.
    Hz5,
}
impl Dlpf {
    /// CONFIG.DLPF_CFG register bits.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Hz260 => 0,
            Self::Hz184 => 1,
            Self::Hz94 => 2,
            Self::Hz44 => 3,
            Self::Hz21 => 4,
            Self::Hz10 => 5,
            Self::Hz5 => 6,
        }
    }
}

/// Exact acquisition configuration selected by the hardware profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Configuration {
    /// Accelerometer full-scale selection.
    pub accel_range: AccelRange,
    /// Gyroscope full-scale selection.
    pub gyro_range: GyroRange,
    /// Digital low-pass filter selection.
    pub dlpf: Dlpf,
    /// Sample-rate divider (output rate = gyro output rate / (1 + divider)).
    pub sample_rate_divider: u8,
    /// Stable profile-assigned configuration identity.
    pub configuration_id: u32,
}
impl Configuration {
    /// ACCEL_CONFIG value for the selected range.
    pub const fn accel_config_register(self) -> u8 {
        self.accel_range.register_bits() << 3
    }
    /// GYRO_CONFIG value for the selected range.
    pub const fn gyro_config_register(self) -> u8 {
        self.gyro_range.register_bits() << 3
    }
}

/// Register-transport failure classification.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DriverFault {
    /// Invalid I2C address, bus rate, or operation bounds.
    InvalidConfiguration,
    /// Device identity does not match the MPU-6050.
    WrongDevice,
    /// A register or FIFO transfer exceeded its declared bound.
    TransferTooLarge,
    /// The bounded I2C operation failed.
    Transport,
    /// The monotonic clock has an invalid frequency.
    InvalidClock,
    /// The sensor reported FIFO overflow.
    FifoOverflow,
    /// FIFO count is outside the physical device capacity.
    InvalidFifoCount,
}

/// Bounded MPU-6050 register transport.
pub trait RegisterIo {
    /// Read a contiguous register range.
    fn read_registers(&mut self, register: u8, output: &mut [u8]) -> Result<(), DriverFault>;
    /// Write one register.
    fn write_register(&mut self, register: u8, value: u8) -> Result<(), DriverFault>;
}

/// Bounded I2C transport. MPU-6050 does not expose the MPU-6000 SPI interface.
pub struct I2cTransport<B> {
    bus: B,
    address: I2cAddress,
    frequency_hz: u32,
    bounds: OperationBounds,
}
impl<B> I2cTransport<B> {
    /// Construct a transport for address 0x68 or 0x69 and a bounded I2C bus.
    pub fn new(
        bus: B,
        address: I2cAddress,
        frequency_hz: u32,
        bounds: OperationBounds,
    ) -> Result<Self, DriverFault> {
        if !matches!(
            address,
            I2cAddress::SevenBit(I2C_ADDRESS_AD0_LOW) | I2cAddress::SevenBit(I2C_ADDRESS_AD0_HIGH)
        ) || frequency_hz == 0
            || frequency_hz > MAX_I2C_FREQUENCY_HZ
            || bounds.max_bytes < OUTPUT_FRAME_BYTES
            || bounds.timeout_us == 0
        {
            return Err(DriverFault::InvalidConfiguration);
        }
        Ok(Self {
            bus,
            address,
            frequency_hz,
            bounds,
        })
    }
    /// Return the declared I2C bus frequency.
    pub const fn frequency_hz(&self) -> u32 {
        self.frequency_hz
    }
}
impl<B: I2cBus> RegisterIo for I2cTransport<B> {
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
fn map_bus_error<E>(error: BusError<E>) -> DriverFault {
    match error {
        BusError::TransferTooLarge => DriverFault::TransferTooLarge,
        _ => DriverFault::Transport,
    }
}

/// Decode the direct output-register frame (big-endian accel XYZ, temperature,
/// gyro XYZ) while preserving the six axes as signed raw device counts.
pub fn decode_output_frame(bytes: &[u8]) -> Result<SixAxisCounts, DriverFault> {
    if bytes.len() != OUTPUT_FRAME_BYTES {
        return Err(DriverFault::TransferTooLarge);
    }
    let word = |offset: usize| i16::from_be_bytes([bytes[offset], bytes[offset + 1]]);
    Ok(([word(0), word(2), word(4)], [word(8), word(10), word(12)]))
}

/// Decode one FIFO packet containing accel XYZ followed by gyro XYZ.
pub fn decode_fifo_packet(bytes: &[u8]) -> Result<([i16; 3], [i16; 3]), DriverFault> {
    if bytes.len() != FIFO_PACKET_BYTES {
        return Err(DriverFault::TransferTooLarge);
    }
    let word = |offset: usize| i16::from_be_bytes([bytes[offset], bytes[offset + 1]]);
    Ok(([word(0), word(2), word(4)], [word(6), word(8), word(10)]))
}

/// Bounded MPU-6050 driver implementing the shared raw IMU HAL port.
pub struct Driver<T, C> {
    transport: T,
    clock: C,
    configuration: Configuration,
    initialized: bool,
    status: InputStatus,
    sequence: u64,
    last_timestamp_us: Option<u64>,
    startup_deadline_us: Option<u64>,
    configured: bool,
}
impl<T: RegisterIo, C: MonotonicClock> Driver<T, C> {
    /// Construct a driver with an exact profile-bound configuration.
    pub const fn new(transport: T, clock: C, configuration: Configuration) -> Self {
        Self {
            transport,
            clock,
            configuration,
            initialized: false,
            status: InputStatus::Missing,
            sequence: 0,
            last_timestamp_us: None,
            startup_deadline_us: None,
            configured: false,
        }
    }
    /// Read and validate WHO_AM_I, wake the device, and defer configuration until startup settles.
    pub fn initialize(&mut self) -> Result<(), DriverFault> {
        let mut identity = [0u8; 1];
        self.transport.read_registers(REG_WHO_AM_I, &mut identity)?;
        if identity[0] != WHO_AM_I {
            self.status = InputStatus::DeviceFault;
            return Err(DriverFault::WrongDevice);
        }
        let now = self.clock_micros()?;
        self.transport.write_register(REG_PWR_MGMT_1, 0x01)?;
        self.initialized = true;
        self.configured = false;
        self.startup_deadline_us = Some(now.saturating_add(STARTUP_GUARD_US));
        self.status = InputStatus::Missing;
        self.sequence = 0;
        self.last_timestamp_us = None;
        Ok(())
    }
    /// Re-enter the sensor startup sequence after a bus/device fault.
    pub fn recover(&mut self) -> Result<(), DriverFault> {
        self.initialize()
    }
    fn clock_micros(&self) -> Result<u64, DriverFault> {
        let frequency = self.clock.frequency_hz();
        if frequency == 0 {
            return Err(DriverFault::InvalidClock);
        }
        let value = self.clock.now_ticks() as u128 * 1_000_000u128 / frequency as u128;
        if value > u64::MAX as u128 {
            return Err(DriverFault::InvalidClock);
        }
        Ok(value as u64)
    }
    fn ensure_configured(&mut self) -> Result<bool, DriverFault> {
        if !self.initialized {
            return Err(DriverFault::InvalidConfiguration);
        }
        if self.configured {
            return Ok(true);
        }
        let now = self.clock_micros()?;
        if self
            .startup_deadline_us
            .is_some_and(|deadline| now < deadline)
        {
            return Ok(false);
        }
        self.transport
            .write_register(REG_CONFIG, self.configuration.dlpf.register_bits())?;
        self.transport
            .write_register(REG_SMPLRT_DIV, self.configuration.sample_rate_divider)?;
        self.transport
            .write_register(REG_GYRO_CONFIG, self.configuration.gyro_config_register())?;
        self.transport
            .write_register(REG_ACCEL_CONFIG, self.configuration.accel_config_register())?;
        self.transport
            .write_register(REG_USER_CTRL, USER_CTRL_FIFO_RESET)?;
        self.transport
            .write_register(REG_FIFO_EN, FIFO_ENABLE_ACCEL_AND_GYRO)?;
        self.transport
            .write_register(REG_INT_ENABLE, INT_FIFO_OVERFLOW | INT_DATA_READY)?;
        self.transport
            .write_register(REG_USER_CTRL, USER_CTRL_FIFO_ENABLE)?;
        self.configured = true;
        self.status = InputStatus::Valid;
        Ok(true)
    }
    fn next_fifo_packet(&mut self) -> Result<Option<SixAxisCounts>, DriverFault> {
        if !self.ensure_configured()? {
            return Ok(None);
        }
        let mut status = [0u8; 1];
        self.transport.read_registers(REG_INT_STATUS, &mut status)?;
        if status[0] & INT_FIFO_OVERFLOW != 0 {
            self.status = InputStatus::FifoOverrun;
            return Err(DriverFault::FifoOverflow);
        }
        let mut count_bytes = [0u8; 2];
        self.transport
            .read_registers(REG_FIFO_COUNTH, &mut count_bytes)?;
        let count = u16::from_be_bytes(count_bytes) as usize;
        if count > FIFO_CAPACITY_BYTES {
            self.status = InputStatus::FifoOverrun;
            return Err(DriverFault::InvalidFifoCount);
        }
        if count < FIFO_PACKET_BYTES {
            return Ok(None);
        }
        let mut packet = [0u8; FIFO_PACKET_BYTES];
        self.transport.read_registers(REG_FIFO_R_W, &mut packet)?;
        Ok(Some(decode_fifo_packet(&packet)?))
    }
    /// Read FIFO count and return one complete six-axis packet when available.
    pub fn read_fifo_packet(&mut self) -> Result<Option<([i16; 3], [i16; 3])>, DriverFault> {
        self.next_fifo_packet()
    }
    fn read_sample(&mut self) -> SampleRead<ImuSample> {
        if !self.initialized {
            self.status = InputStatus::Missing;
            return SampleRead::Unavailable(self.status);
        }
        let packet = match self.next_fifo_packet() {
            Ok(Some(packet)) => packet,
            Ok(None) => {
                self.status = InputStatus::Missing;
                return SampleRead::Unavailable(self.status);
            }
            Err(DriverFault::FifoOverflow | DriverFault::InvalidFifoCount) => {
                self.status = InputStatus::FifoOverrun;
                return SampleRead::Unavailable(self.status);
            }
            Err(DriverFault::WrongDevice) => {
                self.status = InputStatus::DeviceFault;
                return SampleRead::Unavailable(self.status);
            }
            Err(DriverFault::InvalidClock) => {
                self.status = InputStatus::DeviceFault;
                return SampleRead::Unavailable(self.status);
            }
            Err(_) => {
                self.status = InputStatus::TransportFault;
                return SampleRead::Unavailable(self.status);
            }
        };
        let (acceleration_counts, angular_rate_counts) = packet;
        let timestamp = match self.clock_micros() {
            Ok(value) => value,
            Err(_) => {
                self.status = InputStatus::DeviceFault;
                return SampleRead::Unavailable(self.status);
            }
        };
        if self.last_timestamp_us.is_some_and(|last| timestamp <= last) {
            self.status = InputStatus::Stale;
            return SampleRead::Unavailable(self.status);
        }
        let Some(next_sequence) = self.sequence.checked_add(1) else {
            self.status = InputStatus::DeviceFault;
            return SampleRead::Unavailable(self.status);
        };
        self.sequence = next_sequence;
        self.last_timestamp_us = Some(timestamp);
        self.status = InputStatus::Valid;
        SampleRead::Sample(ImuSample {
            metadata: SampleMetadata {
                timestamp: TimestampMicros(timestamp),
                sequence: SequenceNumber(next_sequence),
                status: self.status,
            },
            acceleration_counts,
            angular_rate_counts,
            configuration_id: self.configuration.configuration_id,
        })
    }
}
impl<T: RegisterIo, C: MonotonicClock> ImuPort for Driver<T, C> {
    fn status(&self) -> InputStatus {
        self.status
    }
    fn read(&mut self) -> SampleRead<ImuSample> {
        self.read_sample()
    }
}

#[cfg(test)]
extern crate std;
#[cfg(test)]
mod tests {
    use super::*;
    use core::cell::Cell;

    struct MockIo {
        registers: [u8; 256],
        fifo_packet: [u8; FIFO_PACKET_BYTES],
        fifo_count: u16,
        interrupt_status: u8,
    }
    impl MockIo {
        fn new() -> Self {
            let mut registers = [0u8; 256];
            registers[REG_WHO_AM_I as usize] = WHO_AM_I;
            Self {
                registers,
                fifo_packet: [0; FIFO_PACKET_BYTES],
                fifo_count: 0,
                interrupt_status: 0,
            }
        }
        fn push_fifo_packet(&mut self, packet: [u8; FIFO_PACKET_BYTES]) {
            self.fifo_packet = packet;
            self.fifo_count = FIFO_PACKET_BYTES as u16;
        }
    }
    impl RegisterIo for MockIo {
        fn read_registers(&mut self, register: u8, output: &mut [u8]) -> Result<(), DriverFault> {
            match register {
                REG_INT_STATUS if output.len() == 1 => {
                    output[0] = self.interrupt_status;
                    self.interrupt_status = 0;
                    Ok(())
                }
                REG_FIFO_COUNTH if output.len() == 2 => {
                    output.copy_from_slice(&self.fifo_count.to_be_bytes());
                    Ok(())
                }
                REG_FIFO_R_W if output.len() == FIFO_PACKET_BYTES => {
                    output.copy_from_slice(&self.fifo_packet);
                    self.fifo_count = self.fifo_count.saturating_sub(FIFO_PACKET_BYTES as u16);
                    Ok(())
                }
                _ => {
                    let start = register as usize;
                    let end = start
                        .checked_add(output.len())
                        .ok_or(DriverFault::TransferTooLarge)?;
                    if end > self.registers.len() {
                        return Err(DriverFault::TransferTooLarge);
                    }
                    output.copy_from_slice(&self.registers[start..end]);
                    Ok(())
                }
            }
        }
        fn write_register(&mut self, register: u8, value: u8) -> Result<(), DriverFault> {
            self.registers[register as usize] = value;
            if register == REG_USER_CTRL && value & USER_CTRL_FIFO_RESET != 0 {
                self.fifo_count = 0;
            }
            Ok(())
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
    }
    impl MonotonicClock for MockClock {
        fn now_ticks(&self) -> u64 {
            self.ticks.get()
        }
        fn frequency_hz(&self) -> u32 {
            1_000_000
        }
    }

    fn configuration() -> Configuration {
        Configuration {
            accel_range: AccelRange::G4,
            gyro_range: GyroRange::Dps500,
            dlpf: Dlpf::Hz44,
            sample_rate_divider: 4,
            configuration_id: 99,
        }
    }

    fn packet() -> [u8; FIFO_PACKET_BYTES] {
        [
            0x80, 0x00, 0x7f, 0xff, 0xff, 0xff, 0x00, 0x01, 0xff, 0xfe, 0x12, 0x34,
        ]
    }

    #[test]
    fn exact_mpu6050_ranges_and_register_bits_are_distinct() {
        assert_eq!(AccelRange::G2.sensitivity_lsb_per_g(), 16_384);
        assert_eq!(AccelRange::G4.sensitivity_lsb_per_g(), 8_192);
        assert_eq!(AccelRange::G8.sensitivity_lsb_per_g(), 4_096);
        assert_eq!(AccelRange::G16.sensitivity_lsb_per_g(), 2_048);
        assert_eq!(GyroRange::Dps250.register_bits(), 0);
        assert_eq!(GyroRange::Dps500.register_bits(), 1);
        assert_eq!(GyroRange::Dps1000.register_bits(), 2);
        assert_eq!(GyroRange::Dps2000.register_bits(), 3);
        assert_eq!(GyroRange::Dps250.sensitivity_lsb_per_dps_x10(), 1_310);
        assert_eq!(GyroRange::Dps500.sensitivity_lsb_per_dps_x10(), 655);
        assert_eq!(GyroRange::Dps1000.sensitivity_lsb_per_dps_x10(), 328);
        assert_eq!(GyroRange::Dps2000.sensitivity_lsb_per_dps_x10(), 164);
    }

    #[test]
    fn output_and_fifo_frames_use_big_endian_signed_words() {
        let output = [
            0x80, 0x00, 0x7f, 0xff, 0xff, 0xff, 0, 0, 0x00, 0x01, 0xff, 0xfe, 0x12, 0x34,
        ];
        assert_eq!(
            decode_output_frame(&output),
            Ok(([-32768, 32767, -1], [1, -2, 0x1234]))
        );
        assert_eq!(
            decode_fifo_packet(&packet()),
            Ok(([-32768, 32767, -1], [1, -2, 0x1234]))
        );
    }

    #[test]
    fn frame_length_is_fail_closed() {
        assert_eq!(
            decode_output_frame(&[0; 13]),
            Err(DriverFault::TransferTooLarge)
        );
        assert_eq!(
            decode_fifo_packet(&[0; 11]),
            Err(DriverFault::TransferTooLarge)
        );
    }

    #[test]
    fn initialization_checks_identity_and_defers_configuration_until_startup_guard() {
        let mut io = MockIo::new();
        io.registers[REG_WHO_AM_I as usize] = 0x70;
        let mut wrong = Driver::new(io, MockClock::new(), configuration());
        assert_eq!(wrong.initialize(), Err(DriverFault::WrongDevice));

        let mut driver = Driver::new(MockIo::new(), MockClock::new(), configuration());
        assert_eq!(driver.initialize(), Ok(()));
        assert!(!driver.configured);
        assert_eq!(driver.read(), SampleRead::Unavailable(InputStatus::Missing));
        driver.clock.ticks.set(STARTUP_GUARD_US);
        assert_eq!(driver.ensure_configured(), Ok(true));
        assert_eq!(
            driver.transport.registers[REG_ACCEL_CONFIG as usize],
            1 << 3
        );
        assert_eq!(driver.transport.registers[REG_GYRO_CONFIG as usize], 1 << 3);
        assert_eq!(
            driver.transport.registers[REG_FIFO_EN as usize],
            FIFO_ENABLE_ACCEL_AND_GYRO
        );
    }

    #[test]
    fn fifo_sample_preserves_raw_counts_timestamp_sequence_and_configuration() {
        let mut driver = Driver::new(MockIo::new(), MockClock::new(), configuration());
        driver.initialize().unwrap();
        driver.clock.ticks.set(STARTUP_GUARD_US);
        assert_eq!(driver.ensure_configured(), Ok(true));
        driver.transport.push_fifo_packet(packet());

        let SampleRead::Sample(sample) = driver.read() else {
            panic!("expected FIFO sample");
        };
        assert_eq!(sample.acceleration_counts, [-32768, 32767, -1]);
        assert_eq!(sample.angular_rate_counts, [1, -2, 0x1234]);
        assert_eq!(sample.metadata.timestamp, TimestampMicros(STARTUP_GUARD_US));
        assert_eq!(sample.metadata.sequence, SequenceNumber(1));
        assert_eq!(sample.configuration_id, 99);

        driver.transport.push_fifo_packet(packet());
        assert_eq!(driver.read(), SampleRead::Unavailable(InputStatus::Stale));
        assert_eq!(driver.status(), InputStatus::Stale);
    }

    #[test]
    fn fifo_overflow_and_impossible_count_fail_closed() {
        let mut driver = Driver::new(MockIo::new(), MockClock::new(), configuration());
        driver.initialize().unwrap();
        driver.clock.ticks.set(STARTUP_GUARD_US);
        driver.ensure_configured().unwrap();
        driver.transport.interrupt_status = INT_FIFO_OVERFLOW;
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::FifoOverrun)
        );

        driver.transport.interrupt_status = 0;
        driver.transport.fifo_count = (FIFO_CAPACITY_BYTES + 1) as u16;
        assert_eq!(
            driver.read_fifo_packet(),
            Err(DriverFault::InvalidFifoCount)
        );
    }

    #[test]
    fn i2c_transport_rejects_non_mpu_addresses_and_unbounded_rates() {
        let bounds = OperationBounds::new(OUTPUT_FRAME_BYTES, 1_000).unwrap();
        assert!(
            I2cTransport::new((), I2cAddress::seven_bit(0x68).unwrap(), 400_000, bounds,).is_ok()
        );
        assert_eq!(
            I2cTransport::new((), I2cAddress::seven_bit(0x70).unwrap(), 100_000, bounds).err(),
            Some(DriverFault::InvalidConfiguration),
        );
        assert_eq!(
            I2cTransport::new((), I2cAddress::seven_bit(0x68).unwrap(), 400_001, bounds).err(),
            Some(DriverFault::InvalidConfiguration),
        );
    }
}
