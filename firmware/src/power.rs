//! Firmware-facing adapter for the shared, hardware-independent power policy.
//!
//! This module accepts qualified events from a future platform monitor or boot
//! recovery implementation. It does not sample rails, infer thresholds, write
//! persistent storage, or manufacture hardware events.

/// Bounded persistent journal and deterministic boot recovery.
#[path = "power_journal.rs"]
pub mod journal;

use helmet_core::power::{
    PowerEvent, PowerLifecycle, PowerLifecycleError, PowerState, PowerTransition,
};

/// Firmware-owned coordinator exposing the shared power lifecycle contract.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FirmwarePowerCoordinator {
    lifecycle: PowerLifecycle,
}

impl FirmwarePowerCoordinator {
    /// Start with measurements unavailable until real drivers report readiness.
    pub const fn new() -> Self {
        Self {
            lifecycle: PowerLifecycle::new(),
        }
    }

    /// Start in recovery after a boot path has independently identified interruption.
    pub const fn recovering_after_interruption() -> Self {
        Self {
            lifecycle: PowerLifecycle::recovering_after_interruption(),
        }
    }

    /// Current power lifecycle state.
    pub const fn state(&self) -> PowerState {
        self.lifecycle.state()
    }

    /// Whether an interrupted session still needs a durable boundary record.
    pub const fn session_interrupted(&self) -> bool {
        self.lifecycle.session_interrupted()
    }

    /// Apply a qualified platform event and return the exact actions for firmware.
    pub fn apply(
        &mut self,
        event: PowerEvent,
    ) -> Result<PowerTransition, PowerLifecycleError> {
        self.lifecycle.apply(event)
    }

    /// Acknowledge a session boundary only after the caller has durably committed it.
    pub fn acknowledge_session_boundary(&mut self) -> Result<(), PowerLifecycleError> {
        self.lifecycle.acknowledge_session_boundary()
    }
}

impl Default for FirmwarePowerCoordinator {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use helmet_core::power::PowerAction;

    #[test]
    fn coordinator_preserves_measurement_readiness_and_actions() {
        let mut coordinator = FirmwarePowerCoordinator::new();
        assert_eq!(coordinator.state(), PowerState::MeasurementUnavailable);

        let ready = coordinator
            .apply(PowerEvent::RequiredMeasurementsRestored)
            .unwrap();
        assert_eq!(ready.current, PowerState::Normal);

        let warning = coordinator.apply(PowerEvent::PowerFailWarning).unwrap();
        assert!(warning.actions.contains(PowerAction::BlockPersistentWrites));
        assert_eq!(warning.current, PowerState::PowerFailWarning);
    }

    #[test]
    fn coordinator_requires_recovery_before_session_boundary_acknowledgement() {
        let mut coordinator = FirmwarePowerCoordinator::recovering_after_interruption();
        assert!(coordinator.session_interrupted());
        assert_eq!(
            coordinator.acknowledge_session_boundary(),
            Err(PowerLifecycleError::SessionBoundaryNotReady {
                state: PowerState::RecoveryRequired,
            })
        );

        coordinator
            .apply(PowerEvent::RequiredMeasurementsRestored)
            .unwrap();
        coordinator.apply(PowerEvent::RecoveryCompleted).unwrap();
        coordinator.acknowledge_session_boundary().unwrap();
        assert!(!coordinator.session_interrupted());
    }

    #[test]
    fn invalid_events_remain_fail_closed_through_firmware_adapter() {
        let mut coordinator = FirmwarePowerCoordinator::new();
        assert!(matches!(
            coordinator.apply(PowerEvent::PowerRestored),
            Err(PowerLifecycleError::InvalidEvent { .. })
        ));
    }
}
