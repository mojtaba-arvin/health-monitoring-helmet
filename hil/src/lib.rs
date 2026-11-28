//! Reusable host-side conformance checks for adapters implementing helmet-hal.
//!
//! This crate does not implement a physical sensor driver or hardware
//! initialization. The adapter owner must complete power-up, reset, identity
//! verification and device self-test before invoking readiness checks.
//! Passing these checks proves only that the adapter obeys the typed software
//! contract for the observations exercised by the caller.

use helmet_core::{
    validate_observation, InputStatus, ProcessingError, SampleCursor, SequenceNumber,
    TimestampMicros,
};
use helmet_hal::{ImuPort, PpgPort, SampleRead};

/// A precise failure reported by a conformance check.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ConformanceError {
    /// Adapter did not report a usable port after its external startup sequence.
    PortNotReady(InputStatus),
    /// Adapter returned no sample when the harness expected one.
    SampleUnavailable(InputStatus),
    /// Sample metadata was invalid; the exact status is preserved.
    InvalidSample(InputStatus),
    /// Timestamp did not strictly advance.
    NonMonotonicTimestamp,
    /// Per-device sequence did not strictly advance.
    NonIncreasingSequence,
    /// The requested fault state was not reported by the adapter.
    FaultStatusMismatch {
        /// Expected fault status.
        expected: InputStatus,
        /// Actual status returned by the adapter.
        actual: InputStatus,
    },
    /// A sample was returned while the adapter was expected to fail closed.
    FaultNotEnforced,
    /// A usable status is not a valid fault-injection expectation.
    ExpectedStatusWasUsable,
}

fn map_validation_error(error: ProcessingError) -> ConformanceError {
    match error {
        ProcessingError::InputFault(status) => ConformanceError::InvalidSample(status),
        ProcessingError::NonMonotonicTimestamp => ConformanceError::NonMonotonicTimestamp,
        ProcessingError::NonIncreasingSequence => ConformanceError::NonIncreasingSequence,
    }
}

fn next_cursor(
    previous: Option<SampleCursor>,
    timestamp: TimestampMicros,
    sequence: SequenceNumber,
    status: InputStatus,
) -> Result<SampleCursor, ConformanceError> {
    let cursor = SampleCursor {
        timestamp,
        sequence,
    };
    validate_observation(previous, cursor, status).map_err(map_validation_error)?;
    Ok(cursor)
}

/// Verify that a PPG adapter reports ready after its own startup/self-test.
pub fn check_ppg_ready<P: PpgPort>(port: &P) -> Result<(), ConformanceError> {
    let status = port.status();
    if status.is_usable() {
        Ok(())
    } else {
        Err(ConformanceError::PortNotReady(status))
    }
}

/// Verify that an IMU adapter reports ready after its own startup/self-test.
pub fn check_imu_ready<P: ImuPort>(port: &P) -> Result<(), ConformanceError> {
    let status = port.status();
    if status.is_usable() {
        Ok(())
    } else {
        Err(ConformanceError::PortNotReady(status))
    }
}

/// Consume and validate a finite PPG stream without assuming a sample rate.
pub fn check_ppg_stream<P: PpgPort>(
    port: &mut P,
    expected_samples: usize,
) -> Result<(), ConformanceError> {
    check_ppg_ready(port)?;
    let mut previous = None;
    for _ in 0..expected_samples {
        let sample = match port.read() {
            SampleRead::Sample(sample) => sample,
            SampleRead::Unavailable(status) => {
                return Err(ConformanceError::SampleUnavailable(status));
            }
        };
        previous = Some(next_cursor(
            previous,
            sample.metadata.timestamp,
            sample.metadata.sequence,
            sample.metadata.status,
        )?);
    }
    Ok(())
}

/// Consume and validate a finite IMU stream without assuming a sample rate.
pub fn check_imu_stream<P: ImuPort>(
    port: &mut P,
    expected_samples: usize,
) -> Result<(), ConformanceError> {
    check_imu_ready(port)?;
    let mut previous = None;
    for _ in 0..expected_samples {
        let sample = match port.read() {
            SampleRead::Sample(sample) => sample,
            SampleRead::Unavailable(status) => {
                return Err(ConformanceError::SampleUnavailable(status));
            }
        };
        previous = Some(next_cursor(
            previous,
            sample.metadata.timestamp,
            sample.metadata.sequence,
            sample.metadata.status,
        )?);
    }
    Ok(())
}

/// Verify that a PPG adapter fails closed with the exact injected fault.
pub fn check_ppg_fault<P: PpgPort>(
    port: &mut P,
    expected: InputStatus,
) -> Result<(), ConformanceError> {
    check_fault_status(expected)?;
    check_fault_report(port.status(), expected)?;
    match port.read() {
        SampleRead::Unavailable(actual) if actual == expected => Ok(()),
        SampleRead::Unavailable(actual) => Err(ConformanceError::FaultStatusMismatch {
            expected,
            actual,
        }),
        SampleRead::Sample(_) => Err(ConformanceError::FaultNotEnforced),
    }
}

/// Verify that an IMU adapter fails closed with the exact injected fault.
pub fn check_imu_fault<P: ImuPort>(
    port: &mut P,
    expected: InputStatus,
) -> Result<(), ConformanceError> {
    check_fault_status(expected)?;
    check_fault_report(port.status(), expected)?;
    match port.read() {
        SampleRead::Unavailable(actual) if actual == expected => Ok(()),
        SampleRead::Unavailable(actual) => Err(ConformanceError::FaultStatusMismatch {
            expected,
            actual,
        }),
        SampleRead::Sample(_) => Err(ConformanceError::FaultNotEnforced),
    }
}

fn check_fault_status(expected: InputStatus) -> Result<(), ConformanceError> {
    if expected.is_usable() {
        Err(ConformanceError::ExpectedStatusWasUsable)
    } else {
        Ok(())
    }
}

fn check_fault_report(actual: InputStatus, expected: InputStatus) -> Result<(), ConformanceError> {
    if actual == expected {
        Ok(())
    } else {
        Err(ConformanceError::FaultStatusMismatch { expected, actual })
    }
}
