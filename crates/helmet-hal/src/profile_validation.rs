//! Structured, bounded diagnostics for hardware-profile compatibility.
//!
//! Reports require no allocation or vendor SDK types. Unknown required facts
//! remain indeterminate and cannot authorize hardware-dependent startup.

/// Severity of one declarative compatibility finding.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DiagnosticSeverity {
    /// A declared requirement is not satisfied.
    Error,
    /// An optional capability or role is not present.
    Warning,
    /// A required fact is unknown and must be resolved before startup.
    Indeterminate,
}

/// Stable machine-readable code for one compatibility finding.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DiagnosticCode {
    /// The base HAL profile validator rejected the profile.
    InvalidBaseProfile,
    /// A required platform capability is absent.
    MissingRequiredCapability,
    /// A required device role is absent.
    MissingRequiredRole,
    /// An optional device role is absent.
    OptionalRoleUnavailable,
    /// A required bus is absent.
    MissingBus,
    /// A bus does not expose the requested interface.
    UnsupportedBusInterface,
    /// The device interface kind is not recognized by the resolver.
    UnknownInterface,
    /// A bus maximum frequency is not declared.
    BusFrequencyUnknown,
    /// A bus maximum frequency is below the required minimum.
    BusFrequencyInsufficient,
    /// A bus identifier is duplicated.
    DuplicateBusId,
    /// A physical pin is assigned more than once.
    PinConflict,
    /// A required clock domain is absent.
    MissingClock,
    /// A clock frequency is not declared.
    ClockFrequencyUnknown,
    /// A clock frequency is below the required minimum.
    ClockFrequencyInsufficient,
    /// Timer capture capability is absent.
    MissingTimerCapture,
    /// DMA capability is absent.
    MissingDma,
    /// A required power rail is absent.
    MissingPowerRail,
    /// A rail voltage is not declared.
    RailVoltageUnknown,
    /// A rail voltage is outside the required range.
    RailVoltageOutOfRange,
    /// The rail logic-level range is not declared.
    LogicLevelUnknown,
    /// The rail logic-level range does not cover the device requirement.
    LogicLevelIncompatible,
    /// Power sequencing order is not declared.
    PowerSequenceUnknown,
    /// Power sequencing order is earlier than the device requirement.
    PowerSequenceInsufficient,
    /// Isolation state is not declared.
    IsolationUnknown,
    /// Required isolation is not present.
    IsolationMissing,
    /// A required feature is unavailable.
    MissingRequiredFeature,
    /// An optional feature is unavailable.
    OptionalFeatureUnavailable,
    /// A clock identifier is duplicated.
    DuplicateClockId,
    /// A power-rail identifier is duplicated.
    DuplicatePowerRailId,
    /// A declared resource budget is exceeded.
    ResourceBudgetExceeded,
    /// A required resource budget or available capacity is unknown.
    ResourceBudgetUnknown,
    /// A device declares an interface but no profile-local bus assignment.
    BusAssignmentUnknown,
    /// A device declares electrical requirements but no power-rail assignment.
    PowerRailAssignmentUnknown,
}

/// One deterministic, privacy-safe compatibility finding.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Diagnostic<'a> {
    /// Stable finding code.
    pub code: DiagnosticCode,
    /// Whether the finding blocks compatibility.
    pub severity: DiagnosticSeverity,
    /// Device role associated with the finding, when applicable.
    pub role: Option<&'a str>,
    /// Bus, pin, clock, rail, feature, or resource associated with the finding.
    pub resource: Option<&'a str>,
}

impl<'a> Diagnostic<'a> {
    /// Create a finding without storing user data, secrets, or telemetry.
    pub const fn new(
        code: DiagnosticCode,
        severity: DiagnosticSeverity,
        role: Option<&'a str>,
        resource: Option<&'a str>,
    ) -> Self {
        Self {
            code,
            severity,
            role,
            resource,
        }
    }

