//! Bounded, raw-sample SPI driver for the Analog Devices MAX86141.
//!
//! The driver implements PpgPort only. It never derives heart rate, SpO2,
//! perfusion, optical geometry, or calibration. Optical register values are
//! caller-supplied; this crate intentionally provides no optical defaults.

#![no_std]
#![forbid(unsafe_code)]

use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
use helmet_hal::bus::{BusError, OperationBounds, SpiBus, SpiConfig, SpiMode};
use helmet_hal::peripherals::MonotonicClock;
use helmet_hal::{PpgPort, PpgSample, SampleMetadata, SampleRead};

/// Pinned datasheet revision used for the register and FIFO contract.
pub const DATASHEET_REVISION: &str = "MAX86141 Rev. 5, 2023-08-24";

/// MAX86141 part identifier expected in the part-ID register.
pub const MAX86141_PART_ID: u8 = 0x25;

/// Number of 24-bit words in the device FIFO.
pub const MAX_FIFO_WORDS: usize = 128;

/// Maximum FIFO burst size, including the two-byte SPI command prefix.
pub const MAX_FIFO_TRANSFER_BYTES: usize = 2 + MAX_FIFO_WORDS * 3;

const READ_COMMAND: u8 = 0xFF;
const WRITE_COMMAND: u8 = 0x00;

const REG_INTERRUPT_ENABLE_1: u8 = 0x02;
const REG_INTERRUPT_ENABLE_2: u8 = 0x03;
const REG_FIFO_OVERFLOW_COUNTER: u8 = 0x06;
const REG_FIFO_DATA_COUNT: u8 = 0x07;
const REG_FIFO_DATA: u8 = 0x08;
const REG_FIFO_CONFIG_1: u8 = 0x09;
const REG_FIFO_CONFIG_2: u8 = 0x0A;
const REG_SYSTEM_CONTROL_1: u8 = 0x0D;
const REG_PPG_CONFIG_1: u8 = 0x11;
const REG_PPG_CONFIG_2: u8 = 0x12;
const REG_LED_SEQUENCE_1: u8 = 0x20;
const REG_LED_CURRENT_1: u8 = 0x23;
const REG_REVISION_ID: u8 = 0xFE;
const REG_PART_ID: u8 = 0xFF;

const RESET_BIT: u8 = 1 << 0;
const SHUTDOWN_BIT: u8 = 1 << 1;
const FLUSH_FIFO_BIT: u8 = 1 << 4;
const MAX_RAW_COUNT: u32 = 0x7_FFFF;
const MAX_LED_SEQUENCE_CODE: u8 = 12;
const RESET_TIMEOUT_US: u64 = 10_000;
const MAX_RESET_POLLS: usize = 128;

/// SPI transport settings supplied by the target BSP/profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TransportConfig {
    /// Target-specific chip-select identifier.
    pub chip_select: u16,
    /// Explicit SPI electrical and timing configuration.
    pub spi: SpiConfig,
    /// Finite byte and time limits for every bus transaction.
    pub bounds: OperationBounds,
}

/// Explicit optical register configuration.
///
/// The caller must provide every value. No sample rate, LED current, optical
/// geometry, or calibration is selected by this driver.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct OpticalConfig {
    /// Nonzero identifier associated with the approved acquisition profile.
    pub configuration_id: u32,
    /// Caller-selected raw PPG configuration register 1 value.
    pub ppg_config_1: u8,
    /// Caller-selected raw PPG configuration register 2 value.
    pub ppg_config_2: u8,
    /// Caller-selected seven-bit FIFO almost-full threshold.
    pub fifo_almost_full_threshold: u8,
    /// Caller-selected LED sequence register bytes, in register order.
    ///
    /// Each byte contains two four-bit slot codes. Code zero terminates the
    /// sequence; valid nonzero codes are 1 through 12.
    pub led_sequence_registers: [u8; 3],
    /// Caller-selected raw LED1, LED2, and LED3 current register values.
    pub led_current_registers: [u8; 3],
}

