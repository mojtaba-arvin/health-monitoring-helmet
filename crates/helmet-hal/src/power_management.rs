//! Profile-scoped, bounded power-monitor event contracts.
//!
//! This module does not read ADC values, select voltage thresholds, estimate
//! battery capacity, or control a charger. A target adapter may emit only
//! qualified lifecycle events declared by its selected profile.

use crate::bus::{BoundsError, OperationBounds};
use helmet_core::power::PowerEvent;

/// Profile declares that a monitor may report an energy warning.
pub const EVENT_ENERGY_WARNING: u16 = 1 << 0;
/// Profile declares that a monitor may report energy recovery.
pub const EVENT_ENERGY_RECOVERED: u16 = 1 << 1;
/// Profile declares that a monitor may report required-measurement loss.
pub const EVENT_MEASUREMENTS_LOST: u16 = 1 << 2;
/// Profile declares that a monitor may report required-measurement recovery.
pub const EVENT_MEASUREMENTS_RESTORED: u16 = 1 << 3;
/// Profile declares that a monitor may report a power-fail warning.
pub const EVENT_POWER_FAIL_WARNING: u16 = 1 << 4;
/// Profile declares that a monitor may report a brownout reset.
pub const EVENT_BROWNOUT_RESET: u16 = 1 << 5;
/// Profile declares that a monitor may report power removal.
pub const EVENT_POWER_REMOVED: u16 = 1 << 6;
/// Profile declares that a monitor may report power restoration.
pub const EVENT_POWER_RESTORED: u16 = 1 << 7;
/// Profile declares that a monitor may report completed persistent recovery.
pub const EVENT_RECOVERY_COMPLETED: u16 = 1 << 8;

/// All currently defined power lifecycle event capability bits.
pub const KNOWN_POWER_EVENT_BITS: u16 = EVENT_ENERGY_WARNING
    | EVENT_ENERGY_RECOVERED
    | EVENT_MEASUREMENTS_LOST
    | EVENT_MEASUREMENTS_RESTORED
    | EVENT_POWER_FAIL_WARNING
    | EVENT_BROWNOUT_RESET
    | EVENT_POWER_REMOVED
    | EVENT_POWER_RESTORED
    | EVENT_RECOVERY_COMPLETED;

/// Errors found in a declarative power-management profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PowerManagementProfileError {
    /// Profile identifier is empty.
    EmptyProfileId,
    /// Declared monitor identifier is empty.
    EmptyMonitorId,
    /// A declared monitor has no supported lifecycle events.
    NoSupportedEvents,
    /// Profile contains event capability bits unknown to this HAL version.
    UnknownEventBits,
}

/// Exact event capabilities declared for one profile-specific power monitor.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PowerMonitorProfile {
    /// Stable profile-local monitor identifier.
    pub monitor_id: &'static str,
    /// Set of lifecycle events the monitor is qualified to report.
    pub supported_events: u16,
}

impl PowerMonitorProfile {
    /// Validate monitor identity and its declared event capability set.
    pub const fn validate(self) -> Result<(), PowerManagementProfileError> {
        if self.monitor_id.is_empty() {
            return Err(PowerManagementProfileError::EmptyMonitorId);
        }
        if self.supported_events == 0 {
            return Err(PowerManagementProfileError::NoSupportedEvents);
        }
        if self.supported_events & !KNOWN_POWER_EVENT_BITS != 0 {
            return Err(PowerManagementProfileError::UnknownEventBits);
        }
        Ok(())
    }

    /// Whether this profile authorizes the monitor to emit the supplied event.
    pub const fn supports(self, event: PowerEvent) -> bool {
        let bit = match event {
            PowerEvent::EnergyWarning => EVENT_ENERGY_WARNING,
            PowerEvent::EnergyRecovered => EVENT_ENERGY_RECOVERED,
            PowerEvent::RequiredMeasurementsLost => EVENT_MEASUREMENTS_LOST,
            PowerEvent::RequiredMeasurementsRestored => EVENT_MEASUREMENTS_RESTORED,
            PowerEvent::PowerFailWarning => EVENT_POWER_FAIL_WARNING,
            PowerEvent::BrownoutReset => EVENT_BROWNOUT_RESET,
            PowerEvent::PowerRemoved => EVENT_POWER_REMOVED,
            PowerEvent::PowerRestored => EVENT_POWER_RESTORED,
            PowerEvent::RecoveryCompleted => EVENT_RECOVERY_COMPLETED,
        };
        self.supported_events & bit != 0
    }
}

/// Profile-selected power management capabilities for one hardware assembly.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PowerManagementProfile {
    /// Stable identifier of the exact profile revision.
    pub profile_id: &'static str,
    /// Qualified monitor for this profile, or None when no monitor is installed.
    pub monitor: Option<PowerMonitorProfile>,
}

