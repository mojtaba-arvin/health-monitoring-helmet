//! Hardware-independent power lifecycle state machine.
//!
//! This module consumes qualified platform events. It does not sample voltage,
//! choose thresholds, estimate battery runtime, write flash, or control a PMIC.

/// Observable lifecycle state of the powered device.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PowerState {
    /// Configured acquisition and optional functions are available.
    Normal,
    /// Qualified energy warning; optional work must be shed first.
    EnergyDegraded,
    /// At least one required measurement source is unavailable.
    MeasurementUnavailable,
    /// Power-fail warning; new nonessential work and persistent writes stop.
    PowerFailWarning,
    /// Hardware reset occurred after a brownout or power interruption.
    BrownoutReset,
    /// Device has no usable power; no operation is promised.
    Unpowered,
    /// Power returned; persistent recovery and a new session boundary are required.
    RecoveryRequired,
}

/// Qualified event supplied by a platform monitor, driver or boot-recovery path.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PowerEvent {
    /// A validated energy monitor reports degraded energy availability.
    EnergyWarning,
    /// A validated energy monitor reports that the warning condition cleared.
    EnergyRecovered,
    /// A required acquisition source became unavailable.
    RequiredMeasurementsLost,
    /// All required acquisition sources passed their readiness checks.
    RequiredMeasurementsRestored,
    /// The platform reports its power-fail warning threshold was crossed.
    PowerFailWarning,
    /// The platform reports that a brownout/reset occurred.
    BrownoutReset,
    /// The platform reports that system power was removed.
    PowerRemoved,
    /// The platform reports that system power has returned.
    PowerRestored,
    /// Boot-time persistent-record validation and recovery completed.
    RecoveryCompleted,
}

/// Work the caller must perform after a lifecycle transition.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PowerAction {
    /// Stop optional display refresh and animation.
    ShedOptionalDisplay,
    /// Stop nonessential telemetry, retries and background traffic.
    ShedNonessentialTelemetry,
    /// Mark required measurements invalid; do not publish stale values as healthy.
    InvalidateRequiredMeasurements,
    /// Do not start new nonessential work.
    StopNewNonessentialWork,
    /// Prohibit new persistent writes; never attempt a final flush after POFWARN.
    BlockPersistentWrites,
    /// Preserve an interrupted-session boundary for recovery/reporting.
    MarkPreviousSessionInterrupted,
    /// Start a new session rather than joining samples across a reset.
    StartNewSession,
}

/// Compact set of actions emitted by one transition.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct PowerActions(u8);

impl PowerActions {
    /// No additional caller action is required.
    pub const NONE: Self = Self(0);

    const fn with(self, action: PowerAction) -> Self {
        Self(self.0 | (1 << action as u8))
    }

    /// Return whether the transition requires the supplied action.
    pub const fn contains(self, action: PowerAction) -> bool {
        self.0 & (1 << action as u8) != 0
    }

    /// Return the action bitmap for logging or deterministic serialization.
    pub const fn bits(self) -> u8 {
        self.0
    }
}

/// One deterministic state transition and its required caller actions.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PowerTransition {
    /// State before the event.
    pub previous: PowerState,
    /// State after the event.
    pub current: PowerState,
    /// Actions the caller must apply.
    pub actions: PowerActions,
}

/// Invalid event/state combination. Invalid transitions fail closed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PowerTransitionError {
    /// Current lifecycle state.
    pub state: PowerState,
    /// Event that was not valid in that state.
    pub event: PowerEvent,
}

/// Deterministic power lifecycle state, independent of any MCU or PMIC.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PowerLifecycle {
    state: PowerState,
    energy_degraded: bool,
    required_measurements_available: bool,
    session_interrupted: bool,
}

impl Default for PowerLifecycle {
    fn default() -> Self {
        Self::new()
    }
}

