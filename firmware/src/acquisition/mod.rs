//! Bounded, profile-driven multi-instance sensor acquisition orchestration.
//!
//! The platform supplies each instance's role, period, configuration identity,
//! and clock-domain anchor. This module does not choose sensor rates or infer
//! hardware facts. Polling, interrupt, and DMA adapters report completion into
//! the same bounded queue; the caller owns the actual bus/IRQ/DMA resources.

use helmet_core::InputStatus;
use helmet_hal::peripherals::timebase::{ClockDomain, MonotonicTimebase, TimebaseError};
use helmet_hal::{ImuSample, PpgSample, SampleMetadata};

/// Sensor role declared by the selected hardware profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SensorRole {
    /// Raw optical acquisition.
    Ppg,
    /// Raw six-axis inertial acquisition.
    Imu,
}

/// Completion path used by a platform adapter.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CompletionSource {
    /// A bounded polling operation completed.
    Polling,
    /// A hardware interrupt signalled data readiness.
    Interrupt,
    /// A bounded DMA transfer completed.
    Dma,
}

/// A typed raw observation accepted by the acquisition coordinator.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AcquisitionSample {
    /// Raw optical sample.
    Ppg(PpgSample),
    /// Raw six-axis inertial sample.
    Imu(ImuSample),
}

impl AcquisitionSample {
    /// Sensor role carried by this sample.
    pub const fn role(self) -> SensorRole {
        match self {
            Self::Ppg(_) => SensorRole::Ppg,
            Self::Imu(_) => SensorRole::Imu,
        }
    }

    /// Original driver metadata, including its device sequence and timestamp.
    pub const fn metadata(self) -> SampleMetadata {
        match self {
            Self::Ppg(sample) => sample.metadata,
            Self::Imu(sample) => sample.metadata,
        }
    }

    /// Profile configuration identity attached by the device driver.
    pub const fn configuration_id(self) -> u32 {
        match self {
            Self::Ppg(sample) => sample.configuration_id,
            Self::Imu(sample) => sample.configuration_id,
        }
    }
}

/// Validated scheduling inputs for one physical or simulated sensor instance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SensorSchedule {
    /// Unique profile-local instance identifier.
    pub instance_id: u32,
    /// Sensor role implemented by this instance.
    pub role: SensorRole,
    /// Explicit period from the selected profile, in microseconds.
    pub period_us: u64,
    /// Configuration identity expected from the driver.
    pub configuration_id: u32,
    /// First scheduled acquisition time in the shared epoch.
    pub first_due_us: u64,
    /// Explicit mapping from this source's counter to the shared epoch.
    pub clock_domain: ClockDomain,
}

impl SensorSchedule {
    /// Create a schedule without inferring any rate or configuration values.
    pub const fn new(
        instance_id: u32,
        role: SensorRole,
        period_us: u64,
        configuration_id: u32,
        first_due_us: u64,
        clock_domain: ClockDomain,
    ) -> Result<Self, AcquisitionError> {
        if instance_id == 0 {
            return Err(AcquisitionError::InvalidInstanceId);
        }
        if period_us == 0 {
            return Err(AcquisitionError::InvalidPeriod);
        }
        Ok(Self {
            instance_id,
            role,
            period_us,
            configuration_id,
            first_due_us,
            clock_domain,
        })
    }
}

/// One due acquisition slot. It must be completed or explicitly marked missed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DueSensor {
    /// Profile-local sensor instance.
    pub instance_id: u32,
    /// Scheduled time of this acquisition slot in the common epoch.
    pub scheduled_at_us: u64,
    /// Earlier slots skipped because this poll arrived late or a prior slot
    /// was not completed before the next period.
    pub skipped_periods: u64,
}

