use super::*;
use core::cell::Cell;

use helmet_hal::bus::{BoundsError, I2cAddress, SpiConfig, SpiMode};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct FakeError;

#[derive(Clone)]
struct RegisterBank {
    registers: [u8; 256],
    stuck_measuring: bool,
    fail_next: bool,
}

impl RegisterBank {
    fn new() -> Self {
        let mut bank = Self {
            registers: [0; 256],
            stuck_measuring: false,
            fail_next: false,
        };
        bank.registers[REG_ID as usize] = CHIP_ID;
        bank.registers[0x88] = 0x70;
        bank.registers[0x89] = 0x6b; // T1 = 27504
        bank.registers[0x8e] = 0x7d;
        bank.registers[0x8f] = 0x8e; // P1 = 36477
        bank.registers[0xa1] = 75; // H1
        bank.registers[0xe1] = 0x6a;
        bank.registers[0xe2] = 0x01; // H2 = 362
        bank.registers[0xe3] = 0x00;
        bank.registers[0xe4] = 0x14;
        bank.registers[0xe5] = 0x2e;
        bank.registers[0xe6] = 0x03;
        bank.registers[0xe7] = 0x1e;
        bank.set_raw_sample(519_888, 415_148, 30_000);
        bank
    }

    fn set_raw_sample(&mut self, pressure: u32, temperature: u32, humidity: u16) {
        let p = pressure & 0x000f_ffff;
        let t = temperature & 0x000f_ffff;
        self.registers[0xf7] = (p >> 12) as u8;
        self.registers[0xf8] = (p >> 4) as u8;
        self.registers[0xf9] = ((p & 0x0f) << 4) as u8;
        self.registers[0xfa] = (t >> 12) as u8;
        self.registers[0xfb] = (t >> 4) as u8;
        self.registers[0xfc] = ((t & 0x0f) << 4) as u8;
        let h = humidity.to_be_bytes();
        self.registers[0xfd] = h[0];
        self.registers[0xfe] = h[1];
    }

    fn read(&mut self, register: u8, output: &mut [u8]) -> Result<(), BusError<FakeError>> {
        if self.fail_next {
            self.fail_next = false;
            return Err(BusError::Transport(FakeError));
        }
        let start = register as usize;
        let end = start
            .checked_add(output.len())
            .ok_or(BusError::InvalidArgument)?;
        if end > self.registers.len() {
            return Err(BusError::InvalidArgument);
        }
        output.copy_from_slice(&self.registers[start..end]);
        if register == REG_STATUS && self.stuck_measuring {
            output[0] |= 0x08;
        }
        Ok(())
    }

    fn write(&mut self, register: u8, bytes: &[u8]) -> Result<(), BusError<FakeError>> {
        if self.fail_next {
            self.fail_next = false;
            return Err(BusError::Transport(FakeError));
        }
        if bytes.len() != 1 {
            return Err(BusError::InvalidArgument);
        }
        self.registers[register as usize] = bytes[0];
        if register == REG_RESET && bytes[0] == RESET_COMMAND {
            self.registers[REG_STATUS as usize] = 0;
        }
        if register == REG_CTRL_MEAS && bytes[0] & 0x03 != 0 {
            self.registers[REG_STATUS as usize] = if self.stuck_measuring { 0x08 } else { 0 };
        }
        Ok(())
    }
}

struct FakeI2cBus(RegisterBank);

impl I2cBus for FakeI2cBus {
    type Error = FakeError;

    fn write(
        &mut self,
        _address: I2cAddress,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if bounds.validate_transfer(bytes.len(), 0).is_err() || bytes.len() != 2 {
            return Err(BusError::TransferTooLarge);
        }
        self.0.write(bytes[0], &bytes[1..])
    }

    fn read(
        &mut self,
        _address: I2cAddress,
        output: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if bounds.validate_transfer(0, output.len()).is_err() {
            return Err(BusError::TransferTooLarge);
        }
        self.0.read(0, output)
    }

    fn write_read(
        &mut self,
        _address: I2cAddress,
        write: &[u8],
        read: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if write.len() != 1 || bounds.validate_transfer(write.len(), read.len()).is_err() {
            return Err(BusError::TransferTooLarge);
        }
        self.0.read(write[0], read)
    }
}

