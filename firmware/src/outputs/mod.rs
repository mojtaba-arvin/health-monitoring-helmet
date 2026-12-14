//! Local alert intent orchestration over optional, profile-selected outputs.
//!
//! Intent is stored independently from hardware state. A driver or watchdog
//! fault de-energizes outputs best-effort but never clears the alert snapshot.
//! No network path, numeric alert policy, or physical output assumption exists.

use helmet_core::alert::{AlertMachine, AlertSnapshot, AlertState};
use helmet_hal::alert_output::{
    AlertOutput, AlertOutputError, AlertOutputPattern, AlertOutputProfile,
    AlertOutputProfileError, AlertOutputRole,
};
use helmet_hal::bus::{BoundsError, OperationBounds};
use helmet_hal::peripherals::{PeripheralError, Watchdog};

/// Output-side fault retained independently from the alert intent.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OutputFault {
    /// A target output adapter rejected or failed an operation.
    Driver,
    /// The selected watchdog could not be serviced within bounds.
    Watchdog,
    /// The manager could not confirm the de-energized safe state.
    SafeStateFailure,
    /// Caller supplied invalid operation bounds.
    InvalidBounds,
}

/// Fail-closed errors from profile validation, driver operations or watchdog service.
#[derive(Debug, Eq, PartialEq)]
pub enum OutputManagerError<OE, WE> {
    /// Profile is malformed or lacks required sourced safety limits.
    InvalidProfile(AlertOutputProfileError),
    /// Profile declares outputs but no driver was supplied.
    RequiredOutputMissing,
    /// Driver was supplied for a profile declaring no output capability.
    UndeclaredOutput,
    /// Profile requires watchdog service but no watchdog was supplied.
    RequiredWatchdogMissing,
    /// Watchdog was supplied but the profile does not declare it.
    UndeclaredWatchdog,
    /// Operation bounds are invalid.
    InvalidBounds(BoundsError),
    /// Output adapter failed.
    Output(AlertOutputError<OE>),
    /// Watchdog adapter failed.
    Watchdog(PeripheralError<WE>),
}

/// Successful application report; the intent is retained even when a later call fails.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct OutputReport {
    /// Exact alert snapshot supplied by the policy/state machine.
    pub intent: AlertSnapshot,
    /// Abstract pattern requested from each enabled output.
    pub pattern: AlertOutputPattern,
    /// Bit mask of roles enabled by the selected profile.
    pub supported_roles: u8,
    /// Whether the manager currently confirms a de-energized safe state.
    pub safe_state_confirmed: bool,
}

/// Profile-driven local alert output manager.
pub struct OutputManager<O, W> {
    profile: AlertOutputProfile,
    output: Option<O>,
    watchdog: Option<W>,
    intent: AlertSnapshot,
    last_fault: Option<OutputFault>,
    safe_state_confirmed: bool,
    watchdog_feed_count: u32,
}

impl<O: AlertOutput, W: Watchdog> OutputManager<O, W> {
    /// Construct the manager and force all selected outputs to a safe startup state.
    pub fn new(
        profile: AlertOutputProfile,
        output: Option<O>,
        watchdog: Option<W>,
        bounds: OperationBounds,
    ) -> Result<Self, OutputManagerError<O::Error, W::Error>> {
        profile
            .validate()
            .map_err(OutputManagerError::InvalidProfile)?;
        bounds
            .validate_transfer(0, 0)
            .map_err(OutputManagerError::InvalidBounds)?;

        match (profile.supported_roles == 0, output.is_some()) {
            (false, false) => return Err(OutputManagerError::RequiredOutputMissing),
            (true, true) => return Err(OutputManagerError::UndeclaredOutput),
            _ => {}
        }
        match (profile.watchdog_required, watchdog.is_some()) {
            (true, false) => return Err(OutputManagerError::RequiredWatchdogMissing),
            (false, true) => return Err(OutputManagerError::UndeclaredWatchdog),
            _ => {}
        }

        let mut manager = Self {
            profile,
            output,
            watchdog,
            intent: AlertMachine::new().snapshot(),
            last_fault: None,
            safe_state_confirmed: profile.supported_roles == 0,
            watchdog_feed_count: 0,
        };

        let prefeed_result = manager.feed_watchdog(bounds);
        if let Some(driver) = manager.output.as_mut() {
            if let Err(error) = driver.initialize_safe(bounds) {
                let _ = driver.disable_all(bounds);
                manager.safe_state_confirmed = false;
                return Err(OutputManagerError::Output(error));
            }
            if let Err(error) = driver.disable_all(bounds) {
                manager.safe_state_confirmed = false;
                return Err(OutputManagerError::Output(error));
            }
            manager.safe_state_confirmed = true;
        }
        if let Err(error) = prefeed_result {
            manager.disable_outputs_best_effort(bounds);
            return Err(error);
        }
        if let Err(error) = manager.feed_watchdog(bounds) {
            manager.disable_outputs_best_effort(bounds);
            return Err(error);
        }
        Ok(manager)
    }

