#![no_std]
//! ST LSM6DSOX register contract and raw-frame decoder.
//!
//! Datasheet: DS12814, revision 4:
//! https://www.st.com/resource/en/datasheet/lsm6dsox.pdf
//! LSM6DSOX supports I2C/SPI/I3C, tagged 7-byte FIFO words, independent
//! accelerometer/gyro batching rates, and a 3 KiB FIFO (up to 9 KiB when the
//! documented compression path is enabled). This crate preserves those
//! distinctions and does not claim physical board support.

use helmet_core::InputStatus;
use helmet_hal::{ImuSample, SampleMetadata};

/// Datasheet identifier implemented by this register contract.
pub const DATASHEET_REVISION: &str = "DS12814 Rev 4 (2024-06-04)";
/// WHO_AM_I register.
pub const REG_WHO_AM_I: u8 = 0x0F;
/// LSM6DSOX WHO_AM_I value.
pub const WHO_AM_I: u8 = 0x6C;
/// Accelerometer configuration register.
pub const REG_CTRL1_XL: u8 = 0x10;
/// Gyroscope configuration register.
pub const REG_CTRL2_G: u8 = 0x11;
/// Common control register (BDU and auto-increment).
pub const REG_CTRL3_C: u8 = 0x12;
/// FIFO watermark low byte.
pub const REG_FIFO_CTRL1: u8 = 0x07;
/// FIFO batching rates.
pub const REG_FIFO_CTRL3: u8 = 0x09;
/// FIFO mode selection.
pub const REG_FIFO_CTRL4: u8 = 0x0A;
/// FIFO status low byte.
pub const REG_FIFO_STATUS1: u8 = 0x3A;
/// FIFO status high byte.
pub const REG_FIFO_STATUS2: u8 = 0x3B;
/// Accelerometer and gyroscope data-ready status register.
pub const REG_STATUS: u8 = 0x1E;
/// Common interrupt source register.
pub const REG_ALL_INT_SRC: u8 = 0x1A;
/// First gyro output register.
pub const REG_OUTX_L_G: u8 = 0x22;
/// First accelerometer output register.
pub const REG_OUTX_L_A: u8 = 0x28;
/// Nominal uncompressed FIFO capacity in bytes.
pub const FIFO_CAPACITY_BYTES: usize = 3_072;
/// Maximum documented FIFO capacity with compression enabled.
pub const FIFO_COMPRESSED_CAPACITY_BYTES: usize = 9_216;
/// One tagged FIFO word: one tag byte and six payload bytes.
pub const FIFO_WORD_BYTES: usize = 7;

/// Host interface supported by the LSM6DSOX primary interface.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Interface {
    /// I2C primary interface.
    I2c,
    /// SPI primary interface.
    Spi,
    /// MIPI I3C private-transfer interface.
    I3c,
}

/// Interfaces supported by the LSM6DSOX primary sensor connection.
pub const SUPPORTED_INTERFACES: [Interface; 3] = [Interface::I2c, Interface::Spi, Interface::I3c];

/// LSM6DSOX accelerometer full-scale selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AccelRange {
    /// ±2 g.
    G2,
    /// ±4 g.
    G4,
    /// ±8 g.
    G8,
    /// ±16 g.
    G16,
}

impl AccelRange {
    /// Full-scale range in g.
    pub const fn full_scale_g(self) -> u8 {
        match self {
            Self::G2 => 2,
            Self::G4 => 4,
            Self::G8 => 8,
            Self::G16 => 16,
        }
    }

    /// CTRL1_XL FS[1:0]_XL encoding with XL_FS_MODE=0.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::G2 => 0b00,
            Self::G16 => 0b01,
            Self::G4 => 0b10,
            Self::G8 => 0b11,
        }
    }
}

/// LSM6DSOX gyroscope full-scale selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum GyroRange {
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
}

