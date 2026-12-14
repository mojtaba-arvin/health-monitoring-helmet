//! Optional, profile-selected local alert output contracts.
//!
//! The HAL exposes abstract alert patterns only. Pin assignments, polarity,
//! PWM channels, drive current, vibration frequency and physical safety limits
//! belong to the selected target profile and adapter, never alert policy.

use crate::bus::OperationBounds;

/// LED output capability bit.
pub const OUTPUT_LED: u8 = 1 << 0;
/// Audible buzzer output capability bit.
pub const OUTPUT_BUZZER: u8 = 1 << 1;
/// Haptic/vibration output capability bit.
pub const OUTPUT_HAPTIC: u8 = 1 << 2;
/// All currently defined local output capability bits.
pub const KNOWN_OUTPUT_ROLES: u8 = OUTPUT_LED | OUTPUT_BUZZER | OUTPUT_HAPTIC;

/// Stable logical role for one optional local output.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AlertOutputRole {
    /// Visual indicator.
    Led,
    /// Audible indicator.
    Buzzer,
    /// Haptic/vibration indicator.
    Haptic,
}

impl AlertOutputRole {
    /// Capability bit associated with this role.
    pub const fn mask(self) -> u8 {
        match self {
            Self::Led => OUTPUT_LED,
            Self::Buzzer => OUTPUT_BUZZER,
            Self::Haptic => OUTPUT_HAPTIC,
        }
    }
}

/// Abstract pattern; a target adapter chooses its sourced physical rendering.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AlertOutputPattern {
    /// No local alert is active.
    Off,
    /// Informational state.
    Information,
    /// Warning state.
    Warning,
    /// Latched danger state.
    Danger,
    /// Measurement/output fault state.
    Fault,
}

/// Sourced safety limits for an enabled output profile.
///
/// Values are supplied by controlled target design evidence. The HAL validates
/// their shape but does not choose or infer any physical limit.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct OutputSafetyLimits {
    /// Maximum allowed duty cycle in permille (0..=1000, excluding zero).
    pub max_duty_cycle_permille: u16,
    /// Maximum continuous-on interval in milliseconds; zero is invalid.
    pub max_continuous_on_ms: u32,
    /// Maximum sourced thermal budget in millijoules; zero is invalid.
    pub thermal_budget_millijoules: u32,
}

/// Optional local output capabilities selected by one hardware profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AlertOutputProfile {
    /// Stable identifier of the exact profile revision.
    pub profile_id: &'static str,
    /// Supported local output roles; zero means no local output is installed.
    pub supported_roles: u8,
    /// Sourced limits required whenever at least one output is enabled.
    pub safety_limits: Option<OutputSafetyLimits>,
    /// Whether output updates require a profile-selected watchdog.
    pub watchdog_required: bool,
}

/// Errors found in a declarative local output profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AlertOutputProfileError {
    /// Profile identifier is empty.
    EmptyProfileId,
    /// Profile contains output role bits unknown to this HAL version.
    UnknownOutputRoles,
    /// Enabled outputs lack sourced safety limits.
    MissingSafetyLimits,
    /// A profile with no outputs unexpectedly declares physical limits.
    UnexpectedSafetyLimits,
    /// Duty cycle is zero or exceeds 1000 permille.
    InvalidDutyCycle,
    /// Continuous-on limit is zero.
    InvalidContinuousOnLimit,
    /// Thermal budget is zero.
    InvalidThermalBudget,
}

impl AlertOutputProfile {
    /// Validate optional roles and require sourced limits for every enabled role.
    pub const fn validate(self) -> Result<(), AlertOutputProfileError> {
        if self.profile_id.is_empty() {
            return Err(AlertOutputProfileError::EmptyProfileId);
        }
        if self.supported_roles & !KNOWN_OUTPUT_ROLES != 0 {
            return Err(AlertOutputProfileError::UnknownOutputRoles);
        }
        if self.supported_roles == 0 {
            if self.safety_limits.is_some() {
                return Err(AlertOutputProfileError::UnexpectedSafetyLimits);
            }
            return Ok(());
        }
        let limits = match self.safety_limits {
            Some(limits) => limits,
            None => return Err(AlertOutputProfileError::MissingSafetyLimits),
        };
        if limits.max_duty_cycle_permille == 0 || limits.max_duty_cycle_permille > 1000 {
            return Err(AlertOutputProfileError::InvalidDutyCycle);
        }
        if limits.max_continuous_on_ms == 0 {
            return Err(AlertOutputProfileError::InvalidContinuousOnLimit);
        }
        if limits.thermal_budget_millijoules == 0 {
            return Err(AlertOutputProfileError::InvalidThermalBudget);
        }
        Ok(())
    }

