#![no_std]
//! Deterministic platform-independent processing primitives.
//! Physiological algorithms and thresholds await reviewed sensor contracts.

/// Monotonic device timestamp in microseconds.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct TimestampMicros(pub u64);

/// Validity of a sensor input.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InputStatus {
    /// Input passed transport and integrity checks.
    Valid,
    /// Input is absent, stale, saturated, or unusable.
    Fault,
}

/// Typed processing error.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ProcessingError {
    /// A required input is unavailable.
    InputFault,
    /// Timestamp did not advance.
    NonMonotonicTimestamp,
}

/// Check monotonic ordering without assuming a sample rate.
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

#[cfg(test)]
mod tests {
    use super::*;

    // REQ: SYS-01
    #[test]
    fn timestamp_must_increase() {
        assert_eq!(
            validate_timestamp(TimestampMicros(1), TimestampMicros(2)),
            Ok(())
        );
        assert_eq!(
            validate_timestamp(TimestampMicros(2), TimestampMicros(2)),
            Err(ProcessingError::NonMonotonicTimestamp)
        );
        assert_eq!(
            validate_timestamp(TimestampMicros(2), TimestampMicros(1)),
            Err(ProcessingError::NonMonotonicTimestamp)
        );
    }
}