impl GyroRange {
    /// Full-scale range in degrees per second.
    pub const fn full_scale_dps(self) -> u16 {
        match self {
            Self::Dps125 => 125,
            Self::Dps250 => 250,
            Self::Dps500 => 500,
            Self::Dps1000 => 1_000,
            Self::Dps2000 => 2_000,
        }
    }

    /// CTRL2_G FS[1:0]_G and FS_125 encoding.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Dps125 => 0b10,
            Self::Dps250 => 0b00,
            Self::Dps500 => 0b01 << 2,
            Self::Dps1000 => 0b10 << 2,
            Self::Dps2000 => 0b11 << 2,
        }
    }
}

/// LSM6DSOX output/batch data rates.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Odr {
    /// 12.5 Hz.
    Hz12_5,
    /// 26 Hz.
    Hz26,
    /// 52 Hz.
    Hz52,
    /// 104 Hz.
    Hz104,
    /// 208 Hz.
    Hz208,
    /// 416 Hz.
    Hz416,
    /// 833 Hz.
    Hz833,
    /// 1660 Hz.
    Hz1660,
    /// 3330 Hz.
    Hz3330,
    /// 6660 Hz.
    Hz6660,
}

impl Odr {
    /// CTRL1_XL/CTRL2_G ODR field encoding.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Hz12_5 => 1,
            Self::Hz26 => 2,
            Self::Hz52 => 3,
            Self::Hz104 => 4,
            Self::Hz208 => 5,
            Self::Hz416 => 6,
            Self::Hz833 => 7,
            Self::Hz1660 => 8,
            Self::Hz3330 => 9,
            Self::Hz6660 => 10,
        }
    }
}

/// LSM6DSOX FIFO operating mode from FIFO_CTRL4.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FifoMode {
    /// FIFO disabled and empty.
    Bypass,
    /// Stop collecting when FIFO is full.
    Fifo,
    /// Continuous mode; oldest words are overwritten when full.
    Continuous,
    /// Continuous-to-FIFO trigger mode.
    ContinuousToFifo,
    /// Bypass-to-continuous trigger mode.
    BypassToContinuous,
    /// Bypass-to-FIFO trigger mode.
    BypassToFifo,
}

impl FifoMode {
    /// FIFO_MODE[2:0] register encoding.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Bypass => 0b000,
            Self::Fifo => 0b001,
            Self::ContinuousToFifo => 0b011,
            Self::BypassToContinuous => 0b100,
            Self::Continuous => 0b110,
            Self::BypassToFifo => 0b111,
        }
    }
}

/// Independent accelerometer and gyro configuration plus batching rates.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Configuration {
    /// Accelerometer range.
    pub accel_range: AccelRange,
    /// Gyroscope range.
    pub gyro_range: GyroRange,
    /// Accelerometer ODR/batch rate.
    pub accel_odr: Odr,
    /// Gyroscope ODR/batch rate.
    pub gyro_odr: Odr,
    /// FIFO mode.
    pub fifo_mode: FifoMode,
    /// Stable profile-assigned configuration identity.
    pub configuration_id: u32,
}

impl Configuration {
    /// CTRL1_XL value for the selected accelerometer ODR and range.
    pub const fn ctrl1_xl_register(self) -> u8 {
        (self.accel_odr.register_bits() << 4) | (self.accel_range.register_bits() << 2)
    }

    /// CTRL2_G value for the selected gyroscope ODR and range.
    pub const fn ctrl2_g_register(self) -> u8 {
        (self.gyro_odr.register_bits() << 4) | self.gyro_range.register_bits()
    }

    /// FIFO_CTRL3 value preserving independent accelerometer and gyro batch rates.
    pub const fn fifo_ctrl3_register(self) -> u8 {
        (self.gyro_odr.register_bits() << 4) | self.accel_odr.register_bits()
    }

    /// FIFO_CTRL4 value for the selected FIFO operating mode.
    pub const fn fifo_ctrl4_register(self) -> u8 {
        self.fifo_mode.register_bits()
    }
}