impl PowerManagementProfile {
    /// Validate the profile without inventing electrical or battery parameters.
    pub const fn validate(self) -> Result<(), PowerManagementProfileError> {
        if self.profile_id.is_empty() {
            return Err(PowerManagementProfileError::EmptyProfileId);
        }
        if let Some(monitor) = self.monitor {
            if let Err(error) = monitor.validate() {
                return Err(error);
            }
        }
        Ok(())
    }
}

/// One qualified lifecycle event emitted by a profile-selected monitor.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PowerMonitorEvent {
    /// Monitor identity; must match the selected profile exactly.
    pub source_id: &'static str,
    /// Strictly increasing monotonic observation time in microseconds.
    pub observed_at_us: u64,
    /// Qualified event; raw voltage/current thresholds remain target-owned.
    pub event: PowerEvent,
}

/// Failure returned by a target-specific power-monitor adapter.
#[derive(Debug, Eq, PartialEq)]
pub enum PowerMonitorError<E> {
    /// The bounded poll deadline expired.
    Timeout,
    /// The monitor is temporarily owned by another operation.
    Busy,
    /// The target does not implement this monitor operation.
    Unsupported,
    /// The adapter produced a malformed or unqualified reading.
    InvalidReading,
    /// The target-specific adapter failed.
    Adapter(E),
}

/// Bounded event source implemented by a target-specific power monitor.
///
/// Implementations must emit only qualified events. They must not convert
/// unspecified voltage/current values into guessed thresholds or battery state.
pub trait PowerMonitor {
    /// Target-specific adapter error.
    type Error;

    /// Poll one event within caller-supplied byte/time bounds.
    fn poll_event(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<Option<PowerMonitorEvent>, PowerMonitorError<Self::Error>>;
}

/// Validate bounds before handing them to a monitor implementation.
pub const fn validate_power_monitor_bounds(
    bounds: OperationBounds,
) -> Result<(), BoundsError> {
    bounds.validate_transfer(0, 0)
}

#[cfg(test)]
mod tests {
    use super::*;

    const ALL_EVENTS: u16 = KNOWN_POWER_EVENT_BITS;

    #[test]
    fn profile_requires_identity_and_known_nonempty_event_capabilities() {
        assert_eq!(
            PowerManagementProfile {
                profile_id: "",
                monitor: None,
            }
            .validate(),
            Err(PowerManagementProfileError::EmptyProfileId)
        );
        assert_eq!(
            PowerMonitorProfile {
                monitor_id: "",
                supported_events: EVENT_POWER_FAIL_WARNING,
            }
            .validate(),
            Err(PowerManagementProfileError::EmptyMonitorId)
        );
        assert_eq!(
            PowerMonitorProfile {
                monitor_id: "monitor-1",
                supported_events: 0,
            }
            .validate(),
            Err(PowerManagementProfileError::NoSupportedEvents)
        );
        assert_eq!(
            PowerMonitorProfile {
                monitor_id: "monitor-1",
                supported_events: 1 << 15,
            }
            .validate(),
            Err(PowerManagementProfileError::UnknownEventBits)
        );
        assert_eq!(
            PowerManagementProfile {
                profile_id: "profile-r1",
                monitor: Some(PowerMonitorProfile {
                    monitor_id: "monitor-1",
                    supported_events: ALL_EVENTS,
                }),
            }
            .validate(),
            Ok(())
        );
    }

    #[test]
    fn monitor_event_capabilities_are_profile_scoped() {
        let profile = PowerMonitorProfile {
            monitor_id: "monitor-1",
            supported_events: EVENT_POWER_FAIL_WARNING | EVENT_BROWNOUT_RESET,
        };
        assert!(profile.supports(PowerEvent::PowerFailWarning));
        assert!(profile.supports(PowerEvent::BrownoutReset));
        assert!(!profile.supports(PowerEvent::PowerRestored));
    }

    #[test]
    fn monitor_bounds_reject_zero_timeout_and_zero_capacity() {
        assert_eq!(
            validate_power_monitor_bounds(OperationBounds {
                max_bytes: 0,
                timeout_us: 10,
            }),
            Err(BoundsError::InvalidBounds)
        );
        assert_eq!(
            validate_power_monitor_bounds(OperationBounds {
                max_bytes: 1,
                timeout_us: 0,
            }),
            Err(BoundsError::InvalidBounds)
        );
        assert_eq!(
            validate_power_monitor_bounds(OperationBounds {
                max_bytes: 1,
                timeout_us: 10,
            }),
            Ok(())
        );
    }
}