impl PowerLifecycle {
    /// Create a new powered session after platform initialization.
    ///
    /// Callers must not use this constructor to hide a reset: boot recovery
    /// should restore the interrupted-session marker before normal operation.
    pub const fn new() -> Self {
        Self {
            state: PowerState::Normal,
            energy_degraded: false,
            required_measurements_available: true,
            session_interrupted: false,
        }
    }

    /// Current observable lifecycle state.
    pub const fn state(&self) -> PowerState {
        self.state
    }

    /// Whether a previous session was interrupted and still needs recording.
    pub const fn session_interrupted(&self) -> bool {
        self.session_interrupted
    }

    /// Whether the qualified energy monitor has reported degradation.
    pub const fn energy_degraded(&self) -> bool {
        self.energy_degraded
    }

    /// Whether all required measurement sources have reported readiness.
    pub const fn required_measurements_available(&self) -> bool {
        self.required_measurements_available
    }

    /// Apply one qualified event and return the actions required by the caller.
    pub fn apply(
        &mut self,
        event: PowerEvent,
    ) -> Result<PowerTransition, PowerTransitionError> {
        let previous = self.state;
        let mut actions = PowerActions::NONE;

        match event {
            PowerEvent::EnergyWarning => {
                self.require_powered_event(event)?;
                self.energy_degraded = true;
                self.refresh_operational_state();
                actions = actions
                    .with(PowerAction::ShedOptionalDisplay)
                    .with(PowerAction::ShedNonessentialTelemetry);
            }
            PowerEvent::EnergyRecovered => {
                self.require_powered_event(event)?;
                self.energy_degraded = false;
                self.refresh_operational_state();
            }
            PowerEvent::RequiredMeasurementsLost => {
                self.require_powered_event(event)?;
                self.required_measurements_available = false;
                self.refresh_operational_state();
                actions = actions.with(PowerAction::InvalidateRequiredMeasurements);
            }
            PowerEvent::RequiredMeasurementsRestored => {
                self.require_powered_event(event)?;
                self.required_measurements_available = true;
                self.refresh_operational_state();
            }
            PowerEvent::PowerFailWarning => {
                self.require_powered_event(event)?;
                self.state = PowerState::PowerFailWarning;
                actions = actions
                    .with(PowerAction::StopNewNonessentialWork)
                    .with(PowerAction::BlockPersistentWrites);
            }
            PowerEvent::BrownoutReset => {
                self.require_resettable_state(event)?;
                self.state = PowerState::BrownoutReset;
                self.required_measurements_available = false;
                self.session_interrupted = true;
                actions = actions.with(PowerAction::MarkPreviousSessionInterrupted);
            }
            PowerEvent::PowerRemoved => {
                if self.state == PowerState::Unpowered {
                    return Err(self.invalid_event(event));
                }
                self.state = PowerState::Unpowered;
                self.required_measurements_available = false;
                self.session_interrupted = true;
                actions = actions.with(PowerAction::MarkPreviousSessionInterrupted);
            }
            PowerEvent::PowerRestored => {
                if !matches!(
                    self.state,
                    PowerState::PowerFailWarning | PowerState::BrownoutReset | PowerState::Unpowered
                ) {
                    return Err(self.invalid_event(event));
                }
                self.state = PowerState::RecoveryRequired;
                self.required_measurements_available = false;
                self.session_interrupted = true;
                actions = actions
                    .with(PowerAction::MarkPreviousSessionInterrupted)
                    .with(PowerAction::StartNewSession);
            }
            PowerEvent::RecoveryCompleted => {
                if self.state != PowerState::RecoveryRequired {
                    return Err(self.invalid_event(event));
                }
                self.refresh_operational_state();
            }
        }

        Ok(PowerTransition {
            previous,
            current: self.state,
            actions,
        })
    }

