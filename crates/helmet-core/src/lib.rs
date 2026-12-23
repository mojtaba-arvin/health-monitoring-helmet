#![no_std]
//! Deterministic platform-independent processing primitives.
//!
//! This crate defines deterministic transport-independent sample ordering,
//! signal quality, calibrated candidate estimators, source fusion, and local
//! notice policy. It contains no sensor drivers or platform I/O and does not
//! infer clinical thresholds, diagnoses, or emergency escalation.

/// Non-numeric alert state machine and its typed transition contract.
pub mod alert;

/// Network-independent local candidate notice policy.
pub mod alert_policy;

/// Stable cross-component error codes and safe client-facing envelopes.
pub mod error_taxonomy;

/// Hardware-independent energy degradation, power-fail and recovery policy.
pub mod power;

/// Versioned calibration binding and validity contracts.
pub mod calibration;

/// Hardware-neutral IMU motion features and candidate event policy.
pub mod imu;

/// Auditable time-aligned fusion of PPG and IMU candidate outputs.
pub mod fusion;

/// Evidence-gated server policy for independent fall-candidate corroboration.
pub mod fall_confirmation;

/// Raw-preserving PPG signal quality and bounded preprocessing.
pub mod ppg;

/// Monotonic device timestamp in microseconds.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct TimestampMicros(pub u64);

impl TimestampMicros {
    /// Return elapsed microseconds from an earlier timestamp.
    ///
    /// Equal or decreasing timestamps are rejected rather than wrapped.
    pub const fn elapsed_since(self, earlier: Self) -> Result<u64, ProcessingError> {
        if self.0 > earlier.0 {
            Ok(self.0 - earlier.0)
        } else {
            Err(ProcessingError::NonMonotonicTimestamp)
        }
    }
}

/// Per-device monotonically increasing sample sequence number.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct SequenceNumber(pub u64);

/// Explicit status for a raw sensor observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InputStatus {
    /// Input passed transport, integrity, and basic validity checks.
    Valid,
    /// A legacy or unspecified fault reported by an existing adapter.
    Fault,
    /// An expected input was not received.
    Missing,
    /// Input exceeded the consumer's permitted age.
    Stale,
    /// The sensor or converter reported a saturated value.
    Saturated,
    /// Input failed format or validity checks.
    Invalid,
    /// A transport or bus operation failed.
    TransportFault,
    /// The sensor reported an internal device fault.
    DeviceFault,
    /// The sensor FIFO reported an overrun.
    FifoOverrun,
}

impl InputStatus {
    /// Whether the observation may be passed to downstream processing.
    pub const fn is_usable(self) -> bool {
        matches!(self, Self::Valid)
    }
}

/// Ordering information for one raw observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SampleCursor {
    /// Monotonic acquisition timestamp.
    pub timestamp: TimestampMicros,
    /// Sequence number assigned by the producing device.
    pub sequence: SequenceNumber,
}

/// Typed error from validating an observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ProcessingError {
    /// The observation is not usable; its exact status is retained.
    InputFault(InputStatus),
    /// Timestamp did not strictly advance.
    NonMonotonicTimestamp,
    /// Sequence number did not strictly advance.
    NonIncreasingSequence,
}

/// Check monotonic timestamp ordering without assuming a sample rate.
pub const fn validate_timestamp(
    previous: TimestampMicros,
    current: TimestampMicros,
) -> Result<(), ProcessingError> {
    if current.0 > previous.0 {
        Ok(())
    } else {
        Err(ProcessingError::NonMonotonicTimestamp)
    }
}

/// Check per-device sequence ordering.
pub const fn validate_sequence(
    previous: SequenceNumber,
    current: SequenceNumber,
) -> Result<(), ProcessingError> {
    if current.0 > previous.0 {
        Ok(())
    } else {
        Err(ProcessingError::NonIncreasingSequence)
    }
}

/// Validate an observation before it enters downstream processing.
///
/// The first observation has no predecessor. Later observations must advance
/// both timestamp and sequence. Invalid input is rejected before ordering
/// checks so the original fault status is never hidden.
pub const fn validate_observation(
    previous: Option<SampleCursor>,
    current: SampleCursor,
    status: InputStatus,
) -> Result<(), ProcessingError> {
    if !status.is_usable() {
        return Err(ProcessingError::InputFault(status));
    }

    if let Some(previous) = previous {
        if let Err(error) = validate_timestamp(previous.timestamp, current.timestamp) {
            return Err(error);
        }
        if let Err(error) = validate_sequence(previous.sequence, current.sequence) {
            return Err(error);
        }
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cursor(timestamp: u64, sequence: u64) -> SampleCursor {
        SampleCursor {
            timestamp: TimestampMicros(timestamp),
            sequence: SequenceNumber(sequence),
        }
    }

    /// Contract tests for explicit input validity and monotonic ordering.
    // REQ: SYS-01
    #[test]
    fn test_core_contract_tests() {
        assert_eq!(
            validate_observation(None, cursor(1, 1), InputStatus::Valid),
            Ok(())
        );
        assert_eq!(
            validate_observation(Some(cursor(1, 1)), cursor(2, 2), InputStatus::Valid),
            Ok(())
        );
        assert_eq!(
            validate_observation(Some(cursor(1, 1)), cursor(2, 2), InputStatus::Stale),
            Err(ProcessingError::InputFault(InputStatus::Stale))
        );
        assert_eq!(
            validate_observation(Some(cursor(1, 1)), cursor(2, 1), InputStatus::Valid),
            Err(ProcessingError::NonIncreasingSequence)
        );
        assert_eq!(
            validate_observation(Some(cursor(2, 1)), cursor(1, 2), InputStatus::Valid),
            Err(ProcessingError::NonMonotonicTimestamp)
        );
        assert_eq!(TimestampMicros(9).elapsed_since(TimestampMicros(4)), Ok(5));
        assert_eq!(
            TimestampMicros(4).elapsed_since(TimestampMicros(4)),
            Err(ProcessingError::NonMonotonicTimestamp)
        );
    }

    /// Exhaustive bounded checks for ordering and fault fail-closed behavior.
    #[test]
    fn test_property_tests_core() {
        for earlier in 0..256 {
            for later in 0..256 {
                let timestamp_result =
                    validate_timestamp(TimestampMicros(earlier), TimestampMicros(later));
                assert_eq!(timestamp_result.is_ok(), later > earlier);

                let sequence_result =
                    validate_sequence(SequenceNumber(earlier), SequenceNumber(later));
                assert_eq!(sequence_result.is_ok(), later > earlier);
            }
        }

        let fault_statuses = [
            InputStatus::Fault,
            InputStatus::Missing,
            InputStatus::Stale,
            InputStatus::Saturated,
            InputStatus::Invalid,
            InputStatus::TransportFault,
            InputStatus::DeviceFault,
            InputStatus::FifoOverrun,
        ];
        for status in fault_statuses {
            assert_eq!(
                validate_observation(None, cursor(1, 1), status),
                Err(ProcessingError::InputFault(status))
            );
        }
    }
}