/// Device identity read from the MAX86141 identification registers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DeviceIdentity {
    /// Observed part identifier; must equal MAX86141_PART_ID.
    pub part_id: u8,
    /// Observed silicon revision identifier.
    pub revision_id: u8,
}

/// Explicit driver fault retained for diagnostics and recovery.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DriverFault {
    /// The caller supplied an invalid SPI mode, chip-select, or transfer bound.
    InvalidTransportConfig,
    /// The caller supplied an invalid or incomplete optical configuration.
    InvalidOpticalConfig,
    /// The device part identifier did not match the MAX86141.
    PartIdMismatch(u8),
    /// The device did not clear its reset bit before the bounded deadline.
    ResetTimeout,
    /// The monotonic clock reported an unusable zero frequency.
    ClockUnavailable,
    /// The FIFO overflow counter was nonzero.
    FifoOverflow(u8),
    /// The FIFO reported more words than its physical capacity.
    InvalidFifoCount(u8),
    /// The FIFO contained a tag that this raw PPG adapter does not support.
    UnsupportedTag(u8),
    /// The device has not passed the part-ID probe.
    NotProbed,
    /// No explicit optical configuration has been supplied.
    NotConfigured,
    /// The pending FIFO buffer has no sample to consume.
    NoPendingSamples,
    /// The monotonic timestamp counter would overflow.
    TimestampOverflow,
    /// The per-device sample sequence would overflow.
    SequenceOverflow,
    /// The SPI adapter timed out.
    TransportTimeout,
    /// The SPI adapter cancelled the transaction.
    TransportCancelled,
    /// The SPI adapter does not support the requested transaction.
    TransportUnsupported,
    /// The SPI adapter rejected the transaction arguments.
    TransportInvalidArgument,
    /// The SPI bus was busy and could not be acquired.
    TransportBusy,
    /// The SPI transfer exceeded its declared bound.
    TransferTooLarge,
    /// The SPI adapter reported an implementation-specific failure.
    TransportFailure,
}

/// Raw MAX86141 driver implementing the repository's PpgPort contract.
pub struct Max86141Driver<B, C>
where
    B: SpiBus,
    C: MonotonicClock,
{
    bus: B,
    clock: C,
    transport: TransportConfig,
    identity: Option<DeviceIdentity>,
    optical_config: Option<OpticalConfig>,
    status: InputStatus,
    last_fault: Option<DriverFault>,
    started: bool,
    next_sequence: u64,
    last_timestamp_us: Option<u64>,
    pending_words: [u32; MAX_FIFO_WORDS],
    pending_head: usize,
    pending_len: usize,
    tx_buffer: [u8; MAX_FIFO_TRANSFER_BYTES],
    rx_buffer: [u8; MAX_FIFO_TRANSFER_BYTES],
}

