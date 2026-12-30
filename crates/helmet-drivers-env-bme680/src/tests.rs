use super::*;
use core::cell::Cell;

const COEFF3_LENGTH: usize = 5;

struct FakeClock {
    ticks: Cell<u64>,
}
impl FakeClock {
    fn new() -> Self {
        Self {
            ticks: Cell::new(1_000),
        }
    }
}
impl MonotonicClock for FakeClock {
    fn now_ticks(&self) -> u64 {
        let now = self.ticks.get();
        self.ticks.set(now + 1_000);
        now
    }
    fn frequency_hz(&self) -> u32 {
        1_000_000
    }
}

struct FakeIo {
    registers: [u8; 256],
    auto_complete: bool,
    delay_total: u64,
    fail_write: Option<u8>,
}
impl FakeIo {
    fn new() -> Self {
        let mut registers = [0u8; 256];
        registers[REG_CHIP_ID as usize] = EXPECTED_CHIP_ID;
        registers[REG_VARIANT_ID as usize] = EXPECTED_VARIANT_ID;
        let mut calibration = [0u8; CALIBRATION_LENGTH];
        for (index, byte) in calibration.iter_mut().enumerate() {
            *byte = (index as u8).wrapping_mul(3).wrapping_add(1);
        }
        calibration[31] = 0x00;
        calibration[32] = 0x64;
        calibration[4] = 0x00;
        calibration[5] = 0x40;
        calibration[33] = 0xE8;
        calibration[34] = 0x03;
        calibration[35] = 2;
        calibration[36] = 1;
        calibration[37] = 1;
        calibration[39] = 0x20;
        registers[REG_COEFF1 as usize..REG_COEFF1 as usize + COEFF1_LENGTH]
            .copy_from_slice(&calibration[..COEFF1_LENGTH]);
        registers[REG_COEFF2 as usize..REG_COEFF2 as usize + COEFF2_LENGTH]
            .copy_from_slice(&calibration[COEFF1_LENGTH..COEFF1_LENGTH + COEFF2_LENGTH]);
        registers[REG_COEFF3 as usize..REG_COEFF3 as usize + COEFF3_LENGTH]
            .copy_from_slice(&calibration[COEFF1_LENGTH + COEFF2_LENGTH..]);
        let field = [
            0x80, 0x00, 0x65, 0x43, 0x21, 0x54, 0x32, 0x10, 0x75, 0x30, 0, 0, 0, 0xAA, 0xF5, 0, 0,
        ];
        registers[REG_FIELD0 as usize..REG_FIELD0 as usize + FIELD_LENGTH].copy_from_slice(&field);
        Self {
            registers,
            auto_complete: true,
            delay_total: 0,
            fail_write: None,
        }
    }

    fn set_variant(&mut self, variant: u8) {
        self.registers[REG_VARIANT_ID as usize] = variant;
    }
    fn set_chip_id(&mut self, id: u8) {
        self.registers[REG_CHIP_ID as usize] = id;
    }
    fn set_gas_flags(&mut self, gas_valid: bool, heater_stable: bool) {
        let mut gas_lsb = self.registers[REG_FIELD0 as usize + 14] & 0xCF;
        if gas_valid {
            gas_lsb |= GAS_VALID_MASK;
        }
        if heater_stable {
            gas_lsb |= HEATER_STABLE_MASK;
        }
        self.registers[REG_FIELD0 as usize + 14] = gas_lsb;
    }
}
impl RegisterIo for FakeIo {
    type Error = ();
    fn read_registers(&mut self, register: u8, output: &mut [u8]) -> Result<(), BusError<()>> {
        let start = register as usize;
        output.copy_from_slice(&self.registers[start..start + output.len()]);
        Ok(())
    }
    fn write_registers(&mut self, register: u8, bytes: &[u8]) -> Result<(), BusError<()>> {
        if self.fail_write == Some(register) {
            return Err(BusError::Transport(()));
        }
        let start = register as usize;
        self.registers[start..start + bytes.len()].copy_from_slice(bytes);
        if register == REG_CTRL_MEAS && bytes[0] & 0x03 == 0x01 {
            self.registers[REG_FIELD0 as usize] = if self.auto_complete {
                NEW_DATA_MASK
            } else {
                MEASURING_MASK
            };
        }
        Ok(())
    }
    fn delay_us(&mut self, delay_us: u32) {
        self.delay_total += u64::from(delay_us);
    }
}

