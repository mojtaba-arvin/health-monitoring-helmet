from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
CARGO = shutil.which("cargo") or "cargo"


class LocationFusionRustTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = subprocess.run(
            [CARGO, "test", "--locked", "--package", "helmet-location", "--lib"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=900,
        )
        cls.output = cls.result.stdout + "\n" + cls.result.stderr

    def assert_rust_test_passed(self, test_name):
        self.assertEqual(
            self.result.returncode,
            0,
            msg="helmet-location Rust tests failed:\n" + self.output[-12000:],
        )
        self.assertIn(test_name, self.output)

    def test_fusion_replays_for_same_inputs_and_seed(self):
        self.assert_rust_test_passed("test_fusion_replays_for_same_inputs_and_seed")

    def test_gnss_imu_fusion_reports_combined_uncertainty(self):
        self.assert_rust_test_passed("test_gnss_imu_fusion_reports_combined_uncertainty")

    def test_dead_reckoning_expires_when_configured_bound_is_reached(self):
        self.assert_rust_test_passed("test_dead_reckoning_expires_when_configured_bound_is_reached")

    def test_reacquisition_reanchors_without_discontinuous_false_precision(self):
        self.assert_rust_test_passed("test_reacquisition_reanchors_without_discontinuous_false_precision")

    def test_fusion_never_promotes_simulated_location_to_real(self):
        self.assert_rust_test_passed("test_fusion_never_promotes_simulated_location_to_real")


if __name__ == "__main__":
    unittest.main()