struct FakeSpiBus(RegisterBank);

impl SpiBus for FakeSpiBus {
    type Error = FakeError;

    fn configure(
        &mut self,
        config: SpiConfig,
        _bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if !config.is_valid() {
            return Err(BusError::InvalidArgument);
        }
        Ok(())
    }

    fn transfer(
        &mut self,
        _chip_select: u16,
        tx: &[u8],
        rx: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if tx.is_empty() || bounds.validate_transfer(tx.len(), rx.len()).is_err() {
            return Err(BusError::TransferTooLarge);
        }
        let register = (tx[0] & 0x7f) | 0x80;
        if tx[0] & 0x80 != 0 {
            if rx.len() != tx.len() {
                return Err(BusError::InvalidArgument);
            }
            self.0.read(register, &mut rx[1..])
        } else {
            if tx.len() != 2 || rx.len() != tx.len() {
                return Err(BusError::InvalidArgument);
            }
            rx.fill(0);
            self.0.write(register, &tx[1..])
        }
    }
}

struct FakeDelay;

impl DelayUs for FakeDelay {
    fn delay_us(&mut self, _delay_us: u32) {}
}

struct FakeClock {
    ticks: Cell<u64>,
    step: u64,
}

impl FakeClock {
    fn advancing() -> Self {
        Self {
            ticks: Cell::new(100),
            step: 100,
        }
    }

    fn fixed() -> Self {
        Self {
            ticks: Cell::new(100),
            step: 0,
        }
    }
}

impl MonotonicClock for FakeClock {
    fn now_ticks(&self) -> u64 {
        let current = self.ticks.get();
        self.ticks.set(current.saturating_add(self.step));
        current
    }

    fn frequency_hz(&self) -> u32 {
        1_000_000
    }
}

fn config() -> Bme280Config {
    Bme280Config {
        temperature: Oversampling::X1,
        pressure: Oversampling::X1,
        humidity: Oversampling::X1,
        poll_interval_us: 1_000,
        max_poll_attempts: 10,
        configuration_id: 44,
    }
}

fn i2c_driver(
    bank: RegisterBank,
    clock: FakeClock,
) -> Bme280Driver<I2cAdapter<FakeI2cBus, FakeDelay>, FakeClock> {
    let bounds = OperationBounds::new(27, 100_000).expect("valid operation bounds");
    let io = I2cAdapter::new(
        FakeI2cBus(bank),
        FakeDelay,
        I2C_ADDRESS_LOW,
        100_000,
        bounds,
    )
    .expect("valid I2C adapter");
    Bme280Driver::new(io, clock, config()).expect("valid BME280 configuration")
}

fn spi_driver(
    bank: RegisterBank,
    clock: FakeClock,
) -> Bme280Driver<SpiAdapter<FakeSpiBus, FakeDelay>, FakeClock> {
    let bounds = OperationBounds::new(27, 100_000).expect("valid operation bounds");
    let spi = SpiConfig {
        frequency_hz: 1_000_000,
        mode: SpiMode::Mode0,
        chip_select_active_low: true,
        chip_select_setup_us: 1,
        chip_select_hold_us: 1,
    };
    let io =
        SpiAdapter::new(FakeSpiBus(bank), FakeDelay, 0, spi, bounds).expect("valid SPI adapter");
    Bme280Driver::new(io, clock, config()).expect("valid BME280 configuration")
}

#[test]
fn i2c_driver_reads_raw_sample_and_calibration() {
    let mut driver = i2c_driver(RegisterBank::new(), FakeClock::advancing());
    driver.initialize().expect("BME280 initialization");
    let calibration = driver.calibration().expect("factory calibration");
    assert_eq!(calibration.dig_t1, 27_504);
    assert_eq!(calibration.dig_p1, 36_477);
    assert_eq!(calibration.dig_h1, 75);

    let sample = driver.read_sample().expect("forced measurement");
    assert_eq!(sample.raw_pressure, Some(519_888));
    assert_eq!(sample.raw_temperature, Some(415_148));
    assert_eq!(sample.raw_humidity, Some(30_000));
    assert_eq!(sample.calibration_id, calibration.calibration_id);
    assert_eq!(sample.configuration_id, 44);
    assert_eq!(sample.metadata.sequence, SequenceNumber(0));
    assert_eq!(sample.metadata.timestamp, TimestampMicros(100));
    assert_eq!(sample.metadata.status, InputStatus::Valid);
}

