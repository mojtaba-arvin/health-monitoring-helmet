"""Cross-language checks for the vendor-neutral BSP contract."""
from pathlib import Path
import re
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
CRATE = REPO_ROOT / "crates" / "helmet-bsp-contract"
RUST_TESTS = (
    "vendor_neutral_contract_reuses_hal_capability_profile",
    "unknown_board_or_peripheral_capability_fails_closed",
    "build_metadata_pins_target_toolchain_and_source_revision",
    "compile_only_evidence_is_distinct_from_runtime_and_physical_evidence",
    "initialization_report_must_cover_required_capabilities_and_roles",
)


class BspContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = subprocess.run(
            ["cargo", "test", "--package", "helmet-bsp-contract", "--locked", "--lib"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        cls.output = cls.result.stdout + cls.result.stderr

    def assert_rust_contract_test_passed(self, test_name):
        self.assertEqual(self.result.returncode, 0, self.output)
        self.assertIn(f"test tests::{test_name} ... ok", self.output)

    def test_bsp_capability_contract_is_vendor_neutral(self):
        manifest = (CRATE / "Cargo.toml").read_text(encoding="utf-8")
        source = (CRATE / "src" / "lib.rs").read_text(encoding="utf-8")
        self.assertIn('helmet-hal = { path = "../helmet-hal" }', manifest)
        self.assertNotRegex(manifest.lower(), r"(stm32|nrf|esp32|embassy-)")
        self.assertIn("pub trait BspContract", source)
        self.assert_rust_contract_test_passed(RUST_TESTS[0])

    def test_unknown_board_or_peripheral_capability_fails_closed(self):
        self.assert_rust_contract_test_passed(RUST_TESTS[1])

    def test_bsp_metadata_pins_target_toolchain_and_source_revision(self):
        self.assert_rust_contract_test_passed(RUST_TESTS[2])

    def test_compile_only_evidence_is_distinct_from_runtime_and_physical_evidence(self):
        self.assert_rust_contract_test_passed(RUST_TESTS[3])

    def test_initialization_report_covers_required_capabilities_and_roles(self):
        self.assert_rust_contract_test_passed(RUST_TESTS[4])


if __name__ == "__main__":
    unittest.main()
