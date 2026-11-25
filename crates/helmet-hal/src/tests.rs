use super::*;

// REQ: SYS-02
fn metadata(sequence: u64, status: InputStatus) -> SampleMetadata {
    SampleMetadata {
        timestamp: TimestampMicros(sequence * 10),
        sequence: SequenceNumber(sequence),
        status,
    }
}

fn ppg(sequence: u64, status: InputStatus) -> PpgSample {
    PpgSample {
        metadata: metadata(sequence, status),
        channel_id: 0,
        led_slot_id: 1,
        raw_count: 42,
        configuration_id: 7,
    }
}

fn imu(sequence: u64, status: InputStatus) -> ImuSample {
    ImuSample {
        metadata: metadata(sequence, status),
        acceleration_counts: [1, -2, 3],
        angular_rate_counts: [4, -5, 6],
        configuration_id: 9,
    }
}

#[test]
fn test_hal_conformance_tests() {
    let mut simulator = SimulatorBackend::<2>::new();
    assert_eq!(simulator.push_ppg(ppg(1, InputStatus::Valid)), Ok(()));
    assert_eq!(simulator.push_imu(imu(1, InputStatus::Valid)), Ok(()));

    match PpgPort::read(&mut simulator) {
        SampleRead::Sample(sample) => {
            assert_eq!(sample.metadata.sequence, SequenceNumber(1));
            assert_eq!(sample.raw_count, 42);
            assert_eq!(sample.configuration_id, 7);
        }
        SampleRead::Unavailable(status) => panic!("unexpected PPG status: {status:?}"),
    }

    match ImuPort::read(&mut simulator) {
        SampleRead::Sample(sample) => {
            assert_eq!(sample.metadata.sequence, SequenceNumber(1));
            assert_eq!(sample.acceleration_counts, [1, -2, 3]);
            assert_eq!(sample.angular_rate_counts, [4, -5, 6]);
        }
        SampleRead::Unavailable(status) => panic!("unexpected IMU status: {status:?}"),
    }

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
fn test_sensor_contract_validation() {
    let mut simulator = SimulatorBackend::<1>::new();

    assert_eq!(
        PpgPort::read(&mut simulator),
        SampleRead::Unavailable(InputStatus::Missing)
    );

    assert_eq!(simulator.push_ppg(ppg(1, InputStatus::Stale)), Ok(()));
    match PpgPort::read(&mut simulator) {
        SampleRead::Sample(sample) => assert_eq!(sample.metadata.status, InputStatus::Stale),
        SampleRead::Unavailable(status) => panic!("sample status was lost: {status:?}"),
    }

    assert_eq!(simulator.push_ppg(ppg(2, InputStatus::Valid)), Ok(()));
    assert_eq!(
        simulator.push_ppg(ppg(3, InputStatus::Valid)),
        Err(QueueError::Full)
    );

    simulator.set_optical_status(InputStatus::TransportFault);
    assert_eq!(
        PpgPort::read(&mut simulator),
        SampleRead::Unavailable(InputStatus::TransportFault)
    );
    simulator.set_optical_status(InputStatus::Valid);
    assert_eq!(
        PpgPort::read(&mut simulator),
        SampleRead::Unavailable(InputStatus::Missing)
    );

    simulator.set_imu_status(InputStatus::DeviceFault);
    assert_eq!(
        ImuPort::read(&mut simulator),
        SampleRead::Unavailable(InputStatus::DeviceFault)
    );
    assert_eq!(
        PpgPort::read(&mut simulator),
        SampleRead::Unavailable(InputStatus::Missing)
    );
}

#[test]
fn simulator_queues_never_overwrite_unread_samples() {
    let mut simulator = SimulatorBackend::<1>::new();
    assert_eq!(simulator.push_imu(imu(1, InputStatus::Valid)), Ok(()));
    assert_eq!(
        simulator.push_imu(imu(2, InputStatus::Valid)),
        Err(QueueError::Full)
    );
    match ImuPort::read(&mut simulator) {
        SampleRead::Sample(sample) => assert_eq!(sample.metadata.sequence, SequenceNumber(1)),
        SampleRead::Unavailable(status) => panic!("unexpected IMU status: {status:?}"),
    }
}