    /// Clear the interrupted-session marker only after its boundary is durably recorded.
    ///
    /// The caller is responsible for committing the new session metadata first.
    pub fn acknowledge_session_boundary(&mut self) -> Result<(), PowerTransitionError> {
        if matches!(
            self.state,
            PowerState::PowerFailWarning
                | PowerState::BrownoutReset
                | PowerState::Unpowered
                | PowerState::RecoveryRequired
        ) || !self.session_interrupted
        {
            return Err(PowerTransitionError {
                state: self.state,
                event: PowerEvent::RecoveryCompleted,
            });
        }
        self.session_interrupted = false;
        Ok(())
    }

    fn require_powered_event(&self, event: PowerEvent) -> Result<(), PowerTransitionError> {
        if matches!(
            self.state,
            PowerState::PowerFailWarning | PowerState::BrownoutReset | PowerState::Unpowered
        ) {
            Err(self.invalid_event(event))
        } else {
            Ok(())
        }
    }

    fn require_resettable_state(&self, event: PowerEvent) -> Result<(), PowerTransitionError> {
        if self.state == PowerState::Unpowered || self.state == PowerState::BrownoutReset {
            Err(self.invalid_event(event))
        } else {
            Ok(())
        }
    }

    fn invalid_event(&self, event: PowerEvent) -> PowerTransitionError {
        PowerTransitionError {
            state: self.state,
            event,
        }
    }

