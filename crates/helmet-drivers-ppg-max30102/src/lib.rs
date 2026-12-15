#![no_std]
//! MAX30102 dual-channel PPG driver.
//!
//! Register behavior and limits are based on the Analog Devices/MAXIM
//! MAX30102 datasheet, Rev 1 (10/18). FIFO timestamps are assigned from the
//! host monotonic clock when each channel is dequeued: the sensor FIFO does
//! not contain per-sample timestamps. No BPM, SpO2, calibration, or clinical
//! value is derived by this driver.

use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
use helmet_hal::bus::{BusError, I2cAddress, I2cBus, OperationBounds};
use helmet_hal::peripherals::MonotonicClock;
use helmet_hal::{PpgPort, PpgSample, SampleMetadata, SampleRead};

/// MAX30102 datasheet revision implemented by this driver.
pub const MAX30102_DATASHEET_REVISION: &str = "Rev 1 (10/18)";
/// Fixed seven-bit I2C slave address.
pub const MAX30102_I2C_ADDRESS: u8 = 0x57;
/// Maximum I2C clock frequency supported by the device.
pub const MAX30102_MAX_I2C_FREQUENCY_HZ: u32 = 400_000;
/// Expected PART_ID register value.
pub const MAX30102_PART_ID: u8 = 0x15;
/// FIFO capacity in complete RED/IR sample pairs.
pub const MAX30102_FIFO_SAMPLES: usize = 32;
/// Bytes in one SpO2-mode FIFO sample pair (RED then IR).
pub const MAX30102_FIFO_SAMPLE_BYTES: usize = 6;
/// Maximum left-justified 18-bit raw ADC count.
pub const MAX30102_MAX_RAW_COUNT: u32 = 0x3_FFFF;
/// RED channel identifier emitted by this adapter.
pub const MAX30102_RED_CHANNEL_ID: u8 = 1;
/// IR channel identifier emitted by this adapter.
pub const MAX30102_IR_CHANNEL_ID: u8 = 2;
/// RED LED slot identifier emitted by this adapter.
pub const MAX30102_RED_LED_SLOT_ID: u8 = 1;
/// IR LED slot identifier emitted by this adapter.
pub const MAX30102_IR_LED_SLOT_ID: u8 = 2;

/// Interrupt status 1 register; reading acknowledges power-ready and FIFO flags.
pub const REG_INTERRUPT_STATUS_1: u8 = 0x00;
/// Interrupt status 2 register.
pub const REG_INTERRUPT_STATUS_2: u8 = 0x01;
/// FIFO write pointer register.
pub const REG_FIFO_WRITE_POINTER: u8 = 0x04;
/// FIFO overflow counter register.
pub const REG_FIFO_OVERFLOW_COUNTER: u8 = 0x05;
/// FIFO read pointer register.
pub const REG_FIFO_READ_POINTER: u8 = 0x06;
/// FIFO data register.
pub const REG_FIFO_DATA: u8 = 0x07;
/// FIFO configuration register.
pub const REG_FIFO_CONFIGURATION: u8 = 0x08;
/// Mode configuration register.
pub const REG_MODE_CONFIGURATION: u8 = 0x09;
/// SpO2 configuration register.
pub const REG_SPO2_CONFIGURATION: u8 = 0x0A;
/// RED LED pulse-amplitude register.
pub const REG_RED_LED_AMPLITUDE: u8 = 0x0C;
/// IR LED pulse-amplitude register.
pub const REG_IR_LED_AMPLITUDE: u8 = 0x0D;
/// Revision identifier register.
pub const REG_REVISION_ID: u8 = 0xFE;
/// Part identifier register.
pub const REG_PART_ID: u8 = 0xFF;

const MODE_SHUTDOWN: u8 = 0x80;
const MODE_RESET: u8 = 0x40;
const MODE_SPO2: u8 = 0x03;
const FIFO_ROLLOVER_ENABLE: u8 = 0x10;
const FIFO_POINTER_MASK: u8 = 0x1F;
const FIFO_OVERFLOW_MASK: u8 = 0x1F;
const RESET_POLL_LIMIT: usize = 128;
const I2C_ADDRESS: I2cAddress = I2cAddress::SevenBit(MAX30102_I2C_ADDRESS);

/// MAX30102 ADC full-scale selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Max30102AdcRange {
    /// 2048 nA full scale; 7.81 pA nominal LSB.
    Na2048,
    /// 4096 nA full scale; 15.63 pA nominal LSB.
    Na4096,
    /// 8192 nA full scale; 31.25 pA nominal LSB.
    Na8192,
    /// 16384 nA full scale; 62.5 pA nominal LSB.
    Na16384,
}

impl Max30102AdcRange {
    const fn register_bits(self) -> u8 {
        match self {
            Self::Na2048 => 0,
            Self::Na4096 => 1,
            Self::Na8192 => 2,
            Self::Na16384 => 3,
        }
    }

    /// Return the selected ADC full-scale range in nanoamps.
    pub const fn full_scale_na(self) -> u32 {
        match self {
            Self::Na2048 => 2_048,
            Self::Na4096 => 4_096,
            Self::Na8192 => 8_192,
            Self::Na16384 => 16_384,
        }
    }

    /// Return the nominal ADC LSB size in femtoamps.
    pub const fn lsb_femtoamps(self) -> u32 {
        match self {
            Self::Na2048 => 7_810,
            Self::Na4096 => 15_630,
            Self::Na8192 => 31_250,
            Self::Na16384 => 62_500,
        }
    }
}

/// MAX30102 SpO2-mode sample-rate selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Max30102SampleRate {
    /// 50 samples per second.
    Sps50,
    /// 100 samples per second.
    Sps100,
    /// 200 samples per second.
    Sps200,
    /// 400 samples per second.
    Sps400,
    /// 800 samples per second.
    Sps800,
    /// 1000 samples per second.
    Sps1000,
    /// 1600 samples per second.
    Sps1600,
    /// 3200 samples per second; supported by HR mode, not this dual-channel SpO2 adapter.
    Sps3200,
}