fn config() -> Bme680Config {
    Bme680Config {
        temperature: Oversampling::X1,
        pressure: Oversampling::X1,
        humidity: Oversampling::X1,
        heater: HeaterConfig {
            target_temperature_c: 300,
            duration_ms: 200,
            ambient_temperature_c: 25,
        },
        poll_interval_us: 1_000,
        max_poll_attempts: 5_000,
        configuration_id: 42,
    }
}
fn initialized(io: FakeIo) -> Bme680Driver<FakeIo, FakeClock> {
    let mut driver = Bme680Driver::new(io, FakeClock::new(), config()).unwrap();
    driver.initialize().unwrap();
    driver
}

#[test]
fn calibration_identity_covers_all_three_register_blocks() {
    let io = FakeIo::new();
    let mut raw = [0u8; CALIBRATION_LENGTH];
    raw[..COEFF1_LENGTH]
        .copy_from_slice(&io.registers[REG_COEFF1 as usize..REG_COEFF1 as usize + COEFF1_LENGTH]);
    raw[COEFF1_LENGTH..COEFF1_LENGTH + COEFF2_LENGTH]
        .copy_from_slice(&io.registers[REG_COEFF2 as usize..REG_COEFF2 as usize + COEFF2_LENGTH]);
    raw[COEFF1_LENGTH + COEFF2_LENGTH..].copy_from_slice(&io.registers[..COEFF3_LENGTH]);
    let base = Bme680Calibration::decode(raw).unwrap().calibration_id;
    for index in [0usize, 23, 41] {
        let mut changed = raw;
        changed[index] ^= 0x01;
        assert_ne!(
            Bme680Calibration::decode(changed).unwrap().calibration_id,
            base
        );
    }
}

#[test]
fn reads_raw_channels_and_preserves_gas_flags() {
    let mut driver = initialized(FakeIo::new());
    let sample = driver.read_sample().unwrap();
    assert_eq!(sample.raw_pressure, Some(0x65_432));
    assert_eq!(sample.raw_temperature, Some(0x54_321));
    assert_eq!(sample.raw_humidity, Some(0x75_30));
    let gas = sample.raw_gas_resistance.unwrap();
    assert_eq!(gas.adc, 0x2AB);
    assert_eq!(gas.range, 5);
    assert!(gas.gas_valid);
    assert!(gas.heater_stable);
    assert_eq!(
        sample.calibration_id,
        driver.calibration().unwrap().calibration_id
    );
}

#[test]
fn invalid_gas_flags_are_never_promoted_to_valid() {
    let mut io = FakeIo::new();
    io.set_gas_flags(false, false);
    let mut driver = initialized(io);
    let sample = driver.read_sample().unwrap();
    let gas = sample.raw_gas_resistance.unwrap();
    assert!(!gas.gas_valid);
    assert!(!gas.heater_stable);
    assert!(!gas.is_valid_and_stable());
}

#[test]
fn rejects_bme280_and_bme688_variants() {
    let mut wrong_chip = FakeIo::new();
    wrong_chip.set_chip_id(0x60);
    let mut driver = Bme680Driver::new(wrong_chip, FakeClock::new(), config()).unwrap();
    assert_eq!(driver.initialize(), Err(DriverFault::ResetFailed));
    assert_eq!(
        driver.last_recovery_cause(),
        Some(DriverFault::WrongDevice(0x60))
    );

    let mut high_gas = FakeIo::new();
    high_gas.set_variant(0x01);
    let mut driver = Bme680Driver::new(high_gas, FakeClock::new(), config()).unwrap();
    assert_eq!(driver.initialize(), Err(DriverFault::ResetFailed));
    assert_eq!(
        driver.last_recovery_cause(),
        Some(DriverFault::UnsupportedVariant(0x01))
    );
}

#[test]
fn rejects_invalid_calibration() {
    assert_eq!(
        Bme680Calibration::decode([0u8; CALIBRATION_LENGTH]),
        Err(DriverFault::InvalidCalibration)
    );
}

#[test]
fn forced_conversion_timeout_is_bounded() {
    let mut io = FakeIo::new();
    io.auto_complete = false;
    let mut driver = initialized(io);
    driver.io.delay_total = 0;
    assert_eq!(driver.read_sample(), Err(DriverFault::ConversionTimeout));
    let (io, _) = driver.into_parts();
    assert!(io.delay_total <= MAX_CONVERSION_TIMEOUT_US);
}

#[test]
fn invalid_heater_configuration_is_rejected_before_io() {
    let mut invalid = config();
    invalid.heater.target_temperature_c = 500;
    assert!(matches!(
        Bme680Driver::new(FakeIo::new(), FakeClock::new(), invalid),
        Err(DriverFault::InvalidConfiguration)
    ));
}

