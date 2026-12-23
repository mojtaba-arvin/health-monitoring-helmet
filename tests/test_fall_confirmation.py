from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "crates" / "helmet-core" / "src" / "fall_confirmation.rs"


class FallConfirmationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = subprocess.run(
            [
                "cargo",
                "test",
                "--manifest-path",
                str(ROOT / "Cargo.toml"),
                "-p",
                "helmet-core",
                "fall_confirmation",
                "--locked",
                "--offline",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=180,
        )
        cls.output = cls.result.stdout + cls.result.stderr
        cls.source = SOURCE.read_text(encoding="utf-8")

    def test_candidate_event_contains_window_quality_and_algorithm_provenance(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_candidate_event_contains_window_quality_and_algorithm_provenance", self.output)

    def test_server_confirmation_requires_independent_configured_corroboration(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_server_confirmation_requires_independent_configured_corroboration", self.output)

    def test_missing_or_stale_inputs_never_upgrade_candidate_to_confirmed(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_missing_or_stale_inputs_never_upgrade_candidate_to_confirmed", self.output)

    def test_candidate_and_policy_confirmed_states_are_distinct(self):
        self.assertIn("CandidateNeedsReview", self.source)
        self.assertIn("ConfirmedByPolicy", self.source)
        self.assertNotIn("ConfirmedFall", self.source)

    def test_time_comparisons_require_an_explicit_common_clock_domain(self):
        self.assertIn("clock_domain_id", self.source)
        self.assertIn("abs_diff(candidate_time_us)", self.source)
        self.assertIn("ClockDomainMismatch", self.source)

    def test_no_unvalidated_impact_threshold_or_dispatch_is_enabled(self):
        self.assertNotIn("impact_threshold", self.source)
        self.assertNotIn("emergency_dispatch", self.source)
        self.assertIn("performs no", self.source)
        self.assertIn("dispatch or network operation", self.source)


if __name__ == "__main__":
    unittest.main()
