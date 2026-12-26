//! Deterministic host-only MAX86141 raw PPG SPI/FIFO example; no physical sensor is accessed.
#![forbid(unsafe_code)]

use core::cell::Cell;
use helmet_core::InputStatus;
use helmet_drivers_ppg_max86141::{
    DeviceIdentity, DriverFault, Max86141Driver, OpticalConfig, TransportConfig,
    DATASHEET_REVISION, MAX86141_PART_ID, MAX_FIFO_TRANSFER_BYTES, MAX_FIFO_WORDS,
};
use helmet_hal::bus::{BusError, OperationBounds, SpiBus, SpiConfig, SpiMode};
use helmet_hal::peripherals::MonotonicClock;
use helmet_hal::{PpgPort, PpgSample, SampleRead};
use std::cell::RefCell;
use std::convert::Infallible;
use std::error::Error;
use std::fmt::{self, Write};
use std::rc::Rc;

// These addresses/command bits mirror the MAX86141 Rev. 5 register contract.
// The production driver keeps its register constants private.
const REG_FIFO_OVERFLOW_COUNTER: u8 = 0x06;
const REG_FIFO_DATA_COUNT: u8 = 0x07;
const REG_FIFO_DATA: u8 = 0x08;
const REG_FIFO_CONFIG_2: u8 = 0x0A;
const REG_SYSTEM_CONTROL_1: u8 = 0x0D;
const REG_REVISION_ID: u8 = 0xFE;
const REG_PART_ID: u8 = 0xFF;
const RESET_BIT: u8 = 1 << 0;
const FLUSH_FIFO_BIT: u8 = 1 << 4;
const READ_COMMAND: u8 = 0xFF;
const WRITE_COMMAND: u8 = 0x00;

const SPI_CHIP_SELECT: u16 = 1;
const SPI_PROFILE: SpiConfig = SpiConfig {
    frequency_hz: 1_000_000,
    mode: SpiMode::Mode0,
    chip_select_active_low: true,
    chip_select_setup_us: 1,
    chip_select_hold_us: 1,
};
const TRANSPORT: TransportConfig = TransportConfig {
    chip_select: SPI_CHIP_SELECT,
    spi: SPI_PROFILE,
    bounds: OperationBounds {
        max_bytes: MAX_FIFO_TRANSFER_BYTES,
        timeout_us: 1_000,
    },
};
const OPTICAL_CONFIG: OpticalConfig = OpticalConfig {
    configuration_id: 42,
    ppg_config_1: 0x00,
    ppg_config_2: 0x00,
    fifo_almost_full_threshold: 0x20,
    led_sequence_registers: [0x71, 0x00, 0x00],
    led_current_registers: [0x00, 0x00, 0x00],
};

const fn fifo_word(tag: u8, raw_count: u32) -> u32 {
    ((tag as u32) << 19) | (raw_count & 0x7_FFFF)
}

const FIFO_WORDS: [u32; 3] = [
    fifo_word(1, 0x12345),
    fifo_word(7, 0x54321),
    fifo_word(2, 0x7FFFF),
];

type MockHandle = Rc<RefCell<MockDeviceState>>;

struct MockDeviceState {
    registers: [u8; 256],
    fifo: Vec<u8>,
    post_start_words: Vec<u32>,
    configured: bool,
    fail_next_transfer: bool,
    reset_self_clears: bool,
}

impl MockDeviceState {
    fn new(post_start_words: Vec<u32>) -> Self {
        let mut registers = [0; 256];
        registers[REG_PART_ID as usize] = MAX86141_PART_ID;
        registers[REG_REVISION_ID as usize] = 0x01;
        Self {
            registers,
            fifo: Vec::new(),
            post_start_words,
            configured: false,
            fail_next_transfer: false,
            reset_self_clears: true,
        }
    }

    fn load_words(&mut self, words: &[u32]) {
        self.fifo.clear();
        for word in words.iter().copied().take(MAX_FIFO_WORDS) {
            self.fifo.push((word >> 16) as u8);
            self.fifo.push((word >> 8) as u8);
            self.fifo.push(word as u8);
        }
        self.registers[REG_FIFO_DATA_COUNT as usize] =
            (self.fifo.len() / 3).min(MAX_FIFO_WORDS) as u8;
    }