/// Immutable record placed in the bounded acquisition queue.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AcquisitionRecord {
    /// Profile-local sensor instance.
    pub instance_id: u32,
    /// Coordinator-owned, strictly increasing per-instance sequence.
    pub acquisition_sequence: u64,
    /// Scheduled slot time in the common epoch.
    pub scheduled_at_us: u64,
    /// Timestamp converted from the source counter into the common epoch.
    pub common_timestamp_us: u64,
    /// Original device counter value supplied to the timebase.
    pub source_ticks: u64,
    /// Adapter completion path.
    pub completion_source: CompletionSource,
    /// Original raw sample and device metadata, preserved without conversion.
    pub sample: AcquisitionSample,
}

/// Observable per-instance acquisition counters.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SensorStats {
    /// Number of scheduled slots not completed.
    pub missed_periods: u64,
    /// Number of samples accepted into the bounded queue.
    pub completed_samples: u64,
    /// Number of completion attempts rejected because the queue was full.
    pub backpressure_events: u64,
    /// Last common timestamp accepted for this instance.
    pub last_completed_us: Option<u64>,
    /// Last driver-provided device timestamp accepted for this instance.
    pub last_device_timestamp_us: Option<u64>,
    /// Last coordinator-owned sequence number.
    pub last_sequence: u64,
}

/// Acquisition coordinator failures. Every loss/backpressure path is explicit.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AcquisitionError {
    /// Instance identifiers must be nonzero.
    InvalidInstanceId,
    /// The profile must supply a nonzero sample period.
    InvalidPeriod,
    /// An instance identifier is already registered.
    DuplicateInstance,
    /// No fixed sensor slot remains.
    SensorCapacityFull,
    /// The requested instance is not registered.
    UnknownInstance,
    /// The instance is stopped.
    SensorStopped,
    /// The coordinator is shut down.
    EngineStopped,
    /// The sample role does not match the selected profile.
    RoleMismatch,
    /// The sample's configuration identity does not match the profile.
    ConfigurationMismatch,
    /// The driver supplied an unusable sample status.
    SampleNotUsable(InputStatus),
    /// The completion does not match the currently pending due slot.
    StaleCompletion,
    /// The converted common timestamp did not strictly advance.
    NonMonotonicTimestamp,
    /// The driver's own sample timestamp did not strictly advance.
    NonMonotonicDeviceTimestamp,
    /// A schedule or counter arithmetic operation overflowed.
    CounterOverflow,
    /// The source clock could not be converted into the common epoch.
    Timebase(TimebaseError),
    /// The fixed queue is full; the pending completion may be retried after
    /// capacity becomes available.
    QueueFull,
}

#[derive(Clone, Copy)]
struct SensorState {
    instance_id: u32,
    role: SensorRole,
    period_us: u64,
    configuration_id: u32,
    next_due_us: u64,
    pending_due_us: Option<u64>,
    active: bool,
    timebase: MonotonicTimebase,
    last_completed_us: Option<u64>,
    last_device_timestamp_us: Option<u64>,
    sequence: u64,
    missed_periods: u64,
    completed_samples: u64,
    backpressure_events: u64,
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

    fn is_full(&self) -> bool {
        self.len >= N
    }

    fn push(&mut self, value: T) -> Result<(), T> {
        if self.is_full() {
            return Err(value);
        }
        let tail = (self.head + self.len) % N;
        self.items[tail] = Some(value);
        self.len += 1;
        Ok(())
    }

    fn pop(&mut self) -> Option<T> {
        if self.len == 0 {
            return None;
        }
        let value = self.items[self.head].take();
        self.head = (self.head + 1) % N;
        self.len -= 1;
        value
    }

    fn clear(&mut self) -> usize {
        let discarded = self.len;
        self.items = [None; N];
        self.head = 0;
        self.len = 0;
        discarded
    }
}

/// Fixed-capacity multi-instance scheduler and acquisition queue.
///
/// The coordinator owns per-instance acquisition sequences and missed-slot
/// accounting. Device-driver sequence numbers and raw values remain intact in
/// each record. A queue-full result is explicit and leaves the due slot pending
/// so the caller can retry after draining the queue.
pub struct AcquisitionEngine<const SENSORS: usize, const QUEUE: usize> {
    sensors: [Option<SensorState>; SENSORS],
    queue: FixedQueue<AcquisitionRecord, QUEUE>,
    running: bool,
}

