use super::*;
use crate::InputStatus;

const INVALID_STATUSES: [InputStatus; 8] = [
    InputStatus::Fault,
    InputStatus::Missing,
    InputStatus::Stale,
    InputStatus::Saturated,
    InputStatus::Invalid,
    InputStatus::TransportFault,
    InputStatus::DeviceFault,
    InputStatus::FifoOverrun,
];

#[test]
fn test_alert_transition_table_tests() {
    let mut machine = AlertMachine::new();
    assert_eq!(machine.state(), AlertState::Clear);

    assert_eq!(machine.apply(AlertEvent::InformationRaised, None), Ok(()));
    assert_eq!(machine.state(), AlertState::Information);

    assert_eq!(
        machine.apply(
            AlertEvent::WarningDetected(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Warning);

    assert_eq!(
        machine.apply(
            AlertEvent::DangerDetected(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Danger);

    assert_eq!(
        machine.apply(AlertEvent::FaultDetected(SensorChannel::Imu), None),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Danger);

    assert_eq!(
        machine.apply(
            AlertEvent::DangerConditionCleared(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Danger);

    assert_eq!(
        machine.apply(AlertEvent::Acknowledged(SensorChannel::Optical), None),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Fault);

    assert_eq!(
        machine.apply(
            AlertEvent::FaultRecovered(SensorChannel::Imu),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Warning);

    assert_eq!(
        machine.apply(
            AlertEvent::WarningConditionCleared(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Information);

    assert_eq!(machine.apply(AlertEvent::InformationCleared, None), Ok(()));
    assert_eq!(machine.state(), AlertState::Clear);
}

#[test]
fn test_fault_precedence_tests() {
    let mut machine = AlertMachine::new();

    assert_eq!(
        machine.apply(
            AlertEvent::DangerDetected(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(
        machine.apply(AlertEvent::FaultDetected(SensorChannel::Optical), None),
        Ok(())
    );

    let snapshot = machine.snapshot();
    assert_eq!(snapshot.state, AlertState::Danger);
    assert!(snapshot.faults.optical);
    assert!(snapshot.danger_latched(SensorChannel::Optical));

    assert_eq!(
        machine.apply(
            AlertEvent::DangerConditionCleared(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Danger);

    assert_eq!(
        machine.apply(AlertEvent::Acknowledged(SensorChannel::Optical), None),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Fault);

    assert_eq!(
        machine.apply(
            AlertEvent::WarningDetected(SensorChannel::Imu),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Fault);

    assert_eq!(
        machine.apply(
            AlertEvent::WarningDetected(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Err(AlertError::ChannelFaulted(SensorChannel::Optical))
    );

    assert_eq!(
        machine.apply(
            AlertEvent::FaultRecovered(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Warning);
}

#[test]
fn test_hysteresis_property_tests() {
    let mut machine = AlertMachine::new();
    assert_eq!(
        machine.apply(
            AlertEvent::DangerDetected(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );

    let latched = machine.snapshot();
    for status in INVALID_STATUSES {
        assert_eq!(
            machine.apply(
                AlertEvent::DangerConditionCleared(SensorChannel::Optical),
                Some(status)
            ),
            Err(AlertError::InputFault(status))
        );
        assert_eq!(machine.snapshot(), latched);
    }

    assert_eq!(
        machine.apply(AlertEvent::Acknowledged(SensorChannel::Optical), None),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Danger);

    assert_eq!(
        machine.apply(
            AlertEvent::DangerConditionCleared(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );
    assert_eq!(machine.state(), AlertState::Clear);

    for status in INVALID_STATUSES {
        let before = machine.snapshot();
        assert_eq!(
            machine.apply(
                AlertEvent::WarningDetected(SensorChannel::Imu),
                Some(status)
            ),
            Err(AlertError::InputFault(status))
        );
        assert_eq!(machine.snapshot(), before);
    }
}

#[test]
fn invalid_samples_never_recover_faults_or_clear_warnings() {
    let mut machine = AlertMachine::new();
    assert_eq!(
        machine.apply(AlertEvent::FaultDetected(SensorChannel::Imu), None),
        Ok(())
    );
    assert_eq!(
        machine.apply(
            AlertEvent::WarningDetected(SensorChannel::Optical),
            Some(InputStatus::Valid)
        ),
        Ok(())
    );

    for status in INVALID_STATUSES {
        assert_eq!(
            machine.apply(
                AlertEvent::FaultRecovered(SensorChannel::Imu),
                Some(status)
            ),
            Err(AlertError::InputFault(status))
        );
        assert_eq!(
            machine.apply(
                AlertEvent::WarningConditionCleared(SensorChannel::Optical),
                Some(status)
            ),
            Err(AlertError::InputFault(status))
        );
    }
    assert_eq!(machine.state(), AlertState::Fault);
}