/// Tagged FIFO word. The tag is retained; no sensor identity is guessed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FifoWord {
    /// Raw FIFO tag byte.
    pub tag: u8,
    /// Six raw payload bytes exactly as read from the FIFO.
    pub payload: [u8; 6],
}

/// Decode one LSM6DSOX tagged FIFO word.
pub fn decode_fifo_word(bytes: &[u8]) -> Option<FifoWord> {
    if bytes.len() != FIFO_WORD_BYTES {
        return None;
    }
    Some(FifoWord {
        tag: bytes[0],
        payload: [bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], bytes[6]],
    })
}

/// Explicit driver fault classification; faults never become valid samples.
pub const fn classify_status(
    data_ready: bool,
    fifo_overrun: bool,
    device_fault: bool,
) -> InputStatus {
    if device_fault {
        InputStatus::DeviceFault
    } else if fifo_overrun {
        InputStatus::FifoOverrun
    } else if data_ready {
        InputStatus::Valid
    } else {
        InputStatus::Missing
    }
}

/// Error returned when the fixed output-register frame is malformed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FrameError {
    /// A frame must contain exactly six little-endian signed 16-bit axes.
    InvalidLength,
}

/// Decode the contiguous OUTX_L_G..OUTZ_H_A register frame into raw counts.
///
/// The first six bytes are gyro X/Y/Z and the next six are accel X/Y/Z.
/// No scaling, interpolation, or mounting transform is applied.
pub fn decode_output_registers(
    metadata: SampleMetadata,
    configuration_id: u32,
    bytes: &[u8],
) -> Result<ImuSample, FrameError> {
    if bytes.len() != 12 {
        return Err(FrameError::InvalidLength);
    }
    let word = |offset: usize| i16::from_le_bytes([bytes[offset], bytes[offset + 1]]);
    Ok(ImuSample {
        metadata,
        acceleration_counts: [word(6), word(8), word(10)],
        angular_rate_counts: [word(0), word(2), word(4)],
        configuration_id,
    })
}

/// Register transport implemented by a bounded platform adapter.
///
/// Implementations may use the HAL I2C, SPI, or I3C bus. Every call must finish
/// within `timeout_us`; a timeout or transport failure must be returned.
pub trait RegisterIo {
    /// Platform-specific transport error.
    type Error;

    /// Read a contiguous register range.
    fn read_registers(
        &mut self,
        register: u8,
        output: &mut [u8],
        timeout_us: u32,
    ) -> Result<(), Self::Error>;

    /// Write a contiguous register range.
    fn write_registers(
        &mut self,
        register: u8,
        bytes: &[u8],
        timeout_us: u32,
    ) -> Result<(), Self::Error>;

    /// Wait for a bounded device initialization interval.
    fn delay_us(&mut self, delay_us: u32);
}

/// Device initialization or transport failure.
#[derive(Debug, Eq, PartialEq)]
pub enum DriverError<E> {
    /// Underlying bounded register transaction failed.
    Transport(E),
    /// The observed WHO_AM_I value did not identify an LSM6DSOX.
    WrongDevice(u8),
    /// Software reset did not complete before the deadline.
    ResetTimeout,
}

/// Interrupt source registers retained exactly as reported by the sensor.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct InterruptStatus {
    /// ALL_INT_SRC, WAKE_UP_SRC, TAP_SRC, and D6D_SRC in register order.
    pub registers: [u8; 4],
}

/// LSM6DSOX driver over a platform-provided bounded register transport and clock.
pub struct Driver<B, C> {
    bus: B,
    clock: C,
    configuration: Configuration,
    sequence: u64,
    status: InputStatus,
}

