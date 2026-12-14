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

    def test_adr_0029_records_device_integration_decisions(self):
        adr = (ROOT / "docs" / "adr" / "0029-device-integration-and-signal-processing.md").read_text(encoding="utf-8").lower()
        for term in (
            "stm32u585ci", "not selected yet", "rust 1.83", "embassy-stm32 0.5.0",
            "ble is optional", "irda sir is conditional", "power", "local alert",
            "raw ppg/imu", "target_measured", "simulated", "unset",
            "#613", "#614", "#615", "#616", "#617", "#618", "#619",
            "#620", "#621", "#622", "#623", "#624", "#625", "#626",
            "#627", "#628", "#80", "#195", "#196", "#81", "#82",
        ):
            self.assertIn(term, adr)
        architecture = ARCH.read_text(encoding="utf-8").lower()
        self.assertIn("## 11. device integration", architecture)
        self.assertIn("persian localization", architecture)
        self.assertIn("right-to-left layout", architecture)
        self.assertIn("profile-scoped not_applicable", architecture)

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
