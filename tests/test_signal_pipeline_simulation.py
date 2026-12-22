from __future__ import annotations

import runpy
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVALUATOR = ROOT / "eval" / "signal-simulation" / "evaluate.py"
evaluate = runpy.run_path(str(EVALUATOR))["evaluate"]


class SignalPipelineSimulationTests(unittest.TestCase):
    def test_seeded_pipeline_report_is_reproducible_and_fail_closed(self) -> None:
        first = evaluate(seed=20261222)
        second = evaluate(seed=20261222)
        self.assertEqual(first, second)

        self.assertEqual(first["evidence_scope"], "SOFTWARE_SIMULATION_ONLY")
        self.assertFalse(first["clinical_validation"])
        self.assertTrue(first["truth_separation"]["estimator_inputs_exclude_latent_truth"])
        self.assertTrue(first["truth_separation"]["truth_used_only_for_scoring"])

        metrics = first["metrics"]
        self.assertEqual(metrics["heart_rate_coverage"], 1.0)
        self.assertIsNotNone(metrics["heart_rate_mae_bpm"])
        self.assertLessEqual(metrics["heart_rate_mae_bpm"], 5.0)
        self.assertEqual(metrics["quality_rejection_count"], 1)
        self.assertEqual(metrics["spo2_numeric_estimates"], 0)
        self.assertGreaterEqual(metrics["spo2_missing_calibration_count"], 2)
        self.assertGreaterEqual(metrics["motion_unavailable_samples"], 1)
        self.assertGreaterEqual(metrics["fall_candidate_event_count"], 1)
        self.assertEqual(metrics["fall_truth_event_count"], 1)
        self.assertGreaterEqual(metrics["fall_candidate_recall"], 0.5)
        self.assertGreaterEqual(metrics["fall_candidate_precision"], 0.5)
        self.assertEqual(first["spo2"]["synthetic_ratio_target_statuses"], ["UNVERIFIED"])


if __name__ == "__main__":
    unittest.main()
