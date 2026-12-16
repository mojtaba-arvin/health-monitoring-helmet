from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ImuMotionCandidateTests(unittest.TestCase):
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
                "imu::",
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

    def test_imu_motion_candidate_synthetic_traces(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_imu_motion_candidate_synthetic_traces", self.output)

    def test_fall_candidate_never_claims_confirmed_fall(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_fall_candidate_never_claims_confirmed_fall", self.output)
        self.assertNotIn("ConfirmedFall", self.output)


if __name__ == "__main__":
    unittest.main()
