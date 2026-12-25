//! Deterministic host-only ICM-42686 SPI/FIFO software example; no physical IMU is accessed.
#![forbid(unsafe_code)]

use core::cell::Cell;
use helmet_core::InputStatus;
use helmet_drivers_imu_icm42686::{
    AccelFullScale, DriverFault, GyroFullScale, Icm42686Config, Icm42686ConfigMetadata,
    Icm42686Driver, Icm42686Identity, Icm42686Interface, Icm42686SpiTransport,
    OutputDataRate, RegisterIo, ICM42686_FIFO_CAPACITY_BYTES, ICM42686_FIFO_PACKET_BYTES,
    ICM42686_MAX_SPI_FREQUENCY_HZ, ICM42686_WHO_AM_I, REG_ACCEL_CONFIG0, REG_BANK_SEL,
    REG_DEVICE_CONFIG, REG_FIFO_COUNTH, REG_FIFO_COUNTL, REG_FIFO_DATA, REG_FIFO_LOST_PKT0,
    REG_FIFO_LOST_PKT1, REG_GYRO_CONFIG0, REG_INT_STATUS, REG_SIGNAL_PATH_RESET,
    REG_WHO_AM_I, DEVICE_CONFIG_SOFT_RESET, SIGNAL_PATH_RESET_FIFO_FLUSH,
};
use helmet_hal::bus::{BusError, OperationBounds, SpiBus, SpiConfig, SpiMode};
use helmet_hal::peripherals::MonotonicClock;
use helmet_hal::{ImuPort, ImuSample, SampleRead};
use std::collections::VecDeque;
use std::error::Error;
use std::fmt;

const SPI_CHIP_SELECT: u16 = 3;
const SPI_PROFILE_CONFIG: SpiConfig = SpiConfig {
    frequency_hz: 1_000_000,
    mode: SpiMode::Mode0,
    chip_select_active_low: true,
    chip_select_setup_us: 1,
    chip_select_hold_us: 1,
};
const SENSOR_CONFIG: Icm42686Config = Icm42686Config {
    configuration_id: 42,
    accel_full_scale: AccelFullScale::G16,
    gyro_full_scale: GyroFullScale::Dps2000,
    odr: OutputDataRate::Hz100,
    fifo_watermark_bytes: ICM42686_FIFO_PACKET_BYTES as u16,
};
const RESET_TIMEOUT_US: u32 = 10_000;
const SIMULATED_CLOCK_STEP_TICKS: u64 = 10_000;
const FIFO_TIMESTAMP_DELTA_TICKS: u16 = 586;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Stage1RawSample {
    sequence: u64,
    timestamp_us: u64,
    acceleration_counts: [i16; 3],
    angular_rate_counts: [i16; 3],
    configuration_id: u32,
}

const STAGE1_RAW_SAMPLES: [Stage1RawSample; 6] = [
    Stage1RawSample {
        sequence: 0,
        timestamp_us: 0,
        acceleration_counts: [0, 0, 16_000],
        angular_rate_counts: [0, 0, 0],
        configuration_id: 42,
    },
    Stage1RawSample {
        sequence: 1,
        timestamp_us: 10_000,
        acceleration_counts: [0, 0, 800],
        angular_rate_counts: [0, 0, 0],
        configuration_id: 42,
    },
    Stage1RawSample {
        sequence: 2,
        timestamp_us: 20_000,
        acceleration_counts: [0, 0, 800],
        angular_rate_counts: [0, 0, 0],
        configuration_id: 42,
    },
    Stage1RawSample {
        sequence: 3,
        timestamp_us: 30_000,
        acceleration_counts: [0, 0, 24_000],
        angular_rate_counts: [0, 0, 12_000],
        configuration_id: 42,
    },
    Stage1RawSample {
        sequence: 4,
        timestamp_us: 40_000,
        acceleration_counts: [0, 0, 16_000],
        angular_rate_counts: [0, 0, 0],
        configuration_id: 42,
    },
    Stage1RawSample {
        sequence: 5,
        timestamp_us: 50_000,
        acceleration_counts: [0, 0, 16_000],
        angular_rate_counts: [0, 0, 0],
        configuration_id: 42,
    },
];

