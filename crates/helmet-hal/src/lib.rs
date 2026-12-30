#![no_std]
//! Typed hardware abstraction ports and a deterministic simulator backend.
//!
//! This crate transports raw, timestamped observations. It does not estimate
//! physiological values, classify falls, choose sample rates, or activate alerts.

/// Vendor-neutral board, processor, device and capability profile contracts.
pub mod platform;

/// Per-device identity binding and opaque key-provider lifecycle contracts.
pub mod device_identity;

/// Vendor-neutral bounded bus transaction interfaces.
pub mod bus;

/// Vendor-neutral MCU peripheral and board-service interfaces.
pub mod peripherals;

/// Versioned hardware profile, instance, and evidence binding contracts.
pub mod profile_schema;

/// Hardware-neutral bounded storage contract for power-fail-safe persistence.
pub mod power_storage;

/// Profile-driven, bounded power-monitor event contract.
pub mod power_management;

/// Optional, profile-selected local alert output contracts.
pub mod alert_output;

/// Fail-closed, build-time driver trust and activation policy.
pub mod driver_activation;

use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};

/// Metadata shared by all raw sensor observations.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SampleMetadata {
    /// Monotonic timestamp assigned at acquisition.
    pub timestamp: TimestampMicros,
    /// Per-device sequence number assigned at acquisition.
    pub sequence: SequenceNumber,
    /// Explicit acquisition/transport validity state.
    pub status: InputStatus,
}

/// Result of reading a typed sensor port.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SampleRead<T> {
    /// A raw observation; inspect its metadata status before processing.
    Sample(T),
    /// No usable observation is available from this port.
    Unavailable(InputStatus),
}

/// Raw optical observation; no bpm or SpO2 value is derived.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PpgSample {
    /// Timestamp, sequence, and validity metadata.
    pub metadata: SampleMetadata,
    /// Opaque optical channel identifier from the sensor configuration.
    pub channel_id: u8,
    /// Opaque LED slot identifier from the sensor configuration.
    pub led_slot_id: u8,
    /// Unconverted optical ADC count.
    pub raw_count: u32,
    /// Identifier for the acquisition configuration used for this sample.
    pub configuration_id: u32,
}

/// Raw six-axis inertial observation; no orientation or fall label is derived.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ImuSample {
    /// Timestamp, sequence, and validity metadata.
    pub metadata: SampleMetadata,
    /// Unconverted three-axis accelerometer counts.
    pub acceleration_counts: [i16; 3],
    /// Unconverted three-axis gyroscope counts.
    pub angular_rate_counts: [i16; 3],
    /// Identifier for the acquisition configuration used for this sample.
    pub configuration_id: u32,
}

/// Raw environmental observation; values remain sensor ADC counts.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EnvironmentalSample {
    /// Timestamp, sequence, and validity metadata.
    pub metadata: SampleMetadata,
    /// Raw temperature ADC count; None when the channel was skipped or absent.
    pub raw_temperature: Option<u32>,
    /// Raw pressure ADC count; None when the channel was skipped or absent.
    pub raw_pressure: Option<u32>,
    /// Raw humidity ADC count; None when the channel was skipped or absent.
    pub raw_humidity: Option<u16>,
    /// Optional raw gas ADC and sensor validity flags; None for sensors without gas.
    /// This field never implies compensated gas resistance, IAQ, or VOC output.
    pub raw_gas_resistance: Option<RawGasResistance>,
    /// Stable identity of the factory calibration coefficients used by the driver.
    pub calibration_id: u32,
    /// Identifier for the acquisition configuration used for this sample.
    pub configuration_id: u32,
}

/// Raw gas-resistance ADC observation. No resistance, IAQ, or VOC value is derived.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RawGasResistance {
    /// Uncompensated 10-bit gas ADC count.
    pub adc: u16,
    /// Uncompensated 4-bit gas range code.
    pub range: u8,
    /// Sensor gas-measurement-valid flag.
    pub gas_valid: bool,
    /// Sensor heater-stability flag.
    pub heater_stable: bool,
}

impl RawGasResistance {
    /// Whether the raw ADC and range fit their documented register widths.
    pub const fn is_well_formed(self) -> bool {
        self.adc <= 1023 && self.range <= 15
    }

    /// Whether the sensor asserted both gas-validity and heater-stability flags.
    pub const fn is_valid_and_stable(self) -> bool {
        self.gas_valid && self.heater_stable
    }
}

/// Typed port implemented by physical environmental drivers and the simulator.
// REQ: SYS-02
pub trait EnvironmentalPort {
    /// Current transport/device status for the environmental channels.
    fn status(&self) -> InputStatus;
    /// Read the next raw environmental observation.
    fn read(&mut self) -> SampleRead<EnvironmentalSample>;
}

/// Typed port implemented by physical optical drivers and the simulator.
// REQ: SYS-02
pub trait PpgPort {
    /// Current transport/device status for the optical channel.
    fn status(&self) -> InputStatus;
    /// Read the next raw optical observation.
    fn read(&mut self) -> SampleRead<PpgSample>;
}