impl Max30102SampleRate {
    const fn register_bits(self) -> u8 {
        match self {
            Self::Sps50 => 0,
            Self::Sps100 => 1,
            Self::Sps200 => 2,
            Self::Sps400 => 3,
            Self::Sps800 => 4,
            Self::Sps1000 => 5,
            Self::Sps1600 => 6,
            Self::Sps3200 => 7,
        }
    }

    /// Return the configured sample rate in samples per second.
    pub const fn samples_per_second(self) -> u16 {
        match self {
            Self::Sps50 => 50,
            Self::Sps100 => 100,
            Self::Sps200 => 200,
            Self::Sps400 => 400,
            Self::Sps800 => 800,
            Self::Sps1000 => 1_000,
            Self::Sps1600 => 1_600,
            Self::Sps3200 => 3_200,
        }
    }
}

/// MAX30102 LED pulse width and effective ADC resolution.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Max30102PulseWidth {
    /// 69 microseconds; 15-bit effective ADC resolution.
    Us69,
    /// 118 microseconds; 16-bit effective ADC resolution.
    Us118,
    /// 215 microseconds; 17-bit effective ADC resolution.
    Us215,
    /// 411 microseconds; 18-bit effective ADC resolution.
    Us411,
}

impl Max30102PulseWidth {
    const fn register_bits(self) -> u8 {
        match self {
            Self::Us69 => 0,
            Self::Us118 => 1,
            Self::Us215 => 2,
            Self::Us411 => 3,
        }
    }

    /// Return the LED integration pulse width in microseconds.
    pub const fn microseconds(self) -> u16 {
        match self {
            Self::Us69 => 69,
            Self::Us118 => 118,
            Self::Us215 => 215,
            Self::Us411 => 411,
        }
    }

    /// Return the effective ADC resolution in bits.
    pub const fn resolution_bits(self) -> u8 {
        match self {
            Self::Us69 => 15,
            Self::Us118 => 16,
            Self::Us215 => 17,
            Self::Us411 => 18,
        }
    }

    /// Return RED-to-IR rising-edge timing in microseconds.
    pub const fn channel_to_channel_us(self) -> u16 {
        match self {
            Self::Us69 => 427,
            Self::Us118 => 525,
            Self::Us215 => 720,
            Self::Us411 => 1_107,
        }
    }
}

/// MAX30102 on-chip FIFO sample averaging selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Max30102SampleAverage {
    /// One conversion per FIFO sample.
    One,
    /// Average two adjacent conversions per FIFO sample.
    Two,
    /// Average four adjacent conversions per FIFO sample.
    Four,
    /// Average eight adjacent conversions per FIFO sample.
    Eight,
    /// Average sixteen adjacent conversions per FIFO sample.
    Sixteen,
    /// Average thirty-two adjacent conversions per FIFO sample.
    ThirtyTwo,
}

impl Max30102SampleAverage {
    const fn register_bits(self) -> u8 {
        match self {
            Self::One => 0,
            Self::Two => 1,
            Self::Four => 2,
            Self::Eight => 3,
            Self::Sixteen => 4,
            Self::ThirtyTwo => 5,
        }
    }

    /// Return the number of adjacent conversions averaged by the device.
    pub const fn conversions(self) -> u8 {
        match self {
            Self::One => 1,
            Self::Two => 2,
            Self::Four => 4,
            Self::Eight => 8,
            Self::Sixteen => 16,
            Self::ThirtyTwo => 32,
        }
    }
}

/// Explicit MAX30102 SpO2-mode configuration; no optical defaults are supplied.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Max30102Config {
    /// Caller-assigned immutable configuration identity; zero is invalid.
    pub configuration_id: u32,
    /// ADC full-scale range.
    pub adc_range: Max30102AdcRange,
    /// RED/IR sample-pair rate.
    pub sample_rate: Max30102SampleRate,
    /// LED pulse width and effective ADC resolution.
    pub pulse_width: Max30102PulseWidth,
    /// On-chip sample averaging.
    pub sample_average: Max30102SampleAverage,
    /// Whether the FIFO overwrites its oldest entries when full.
    pub fifo_rollover_enabled: bool,
    /// Number of empty FIFO sample slots that triggers the almost-full flag (0..=15).
    pub fifo_empty_samples_before_interrupt: u8,
    /// Raw LED1/RED pulse-amplitude register code.
    pub red_led_current_code: u8,
    /// Raw LED2/IR pulse-amplitude register code.
    pub ir_led_current_code: u8,
}

/// Device-derived conversion and timing metadata for one explicit configuration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Max30102ConfigurationMetadata {
    /// Configuration identity carried by every emitted sample.
    pub configuration_id: u32,
    /// ADC full-scale range in nanoamps.
    pub adc_full_scale_na: u32,
    /// Nominal ADC least-significant-bit size in femtoamps.
    pub adc_lsb_femtoamps: u32,
    /// Effective ADC resolution selected by pulse width.
    pub adc_resolution_bits: u8,
    /// Configured sample rate.
    pub sample_rate_hz: u16,
    /// Configured LED integration pulse width.
    pub pulse_width_us: u16,
    /// Datasheet RED-to-IR rising-edge timing.
    pub channel_to_channel_us: u16,
    /// Nominal RED LED current in microamps; actual part current varies with trim.
    pub red_led_current_ua_typical: u32,
    /// Nominal IR LED current in microamps; actual part current varies with trim.
    pub ir_led_current_ua_typical: u32,
    /// Number of adjacent conversions averaged per FIFO sample.
    pub sample_average: u8,
    /// FIFO rollover policy selected by the caller.
    pub fifo_rollover_enabled: bool,
    /// Empty FIFO slots at which the almost-full flag is raised.
    pub fifo_empty_samples_before_interrupt: u8,
}

