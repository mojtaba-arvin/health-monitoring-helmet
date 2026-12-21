//! Renode-only Embassy adapter for the product ICM-42686 driver.
//!
//! This adapter is intentionally scoped to the deterministic Renode target.
//! It uses bounded synchronous TWIM transfers against the local modeled I2C
//! slave; it is not a physical-board BSP or a claim of hardware validation.

use embassy_nrf::twim::Twim;
use embassy_time::{Duration, Instant};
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

pub struct EmbassyI2cBus<'d> {
    twim: Twim<'d>,
}

impl<'d> EmbassyI2cBus<'d> {
    pub fn new(twim: Twim<'d>) -> Self {
        Self { twim }
    }

    fn address(address: I2cAddress) -> Result<u8, BusError<embassy_nrf::twim::Error>> {
        match address {
            I2cAddress::SevenBit(value) => Ok(value),
            I2cAddress::TenBit(_) => Err(BusError::Unsupported),
        }
    }

    fn validate(
        write_len: usize,
        read_len: usize,
        bounds: OperationBounds,
    ) -> Result<(), BusError<embassy_nrf::twim::Error>> {
        match bounds.validate_transfer(write_len, read_len) {
            Ok(()) => Ok(()),
            Err(BoundsError::InvalidBounds) => Err(BusError::Timeout),
            Err(BoundsError::TransferTooLarge) => Err(BusError::TransferTooLarge),
        }
    }

    fn check_deadline(
        started: Instant,
        bounds: OperationBounds,
    ) -> Result<(), BusError<embassy_nrf::twim::Error>> {
        let elapsed = Instant::now().as_micros().saturating_sub(started.as_micros());
        if elapsed > bounds.timeout_us as u64 {
            return Err(BusError::Timeout);
        }
        Ok(())
    }
}

impl I2cBus for EmbassyI2cBus<'_> {
    type Error = embassy_nrf::twim::Error;

    fn write(
        &mut self,
        address: I2cAddress,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        Self::validate(bytes.len(), 0, bounds)?;
        let address = Self::address(address)?;
        let started = Instant::now();
        let result = self
            .twim
            .blocking_write_timeout(address, bytes, Duration::from_micros(bounds.timeout_us as u64))
            .map_err(BusError::Transport);
        Self::check_deadline(started, bounds)?;
        result
    }

    fn read(
        &mut self,
        address: I2cAddress,
        bytes: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        Self::validate(0, bytes.len(), bounds)?;
        let address = Self::address(address)?;
        let started = Instant::now();
        let result = self
            .twim
            .blocking_read_timeout(address, bytes, Duration::from_micros(bounds.timeout_us as u64))
            .map_err(BusError::Transport);
        Self::check_deadline(started, bounds)?;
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
        let address = Self::address(address)?;
        let started = Instant::now();
        let result = self
            .twim
            .blocking_write_read_timeout(address, write, read, Duration::from_micros(bounds.timeout_us as u64))
            .map_err(BusError::Transport);
        Self::check_deadline(started, bounds)?;
        result
    }
}

pub type RenodeIcm42686Driver<'d> =
    Icm42686Driver<Icm42686I2cTransport<EmbassyI2cBus<'d>>, EmbassyMonotonicClock>;

/// Restart the modeled sensor after a recoverable FIFO or transient bus fault.
/// Missing samples are handled by the acquisition scheduler and do not reset
/// the device; permanent configuration/identity faults remain fail-visible.
pub fn recover_after_fault<'d>(
    driver: &mut RenodeIcm42686Driver<'d>,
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

pub fn make_driver<'d>(
    twim: Twim<'d>,
) -> Result<RenodeIcm42686Driver<'d>, DriverFault> {
    let transport = Icm42686I2cTransport::new(
        EmbassyI2cBus::new(twim),
        I2cAddress::SevenBit(ICM42686_I2C_ADDRESS_AD0_LOW),
        RENODE_IMU_BUS_FREQUENCY_HZ,
        RENODE_IMU_BOUNDS,
    )?;
    Icm42686Driver::new(transport, EmbassyMonotonicClock, 10_000)
}