fn operation_bounds(max_bytes: usize) -> OperationBounds {
    OperationBounds::new(max_bytes, 1_000).expect("fixed SPI operation bounds are valid")
}

fn fifo_packet(sample: Stage1RawSample, header: u8) -> [u8; ICM42686_FIFO_PACKET_BYTES] {
    let mut packet = [0u8; ICM42686_FIFO_PACKET_BYTES];
    packet[0] = header;
    for axis in 0..3 {
        let acceleration = sample.acceleration_counts[axis].to_be_bytes();
        let angular_rate = sample.angular_rate_counts[axis].to_be_bytes();
        let acceleration_offset = 1 + axis * 2;
        let angular_rate_offset = 7 + axis * 2;
        packet[acceleration_offset..acceleration_offset + 2].copy_from_slice(&acceleration);
        packet[angular_rate_offset..angular_rate_offset + 2].copy_from_slice(&angular_rate);
    }
    packet[13] = 25;
    packet[14..16].copy_from_slice(&FIFO_TIMESTAMP_DELTA_TICKS.to_be_bytes());
    packet
}

fn stage1_fifo_packets() -> Vec<[u8; ICM42686_FIFO_PACKET_BYTES]> {
    let mut packets = Vec::with_capacity(STAGE1_RAW_SAMPLES.len() + 1);
    // The driver discards this ODR-change marker before exposing data samples.
    packets.push(fifo_packet(STAGE1_RAW_SAMPLES[0], 0x69));
    packets.extend(
        STAGE1_RAW_SAMPLES
            .iter()
            .copied()
            .map(|sample| fifo_packet(sample, 0x68)),
    );
    packets
}

struct SimulatedIcm42686Device {
    banks: [[u8; 256]; 5],
    bank: u8,
    fifo: VecDeque<[u8; ICM42686_FIFO_PACKET_BYTES]>,
    post_start_packets: VecDeque<[u8; ICM42686_FIFO_PACKET_BYTES]>,
    count_latch: u16,
    lost_packets: u16,
    interrupt_status: u8,
    target_gyro_config0: u8,
    target_accel_config0: u8,
    fifo_activated: bool,
}

impl SimulatedIcm42686Device {
    fn new(
        config: Icm42686Config,
        post_start_packets: Vec<[u8; ICM42686_FIFO_PACKET_BYTES]>,
    ) -> Self {
        let mut device = Self {
            banks: [[0; 256]; 5],
            bank: 0,
            fifo: VecDeque::new(),
            post_start_packets: post_start_packets.into_iter().collect(),
            count_latch: 0,
            lost_packets: 0,
            interrupt_status: 0,
            target_gyro_config0: config.gyro_config0(),
            target_accel_config0: config.accel_config0(),
            fifo_activated: false,
        };
        device.banks[0][REG_WHO_AM_I as usize] = ICM42686_WHO_AM_I;
        device
    }

    fn activate_fifo_after_requested_odr(&mut self) {
        if !self.fifo_activated
            && self.banks[0][REG_GYRO_CONFIG0 as usize] == self.target_gyro_config0
            && self.banks[0][REG_ACCEL_CONFIG0 as usize] == self.target_accel_config0
        {
            self.fifo.append(&mut self.post_start_packets);
            self.fifo_activated = true;
        }
    }

    fn read_register(&mut self, register: u8) -> Result<u8, BusError<core::convert::Infallible>> {
        match register {
            REG_BANK_SEL => Ok(self.bank),
            REG_FIFO_COUNTL => {
                self.activate_fifo_after_requested_odr();
                self.count_latch =
                    (self.fifo.len() * ICM42686_FIFO_PACKET_BYTES) as u16;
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
    ) -> Result<(), BusError<core::convert::Infallible>> {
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
    ) -> Result<(), BusError<core::convert::Infallible>> {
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
                self.count_latch = 0;
                self.lost_packets = 0;
                self.interrupt_status = 0;
                self.fifo_activated = false;
            }
            REG_SIGNAL_PATH_RESET if value & SIGNAL_PATH_RESET_FIFO_FLUSH != 0 => {
                self.fifo.clear();
                self.banks[self.bank as usize][register as usize] = 0;
            }
            _ => self.banks[self.bank as usize][register as usize] = value,
        }
        Ok(())
    }
}