    fn refresh_operational_state(&mut self) {
        if self.state == PowerState::RecoveryRequired {
            return;
        }
        self.state = if !self.required_measurements_available {
            PowerState::MeasurementUnavailable
        } else if self.energy_degraded {
            PowerState::EnergyDegraded
        } else {
            PowerState::Normal
        };
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn energy_warning_sheds_optional_work_without_changing_measurement_semantics() {
        let mut lifecycle = PowerLifecycle::new();
        let transition = lifecycle.apply(PowerEvent::EnergyWarning).unwrap();

        assert_eq!(transition.current, PowerState::EnergyDegraded);
        assert!(transition.actions.contains(PowerAction::ShedOptionalDisplay));
        assert!(transition
            .actions
            .contains(PowerAction::ShedNonessentialTelemetry));
        assert!(lifecycle.required_measurements_available());
        assert!(lifecycle.energy_degraded());
    }

    #[test]
    fn required_measurement_loss_is_explicit_and_recovers_to_prior_energy_state() {
        let mut lifecycle = PowerLifecycle::new();
        lifecycle.apply(PowerEvent::EnergyWarning).unwrap();
        let lost = lifecycle
            .apply(PowerEvent::RequiredMeasurementsLost)
            .unwrap();

        assert_eq!(lost.current, PowerState::MeasurementUnavailable);
        assert!(lost
            .actions
            .contains(PowerAction::InvalidateRequiredMeasurements));

        lifecycle
            .apply(PowerEvent::RequiredMeasurementsRestored)
            .unwrap();
        assert_eq!(lifecycle.state(), PowerState::EnergyDegraded);
    }

    #[test]
    fn clearing_energy_warning_does_not_hide_missing_measurements() {
        let mut lifecycle = PowerLifecycle::new();
        lifecycle
            .apply(PowerEvent::RequiredMeasurementsLost)
            .unwrap();
        lifecycle.apply(PowerEvent::EnergyWarning).unwrap();
        lifecycle.apply(PowerEvent::EnergyRecovered).unwrap();

        assert_eq!(lifecycle.state(), PowerState::MeasurementUnavailable);
        lifecycle
            .apply(PowerEvent::RequiredMeasurementsRestored)
            .unwrap();
        assert_eq!(lifecycle.state(), PowerState::Normal);
    }

    #[test]
    fn power_fail_warning_blocks_writes_and_never_requests_a_final_flush() {
        let mut lifecycle = PowerLifecycle::new();
        lifecycle.apply(PowerEvent::EnergyWarning).unwrap();
        let transition = lifecycle.apply(PowerEvent::PowerFailWarning).unwrap();

        assert_eq!(transition.current, PowerState::PowerFailWarning);
        assert!(transition
            .actions
            .contains(PowerAction::StopNewNonessentialWork));
        assert!(transition
            .actions
            .contains(PowerAction::BlockPersistentWrites));
        assert_eq!(transition.actions.bits() & (1 << 7), 0);
        assert_eq!(
            lifecycle.apply(PowerEvent::EnergyRecovered),
            Err(PowerTransitionError {
                state: PowerState::PowerFailWarning,
                event: PowerEvent::EnergyRecovered
            })
        );
    }

    #[test]
    fn restart_requires_recovery_and_new_measurement_readiness() {
        let mut lifecycle = PowerLifecycle::new();
        lifecycle.apply(PowerEvent::PowerFailWarning).unwrap();
        lifecycle.apply(PowerEvent::BrownoutReset).unwrap();
        let restored = lifecycle.apply(PowerEvent::PowerRestored).unwrap();

        assert_eq!(restored.current, PowerState::RecoveryRequired);
        assert!(restored
            .actions
            .contains(PowerAction::MarkPreviousSessionInterrupted));
        assert!(restored.actions.contains(PowerAction::StartNewSession));

        lifecycle.apply(PowerEvent::RecoveryCompleted).unwrap();
        assert_eq!(lifecycle.state(), PowerState::MeasurementUnavailable);
        lifecycle
            .apply(PowerEvent::RequiredMeasurementsRestored)
            .unwrap();
        assert_eq!(lifecycle.state(), PowerState::Normal);
    }

    #[test]
    fn energy_warning_during_boot_recovery_is_not_lost() {
        let mut lifecycle = PowerLifecycle::new();
        lifecycle.apply(PowerEvent::PowerRemoved).unwrap();
        lifecycle.apply(PowerEvent::PowerRestored).unwrap();
        lifecycle.apply(PowerEvent::EnergyWarning).unwrap();
        lifecycle
            .apply(PowerEvent::RequiredMeasurementsRestored)
            .unwrap();
        lifecycle.apply(PowerEvent::RecoveryCompleted).unwrap();

        assert_eq!(lifecycle.state(), PowerState::EnergyDegraded);
    }

    #[test]
    fn interrupted_session_marker_is_sticky_until_durable_acknowledgement() {
        let mut lifecycle = PowerLifecycle::new();
        lifecycle.apply(PowerEvent::PowerRemoved).unwrap();
        lifecycle.apply(PowerEvent::PowerRestored).unwrap();
        assert!(lifecycle.session_interrupted());
        assert_eq!(
            lifecycle.acknowledge_session_boundary(),
            Err(PowerTransitionError {
                state: PowerState::RecoveryRequired,
                event: PowerEvent::RecoveryCompleted
            })
        );

        lifecycle
            .apply(PowerEvent::RequiredMeasurementsRestored)
            .unwrap();
        lifecycle.apply(PowerEvent::RecoveryCompleted).unwrap();
        assert!(lifecycle.session_interrupted());
        lifecycle.acknowledge_session_boundary().unwrap();
        assert!(!lifecycle.session_interrupted());
    }

    #[test]
    fn invalid_power_events_fail_closed() {
        let mut lifecycle = PowerLifecycle::new();
        assert_eq!(
            lifecycle.apply(PowerEvent::PowerRestored),
            Err(PowerTransitionError {
                state: PowerState::Normal,
                event: PowerEvent::PowerRestored
            })
        );
        assert_eq!(
            lifecycle.apply(PowerEvent::RecoveryCompleted),
            Err(PowerTransitionError {
                state: PowerState::Normal,
                event: PowerEvent::RecoveryCompleted
            })
        );
        lifecycle.apply(PowerEvent::PowerRemoved).unwrap();
        assert_eq!(
            lifecycle.apply(PowerEvent::EnergyWarning),
            Err(PowerTransitionError {
                state: PowerState::Unpowered,
                event: PowerEvent::EnergyWarning
            })
        );
    }
}