    fn write_register(&mut self, address: u8, value: u8) {
        if address == REG_SYSTEM_CONTROL_1 && value & RESET_BIT != 0 {
            self.registers[address as usize] = if self.reset_self_clears {
                value & !RESET_BIT
            } else {
                value
            };
            return;
        }
        if address == REG_FIFO_CONFIG_2 && value & FLUSH_FIFO_BIT != 0 {
            self.fifo.clear();
            self.registers[REG_FIFO_DATA_COUNT as usize] = 0;
            self.registers[REG_FIFO_OVERFLOW_COUNTER as usize] = 0;
            self.registers[address as usize] = value;
            return;
        }
        if address == REG_SYSTEM_CONTROL_1 && value == 0 {
            self.registers[address as usize] = 0;
            let words = core::mem::take(&mut self.post_start_words);
            self.load_words(&words);
            return;
        }
        self.registers[address as usize] = value;
    }
}

struct MockSpiBus {
    state: MockHandle,
}

impl MockSpiBus {
    fn new(post_start_words: Vec<u32>) -> (Self, MockHandle) {
        let state = Rc::new(RefCell::new(MockDeviceState::new(post_start_words)));
        (Self { state: state.clone() }, state)
    }
}

impl SpiBus for MockSpiBus {
    type Error = Infallible;

    fn configure(
        &mut self,
        config: SpiConfig,
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if config != SPI_PROFILE
            || bounds.max_bytes < MAX_FIFO_TRANSFER_BYTES
            || bounds.timeout_us == 0
        {
            return Err(BusError::InvalidArgument);
        }
        self.state.borrow_mut().configured = true;
        Ok(())
    }

    fn transfer(
        &mut self,
        chip_select: u16,
        tx: &[u8],
        rx: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if chip_select != SPI_CHIP_SELECT || tx.len() != rx.len() || tx.len() < 3 {
            return Err(BusError::InvalidArgument);
        }
        bounds
            .validate_transfer(tx.len(), rx.len())
            .map_err(|_| BusError::TransferTooLarge)?;
        if tx.len() > MAX_FIFO_TRANSFER_BYTES {
            return Err(BusError::TransferTooLarge);
        }

        let mut state = self.state.borrow_mut();
        if !state.configured {
            return Err(BusError::InvalidArgument);
        }
        if state.fail_next_transfer {
            state.fail_next_transfer = false;
            return Err(BusError::Timeout);
        }
        rx.fill(0);

        if tx[0] == REG_FIFO_DATA && tx[1] == READ_COMMAND && tx.len() > 3 {
            let bytes = tx.len() - 2;
            if bytes > state.fifo.len() {
                return Err(BusError::InvalidArgument);
            }
            rx[2..].copy_from_slice(&state.fifo[..bytes]);
            state.fifo.clear();
            state.registers[REG_FIFO_DATA_COUNT as usize] = 0;
            state.registers[REG_FIFO_OVERFLOW_COUNTER as usize] = 0;
            return Ok(());
        }

        match tx[1] {
            READ_COMMAND => rx[2] = state.registers[tx[0] as usize],
            WRITE_COMMAND => state.write_register(tx[0], tx[2]),
            _ => return Err(BusError::InvalidArgument),
        }
        Ok(())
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
}

impl From<DriverFault> for ExampleError {
    fn from(value: DriverFault) -> Self {
        Self::Driver(value)
    }
}

impl fmt::Display for ExampleError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "MAX86141 example failed: {self:?}")
    }
}

impl Error for ExampleError {}

struct DemoReport {
    identity: DeviceIdentity,
    samples: Vec<PpgSample>,
}

fn new_driver(
    words: Vec<u32>,
) -> Result<(Max86141Driver<MockSpiBus, SimulatedClock>, MockHandle), DriverFault> {
    let (bus, handle) = MockSpiBus::new(words);
    let driver = Max86141Driver::new(bus, SimulatedClock::new(1), TRANSPORT)?;
    Ok((driver, handle))
}

fn ready_driver(
    words: Vec<u32>,
) -> Result<(Max86141Driver<MockSpiBus, SimulatedClock>, MockHandle), DriverFault> {
    let (mut driver, handle) = new_driver(words)?;
    driver.probe()?;
    driver.reset()?;
    driver.configure(OPTICAL_CONFIG)?;
    driver.start()?;
    Ok((driver, handle))
}