impl Max30102Config {
    /// Validate the datasheet's supported SpO2 sample-rate/pulse-width combinations.
    pub const fn is_valid(self) -> bool {
        if self.configuration_id == 0 || self.fifo_empty_samples_before_interrupt > 15 {
            return false;
        }
        matches!(
            (self.sample_rate, self.pulse_width),
            (Max30102SampleRate::Sps50, _)
                | (Max30102SampleRate::Sps100, _)
                | (Max30102SampleRate::Sps200, _)
                | (Max30102SampleRate::Sps400, _)
                | (Max30102SampleRate::Sps800, Max30102PulseWidth::Us69)
                | (Max30102SampleRate::Sps800, Max30102PulseWidth::Us118)
                | (Max30102SampleRate::Sps800, Max30102PulseWidth::Us215)
                | (Max30102SampleRate::Sps1000, Max30102PulseWidth::Us69)
                | (Max30102SampleRate::Sps1000, Max30102PulseWidth::Us118)
                | (Max30102SampleRate::Sps1600, Max30102PulseWidth::Us69)
        )
    }

    const fn fifo_configuration_register(self) -> u8 {
        (self.sample_average.register_bits() << 5)
            | (if self.fifo_rollover_enabled {
                FIFO_ROLLOVER_ENABLE
            } else {
                0
            })
            | self.fifo_empty_samples_before_interrupt
    }

    const fn spo2_configuration_register(self) -> u8 {
        (self.adc_range.register_bits() << 5)
            | (self.sample_rate.register_bits() << 2)
            | self.pulse_width.register_bits()
    }

    /// Return the raw count that represents full-scale saturation.
    pub const fn saturation_raw_count(self) -> u32 {
        ((1u32 << self.pulse_width.resolution_bits()) - 1)
            << (18 - self.pulse_width.resolution_bits())
    }

    /// Whether a raw count is aligned to the selected effective ADC resolution.
    pub const fn raw_count_is_aligned(self, raw_count: u32) -> bool {
        let unused_bits = 18 - self.pulse_width.resolution_bits();
        let mask = (1u32 << unused_bits) - 1;
        raw_count & mask == 0
    }

    /// Return datasheet-derived conversion and timing metadata.
    pub const fn metadata(self) -> Max30102ConfigurationMetadata {
        Max30102ConfigurationMetadata {
            configuration_id: self.configuration_id,
            adc_full_scale_na: self.adc_range.full_scale_na(),
            adc_lsb_femtoamps: self.adc_range.lsb_femtoamps(),
            adc_resolution_bits: self.pulse_width.resolution_bits(),
            sample_rate_hz: self.sample_rate.samples_per_second(),
            pulse_width_us: self.pulse_width.microseconds(),
            channel_to_channel_us: self.pulse_width.channel_to_channel_us(),
            red_led_current_ua_typical: self.red_led_current_code as u32 * 200,
            ir_led_current_ua_typical: self.ir_led_current_code as u32 * 200,
            sample_average: self.sample_average.conversions(),
            fifo_rollover_enabled: self.fifo_rollover_enabled,
            fifo_empty_samples_before_interrupt: self.fifo_empty_samples_before_interrupt,
        }
    }
}

/// Caller-supplied bounds for I2C operations and the software-reset deadline.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Max30102TransportConfig {
    /// Byte and time limits for each bounded I2C transaction.
    pub operation_bounds: OperationBounds,
    /// Maximum software-reset wait in microseconds.
    pub reset_timeout_us: u32,
}

/// MAX30102 identity read from REV_ID and PART_ID registers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Max30102Identity {
    /// Device revision byte; the datasheet assigns values per production revision.
    pub revision_id: u8,
    /// Device part identifier; must equal 0x15.
    pub part_id: u8,
}

/// Faults surfaced by the MAX30102 adapter.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DriverFault {
    /// Caller-supplied I2C bounds cannot carry a complete FIFO sample.
    InvalidBounds,
    /// The requested configuration is not supported by the datasheet.
    InvalidConfiguration,
    /// The monotonic clock reports a zero frequency.
    ClockUnavailable,
    /// The host clock did not strictly advance between emitted samples.
    NonMonotonicClock,
    /// A timestamp conversion or addition overflowed.
    TimestampOverflow,
    /// The per-device sample sequence overflowed.
    SequenceOverflow,
    /// The software reset bit did not clear before the configured deadline.
    ResetTimeout,
    /// The device did not report the expected MAX30102 part identifier.
    PartIdMismatch(u8),
    /// A FIFO overflow was reported by the device.
    FifoOverflow(u8),
    /// FIFO pointers contain bits outside their five-bit register width.
    InvalidFifoPointer,
    /// FIFO data contained non-zero unused low bits.
    InvalidFifoData,
    /// The device has not been probed successfully.
    NotProbed,
    /// No optical configuration has been supplied.
    NotConfigured,
    /// The driver has not been started.
    NotStarted,
    /// No pending FIFO channel sample is available.
    NoPendingSamples,
    /// The I2C adapter timed out.
    BusTimeout,
    /// The I2C operation was cancelled.
    BusCancelled,
    /// The I2C adapter does not implement the requested operation.
    BusUnsupported,
    /// The I2C transaction shape or address was rejected.
    BusInvalidArgument,
    /// The I2C bus was busy.
    BusBusy,
    /// The I2C transfer exceeded its declared bounds.
    BusTransferTooLarge,
    /// The I2C adapter reported a transport-specific failure.
    BusTransport,
}