    /// Return a stable human-readable explanation for this finding code.
    pub const fn message(self) -> &'static str {
        match self.code {
            DiagnosticCode::InvalidBaseProfile => "The base hardware profile failed validation.",
            DiagnosticCode::MissingRequiredCapability => {
                "A required platform capability is unavailable."
            }
            DiagnosticCode::MissingRequiredRole => "A required device role is not installed.",
            DiagnosticCode::OptionalRoleUnavailable => "An optional device role is not installed.",
            DiagnosticCode::MissingBus => "A required bus is not declared.",
            DiagnosticCode::UnsupportedBusInterface => {
                "The declared bus does not support the required interface."
            }
            DiagnosticCode::UnknownInterface => {
                "The device interface is not recognized by the native resolver."
            }
            DiagnosticCode::BusFrequencyUnknown => "The bus maximum frequency is unknown.",
            DiagnosticCode::BusFrequencyInsufficient => {
                "The bus maximum frequency is below the required minimum."
            }
            DiagnosticCode::DuplicateBusId => "A bus identifier is declared more than once.",
            DiagnosticCode::PinConflict => "A physical pin is assigned more than once.",
            DiagnosticCode::MissingClock => "A required clock domain is not declared.",
            DiagnosticCode::ClockFrequencyUnknown => "The clock frequency is unknown.",
            DiagnosticCode::ClockFrequencyInsufficient => {
                "The clock frequency is below the required minimum."
            }
            DiagnosticCode::MissingTimerCapture => "The platform does not expose timer capture.",
            DiagnosticCode::MissingDma => "The platform does not expose DMA.",
            DiagnosticCode::MissingPowerRail => "A required power rail is not declared.",
            DiagnosticCode::RailVoltageUnknown => "The power-rail voltage is unknown.",
            DiagnosticCode::RailVoltageOutOfRange => {
                "The power-rail voltage is outside the required range."
            }
            DiagnosticCode::LogicLevelUnknown => "The logic-level range is unknown.",
            DiagnosticCode::LogicLevelIncompatible => {
                "The logic-level range does not cover the device requirement."
            }
            DiagnosticCode::PowerSequenceUnknown => "The power sequencing order is unknown.",
            DiagnosticCode::PowerSequenceInsufficient => {
                "The power sequencing order does not satisfy the device requirement."
            }
            DiagnosticCode::IsolationUnknown => "The isolation state is unknown.",
            DiagnosticCode::IsolationMissing => "Required isolation is not declared.",
            DiagnosticCode::MissingRequiredFeature => "A required feature is unavailable.",
            DiagnosticCode::OptionalFeatureUnavailable => "An optional feature is unavailable.",
            DiagnosticCode::DuplicateClockId => "A clock identifier is declared more than once.",
            DiagnosticCode::DuplicatePowerRailId => {
                "A power-rail identifier is declared more than once."
            }
            DiagnosticCode::ResourceBudgetExceeded => {
                "A declared resource budget exceeds available capacity."
            }
            DiagnosticCode::ResourceBudgetUnknown => {
                "A required resource budget or available capacity is unknown."
            }
            DiagnosticCode::BusAssignmentUnknown => {
                "A device interface has no declared profile-local bus assignment."
            }
            DiagnosticCode::PowerRailAssignmentUnknown => {
                "A device has electrical requirements but no declared power-rail assignment."
            }
        }
    }
}

/// Overall result of declarative profile compatibility resolution.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CompatibilityStatus {
    /// Every required declaration is present and compatible.
    Compatible,
    /// At least one declared constraint is violated.
    Incompatible,
    /// No known violation was found, but a required fact is unknown.
    Indeterminate,
}

/// Fixed-capacity compatibility report; no heap allocation is required.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CompatibilityReport<'a, const N: usize> {
    diagnostics: [Option<Diagnostic<'a>>; N],
    len: usize,
    errors: usize,
    warnings: usize,
    indeterminate: usize,
    overflowed: bool,
}

impl<'a, const N: usize> CompatibilityReport<'a, N> {
    /// Create an empty report with room for at most N findings.
    pub const fn new() -> Self {
        Self {
            diagnostics: [None; N],
            len: 0,
            errors: 0,
            warnings: 0,
            indeterminate: 0,
            overflowed: false,
        }
    }

    /// Number of findings retained in this report.
    pub const fn diagnostic_count(&self) -> usize {
        self.len
    }

    /// Return one finding by its stable insertion index.
    pub fn diagnostic_at(&self, index: usize) -> Option<Diagnostic<'a>> {
        if index < self.len {
            self.diagnostics[index]
        } else {
            None
        }
    }

    /// Return whether the report contains a finding with this code.
    pub fn contains_code(&self, code: DiagnosticCode) -> bool {
        let mut index = 0;
        while index < self.len {
            if let Some(diagnostic) = self.diagnostics[index] {
                if diagnostic.code == code {
                    return true;
                }
            }
            index += 1;
        }
        false
    }

    /// Number of blocking constraint violations.
    pub const fn error_count(&self) -> usize {
        self.errors
    }

    /// Number of optional findings.
    pub const fn warning_count(&self) -> usize {
        self.warnings
    }

    /// Number of required facts that remain unknown.
    pub const fn indeterminate_count(&self) -> usize {
        self.indeterminate
    }

    /// Whether diagnostic capacity was exhausted.
    pub const fn overflowed(&self) -> bool {
        self.overflowed
    }

    /// Derive the fail-closed overall result.
    pub const fn status(&self) -> CompatibilityStatus {
        if self.errors > 0 || self.overflowed {
            CompatibilityStatus::Incompatible
        } else if self.indeterminate > 0 {
            CompatibilityStatus::Indeterminate
        } else {
            CompatibilityStatus::Compatible
        }
    }

    /// Whether the profile may proceed to software initialization.
    pub const fn is_compatible(&self) -> bool {
        matches!(self.status(), CompatibilityStatus::Compatible)
    }

    pub(super) fn push(&mut self, diagnostic: Diagnostic<'a>) {
        if self.len >= N {
            self.overflowed = true;
            self.errors += 1;
            return;
        }
        self.diagnostics[self.len] = Some(diagnostic);
        self.len += 1;
        match diagnostic.severity {
            DiagnosticSeverity::Error => self.errors += 1,
            DiagnosticSeverity::Warning => self.warnings += 1,
            DiagnosticSeverity::Indeterminate => self.indeterminate += 1,
        }
    }
}

impl<const N: usize> Default for CompatibilityReport<'_, N> {
    fn default() -> Self {
        Self::new()
    }
}

/// Refuse hardware-dependent startup unless compatibility is fully established.
pub fn require_compatible<const N: usize>(
    report: &CompatibilityReport<'_, N>,
) -> Result<(), CompatibilityStatus> {
    let status = report.status();
    if matches!(status, CompatibilityStatus::Compatible) {
        Ok(())
    } else {
        Err(status)
    }
}