#[test]
fn spi_driver_reads_the_same_raw_sample() {
    let mut driver = spi_driver(RegisterBank::new(), FakeClock::advancing());
    driver.initialize().expect("BME280 initialization");
    let sample = driver.read_sample().expect("forced measurement");
    assert_eq!(sample.raw_pressure, Some(519_888));
    assert_eq!(sample.raw_temperature, Some(415_148));
    assert_eq!(sample.raw_humidity, Some(30_000));
}

#[test]
fn bmp280_identity_is_rejected() {
    let mut bank = RegisterBank::new();
    bank.registers[REG_ID as usize] = 0x58;
    let mut driver = i2c_driver(bank, FakeClock::advancing());
    assert_eq!(driver.initialize(), Err(DriverFault::WrongDevice(0x58)));
    assert_eq!(driver.status(), InputStatus::DeviceFault);
}

#[test]
fn conversion_timeout_is_not_returned_as_a_valid_sample() {
    let mut bank = RegisterBank::new();
    bank.stuck_measuring = true;
    let mut driver = i2c_driver(bank, FakeClock::advancing());
    driver.initialize().expect("BME280 initialization");
    assert_eq!(driver.read_sample(), Err(DriverFault::ConversionTimeout));
    assert_eq!(driver.status(), InputStatus::DeviceFault);
    assert_eq!(
        EnvironmentalPort::read(&mut driver),
        SampleRead::Unavailable(InputStatus::DeviceFault)
    );
}

#[test]
fn recovery_reprobes_and_restores_configuration_without_resetting_sequence() {
    let mut driver = i2c_driver(RegisterBank::new(), FakeClock::advancing());
    driver.initialize().expect("BME280 initialization");
    let first = driver.read_sample().expect("first sample");
    assert_eq!(first.metadata.sequence, SequenceNumber(0));
    driver.recover().expect("bounded recovery");
    let second = driver.read_sample().expect("sample after recovery");
    assert_eq!(second.metadata.sequence, SequenceNumber(1));
    assert_eq!(second.raw_temperature, Some(415_148));
    assert!(second.metadata.timestamp > first.metadata.timestamp);
    assert_eq!(driver.status(), InputStatus::Valid);
}

#[test]
fn invalid_channel_dependencies_are_rejected() {
    let invalid = Bme280Config {
        temperature: Oversampling::Skipped,
        pressure: Oversampling::X1,
        ..config()
    };
    assert!(!invalid.is_valid());
    let all_skipped = Bme280Config {
        temperature: Oversampling::Skipped,
        pressure: Oversampling::Skipped,
        humidity: Oversampling::Skipped,
        ..config()
    };
    assert!(!all_skipped.is_valid());
    let bounds = OperationBounds::new(27, 100_000).expect("valid bounds");
    let io = I2cAdapter::new(
        FakeI2cBus(RegisterBank::new()),
        FakeDelay,
        I2C_ADDRESS_LOW,
        100_000,
        bounds,
    )
    .expect("valid adapter");
    assert_eq!(
        Bme280Driver::new(io, FakeClock::advancing(), invalid).err(),
        Some(DriverFault::InvalidConfiguration)
    );
}

#[test]
fn zero_pressure_calibration_is_rejected() {
    let mut bank = RegisterBank::new();
    bank.registers[0x8e] = 0;
    bank.registers[0x8f] = 0;
    let mut driver = i2c_driver(bank, FakeClock::advancing());
    assert_eq!(driver.initialize(), Err(DriverFault::CalibrationInvalid));
    assert_eq!(driver.status(), InputStatus::DeviceFault);
}