/// Bounded, profile-independent MAX30102 I2C driver.
pub struct Max30102Driver<B, C> {
    bus: B,
    clock: C,
    transport: Max30102TransportConfig,
    identity: Option<Max30102Identity>,
    config: Option<Max30102Config>,
    status: InputStatus,
    last_fault: Option<DriverFault>,
    started: bool,
    next_sequence: u64,
    last_timestamp_us: Option<u64>,
    pending: [Option<PendingChannel>; 2],
    pending_head: usize,
    pending_len: usize,
}

#[derive(Clone, Copy)]
struct PendingChannel {
    channel_id: u8,
    led_slot_id: u8,
    raw_count: u32,
}

impl<B, C> Max30102Driver<B, C>
where
    B: I2cBus,
    C: MonotonicClock,
{
    /// Construct a driver with explicit transfer bounds and reset deadline.
    pub fn new(bus: B, clock: C, transport: Max30102TransportConfig) -> Result<Self, DriverFault> {
        if transport.operation_bounds.max_bytes < MAX30102_FIFO_SAMPLE_BYTES
            || transport.operation_bounds.timeout_us == 0
            || transport.reset_timeout_us == 0
        {
            return Err(DriverFault::InvalidBounds);
        }
        if clock.frequency_hz() == 0 {
            return Err(DriverFault::ClockUnavailable);
        }
        Ok(Self {
            bus,
            clock,
            transport,
            identity: None,
            config: None,
            status: InputStatus::Missing,
            last_fault: None,
            started: false,
            next_sequence: 0,
            last_timestamp_us: None,
            pending: [None, None],
            pending_head: 0,
            pending_len: 0,
        })
    }

    /// Acknowledge interrupt status and probe REV_ID/PART_ID; only PART_ID 0x15 is accepted.
    ///
    /// The board-support layer must complete the power-rail sequence before
    /// calling this method. The driver does not control sensor power rails.
    pub fn probe(&mut self) -> Result<Max30102Identity, DriverFault> {
        let result = self.probe_inner();
        match result {
            Ok(identity) => {
                self.identity = Some(identity);
                self.status = InputStatus::Missing;
                self.last_fault = None;
                Ok(identity)
            }
            Err(fault) => Err(self.latch_fault(fault)),
        }
    }

    /// Issue software reset, wait for RESET to self-clear, and clear FIFO state.
    ///
    /// Reset clears the device's register configuration. The caller must
    /// configure and start the device again before reading samples.
    pub fn reset(&mut self) -> Result<(), DriverFault> {
        if self.identity.is_none() {
            return Err(self.latch_fault(DriverFault::NotProbed));
        }
        match self.reset_inner() {
            Ok(()) => {
                self.config = None;
                self.status = InputStatus::Missing;
                self.last_fault = None;
                Ok(())
            }
            Err(fault) => Err(self.latch_fault(fault)),
        }
    }

    /// Apply an explicit dual-channel SpO2-mode configuration.
    pub fn configure(&mut self, config: Max30102Config) -> Result<(), DriverFault> {
        if self.identity.is_none() {
            return Err(self.latch_fault(DriverFault::NotProbed));
        }
        if !config.is_valid() {
            return Err(self.latch_fault(DriverFault::InvalidConfiguration));
        }
        self.started = false;
        self.config = None;
        self.clear_pending();
        let result = self.apply_config(config);
        match result {
            Ok(()) => {
                self.config = Some(config);
                self.status = InputStatus::Missing;
                self.last_fault = None;
                self.next_sequence = 0;
                self.last_timestamp_us = None;
                Ok(())
            }
            Err(fault) => Err(self.latch_fault(fault)),
        }
    }

    /// Start dual-channel SpO2-mode acquisition after successful configuration.
    pub fn start(&mut self) -> Result<(), DriverFault> {
        if self.identity.is_none() {
            return Err(self.latch_fault(DriverFault::NotProbed));
        }
        if self.config.is_none() {
            return Err(self.latch_fault(DriverFault::NotConfigured));
        }
        let result = self.start_inner();
        match result {
            Ok(()) => {
                self.started = true;
                self.status = InputStatus::Valid;
                self.last_fault = None;
                Ok(())
            }
            Err(fault) => Err(self.latch_fault(fault)),
        }
    }

    /// Enter device shutdown mode and discard pending host-side samples.
    pub fn stop(&mut self) -> Result<(), DriverFault> {
        if self.identity.is_none() {
            return Err(self.latch_fault(DriverFault::NotProbed));
        }
        match self.write_register(REG_MODE_CONFIGURATION, MODE_SHUTDOWN | MODE_SPO2) {
            Ok(()) => {
                self.started = false;
                self.clear_pending();
                self.status = InputStatus::Missing;
                self.last_fault = None;
                Ok(())
            }
            Err(fault) => Err(self.latch_fault(fault)),
        }
    }

    /// Reset, restore the last explicit configuration, and restart acquisition.
    pub fn recover(&mut self) -> Result<(), DriverFault> {
        let Some(config) = self.config else {
            return Err(self.latch_fault(DriverFault::NotConfigured));
        };
        if self.identity.is_none() {
            return Err(self.latch_fault(DriverFault::NotProbed));
        }
        let result = (|| {
            self.reset_inner()?;
            self.apply_config(config)?;
            self.start_inner()
        })();
        match result {
            Ok(()) => {
                self.config = Some(config);
                self.started = true;
                self.status = InputStatus::Valid;
                self.last_fault = None;
                self.clear_pending();
                Ok(())
            }
            Err(fault) => Err(self.latch_fault(fault)),
        }
    }

    /// Return the probed device identity, if probing succeeded.
    pub const fn identity(&self) -> Option<Max30102Identity> {
        self.identity
    }

    /// Return datasheet-derived metadata for the active configuration.
    pub const fn configuration_metadata(&self) -> Option<Max30102ConfigurationMetadata> {
        match self.config {
            Some(config) => Some(config.metadata()),
            None => None,
        }
    }

    /// Return the most recent latched driver fault, if any.
    pub const fn last_fault(&self) -> Option<DriverFault> {
        self.last_fault
    }

    fn probe_inner(&mut self) -> Result<Max30102Identity, DriverFault> {
        let _interrupt_status = self.read_register(REG_INTERRUPT_STATUS_1)?;
        let mut bytes = [0u8; 2];
        self.read_registers(REG_REVISION_ID, &mut bytes)?;
        if bytes[1] != MAX30102_PART_ID {
            return Err(DriverFault::PartIdMismatch(bytes[1]));
        }
        Ok(Max30102Identity {
            revision_id: bytes[0],
            part_id: bytes[1],
        })
    }

    fn reset_inner(&mut self) -> Result<(), DriverFault> {
        self.started = false;
        self.clear_pending();
        self.write_register(REG_MODE_CONFIGURATION, MODE_RESET)?;
        let frequency = self.clock.frequency_hz();
        if frequency == 0 {
            return Err(DriverFault::ClockUnavailable);
        }
        let start = self.clock.now_ticks();
        let timeout_ticks =
            (frequency as u64 * self.transport.reset_timeout_us as u64).div_ceil(1_000_000);
        for _ in 0..RESET_POLL_LIMIT {
            if self.read_register(REG_MODE_CONFIGURATION)? & MODE_RESET == 0 {
                self.flush_fifo()?;
                self.config = None;
                self.status = InputStatus::Missing;
                self.last_fault = None;
                return Ok(());
            }
            let elapsed = self
                .clock
                .now_ticks()
                .checked_sub(start)
                .ok_or(DriverFault::NonMonotonicClock)?;
            if elapsed > timeout_ticks {
                return Err(DriverFault::ResetTimeout);
            }
        }
        Err(DriverFault::ResetTimeout)
    }

    fn apply_config(&mut self, config: Max30102Config) -> Result<(), DriverFault> {
        self.write_register(REG_MODE_CONFIGURATION, MODE_SHUTDOWN | MODE_SPO2)?;
        self.write_register(REG_FIFO_CONFIGURATION, config.fifo_configuration_register())?;
        self.write_register(REG_SPO2_CONFIGURATION, config.spo2_configuration_register())?;
        self.write_register(REG_RED_LED_AMPLITUDE, config.red_led_current_code)?;
        self.write_register(REG_IR_LED_AMPLITUDE, config.ir_led_current_code)?;
        self.flush_fifo()
    }

    fn start_inner(&mut self) -> Result<(), DriverFault> {
        self.flush_fifo()?;
        self.write_register(REG_MODE_CONFIGURATION, MODE_SPO2)
    }

    fn flush_fifo(&mut self) -> Result<(), DriverFault> {
        self.write_register(REG_FIFO_WRITE_POINTER, 0)?;
        self.write_register(REG_FIFO_OVERFLOW_COUNTER, 0)?;
        self.write_register(REG_FIFO_READ_POINTER, 0)?;
        self.clear_pending();
        Ok(())
    }

    fn read_fifo_pointers(&mut self) -> Result<(u8, u8, u8), DriverFault> {
        let mut pointers = [0u8; 3];
        self.read_registers(REG_FIFO_WRITE_POINTER, &mut pointers)?;
        if pointers
            .iter()
            .any(|pointer| pointer & !FIFO_POINTER_MASK != 0)
        {
            return Err(DriverFault::InvalidFifoPointer);
        }
        Ok((
            pointers[0] & FIFO_POINTER_MASK,
            pointers[1] & FIFO_OVERFLOW_MASK,
            pointers[2] & FIFO_POINTER_MASK,
        ))
    }

    fn fill_pending(&mut self) -> Result<bool, DriverFault> {
        let (write_pointer, overflow_count, read_pointer) = self.read_fifo_pointers()?;
        if overflow_count != 0 {
            return Err(DriverFault::FifoOverflow(overflow_count));
        }
        let available = write_pointer.wrapping_sub(read_pointer) & FIFO_POINTER_MASK;
        if available == 0 {
            return Ok(false);
        }
        let mut bytes = [0u8; MAX30102_FIFO_SAMPLE_BYTES];
        self.read_fifo_data(&mut bytes)?;
        let red = decode_fifo_triplet([bytes[0], bytes[1], bytes[2]])?;
        let ir = decode_fifo_triplet([bytes[3], bytes[4], bytes[5]])?;
        let config = self.config.ok_or(DriverFault::NotConfigured)?;
        if !config.raw_count_is_aligned(red) || !config.raw_count_is_aligned(ir) {
            return Err(DriverFault::InvalidFifoData);
        }
        self.pending = [
            Some(PendingChannel {
                channel_id: MAX30102_RED_CHANNEL_ID,
                led_slot_id: MAX30102_RED_LED_SLOT_ID,
                raw_count: red,
            }),
            Some(PendingChannel {
                channel_id: MAX30102_IR_CHANNEL_ID,
                led_slot_id: MAX30102_IR_LED_SLOT_ID,
                raw_count: ir,
            }),
        ];
        self.pending_head = 0;
        self.pending_len = 2;
        Ok(true)
    }

    fn read_fifo_data(
        &mut self,
        output: &mut [u8; MAX30102_FIFO_SAMPLE_BYTES],
    ) -> Result<(), DriverFault> {
        self.bus
            .write_read(
                I2C_ADDRESS,
                &[REG_FIFO_DATA],
                output,
                self.transport.operation_bounds,
            )
            .map_err(map_bus_error)
    }

    fn pop_pending(&mut self) -> Option<PendingChannel> {
        if self.pending_len == 0 {
            return None;
        }
        let pending = self.pending[self.pending_head].take();
        self.pending_head = (self.pending_head + 1) % self.pending.len();
        self.pending_len -= 1;
        pending
    }

    fn materialize_sample(&mut self, pending: PendingChannel) -> Result<PpgSample, DriverFault> {
        let config = self.config.ok_or(DriverFault::NotConfigured)?;
        let timestamp_us = self.now_us()?;
        if let Some(previous) = self.last_timestamp_us {
            if timestamp_us <= previous {
                return Err(DriverFault::NonMonotonicClock);
            }
        }
        let sequence = self.next_sequence;
        self.next_sequence = self
            .next_sequence
            .checked_add(1)
            .ok_or(DriverFault::SequenceOverflow)?;
        self.last_timestamp_us = Some(timestamp_us);
        let status = if pending.raw_count == config.saturation_raw_count() {
            InputStatus::Saturated
        } else {
            InputStatus::Valid
        };
        self.status = status;
        Ok(PpgSample {
            metadata: SampleMetadata {
                timestamp: TimestampMicros(timestamp_us),
                sequence: SequenceNumber(sequence),
                status,
            },
            channel_id: pending.channel_id,
            led_slot_id: pending.led_slot_id,
            raw_count: pending.raw_count,
            configuration_id: config.configuration_id,
        })
    }

    fn now_us(&self) -> Result<u64, DriverFault> {
        let frequency = self.clock.frequency_hz() as u64;
        if frequency == 0 {
            return Err(DriverFault::ClockUnavailable);
        }
        let ticks = self.clock.now_ticks();
        let whole_seconds = ticks / frequency;
        let remainder_ticks = ticks % frequency;
        let whole_us = whole_seconds
            .checked_mul(1_000_000)
            .ok_or(DriverFault::TimestampOverflow)?;
        let fractional_us = remainder_ticks
            .checked_mul(1_000_000)
            .ok_or(DriverFault::TimestampOverflow)?
            / frequency;
        whole_us
            .checked_add(fractional_us)
            .ok_or(DriverFault::TimestampOverflow)
    }

    fn read_register(&mut self, register: u8) -> Result<u8, DriverFault> {
        let mut value = [0u8; 1];
        self.read_registers(register, &mut value)?;
        Ok(value[0])
    }

    fn read_registers(&mut self, register: u8, output: &mut [u8]) -> Result<(), DriverFault> {
        self.bus
            .write_read(
                I2C_ADDRESS,
                &[register],
                output,
                self.transport.operation_bounds,
            )
            .map_err(map_bus_error)
    }

    fn write_register(&mut self, register: u8, value: u8) -> Result<(), DriverFault> {
        self.bus
            .write(
                I2C_ADDRESS,
                &[register, value],
                self.transport.operation_bounds,
            )
            .map_err(map_bus_error)
    }

    fn clear_pending(&mut self) {
        self.pending = [None, None];
        self.pending_head = 0;
        self.pending_len = 0;
    }

    fn latch_fault(&mut self, fault: DriverFault) -> DriverFault {
        self.started = false;
        self.clear_pending();
        self.last_fault = Some(fault);
        self.status = match fault {
            DriverFault::FifoOverflow(_) => InputStatus::FifoOverrun,
            DriverFault::BusTimeout
            | DriverFault::BusCancelled
            | DriverFault::BusUnsupported
            | DriverFault::BusInvalidArgument
            | DriverFault::BusBusy
            | DriverFault::BusTransferTooLarge
            | DriverFault::BusTransport => InputStatus::TransportFault,
            DriverFault::PartIdMismatch(_)
            | DriverFault::InvalidConfiguration
            | DriverFault::InvalidFifoPointer
            | DriverFault::InvalidFifoData => InputStatus::Invalid,
            _ => InputStatus::DeviceFault,
        };
        fault
    }
}