fn run_demo() -> Result<DemoReport, ExampleError> {
    let (mut driver, _handle) = ready_driver(FIFO_WORDS.to_vec())?;
    let identity = driver.identity().ok_or(ExampleError::MissingSamples)?;
    if identity.part_id != MAX86141_PART_ID {
        return Err(ExampleError::MissingSamples);
    }

    let mut samples = Vec::with_capacity(FIFO_WORDS.len());
    for _ in 0..=FIFO_WORDS.len() {
        match driver.read() {
            SampleRead::Sample(sample) => samples.push(sample),
            SampleRead::Unavailable(InputStatus::Missing) => break,
            SampleRead::Unavailable(status) => {
                return Err(ExampleError::UnexpectedStatus(status));
            }
        }
        if samples.len() == FIFO_WORDS.len() {
            break;
        }
    }
    if samples.len() != FIFO_WORDS.len() {
        return Err(ExampleError::MissingSamples);
    }
    driver.stop()?;
    Ok(DemoReport { identity, samples })
}

fn render_report(report: &DemoReport) -> String {
    let mut output = String::new();
    writeln!(&mut output, "sensor=MAX86141").expect("String writes cannot fail");
    writeln!(&mut output, "datasheet_revision={DATASHEET_REVISION}").expect("String writes cannot fail");
    writeln!(&mut output, "part_id=0x{:02X}", report.identity.part_id).expect("String writes cannot fail");
    writeln!(&mut output, "revision_id=0x{:02X}", report.identity.revision_id).expect("String writes cannot fail");
    writeln!(&mut output, "transport=SPI").expect("String writes cannot fail");
    writeln!(&mut output, "spi_profile=host-sim-mode0-1mhz").expect("String writes cannot fail");
    writeln!(&mut output, "spi_chip_select={SPI_CHIP_SELECT}").expect("String writes cannot fail");
    writeln!(&mut output, "configuration_id={}", OPTICAL_CONFIG.configuration_id).expect("String writes cannot fail");
    writeln!(&mut output, "fifo_word_bytes=3").expect("String writes cannot fail");
    writeln!(&mut output, "max_fifo_words={MAX_FIFO_WORDS}").expect("String writes cannot fail");
    writeln!(&mut output, "max_fifo_transfer_bytes={MAX_FIFO_TRANSFER_BYTES}").expect("String writes cannot fail");
    writeln!(&mut output, "sample_count={}", report.samples.len()).expect("String writes cannot fail");
    writeln!(&mut output, "evidence_scope=SOFTWARE_SIMULATION_ONLY").expect("String writes cannot fail");
    writeln!(&mut output, "physical_ppg=UNVERIFIED").expect("String writes cannot fail");
    writeln!(&mut output, "physiological_accuracy=NOT_CLAIMED").expect("String writes cannot fail");
    writeln!(&mut output, "heart_rate_bpm=NOT_DERIVED").expect("String writes cannot fail");
    writeln!(&mut output, "spo2_percent=NOT_DERIVED").expect("String writes cannot fail");
    for (index, sample) in report.samples.iter().enumerate() {
        writeln!(&mut output, "sample_{index}_channel_id={}", sample.channel_id).expect("String writes cannot fail");
        writeln!(&mut output, "sample_{index}_led_slot_id={}", sample.led_slot_id).expect("String writes cannot fail");
        writeln!(&mut output, "sample_{index}_raw_count={}", sample.raw_count).expect("String writes cannot fail");
        writeln!(&mut output, "sample_{index}_status={:?}", sample.metadata.status).expect("String writes cannot fail");
        writeln!(&mut output, "sample_{index}_sequence={}", sample.metadata.sequence.0).expect("String writes cannot fail");
        writeln!(&mut output, "sample_{index}_timestamp_us={}", sample.metadata.timestamp.0).expect("String writes cannot fail");
        writeln!(&mut output, "sample_{index}_configuration_id={}", sample.configuration_id).expect("String writes cannot fail");
    }
    output
}