#[test]
fn reset_and_recovery_failures_are_explicit() {
    let mut driver = initialized(FakeIo::new());
    driver.io.fail_write = Some(REG_SOFT_RESET);
    assert_eq!(driver.recover(), Err(DriverFault::RecoveryFailed));
    assert_eq!(driver.last_recovery_cause(), Some(DriverFault::ResetFailed));
}

#[derive(Default)]
struct FakeDelay {
    elapsed_us: u64,
}
impl DelayUs for FakeDelay {
    fn delay_us(&mut self, delay_us: u32) {
        self.elapsed_us += u64::from(delay_us);
    }
}

struct FakeI2cBus {
    registers: [u8; 256],
    write_read_count: u8,
}
impl FakeI2cBus {
    fn new() -> Self {
        let mut registers = [0u8; 256];
        registers[REG_CHIP_ID as usize] = EXPECTED_CHIP_ID;
        Self {
            registers,
            write_read_count: 0,
        }
    }
    fn check_address(address: I2cAddress) -> Result<(), BusError<()>> {
        if address == I2cAddress::SevenBit(0x76) {
            Ok(())
        } else {
            Err(BusError::InvalidArgument)
        }
    }
}
impl I2cBus for FakeI2cBus {
    type Error = ();

    fn write(
        &mut self,
        address: I2cAddress,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<()>> {
        Self::check_address(address)?;
        if bytes.len() > bounds.max_bytes {
            return Err(BusError::TransferTooLarge);
        }
        if bytes.len() != 2 {
            return Err(BusError::InvalidArgument);
        }
        self.registers[bytes[0] as usize] = bytes[1];
        Ok(())
    }

    fn read(
        &mut self,
        address: I2cAddress,
        output: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<()>> {
        Self::check_address(address)?;
        if output.len() > bounds.max_bytes {
            return Err(BusError::TransferTooLarge);
        }
        output.copy_from_slice(&self.registers[..output.len()]);
        Ok(())
    }

    fn write_read(
        &mut self,
        address: I2cAddress,
        write: &[u8],
        read: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<()>> {
        Self::check_address(address)?;
        if write.len() != 1 {
            return Err(BusError::InvalidArgument);
        }
        if write.len() > bounds.max_bytes || read.len() > bounds.max_bytes {
            return Err(BusError::TransferTooLarge);
        }
        self.write_read_count += 1;
        let start = write[0] as usize;
        read.copy_from_slice(&self.registers[start..start + read.len()]);
        Ok(())
    }
}

struct FakeSpiBus {
    memory: [u8; 256],
    page: u8,
    page_switches: u8,
    configured_mode: Option<SpiMode>,
    configured_frequency_hz: u32,
    chip_select_seen: Option<u16>,
}
impl FakeSpiBus {
    fn new() -> Self {
        let mut memory = [0u8; 256];
        memory[REG_CHIP_ID as usize] = EXPECTED_CHIP_ID;
        memory[REG_VARIANT_ID as usize] = EXPECTED_VARIANT_ID;
        memory[REG_COEFF3 as usize] = 0xA5;
        Self {
            memory,
            page: 0,
            page_switches: 0,
            configured_mode: None,
            configured_frequency_hz: 0,
            chip_select_seen: None,
        }
    }
}
impl SpiBus for FakeSpiBus {
    type Error = ();

    fn configure(
        &mut self,
        config: SpiConfig,
        _bounds: OperationBounds,
    ) -> Result<(), BusError<()>> {
        self.configured_mode = Some(config.mode);
        self.configured_frequency_hz = config.frequency_hz;
        Ok(())
    }

    fn transfer(
        &mut self,
        chip_select: u16,
        tx: &[u8],
        rx: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<()>> {
        if tx.len() != rx.len() || tx.len() < 2 {
            return Err(BusError::InvalidArgument);
        }
        if bounds.validate_transfer(tx.len(), rx.len()).is_err() {
            return Err(BusError::TransferTooLarge);
        }
        self.chip_select_seen = Some(chip_select);
        rx.fill(0);
        let command = tx[0];
        let address = command & 0x7F;
        let is_read = command & 0x80 != 0;
        if address == SPI_MEM_PAGE_ADDRESS {
            if is_read {
                rx[1] = self.page;
            } else {
                let next_page = tx[1] & 0x01;
                if next_page != self.page {
                    self.page_switches += 1;
                }
                self.page = next_page;
            }
            return Ok(());
        }
        let logical_address = if self.page & 0x01 == 0 {
            0x80 | address
        } else {
            address
        };
        if is_read {
            for (index, byte) in rx.iter_mut().enumerate().take(tx.len()).skip(1) {
                *byte = self.memory[logical_address as usize + index - 1];
            }
        } else {
            self.memory[logical_address as usize] = tx[1];
        }
        Ok(())
    }
}

fn operation_bounds(max_bytes: usize) -> OperationBounds {
    OperationBounds::new(max_bytes, 10_000).unwrap()
}

fn spi_config(mode: SpiMode) -> SpiConfig {
    SpiConfig {
        frequency_hz: 1_000_000,
        mode,
        chip_select_active_low: true,
        chip_select_setup_us: 1,
        chip_select_hold_us: 1,
    }
}

#[test]
fn i2c_adapter_uses_repeated_start_and_enforces_one_byte_register_writes() {
    let bus = FakeI2cBus::new();
    let mut adapter = I2cAdapter::new(
        bus,
        FakeDelay::default(),
        0x76,
        400_000,
        operation_bounds(MAX_REGISTER_READ_BYTES),
    )
    .unwrap();
    let mut chip_id = [0u8; 1];
    adapter.read_registers(REG_CHIP_ID, &mut chip_id).unwrap();
    assert_eq!(chip_id[0], EXPECTED_CHIP_ID);
    adapter
        .write_registers(REG_SOFT_RESET, &[RESET_COMMAND])
        .unwrap();
    assert_eq!(
        adapter.write_registers(REG_SOFT_RESET, &[RESET_COMMAND, 0]),
        Err(BusError::InvalidArgument)
    );
    let (bus, _) = adapter.into_parts();
    assert_eq!(bus.write_read_count, 1);
    assert_eq!(bus.registers[REG_SOFT_RESET as usize], RESET_COMMAND);
}

#[test]
fn i2c_adapter_rejects_unsupported_address_frequency_and_bounds() {
    assert!(matches!(
        I2cAdapter::new(
            FakeI2cBus::new(),
            FakeDelay::default(),
            0x75,
            400_000,
            operation_bounds(23)
        ),
        Err(DriverFault::InvalidConfiguration)
    ));
    assert!(matches!(
        I2cAdapter::new(
            FakeI2cBus::new(),
            FakeDelay::default(),
            0x76,
            0,
            operation_bounds(23)
        ),
        Err(DriverFault::InvalidConfiguration)
    ));
    assert!(matches!(
        I2cAdapter::new(
            FakeI2cBus::new(),
            FakeDelay::default(),
            0x76,
            400_000,
            operation_bounds(22)
        ),
        Err(DriverFault::InvalidConfiguration)
    ));
}

#[test]
fn spi_adapter_selects_memory_pages_and_preserves_chip_select() {
    let bus = FakeSpiBus::new();
    let mut adapter = SpiAdapter::new(
        bus,
        FakeDelay::default(),
        3,
        spi_config(SpiMode::Mode0),
        operation_bounds(MAX_REGISTER_READ_BYTES + 1),
    )
    .unwrap();

    let mut chip_id = [0u8; 1];
    adapter.read_registers(REG_CHIP_ID, &mut chip_id).unwrap();
    assert_eq!(chip_id[0], EXPECTED_CHIP_ID);

    let mut coeff3 = [0u8; 1];
    adapter.read_registers(REG_COEFF3, &mut coeff3).unwrap();
    assert_eq!(coeff3[0], 0xA5);

    adapter.write_registers(REG_CTRL_HUM, &[0x03]).unwrap();
    let mut chip_id_again = [0u8; 1];
    adapter
        .read_registers(REG_CHIP_ID, &mut chip_id_again)
        .unwrap();
    assert_eq!(chip_id_again[0], EXPECTED_CHIP_ID);

    let (bus, _) = adapter.into_parts();
    assert_eq!(bus.page_switches, 2);
    assert_eq!(bus.configured_mode, Some(SpiMode::Mode0));
    assert_eq!(bus.configured_frequency_hz, 1_000_000);
    assert_eq!(bus.chip_select_seen, Some(3));
    assert_eq!(bus.memory[REG_CTRL_HUM as usize], 0x03);
}

#[test]
fn spi_adapter_rejects_unsupported_mode_and_transfer_bounds() {
    assert!(matches!(
        SpiAdapter::new(
            FakeSpiBus::new(),
            FakeDelay::default(),
            3,
            spi_config(SpiMode::Mode1),
            operation_bounds(MAX_REGISTER_READ_BYTES + 1),
        ),
        Err(DriverFault::InvalidConfiguration)
    ));
    assert!(matches!(
        SpiAdapter::new(
            FakeSpiBus::new(),
            FakeDelay::default(),
            3,
            spi_config(SpiMode::Mode3),
            operation_bounds(MAX_REGISTER_READ_BYTES),
        ),
        Err(DriverFault::InvalidConfiguration)
    ));
}
