from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "crates" / "helmet-core" / "src" / "ppg" / "heart_rate.rs"


class HeartRateEstimatorTests(unittest.TestCase):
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
                "ppg::heart_rate::",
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

    def test_synthetic_reference_and_unavailable_contracts(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_heart_rate_estimator_synthetic_reference_vectors", self.output)
        self.assertIn("test_heart_rate_estimator_returns_uncertainty_or_unavailable", self.output)

    def test_estimator_is_bounded_and_provenance_preserving(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("MAX_HEART_RATE_INTERVALS", source)
        self.assertIn("PpgQualityState::Good", source)
        self.assertIn("MissingCalibrationBinding", source)
        self.assertIn("window_duration_us", source)
        self.assertNotIn("Vec<", source)
        self.assertNotIn("f32", source)
        self.assertNotIn("f64", source)
        self.assertNotIn("ConfirmedFall", source)


if __name__ == "__main__":
    unittest.main()
