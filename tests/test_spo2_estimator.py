from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "crates" / "helmet-core" / "src" / "ppg" / "spo2.rs"


class Spo2EstimatorTests(unittest.TestCase):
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
                "ppg::spo2::",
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

    def test_declared_channels_and_calibration_are_required(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_spo2_requires_declared_channels_and_calibration", self.output)

    def test_synthetic_ratio_reference_and_invalidity_cases(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_spo2_synthetic_reference_and_invalidity_cases", self.output)

    def test_estimator_is_fixed_point_and_preserves_calibration_provenance(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("CalibrationKind::AlgorithmTuning", source)
        self.assertIn("validate_calibration_record", source)
        self.assertIn("red_wavelength_nm", source)
        self.assertIn("dataset_sha256", source)
        self.assertIn("RatioOutsideCalibrationRange", source)
        self.assertNotIn("Vec<", source)
        self.assertNotIn("f32", source)
        self.assertNotIn("f64", source)


if __name__ == "__main__":
    unittest.main()