struct SimulatedSpiBus {
    device: SimulatedIcm42686Device,
    configured: Option<SpiConfig>,
}

impl SimulatedSpiBus {
    fn new(
        config: Icm42686Config,
        packets: Vec<[u8; ICM42686_FIFO_PACKET_BYTES]>,
    ) -> Self {
        Self {
            device: SimulatedIcm42686Device::new(config, packets),
            configured: None,
        }
    }
}

impl SpiBus for SimulatedSpiBus {
    type Error = core::convert::Infallible;

    fn configure(
        &mut self,
        config: SpiConfig,
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if config != SPI_PROFILE_CONFIG
            || bounds.max_bytes < ICM42686_FIFO_PACKET_BYTES + 1
            || bounds.timeout_us == 0
        {
            return Err(BusError::InvalidArgument);
        }
        self.configured = Some(config);
        Ok(())
    }

    fn transfer(
        &mut self,
        chip_select: u16,
        tx: &[u8],
        rx: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if self.configured != Some(SPI_PROFILE_CONFIG)
            || chip_select != SPI_CHIP_SELECT
            || tx.len() != rx.len()
            || tx.len() < 2
        {
            return Err(BusError::InvalidArgument);
        }
        bounds
            .validate_transfer(tx.len(), rx.len())
            .map_err(|_| BusError::TransferTooLarge)?;
        let register = tx[0] & 0x7F;
        if tx[0] & 0x80 != 0 {
            self.device.read_registers(register, &mut rx[1..])
        } else {
            self.device.write_register(register, tx[1])
        }
    }
}

struct SimulatedClock {
    ticks: Cell<u64>,
    step_ticks: u64,
}

impl SimulatedClock {
    fn new(step_ticks: u64) -> Self {
        Self {
            ticks: Cell::new(0),
            step_ticks,
        }
    }
}

impl MonotonicClock for SimulatedClock {
    fn now_ticks(&self) -> u64 {
        let now = self.ticks.get();
        self.ticks.set(now.saturating_add(self.step_ticks));
        now
    }

    fn frequency_hz(&self) -> u32 {
        1_000_000
    }
}

#[derive(Debug)]
enum ExampleError {
    Driver(DriverFault),
    MissingSamples,
    UnexpectedStatus(InputStatus),
    FixtureMismatch,
}

impl From<DriverFault> for ExampleError {
    fn from(value: DriverFault) -> Self {
        Self::Driver(value)
    }
}

impl fmt::Display for ExampleError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "ICM-42686 example failed: {self:?}")
    }
}

impl Error for ExampleError {}

#[derive(Debug)]
struct DemoReport {
    identity: Icm42686Identity,
    configuration: Icm42686ConfigMetadata,
    samples: Vec<ImuSample>,
    temperature_raw: Option<i8>,
}

fn run_demo() -> Result<DemoReport, ExampleError> {
    let bus = SimulatedSpiBus::new(SENSOR_CONFIG, stage1_fifo_packets());
    let transport = Icm42686SpiTransport::new(
        bus,
        SPI_CHIP_SELECT,
        SPI_PROFILE_CONFIG,
        operation_bounds(32),
    )?;
    let clock = SimulatedClock::new(SIMULATED_CLOCK_STEP_TICKS);
    let mut driver = Icm42686Driver::new(transport, clock, RESET_TIMEOUT_US)?;

    let identity = driver.probe()?;
    if identity.who_am_i != ICM42686_WHO_AM_I
        || identity.interface != Icm42686Interface::Spi
        || identity.bus_frequency_hz != SPI_PROFILE_CONFIG.frequency_hz
    {
        return Err(ExampleError::FixtureMismatch);
    }
    driver.configure(SENSOR_CONFIG)?;
    driver.start()?;

    let mut samples = Vec::with_capacity(STAGE1_RAW_SAMPLES.len());
    for _ in 0..24 {
        match driver.read() {
            SampleRead::Sample(sample) => samples.push(sample),
            SampleRead::Unavailable(InputStatus::Missing) => {}
            SampleRead::Unavailable(status) => {
                return Err(ExampleError::UnexpectedStatus(status));
            }
        }
        if samples.len() == STAGE1_RAW_SAMPLES.len() {
            break;
        }
    }
    if samples.len() != STAGE1_RAW_SAMPLES.len() {
        return Err(ExampleError::MissingSamples);
    }

    for (sample, fixture) in samples.iter().zip(STAGE1_RAW_SAMPLES) {
        if sample.metadata.sequence.0 != fixture.sequence
            || sample.acceleration_counts != fixture.acceleration_counts
            || sample.angular_rate_counts != fixture.angular_rate_counts
            || sample.configuration_id != fixture.configuration_id
            || sample.metadata.status != InputStatus::Valid
        {
            return Err(ExampleError::FixtureMismatch);
        }
    }

    let configuration = driver
        .configuration_metadata()
        .ok_or(ExampleError::FixtureMismatch)?;
    let temperature_raw = driver.last_temperature_raw();
    driver.stop()?;

    Ok(DemoReport {
        identity,
        configuration,
        samples,
        temperature_raw,
    })
}

