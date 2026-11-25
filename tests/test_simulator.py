import unittest

from sim import FaultInjection, SimulationConfig, simulate


class SimulatorTests(unittest.TestCase):
    def test_seeded_simulation_replay(self):
        config = SimulationConfig(seed=17, frame_count=8, timestamp_step_us=250)
        first = simulate(config)
        replay = simulate(config)
        different_seed = simulate(
            SimulationConfig(seed=18, frame_count=8, timestamp_step_us=250)
        )

        self.assertEqual(first, replay)
        self.assertNotEqual(first, different_seed)
        self.assertEqual(
            [frame.timestamp_us for frame in first],
            [index * 250 for index in range(8)],
        )
        self.assertTrue(all(frame.optical.status == "valid" for frame in first))
        self.assertTrue(all(frame.imu.status == "valid" for frame in first))

    def test_sensor_fault_injection(self):
        baseline_config = SimulationConfig(seed=23, frame_count=6, timestamp_step_us=100)
        baseline = simulate(baseline_config)
        faulted = simulate(
            SimulationConfig(
                seed=23,
                frame_count=6,
                timestamp_step_us=100,
                faults=(
                    FaultInjection("optical", 2, "missing"),
                    FaultInjection("imu", 3, "stale"),
                    FaultInjection("imu", 4, "transport_fault"),
                ),
            )
        )

        self.assertEqual(faulted[2].optical.status, "missing")
        self.assertIsNone(faulted[2].optical.raw_counts)
        self.assertEqual(faulted[2].imu, baseline[2].imu)

        self.assertEqual(faulted[3].imu.status, "stale")
        self.assertIsNotNone(faulted[3].imu.raw_counts)
        self.assertEqual(faulted[3].optical, baseline[3].optical)

        self.assertEqual(faulted[4].imu.status, "transport_fault")
        self.assertIsNotNone(faulted[4].imu.raw_counts)
        self.assertEqual(faulted[4].optical, baseline[4].optical)

    def test_simulation_requires_explicit_positive_fixture_clock(self):
        with self.assertRaises(ValueError):
            SimulationConfig(seed=1, frame_count=1, timestamp_step_us=0)

        with self.assertRaises(ValueError):
            SimulationConfig(seed=1, frame_count=0, timestamp_step_us=1)


if __name__ == "__main__":
    unittest.main()
