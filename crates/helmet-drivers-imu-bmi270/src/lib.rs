#![no_std]
//! Bosch BMI270 register contract and raw-frame decoder.
//!
//! Datasheet: BST-BMI270-DS000, revision 08:
//! https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmi270-ds000.PDF
//! The BMI270 has a 2 KiB FIFO, 16-bit accel/gyro outputs, separate accel and
//! gyro ODR domains, and requires its vendor configuration image after reset.
//! This crate does not embed or invent that image and does not claim physical
//! initialization or target-board support.

use helmet_core::InputStatus;
use helmet_hal::{ImuSample, SampleMetadata};

/// Datasheet identifier implemented by this register contract.
pub const DATASHEET_REVISION: &str = "BST-BMI270-DS000-08";
/// Bosch BMI270 chip ID register.
pub const REG_CHIP_ID: u8 = 0x00;
/// Bosch BMI270 chip ID value.
pub const CHIP_ID: u8 = 0x24;
/// Accelerometer configuration register.
pub const REG_ACC_CONF: u8 = 0x40;
/// Accelerometer range register.
pub const REG_ACC_RANGE: u8 = 0x41;
/// Gyroscope configuration register.
pub const REG_GYR_CONF: u8 = 0x42;
/// Gyroscope range register.
pub const REG_GYR_RANGE: u8 = 0x43;
/// FIFO configuration register 0.
pub const REG_FIFO_CONFIG_0: u8 = 0x48;
/// FIFO configuration register 1.
pub const REG_FIFO_CONFIG_1: u8 = 0x49;
/// FIFO watermark low byte.
pub const REG_FIFO_WTM_0: u8 = 0x46;
/// FIFO watermark high bits.
pub const REG_FIFO_WTM_1: u8 = 0x47;
/// FIFO data register.
pub const REG_FIFO_DATA: u8 = 0x26;
/// BMI270 power-control register.
pub const REG_PWR_CTRL: u8 = 0x7D;
/// BMI270 status register (data-ready flags).
pub const REG_STATUS: u8 = 0x03;
/// BMI270 error register (fatal, internal, FIFO and auxiliary faults).
pub const REG_ERR: u8 = 0x02;
/// First gyro/accel data register.
pub const REG_GYR_DATA_X_L: u8 = 0x0C;
/// First accel data register.
pub const REG_ACC_DATA_X_L: u8 = 0x12;
/// Physical FIFO capacity in bytes.
pub const FIFO_CAPACITY_BYTES: usize = 2_048;
/// Required BMI270 configuration image size in bytes.
pub const CONFIG_IMAGE_BYTES: usize = 8_192;

/// Host interface supported by the BMI270 primary interface.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Interface {
    /// I2C primary interface.
    I2c,
    /// SPI primary interface.
    Spi,
}

/// Interfaces supported by the BMI270 primary sensor connection.
pub const SUPPORTED_INTERFACES: [Interface; 2] = [Interface::I2c, Interface::Spi];

/// BMI270 accelerometer full-scale selection.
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

    /// ACC_RANGE register encoding.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::G2 => 0,
            Self::G4 => 1,
            Self::G8 => 2,
            Self::G16 => 3,
        }
    }

    /// Nominal raw counts per g for the 16-bit output.
    pub const fn counts_per_g(self) -> u16 {
        match self {
            Self::G2 => 16_384,
            Self::G4 => 8_192,
            Self::G8 => 4_096,
            Self::G16 => 2_048,
        }
    }
}

/// BMI270 gyroscope full-scale selection.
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

    /// GYR_RANGE register encoding.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Dps2000 => 0,
            Self::Dps1000 => 1,
            Self::Dps500 => 2,
            Self::Dps250 => 3,
            Self::Dps125 => 4,
        }
    }
}

/// BMI270 accelerometer output data rate. This domain differs from gyro ODR.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AccelOdr {
    /// 0.78 Hz.
    Hz0_78,
    /// 1.56 Hz.
    Hz1_56,
    /// 3.12 Hz.
    Hz3_12,
    /// 6.25 Hz.
    Hz6_25,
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
    /// 400 Hz.
    Hz400,
    /// 800 Hz.
    Hz800,
    /// 1600 Hz.
    Hz1600,
}