impl<const SENSORS: usize, const QUEUE: usize> AcquisitionEngine<SENSORS, QUEUE> {
    /// Create an empty, running coordinator with compile-time capacities.
    pub const fn new() -> Self {
        Self {
            sensors: [None; SENSORS],
            queue: FixedQueue::new(),
            running: true,
        }
    }

    /// Register one profile-selected sensor instance.
    pub fn add_sensor(&mut self, schedule: SensorSchedule) -> Result<(), AcquisitionError> {
        if !self.running {
            return Err(AcquisitionError::EngineStopped);
        }
        if schedule.instance_id == 0 {
            return Err(AcquisitionError::InvalidInstanceId);
        }
        if schedule.period_us == 0 {
            return Err(AcquisitionError::InvalidPeriod);
        }
        if self
            .sensors
            .iter()
            .flatten()
            .any(|sensor| sensor.instance_id == schedule.instance_id)
        {
            return Err(AcquisitionError::DuplicateInstance);
        }
        let slot = self
            .sensors
            .iter()
            .position(Option::is_none)
            .ok_or(AcquisitionError::SensorCapacityFull)?;
        self.sensors[slot] = Some(SensorState {
            instance_id: schedule.instance_id,
            role: schedule.role,
            period_us: schedule.period_us,
            configuration_id: schedule.configuration_id,
            next_due_us: schedule.first_due_us,
            pending_due_us: None,
            active: true,
            timebase: MonotonicTimebase::new(schedule.clock_domain),
            last_completed_us: None,
            last_device_timestamp_us: None,
            sequence: 0,
            missed_periods: 0,
            completed_samples: 0,
            backpressure_events: 0,
        });
        Ok(())
    }

    /// Return all due instances once, skipping missed periods rather than
    /// generating an unbounded catch-up burst.
    pub fn due(
        &mut self,
        now_us: u64,
    ) -> Result<[Option<DueSensor>; SENSORS], AcquisitionError> {
        if !self.running {
            return Err(AcquisitionError::EngineStopped);
        }
        let mut next_sensors = self.sensors;
        let mut due = [None; SENSORS];

        for (index, entry) in next_sensors.iter_mut().enumerate() {
            let Some(sensor) = entry.as_mut() else {
                continue;
            };
            if !sensor.active || now_us < sensor.next_due_us {
                continue;
            }

            let mut skipped = 0u64;
            if sensor.pending_due_us.take().is_some() {
                skipped = skipped
                    .checked_add(1)
                    .ok_or(AcquisitionError::CounterOverflow)?;
            }

            let late_periods = (now_us - sensor.next_due_us) / sensor.period_us;
            skipped = skipped
                .checked_add(late_periods)
                .ok_or(AcquisitionError::CounterOverflow)?;
            let skipped_ticks = late_periods
                .checked_mul(sensor.period_us)
                .ok_or(AcquisitionError::CounterOverflow)?;
            let scheduled_at_us = sensor
                .next_due_us
                .checked_add(skipped_ticks)
                .ok_or(AcquisitionError::CounterOverflow)?;
            let next_due_us = scheduled_at_us
                .checked_add(sensor.period_us)
                .ok_or(AcquisitionError::CounterOverflow)?;
            sensor.missed_periods = sensor
                .missed_periods
                .checked_add(skipped)
                .ok_or(AcquisitionError::CounterOverflow)?;
            sensor.next_due_us = next_due_us;
            sensor.pending_due_us = Some(scheduled_at_us);
            due[index] = Some(DueSensor {
                instance_id: sensor.instance_id,
                scheduled_at_us,
                skipped_periods: skipped,
            });
        }

        self.sensors = next_sensors;
        Ok(due)
    }