impl<B, C> Max86141Driver<B, C>
where
    B: SpiBus,
    C: MonotonicClock,
{
    /// Construct a driver with explicit bounded SPI transport settings.
    ///
    /// The bus is configured but the sensor is not probed, reset, or started.
    /// Optical settings must be supplied separately with configure.
    pub fn new(mut bus: B, clock: C, transport: TransportConfig) -> Result<Self, DriverFault> {
        if !transport.spi.is_valid()
            || transport.spi.mode != SpiMode::Mode0
            || !transport.spi.chip_select_active_low
            || transport.spi.chip_select_setup_us == 0
            || transport.spi.chip_select_hold_us == 0
            || transport.bounds.max_bytes < MAX_FIFO_TRANSFER_BYTES
            || transport.bounds.timeout_us == 0
        {
            return Err(DriverFault::InvalidTransportConfig);
        }
        bus.configure(transport.spi, transport.bounds)
            .map_err(map_bus_error)?;
        Ok(Self {
            bus,
            clock,
            transport,
            identity: None,
            optical_config: None,
            status: InputStatus::Missing,
            last_fault: None,
            started: false,
            next_sequence: 0,
            last_timestamp_us: None,
            pending_words: [0; MAX_FIFO_WORDS],
            pending_head: 0,
            pending_len: 0,
            tx_buffer: [0; MAX_FIFO_TRANSFER_BYTES],
            rx_buffer: [0; MAX_FIFO_TRANSFER_BYTES],
        })
    }

    /// Probe the part and revision identifiers without starting acquisition.
    pub fn probe(&mut self) -> Result<DeviceIdentity, DriverFault> {
        let part_id = self.read_register(REG_PART_ID)?;
        if part_id != MAX86141_PART_ID {
            return self.fail(
                DriverFault::PartIdMismatch(part_id),
                InputStatus::DeviceFault,
            );
        }
        let revision_id = self.read_register(REG_REVISION_ID)?;
        let identity = DeviceIdentity {
            part_id,
            revision_id,
        };
        self.identity = Some(identity);
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(identity)
    }

    /// Issue a bounded software reset, wait for self-clear, and flush the FIFO.
    pub fn reset(&mut self) -> Result<(), DriverFault> {
        self.started = false;
        self.clear_pending();
        self.write_register(REG_SYSTEM_CONTROL_1, RESET_BIT | SHUTDOWN_BIT)?;
        self.wait_for_reset()?;
        self.flush_fifo()?;
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(())
    }

    /// Apply caller-supplied optical and FIFO settings while the sensor is shut down.
    ///
    /// This method does not choose sample rate, LED current, geometry, or
    /// calibration. Those values must be present in config.
    pub fn configure(&mut self, config: OpticalConfig) -> Result<(), DriverFault> {
        if self.identity.is_none() {
            return self.fail(DriverFault::NotProbed, InputStatus::DeviceFault);
        }
        if !valid_optical_config(config) {
            return self.fail(DriverFault::InvalidOpticalConfig, InputStatus::Invalid);
        }

        self.write_register(REG_SYSTEM_CONTROL_1, SHUTDOWN_BIT)?;
        self.write_register(REG_FIFO_CONFIG_1, config.fifo_almost_full_threshold)?;
        self.write_register(REG_PPG_CONFIG_1, config.ppg_config_1)?;
        self.write_register(REG_PPG_CONFIG_2, config.ppg_config_2)?;
        for (index, value) in config.led_sequence_registers.iter().copied().enumerate() {
            self.write_register(REG_LED_SEQUENCE_1 + index as u8, value)?;
        }
        for (index, value) in config.led_current_registers.iter().copied().enumerate() {
            self.write_register(REG_LED_CURRENT_1 + index as u8, value)?;
        }
        self.write_register(REG_INTERRUPT_ENABLE_1, 0)?;
        self.write_register(REG_INTERRUPT_ENABLE_2, 0)?;
        self.flush_fifo()?;

        self.optical_config = Some(config);
        self.started = false;
        self.clear_pending();
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(())
    }

    /// Leave shutdown and begin acquisition using the stored explicit configuration.
    pub fn start(&mut self) -> Result<(), DriverFault> {
        if self.optical_config.is_none() {
            return self.fail(DriverFault::NotConfigured, InputStatus::DeviceFault);
        }
        self.flush_fifo()?;
        self.write_register(REG_SYSTEM_CONTROL_1, 0)?;
        self.started = true;
        self.status = InputStatus::Missing;
        self.last_fault = None;
        Ok(())
    }

    /// Enter shutdown and discard unread FIFO observations.
    pub fn stop(&mut self) -> Result<(), DriverFault> {
        self.write_register(REG_SYSTEM_CONTROL_1, SHUTDOWN_BIT)?;
        self.started = false;
        self.clear_pending();
        self.status = InputStatus::Missing;
        Ok(())
    }

    /// Reset, re-identify, reapply the explicit configuration, and restore run state.
    pub fn recover(&mut self) -> Result<(), DriverFault> {
        let config = self.optical_config;
        let restart = self.started;
        self.started = false;
        self.clear_pending();
        self.reset()?;
        self.probe()?;
        if let Some(config) = config {
            self.configure(config)?;
            if restart {
                self.start()?;
            }
        }
        self.last_fault = None;
        self.status = InputStatus::Missing;
        Ok(())
    }

    /// Return the verified device identity, if probing has succeeded.
    pub const fn identity(&self) -> Option<DeviceIdentity> {
        self.identity
    }

    /// Return the most recently retained driver fault, if any.
    pub const fn last_fault(&self) -> Option<DriverFault> {
        self.last_fault
    }

    /// Consume the driver and return its bus and monotonic clock adapters.
    pub fn into_parts(self) -> (B, C) {
        (self.bus, self.clock)
    }

    fn wait_for_reset(&mut self) -> Result<(), DriverFault> {
        let frequency = self.clock.frequency_hz();
        if frequency == 0 {
            return self.fail(DriverFault::ClockUnavailable, InputStatus::DeviceFault);
        }
        let start = self.clock.now_ticks();
        let timeout_ticks = ((frequency as u64 * RESET_TIMEOUT_US) + 999_999) / 1_000_000;
        for _ in 0..MAX_RESET_POLLS {
            let control = self.read_register(REG_SYSTEM_CONTROL_1)?;
            if control & RESET_BIT == 0 {
                return Ok(());
            }
            if self.clock.now_ticks().saturating_sub(start) >= timeout_ticks {
                break;
            }
        }
        self.fail(DriverFault::ResetTimeout, InputStatus::DeviceFault)
    }

    fn refill_fifo(&mut self) -> Result<bool, DriverFault> {
        let overflow = self.read_register(REG_FIFO_OVERFLOW_COUNTER)?;
        if overflow != 0 {
            self.flush_fifo()?;
            return self.fail(
                DriverFault::FifoOverflow(overflow),
                InputStatus::FifoOverrun,
            );
        }

        let count = self.read_register(REG_FIFO_DATA_COUNT)?;
        if count == 0 {
            self.status = InputStatus::Missing;
            return Ok(false);
        }
        let count_usize = count as usize;
        if count_usize > MAX_FIFO_WORDS {
            self.flush_fifo()?;
            return self.fail(
                DriverFault::InvalidFifoCount(count),
                InputStatus::DeviceFault,
            );
        }

        let transfer_len = 2 + count_usize * 3;
        self.tx_buffer[..transfer_len].fill(0);
        self.rx_buffer[..transfer_len].fill(0);
        self.tx_buffer[0] = REG_FIFO_DATA;
        self.tx_buffer[1] = READ_COMMAND;
        self.transfer_fifo(transfer_len)?;

        for index in 0..count_usize {
            let offset = 2 + index * 3;
            let word = ((self.rx_buffer[offset] as u32) << 16)
                | ((self.rx_buffer[offset + 1] as u32) << 8)
                | self.rx_buffer[offset + 2] as u32;
            let tag = (word >> 19) as u8;
            if decode_tag(tag).is_none() {
                self.clear_pending();
                self.flush_fifo()?;
                return self.fail(DriverFault::UnsupportedTag(tag), InputStatus::Invalid);
            }
            self.pending_words[index] = word;
        }
        self.pending_head = 0;
        self.pending_len = count_usize;
        Ok(true)
    }

    fn next_sample(&mut self) -> Result<PpgSample, DriverFault> {
        if self.pending_len == 0 {
            return Err(DriverFault::NoPendingSamples);
        }
        let word = self.pending_words[self.pending_head];
        self.pending_head = (self.pending_head + 1) % MAX_FIFO_WORDS;
        self.pending_len -= 1;
        if self.pending_len == 0 {
            self.pending_head = 0;
        }

        let tag = (word >> 19) as u8;
        let (channel_id, led_slot_id) = decode_tag(tag).ok_or(DriverFault::UnsupportedTag(tag))?;
        let raw_count = word & MAX_RAW_COUNT;
        let timestamp = self.next_timestamp()?;
        let sequence = SequenceNumber(self.next_sequence);
        self.next_sequence = self
            .next_sequence
            .checked_add(1)
            .ok_or(DriverFault::SequenceOverflow)?;
        let status = if raw_count == MAX_RAW_COUNT {
            InputStatus::Saturated
        } else {
            InputStatus::Valid
        };
        let configuration_id = self
            .optical_config
            .map(|config| config.configuration_id)
            .ok_or(DriverFault::NotConfigured)?;
        Ok(PpgSample {
            metadata: SampleMetadata {
                timestamp,
                sequence,
                status,
            },
            channel_id,
            led_slot_id,
            raw_count,
            configuration_id,
        })
    }

    fn next_timestamp(&mut self) -> Result<TimestampMicros, DriverFault> {
        let frequency = self.clock.frequency_hz() as u64;
        if frequency == 0 {
            return self.fail(DriverFault::ClockUnavailable, InputStatus::DeviceFault);
        }
        let ticks = self.clock.now_ticks();
        let seconds = ticks / frequency;
        let remainder = ticks % frequency;
        let micros = seconds
            .saturating_mul(1_000_000)
            .saturating_add(remainder.saturating_mul(1_000_000) / frequency);
        let timestamp = match self.last_timestamp_us {
            Some(previous) if micros <= previous => match previous.checked_add(1) {
                Some(next) => next,
                None => {
                    return self.fail(DriverFault::TimestampOverflow, InputStatus::DeviceFault);
                }
            },
            _ => micros,
        };
        self.last_timestamp_us = Some(timestamp);
        Ok(TimestampMicros(timestamp))
    }

    fn flush_fifo(&mut self) -> Result<(), DriverFault> {
        self.write_register(REG_FIFO_CONFIG_2, FLUSH_FIFO_BIT)?;
        self.write_register(REG_FIFO_CONFIG_2, 0)
    }

    fn read_register(&mut self, address: u8) -> Result<u8, DriverFault> {
        let tx = [address, READ_COMMAND, 0];
        let mut rx = [0; 3];
        self.transfer(&tx, &mut rx)?;
        Ok(rx[2])
    }

    fn write_register(&mut self, address: u8, value: u8) -> Result<(), DriverFault> {
        let tx = [address, WRITE_COMMAND, value];
        let mut rx = [0; 3];
        self.transfer(&tx, &mut rx)
    }

    fn transfer_fifo(&mut self, transfer_len: usize) -> Result<(), DriverFault> {
        let chip_select = self.transport.chip_select;
        let bounds = self.transport.bounds;
        let result = {
            let bus = &mut self.bus;
            let tx = &self.tx_buffer[..transfer_len];
            let rx = &mut self.rx_buffer[..transfer_len];
            bus.transfer(chip_select, tx, rx, bounds)
        };
        match result {
            Ok(()) => Ok(()),
            Err(error) => {
                let fault = map_bus_error(error);
                self.last_fault = Some(fault);
                self.status = InputStatus::TransportFault;
                Err(fault)
            }
        }
    }

    fn transfer(&mut self, tx: &[u8], rx: &mut [u8]) -> Result<(), DriverFault> {
        match self
            .bus
            .transfer(self.transport.chip_select, tx, rx, self.transport.bounds)
        {
            Ok(()) => Ok(()),
            Err(error) => {
                let fault = map_bus_error(error);
                self.last_fault = Some(fault);
                self.status = InputStatus::TransportFault;
                Err(fault)
            }
        }
    }

    fn clear_pending(&mut self) {
        self.pending_head = 0;
        self.pending_len = 0;
    }

    fn fail<T>(&mut self, fault: DriverFault, status: InputStatus) -> Result<T, DriverFault> {
        self.last_fault = Some(fault);
        self.status = status;
        Err(fault)
    }
}