impl<B, C> PpgPort for Max30102Driver<B, C>
where
    B: I2cBus,
    C: MonotonicClock,
{
    fn status(&self) -> InputStatus {
        self.status
    }

    fn read(&mut self) -> SampleRead<PpgSample> {
        if !self.started {
            return SampleRead::Unavailable(self.status);
        }
        if self.pending_len == 0 {
            match self.fill_pending() {
                Ok(true) => {}
                Ok(false) => {
                    self.status = InputStatus::Missing;
                    return SampleRead::Unavailable(InputStatus::Missing);
                }
                Err(fault) => {
                    let status = status_for_fault(fault);
                    self.latch_fault(fault);
                    return SampleRead::Unavailable(status);
                }
            }
        }
        match self.pop_pending() {
            Some(pending) => match self.materialize_sample(pending) {
                Ok(sample) => SampleRead::Sample(sample),
                Err(fault) => {
                    let status = status_for_fault(fault);
                    self.latch_fault(fault);
                    SampleRead::Unavailable(status)
                }
            },
            None => {
                let fault = DriverFault::NoPendingSamples;
                self.latch_fault(fault);
                SampleRead::Unavailable(InputStatus::DeviceFault)
            }
        }
    }
}

fn decode_fifo_triplet(bytes: [u8; 3]) -> Result<u32, DriverFault> {
    let word = ((bytes[0] as u32) << 16) | ((bytes[1] as u32) << 8) | bytes[2] as u32;
    if word & 0x3F != 0 {
        return Err(DriverFault::InvalidFifoData);
    }
    Ok((word >> 6) & MAX30102_MAX_RAW_COUNT)
}

