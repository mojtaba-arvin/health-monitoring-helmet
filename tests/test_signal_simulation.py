import unittest
from dataclasses import fields

from sim.signals import (
    InputStatus,
    SignalFaultInjection,
    SignalScenario,
    SignalScenarioConfig,
    SignalScenarioFrame,
    simulate_signal_scenarios,
)


class SignalScenarioTests(unittest.TestCase):
    def test_seeded_signal_scenarios_replay_exactly(self):
        config = SignalScenarioConfig(seed=41, frame_count=12, timestamp_step_us=250)
        first = simulate_signal_scenarios(config)
        replay = simulate_signal_scenarios(config)
        different_seed = simulate_signal_scenarios(
            SignalScenarioConfig(seed=42, frame_count=12, timestamp_step_us=250)
        )
        self.assertEqual(first, replay)
        self.assertNotEqual(first, different_seed)
        self.assertEqual([frame.sequence for frame in first], list(range(12)))
        self.assertEqual([frame.timestamp_us for frame in first], [i * 250 for i in range(12)])

    def test_signal_scenarios_conform_to_raw_hal_contract(self):
        frames = simulate_signal_scenarios(
            SignalScenarioConfig(
                seed=7,
                frame_count=3,
                timestamp_step_us=100,
                configuration_id=9,
                channel_id=2,
                led_slot_id=1,
            )
        )
        ppg = frames[0].ppg.sample
        imu = frames[0].imu.sample
        self.assertIsNotNone(ppg)
        self.assertIsNotNone(imu)
        self.assertEqual(ppg.metadata.sequence, 0)
        self.assertEqual(ppg.metadata.timestamp_us, 0)
        self.assertEqual(ppg.channel_id, 2)
        self.assertEqual(ppg.led_slot_id, 1)
        self.assertGreaterEqual(ppg.raw_count, 0)
        self.assertLessEqual(ppg.raw_count, 0xFFFFFFFF)
        self.assertEqual(ppg.configuration_id, 9)
        self.assertEqual(len(imu.acceleration_counts), 3)
        self.assertEqual(len(imu.angular_rate_counts), 3)
        self.assertTrue(all(-32768 <= value <= 32767 for value in imu.acceleration_counts))
        self.assertTrue(all(-32768 <= value <= 32767 for value in imu.angular_rate_counts))
        self.assertEqual(imu.configuration_id, 9)
        self.assertEqual(ppg.metadata.status, InputStatus.VALID)
        self.assertEqual(imu.metadata.status, InputStatus.VALID)
        self.assertEqual(frames[0].truth.seed, 7)
        self.assertEqual(frames[0].truth.scenario_version, 1)
        self.assertEqual(frames[0].truth.timestamp_step_us, 100)
        self.assertEqual(frames[0].truth.configuration_id, 9)
        self.assertEqual(frames[0].truth.channel_id, 2)
        self.assertEqual(frames[0].truth.led_slot_id, 1)
        self.assertEqual(frames[0].truth.optical_noise_counts, 1_000)

    def test_motion_artifact_and_baseline_drift_are_deterministic_truth_labels(self):
        baseline = simulate_signal_scenarios(
            SignalScenarioConfig(seed=5, frame_count=8, timestamp_step_us=10)
        )
        motion = simulate_signal_scenarios(
            SignalScenarioConfig(
                seed=5,
                frame_count=8,
                timestamp_step_us=10,
                scenario=SignalScenario.MOTION_ARTIFACT,
            )
        )
        drift = simulate_signal_scenarios(
            SignalScenarioConfig(
                seed=5,
                frame_count=8,
                timestamp_step_us=10,
                scenario=SignalScenario.BASELINE_DRIFT,
            )
        )
        self.assertNotEqual(
            [frame.ppg.sample.raw_count for frame in baseline],
            [frame.ppg.sample.raw_count for frame in motion],
        )
        self.assertNotEqual(
            [frame.ppg.sample.raw_count for frame in baseline],
            [frame.ppg.sample.raw_count for frame in drift],
        )
        self.assertTrue(all(frame.truth.motion_artifact_active for frame in motion))
        self.assertTrue(all(frame.truth.baseline_drift_active for frame in drift))
        self.assertFalse(any(frame.truth.motion_artifact_active for frame in baseline))
        self.assertFalse(any(frame.truth.baseline_drift_active for frame in baseline))
        self.assertFalse(hasattr(motion[0].truth, "prediction"))
        self.assertFalse(hasattr(motion[0].truth, "detector_output"))

    def test_fault_matrix_is_fail_visible_and_channel_independent(self):
        statuses = (
            InputStatus.MISSING,
            InputStatus.STALE,
            InputStatus.SATURATED,
            InputStatus.INVALID,
            InputStatus.TRANSPORT_FAULT,
            InputStatus.DEVICE_FAULT,
            InputStatus.FIFO_OVERRUN,
            InputStatus.FAULT,
        )
        for status in statuses:
            with self.subTest(status=status):
                clean = simulate_signal_scenarios(
                    SignalScenarioConfig(seed=19, frame_count=4, timestamp_step_us=10)
                )
                faulted = simulate_signal_scenarios(
                    SignalScenarioConfig(
                        seed=19,
                        frame_count=4,
                        timestamp_step_us=10,
                        faults=(SignalFaultInjection("ppg", 2, status),),
                    )
                )
                self.assertEqual(faulted[2].imu, clean[2].imu)
                if status in {
                    InputStatus.MISSING,
                    InputStatus.FAULT,
                    InputStatus.TRANSPORT_FAULT,
                    InputStatus.DEVICE_FAULT,
                }:
                    self.assertIsNone(faulted[2].ppg.sample)
                    self.assertEqual(faulted[2].ppg.unavailable_status, status)
                else:
                    self.assertIsNotNone(faulted[2].ppg.sample)
                    self.assertEqual(faulted[2].ppg.sample.metadata.status, status)
                if status is InputStatus.SATURATED:
                    self.assertEqual(faulted[2].ppg.sample.raw_count, 0xFFFFFFFF)

        imu_fault = simulate_signal_scenarios(
            SignalScenarioConfig(
                seed=19,
                frame_count=4,
                timestamp_step_us=10,
                faults=(SignalFaultInjection("imu", 1, InputStatus.STALE),),
            )
        )
        clean = simulate_signal_scenarios(
            SignalScenarioConfig(seed=19, frame_count=4, timestamp_step_us=10)
        )
        self.assertEqual(imu_fault[1].ppg, clean[1].ppg)
        self.assertEqual(imu_fault[1].imu.sample.metadata.status, InputStatus.STALE)

    def test_scenario_parameters_are_bounded_and_validated(self):
        invalid = (
            {"seed": -1, "frame_count": 1, "timestamp_step_us": 1},
            {"seed": 1, "frame_count": 0, "timestamp_step_us": 1},
            {"seed": 1, "frame_count": 4097, "timestamp_step_us": 1},
            {"seed": 1, "frame_count": 1, "timestamp_step_us": 0},
            {"seed": 1, "frame_count": 1, "timestamp_step_us": 1, "optical_noise_counts": -1},
            {"seed": 1, "frame_count": 1, "timestamp_step_us": 1, "imu_noise_counts": 1001},
            {"seed": 1, "frame_count": 1, "timestamp_step_us": 1, "scenario": "unknown"},
        )
        for values in invalid:
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    SignalScenarioConfig(**values)
        with self.assertRaises(ValueError):
            SignalScenarioConfig(
                seed=1,
                frame_count=2,
                timestamp_step_us=1,
                faults=(SignalFaultInjection("ppg", 2, InputStatus.STALE),),
            )

    def test_simulator_exposes_no_physiological_or_safety_claim_fields(self):
        forbidden = {
            "heart_rate",
            "spo2",
            "fall_confirmed",
            "impact_severity",
            "risk_score",
            "diagnosis",
            "safety_state",
        }
        exposed = {
            field.name
            for record in (
                SignalScenarioConfig,
                SignalScenarioFrame,
                type(simulate_signal_scenarios(
                    SignalScenarioConfig(seed=1, frame_count=1, timestamp_step_us=1)
                )[0].truth),
            )
            for field in fields(record)
        }
        self.assertTrue(forbidden.isdisjoint(exposed))


if __name__ == "__main__":
    unittest.main()