/// Typed port implemented by physical inertial drivers and the simulator.
pub trait ImuPort {
    /// Current transport/device status for the inertial channel.
    fn status(&self) -> InputStatus;
    /// Read the next raw inertial observation.
    fn read(&mut self) -> SampleRead<ImuSample>;
}

/// Error returned when a bounded simulator queue cannot accept a sample.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum QueueError {
    /// The queue is full; existing unread samples were not overwritten.
    Full,
}

struct FixedQueue<T: Copy, const N: usize> {
    items: [Option<T>; N],
    head: usize,
    len: usize,
}

impl<T: Copy, const N: usize> FixedQueue<T, N> {
    const fn new() -> Self {
        Self {
            items: [None; N],
            head: 0,
            len: 0,
        }
    }

    fn push(&mut self, sample: T) -> Result<(), QueueError> {
        if self.len >= N {
            return Err(QueueError::Full);
        }

        let tail = (self.head + self.len) % N;
        self.items[tail] = Some(sample);
        self.len += 1;
        Ok(())
    }

    fn pop(&mut self) -> Option<T> {
        if self.len == 0 {
            return None;
        }

        let sample = self.items[self.head].take();
        self.head = (self.head + 1) % N;
        self.len -= 1;
        sample
    }

    fn clear(&mut self) {
        self.items = [None; N];
        self.head = 0;
        self.len = 0;
    }
}

/// Deterministic fixed-capacity simulator implementing the physical HAL ports.
///
/// Capacity is selected by the caller; no heap allocation or sample-rate
/// assumption is introduced. Faulting a channel discards its buffered samples
/// so old observations cannot be replayed as fresh after recovery.
pub struct SimulatorBackend<const N: usize> {
    optical: FixedQueue<PpgSample, N>,
    imu: FixedQueue<ImuSample, N>,
    environmental: FixedQueue<EnvironmentalSample, N>,
    optical_status: InputStatus,
    imu_status: InputStatus,
    environmental_status: InputStatus,
}

impl<const N: usize> SimulatorBackend<N> {
    /// Create an empty simulator with both ports transport-ready.
    pub const fn new() -> Self {
        Self {
            optical: FixedQueue::new(),
            imu: FixedQueue::new(),
            environmental: FixedQueue::new(),
            optical_status: InputStatus::Valid,
            imu_status: InputStatus::Valid,
            environmental_status: InputStatus::Valid,
        }
    }

    /// Queue one raw optical observation without overwriting unread data.
    pub fn push_ppg(&mut self, sample: PpgSample) -> Result<(), QueueError> {
        self.optical.push(sample)
    }

    /// Queue one raw inertial observation without overwriting unread data.
    pub fn push_imu(&mut self, sample: ImuSample) -> Result<(), QueueError> {
        self.imu.push(sample)
    }

    /// Queue one raw environmental observation without overwriting unread data.
    pub fn push_environmental(&mut self, sample: EnvironmentalSample) -> Result<(), QueueError> {
        self.environmental.push(sample)
    }

    /// Set environmental port status; non-valid states discard buffered samples.
    pub fn set_environmental_status(&mut self, status: InputStatus) {
        if !status.is_usable() {
            self.environmental.clear();
        }
        self.environmental_status = status;
    }

    /// Set optical port status; non-valid states discard buffered samples.
    pub fn set_optical_status(&mut self, status: InputStatus) {
        if !status.is_usable() {
            self.optical.clear();
        }
        self.optical_status = status;
    }

    /// Set inertial port status; non-valid states discard buffered samples.
    pub fn set_imu_status(&mut self, status: InputStatus) {
        if !status.is_usable() {
            self.imu.clear();
        }
        self.imu_status = status;
    }
}

impl<const N: usize> Default for SimulatorBackend<N> {
    fn default() -> Self {
        Self::new()
    }
}

impl<const N: usize> PpgPort for SimulatorBackend<N> {
    fn status(&self) -> InputStatus {
        self.optical_status
    }

    fn read(&mut self) -> SampleRead<PpgSample> {
        if !self.optical_status.is_usable() {
            return SampleRead::Unavailable(self.optical_status);
        }

        match self.optical.pop() {
            Some(sample) => SampleRead::Sample(sample),
            None => SampleRead::Unavailable(InputStatus::Missing),
        }
    }
}

impl<const N: usize> EnvironmentalPort for SimulatorBackend<N> {
    fn status(&self) -> InputStatus {
        self.environmental_status
    }

    fn read(&mut self) -> SampleRead<EnvironmentalSample> {
        if !self.environmental_status.is_usable() {
            return SampleRead::Unavailable(self.environmental_status);
        }
        match self.environmental.pop() {
            Some(sample) => SampleRead::Sample(sample),
            None => SampleRead::Unavailable(InputStatus::Missing),
        }
    }
}

impl<const N: usize> ImuPort for SimulatorBackend<N> {
    fn status(&self) -> InputStatus {
        self.imu_status
    }

    fn read(&mut self) -> SampleRead<ImuSample> {
        if !self.imu_status.is_usable() {
            return SampleRead::Unavailable(self.imu_status);
        }

        match self.imu.pop() {
            Some(sample) => SampleRead::Sample(sample),
            None => SampleRead::Unavailable(InputStatus::Missing),
        }
    }
}

#[cfg(test)]
mod tests;