impl<B, C> Driver<B, C>
where
    B: RegisterIo,
    C: helmet_hal::peripherals::MonotonicClock,
{
    /// Construct a driver; call `initialize` before using its IMU port.
    pub const fn new(bus: B, clock: C, configuration: Configuration) -> Self {
        Self {
            bus,
            clock,
            configuration,
            sequence: 0,
            status: InputStatus::Missing,
        }
    }

    /// Reset and configure the LSM6DSOX, including independent FIFO batch rates.
    pub fn initialize(&mut self) -> Result<(), DriverError<B::Error>> {
        const TIMEOUT_US: u32 = 20_000;
        let mut identity = [0u8; 1];
        self.bus
            .read_registers(REG_WHO_AM_I, &mut identity, TIMEOUT_US)
            .map_err(DriverError::Transport)?;
        if identity[0] != WHO_AM_I {
            return Err(DriverError::WrongDevice(identity[0]));
        }

        self.write_byte(REG_CTRL3_C, 0x01)?;
        let mut reset_complete = false;
        for _ in 0..20 {
            let mut control = [0u8; 1];
            self.bus
                .read_registers(REG_CTRL3_C, &mut control, TIMEOUT_US)
                .map_err(DriverError::Transport)?;
            if control[0] & 0x01 == 0 {
                reset_complete = true;
                break;
            }
            self.bus.delay_us(1_000);
        }
        if !reset_complete {
            return Err(DriverError::ResetTimeout);
        }

        // BDU=1 and IF_INC=1; reserved bits remain zero.
        self.write_byte(REG_CTRL3_C, 0x44)?;
        self.write_byte(REG_CTRL1_XL, self.configuration.ctrl1_xl_register())?;
        self.write_byte(REG_CTRL2_G, self.configuration.ctrl2_g_register())?;
        self.write_byte(REG_FIFO_CTRL1, 0)?;
        self.write_byte(REG_FIFO_CTRL3, self.configuration.fifo_ctrl3_register())?;
        self.write_byte(REG_FIFO_CTRL4, self.configuration.fifo_ctrl4_register())?;
        self.status = InputStatus::Valid;
        Ok(())
    }

    /// Read and preserve the four primary interrupt-source registers.
    pub fn read_interrupt_status(&mut self) -> Result<InterruptStatus, DriverError<B::Error>> {
        let mut registers = [0u8; 4];
        self.bus
            .read_registers(REG_ALL_INT_SRC, &mut registers, 20_000)
            .map_err(DriverError::Transport)?;
        Ok(InterruptStatus { registers })
    }

    fn write_byte(&mut self, register: u8, value: u8) -> Result<(), DriverError<B::Error>> {
        self.bus
            .write_registers(register, &[value], 20_000)
            .map_err(DriverError::Transport)
    }

    fn timestamp(&self) -> Option<helmet_core::TimestampMicros> {
        let frequency = self.clock.frequency_hz();
        if frequency == 0 {
            return None;
        }
        let micros = (self.clock.now_ticks() as u128 * 1_000_000u128) / frequency as u128;
        u64::try_from(micros).ok().map(helmet_core::TimestampMicros)
    }
}

