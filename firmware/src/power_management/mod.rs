//! Profile-driven firmware orchestration for qualified power events.
//!
//! The manager deliberately consumes events rather than inventing voltage,
//! current, battery-capacity, or charging thresholds. Target monitors own their
//! electrical interpretation; the shared core owns lifecycle transitions.

use helmet_core::power::{PowerLifecycleError, PowerState, PowerTransition};
use helmet_hal::bus::{BoundsError, OperationBounds};
use helmet_hal::power_management::{
    PowerManagementProfile, PowerManagementProfileError, PowerMonitor,
    PowerMonitorError,
};

use crate::power::FirmwarePowerCoordinator;

/// Fail-closed errors from profile validation, monitor polling, or lifecycle policy.
#[derive(Debug, Eq, PartialEq)]
pub enum PowerManagerError<E> {
    /// Profile is malformed.
    InvalidProfile(PowerManagementProfileError),
    /// Profile declares a monitor but no adapter was supplied.
    RequiredMonitorMissing,
    /// An adapter was supplied for a profile that declares no monitor.
    UndeclaredMonitor,
    /// Poll bounds are zero or otherwise invalid.
    InvalidBounds(BoundsError),
    /// The adapter reported a monitor identity different from the profile.
    MonitorIdentityMismatch,
    /// The monitor timestamp is zero.
    InvalidTimestamp,
    /// The monitor timestamp did not strictly advance.
    NonMonotonicTimestamp,
    /// The profile did not authorize this monitor event.
    UnsupportedEvent,
    /// The target monitor failed.
    Monitor(PowerMonitorError<E>),
    /// The shared power lifecycle rejected the event in the current state.
    Lifecycle(PowerLifecycleError),
}

/// Profile-driven power manager over a target-specific qualified event source.
pub struct PowerManager<M> {
    profile: PowerManagementProfile,
    monitor: Option<M>,
    coordinator: FirmwarePowerCoordinator,
    last_event_at_us: Option<u64>,
}

impl<M: PowerMonitor> PowerManager<M> {
    /// Construct a manager only when the monitor wiring matches the profile.
    pub fn new(
        profile: PowerManagementProfile,
        monitor: Option<M>,
    ) -> Result<Self, PowerManagerError<M::Error>> {
        profile
            .validate()
            .map_err(PowerManagerError::InvalidProfile)?;
        match (profile.monitor, monitor.is_some()) {
            (Some(_), false) => return Err(PowerManagerError::RequiredMonitorMissing),
            (None, true) => return Err(PowerManagerError::UndeclaredMonitor),
            _ => {}
        }
        Ok(Self {
            profile,
            monitor,
            coordinator: FirmwarePowerCoordinator::new(),
            last_event_at_us: None,
        })
    }

    /// Construct a manager for boot recovery after an interrupted session.
    pub fn recovering_after_interruption(
        profile: PowerManagementProfile,
        monitor: Option<M>,
    ) -> Result<Self, PowerManagerError<M::Error>> {
        let mut manager = Self::new(profile, monitor)?;
        manager.coordinator = FirmwarePowerCoordinator::recovering_after_interruption();
        Ok(manager)
    }

