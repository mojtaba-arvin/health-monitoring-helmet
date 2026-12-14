import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HAL = ROOT / "crates" / "helmet-hal" / "src"
PLATFORM = HAL / "platform.rs"
VALIDATION = HAL / "profile_validation.rs"
COMPATIBILITY = HAL / "compatibility.rs"


class ProfileCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.platform = PLATFORM.read_text(encoding="utf-8")
        cls.validation = VALIDATION.read_text(encoding="utf-8")
        cls.compatibility = COMPATIBILITY.read_text(encoding="utf-8")
        cls.plan = json.loads(
            (ROOT / "docs" / "plan" / "plan.yaml").read_text(encoding="utf-8")
        )

    def test_profile_resolver_modules_are_publicly_wired(self):
        self.assertIn("pub mod profile_validation;", self.platform)
        self.assertIn("pub mod compatibility;", self.platform)
        self.assertIn("pub fn resolve_compatibility", self.compatibility)
        self.assertIn("pub fn startup_gate", self.compatibility)

    def test_resolver_has_required_fail_closed_acceptance_tests(self):
        self.assertIn("test_profile_resolver_reports_missing_capabilities", self.compatibility)
        self.assertIn("test_incompatible_profile_fails_before_initialization", self.compatibility)
        self.assertIn("pub fn require_compatible", self.validation)

    def test_report_distinguishes_errors_warnings_and_unknown_facts(self):
        for term in (
            "DiagnosticSeverity::Error",
            "DiagnosticSeverity::Warning",
            "DiagnosticSeverity::Indeterminate",
            "CompatibilityStatus::Compatible",
            "CompatibilityStatus::Incompatible",
            "CompatibilityStatus::Indeterminate",
        ):
            self.assertIn(term, self.validation + self.compatibility)

    def test_resolver_checks_bus_pin_clock_power_isolation_and_resources(self):
        for term in (
            "check_device_bus",
            "check_pin_conflicts",
            "check_device_clock",
            "check_device_capabilities",
            "check_device_power",
            "check_resource_budget",
        ):
            self.assertIn(term, self.compatibility)

    def test_resolver_is_vendor_neutral_and_does_not_probe_hardware(self):
        combined = (self.validation + self.compatibility).lower()
        for forbidden in (
            "embassy_stm32",
            "embassy_nrf",
            "nrf52840_pac",
            "stm32_metapac",
            "unsafe {",
        ):
            self.assertNotIn(forbidden, combined)
        self.assertIn("does not probe hardware", combined)
        self.assertIn("unknown required facts", combined)

    def test_plan_maps_resolver_issue_and_owned_paths(self):
        task = next(item for item in self.plan["tasks"] if item["issue"] == 582)
        self.assertEqual(task["id"], "M4-PROFILE-RESOLVER")
        self.assertIn("crates/helmet-hal/src/platform.rs", task["paths"])
        self.assertIn("crates/helmet-hal/src/profile_validation.rs", task["paths"])
        self.assertIn("crates/helmet-hal/src/compatibility.rs", task["paths"])
        self.assertIn("tests/test_profile_compatibility.py", task["paths"])
        self.assertTrue(task["agent_executable"])
        self.assertEqual(task["execution_readiness"], "READY")


if __name__ == "__main__":
    unittest.main()
