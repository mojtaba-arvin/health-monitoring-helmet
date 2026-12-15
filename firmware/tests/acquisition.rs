#![allow(clippy::module_inception)]

#[path = "../src/acquisition/mod.rs"]
mod acquisition;

use acquisition::{
    AcquisitionEngine, AcquisitionError, AcquisitionSample, CompletionSource, SensorRole,
    SensorSchedule,
};
use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
use helmet_hal::peripherals::timebase::{ClockDomain, TimebaseError};
use helmet_hal::{ImuSample, PpgSample, SampleMetadata};

fn clock(anchor_us: u64) -> ClockDomain {
    ClockDomain::new(1_000_000, 0, anchor_us).expect("valid test clock")
}

fn metadata(timestamp_us: u64, sequence: u64) -> SampleMetadata {
    SampleMetadata {
        timestamp: TimestampMicros(timestamp_us),
        sequence: SequenceNumber(sequence),
        status: InputStatus::Valid,
    }
}

fn ppg_with_status(
    configuration_id: u32,
    timestamp_us: u64,
    sequence: u64,
    status: InputStatus,
) -> AcquisitionSample {
    AcquisitionSample::Ppg(PpgSample {
        metadata: SampleMetadata {
            timestamp: TimestampMicros(timestamp_us),
            sequence: SequenceNumber(sequence),
            status,
        },
        channel_id: 1,
        led_slot_id: 2,
        raw_count: 42_000,
        configuration_id,
    })
}

fn ppg_at(configuration_id: u32, timestamp_us: u64, sequence: u64) -> AcquisitionSample {
    ppg_with_status(configuration_id, timestamp_us, sequence, InputStatus::Valid)
}

fn ppg(configuration_id: u32) -> AcquisitionSample {
    ppg_at(configuration_id, 100, 7)
}

fn imu(configuration_id: u32) -> AcquisitionSample {
    AcquisitionSample::Imu(ImuSample {
        metadata: metadata(200, 9),
        acceleration_counts: [1, -2, 3],
        angular_rate_counts: [4, -5, 6],
        configuration_id,
    })
}

#[test]
fn test_multi_instance_sensor_acquisition() {
    let mut engine = AcquisitionEngine::<2, 2>::new();
    engine
        .add_sensor(
            SensorSchedule::new(11, SensorRole::Ppg, 10, 101, 10, clock(0)).unwrap(),
        )
        .unwrap();
    engine
        .add_sensor(
            SensorSchedule::new(22, SensorRole::Imu, 20, 202, 20, clock(0)).unwrap(),
        )
        .unwrap();

    let due = engine.due(20).unwrap();
    let ppg_due = due[0].unwrap();
    let imu_due = due[1].unwrap();
    assert_eq!(ppg_due.skipped_periods, 1);
    assert_eq!(ppg_due.scheduled_at_us, 20);
    assert_eq!(imu_due.skipped_periods, 0);
    assert_eq!(imu_due.scheduled_at_us, 20);

    engine
        .complete(ppg_due, 100, CompletionSource::Interrupt, ppg(101))
        .unwrap();
    engine
        .complete(imu_due, 200, CompletionSource::Dma, imu(202))
        .unwrap();

    let first = engine.pop().unwrap();
    let second = engine.pop().unwrap();
    assert_eq!(first.instance_id, 11);
    assert_eq!(first.acquisition_sequence, 1);
    assert_eq!(first.completion_source, CompletionSource::Interrupt);
    assert_eq!(first.sample.metadata().sequence, SequenceNumber(7));
    assert_eq!(first.sample.configuration_id(), 101);
    assert_eq!(second.instance_id, 22);
    assert_eq!(second.acquisition_sequence, 1);
    assert_eq!(second.completion_source, CompletionSource::Dma);
    assert_eq!(second.sample.metadata().sequence, SequenceNumber(9));
    assert_eq!(second.sample.configuration_id(), 202);
    assert_eq!(engine.stats(11).unwrap().missed_periods, 1);
    assert_eq!(engine.stats(22).unwrap().completed_samples, 1);
}

