import unittest

from eval.baseline import WearerDay, compute_metrics
from sim import SimulationConfig, simulate


class EvaluationMetricsTests(unittest.TestCase):
    def test_metrics_and_confidence_intervals(self):
        days = [
            WearerDay("w1", "d1", 24.0, 3, 2, 1, (10.0, 20.0)),
            WearerDay("w1", "d2", 24.0, 2, 1, 0, (15.0,)),
            WearerDay("w2", "d1", 24.0, 1, 1, 2, (30.0,)),
        ]

        report = compute_metrics(days, bootstrap_samples=200, seed=42)
        replay = compute_metrics(days, bootstrap_samples=200, seed=42)

        self.assertEqual(report, replay)
        self.assertEqual(report.wearer_day_records, 3)
        self.assertAlmostEqual(report.exposure_wearer_days, 3.0)
        self.assertAlmostEqual(report.event_sensitivity, 4 / 6)
        self.assertAlmostEqual(report.false_alarms_per_wearer_day, 1.0)
        self.assertAlmostEqual(report.median_latency_ms, 17.5)
        self.assertAlmostEqual(report.p95_latency_ms, 28.5)

        self.assertIsNotNone(report.event_sensitivity_ci95)
        self.assertIsNotNone(report.false_alarm_rate_ci95)
        self.assertIsNotNone(report.median_latency_ci95)
        for lower, upper in (
            report.event_sensitivity_ci95,
            report.false_alarm_rate_ci95,
            report.median_latency_ci95,
        ):
            self.assertLessEqual(lower, upper)

    def test_simulation_not_accuracy(self):
        frames = simulate(
            SimulationConfig(seed=9, frame_count=4, timestamp_step_us=100)
        )
        self.assertEqual(len(frames), 4)
        self.assertEqual(frames[0].optical.status, "valid")

        report = compute_metrics(
            [WearerDay("synthetic-1", "day-1", 24.0, 1, 1, 0, (5.0,))],
            bootstrap_samples=100,
            seed=9,
        )
        self.assertEqual(report.source_kind, "synthetic")
        self.assertEqual(report.validation_scope, "implementation_verification_only")
        self.assertFalse(report.physiological_accuracy_claims_allowed)

        with self.assertRaisesRegex(ValueError, "separately gated M1-EVAL"):
            compute_metrics(
                [WearerDay("observed-1", "day-1", 24.0, 1, 1, 0, (5.0,))],
                source_kind="observed",
            )

    def test_invalid_exposure_duplicate_day_and_latency_contracts(self):
        with self.assertRaises(ValueError):
            WearerDay("w1", "d1", 0.0, 1, 1, 0, (1.0,))
        with self.assertRaises(ValueError):
            WearerDay("w1", "d1", 24.0, 1, 2, 0, (1.0, 2.0))
        with self.assertRaises(ValueError):
            WearerDay("w1", "d1", 24.0, 1, 1, 0, ())
        duplicate = WearerDay("w1", "d1", 24.0, 1, 1, 0, (1.0,))
        with self.assertRaisesRegex(ValueError, "duplicate wearer-day"):
            compute_metrics([duplicate, duplicate], bootstrap_samples=100)

    def test_empty_input_and_invalid_bootstrap_parameters_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least one wearer-day"):
            compute_metrics([], bootstrap_samples=100)
        day = WearerDay("w1", "d1", 24.0, 1, 1, 0, (1.0,))
        with self.assertRaisesRegex(ValueError, "at least 100"):
            compute_metrics([day], bootstrap_samples=99)


if __name__ == "__main__":
    unittest.main()
