//! Renode-only Embassy adapter for the product ICM-42686 driver.
//!
//! Renode's nRF52840 model exposes the legacy TWI register interface at
//! TWIM0's shared address. This adapter deliberately uses that modeled TWI
//! interface instead of EasyDMA TWIM; physical-board BSPs continue to use
//! their hardware-specific transport. The adapter is bounded and polling-only.

use embassy_nrf::pac;
use embassy_time::Instant;
use helmet_drivers_imu_icm42686::{
    AccelFullScale, DriverFault, GyroFullScale, Icm42686Config, Icm42686Driver,
    Icm42686I2cTransport, OutputDataRate, ICM42686_I2C_ADDRESS_AD0_LOW,
};
use helmet_hal::bus::{BoundsError, BusError, I2cAddress, I2cBus, OperationBounds};
use helmet_hal::peripherals::MonotonicClock;

pub const RENODE_IMU_CONFIGURATION_ID: u32 = 7;
pub const RENODE_IMU_PERIOD_US: u64 = 10_000;
pub const RENODE_IMU_BUS_FREQUENCY_HZ: u32 = 400_000;
pub const RENODE_IMU_BOUNDS: OperationBounds = OperationBounds {
    max_bytes: 32,
    timeout_us: 10_000,
};

pub const RENODE_IMU_CONFIG: Icm42686Config = Icm42686Config {
    configuration_id: RENODE_IMU_CONFIGURATION_ID,
    accel_full_scale: AccelFullScale::G8,
    gyro_full_scale: GyroFullScale::Dps500,
    odr: OutputDataRate::Hz100,
    fifo_watermark_bytes: 32,
};

#[derive(Clone, Copy, Debug, Default)]
pub struct EmbassyMonotonicClock;

impl MonotonicClock for EmbassyMonotonicClock {
    fn now_ticks(&self) -> u64 {
        Instant::now().as_micros()
    }

    fn frequency_hz(&self) -> u32 {
        1_000_000
    }
}

/// Bounded adapter for Renode's legacy nRF52840 TWI model.
///
/// The physical nRF52840 TWIM peripheral uses EasyDMA, which is not modeled by
/// Renode's built-in NRF52840_I2C peripheral. This test-only adapter uses the
/// compatible legacy TWI register map at the same shared peripheral address.
/// It must not be used as a physical-board driver.
pub struct EmbassyI2cBus;

impl EmbassyI2cBus {
    pub fn new() -> Self {
        let twi = pac::TWI0;
        twi.enable().write_value(pac::twi::regs::Enable(0));
        twi.psel()
            .scl()
            .write_value(pac::shared::regs::Psel(4));
        twi.psel()
            .sda()
            .write_value(pac::shared::regs::Psel(3));
        twi.frequency()
            .write_value(pac::twi::regs::Frequency(0x0668_0000));
        twi.address()
            .write_value(pac::twi::regs::Address(ICM42686_I2C_ADDRESS_AD0_LOW as u32));
        twi.enable().write_value(pac::twi::regs::Enable(5));
        Self
    }

    fn address(address: I2cAddress) -> Result<u8, BusError<()>> {
        match address {
            I2cAddress::SevenBit(value) if (0x08..=0x77).contains(&value) => Ok(value),
            I2cAddress::SevenBit(_) => Err(BusError::InvalidArgument),
            I2cAddress::TenBit(_) => Err(BusError::Unsupported),
        }
    }

    fn validate(
        write_len: usize,
        read_len: usize,
        bounds: OperationBounds,
    ) -> Result<(), BusError<()>> {
        match bounds.validate_transfer(write_len, read_len) {
            Ok(()) => Ok(()),
            Err(BoundsError::InvalidBounds) => Err(BusError::InvalidArgument),
            Err(BoundsError::TransferTooLarge) => Err(BusError::TransferTooLarge),
        }
    }

    fn clear_error(twi: pac::twi::Twi) {
        let errors = twi.errorsrc().read();
        twi.errorsrc().write_value(errors);
        twi.events_error().write_value(0);
    }

    fn wait_for_event(
        twi: pac::twi::Twi,
        bounds: OperationBounds,
        mut ready: impl FnMut() -> bool,
    ) -> Result<(), BusError<()>> {
        let started = Instant::now();
        loop {
            if twi.events_error().read() != 0 {
                Self::clear_error(twi);
                return Err(BusError::Transport(()));
            }
            if ready() {
                return Ok(());
            }
            let elapsed = Instant::now()
                .as_micros()
                .saturating_sub(started.as_micros());
            if elapsed >= bounds.timeout_us as u64 {
                twi.tasks_stop().write_value(1);
                return Err(BusError::Timeout);
            }
        }
    }

