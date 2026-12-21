import dataclasses
import unittest

from sim.physiology.imu import (
    FallPhase,
    FallTrajectoryConfig,
    MotionState,
    MotionStateSegment,
)
from sim.signals.model import ImuSample, InputStatus
from sim.signals.imu_motion import ImuFaultInjection, ImuMotionConfig, generate_imu_motion


def make_config(**overrides):
    values = {
        "seed": 90210,
        "frame_count": 40,
        "timestamp_step_us": 10_000,
    }
    values.update(overrides)
    return ImuMotionConfig(**values)


def sample_at(result, sequence):
    return result.frames[sequence].estimator_input.sample


class ImuMotionSimulationTests(unittest.TestCase):
    def test_each_declared_motion_state_has_reproducible_bounded_imu_trajectory(self):
        segments = (
            MotionStateSegment(0, 6, MotionState.STANDING),
            MotionStateSegment(6, 12, MotionState.WALKING),
            MotionStateSegment(12, 18, MotionState.RUNNING),
            MotionStateSegment(18, 24, MotionState.SITTING),
            MotionStateSegment(24, 30, MotionState.LYING),
            MotionStateSegment(30, 40, MotionState.FALL),
        )
        fall = FallTrajectoryConfig(
            freefall_start_sequence=32,
            freefall_end_sequence=34,
            impact_end_sequence=35,
        )
        config = make_config(frame_count=40, state_segments=segments, fall_trajectory=fall)
        first, second = generate_imu_motion(config), generate_imu_motion(config)
        self.assertEqual(first, second)
        self.assertEqual(
            [frame.ground_truth.motion_state for frame in first.frames],
            [MotionState.STANDING] * 6
            + [MotionState.WALKING] * 6
            + [MotionState.RUNNING] * 6
            + [MotionState.SITTING] * 6
            + [MotionState.LYING] * 6
            + [MotionState.FALL] * 10,
        )
        for frame in first.frames:
            self.assertIsInstance(frame.estimator_input.sample, ImuSample)
            for value in frame.estimator_input.sample.acceleration_counts + frame.estimator_input.sample.angular_rate_counts:
                self.assertGreaterEqual(value, -32768)
                self.assertLessEqual(value, 32767)

    def test_fall_scenario_models_freefall_impact_stillness_and_optional_weak_motion(self):
        fall = FallTrajectoryConfig(
            freefall_start_sequence=2,
            freefall_end_sequence=4,
            impact_end_sequence=5,
            weak_motion_enabled=True,
            weak_motion_start_sequence=8,
            weak_motion_end_sequence=12,
            weak_motion_acceleration_amplitude_counts=(500, 300, 700),
            weak_motion_angular_rate_amplitude_counts=(250, 150, 350),
        )
        result = generate_imu_motion(make_config(frame_count=16, motion_state=MotionState.FALL, fall_trajectory=fall))
        phases = [frame.ground_truth.fall_phase for frame in result.frames]
        self.assertEqual(phases[0], FallPhase.PRE_EVENT)
        self.assertEqual(phases[2], FallPhase.FREEFALL)
        self.assertEqual(phases[4], FallPhase.IMPACT)
        self.assertEqual(phases[6], FallPhase.STILLNESS)
        self.assertEqual(phases[9], FallPhase.WEAK_MOTION)
        self.assertEqual(phases[13], FallPhase.STILLNESS)
        rest = sample_at(result, 1).acceleration_counts
        freefall = sample_at(result, 2).acceleration_counts
        impact = sample_at(result, 4).acceleration_counts
        self.assertLess(sum(abs(x) for x in freefall), sum(abs(x) for x in rest))
        self.assertGreater(sum(abs(x) for x in impact), sum(abs(x) for x in rest))
        self.assertNotEqual(sample_at(result, 8).acceleration_counts, sample_at(result, 9).acceleration_counts)

    def test_imu_bias_noise_drift_and_saturation_are_seeded_and_configurable(self):
        baseline = generate_imu_motion(make_config())
        biased = generate_imu_motion(make_config(acceleration_bias_counts=(100, -50, 20)))
        noisy_config = make_config(acceleration_noise_stddev_counts=20.0, angular_rate_noise_stddev_counts=10.0)
        noisy_first, noisy_second = generate_imu_motion(noisy_config), generate_imu_motion(noisy_config)
        drifted = generate_imu_motion(make_config(acceleration_drift_counts_per_frame=(2, 0, 0)))
        saturated = generate_imu_motion(make_config(saturation_sequences=(3,)))
        self.assertEqual(noisy_first, noisy_second)
        self.assertNotEqual(sample_at(baseline, 10).acceleration_counts, sample_at(biased, 10).acceleration_counts)
        self.assertNotEqual(sample_at(baseline, 10).acceleration_counts, sample_at(noisy_first, 10).acceleration_counts)
        self.assertEqual(sample_at(drifted, 0).acceleration_counts, sample_at(baseline, 0).acceleration_counts)
        self.assertNotEqual(sample_at(drifted, 20).acceleration_counts, sample_at(baseline, 20).acceleration_counts)
        self.assertEqual(sample_at(saturated, 3).metadata.status, InputStatus.SATURATED)
        self.assertEqual(sample_at(saturated, 3).acceleration_counts, (32767, 32767, 32767))

    def test_missing_stale_and_transport_faults_remain_explicit(self):
        result = generate_imu_motion(make_config(
            faults=(
                ImuFaultInjection(2, InputStatus.MISSING),
                ImuFaultInjection(3, InputStatus.STALE),
                ImuFaultInjection(4, InputStatus.TRANSPORT_FAULT),
            ),
        ))
        self.assertIsNone(result.frames[2].estimator_input.sample)
        self.assertEqual(result.frames[2].estimator_input.unavailable_status, InputStatus.MISSING)
        self.assertEqual(sample_at(result, 3).metadata.status, InputStatus.STALE)
        self.assertIsNone(result.frames[4].estimator_input.sample)
        self.assertEqual(result.frames[4].estimator_input.unavailable_status, InputStatus.TRANSPORT_FAULT)

    def test_ground_truth_labels_are_independent_of_fall_detector_output(self):
        fall = FallTrajectoryConfig(2, 4, 5)
        result = generate_imu_motion(make_config(frame_count=10, motion_state=MotionState.FALL, fall_trajectory=fall))
        frame = result.frames[2]
        self.assertEqual(frame.ground_truth.motion_state, MotionState.FALL)
        self.assertEqual(frame.ground_truth.fall_phase, FallPhase.FREEFALL)
        self.assertFalse(hasattr(frame.estimator_input, "ground_truth"))
        self.assertFalse(hasattr(frame.estimator_input, "fall_detected"))
        self.assertFalse(hasattr(result, "detector_output"))

    def test_imu_samples_conform_to_existing_hal_units_time_sequence_and_quality_contract(self):
        config = make_config(frame_count=8, timestamp_step_us=8_000, configuration_id=7)
        result = generate_imu_motion(config)
        for sequence, frame in enumerate(result.frames):
            sample = frame.estimator_input.sample
            self.assertIsInstance(sample, ImuSample)
            self.assertEqual(sample.metadata.timestamp_us, sequence * config.timestamp_step_us)
            self.assertEqual(sample.metadata.sequence, sequence)
            self.assertEqual(sample.metadata.status, InputStatus.VALID)
            self.assertEqual(sample.configuration_id, config.configuration_id)
            self.assertEqual(len(sample.acceleration_counts), 3)
            self.assertEqual(len(sample.angular_rate_counts), 3)
            self.assertTrue(all(type(value) is int for value in sample.acceleration_counts + sample.angular_rate_counts))

    def test_no_unapproved_impact_threshold_or_confirmed_fall_claim_is_emitted(self):
        fall = FallTrajectoryConfig(2, 4, 5)
        result = generate_imu_motion(make_config(frame_count=10, motion_state=MotionState.FALL, fall_trajectory=fall))
        for obj in (result, result.frames[2].ground_truth, fall):
            for forbidden in ("impact_threshold_counts", "confirmed_fall", "fall_detected", "severity", "risk_score"):
                self.assertFalse(hasattr(obj, forbidden))
        self.assertEqual(result.frames[2].ground_truth.fall_phase, FallPhase.FREEFALL)

    def test_motion_state_segments_and_fixture_frequencies_are_validated(self):
        with self.assertRaises(ValueError):
            make_config(timestamp_step_us=1_000_000)
        with self.assertRaises(ValueError):
            make_config(
                frame_count=20,
                state_segments=(
                    MotionStateSegment(0, 8, MotionState.STANDING),
                    MotionStateSegment(9, 20, MotionState.WALKING),
                ),
            )

    def test_simulated_imu_scenarios_cannot_upgrade_physical_hil_or_safety_evidence(self):
        result = generate_imu_motion(make_config())
        self.assertEqual(result.evidence_scope, "SOFTWARE_SIMULATION_ONLY")
        with self.assertRaises(ValueError):
            dataclasses.replace(result, evidence_scope="PHYSICAL_HIL_PASSED")
        for forbidden in ("physical_hil_passed", "safety_validated", "clinical_validated"):
            self.assertFalse(hasattr(result, forbidden))

    def test_all_hal_quality_states_preserve_sample_availability_semantics(self):
        statuses = (
            InputStatus.FAULT,
            InputStatus.MISSING,
            InputStatus.STALE,
            InputStatus.INVALID,
            InputStatus.TRANSPORT_FAULT,
            InputStatus.DEVICE_FAULT,
            InputStatus.FIFO_OVERRUN,
        )
        faults = tuple(
            ImuFaultInjection(sequence + 1, status)
            for sequence, status in enumerate(statuses)
        )
        baseline = generate_imu_motion(make_config(frame_count=10))
        result = generate_imu_motion(make_config(frame_count=10, faults=faults))
        unavailable = {
            InputStatus.FAULT,
            InputStatus.MISSING,
            InputStatus.TRANSPORT_FAULT,
            InputStatus.DEVICE_FAULT,
        }
        for sequence, status in enumerate(statuses, start=1):
            read = result.frames[sequence].estimator_input
            if status in unavailable:
                self.assertIsNone(read.sample)
                self.assertEqual(read.unavailable_status, status)
            else:
                self.assertIsNotNone(read.sample)
                self.assertEqual(read.sample.metadata.status, status)
                self.assertIsNone(read.unavailable_status)
            self.assertEqual(
                result.frames[sequence].ground_truth.motion_state,
                baseline.frames[sequence].ground_truth.motion_state,
            )
        self.assertEqual(result.frames[0], baseline.frames[0])
        self.assertEqual(result.frames[9], baseline.frames[9])