    /// Accept a completed read using the instance's explicit source clock.
    ///
    /// Call only after a polling, interrupt, or DMA operation has completed;
    /// do not perform bus I/O or blocking work inside an interrupt handler.
    pub fn complete(
        &mut self,
        due: DueSensor,
        source_ticks: u64,
        completion_source: CompletionSource,
        sample: AcquisitionSample,
    ) -> Result<(), AcquisitionError> {
        if !self.running {
            return Err(AcquisitionError::EngineStopped);
        }
        let index = self
            .sensors
            .iter()
            .position(|entry| entry.is_some_and(|sensor| sensor.instance_id == due.instance_id))
            .ok_or(AcquisitionError::UnknownInstance)?;
        let mut sensor = self.sensors[index].ok_or(AcquisitionError::UnknownInstance)?;

        if !sensor.active {
            return Err(AcquisitionError::SensorStopped);
        }
        if sensor.pending_due_us != Some(due.scheduled_at_us) {
            return Err(AcquisitionError::StaleCompletion);
        }
        if sample.role() != sensor.role {
            return Err(AcquisitionError::RoleMismatch);
        }
        if sample.configuration_id() != sensor.configuration_id {
            return Err(AcquisitionError::ConfigurationMismatch);
        }
        let metadata = sample.metadata();
        if !metadata.status.is_usable() {
            return Err(AcquisitionError::SampleNotUsable(metadata.status));
        }
        if let Some(previous) = sensor.last_device_timestamp_us {
            if metadata.timestamp.0 <= previous {
                return Err(AcquisitionError::NonMonotonicDeviceTimestamp);
            }
        }
        if self.queue.is_full() {
            sensor.backpressure_events = sensor
                .backpressure_events
                .checked_add(1)
                .ok_or(AcquisitionError::CounterOverflow)?;
            self.sensors[index] = Some(sensor);
            return Err(AcquisitionError::QueueFull);
        }

        let mut next_timebase = sensor.timebase;
        let timestamp = next_timebase
            .observe(source_ticks)
            .map_err(AcquisitionError::Timebase)?;
        if let Some(previous) = sensor.last_completed_us {
            if timestamp.0 <= previous {
                return Err(AcquisitionError::NonMonotonicTimestamp);
            }
        }
        let sequence = sensor
            .sequence
            .checked_add(1)
            .ok_or(AcquisitionError::CounterOverflow)?;
        let completed_samples = sensor
            .completed_samples
            .checked_add(1)
            .ok_or(AcquisitionError::CounterOverflow)?;

        let record = AcquisitionRecord {
            instance_id: sensor.instance_id,
            acquisition_sequence: sequence,
            scheduled_at_us: due.scheduled_at_us,
            common_timestamp_us: timestamp.0,
            source_ticks,
            completion_source,
            sample,
        };
        if self.queue.push(record).is_err() {
            sensor.backpressure_events = sensor
                .backpressure_events
                .checked_add(1)
                .ok_or(AcquisitionError::CounterOverflow)?;
            self.sensors[index] = Some(sensor);
            return Err(AcquisitionError::QueueFull);
        }

        sensor.timebase = next_timebase;
        sensor.last_completed_us = Some(timestamp.0);
        sensor.last_device_timestamp_us = Some(metadata.timestamp.0);
        sensor.sequence = sequence;
        sensor.completed_samples = completed_samples;
        sensor.pending_due_us = None;
        self.sensors[index] = Some(sensor);
        Ok(())
    }

    /// Explicitly mark a pending due slot as missed.
    pub fn mark_missed(&mut self, due: DueSensor) -> Result<(), AcquisitionError> {
        let index = self
            .sensors
            .iter()
            .position(|entry| entry.is_some_and(|sensor| sensor.instance_id == due.instance_id))
            .ok_or(AcquisitionError::UnknownInstance)?;
        let mut sensor = self.sensors[index].ok_or(AcquisitionError::UnknownInstance)?;
        if sensor.pending_due_us != Some(due.scheduled_at_us) {
            return Err(AcquisitionError::StaleCompletion);
        }
        sensor.missed_periods = sensor
            .missed_periods
            .checked_add(1)
            .ok_or(AcquisitionError::CounterOverflow)?;
        sensor.pending_due_us = None;
        self.sensors[index] = Some(sensor);
        Ok(())
    }

