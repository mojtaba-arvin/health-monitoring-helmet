//! Host-side tests for the reusable HIL conformance contract.
//! These tests do not claim physical hardware bring-up or acceptance.

use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
use helmet_hal::{
    ImuPort, ImuSample, PpgPort, PpgSample, SampleMetadata, SampleRead, SimulatorBackend,
};
use helmet_hil_conformance::{
    check_imu_fault, check_imu_ready, check_imu_stream, check_ppg_fault, check_ppg_ready,
    check_ppg_stream, ConformanceError,
};

fn ppg(sequence: u64, timestamp: u64, status: InputStatus) -> PpgSample {
    PpgSample {
        metadata: SampleMetadata {
            timestamp: TimestampMicros(timestamp),
            sequence: SequenceNumber(sequence),
            status,
        },
        channel_id: 0,
        led_slot_id: 1,
        raw_count: 0x1234,
        configuration_id: 0x55,
    }
}

fn imu(sequence: u64, timestamp: u64, status: InputStatus) -> ImuSample {
    ImuSample {
        metadata: SampleMetadata {
            timestamp: TimestampMicros(timestamp),
            sequence: SequenceNumber(sequence),
            status,
        },
        acceleration_counts: [11, -12, 13],
        angular_rate_counts: [-21, 22, -23],
        configuration_id: 0x66,
    }
}

/// Checks document structure only; this is not physical bring-up acceptance.
#[test]
fn test_hil_checklist_complete() {
    let checklist = include_str!("../bring-up-checklist.md");
    for required in [
        "Authorization and identity",
        "Visual, electrical and power inspection",
        "MCU startup and firmware identity",
        "Sensor communication and typed contract",
        "Timestamp, sequence and queue behavior",
        "Driver conformance harness",
        "Link, fault and resilience checks",
        "Recording and closeout",
        "Evidence class",
        "M4 entry gate #78 is accepted",
        "M4 hardware research #79 is accepted",
        "ADR 0010",
        "candidate recommendation only",
        "UNVERIFIED",
        "NOT RUN",
    ] {
        assert!(
            checklist.contains(required),
            "missing checklist section: {required}"
        );
    }
    assert!(checklist.contains("No exact physical board"));
    assert!(!checklist.contains("explicit owner approval"));
}

/// Self-tests the generic checks against the HAL simulator, not a physical driver.
#[test]
fn test_driver_conformance() {
    let mut simulator = SimulatorBackend::<4>::new();
    assert_eq!(simulator.push_ppg(ppg(1, 100, InputStatus::Valid)), Ok(()));
    assert_eq!(simulator.push_ppg(ppg(2, 200, InputStatus::Valid)), Ok(()));
    assert_eq!(simulator.push_imu(imu(1, 110, InputStatus::Valid)), Ok(()));
    assert_eq!(simulator.push_imu(imu(2, 210, InputStatus::Valid)), Ok(()));

    check_ppg_ready(&simulator).unwrap();
    check_imu_ready(&simulator).unwrap();
    check_ppg_stream(&mut simulator, 2).unwrap();
    check_imu_stream(&mut simulator, 2).unwrap();

    simulator.set_optical_status(InputStatus::TransportFault);
    assert_eq!(
        check_ppg_fault(&mut simulator, InputStatus::TransportFault),
        Ok(())
    );
    simulator.set_imu_status(InputStatus::FifoOverrun);
    assert_eq!(
        check_imu_fault(&mut simulator, InputStatus::FifoOverrun),
        Ok(())
    );
}

#[test]
fn rejects_non_monotonic_timestamps() {
    let mut simulator = SimulatorBackend::<2>::new();
    assert_eq!(simulator.push_ppg(ppg(1, 100, InputStatus::Valid)), Ok(()));
    assert_eq!(simulator.push_ppg(ppg(2, 100, InputStatus::Valid)), Ok(()));
    assert_eq!(
        check_ppg_stream(&mut simulator, 2),
        Err(ConformanceError::NonMonotonicTimestamp)
    );
}

#[test]
fn rejects_non_increasing_sequences() {
    let mut simulator = SimulatorBackend::<2>::new();
    assert_eq!(simulator.push_imu(imu(7, 100, InputStatus::Valid)), Ok(()));
    assert_eq!(simulator.push_imu(imu(7, 200, InputStatus::Valid)), Ok(()));
    assert_eq!(
        check_imu_stream(&mut simulator, 2),
        Err(ConformanceError::NonIncreasingSequence)
    );
}