    /// Whether this profile declares the supplied output role.
    pub const fn supports(self, role: AlertOutputRole) -> bool {
        self.supported_roles & role.mask() != 0
    }
}

/// Failure returned by a target-specific local output adapter.
#[derive(Debug, Eq, PartialEq)]
pub enum AlertOutputError<E> {
    /// The bounded operation exceeded its deadline.
    Timeout,
    /// The output resource is temporarily owned by another operation.
    Busy,
    /// The selected target does not implement this output role.
    Unsupported,
    /// The target adapter refused a command that exceeds its sourced limit.
    SafetyLimit,
    /// The target adapter rejected the command or profile mapping.
    InvalidArgument,
    /// The underlying target adapter failed.
    Adapter(E),
}

/// Bounded, fail-safe local output driver contract.
///
/// Implementations must enter a de-energized safe state during initialization,
/// enforce every supplied safety limit, and return SafetyLimit rather than
/// silently clipping or substituting an unsafe physical pattern. They must not
/// retain caller-owned state or silently substitute another role.
pub trait AlertOutput {
    /// Target-specific adapter error.
    type Error;

    /// Initialize the adapter in its documented de-energized safe state.
    fn initialize_safe(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), AlertOutputError<Self::Error>>;

    /// Apply one abstract pattern to one profile-declared output role.
    fn apply(
        &mut self,
        role: AlertOutputRole,
        pattern: AlertOutputPattern,
        limits: OutputSafetyLimits,
        bounds: OperationBounds,
    ) -> Result<(), AlertOutputError<Self::Error>>;

    /// De-energize every output controlled by this adapter.
    fn disable_all(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), AlertOutputError<Self::Error>>;
}

#[cfg(test)]
mod tests {
    use super::*;

    const LIMITS: OutputSafetyLimits = OutputSafetyLimits {
        max_duty_cycle_permille: 250,
        max_continuous_on_ms: 500,
        thermal_budget_millijoules: 1_000,
    };

    #[test]
    fn output_profile_is_optional_and_absence_requires_no_physical_values() {
        assert_eq!(
            AlertOutputProfile {
                profile_id: "software-only",
                supported_roles: 0,
                safety_limits: None,
                watchdog_required: false,
            }
            .validate(),
            Ok(())
        );
    }

    #[test]
    fn enabled_outputs_require_sourced_and_well_formed_safety_limits() {
        let missing = AlertOutputProfile {
            profile_id: "candidate-output",
            supported_roles: OUTPUT_LED | OUTPUT_HAPTIC,
            safety_limits: None,
            watchdog_required: true,
        };
        assert_eq!(
            missing.validate(),
            Err(AlertOutputProfileError::MissingSafetyLimits)
        );

        let invalid = AlertOutputProfile {
            safety_limits: Some(OutputSafetyLimits {
                max_duty_cycle_permille: 1_001,
                ..LIMITS
            }),
            ..missing
        };
        assert_eq!(
            invalid.validate(),
            Err(AlertOutputProfileError::InvalidDutyCycle)
        );

        let valid = AlertOutputProfile {
            safety_limits: Some(LIMITS),
            ..missing
        };
        assert_eq!(valid.validate(), Ok(()));
        assert!(valid.supports(AlertOutputRole::Led));
        assert!(valid.supports(AlertOutputRole::Haptic));
        assert!(!valid.supports(AlertOutputRole::Buzzer));
    }

    #[test]
    fn profiles_reject_unknown_roles_and_limits_without_outputs() {
        assert_eq!(
            AlertOutputProfile {
                profile_id: "unknown-role",
                supported_roles: 1 << 7,
                safety_limits: Some(LIMITS),
                watchdog_required: false,
            }
            .validate(),
            Err(AlertOutputProfileError::UnknownOutputRoles)
        );
        assert_eq!(
            AlertOutputProfile {
                profile_id: "no-output",
                supported_roles: 0,
                safety_limits: Some(LIMITS),
                watchdog_required: false,
            }
            .validate(),
            Err(AlertOutputProfileError::UnexpectedSafetyLimits)
        );
    }
}