fn status_for_fault(fault: DriverFault) -> InputStatus {
    match fault {
        DriverFault::FifoOverflow(_) => InputStatus::FifoOverrun,
        DriverFault::BusTimeout
        | DriverFault::BusCancelled
        | DriverFault::BusUnsupported
        | DriverFault::BusInvalidArgument
        | DriverFault::BusBusy
        | DriverFault::BusTransferTooLarge
        | DriverFault::BusTransport => InputStatus::TransportFault,
        DriverFault::PartIdMismatch(_)
        | DriverFault::InvalidConfiguration
        | DriverFault::InvalidFifoPointer
        | DriverFault::InvalidFifoData => InputStatus::Invalid,
        _ => InputStatus::DeviceFault,
    }
}

fn map_bus_error<E>(error: BusError<E>) -> DriverFault {
    match error {
        BusError::Timeout => DriverFault::BusTimeout,
        BusError::Cancelled => DriverFault::BusCancelled,
        BusError::Unsupported => DriverFault::BusUnsupported,
        BusError::InvalidArgument => DriverFault::BusInvalidArgument,
        BusError::Busy => DriverFault::BusBusy,
        BusError::TransferTooLarge => DriverFault::BusTransferTooLarge,
        BusError::Transport(_) => DriverFault::BusTransport,
    }
}