#[test]
fn test_acquisition_timebase_and_overflow() {
    let mut engine = AcquisitionEngine::<1, 1>::new();
    let overflowing_clock = ClockDomain::new(1_000_000, 0, u64::MAX).unwrap();
    engine
        .add_sensor(
            SensorSchedule::new(
                1,
                SensorRole::Ppg,
                10,
                7,
                0,
                overflowing_clock,
            )
            .unwrap(),
        )
        .unwrap();
    let due = engine.due(0).unwrap()[0].unwrap();
    assert_eq!(
        engine.complete(due, 1, CompletionSource::Polling, ppg(7)),
        Err(AcquisitionError::Timebase(
            TimebaseError::TimestampOverflow
        ))
    );
    assert_eq!(engine.queued(), 0);

    let mut overflow_schedule = AcquisitionEngine::<1, 1>::new();
    overflow_schedule
        .add_sensor(
            SensorSchedule::new(
                2,
                SensorRole::Ppg,
                10,
                7,
                u64::MAX - 5,
                clock(0),
            )
            .unwrap(),
        )
        .unwrap();
    assert_eq!(
        overflow_schedule.due(u64::MAX - 5),
        Err(AcquisitionError::CounterOverflow)
    );
}

#[test]
fn queue_backpressure_is_explicit_and_retryable() {
    let mut engine = AcquisitionEngine::<2, 1>::new();
    engine
        .add_sensor(SensorSchedule::new(1, SensorRole::Ppg, 10, 1, 0, clock(0)).unwrap())
        .unwrap();
    engine
        .add_sensor(SensorSchedule::new(2, SensorRole::Imu, 10, 2, 0, clock(0)).unwrap())
        .unwrap();
    let due = engine.due(0).unwrap();
    engine
        .complete(due[0].unwrap(), 10, CompletionSource::Polling, ppg(1))
        .unwrap();
    assert_eq!(
        engine.complete(
            due[1].unwrap(),
            20,
            CompletionSource::Dma,
            imu(2)
        ),
        Err(AcquisitionError::QueueFull)
    );
    assert_eq!(engine.stats(2).unwrap().backpressure_events, 1);
    assert_eq!(engine.pop().unwrap().instance_id, 1);
    engine
        .complete(due[1].unwrap(), 20, CompletionSource::Dma, imu(2))
        .unwrap();
    assert_eq!(engine.pop().unwrap().instance_id, 2);
}

#[test]
fn missed_slots_shutdown_and_recovery_are_observable() {
    let mut engine = AcquisitionEngine::<1, 2>::new();
    engine
        .add_sensor(SensorSchedule::new(1, SensorRole::Ppg, 10, 1, 10, clock(0)).unwrap())
        .unwrap();
    let late = engine.due(35).unwrap()[0].unwrap();
    assert_eq!(late.skipped_periods, 2);
    engine.mark_missed(late).unwrap();
    assert_eq!(engine.stats(1).unwrap().missed_periods, 3);

    let due = engine.due(40).unwrap()[0].unwrap();
    engine
        .complete(due, 100, CompletionSource::Polling, ppg(1))
        .unwrap();
    assert_eq!(engine.queued(), 1);
    assert_eq!(engine.shutdown(), 1);
    assert!(!engine.is_running());
    assert_eq!(engine.due(50), Err(AcquisitionError::EngineStopped));

    assert_eq!(engine.recover(1_000), Ok(0));
    engine
        .recover_sensor(1, 1_000, clock(1_000))
        .unwrap();
    assert!(engine.is_running());
    assert_eq!(engine.due(1_009).unwrap()[0], None);
    assert_eq!(engine.due(1_010).unwrap()[0].unwrap().scheduled_at_us, 1_010);
}

#[test]
fn device_timestamp_regression_is_rejected_and_explicit_recovery_reanchors() {
    let mut engine = AcquisitionEngine::<1, 2>::new();
    engine
        .add_sensor(SensorSchedule::new(1, SensorRole::Ppg, 10, 1, 0, clock(0)).unwrap())
        .unwrap();

    let first_due = engine.due(0).unwrap()[0].unwrap();
    engine
        .complete(
            first_due,
            100,
            CompletionSource::Polling,
            ppg_at(1, 100, 1),
        )
        .unwrap();

    let regressed_due = engine.due(10).unwrap()[0].unwrap();
    assert_eq!(
        engine.complete(
            regressed_due,
            200,
            CompletionSource::Polling,
            ppg_at(1, 99, 2),
        ),
        Err(AcquisitionError::NonMonotonicDeviceTimestamp)
    );
    engine.mark_missed(regressed_due).unwrap();

    engine.stop_sensor(1).unwrap();
    engine.recover_sensor(1, 20, clock(1_000)).unwrap();
    let recovered_due = engine.due(30).unwrap()[0].unwrap();
    engine
        .complete(
            recovered_due,
            1,
            CompletionSource::Interrupt,
            ppg_at(1, 1, 3),
        )
        .unwrap();

    let stats = engine.stats(1).unwrap();
    assert_eq!(stats.last_sequence, 2);
    assert_eq!(stats.last_completed_us, Some(1_001));
    assert_eq!(stats.last_device_timestamp_us, Some(1));
}

