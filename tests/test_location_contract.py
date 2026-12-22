"""Cross-language checks for the provider-neutral location contract."""
from pathlib import Path
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
RUST_TESTS = (
    "test_location_estimate_preserves_source_accuracy_confidence_and_time",
    "test_location_sources_include_simulated_or_physical_evidence_class",
    "test_missing_and_stale_locations_are_explicit",
    "test_indoor_zone_and_floor_are_typed_without_fake_coordinates",
    "test_unknown_location_is_valid_and_fail_visible",
)


class LocationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = subprocess.run(
            ["cargo", "test", "--package", "helmet-location", "--locked", "--lib"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        cls.output = cls.result.stdout + cls.result.stderr

    def assert_rust_contract_test_passed(self, test_name):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn(f"test tests::{test_name} ... ok", self.output)

    def test_location_estimate_preserves_source_accuracy_confidence_and_time(self):
        self.assert_rust_contract_test_passed(RUST_TESTS[0])

    def test_location_sources_include_simulated_or_physical_evidence_class(self):
        self.assert_rust_contract_test_passed(RUST_TESTS[1])

    def test_missing_and_stale_locations_are_explicit(self):
        self.assert_rust_contract_test_passed(RUST_TESTS[2])

    def test_indoor_zone_and_floor_are_typed_without_fake_coordinates(self):
        self.assert_rust_contract_test_passed(RUST_TESTS[3])

    def test_unknown_location_is_valid_and_fail_visible(self):
        self.assert_rust_contract_test_passed(RUST_TESTS[4])


if __name__ == "__main__":
    unittest.main()