#[test]
fn enabled_channel_sentinel_is_rejected() {
    let mut bank = RegisterBank::new();
    bank.set_raw_sample(519_888, 0x0008_0000, 30_000);
    let mut driver = i2c_driver(bank, FakeClock::advancing());
    driver.initialize().expect("BME280 initialization");
    assert_eq!(driver.read_sample(), Err(DriverFault::InvalidSample));
    assert_eq!(driver.status(), InputStatus::DeviceFault);
}

#[test]
fn non_monotonic_clock_is_rejected() {
    let mut driver = i2c_driver(RegisterBank::new(), FakeClock::fixed());
    driver.initialize().expect("BME280 initialization");
    driver.read_sample().expect("first sample");
    assert_eq!(driver.read_sample(), Err(DriverFault::NonMonotonicClock));
    assert_eq!(driver.status(), InputStatus::DeviceFault);
}

#[test]
fn transport_failure_is_reported_as_transport_fault() {
    let mut bank = RegisterBank::new();
    bank.fail_next = true;
    let mut driver = i2c_driver(bank, FakeClock::advancing());
    assert_eq!(driver.initialize(), Err(DriverFault::TransportFailure));
    assert_eq!(driver.status(), InputStatus::TransportFault);
}

#[test]
fn transport_configuration_rejects_unknown_address_and_unbounded_spi() {
    let bounds = OperationBounds::new(27, 100_000).expect("valid bounds");
    assert_eq!(
        I2cAdapter::new(
            FakeI2cBus(RegisterBank::new()),
            FakeDelay,
            0x75,
            100_000,
            bounds
        )
        .err(),
        Some(DriverFault::InvalidTransportConfig)
    );
    assert_eq!(
        I2cAdapter::new(
            FakeI2cBus(RegisterBank::new()),
            FakeDelay,
            I2C_ADDRESS_LOW,
            MAX_I2C_FREQUENCY_HZ + 1,
            bounds
        )
        .err(),
        Some(DriverFault::InvalidTransportConfig)
    );
    let invalid_spi = SpiConfig {
        frequency_hz: MAX_SPI_FREQUENCY_HZ + 1,
        mode: SpiMode::Mode0,
        chip_select_active_low: true,
        chip_select_setup_us: 1,
        chip_select_hold_us: 1,
    };
    assert_eq!(
        SpiAdapter::new(
            FakeSpiBus(RegisterBank::new()),
            FakeDelay,
            0,
            invalid_spi,
            bounds
        )
        .err(),
        Some(DriverFault::InvalidTransportConfig)
    );
}

#[test]
fn calibration_sign_extension_matches_packed_humidity_registers() {
    let mut bank = RegisterBank::new();
    bank.registers[0xe4] = 0xff;
    bank.registers[0xe5] = 0xef;
    bank.registers[0xe6] = 0xff;
    let mut driver = i2c_driver(bank, FakeClock::advancing());
    driver.initialize().expect("BME280 initialization");
    let calibration = driver.calibration().expect("calibration");
    assert_eq!(calibration.dig_h4, -1);
    assert_eq!(calibration.dig_h5, -2);
    assert_eq!(calibration.dig_h6, 30);
}

#[test]
fn skipped_channels_are_explicitly_absent() {
    let mut cfg = config();
    cfg.pressure = Oversampling::Skipped;
    cfg.humidity = Oversampling::Skipped;
    let bounds = OperationBounds::new(27, 100_000).expect("valid bounds");
    let io = I2cAdapter::new(
        FakeI2cBus(RegisterBank::new()),
        FakeDelay,
        I2C_ADDRESS_LOW,
        100_000,
        bounds,
    )
    .expect("valid I2C adapter");
    let mut driver = Bme280Driver::new(io, FakeClock::advancing(), cfg).expect("valid config");
    driver.initialize().expect("BME280 initialization");
    let sample = driver.read_sample().expect("forced measurement");
    assert_eq!(sample.raw_pressure, None);
    assert_eq!(sample.raw_humidity, None);
    assert_eq!(sample.raw_temperature, Some(415_148));
}

#[test]
fn unused_import_bounds_error_is_stable() {
    assert_eq!(OperationBounds::new(0, 100), None);
    let bounds = OperationBounds::new(10, 100).expect("bounds");
    assert_eq!(
        bounds.validate_transfer(11, 0),
        Err(BoundsError::TransferTooLarge)
    );
}
