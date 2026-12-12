from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
ARCH = ROOT / "docs" / "architecture" / "hardware-platforms.md"
HAL = ROOT / "crates" / "helmet-hal" / "README.md"
CONTRACT = ROOT / "contracts" / "sensors" / "README.md"

class HardwareReplaceabilityTests(unittest.TestCase):
    def test_hardware_policy_is_vendor_neutral_and_profile_based(self):
        text = ARCH.read_text(encoding="utf-8").lower()
        for term in (
            "hardware-vendor neutral", "no manufacturer", "multiple vendors",
            "device-role contracts", "board-support crate", "hardware profile",
            "conformance suite", "physical hil", "licensing",
            "not a whitelist", "unsupported functions",
        ):
            self.assertIn(term, text)

    def test_hal_guide_keeps_vendor_types_out_of_shared_contracts(self):
        text = HAL.read_text(encoding="utf-8").lower()
        for term in ("vendor-neutral", "physical drivers", "platform hal",
                     "new device role", "platform/bsp", "conformance suite"):
            self.assertIn(term, text)

    def test_sensor_registry_does_not_bind_contract_to_one_part_number(self):
        text = CONTRACT.read_text(encoding="utf-8").lower()
        self.assertIn("one yaml contract per supported sensor implementation", text)
        self.assertIn("vendor/model", text)
        self.assertIn("no single vendor or part number is mandatory", text)

if __name__ == "__main__":
    unittest.main()
