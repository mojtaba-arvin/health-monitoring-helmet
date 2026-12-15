//! Explicit conversion from device counter domains to the shared monotonic microsecond epoch.
//!
//! Every source clock must supply its measured/declared frequency and an epoch
//! anchor. This module does not estimate drift, infer a sample rate, or read a
//! wall clock. Callers must re-anchor a source after reset or clock reconfiguration.

use helmet_core::TimestampMicros;

/// Errors from clock-domain conversion and monotonicity checks.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum TimebaseError {
    /// A source clock frequency of zero is invalid.
    ZeroFrequency,
    /// A counter value predates the declared source-clock epoch anchor.
    TickBeforeAnchor,
    /// The source counter did not strictly advance.
    NonMonotonicTicks,
    /// Conversion would exceed the shared u64 microsecond timestamp range.
    TimestampOverflow,
    /// Distinct source ticks collapsed to the same microsecond timestamp.
    InsufficientResolution,
}

/// Mapping from one source counter to the common monotonic microsecond epoch.
///
/// The anchor pair is supplied by the platform integration. For a sensor clock
/// that is not phase-locked to the MCU clock, the caller must periodically
/// re-establish the mapping using measured synchronization; this type does not
/// claim to correct oscillator drift.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ClockDomain {
    frequency_hz: u32,
    anchor_ticks: u64,
    anchor_timestamp_us: u64,
}

impl ClockDomain {
    /// Create a clock mapping with an explicit frequency and epoch anchor.
    pub const fn new(
        frequency_hz: u32,
        anchor_ticks: u64,
        anchor_timestamp_us: u64,
    ) -> Result<Self, TimebaseError> {
        if frequency_hz == 0 {
            return Err(TimebaseError::ZeroFrequency);
        }
        Ok(Self {
            frequency_hz,
            anchor_ticks,
            anchor_timestamp_us,
        })
    }

    /// Convert a source counter value into the common microsecond epoch.
    pub fn convert_ticks(&self, ticks: u64) -> Result<TimestampMicros, TimebaseError> {
        let elapsed_ticks = ticks
            .checked_sub(self.anchor_ticks)
            .ok_or(TimebaseError::TickBeforeAnchor)?;
        let scaled = (elapsed_ticks as u128)
            .checked_mul(1_000_000)
            .ok_or(TimebaseError::TimestampOverflow)?;
        let elapsed_us = scaled / self.frequency_hz as u128;
        let elapsed_us =
            u64::try_from(elapsed_us).map_err(|_| TimebaseError::TimestampOverflow)?;
        let timestamp_us = self
            .anchor_timestamp_us
            .checked_add(elapsed_us)
            .ok_or(TimebaseError::TimestampOverflow)?;
        Ok(TimestampMicros(timestamp_us))
    }

    /// Source counter frequency in ticks per second.
    pub const fn frequency_hz(&self) -> u32 {
        self.frequency_hz
    }

    /// Source counter value at the shared-epoch anchor.
    pub const fn anchor_ticks(&self) -> u64 {
        self.anchor_ticks
    }

    /// Shared microsecond timestamp at the source-counter anchor.
    pub const fn anchor_timestamp_us(&self) -> u64 {
        self.anchor_timestamp_us
    }
}

/// Stateful strict-monotonic observer for one source clock domain.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MonotonicTimebase {
    domain: ClockDomain,
    last_ticks: Option<u64>,
    last_timestamp_us: Option<u64>,
}

impl MonotonicTimebase {
    /// Create an observer with no previously accepted sample.
    pub const fn new(domain: ClockDomain) -> Self {
        Self {
            domain,
            last_ticks: None,
            last_timestamp_us: None,
        }
    }

    /// Convert and accept the next strictly advancing source counter value.
    pub fn observe(&mut self, ticks: u64) -> Result<TimestampMicros, TimebaseError> {
        if let Some(previous) = self.last_ticks {
            if ticks <= previous {
                return Err(TimebaseError::NonMonotonicTicks);
            }
        }

        let timestamp = self.domain.convert_ticks(ticks)?;
        if let Some(previous) = self.last_timestamp_us {
            if timestamp.0 <= previous {
                return Err(TimebaseError::InsufficientResolution);
            }
        }

        self.last_ticks = Some(ticks);
        self.last_timestamp_us = Some(timestamp.0);
        Ok(timestamp)
    }

    /// Last accepted source counter, if any.
    pub const fn last_ticks(&self) -> Option<u64> {
        self.last_ticks
    }

    /// Last accepted shared timestamp, if any.
    pub const fn last_timestamp_us(&self) -> Option<u64> {
        self.last_timestamp_us
    }

    /// Clock mapping used by this observer.
    pub const fn domain(&self) -> ClockDomain {
        self.domain
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn converts_distinct_clock_domains_using_explicit_anchors() {
        let mcu = ClockDomain::new(1_000_000, 100, 500).unwrap();
        assert_eq!(mcu.convert_ticks(1_100), Ok(TimestampMicros(1_500)));

        let sensor = ClockDomain::new(32_768, 0, 10_000).unwrap();
        assert_eq!(sensor.convert_ticks(32_768), Ok(TimestampMicros(1_010_000)));
    }

    #[test]
    fn rejects_zero_frequency_pre_anchor_and_timestamp_overflow() {
        assert_eq!(
            ClockDomain::new(0, 0, 0),
            Err(TimebaseError::ZeroFrequency)
        );
        let domain = ClockDomain::new(1_000_000, 10, 0).unwrap();
        assert_eq!(
            domain.convert_ticks(9),
            Err(TimebaseError::TickBeforeAnchor)
        );
        let overflowing = ClockDomain::new(1_000_000, 0, u64::MAX).unwrap();
        assert_eq!(
            overflowing.convert_ticks(1),
            Err(TimebaseError::TimestampOverflow)
        );
    }

    #[test]
    fn observer_rejects_counter_regression_and_microsecond_collisions() {
        let domain = ClockDomain::new(2_000_000, 0, 0).unwrap();
        let mut timebase = MonotonicTimebase::new(domain);
        assert_eq!(timebase.observe(2), Ok(TimestampMicros(1)));
        assert_eq!(
            timebase.observe(1),
            Err(TimebaseError::NonMonotonicTicks)
        );
        assert_eq!(
            timebase.observe(3),
            Err(TimebaseError::InsufficientResolution)
        );
        assert_eq!(timebase.last_ticks(), Some(2));
        assert_eq!(timebase.last_timestamp_us(), Some(1));
    }
}