#[test]
fn profile_schedule_validation_and_duplicate_instances_fail_closed() {
    assert_eq!(
        SensorSchedule::new(0, SensorRole::Ppg, 10, 1, 0, clock(0)),
        Err(AcquisitionError::InvalidInstanceId)
    );
    assert_eq!(
        SensorSchedule::new(1, SensorRole::Ppg, 0, 1, 0, clock(0)),
        Err(AcquisitionError::InvalidPeriod)
    );

    let mut engine = AcquisitionEngine::<1, 1>::new();
    let schedule = SensorSchedule::new(1, SensorRole::Ppg, 10, 1, 0, clock(0)).unwrap();
    engine.add_sensor(schedule).unwrap();
    assert_eq!(
        engine.add_sensor(schedule),
        Err(AcquisitionError::DuplicateInstance)
    );
    assert_eq!(
        engine.add_sensor(
            SensorSchedule::new(2, SensorRole::Imu, 10, 2, 0, clock(0)).unwrap()
        ),
        Err(AcquisitionError::SensorCapacityFull)
    );
}

#[test]
fn scheduler_period_table_preserves_deadlines_without_catch_up_bursts() {
    for (instance_id, period_us, late_periods) in [
        (1, 1, 0),
        (2, 2, 1),
        (3, 5, 2),
        (4, 10, 7),
        (5, 100, 3),
        (6, 1_000, 4),
    ] {
        let mut engine = AcquisitionEngine::<1, 1>::new();
        engine
            .add_sensor(
                SensorSchedule::new(
                    instance_id,
                    SensorRole::Ppg,
                    period_us,
                    1,
                    period_us,
                    clock(0),
                )
                .unwrap(),
            )
            .unwrap();
        let now_us = period_us * (late_periods + 1) + period_us / 2;
        let due = engine.due(now_us).unwrap()[0].unwrap();
        assert_eq!(due.skipped_periods, late_periods);
        assert_eq!(due.scheduled_at_us, period_us * (late_periods + 1));
        assert!(due.scheduled_at_us <= now_us);
        assert_eq!(engine.due(now_us).unwrap()[0], None);
        assert_eq!(engine.stats(instance_id).unwrap().missed_periods, late_periods);
    }
}

#[test]
fn simulator_device_faults_are_never_queued_as_valid_samples() {
    let mut engine = AcquisitionEngine::<1, 1>::new();
    engine
        .add_sensor(SensorSchedule::new(1, SensorRole::Ppg, 10, 1, 0, clock(0)).unwrap())
        .unwrap();

    let device_fault_due = engine.due(0).unwrap()[0].unwrap();
    assert_eq!(
        engine.complete(
            device_fault_due,
            1,
            CompletionSource::Interrupt,
            ppg_with_status(1, 1, 1, InputStatus::DeviceFault),
        ),
        Err(AcquisitionError::SampleNotUsable(InputStatus::DeviceFault))
    );
    engine.mark_missed(device_fault_due).unwrap();

    let fifo_fault_due = engine.due(10).unwrap()[0].unwrap();
    assert_eq!(
        engine.complete(
            fifo_fault_due,
            2,
            CompletionSource::Dma,
            ppg_with_status(1, 2, 2, InputStatus::FifoOverrun),
        ),
        Err(AcquisitionError::SampleNotUsable(InputStatus::FifoOverrun))
    );
    engine.mark_missed(fifo_fault_due).unwrap();

    assert_eq!(engine.queued(), 0);
    assert_eq!(engine.stats(1).unwrap().completed_samples, 0);
    assert_eq!(engine.stats(1).unwrap().missed_periods, 2);
}