fn main() -> Result<(), ExampleError> {
    let report = run_demo()?;
    print!("{}", render_report(&report));
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_ppg_example_builds_for_supported_targets_without_sensor() {
        let report = run_demo().expect("host-only MAX86141 SPI/FIFO example completes");
        assert_eq!(report.identity.part_id, MAX86141_PART_ID);
        assert_eq!(report.identity.revision_id, 0x01);
        assert_eq!(report.samples.len(), FIFO_WORDS.len());
        assert_eq!(report.samples[0].metadata.status, InputStatus::Valid);
        assert_eq!(report.samples[2].metadata.status, InputStatus::Saturated);
    }

    #[test]
    fn test_example_uses_raw_fifo_and_quality_status_contract() {
        let report = run_demo().expect("raw FIFO fixture completes");
        let expected = [
            (1, 1, 0x12345, InputStatus::Valid),
            (2, 1, 0x54321, InputStatus::Valid),
            (1, 2, 0x7FFFF, InputStatus::Saturated),
        ];
        let mut previous_timestamp = None;
        for (index, (sample, expected)) in report.samples.iter().zip(expected).enumerate() {
            assert_eq!(
                (sample.channel_id, sample.led_slot_id, sample.raw_count, sample.metadata.status),
                expected
            );
            assert_eq!(sample.configuration_id, OPTICAL_CONFIG.configuration_id);
            assert_eq!(sample.metadata.sequence.0, index as u64);
            if let Some(previous) = previous_timestamp {
                assert!(sample.metadata.timestamp.0 > previous);
            }
            previous_timestamp = Some(sample.metadata.timestamp.0);
        }
    }

    #[test]
    fn test_example_has_mock_register_and_fault_fixtures() {
        // Part-ID mismatch.
        let (bus, handle) = MockSpiBus::new(Vec::new());
        handle.borrow_mut().registers[REG_PART_ID as usize] = 0x24;
        let mut driver = Max86141Driver::new(bus, SimulatedClock::new(1), TRANSPORT)
            .expect("valid host transport");
        assert_eq!(driver.probe(), Err(DriverFault::PartIdMismatch(0x24)));

        // Reset bit that never self-clears.
        let (mut driver, handle) = new_driver(Vec::new()).expect("valid host transport");
        driver.probe().expect("device identity");
        handle.borrow_mut().reset_self_clears = false;
        assert_eq!(driver.reset(), Err(DriverFault::ResetTimeout));

        // FIFO overflow is flushed and surfaced as an explicit quality state.
        let (mut driver, handle) =
            ready_driver(vec![fifo_word(1, 0x12345)]).expect("ready host fixture");
        handle.borrow_mut().registers[REG_FIFO_OVERFLOW_COUNTER as usize] = 1;
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::FifoOverrun)
        );
        assert_eq!(driver.last_fault(), Some(DriverFault::FifoOverflow(1)));

        // Unsupported FIFO tags fail closed.
        let (mut driver, _) =
            ready_driver(vec![fifo_word(31, 0x12345)]).expect("ready host fixture");
        assert_eq!(driver.read(), SampleRead::Unavailable(InputStatus::Invalid));
        assert_eq!(driver.last_fault(), Some(DriverFault::UnsupportedTag(31)));

        // A transport timeout is not converted into a valid optical sample.
        let (mut driver, handle) =
            ready_driver(vec![fifo_word(1, 0x12345)]).expect("ready host fixture");
        handle.borrow_mut().fail_next_transfer = true;
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::TransportFault)
        );
        assert_eq!(driver.last_fault(), Some(DriverFault::TransportTimeout));
    }

    #[test]
    fn test_example_never_claims_physiological_accuracy() {
        let report = render_report(&run_demo().expect("host-only fixture completes"));
        assert!(report.contains("evidence_scope=SOFTWARE_SIMULATION_ONLY"));
        assert!(report.contains("physical_ppg=UNVERIFIED"));
        assert!(report.contains("physiological_accuracy=NOT_CLAIMED"));
        assert!(report.contains("heart_rate_bpm=NOT_DERIVED"));
        assert!(report.contains("spo2_percent=NOT_DERIVED"));
        assert!(!report.contains("heart_rate_bpm=72"));
        assert!(!report.contains("spo2_percent=98"));
    }

    #[test]
    fn test_invalid_transport_and_optical_profiles_are_rejected() {
        let (bus, _) = MockSpiBus::new(Vec::new());
        let invalid_transport = TransportConfig {
            bounds: OperationBounds {
                max_bytes: MAX_FIFO_TRANSFER_BYTES - 1,
                timeout_us: 1_000,
            },
            ..TRANSPORT
        };
        assert_eq!(
            Max86141Driver::new(bus, SimulatedClock::new(1), invalid_transport).err(),
            Some(DriverFault::InvalidTransportConfig)
        );

        let (bus, _) = MockSpiBus::new(Vec::new());
        let mut driver = Max86141Driver::new(bus, SimulatedClock::new(1), TRANSPORT)
            .expect("valid host transport");
        driver.probe().expect("device identity");
        driver.reset().expect("reset completes");
        let invalid_optical = OpticalConfig {
            led_sequence_registers: [0x01, 0x02, 0x00],
            ..OPTICAL_CONFIG
        };
        assert_eq!(
            driver.configure(invalid_optical),
            Err(DriverFault::InvalidOpticalConfig)
        );
    }
}