    /// Stop one instance without discarding already queued records.
    pub fn stop_sensor(&mut self, instance_id: u32) -> Result<(), AcquisitionError> {
        let sensor = self
            .sensors
            .iter_mut()
            .flatten()
            .find(|sensor| sensor.instance_id == instance_id)
            .ok_or(AcquisitionError::UnknownInstance)?;
        sensor.active = false;
        sensor.pending_due_us = None;
        Ok(())
    }

    /// Restart one stopped instance with a fresh first deadline and new clock
    /// anchor. Its acquisition sequence and missed counters are retained.
    pub fn recover_sensor(
        &mut self,
        instance_id: u32,
        now_us: u64,
        clock_domain: ClockDomain,
    ) -> Result<(), AcquisitionError> {
        if !self.running {
            return Err(AcquisitionError::EngineStopped);
        }
        let sensor = self
            .sensors
            .iter_mut()
            .flatten()
            .find(|sensor| sensor.instance_id == instance_id)
            .ok_or(AcquisitionError::UnknownInstance)?;
        sensor.next_due_us = now_us
            .checked_add(sensor.period_us)
            .ok_or(AcquisitionError::CounterOverflow)?;
        sensor.pending_due_us = None;
        sensor.active = true;
        sensor.timebase = MonotonicTimebase::new(clock_domain);
        sensor.last_device_timestamp_us = None;
        Ok(())
    }

    /// Stop all instances and discard queued records, returning the exact count
    /// of records discarded so shutdown loss cannot be silent.
    pub fn shutdown(&mut self) -> usize {
        self.running = false;
        for sensor in self.sensors.iter_mut().flatten() {
            sensor.active = false;
            sensor.pending_due_us = None;
        }
        self.queue.clear()
    }

    /// Recover all registered instances after a controlled restart.
    ///
    /// Existing sequences and last accepted timestamps are retained. The caller
    /// must call recover_sensor when a device clock has reset or changed.
    pub fn recover(&mut self, now_us: u64) -> Result<usize, AcquisitionError> {
        let mut next_sensors = self.sensors;
        for sensor in next_sensors.iter_mut().flatten() {
            sensor.next_due_us = now_us
                .checked_add(sensor.period_us)
                .ok_or(AcquisitionError::CounterOverflow)?;
            sensor.pending_due_us = None;
            sensor.active = true;
        }
        let discarded = self.queue.clear();
        self.sensors = next_sensors;
        self.running = true;
        Ok(discarded)
    }

    /// Remove and return the oldest completed record.
    pub fn pop(&mut self) -> Option<AcquisitionRecord> {
        self.queue.pop()
    }

    /// Read counters for one registered instance.
    pub fn stats(&self, instance_id: u32) -> Option<SensorStats> {
        self.sensors.iter().flatten().find_map(|sensor| {
            (sensor.instance_id == instance_id).then_some(SensorStats {
                missed_periods: sensor.missed_periods,
                completed_samples: sensor.completed_samples,
                backpressure_events: sensor.backpressure_events,
                last_completed_us: sensor.last_completed_us,
                last_device_timestamp_us: sensor.last_device_timestamp_us,
                last_sequence: sensor.sequence,
            })
        })
    }

    /// Number of completed records currently buffered.
    pub const fn queued(&self) -> usize {
        self.queue.len
    }

    /// Whether new due slots and completions are accepted.
    pub const fn is_running(&self) -> bool {
        self.running
    }
}

impl<const SENSORS: usize, const QUEUE: usize> Default for AcquisitionEngine<SENSORS, QUEUE> {
    fn default() -> Self {
        Self::new()
    }
}