    /// Store the new intent first, then attempt bounded local output application.
    ///
    /// On any output/watchdog fault, the intent remains available for retry or
    /// another local consumer; the manager never clears it as a side effect.
    pub fn set_intent(
        &mut self,
        intent: AlertSnapshot,
        bounds: OperationBounds,
    ) -> Result<OutputReport, OutputManagerError<O::Error, W::Error>> {
        self.intent = intent;
        self.apply_current(bounds)
    }

    /// Retry the currently retained intent after an adapter fault or recovery.
    pub fn retry(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<OutputReport, OutputManagerError<O::Error, W::Error>> {
        self.apply_current(bounds)
    }

    /// Current alert intent, independent of whether hardware output succeeded.
    pub const fn intent(&self) -> AlertSnapshot {
        self.intent
    }

    /// Last output-side fault; None means the most recent application succeeded.
    pub const fn last_fault(&self) -> Option<OutputFault> {
        self.last_fault
    }

    /// Whether the manager has confirmed that every controlled output is de-energized.
    pub const fn safe_state_confirmed(&self) -> bool {
        self.safe_state_confirmed
    }

    /// Profile capabilities selected for this manager.
    pub const fn profile(&self) -> AlertOutputProfile {
        self.profile
    }

    /// Number of successful bounded watchdog feeds performed by this manager.
    pub const fn watchdog_feed_count(&self) -> u32 {
        self.watchdog_feed_count
    }

    fn apply_current(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<OutputReport, OutputManagerError<O::Error, W::Error>> {
        if let Err(error) = bounds.validate_transfer(0, 0) {
            self.last_fault = Some(OutputFault::InvalidBounds);
            return Err(OutputManagerError::InvalidBounds(error));
        }

        let pattern = pattern_for_state(self.intent.state);
        if self.profile.supported_roles == 0 {
            self.last_fault = None;
            self.safe_state_confirmed = true;
            return Ok(OutputReport {
                intent: self.intent,
                pattern,
                supported_roles: 0,
                safe_state_confirmed: true,
            });
        }

        if let Err(error) = self.feed_watchdog(bounds) {
            self.last_fault = Some(OutputFault::Watchdog);
            self.disable_outputs_best_effort(bounds);
            return Err(error);
        }

        let limits = match self.profile.safety_limits {
            Some(limits) => limits,
            None => {
                self.last_fault = Some(OutputFault::SafeStateFailure);
                self.disable_outputs_best_effort(bounds);
                return Err(OutputManagerError::InvalidProfile(
                    AlertOutputProfileError::MissingSafetyLimits,
                ));
            }
        };

        let roles = [
            AlertOutputRole::Led,
            AlertOutputRole::Buzzer,
            AlertOutputRole::Haptic,
        ];
        for role in roles {
            if !self.profile.supports(role) {
                continue;
            }
            let result = match self.output.as_mut() {
                Some(driver) => driver.apply(role, pattern, limits, bounds),
                None => return Err(OutputManagerError::RequiredOutputMissing),
            };
            if let Err(error) = result {
                self.last_fault = Some(OutputFault::Driver);
                self.disable_outputs_best_effort(bounds);
                return Err(OutputManagerError::Output(error));
            }
        }

        if let Err(error) = self.feed_watchdog(bounds) {
            self.last_fault = Some(OutputFault::Watchdog);
            self.disable_outputs_best_effort(bounds);
            return Err(error);
        }

        self.last_fault = None;
        self.safe_state_confirmed = pattern == AlertOutputPattern::Off;
        Ok(OutputReport {
            intent: self.intent,
            pattern,
            supported_roles: self.profile.supported_roles,
            safe_state_confirmed: self.safe_state_confirmed,
        })
    }

    fn feed_watchdog(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), OutputManagerError<O::Error, W::Error>> {
        if !self.profile.watchdog_required {
            return Ok(());
        }
        self.watchdog
            .as_mut()
            .ok_or(OutputManagerError::RequiredWatchdogMissing)?
            .feed(bounds)
            .map_err(OutputManagerError::Watchdog)?;
        self.watchdog_feed_count = self.watchdog_feed_count.saturating_add(1);
        Ok(())
    }

    fn disable_outputs_best_effort(&mut self, bounds: OperationBounds) {
        if let Some(driver) = self.output.as_mut() {
            self.safe_state_confirmed = driver.disable_all(bounds).is_ok();
            if !self.safe_state_confirmed {
                self.last_fault = Some(OutputFault::SafeStateFailure);
            }
        } else {
            self.safe_state_confirmed = self.profile.supported_roles == 0;
        }
    }
}

/// Map domain alert priority to an abstract output pattern.
pub const fn pattern_for_state(state: AlertState) -> AlertOutputPattern {
    match state {
        AlertState::Clear => AlertOutputPattern::Off,
        AlertState::Information => AlertOutputPattern::Information,
        AlertState::Warning => AlertOutputPattern::Warning,
        AlertState::Danger => AlertOutputPattern::Danger,
        AlertState::Fault => AlertOutputPattern::Fault,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use helmet_core::alert::{AlertEvent, SensorChannel};
    use helmet_core::InputStatus;
    use helmet_hal::alert_output::{
        AlertOutputRole, OutputSafetyLimits, OUTPUT_BUZZER, OUTPUT_HAPTIC, OUTPUT_LED,
    };

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    enum FakeOutputError {
        Io,
    }

    #[derive(Default)]
    struct FakeOutput {
        initialized_safe: bool,
        disabled: bool,
        fail_apply: bool,
        applied_roles: u8,
        last_pattern: Option<AlertOutputPattern>,
    }

    impl AlertOutput for FakeOutput {
        type Error = FakeOutputError;

        fn initialize_safe(
            &mut self,
            _bounds: OperationBounds,
        ) -> Result<(), AlertOutputError<Self::Error>> {
            self.initialized_safe = true;
            Ok(())
        }

        fn apply(
            &mut self,
            role: AlertOutputRole,
            pattern: AlertOutputPattern,
            _limits: OutputSafetyLimits,
            _bounds: OperationBounds,
        ) -> Result<(), AlertOutputError<Self::Error>> {
            if self.fail_apply {
                return Err(AlertOutputError::Adapter(FakeOutputError::Io));
            }
            self.disabled = pattern == AlertOutputPattern::Off;
            self.applied_roles |= role.mask();
            self.last_pattern = Some(pattern);
            Ok(())
        }

        fn disable_all(
            &mut self,
            _bounds: OperationBounds,
        ) -> Result<(), AlertOutputError<Self::Error>> {
            self.disabled = true;
            self.last_pattern = Some(AlertOutputPattern::Off);
            Ok(())
        }
    }

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    enum FakeWatchdogError {
        MissedDeadline,
    }

    #[derive(Default)]
    struct FakeWatchdog {
        feeds: u8,
        fail: bool,
    }

    impl Watchdog for FakeWatchdog {
        type Error = FakeWatchdogError;

        fn feed(
            &mut self,
            _bounds: OperationBounds,
        ) -> Result<(), PeripheralError<Self::Error>> {
            if self.fail {
                return Err(PeripheralError::Adapter(FakeWatchdogError::MissedDeadline));
            }
            self.feeds = self.feeds.saturating_add(1);
            Ok(())
        }
    }

    const BOUNDS: OperationBounds = OperationBounds {
        max_bytes: 1,
        timeout_us: 10_000,
    };

    const LIMITS: OutputSafetyLimits = OutputSafetyLimits {
        max_duty_cycle_permille: 250,
        max_continuous_on_ms: 500,
        thermal_budget_millijoules: 1_000,
    };

    fn profile(roles: u8, watchdog_required: bool) -> AlertOutputProfile {
        AlertOutputProfile {
            profile_id: "helmet-alert-output-test",
            supported_roles: roles,
            safety_limits: if roles == 0 { None } else { Some(LIMITS) },
            watchdog_required,
        }
    }

    fn danger_snapshot() -> AlertSnapshot {
        let mut machine = AlertMachine::new();
        machine
            .apply(
                AlertEvent::DangerDetected(SensorChannel::Optical),
                Some(InputStatus::Valid),
            )
            .unwrap();
        machine.snapshot()
    }

    #[test]
    fn test_local_alert_outputs_fail_safe() {
        let mut manager = OutputManager::new(
            profile(OUTPUT_LED | OUTPUT_BUZZER | OUTPUT_HAPTIC, true),
            Some(FakeOutput::default()),
            Some(FakeWatchdog::default()),
            BOUNDS,
        )
        .unwrap();
        assert!(manager.safe_state_confirmed());

        let report = manager.set_intent(danger_snapshot(), BOUNDS).unwrap();
        assert_eq!(report.pattern, AlertOutputPattern::Danger);
        assert_eq!(report.supported_roles, OUTPUT_LED | OUTPUT_BUZZER | OUTPUT_HAPTIC);
        assert!(manager.watchdog_feed_count() >= 4);
        assert_eq!(report.intent.state, AlertState::Danger);
        assert!(!report.safe_state_confirmed);
        assert_eq!(manager.last_fault(), None);
        let driver = manager.output.as_ref().unwrap();
        assert!(driver.initialized_safe);
        assert_eq!(driver.applied_roles, OUTPUT_LED | OUTPUT_BUZZER | OUTPUT_HAPTIC);
        assert_eq!(driver.last_pattern, Some(AlertOutputPattern::Danger));
        assert!(manager.watchdog.as_ref().unwrap().feeds >= 4);
    }

    #[test]
    fn test_output_fault_does_not_clear_local_alert_intent() {
        let mut output = FakeOutput {
            fail_apply: true,
            ..FakeOutput::default()
        };
        let mut manager = OutputManager::new(
            profile(OUTPUT_LED, false),
            Some(output),
            None::<FakeWatchdog>,
            BOUNDS,
        )
        .unwrap();

        let intent = danger_snapshot();
        assert!(matches!(
            manager.set_intent(intent, BOUNDS),
            Err(OutputManagerError::Output(AlertOutputError::Adapter(
                FakeOutputError::Io
            )))
        ));
        assert_eq!(manager.intent(), intent);
        assert_eq!(manager.intent().state, AlertState::Danger);
        assert_eq!(manager.last_fault(), Some(OutputFault::Driver));
        assert!(manager.safe_state_confirmed());
        let driver = manager.output.as_ref().unwrap();
        assert!(driver.disabled);
        assert_eq!(driver.last_pattern, Some(AlertOutputPattern::Off));
    }

    #[test]
    fn watchdog_failure_preserves_intent_and_disables_outputs() {
        let mut manager = OutputManager::new(
            profile(OUTPUT_LED, true),
            Some(FakeOutput::default()),
            Some(FakeWatchdog::default()),
            BOUNDS,
        )
        .unwrap();
        manager.watchdog.as_mut().unwrap().fail = true;
        let intent = danger_snapshot();
        assert!(matches!(
            manager.set_intent(intent, BOUNDS),
            Err(OutputManagerError::Watchdog(
                PeripheralError::Adapter(FakeWatchdogError::MissedDeadline)
            ))
        ));
        assert_eq!(manager.intent(), intent);
        assert_eq!(manager.last_fault(), Some(OutputFault::Watchdog));
        assert!(manager.safe_state_confirmed());
        assert!(manager.output.as_ref().unwrap().disabled);
    }

    #[test]
    fn absent_outputs_preserve_intent_without_synthesizing_hardware() {
        let mut manager = OutputManager::<FakeOutput, FakeWatchdog>::new(
            profile(0, false),
            None,
            None,
            BOUNDS,
        )
        .unwrap();
        let intent = danger_snapshot();
        let report = manager.set_intent(intent, BOUNDS).unwrap();
        assert_eq!(report.supported_roles, 0);
        assert_eq!(report.intent, intent);
        assert!(report.safe_state_confirmed);
    }

    #[test]
    fn enabled_outputs_require_a_watchdog_when_the_profile_declares_one() {
        assert!(matches!(
            OutputManager::<FakeOutput, FakeWatchdog>::new(
                profile(OUTPUT_LED, true),
                Some(FakeOutput::default()),
                None,
                BOUNDS,
            ),
            Err(OutputManagerError::RequiredWatchdogMissing)
        ));
    }
}