#[cfg(test)]
extern crate std;

#[cfg(test)]
mod tests {
    use super::*;
    use core::cell::Cell;
    use std::collections::VecDeque;

    struct MockI2c {
        registers: [u8; 256],
        fifo: VecDeque<[u8; MAX30102_FIFO_SAMPLE_BYTES]>,
        fail_next: bool,
        hold_reset: bool,
    }

    impl Default for MockI2c {
        fn default() -> Self {
            Self {
                registers: [0; 256],
                fifo: VecDeque::new(),
                fail_next: false,
                hold_reset: false,
            }
        }
    }

    impl MockI2c {
        fn push_fifo_sample(&mut self, red: u32, ir: u32) {
            self.fifo
                .push_back([encode_raw(red), encode_raw(ir)].concat_array());
            let write = self.registers[REG_FIFO_WRITE_POINTER as usize] & FIFO_POINTER_MASK;
            self.registers[REG_FIFO_WRITE_POINTER as usize] =
                write.wrapping_add(1) & FIFO_POINTER_MASK;
        }
    }

    trait ConcatArray {
        fn concat_array(self) -> [u8; MAX30102_FIFO_SAMPLE_BYTES];
    }

    impl ConcatArray for [[u8; 3]; 2] {
        fn concat_array(self) -> [u8; MAX30102_FIFO_SAMPLE_BYTES] {
            [
                self[0][0], self[0][1], self[0][2], self[1][0], self[1][1], self[1][2],
            ]
        }
    }

    fn encode_raw(raw: u32) -> [u8; 3] {
        let word = raw << 6;
        [
            ((word >> 16) & 0xFF) as u8,
            ((word >> 8) & 0xFF) as u8,
            (word & 0xFF) as u8,
        ]
    }

    impl I2cBus for MockI2c {
        type Error = ();

        fn write(
            &mut self,
            _address: I2cAddress,
            bytes: &[u8],
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            if self.fail_next {
                self.fail_next = false;
                return Err(BusError::Timeout);
            }
            if bytes.len() != 2 {
                return Err(BusError::InvalidArgument);
            }
            let register = bytes[0];
            let value = bytes[1];
            self.registers[register as usize] = value;
            if register == REG_MODE_CONFIGURATION && value & MODE_RESET != 0 && !self.hold_reset {
                self.registers[register as usize] &= !MODE_RESET;
                self.registers[REG_FIFO_WRITE_POINTER as usize] = 0;
                self.registers[REG_FIFO_OVERFLOW_COUNTER as usize] = 0;
                self.registers[REG_FIFO_READ_POINTER as usize] = 0;
                self.fifo.clear();
            }
            if register == REG_FIFO_READ_POINTER && value == 0 {
                self.fifo.clear();
            }
            Ok(())
        }

        fn read(
            &mut self,
            _address: I2cAddress,
            output: &mut [u8],
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            if self.fail_next {
                self.fail_next = false;
                return Err(BusError::Timeout);
            }
            for (index, value) in output.iter_mut().enumerate() {
                *value = self.registers[index];
            }
            Ok(())
        }

        fn write_read(
            &mut self,
            _address: I2cAddress,
            write: &[u8],
            read: &mut [u8],
            _bounds: OperationBounds,
        ) -> Result<(), BusError<Self::Error>> {
            if self.fail_next {
                self.fail_next = false;
                return Err(BusError::Timeout);
            }
            if write.len() != 1 {
                return Err(BusError::InvalidArgument);
            }
            let register = write[0];
            if register == REG_INTERRUPT_STATUS_1 && read.len() == 1 {
                read[0] = self.registers[register as usize];
                self.registers[register as usize] = 0;
                return Ok(());
            }
            if register == REG_FIFO_DATA {
                if read.len() != MAX30102_FIFO_SAMPLE_BYTES {
                    return Err(BusError::InvalidArgument);
                }
                let sample = self.fifo.pop_front().ok_or(BusError::Busy)?;
                read.copy_from_slice(&sample);
                let pointer = self.registers[REG_FIFO_READ_POINTER as usize] & FIFO_POINTER_MASK;
                self.registers[REG_FIFO_READ_POINTER as usize] =
                    pointer.wrapping_add(1) & FIFO_POINTER_MASK;
                return Ok(());
            }
            for (index, value) in read.iter_mut().enumerate() {
                *value = self.registers[register.wrapping_add(index as u8) as usize];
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
            let ticks = self.ticks.get().saturating_add(10);
            self.ticks.set(ticks);
            ticks
        }

        fn frequency_hz(&self) -> u32 {
            1_000_000
        }
    }

    fn config() -> Max30102Config {
        Max30102Config {
            configuration_id: 30_102,
            adc_range: Max30102AdcRange::Na4096,
            sample_rate: Max30102SampleRate::Sps1000,
            pulse_width: Max30102PulseWidth::Us118,
            sample_average: Max30102SampleAverage::One,
            fifo_rollover_enabled: false,
            fifo_empty_samples_before_interrupt: 4,
            red_led_current_code: 0x0C,
            ir_led_current_code: 0x0C,
        }
    }

