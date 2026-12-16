from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
FUSION_SOURCE = ROOT / "crates" / "helmet-core" / "src" / "fusion" / "mod.rs"
ALERT_SOURCE = ROOT / "crates" / "helmet-core" / "src" / "alert_policy.rs"


class MultiSensorFusionTests(unittest.TestCase):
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
                "--locked",
                "--offline",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=240,
        )
        cls.output = cls.result.stdout + cls.result.stderr

    def test_fusion_preserves_source_windows_and_uncertainty(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_fusion_preserves_source_windows_and_uncertainty", self.output)

    def test_local_alert_policy_survives_network_loss(self):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn("test_local_alert_policy_survives_network_loss", self.output)

    def test_fusion_is_explicit_and_does_not_add_physiological_thresholds(self):
        fusion = FUSION_SOURCE.read_text(encoding="utf-8")
        alert = ALERT_SOURCE.read_text(encoding="utf-8")
        self.assertIn("maximum_cross_modal_skew_us", fusion)
        self.assertIn("clock_domain_id", fusion)
        self.assertIn("FusionConfidence::Unassessed", fusion)
        self.assertIn("remote_delivery_allowed", alert)
        self.assertNotIn("Vec<", fusion)
        self.assertNotIn("f32", fusion)
        self.assertNotIn("f64", fusion)
        self.assertNotIn("Vec<", alert)
        self.assertNotIn("f32", alert)
        self.assertNotIn("f64", alert)


if __name__ == "__main__":
    unittest.main()
