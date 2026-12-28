from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
CARGO = shutil.which("cargo") or "cargo"
RUST_TESTS = (
    "test_fusion_replays_for_same_inputs_and_seed",
    "test_gnss_imu_fusion_reports_combined_uncertainty",
    "test_dead_reckoning_expires_when_configured_bound_is_reached",
    "test_reacquisition_reanchors_without_discontinuous_false_precision",
    "test_fusion_never_promotes_simulated_location_to_real",
)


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

    def test_rust_location_fusion_suite_passes(self):
        self.assertEqual(
            self.result.returncode,
            0,
            msg="helmet-location Rust tests failed:\n" + self.output[-12000:],
        )
        for test_name in RUST_TESTS:
            self.assertIn(test_name, self.output)


if __name__ == "__main__":
    unittest.main()