impl AccelOdr {
    /// ACC_CONF ODR field encoding.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Hz0_78 => 1,
            Self::Hz1_56 => 2,
            Self::Hz3_12 => 3,
            Self::Hz6_25 => 4,
            Self::Hz12_5 => 5,
            Self::Hz25 => 6,
            Self::Hz50 => 7,
            Self::Hz100 => 8,
            Self::Hz200 => 9,
            Self::Hz400 => 10,
            Self::Hz800 => 11,
            Self::Hz1600 => 12,
        }
    }
}

/// BMI270 gyroscope output data rate. Its minimum is 25 Hz.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum GyroOdr {
    /// 25 Hz.
    Hz25,
    /// 50 Hz.
    Hz50,
    /// 100 Hz.
    Hz100,
    /// 200 Hz.
    Hz200,
    /// 400 Hz.
    Hz400,
    /// 800 Hz.
    Hz800,
    /// 1600 Hz.
    Hz1600,
    /// 3200 Hz.
    Hz3200,
    /// 6400 Hz.
    Hz6400,
}

impl GyroOdr {
    /// GYR_CONF ODR field encoding.
    pub const fn register_bits(self) -> u8 {
        match self {
            Self::Hz25 => 6,
            Self::Hz50 => 7,
            Self::Hz100 => 8,
            Self::Hz200 => 9,
            Self::Hz400 => 10,
            Self::Hz800 => 11,
            Self::Hz1600 => 12,
            Self::Hz3200 => 13,
            Self::Hz6400 => 14,
        }
    }
}

/// Independently configured BMI270 accelerometer and gyroscope.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Configuration {
    /// Accelerometer full scale.
    pub accel_range: AccelRange,
    /// Gyroscope full scale.
    pub gyro_range: GyroRange,
    /// Accelerometer ODR.
    pub accel_odr: AccelOdr,
    /// Gyroscope ODR.
    pub gyro_odr: GyroOdr,
    /// FIFO framing mode.
    pub fifo_format: FifoFormat,
    /// Stable profile-assigned configuration identity.
    pub configuration_id: u32,
}

impl Configuration {
    /// ACC_CONF value using the datasheet normal-bandwidth setting.
    pub const fn accel_conf_register(self) -> u8 {
        (0b010 << 4) | self.accel_odr.register_bits()
    }

    /// GYR_CONF value using the datasheet normal-bandwidth setting.
    pub const fn gyro_conf_register(self) -> u8 {
        (0b010 << 4) | self.gyro_odr.register_bits()
    }

    /// FIFO_CONFIG_1 sensor-enable and framing bits for both accel and gyro.
    pub const fn fifo_config_1_register(self) -> u8 {
        let sensors = (1 << 7) | (1 << 6);
        match self.fifo_format {
            FifoFormat::Headerless => sensors,
            FifoFormat::Header => sensors | (1 << 4),
        }
    }
}

/// FIFO framing supported by the BMI270.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FifoFormat {
    /// Headerless fixed-layout sensor frames.
    Headerless,
    /// Tagged/header frames; consumers must parse frame headers.
    Header,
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

/// Decode BMI270 DATA registers into raw signed counts (gyro X/Y/Z, then accel X/Y/Z).
///
/// The output preserves device counts; range conversion and mounting transforms
/// are deliberately left to separately versioned consumers.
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
/// Implementations may use the HAL I2C or SPI bus. Every call must finish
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
    /// The observed chip ID did not identify a BMI270.
    WrongDevice(u8),
    /// The required vendor configuration image was absent or malformed.
    InvalidConfigurationImage,
    /// The device did not report initialization complete before the deadline.
    InitializationTimeout,
    /// Requested FIFO watermark exceeds the device's 11-bit field.
    InvalidFifoWatermark,
}

/// BMI270 interrupt status bytes; preserved without interpreting unrelated bits.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct InterruptStatus {
    /// INT_STATUS_0 through INT_STATUS_3 in register order.
    pub registers: [u8; 4],
}