impl<B, C> PpgPort for Max86141Driver<B, C>
where
    B: SpiBus,
    C: MonotonicClock,
{
    fn status(&self) -> InputStatus {
        self.status
    }

    fn read(&mut self) -> SampleRead<PpgSample> {
        if !self.started {
            self.status = InputStatus::Missing;
            return SampleRead::Unavailable(InputStatus::Missing);
        }
        if self.pending_len == 0 {
            match self.refill_fifo() {
                Ok(true) => {}
                Ok(false) => return SampleRead::Unavailable(InputStatus::Missing),
                Err(_) => return SampleRead::Unavailable(self.status),
            }
        }
        match self.next_sample() {
            Ok(sample) => {
                self.status = sample.metadata.status;
                SampleRead::Sample(sample)
            }
            Err(fault) => {
                let status = if self.last_fault == Some(fault) {
                    self.status
                } else {
                    self.last_fault = Some(fault);
                    self.status = InputStatus::DeviceFault;
                    self.status
                };
                SampleRead::Unavailable(status)
            }
        }
    }
}

fn valid_optical_config(config: OpticalConfig) -> bool {
    if config.configuration_id == 0 || config.fifo_almost_full_threshold > 0x7F {
        return false;
    }
    let mut terminated = false;
    let mut active_slot = false;
    for register in config.led_sequence_registers {
        for code in [register & 0x0F, register >> 4] {
            if code > MAX_LED_SEQUENCE_CODE {
                return false;
            }
            if code == 0 {
                terminated = true;
            } else if terminated {
                return false;
            } else {
                active_slot = true;
            }
        }
    }
    active_slot
}

