from pathlib import Path
import subprocess
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "crates" / "helmet-telemetry-policy"
MANIFEST = CRATE / "Cargo.toml"
SOURCE = CRATE / "src" / "lib.rs"


class AdaptiveTelemetryPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.cargo_test = subprocess.run(
            [
                "cargo",
                "+stable",
                "test",
                "--locked",
                "--manifest-path",
                str(MANIFEST),
                "--lib",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=180,
        )
        cls.cargo_fmt = subprocess.run(
            [
                "cargo",
                "+stable",
                "fmt",
                "--manifest-path",
                str(MANIFEST),
                "--",
                "--check",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )

    def assert_rust_contract_passes(self, rust_test_name):
        self.assertEqual(
            self.cargo_test.returncode,
            0,
            self.cargo_test.stdout + self.cargo_test.stderr,
        )
        self.assertIn(rust_test_name, self.cargo_test.stdout)
        self.assertEqual(
            self.cargo_fmt.returncode,
            0,
            self.cargo_fmt.stdout + self.cargo_fmt.stderr,
        )

    def test_adaptive_rate_policy_is_versioned_and_profile_bound(self):
        self.assertEqual(
            self.manifest["package"]["name"], "helmet-telemetry-policy"
        )
        self.assertIn("pub const POLICY_VERSION: u16 = 1;", self.source)
        self.assertIn("pub struct ProfileBinding", self.source)
        self.assertIn("pub sha256: &'a str", self.source)
        self.assert_rust_contract_passes(
            "test_adaptive_rate_policy_is_versioned_and_profile_bound"
        )

    def test_alert_state_changes_configured_reporting_policy_deterministically(self):
        self.assertIn("pub enum AlertLevel", self.source)
        self.assertIn("backpressure_interval_ms", self.source)
        self.assert_rust_contract_passes(
            "test_alert_state_changes_configured_reporting_policy_deterministically"
        )

    def test_noncritical_rate_reduction_never_suppresses_p0_delivery(self):
        self.assertIn("P0DeliveryPolicy::ImmediateNeverDrop", self.source)
        self.assertIn("P0OverflowPolicy::NeverDrop", self.source)
        self.assertIn("p0_reserved_slots", self.source)
        self.assertIn("NonCriticalOverflowPolicy::CoalesceLatest", self.source)
        self.assert_rust_contract_passes(
            "test_noncritical_rate_reduction_never_suppresses_p0_delivery"
        )

    def test_raw_ppg_is_on_demand_and_access_scoped(self):
        self.assertIn("pub struct RawPpgRequest", self.source)
        self.assertIn("allowed_scopes", self.source)
        self.assertIn("authorization", self.source)
        self.assert_rust_contract_passes(
            "test_raw_ppg_is_on_demand_and_access_scoped"
        )

    def test_policy_unknowns_are_rejected_or_left_unset(self):
        self.assertIn("MissingChannelConfig", self.source)
        self.assertIn("ProfileMismatch", self.source)
        self.assertIn("InvalidRateBounds", self.source)
        self.assertIn("UnsupportedPolicyVersion", self.source)
        self.assert_rust_contract_passes(
            "test_policy_unknowns_are_rejected_or_left_unset"
        )


if __name__ == "__main__":
    unittest.main()