    /// Poll at most one qualified event using explicit operation bounds.
    ///
    /// A profile without a monitor is intentionally inert; it does not invent
    /// power status. Unsupported, stale, or misidentified events fail closed.
    pub fn poll(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<Option<PowerTransition>, PowerManagerError<M::Error>> {
        bounds
            .validate_transfer(0, 0)
            .map_err(PowerManagerError::InvalidBounds)?;

        let monitor_profile = match self.profile.monitor {
            Some(profile) => profile,
            None => return Ok(None),
        };
        let monitor = self
            .monitor
            .as_mut()
            .ok_or(PowerManagerError::RequiredMonitorMissing)?;
        let reading = monitor
            .poll_event(bounds)
            .map_err(PowerManagerError::Monitor)?;
        let reading = match reading {
            Some(reading) => reading,
            None => return Ok(None),
        };

        if reading.source_id != monitor_profile.monitor_id {
            return Err(PowerManagerError::MonitorIdentityMismatch);
        }
        if reading.observed_at_us == 0 {
            return Err(PowerManagerError::InvalidTimestamp);
        }
        if let Some(previous) = self.last_event_at_us {
            if reading.observed_at_us <= previous {
                return Err(PowerManagerError::NonMonotonicTimestamp);
            }
        }
        if !monitor_profile.supports(reading.event) {
            return Err(PowerManagerError::UnsupportedEvent);
        }

        let transition = self
            .coordinator
            .apply(reading.event)
            .map_err(PowerManagerError::Lifecycle)?;
        self.last_event_at_us = Some(reading.observed_at_us);
        Ok(Some(transition))
    }

    /// Current shared lifecycle state.
    pub const fn state(&self) -> PowerState {
        self.coordinator.state()
    }

    /// Read-only access for the existing power journal's write-safety check.
    pub const fn coordinator(&self) -> &FirmwarePowerCoordinator {
        &self.coordinator
    }

    /// Whether a previous session still requires a durable boundary record.
    pub const fn session_interrupted(&self) -> bool {
        self.coordinator.session_interrupted()
    }

    /// Acknowledge a session boundary only after the caller has durably committed it.
    pub fn acknowledge_session_boundary(
        &mut self,
    ) -> Result<(), PowerManagerError<M::Error>> {
        self.coordinator
            .acknowledge_session_boundary()
            .map_err(PowerManagerError::Lifecycle)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use helmet_core::power::{PowerAction, PowerEvent};
    use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
    use helmet_hal::{PpgPort, PpgSample, SampleMetadata, SampleRead, SimulatorBackend};
    use helmet_hal::power_management::{
        PowerManagementProfile, PowerMonitorEvent, PowerMonitorProfile,
        EVENT_BROWNOUT_RESET, EVENT_MEASUREMENTS_RESTORED, EVENT_POWER_FAIL_WARNING,
        EVENT_POWER_REMOVED, EVENT_POWER_RESTORED, EVENT_RECOVERY_COMPLETED,
    };

    struct FakeMonitor<'a> {
        events: &'a [PowerMonitorEvent],
        next: usize,
    }

    impl PowerMonitor for FakeMonitor<'_> {
        type Error = ();

        fn poll_event(
            &mut self,
            _bounds: OperationBounds,
        ) -> Result<Option<PowerMonitorEvent>, PowerMonitorError<Self::Error>> {
            let event = self.events.get(self.next).copied();
            if event.is_some() {
                self.next += 1;
            }
            Ok(event)
        }
    }

    const PROFILE: PowerManagementProfile = PowerManagementProfile {
        profile_id: "helmet-reference-r1",
        monitor: Some(PowerMonitorProfile {
            monitor_id: "board-power-monitor",
            supported_events: EVENT_POWER_FAIL_WARNING
                | EVENT_BROWNOUT_RESET
                | EVENT_POWER_REMOVED
                | EVENT_POWER_RESTORED
                | EVENT_RECOVERY_COMPLETED
                | EVENT_MEASUREMENTS_RESTORED,
        }),
    };

    const BOUNDS: OperationBounds = OperationBounds {
        max_bytes: 1,
        timeout_us: 10_000,
    };

    fn event(at: u64, event: PowerEvent) -> PowerMonitorEvent {
        PowerMonitorEvent {
            source_id: "board-power-monitor",
            observed_at_us: at,
            event,
        }
    }

    #[test]
    fn profile_driven_power_state_machine_requires_declared_monitor() {
        assert!(matches!(
            PowerManager::<FakeMonitor<'_>>::new(PROFILE, None),
            Err(PowerManagerError::RequiredMonitorMissing)
        ));
        assert!(matches!(
            PowerManager::new(
                PowerManagementProfile {
                    profile_id: "software-only",
                    monitor: None,
                },
                Some(FakeMonitor { events: &[], next: 0 }),
            ),
            Err(PowerManagerError::UndeclaredMonitor)
        ));
    }

