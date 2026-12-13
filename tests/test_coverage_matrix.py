import unittest
from pathlib import Path


class CoverageMatrixTests(unittest.TestCase):
    def test_m1_provenance_matches_merged_implementation(self):
        matrix = (Path(__file__).resolve().parents[1] / "docs" / "spec" / "COVERAGE-MATRIX.md").read_text(encoding="utf-8")
        self.assertIn("deterministic software simulator is merged and CI-verified in PR #128", matrix)
        self.assertIn("Python batch parity bridge is merged and CI-verified in PR #127", matrix)
        self.assertIn("Implementation-verification baseline template is merged in PR #126", matrix)
        self.assertNotIn("in draft PR #127", matrix)
        self.assertNotIn("in draft PR #128", matrix)
        self.assertNotIn("PR #31 Draft", matrix)

    def test_m4_power_software_recovery_coverage_matches_merged_pr(self):
        matrix = (Path(__file__).resolve().parents[1] / "docs" / "spec" / "COVERAGE-MATRIX.md").read_text(encoding="utf-8")
        row = next(line for line in matrix.splitlines() if line.startswith("| 7 | Alerting, firmware scheduling and resilience |"))
        self.assertIn("power-fail-safe journal/boot recovery is IMPLEMENTED, TESTED, CI_VERIFIED (Issue #529, PR #533)", row)
        self.assertIn("physical power verification remains pending exact assembly/HIL (#195)", row)
        self.assertNotIn("NOT_STARTED (#529)", row)

    def test_m4_irda_sir_software_coverage_matches_merged_pr(self):
        matrix = (Path(__file__).resolve().parents[1] / "docs" / "spec" / "COVERAGE-MATRIX.md").read_text(encoding="utf-8")
        row = next(line for line in matrix.splitlines() if line.startswith("| 8 | Telemetry protocol and channel |"))
        self.assertIn("IrDA SIR pulse engine and bounded adapter are IMPLEMENTED, TESTED, CI_VERIFIED (Issue #528, PR #532)", row)
        self.assertIn("physical link conformance remains pending exact assembly/HIL (#196)", row)
        self.assertNotIn("NOT_STARTED (#528)", row)

    def test_ci_coverage_row_has_consistent_four_column_shape(self):
        matrix = (Path(__file__).resolve().parents[1] / "docs" / "spec" / "COVERAGE-MATRIX.md").read_text(encoding="utf-8")
        row = next(line for line in matrix.splitlines() if line.startswith("| 13 | T0–T4 CI tiers |"))
        self.assertEqual(row.count("|"), 5)
        self.assertIn("T2–T4 remain milestone-gated", row)
        self.assertIn("post-reconciliation exact-head CI passed on PR #132", matrix)


if __name__ == "__main__":
    unittest.main()
