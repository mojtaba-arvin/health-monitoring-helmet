#![no_std]
//! Hardware abstraction contracts; real drivers are not included in M0.
use helmet_core::{InputStatus, TimestampMicros};

/// Metadata accompanying an acquired sample.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SampleMetadata {
    /// Monotonic timestamp assigned at acquisition.
    pub timestamp: TimestampMicros,
    /// Whether the input is usable.
    pub status: InputStatus,
}

/// Sensor availability interface.
pub trait SensorStatus {
    /// Return explicit current availability.
    fn status(&self) -> InputStatus;
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Disconnected;

    impl SensorStatus for Disconnected {
        fn status(&self) -> InputStatus {
            InputStatus::Fault
        }
    }

    // REQ: SYS-02
    #[test]
    fn disconnection_is_not_silent() {
        assert_eq!(Disconnected.status(), InputStatus::Fault);
    }
}