    #[test]
    fn power_fault_recovery_never_replays_stale_samples() {
        let events = [
            event(10, PowerEvent::BrownoutReset),
            event(20, PowerEvent::PowerRestored),
            event(30, PowerEvent::RecoveryCompleted),
            event(40, PowerEvent::RequiredMeasurementsRestored),
        ];
        let mut manager = PowerManager::new(
            PROFILE,
            Some(FakeMonitor {
                events: &events,
                next: 0,
            }),
        )
        .unwrap();
        let mut samples = SimulatorBackend::<2>::new();
        samples
            .push_ppg(PpgSample {
                metadata: SampleMetadata {
                    timestamp: TimestampMicros(10),
                    sequence: SequenceNumber(1),
                    status: InputStatus::Valid,
                },
                channel_id: 0,
                led_slot_id: 0,
                raw_count: 42,
                configuration_id: 1,
            })
            .unwrap();

        let brownout = manager.poll(BOUNDS).unwrap().unwrap();
        assert_eq!(brownout.current, PowerState::BrownoutReset);
        assert!(brownout
            .actions
            .contains(PowerAction::MarkPreviousSessionInterrupted));
        assert!(brownout
            .actions
            .contains(PowerAction::InvalidateRequiredMeasurements));
        if brownout
            .actions
            .contains(PowerAction::InvalidateRequiredMeasurements)
        {
            samples.set_optical_status(InputStatus::TransportFault);
        }
        assert_eq!(
            samples.read(),
            SampleRead::Unavailable(InputStatus::TransportFault)
        );
        assert!(manager.session_interrupted());

        let restored = manager.poll(BOUNDS).unwrap().unwrap();
        assert_eq!(restored.current, PowerState::RecoveryRequired);
        assert!(restored.actions.contains(PowerAction::StartNewSession));

        let recovered = manager.poll(BOUNDS).unwrap().unwrap();
        assert_eq!(recovered.current, PowerState::MeasurementUnavailable);
        assert_ne!(manager.state(), PowerState::Normal);

        let fresh_measurements = manager.poll(BOUNDS).unwrap().unwrap();
        assert_eq!(fresh_measurements.current, PowerState::Normal);
        assert_eq!(manager.state(), PowerState::Normal);
        samples.set_optical_status(InputStatus::Valid);
        samples
            .push_ppg(PpgSample {
                metadata: SampleMetadata {
                    timestamp: TimestampMicros(20),
                    sequence: SequenceNumber(2),
                    status: InputStatus::Valid,
                },
                channel_id: 0,
                led_slot_id: 0,
                raw_count: 84,
                configuration_id: 1,
            })
            .unwrap();
        match samples.read() {
            SampleRead::Sample(sample) => assert_eq!(sample.metadata.sequence, SequenceNumber(2)),
            other => panic!("expected only the fresh sample after recovery, got {other:?}"),
        }
    }

    #[test]
    fn stale_monitor_events_are_rejected_without_advancing_lifecycle() {
        let events = [
            event(10, PowerEvent::PowerFailWarning),
            event(10, PowerEvent::PowerRestored),
        ];
        let mut manager = PowerManager::new(
            PROFILE,
            Some(FakeMonitor {
                events: &events,
                next: 0,
            }),
        )
        .unwrap();
        assert_eq!(manager.poll(BOUNDS).unwrap().unwrap().current, PowerState::PowerFailWarning);
        assert_eq!(
            manager.poll(BOUNDS),
            Err(PowerManagerError::NonMonotonicTimestamp)
        );
        assert_eq!(manager.state(), PowerState::PowerFailWarning);
    }

    #[test]
    fn wrong_monitor_identity_and_unsupported_events_fail_closed() {
        let wrong_source = [PowerMonitorEvent {
            source_id: "other-monitor",
            observed_at_us: 1,
            event: PowerEvent::PowerFailWarning,
        }];
        let mut manager = PowerManager::new(
            PROFILE,
            Some(FakeMonitor {
                events: &wrong_source,
                next: 0,
            }),
        )
        .unwrap();
        assert_eq!(
            manager.poll(BOUNDS),
            Err(PowerManagerError::MonitorIdentityMismatch)
        );

        let unauthorized = [event(1, PowerEvent::EnergyWarning)];
        let mut manager = PowerManager::new(
            PROFILE,
            Some(FakeMonitor {
                events: &unauthorized,
                next: 0,
            }),
        )
        .unwrap();
        assert_eq!(
            manager.poll(BOUNDS),
            Err(PowerManagerError::UnsupportedEvent)
        );
        assert_eq!(manager.state(), PowerState::MeasurementUnavailable);
    }

    #[test]
    fn no_monitor_profile_does_not_invent_power_events() {
        let mut manager = PowerManager::<FakeMonitor>::new(
            PowerManagementProfile {
                profile_id: "software-only",
                monitor: None,
            },
            None,
        )
        .unwrap();
        assert_eq!(manager.poll(BOUNDS), Ok(None));
        assert_eq!(manager.state(), PowerState::MeasurementUnavailable);
    }
}
