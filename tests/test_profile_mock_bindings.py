"""Contract tests for profile-bound typed mock adapters."""

from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "crates" / "helmet-mock-adapters"
SOURCE = CRATE / "src" / "lib.rs"


class ProfileMockBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fmt = subprocess.run(
            [
                "cargo",
                "fmt",
                "--manifest-path",
                str(CRATE / "Cargo.toml"),
                "--",
                "--check",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        cls.fmt_output = fmt.stdout + fmt.stderr
        cls.fmt_returncode = fmt.returncode
        result = subprocess.run(
            [
                "cargo",
                "test",
                "--manifest-path",
                str(CRATE / "Cargo.toml"),
                "--offline",
                "--locked",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=180,
        )
        cls.cargo_output = result.stdout + result.stderr
        cls.cargo_returncode = result.returncode
        cls.source = SOURCE.read_text(encoding="utf-8")

    def assert_rust_contract(self, test_name):
        self.assertEqual(self.fmt_returncode, 0, self.fmt_output)
        self.assertEqual(self.cargo_returncode, 0, self.cargo_output)
        self.assertIn(test_name, self.cargo_output)

    def test_resolved_profile_contains_exact_versioned_adapter_bindings(self):
        self.assert_rust_contract(
            "resolved_profile_contains_exact_versioned_adapter_bindings"
        )

    def test_every_cataloged_role_has_mock_or_fails_with_unsupported_adapter(self):
        self.assert_rust_contract(
            "every_cataloged_role_has_mock_or_fails_with_unsupported_adapter"
        )

    def test_simulation_scenario_is_selected_from_profile_revision(self):
        self.assert_rust_contract(
            "simulation_scenario_is_selected_from_profile_revision"
        )

    def test_resolver_suggests_only_compatible_alternative_profiles(self):
        self.assert_rust_contract(
            "resolver_suggests_only_compatible_alternative_profiles"
        )

    def test_mock_bindings_never_load_or_execute_arbitrary_code(self):
        lowered = self.source.lower()
        for forbidden in (
            "libloading",
            "dlopen(",
            "dlsym(",
            "unsafe {",
            "command::new",
        ):
            self.assertNotIn(forbidden, lowered)
        self.assertIn("#![forbid(unsafe_code)]", self.source)

    def test_simulated_bindings_cannot_promote_physical_evidence(self):
        self.assertIn("EvidenceScope::SoftwareSimulationOnly", self.source)
        self.assertIn("physical_hil_eligible: false", self.source)
        self.assertIn("EvidenceClass::Simulated", self.source)


if __name__ == "__main__":
    unittest.main()