/// BMI270 driver over a platform-provided bounded register transport and clock.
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
    /// Construct a driver; call `initialize` with the exact Bosch image before use.
    pub const fn new(bus: B, clock: C, configuration: Configuration) -> Self {
        Self {
            bus,
            clock,
            configuration,
            sequence: 0,
            status: InputStatus::Missing,
        }
    }

    /// Initialize the BMI270 with its vendor-supplied 8 KiB configuration image.
    ///
    /// The image must come from the matching Bosch Sensor API release and must
    /// not be synthesized or silently omitted. Register writes are chunked so
    /// platform adapters can enforce bounded transfers.
    pub fn initialize(&mut self, image: &[u8]) -> Result<(), DriverError<B::Error>> {
        const TIMEOUT_US: u32 = 20_000;
        const CHUNK_BYTES: usize = 32;
        const REG_PWR_CONF: u8 = 0x7C;
        const REG_INIT_CTRL: u8 = 0x59;
        const REG_INIT_ADDR_0: u8 = 0x5B;
        const REG_INIT_ADDR_1: u8 = 0x5C;
        const REG_INIT_DATA: u8 = 0x5E;
        const REG_INTERNAL_STATUS: u8 = 0x21;

        if image.len() != CONFIG_IMAGE_BYTES {
            return Err(DriverError::InvalidConfigurationImage);
        }

        let mut chip_id = [0u8; 1];
        self.bus
            .read_registers(REG_CHIP_ID, &mut chip_id, TIMEOUT_US)
            .map_err(DriverError::Transport)?;
        if chip_id[0] != CHIP_ID {
            return Err(DriverError::WrongDevice(chip_id[0]));
        }

        self.write_byte(REG_PWR_CONF, 0)?;
        self.bus.delay_us(450);
        self.write_byte(REG_INIT_CTRL, 0)?;

        for (index, chunk) in image.chunks(CHUNK_BYTES).enumerate() {
            let word_address = ((index * CHUNK_BYTES) / 2) as u16;
            self.write_byte(REG_INIT_ADDR_0, word_address as u8)?;
            self.write_byte(REG_INIT_ADDR_1, (word_address >> 8) as u8)?;
            self.bus
                .write_registers(REG_INIT_DATA, chunk, TIMEOUT_US)
                .map_err(DriverError::Transport)?;
        }

        self.write_byte(REG_INIT_CTRL, 1)?;
        let mut ready = false;
        for _ in 0..20 {
            let mut internal_status = [0u8; 1];
            self.bus
                .read_registers(REG_INTERNAL_STATUS, &mut internal_status, TIMEOUT_US)
                .map_err(DriverError::Transport)?;
            if internal_status[0] & 0x0F == 0x01 {
                ready = true;
                break;
            }
            self.bus.delay_us(1_000);
        }
        if !ready {
            return Err(DriverError::InitializationTimeout);
        }

        self.write_byte(REG_ACC_CONF, self.configuration.accel_conf_register())?;
        self.write_byte(
            REG_ACC_RANGE,
            self.configuration.accel_range.register_bits(),
        )?;
        self.write_byte(REG_GYR_CONF, self.configuration.gyro_conf_register())?;
        self.write_byte(REG_GYR_RANGE, self.configuration.gyro_range.register_bits())?;
        self.write_byte(REG_PWR_CTRL, 0x06)?;
        self.status = InputStatus::Valid;
        Ok(())
    }

    /// Configure both sensors into the BMI270 FIFO with an explicit watermark.
    ///
    /// The watermark is expressed in bytes and is limited to the 11-bit
    /// register field. FIFO stop-on-full is selectable so callers can choose
    /// whether to retain old frames or keep the newest stream data.
    pub fn configure_fifo(
        &mut self,
        watermark_bytes: u16,
        stop_on_full: bool,
    ) -> Result<(), DriverError<B::Error>> {
        if watermark_bytes > 0x07FF {
            return Err(DriverError::InvalidFifoWatermark);
        }
        let config_0 = u8::from(stop_on_full);
        let config_1 = self.configuration.fifo_config_1_register();
        self.write_byte(REG_FIFO_CONFIG_0, config_0)?;
        self.write_byte(REG_FIFO_WTM_0, watermark_bytes as u8)?;
        self.write_byte(REG_FIFO_WTM_1, ((watermark_bytes >> 8) & 0x07) as u8)?;
        self.write_byte(REG_FIFO_CONFIG_1, config_1)?;
        Ok(())
    }

    /// Read the four interrupt status registers without discarding vendor bits.
    pub fn read_interrupt_status(&mut self) -> Result<InterruptStatus, DriverError<B::Error>> {
        let mut registers = [0u8; 4];
        self.bus
            .read_registers(0x1C, &mut registers, 20_000)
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

        let mut error_register = [0u8; 1];
        if self
            .bus
            .read_registers(REG_ERR, &mut error_register, 20_000)
            .is_err()
        {
            self.status = InputStatus::TransportFault;
            return helmet_hal::SampleRead::Unavailable(self.status);
        }
        if error_register[0] & (1 << 6) != 0 {
            self.status = InputStatus::FifoOverrun;
            return helmet_hal::SampleRead::Unavailable(self.status);
        }
        if error_register[0] != 0 {
            self.status = InputStatus::DeviceFault;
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
        if status_register[0] & 0xC0 != 0xC0 {
            self.status = InputStatus::Missing;
            return helmet_hal::SampleRead::Unavailable(self.status);
        }

        let mut frame = [0u8; 12];
        if self
            .bus
            .read_registers(REG_GYR_DATA_X_L, &mut frame, 20_000)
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
    fn bmi270_ranges_and_odr_domains_match_datasheet() {
        assert_eq!(AccelRange::G2.counts_per_g(), 16_384);
        assert_eq!(AccelRange::G16.register_bits(), 3);
        assert_eq!(GyroRange::Dps125.register_bits(), 4);
        assert_eq!(GyroRange::Dps2000.register_bits(), 0);
        assert_eq!(AccelOdr::Hz0_78.register_bits(), 1);
        assert_eq!(AccelOdr::Hz1600.register_bits(), 12);
        assert_eq!(GyroOdr::Hz25.register_bits(), 6);
        assert_eq!(GyroOdr::Hz6400.register_bits(), 14);
        let config = Configuration {
            accel_range: AccelRange::G4,
            gyro_range: GyroRange::Dps500,
            accel_odr: AccelOdr::Hz100,
            gyro_odr: GyroOdr::Hz200,
            fifo_format: FifoFormat::Header,
            configuration_id: 7,
        };
        assert_eq!(config.accel_conf_register(), 0x28);
        assert_eq!(config.gyro_conf_register(), 0x29);
        assert_eq!(config.fifo_config_1_register(), 0xD0);
        let headerless = Configuration {
            fifo_format: FifoFormat::Headerless,
            ..config
        };
        assert_eq!(headerless.fifo_config_1_register(), 0xC0);
    }

    #[test]
    fn raw_register_order_is_gyro_then_accel_and_never_scaled() {
        let bytes = [1, 0, 2, 0, 3, 0, 4, 0, 5, 0, 6, 0];
        let sample = decode_output_registers(metadata(), 77, &bytes).expect("valid frame");
        assert_eq!(sample.angular_rate_counts, [1, 2, 3]);
        assert_eq!(sample.acceleration_counts, [4, 5, 6]);
        assert_eq!(sample.configuration_id, 77);
        assert_eq!(sample.metadata.status, InputStatus::Valid);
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
        status: u8,
        error: u8,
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
                REG_CHIP_ID => output[0] = CHIP_ID,
                0x21 => output[0] = 1,
                REG_STATUS => output[0] = self.status,
                REG_ERR => output[0] = self.error,
                REG_GYR_DATA_X_L => output.copy_from_slice(&self.frame),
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
            1_000
        }
        fn frequency_hz(&self) -> u32 {
            1_000_000
        }
    }

    #[test]
    fn driver_initializes_and_implements_the_shared_imu_port() {
        let bus = MockBus {
            status: 0xC0,
            error: 0,
            frame: [1, 0, 2, 0, 3, 0, 4, 0, 5, 0, 6, 0],
        };
        let config = Configuration {
            accel_range: AccelRange::G2,
            gyro_range: GyroRange::Dps250,
            accel_odr: AccelOdr::Hz100,
            gyro_odr: GyroOdr::Hz100,
            fifo_format: FifoFormat::Headerless,
            configuration_id: 17,
        };
        let mut driver = Driver::new(bus, MockClock, config);
        driver
            .initialize(&[0xA5; CONFIG_IMAGE_BYTES])
            .expect("initialization succeeds");
        match helmet_hal::ImuPort::read(&mut driver) {
            helmet_hal::SampleRead::Sample(sample) => {
                assert_eq!(sample.angular_rate_counts, [1, 2, 3]);
                assert_eq!(sample.acceleration_counts, [4, 5, 6]);
                assert_eq!(sample.configuration_id, 17);
                assert_eq!(sample.metadata.timestamp, TimestampMicros(1_000));
                assert_eq!(sample.metadata.sequence, SequenceNumber(1));
            }
            helmet_hal::SampleRead::Unavailable(status) => panic!("unexpected status: {status:?}"),
        }
    }

    #[test]
    fn driver_reports_missing_data_instead_of_fabricating_a_sample() {
        let bus = MockBus {
            status: 0,
            error: 0,
            frame: [0; 12],
        };
        let config = Configuration {
            accel_range: AccelRange::G2,
            gyro_range: GyroRange::Dps250,
            accel_odr: AccelOdr::Hz100,
            gyro_odr: GyroOdr::Hz100,
            fifo_format: FifoFormat::Headerless,
            configuration_id: 18,
        };
        let mut driver = Driver::new(bus, MockClock, config);
        driver
            .initialize(&[0xA5; CONFIG_IMAGE_BYTES])
            .expect("initialization succeeds");
        assert_eq!(
            helmet_hal::ImuPort::read(&mut driver),
            helmet_hal::SampleRead::Unavailable(InputStatus::Missing)
        );
    }

    #[test]
    fn rejects_missing_or_malformed_vendor_configuration_image() {
        let bus = MockBus {
            status: 0,
            error: 0,
            frame: [0; 12],
        };
        let config = Configuration {
            accel_range: AccelRange::G2,
            gyro_range: GyroRange::Dps250,
            accel_odr: AccelOdr::Hz100,
            gyro_odr: GyroOdr::Hz100,
            fifo_format: FifoFormat::Headerless,
            configuration_id: 19,
        };
        let mut driver = Driver::new(bus, MockClock, config);
        assert_eq!(
            driver.initialize(&[]),
            Err(DriverError::InvalidConfigurationImage)
        );
    }

    #[test]
    fn driver_surfaces_bmi270_fifo_and_internal_errors() {
        let config = Configuration {
            accel_range: AccelRange::G2,
            gyro_range: GyroRange::Dps250,
            accel_odr: AccelOdr::Hz100,
            gyro_odr: GyroOdr::Hz100,
            fifo_format: FifoFormat::Header,
            configuration_id: 20,
        };
        let fifo_bus = MockBus {
            status: 0xC0,
            error: 1 << 6,
            frame: [0; 12],
        };
        let mut fifo_driver = Driver::new(fifo_bus, MockClock, config);
        fifo_driver
            .initialize(&[0xA5; CONFIG_IMAGE_BYTES])
            .expect("initialization succeeds");
        assert_eq!(
            helmet_hal::ImuPort::read(&mut fifo_driver),
            helmet_hal::SampleRead::Unavailable(InputStatus::FifoOverrun)
        );

        let fault_bus = MockBus {
            status: 0xC0,
            error: 1,
            frame: [0; 12],
        };
        let mut fault_driver = Driver::new(fault_bus, MockClock, config);
        fault_driver
            .initialize(&[0xA5; CONFIG_IMAGE_BYTES])
            .expect("initialization succeeds");
        assert_eq!(
            helmet_hal::ImuPort::read(&mut fault_driver),
            helmet_hal::SampleRead::Unavailable(InputStatus::DeviceFault)
        );
    }

    #[test]
    fn fifo_configuration_enables_both_sensors_and_rejects_oversized_watermarks() {
        let bus = MockBus {
            status: 0,
            error: 0,
            frame: [0; 12],
        };
        let config = Configuration {
            accel_range: AccelRange::G2,
            gyro_range: GyroRange::Dps250,
            accel_odr: AccelOdr::Hz100,
            gyro_odr: GyroOdr::Hz100,
            fifo_format: FifoFormat::Header,
            configuration_id: 21,
        };
        let mut driver = Driver::new(bus, MockClock, config);
        driver
            .initialize(&[0xA5; CONFIG_IMAGE_BYTES])
            .expect("initialization succeeds");
        assert_eq!(driver.configure_fifo(1_024, true), Ok(()));
        assert_eq!(
            driver.configure_fifo(FIFO_CAPACITY_BYTES as u16, true),
            Err(DriverError::InvalidFifoWatermark)
        );
    }
}
