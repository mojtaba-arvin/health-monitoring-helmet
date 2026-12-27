"""Acceptance tests for deterministic, policy-driven location source selection."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUST_TESTS = (
    "test_outdoor_valid_gnss_fix_is_selected_when_qualified",
    "test_indoor_uwb_requires_sufficient_geometry_and_quality",
    "test_ble_and_wifi_fallbacks_require_minimum_declared_evidence",
    "test_no_qualified_provider_returns_unknown_not_last_live_position",
    "test_selection_reason_is_deterministic_and_auditable",
    "test_unknown_site_type_and_disallowed_simulated_evidence_fail_closed",
    "test_invalid_policy_and_duplicate_sources_fail_closed",
    "test_unknown_result_provenance_must_be_allowed_by_policy",
)


class LocationSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = subprocess.run(
            ["cargo", "test", "--package", "helmet-location", "--locked", "--lib"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        cls.output = cls.result.stdout + cls.result.stderr

    def assert_rust_selector_test_passed(self, test_name):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn(f"test selector::tests::{test_name} ... ok", self.output)

    def test_outdoor_valid_gnss_fix_is_selected_when_qualified(self):
        self.assert_rust_selector_test_passed(RUST_TESTS[0])

    def test_indoor_uwb_requires_sufficient_geometry_and_quality(self):
        self.assert_rust_selector_test_passed(RUST_TESTS[1])

    def test_ble_and_wifi_fallbacks_require_minimum_declared_evidence(self):
        self.assert_rust_selector_test_passed(RUST_TESTS[2])

    def test_no_qualified_provider_returns_unknown_not_last_live_position(self):
        self.assert_rust_selector_test_passed(RUST_TESTS[3])

    def test_selection_reason_is_deterministic_and_auditable(self):
        self.assert_rust_selector_test_passed(RUST_TESTS[4])

    def test_unknown_site_type_and_disallowed_simulated_evidence_fail_closed(self):
        self.assert_rust_selector_test_passed(RUST_TESTS[5])

    def test_invalid_policy_and_duplicate_sources_fail_closed(self):
        self.assert_rust_selector_test_passed(RUST_TESTS[6])

    def test_unknown_result_provenance_must_be_allowed_by_policy(self):
        self.assert_rust_selector_test_passed(RUST_TESTS[7])


if __name__ == "__main__":
    unittest.main()
