//! Non-numeric alert state mechanics.
//!
//! This module does not define physiological thresholds, debounce counts,
//! sample windows, timeouts, fall classification, or output activation.

use crate::InputStatus;

/// Independent sensor channel identity retained with faults and events.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SensorChannel {
    /// Raw optical acquisition channel.
    Optical,
    /// Raw inertial acquisition channel.
    Imu,
}

impl SensorChannel {
    const fn mask(self) -> u8 {
        match self {
            Self::Optical => 0b01,
            Self::Imu => 0b10,
        }
    }
}

/// Externally visible alert priority derived from active conditions.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AlertState {
    /// No active information, warning, danger, or fault condition.
    Clear,
    /// Non-latching informational event.
    Information,
    /// Active warning condition.
    Warning,
    /// Latched danger condition; remains highest priority over faults.
    Danger,
    /// One or more measurement paths are unavailable.
    Fault,
}

/// Events accepted by the alert state machine.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AlertEvent {
    /// Raise a non-latching informational state.
    InformationRaised,
    /// Clear the informational state.
    InformationCleared,
    /// Enter warning for a channel using a valid fresh sample.
    WarningDetected(SensorChannel),
    /// Clear warning for a channel using a valid fresh sample.
    WarningConditionCleared(SensorChannel),
    /// Latch danger for a channel using a valid fresh sample.
    DangerDetected(SensorChannel),
    /// Record valid evidence that a danger condition has cleared.
    DangerConditionCleared(SensorChannel),
    /// Record acknowledgement; this does not prove condition clearance.
    Acknowledged(SensorChannel),
    /// Record a channel fault without clearing other alert state.
    FaultDetected(SensorChannel),
    /// Recover a channel fault using a valid fresh sample.
    FaultRecovered(SensorChannel),
}

impl AlertEvent {
    const fn requires_valid_sample(self) -> bool {
        matches!(
            self,
            Self::WarningDetected(_)
                | Self::WarningConditionCleared(_)
                | Self::DangerDetected(_)
                | Self::DangerConditionCleared(_)
                | Self::FaultRecovered(_)
        )
    }

    const fn measurement_channel(self) -> Option<SensorChannel> {
        match self {
            Self::WarningDetected(channel)
            | Self::WarningConditionCleared(channel)
            | Self::DangerDetected(channel)
            | Self::DangerConditionCleared(channel) => Some(channel),
            _ => None,
        }
    }
}

/// Typed error returned when an event cannot safely change alert state.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AlertError {
    /// A measurement-driven event lacked a valid fresh sample.
    InputFault(InputStatus),
    /// A measurement-driven event omitted its sample status.
    MissingSampleStatus,
    /// The event's channel is still faulted and must recover first.
    ChannelFaulted(SensorChannel),
}

/// Fault state for each independently monitored input channel.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct SensorFaults {
    /// Whether the optical channel is faulted.
    pub optical: bool,
    /// Whether the inertial channel is faulted.
    pub imu: bool,
}

impl SensorFaults {
    /// Whether any sensor channel is faulted.
    pub const fn any(self) -> bool {
        self.optical || self.imu
    }

    /// Whether the selected sensor channel is faulted.
    pub const fn contains(self, channel: SensorChannel) -> bool {
        match channel {
            SensorChannel::Optical => self.optical,
            SensorChannel::Imu => self.imu,
        }
    }

    const fn with(self, channel: SensorChannel, faulted: bool) -> Self {
        match channel {
            SensorChannel::Optical => Self {
                optical: faulted,
                imu: self.imu,
            },
            SensorChannel::Imu => Self {
                optical: self.optical,
                imu: faulted,
            },
        }
    }
}

/// Immutable view of the current alert conditions and their provenance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AlertSnapshot {
    /// Highest-priority visible state.
    pub state: AlertState,
    /// Faults retained independently for each sensor channel.
    pub faults: SensorFaults,
    /// Bit mask of channels whose danger condition remains latched.
    pub danger_latched_mask: u8,
    /// Bit mask of channels whose danger condition is still active.
    pub danger_active_mask: u8,
    /// Bit mask of channels whose danger event was acknowledged.
    pub danger_acknowledged_mask: u8,
    /// Bit mask of channels with an active warning condition.
    pub warning_active_mask: u8,
    /// Whether an informational event is active.
    pub information_active: bool,
}