    fn driver() -> Max30102Driver<MockI2c, MockClock> {
        let mut bus = MockI2c::default();
        bus.registers[REG_REVISION_ID as usize] = 1;
        bus.registers[REG_PART_ID as usize] = MAX30102_PART_ID;
        bus.registers[REG_INTERRUPT_STATUS_1 as usize] = 0x01;
        let mut driver = Max30102Driver::new(
            bus,
            MockClock::new(),
            Max30102TransportConfig {
                operation_bounds: OperationBounds::new(8, 500).expect("valid bounds"),
                reset_timeout_us: 10_000,
            },
        )
        .expect("driver configuration");
        driver.probe().expect("probe");
        driver.reset().expect("reset");
        driver.configure(config()).expect("configure");
        driver.start().expect("start");
        driver
    }

    #[test]
    fn probe_config_and_conversion_metadata_match_datasheet_revision() {
        let driver = driver();
        let identity = driver.identity().expect("identity");
        assert_eq!(identity.part_id, 0x15);
        assert_eq!(identity.revision_id, 1);
        assert_eq!(driver.bus.registers[REG_INTERRUPT_STATUS_1 as usize], 0);
        assert_eq!(driver.bus.registers[REG_FIFO_CONFIGURATION as usize], 0x04);
        assert_eq!(driver.bus.registers[REG_SPO2_CONFIGURATION as usize], 0x35);
        assert_eq!(driver.bus.registers[REG_RED_LED_AMPLITUDE as usize], 0x0C);
        assert_eq!(driver.bus.registers[REG_IR_LED_AMPLITUDE as usize], 0x0C);
        let metadata = driver.configuration_metadata().expect("metadata");
        assert_eq!(metadata.adc_full_scale_na, 4_096);
        assert_eq!(metadata.adc_lsb_femtoamps, 15_630);
        assert_eq!(metadata.adc_resolution_bits, 16);
        assert_eq!(metadata.sample_rate_hz, 1_000);
        assert_eq!(metadata.channel_to_channel_us, 525);
        assert_eq!(metadata.red_led_current_ua_typical, 2_400);
    }

    #[test]
    fn fifo_pair_decodes_red_and_ir_and_preserves_saturation() {
        let mut driver = driver();
        driver.bus.push_fifo_sample(0x12_344, 0x3_FFFC);
        let SampleRead::Sample(red) = driver.read() else {
            panic!("expected RED sample");
        };
        let SampleRead::Sample(ir) = driver.read() else {
            panic!("expected IR sample");
        };
        assert_eq!(
            (red.channel_id, red.led_slot_id, red.raw_count),
            (1, 1, 0x12_344)
        );
        assert_eq!(
            (ir.channel_id, ir.led_slot_id, ir.raw_count),
            (2, 2, 0x3_FFFC)
        );
        assert_eq!(red.metadata.status, InputStatus::Valid);
        assert_eq!(ir.metadata.status, InputStatus::Saturated);
        assert!(ir.metadata.timestamp.0 > red.metadata.timestamp.0);
        assert!(ir.metadata.sequence.0 > red.metadata.sequence.0);
        assert_eq!(red.configuration_id, 30_102);
        assert_eq!(ir.configuration_id, 30_102);
    }

    #[test]
    fn hr_only_rate_is_rejected_in_spo2_mode() {
        let mut driver = driver();
        let mut invalid = config();
        invalid.sample_rate = Max30102SampleRate::Sps3200;
        invalid.pulse_width = Max30102PulseWidth::Us69;
        assert_eq!(
            driver.configure(invalid),
            Err(DriverFault::InvalidConfiguration)
        );
        assert_eq!(driver.status(), InputStatus::Invalid);
    }

    #[test]
    fn fifo_overflow_fails_closed_and_recovery_discards_old_samples() {
        let mut driver = driver();
        driver.bus.push_fifo_sample(100, 200);
        let SampleRead::Sample(first) = driver.read() else {
            panic!("expected first pre-fault sample");
        };
        let SampleRead::Sample(second) = driver.read() else {
            panic!("expected second pre-fault sample");
        };
        driver.bus.push_fifo_sample(150, 250);
        driver.bus.registers[REG_FIFO_OVERFLOW_COUNTER as usize] = 1;
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::FifoOverrun)
        );
        assert_eq!(driver.status(), InputStatus::FifoOverrun);
        driver.recover().expect("recovery");
        driver.bus.push_fifo_sample(300, 400);
        let SampleRead::Sample(sample) = driver.read() else {
            panic!("expected post-recovery sample");
        };
        assert_eq!(sample.raw_count, 300);
        assert!(sample.metadata.sequence.0 > second.metadata.sequence.0);
        assert!(sample.metadata.timestamp.0 > second.metadata.timestamp.0);
        assert!(second.metadata.sequence.0 > first.metadata.sequence.0);
    }

    #[test]
    fn transport_timeout_is_explicit_and_never_replays_stale_fifo_data() {
        let mut driver = driver();
        driver.bus.push_fifo_sample(100, 200);
        driver.bus.fail_next = true;
        assert_eq!(
            driver.read(),
            SampleRead::Unavailable(InputStatus::TransportFault)
        );
        assert_eq!(driver.last_fault(), Some(DriverFault::BusTimeout));
        driver.recover().expect("recovery");
        driver.bus.push_fifo_sample(500, 600);
        let SampleRead::Sample(sample) = driver.read() else {
            panic!("expected new sample");
        };
        assert_eq!(sample.raw_count, 500);
        assert_eq!(sample.metadata.sequence.0, 0);
    }

    #[test]
    fn fifo_words_with_nonzero_unused_bits_are_rejected() {
        let mut driver = driver();
        driver.bus.fifo.push_back([0x00, 0x00, 0x01, 0, 0, 0]);
        driver.bus.registers[REG_FIFO_WRITE_POINTER as usize] = 1;
        assert_eq!(driver.read(), SampleRead::Unavailable(InputStatus::Invalid));
        assert_eq!(driver.last_fault(), Some(DriverFault::InvalidFifoData));
    }
}