#[test]
fn preserves_invalid_sample_status() {
    let mut simulator = SimulatorBackend::<1>::new();
    assert_eq!(
        simulator.push_ppg(ppg(1, 100, InputStatus::Saturated)),
        Ok(())
    );
    assert_eq!(
        check_ppg_stream(&mut simulator, 1),
        Err(ConformanceError::InvalidSample(InputStatus::Saturated))
    );
}

#[test]
fn readiness_fails_closed() {
    let mut simulator = SimulatorBackend::<1>::new();
    simulator.set_optical_status(InputStatus::DeviceFault);
    assert_eq!(
        check_ppg_ready(&simulator),
        Err(ConformanceError::PortNotReady(InputStatus::DeviceFault))
    );
    assert_eq!(
        check_ppg_fault(&mut simulator, InputStatus::Missing),
        Err(ConformanceError::FaultStatusMismatch {
            expected: InputStatus::Missing,
            actual: InputStatus::DeviceFault,
        })
    );
}

#[test]
fn empty_queue_is_not_a_zero_measurement() {
    let mut simulator = SimulatorBackend::<1>::new();
    assert_eq!(
        PpgPort::read(&mut simulator),
        SampleRead::Unavailable(InputStatus::Missing)
    );
    assert_eq!(
        ImuPort::read(&mut simulator),
        SampleRead::Unavailable(InputStatus::Missing)
    );
}

#[test]
fn typed_raw_fields_are_preserved_by_the_hal_port() {
    let mut simulator = SimulatorBackend::<1>::new();
    let optical = ppg(9, 900, InputStatus::Valid);
    let inertial = imu(10, 1000, InputStatus::Valid);
    simulator.push_ppg(optical).unwrap();
    simulator.push_imu(inertial).unwrap();
    assert_eq!(PpgPort::read(&mut simulator), SampleRead::Sample(optical));
    assert_eq!(ImuPort::read(&mut simulator), SampleRead::Sample(inertial));
}


#[test]
fn stream_exhaustion_fails_closed_for_both_sensor_ports() {
    let mut simulator = SimulatorBackend::<2>::new();
    assert_eq!(
        simulator.push_ppg(ppg(1, 100, InputStatus::Valid)),
        Ok(())
    );
    assert_eq!(
        simulator.push_imu(imu(1, 110, InputStatus::Valid)),
        Ok(())
    );

    assert_eq!(
        check_ppg_stream(&mut simulator, 2),
        Err(ConformanceError::SampleUnavailable(InputStatus::Missing))
    );
    assert_eq!(
        check_imu_stream(&mut simulator, 2),
        Err(ConformanceError::SampleUnavailable(InputStatus::Missing))
    );
}

#[test]
fn fault_recovery_never_replays_pre_fault_buffered_samples() {
    let mut simulator = SimulatorBackend::<2>::new();
    let optical = ppg(1, 100, InputStatus::Valid);
    let inertial = imu(1, 110, InputStatus::Valid);
    assert_eq!(simulator.push_ppg(optical), Ok(()));
    assert_eq!(simulator.push_imu(inertial), Ok(()));

    simulator.set_optical_status(InputStatus::TransportFault);
    simulator.set_imu_status(InputStatus::FifoOverrun);
    simulator.set_optical_status(InputStatus::Valid);
    simulator.set_imu_status(InputStatus::Valid);

    assert_eq!(
        PpgPort::read(&mut simulator),
        SampleRead::Unavailable(InputStatus::Missing)
    );
    assert_eq!(
        ImuPort::read(&mut simulator),
        SampleRead::Unavailable(InputStatus::Missing)
    );
}

#[test]
fn fault_checks_reject_a_usable_expected_status() {
    let mut simulator = SimulatorBackend::<1>::new();
    assert_eq!(
        check_ppg_fault(&mut simulator, InputStatus::Valid),
        Err(ConformanceError::ExpectedStatusWasUsable)
    );
    assert_eq!(
        check_imu_fault(&mut simulator, InputStatus::Valid),
        Err(ConformanceError::ExpectedStatusWasUsable)
    );
}