impl AlertSnapshot {
    /// Whether danger remains latched for the selected channel.
    pub const fn danger_latched(self, channel: SensorChannel) -> bool {
        self.danger_latched_mask & channel.mask() != 0
    }

    /// Whether the danger condition remains active for the selected channel.
    pub const fn danger_active(self, channel: SensorChannel) -> bool {
        self.danger_active_mask & channel.mask() != 0
    }

    /// Whether the selected channel's danger event has been acknowledged.
    pub const fn danger_acknowledged(self, channel: SensorChannel) -> bool {
        self.danger_acknowledged_mask & channel.mask() != 0
    }
}

/// Deterministic non-numeric alert state machine.
///
/// The machine records state only. It does not drive a buzzer, LED, vibration
/// motor, emergency workflow, or gateway notification.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct AlertMachine {
    faults: SensorFaults,
    danger_latched_mask: u8,
    danger_active_mask: u8,
    danger_acknowledged_mask: u8,
    warning_active_mask: u8,
    information_active: bool,
}

impl AlertMachine {
    /// Create an empty state machine with no active conditions.
    pub const fn new() -> Self {
        Self {
            faults: SensorFaults {
                optical: false,
                imu: false,
            },
            danger_latched_mask: 0,
            danger_active_mask: 0,
            danger_acknowledged_mask: 0,
            warning_active_mask: 0,
            information_active: false,
        }
    }

    /// Apply one event, requiring valid input for measurement-driven changes.
    ///
    /// sample_status must be Some(InputStatus::Valid) for detection,
    /// recovery, or measurement-clear events. Fault detection and
    /// acknowledgement are metadata events and do not require a sample.
    pub fn apply(
        &mut self,
        event: AlertEvent,
        sample_status: Option<InputStatus>,
    ) -> Result<(), AlertError> {
        if event.requires_valid_sample() {
            match sample_status {
                Some(InputStatus::Valid) => {}
                Some(status) => return Err(AlertError::InputFault(status)),
                None => return Err(AlertError::MissingSampleStatus),
            }
        }

        if let Some(channel) = event.measurement_channel() {
            if self.faults.contains(channel) {
                return Err(AlertError::ChannelFaulted(channel));
            }
        }

        match event {
            AlertEvent::InformationRaised => self.information_active = true,
            AlertEvent::InformationCleared => self.information_active = false,
            AlertEvent::WarningDetected(channel) => {
                self.warning_active_mask |= channel.mask();
            }
            AlertEvent::WarningConditionCleared(channel) => {
                self.warning_active_mask &= !channel.mask();
            }
            AlertEvent::DangerDetected(channel) => {
                let bit = channel.mask();
                self.danger_active_mask |= bit;
                self.danger_latched_mask |= bit;
                self.danger_acknowledged_mask &= !bit;
            }
            AlertEvent::DangerConditionCleared(channel) => {
                let bit = channel.mask();
                self.danger_active_mask &= !bit;
                if self.danger_acknowledged_mask & bit != 0 {
                    self.danger_latched_mask &= !bit;
                }
            }
            AlertEvent::Acknowledged(channel) => {
                let bit = channel.mask();
                self.danger_acknowledged_mask |= bit;
                if self.danger_active_mask & bit == 0 {
                    self.danger_latched_mask &= !bit;
                }
            }
            AlertEvent::FaultDetected(channel) => {
                self.faults = self.faults.with(channel, true);
            }
            AlertEvent::FaultRecovered(channel) => {
                self.faults = self.faults.with(channel, false);
            }
        }

        Ok(())
    }

    /// Return the highest-priority visible state.
    pub const fn state(&self) -> AlertState {
        if self.danger_latched_mask != 0 {
            AlertState::Danger
        } else if self.faults.any() {
            AlertState::Fault
        } else if self.warning_active_mask != 0 {
            AlertState::Warning
        } else if self.information_active {
            AlertState::Information
        } else {
            AlertState::Clear
        }
    }

    /// Return a copy of all current state, including coexisting faults.
    pub const fn snapshot(&self) -> AlertSnapshot {
        AlertSnapshot {
            state: self.state(),
            faults: self.faults,
            danger_latched_mask: self.danger_latched_mask,
            danger_active_mask: self.danger_active_mask,
            danger_acknowledged_mask: self.danger_acknowledged_mask,
            warning_active_mask: self.warning_active_mask,
            information_active: self.information_active,
        }
    }
}

#[cfg(test)]
mod tests;