fn main() -> Result<(), ExampleError> {
    let report = run_demo()?;
    println!("sensor=ICM-42686-P");
    println!("transport=SPI");
    println!("spi_profile=host-sim-mode0-1mhz");
    println!("spi_chip_select={SPI_CHIP_SELECT}");
    println!("who_am_i=0x{:02X}", report.identity.who_am_i);
    println!("bus_frequency_hz={}", report.identity.bus_frequency_hz);
    println!("configuration_id={}", report.configuration.configuration_id);
    println!("accel_full_scale_g={}", report.configuration.accel_full_scale_g);
    println!(
        "gyro_full_scale_dps_x100={}",
        report.configuration.gyro_full_scale_dps_x100
    );
    println!("odr_millihz={}", report.configuration.odr_millihz);
    println!("fifo_packet_bytes={}", report.configuration.fifo_packet_bytes);
    println!("fifo_capacity_bytes={}", report.configuration.fifo_capacity_bytes);
    println!("fifo_burst_limit_bytes={ICM42686_FIFO_PACKET_BYTES}");
    println!("temperature_raw={:?}", report.temperature_raw);
    println!("motion_scenario=stage1-fall-v1");
    println!("ground_truth_consumed_by_driver=false");
    println!("sample_count={}", report.samples.len());
    println!("evidence_scope=SOFTWARE_SIMULATION_ONLY");
    println!("physical_imu=UNVERIFIED");
    println!("fall_detection=NOT_EVALUATED");
    for (index, sample) in report.samples.iter().enumerate() {
        let fixture = STAGE1_RAW_SAMPLES[index];
        println!("sample_{index}_sequence={}", sample.metadata.sequence.0);
        println!("sample_{index}_stage1_timestamp_us={}", fixture.timestamp_us);
        println!(
            "sample_{index}_driver_timestamp_us={}",
            sample.metadata.timestamp.0
        );
        println!("sample_{index}_accel_counts={:?}", sample.acceleration_counts);
        println!("sample_{index}_gyro_counts={:?}", sample.angular_rate_counts);
        println!("sample_{index}_status={:?}", sample.metadata.status);
        println!("sample_{index}_configuration_id={}", sample.configuration_id);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_imu_example_builds_without_physical_sensor() {
        let report = run_demo().expect("host SPI/FIFO simulation completes");
        assert_eq!(report.identity.who_am_i, ICM42686_WHO_AM_I);
        assert_eq!(report.identity.interface, Icm42686Interface::Spi);
        assert_eq!(report.identity.bus_frequency_hz, 1_000_000);
        assert_eq!(report.samples.len(), STAGE1_RAW_SAMPLES.len());
        assert_eq!(SPI_PROFILE_CONFIG.frequency_hz, 1_000_000);
        assert_eq!(report.configuration.fifo_packet_bytes as usize, ICM42686_FIFO_PACKET_BYTES);
    }

    #[test]
    fn test_accel_gyro_samples_use_shared_raw_contract() {
        let report = run_demo().expect("raw sample scenario completes");
        let mut previous_timestamp = None;
        for (sample, fixture) in report.samples.iter().zip(STAGE1_RAW_SAMPLES) {
            assert_eq!(sample.acceleration_counts, fixture.acceleration_counts);
            assert_eq!(sample.angular_rate_counts, fixture.angular_rate_counts);
            assert_eq!(sample.metadata.sequence.0, fixture.sequence);
            assert_eq!(sample.configuration_id, fixture.configuration_id);
            assert_eq!(sample.metadata.status, InputStatus::Valid);
            if let Some(previous) = previous_timestamp {
                assert!(sample.metadata.timestamp.0 > previous);
            }
            previous_timestamp = Some(sample.metadata.timestamp.0);
        }
    }

    #[test]
    fn test_spi_configuration_is_profile_bound_and_validated() {
        assert!(SPI_PROFILE_CONFIG.is_valid());
        assert!(SPI_PROFILE_CONFIG.frequency_hz <= ICM42686_MAX_SPI_FREQUENCY_HZ);
        assert_eq!(SPI_PROFILE_CONFIG.mode, SpiMode::Mode0);
        assert!(SPI_PROFILE_CONFIG.chip_select_active_low);

        let invalid_frequency = SpiConfig {
            frequency_hz: ICM42686_MAX_SPI_FREQUENCY_HZ + 1,
            ..SPI_PROFILE_CONFIG
        };
        assert_eq!(
            Icm42686SpiTransport::new(
                SimulatedSpiBus::new(SENSOR_CONFIG, Vec::new()),
                SPI_CHIP_SELECT,
                invalid_frequency,
                operation_bounds(32),
            )
            .err(),
            Some(DriverFault::InvalidSpiConfiguration)
        );

        let invalid_mode = SpiConfig {
            mode: SpiMode::Mode1,
            ..SPI_PROFILE_CONFIG
        };
        assert_eq!(
            Icm42686SpiTransport::new(
                SimulatedSpiBus::new(SENSOR_CONFIG, Vec::new()),
                SPI_CHIP_SELECT,
                invalid_mode,
                operation_bounds(32),
            )
            .err(),
            Some(DriverFault::InvalidSpiConfiguration)
        );

        let invalid_chip_select_polarity = SpiConfig {
            chip_select_active_low: false,
            ..SPI_PROFILE_CONFIG
        };
        assert_eq!(
            Icm42686SpiTransport::new(
                SimulatedSpiBus::new(SENSOR_CONFIG, Vec::new()),
                SPI_CHIP_SELECT,
                invalid_chip_select_polarity,
                operation_bounds(32),
            )
            .err(),
            Some(DriverFault::InvalidSpiConfiguration)
        );

        assert_eq!(
            Icm42686SpiTransport::new(
                SimulatedSpiBus::new(SENSOR_CONFIG, Vec::new()),
                SPI_CHIP_SELECT,
                SPI_PROFILE_CONFIG,
                operation_bounds(16),
            )
            .err(),
            Some(DriverFault::InvalidBounds)
        );
    }

    #[test]
    fn test_fifo_burst_limits_are_enforced() {
        let mut transport = Icm42686SpiTransport::new(
            SimulatedSpiBus::new(SENSOR_CONFIG, Vec::new()),
            SPI_CHIP_SELECT,
            SPI_PROFILE_CONFIG,
            operation_bounds(ICM42686_FIFO_PACKET_BYTES + 1),
        )
        .expect("one FIFO packet plus command byte fits");
        let mut oversized_burst = [0u8; ICM42686_FIFO_PACKET_BYTES + 1];
        assert_eq!(
            transport.read_registers(REG_FIFO_DATA, &mut oversized_burst),
            Err(DriverFault::TransferTooLarge)
        );

        let invalid_watermark = Icm42686Config {
            fifo_watermark_bytes: ICM42686_FIFO_PACKET_BYTES as u16 + 1,
            ..SENSOR_CONFIG
        };
        assert!(!invalid_watermark.is_valid());
        let oversized_watermark = Icm42686Config {
            fifo_watermark_bytes: (ICM42686_FIFO_CAPACITY_BYTES + ICM42686_FIFO_PACKET_BYTES)
                as u16,
            ..SENSOR_CONFIG
        };
        assert!(!oversized_watermark.is_valid());
    }
}