const fn decode_tag(tag: u8) -> Option<(u8, u8)> {
    match tag {
        1..=6 => Some((1, tag)),
        7..=12 => Some((2, tag - 6)),
        _ => None,
    }
}

fn map_bus_error<E>(error: BusError<E>) -> DriverFault {
    match error {
        BusError::Timeout => DriverFault::TransportTimeout,
        BusError::Cancelled => DriverFault::TransportCancelled,
        BusError::Unsupported => DriverFault::TransportUnsupported,
        BusError::InvalidArgument => DriverFault::TransportInvalidArgument,
        BusError::Busy => DriverFault::TransportBusy,
        BusError::TransferTooLarge => DriverFault::TransferTooLarge,
        BusError::Transport(_) => DriverFault::TransportFailure,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use core::cell::Cell;

    struct MockBus {
        registers: [u8; 256],
        fifo: [u8; MAX_FIFO_WORDS * 3],
        fifo_len: usize,
        configured: bool,
        fail_next: bool,
    }

    impl MockBus {
        fn new() -> Self {
            let mut registers = [0; 256];
            registers[REG_PART_ID as usize] = MAX86141_PART_ID;
            registers[REG_REVISION_ID as usize] = 0x01;
            Self {
                registers,
                fifo: [0; MAX_FIFO_WORDS * 3],
                fifo_len: 0,
                configured: false,
                fail_next: false,
            }
        }

        fn load_words(&mut self, words: &[u32]) {
            self.fifo_len = words.len().min(MAX_FIFO_WORDS) * 3;
            self.registers[REG_FIFO_DATA_COUNT as usize] = words.len().min(MAX_FIFO_WORDS) as u8;
            for (index, word) in words.iter().copied().take(MAX_FIFO_WORDS).enumerate() {
                let offset = index * 3;
                self.fifo[offset] = (word >> 16) as u8;
                self.fifo[offset + 1] = (word >> 8) as u8;
                self.fifo[offset + 2] = word as u8;
            }
        }

        fn word(tag: u8, raw_count: u32) -> u32 {
            ((tag as u32) << 19) | (raw_count & MAX_RAW_COUNT)
        }
    }

    impl SpiBus for MockBus {
        type Error = ();

        fn configure(
            &mut self,
            config: SpiConfig,
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            if config.mode != SpiMode::Mode0 || !config.chip_select_active_low {
                return Err(BusError::InvalidArgument);
            }
            self.configured = true;
            Ok(())
        }

        fn transfer(
            &mut self,
            _chip_select: u16,
            tx: &[u8],
            rx: &mut [u8],
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            if !self.configured || tx.len() != rx.len() || tx.len() < 3 {
                return Err(BusError::InvalidArgument);
            }
            if self.fail_next {
                self.fail_next = false;
                return Err(BusError::Timeout);
            }
            rx.fill(0);
            if tx.len() > 3 && tx[0] == REG_FIFO_DATA && tx[1] == READ_COMMAND {
                let bytes = tx.len() - 2;
                if bytes > self.fifo_len {
                    return Err(BusError::InvalidArgument);
                }
                rx[2..].copy_from_slice(&self.fifo[..bytes]);
                self.fifo_len = 0;
                self.registers[REG_FIFO_DATA_COUNT as usize] = 0;
                self.registers[REG_FIFO_OVERFLOW_COUNTER as usize] = 0;
                return Ok(());
            }
            let address = tx[0] as usize;
            match tx[1] {
                READ_COMMAND => rx[2] = self.registers[address],
                WRITE_COMMAND => {
                    let value = tx[2];
                    self.registers[address] = value;
                    if tx[0] == REG_SYSTEM_CONTROL_1 && value & RESET_BIT != 0 {
                        self.registers[address] = value & !RESET_BIT;
                    }
                    if tx[0] == REG_FIFO_CONFIG_2 && value & FLUSH_FIFO_BIT != 0 {
                        self.fifo_len = 0;
                        self.registers[REG_FIFO_DATA_COUNT as usize] = 0;
                        self.registers[REG_FIFO_OVERFLOW_COUNTER as usize] = 0;
                    }
                }
                _ => return Err(BusError::InvalidArgument),
            }
            Ok(())
        }
    }

    struct MockClock {
        ticks: Cell<u64>,
        frequency: u32,
    }

    impl MockClock {
        fn new() -> Self {
            Self {
                ticks: Cell::new(0),
                frequency: 1_000_000,
            }
        }
    }

    impl MonotonicClock for MockClock {
        fn now_ticks(&self) -> u64 {
            let current = self.ticks.get();
            self.ticks.set(current.saturating_add(1));
            current
        }

        fn frequency_hz(&self) -> u32 {
            self.frequency
        }
    }

    fn transport() -> TransportConfig {
        TransportConfig {
            chip_select: 1,
            spi: SpiConfig {
                frequency_hz: 1_000_000,
                mode: SpiMode::Mode0,
                chip_select_active_low: true,
                chip_select_setup_us: 1,
                chip_select_hold_us: 1,
            },
            bounds: OperationBounds {
                max_bytes: MAX_FIFO_TRANSFER_BYTES,
                timeout_us: 1_000,
            },
        }
    }

    fn optical_config() -> OpticalConfig {
        OpticalConfig {
            configuration_id: 7,
            ppg_config_1: 0,
            ppg_config_2: 0,
            fifo_almost_full_threshold: 0x20,
            led_sequence_registers: [0x71, 0, 0],
            led_current_registers: [0, 0, 0],
        }
    }

    fn ready_driver() -> Max86141Driver<MockBus, MockClock> {
        let mut driver = Max86141Driver::new(MockBus::new(), MockClock::new(), transport())
            .expect("valid mock transport");
        driver.probe().expect("MAX86141 identity");
        driver.reset().expect("reset completes");
        driver
            .configure(optical_config())
            .expect("explicit test config");
        driver.start().expect("configured sensor starts");
        driver
    }

    #[test]
    fn probe_checks_part_id_and_reports_revision() {
        let mut bus = MockBus::new();
        bus.registers[REG_PART_ID as usize] = 0x24;
        let mut driver =
            Max86141Driver::new(bus, MockClock::new(), transport()).expect("valid mock transport");
        assert_eq!(driver.probe(), Err(DriverFault::PartIdMismatch(0x24)));
        assert_eq!(driver.status(), InputStatus::DeviceFault);
    }

    #[test]
    fn start_requires_explicit_optical_configuration() {
        let mut driver = Max86141Driver::new(MockBus::new(), MockClock::new(), transport())
            .expect("valid mock transport");
        driver.probe().expect("MAX86141 identity");
        assert_eq!(driver.start(), Err(DriverFault::NotConfigured));
        assert_eq!(driver.read(), SampleRead::Unavailable(InputStatus::Missing));
    }

    #[test]
    fn fifo_burst_maps_raw_channel_led_slot_and_monotonic_metadata() {
        let mut driver = ready_driver();
        driver
            .bus
            .load_words(&[MockBus::word(1, 0x12345), MockBus::word(7, 0x54321)]);
        let first = match driver.read() {
            SampleRead::Sample(sample) => sample,
            other => panic!("expected first sample, got {other:?}"),
        };
        let second = match driver.read() {
            SampleRead::Sample(sample) => sample,
            other => panic!("expected second sample, got {other:?}"),
        };
        assert_eq!(
            (first.channel_id, first.led_slot_id, first.raw_count),
            (1, 1, 0x12345)
        );
        assert_eq!(
            (second.channel_id, second.led_slot_id, second.raw_count),
            (2, 1, 0x54321)
        );
        assert!(second.metadata.timestamp.0 > first.metadata.timestamp.0);
        assert!(second.metadata.sequence.0 > first.metadata.sequence.0);
        assert_eq!(first.configuration_id, 7);
    }

    #[test]
    fn fifo_overflow_flushes_and_reports_explicit_overrun() {
        let mut driver = ready_driver();
        driver.bus.load_words(&[MockBus::word(1, 0x12345)]);
        driver.bus.registers[REG_FIFO_OVERFLOW_COUNTER as usize] = 1;
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::FifoOverrun)
        );
        assert_eq!(driver.last_fault(), Some(DriverFault::FifoOverflow(1)));
        assert_eq!(driver.bus.registers[REG_FIFO_DATA_COUNT as usize], 0);
    }

    #[test]
    fn unsupported_fifo_tag_fails_closed() {
        let mut driver = ready_driver();
        driver.bus.load_words(&[MockBus::word(31, 0x12345)]);
        assert_eq!(driver.read(), SampleRead::Unavailable(InputStatus::Invalid));
        assert_eq!(driver.last_fault(), Some(DriverFault::UnsupportedTag(31)));
    }

    #[test]
    fn saturated_adc_count_is_preserved_and_marked() {
        let mut driver = ready_driver();
        driver.bus.load_words(&[MockBus::word(1, MAX_RAW_COUNT)]);
        let sample = match driver.read() {
            SampleRead::Sample(sample) => sample,
            other => panic!("expected saturated sample, got {other:?}"),
        };
        assert_eq!(sample.raw_count, MAX_RAW_COUNT);
        assert_eq!(sample.metadata.status, InputStatus::Saturated);
    }

    #[test]
    fn transport_fault_is_visible_and_recovery_restores_running_state() {
        let mut driver = ready_driver();
        driver.bus.fail_next = true;
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::TransportFault)
        );
        assert_eq!(driver.last_fault(), Some(DriverFault::TransportTimeout));
        driver.recover().expect("mock transport recovers");
        assert_eq!(driver.status(), InputStatus::Missing);
        assert!(driver.started);
        assert_eq!(driver.last_fault(), None);
    }

    #[test]
    fn noncontiguous_led_sequence_is_rejected() {
        let mut driver = Max86141Driver::new(MockBus::new(), MockClock::new(), transport())
            .expect("valid mock transport");
        driver.probe().expect("MAX86141 identity");
        driver.reset().expect("reset completes");
        let mut config = optical_config();
        config.led_sequence_registers = [0x01, 0x02, 0];
        assert_eq!(
            driver.configure(config),
            Err(DriverFault::InvalidOpticalConfig)
        );
    }
}