    fn start_write(
        twi: pac::twi::Twi,
        address: u8,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<()>> {
        twi.address()
            .write_value(pac::twi::regs::Address(address as u32));
        Self::clear_error(twi);
        twi.events_txdsent().write_value(0);
        twi.events_stopped().write_value(0);
        twi.tasks_starttx().write_value(1);

        for byte in bytes {
            twi.events_txdsent().write_value(0);
            twi.txd()
                .write_value(pac::twi::regs::Txd(*byte as u32));
            Self::wait_for_event(twi, bounds, || twi.events_txdsent().read() != 0)?;
        }
        Ok(())
    }

    fn start_read(
        twi: pac::twi::Twi,
        address: u8,
        output: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<()>> {
        twi.address()
            .write_value(pac::twi::regs::Address(address as u32));
        Self::clear_error(twi);
        twi.events_rxdready().write_value(0);
        twi.events_stopped().write_value(0);
        twi.tasks_startrx().write_value(1);
        Self::wait_for_event(twi, bounds, || twi.events_rxdready().read() != 0)?;

        // Renode's legacy TWI model supplies the next queued byte synchronously
        // when RXD is read. Keep RXDREADY latched for this modeled transfer.
        for byte in output {
            *byte = twi.rxd().read().rxd();
        }
        Ok(())
    }

    fn stop(twi: pac::twi::Twi, bounds: OperationBounds) -> Result<(), BusError<()>> {
        twi.events_stopped().write_value(0);
        twi.tasks_stop().write_value(1);
        Self::wait_for_event(twi, bounds, || twi.events_stopped().read() != 0)
    }

    fn stop_best_effort(twi: pac::twi::Twi) {
        twi.events_error().write_value(0);
        twi.events_stopped().write_value(0);
        twi.tasks_stop().write_value(1);
    }
}

impl I2cBus for EmbassyI2cBus {
    type Error = ();

    fn write(
        &mut self,
        address: I2cAddress,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        Self::validate(bytes.len(), 0, bounds)?;
        if bytes.is_empty() {
            return Ok(());
        }
        let address = Self::address(address)?;
        let twi = pac::TWI0;
        let result = Self::start_write(twi, address, bytes, bounds)
            .and_then(|()| Self::stop(twi, bounds));
        if result.is_err() {
            Self::stop_best_effort(twi);
        }
        result
    }

    fn read(
        &mut self,
        address: I2cAddress,
        output: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        Self::validate(0, output.len(), bounds)?;
        if output.is_empty() {
            return Ok(());
        }
        let address = Self::address(address)?;
        let twi = pac::TWI0;
        let result = Self::start_read(twi, address, output, bounds)
            .and_then(|()| Self::stop(twi, bounds));
        if result.is_err() {
            Self::stop_best_effort(twi);
        }
        result
    }

    fn write_read(
        &mut self,
        address: I2cAddress,
        write: &[u8],
        read: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        Self::validate(write.len(), read.len(), bounds)?;
        if write.is_empty() {
            return self.read(address, read, bounds);
        }
        if read.is_empty() {
            return self.write(address, write, bounds);
        }
        let address = Self::address(address)?;
        let twi = pac::TWI0;
        let result = (|| {
            Self::start_write(twi, address, write, bounds)?;
            twi.events_suspended().write_value(0);
            twi.tasks_suspend().write_value(1);
            Self::wait_for_event(twi, bounds, || twi.events_suspended().read() != 0)?;
            Self::start_read(twi, address, read, bounds)?;
            Self::stop(twi, bounds)
        })();
        if result.is_err() {
            Self::stop_best_effort(twi);
        }
        result
    }
}

pub type RenodeIcm42686Driver =
    Icm42686Driver<Icm42686I2cTransport<EmbassyI2cBus>, EmbassyMonotonicClock>;

/// Restart the modeled sensor after a recoverable FIFO or transient bus fault.
/// Missing samples are handled by the acquisition scheduler and do not reset
/// the device; permanent configuration/identity faults remain fail-visible.
pub fn recover_after_fault(
    driver: &mut RenodeIcm42686Driver,
) -> Result<bool, DriverFault> {
    match driver.last_fault() {
        Some(
            DriverFault::InvalidFifoPacket
                | DriverFault::FifoOverrun
                | DriverFault::BusTimeout
                | DriverFault::BusCancelled
                | DriverFault::BusTransport,
        ) => {
            driver.recover()?;
            Ok(true)
        }
        _ => Ok(false),
    }
}

pub fn make_driver() -> Result<RenodeIcm42686Driver, DriverFault> {
    let transport = Icm42686I2cTransport::new(
        EmbassyI2cBus::new(),
        I2cAddress::SevenBit(ICM42686_I2C_ADDRESS_AD0_LOW),
        RENODE_IMU_BUS_FREQUENCY_HZ,
        RENODE_IMU_BOUNDS,
    )?;
    Icm42686Driver::new(transport, EmbassyMonotonicClock, 10_000)
}