impl<B, C> helmet_hal::ImuPort for Driver<B, C>
where
    B: RegisterIo,
    C: helmet_hal::peripherals::MonotonicClock,
{
    fn status(&self) -> InputStatus {
        self.status
    }

    fn read(&mut self) -> helmet_hal::SampleRead<ImuSample> {
        if self.status != InputStatus::Valid {
            return helmet_hal::SampleRead::Unavailable(self.status);
        }

        let mut fifo_status = [0u8; 1];
        if self
            .bus
            .read_registers(REG_FIFO_STATUS2, &mut fifo_status, 20_000)
            .is_err()
        {
            self.status = InputStatus::TransportFault;
            return helmet_hal::SampleRead::Unavailable(self.status);
        }
        if fifo_status[0] & (1 << 6) != 0 {
            self.status = InputStatus::FifoOverrun;
            return helmet_hal::SampleRead::Unavailable(self.status);
        }

        let mut status_register = [0u8; 1];
        if self
            .bus
            .read_registers(REG_STATUS, &mut status_register, 20_000)
            .is_err()
        {
            self.status = InputStatus::TransportFault;
            return helmet_hal::SampleRead::Unavailable(self.status);
        }
        if status_register[0] & 0x03 != 0x03 {
            self.status = InputStatus::Missing;
            return helmet_hal::SampleRead::Unavailable(self.status);
        }

        let mut frame = [0u8; 12];
        if self
            .bus
            .read_registers(REG_OUTX_L_G, &mut frame, 20_000)
            .is_err()
        {
            self.status = InputStatus::TransportFault;
            return helmet_hal::SampleRead::Unavailable(self.status);
        }
        let Some(timestamp) = self.timestamp() else {
            self.status = InputStatus::DeviceFault;
            return helmet_hal::SampleRead::Unavailable(self.status);
        };
        let Some(sequence) = self.sequence.checked_add(1) else {
            self.status = InputStatus::DeviceFault;
            return helmet_hal::SampleRead::Unavailable(self.status);
        };
        self.sequence = sequence;
        self.status = InputStatus::Valid;
        let metadata = SampleMetadata {
            timestamp,
            sequence: helmet_core::SequenceNumber(sequence),
            status: InputStatus::Valid,
        };
        match decode_output_registers(metadata, self.configuration.configuration_id, &frame) {
            Ok(sample) => helmet_hal::SampleRead::Sample(sample),
            Err(_) => {
                self.status = InputStatus::Invalid;
                helmet_hal::SampleRead::Unavailable(self.status)
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use helmet_core::{SequenceNumber, TimestampMicros};

    fn metadata() -> SampleMetadata {
        SampleMetadata {
            timestamp: TimestampMicros(100),
            sequence: SequenceNumber(1),
            status: InputStatus::Valid,
        }
    }

    #[test]
    fn lsm6dsox_range_odr_and_fifo_contract_is_distinct() {
        assert_eq!(SUPPORTED_INTERFACES.len(), 3);
        assert_eq!(AccelRange::G16.full_scale_g(), 16);
        assert_eq!(AccelRange::G16.register_bits(), 0b01);
        assert_eq!(GyroRange::Dps125.full_scale_dps(), 125);
        assert_eq!(GyroRange::Dps125.register_bits(), 0b10);
        assert_eq!(GyroRange::Dps2000.register_bits(), 0b11 << 2);
        assert_eq!(Odr::Hz12_5.register_bits(), 1);
        assert_eq!(Odr::Hz6660.register_bits(), 10);
        assert_eq!(FifoMode::Continuous.register_bits(), 0b110);
        assert_eq!(FIFO_WORD_BYTES, 7);
        assert_eq!(FIFO_CAPACITY_BYTES, 3_072);
        assert_eq!(FIFO_COMPRESSED_CAPACITY_BYTES, 9_216);
        let config = Configuration {
            accel_range: AccelRange::G4,
            gyro_range: GyroRange::Dps500,
            accel_odr: Odr::Hz208,
            gyro_odr: Odr::Hz104,
            fifo_mode: FifoMode::Continuous,
            configuration_id: 9,
        };
        assert_eq!(config.ctrl1_xl_register(), 0x58);
        assert_eq!(config.ctrl2_g_register(), 0x44);
        assert_eq!(config.fifo_ctrl3_register(), 0x45);
        assert_eq!(config.fifo_ctrl4_register(), 0b110);
    }

    #[test]
    fn raw_register_order_is_gyro_then_accel_and_never_scaled() {
        let bytes = [1, 0, 2, 0, 3, 0, 4, 0, 5, 0, 6, 0];
        let sample = decode_output_registers(metadata(), 88, &bytes).expect("valid frame");
        assert_eq!(sample.angular_rate_counts, [1, 2, 3]);
        assert_eq!(sample.acceleration_counts, [4, 5, 6]);
        assert_eq!(sample.configuration_id, 88);
    }

    #[test]
    fn tagged_fifo_payload_is_preserved_without_guessing_sensor_type() {
        let word = decode_fifo_word(&[0x2A, 1, 2, 3, 4, 5, 6]).expect("valid FIFO word");
        assert_eq!(word.tag, 0x2A);
        assert_eq!(word.payload, [1, 2, 3, 4, 5, 6]);
        assert_eq!(decode_fifo_word(&[0; 6]), None);
    }

    #[test]
    fn missing_overrun_and_device_fault_are_not_valid_samples() {
        assert_eq!(classify_status(false, false, false), InputStatus::Missing);
        assert_eq!(classify_status(true, true, false), InputStatus::FifoOverrun);
        assert_eq!(classify_status(true, false, true), InputStatus::DeviceFault);
    }

    #[test]
    fn malformed_frames_fail_closed() {
        assert_eq!(
            decode_output_registers(metadata(), 1, &[0; 11]),
            Err(FrameError::InvalidLength)
        );
    }

    struct MockBus {
        fifo_status: u8,
        status: u8,
        frame: [u8; 12],
    }

    impl RegisterIo for MockBus {
        type Error = ();

        fn read_registers(
            &mut self,
            register: u8,
            output: &mut [u8],
            _timeout_us: u32,
        ) -> Result<(), Self::Error> {
            output.fill(0);
            match register {
                REG_WHO_AM_I => output[0] = WHO_AM_I,
                REG_CTRL3_C => output[0] = 0,
                REG_FIFO_STATUS2 => output[0] = self.fifo_status,
                REG_STATUS => output[0] = self.status,
                REG_OUTX_L_G => output.copy_from_slice(&self.frame),
                _ => {}
            }
            Ok(())
        }

        fn write_registers(
            &mut self,
            _register: u8,
            _bytes: &[u8],
            _timeout_us: u32,
        ) -> Result<(), Self::Error> {
            Ok(())
        }

        fn delay_us(&mut self, _delay_us: u32) {}
    }

    struct MockClock;

    impl helmet_hal::peripherals::MonotonicClock for MockClock {
        fn now_ticks(&self) -> u64 {
            2_000
        }
        fn frequency_hz(&self) -> u32 {
            1_000_000
        }
    }

    fn driver(bus: MockBus) -> Driver<MockBus, MockClock> {
        let config = Configuration {
            accel_range: AccelRange::G4,
            gyro_range: GyroRange::Dps500,
            accel_odr: Odr::Hz208,
            gyro_odr: Odr::Hz104,
            fifo_mode: FifoMode::Continuous,
            configuration_id: 27,
        };
        let mut driver = Driver::new(bus, MockClock, config);
        driver.initialize().expect("initialization succeeds");
        driver
    }

    #[test]
    fn driver_initializes_and_implements_the_shared_imu_port() {
        let bus = MockBus {
            fifo_status: 0,
            status: 0x03,
            frame: [1, 0, 2, 0, 3, 0, 4, 0, 5, 0, 6, 0],
        };
        let mut driver = driver(bus);
        match helmet_hal::ImuPort::read(&mut driver) {
            helmet_hal::SampleRead::Sample(sample) => {
                assert_eq!(sample.angular_rate_counts, [1, 2, 3]);
                assert_eq!(sample.acceleration_counts, [4, 5, 6]);
                assert_eq!(sample.configuration_id, 27);
                assert_eq!(sample.metadata.timestamp, TimestampMicros(2_000));
                assert_eq!(sample.metadata.sequence, SequenceNumber(1));
            }
            helmet_hal::SampleRead::Unavailable(status) => panic!("unexpected status: {status:?}"),
        }
    }

    #[test]
    fn driver_reports_fifo_overrun_as_a_fault() {
        let bus = MockBus {
            fifo_status: 1 << 6,
            status: 0x03,
            frame: [0; 12],
        };
        let mut driver = driver(bus);
        assert_eq!(
            helmet_hal::ImuPort::read(&mut driver),
            helmet_hal::SampleRead::Unavailable(InputStatus::FifoOverrun)
        );
    }
}
