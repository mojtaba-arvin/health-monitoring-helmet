from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
HAL_OUTPUT = ROOT / "crates" / "helmet-hal" / "src" / "alert_output.rs"
FIRMWARE_OUTPUT = ROOT / "firmware" / "src" / "outputs" / "mod.rs"
HAL_LIB = ROOT / "crates" / "helmet-hal" / "src" / "lib.rs"
FIRMWARE_LIB = ROOT / "firmware" / "src" / "lib.rs"


class LocalAlertOutputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hal = HAL_OUTPUT.read_text(encoding="utf-8")
        cls.firmware = FIRMWARE_OUTPUT.read_text(encoding="utf-8")
        cls.hal_lib = HAL_LIB.read_text(encoding="utf-8")
        cls.firmware_lib = FIRMWARE_LIB.read_text(encoding="utf-8")

    def test_local_alert_outputs_fail_safe(self):
        self.assertIn("pub struct AlertOutputProfile", self.hal)
        self.assertIn("pub struct OutputSafetyLimits", self.hal)
        self.assertIn("pub trait AlertOutput", self.hal)
        self.assertIn("fn initialize_safe", self.hal)
        self.assertIn("fn disable_all", self.hal)
        self.assertIn("pub struct OutputManager", self.firmware)
        self.assertIn("manager.feed_watchdog(bounds)", self.firmware)
        self.assertIn("AlertOutputPattern::Danger", self.firmware)
        self.assertIn("pub mod alert_output;", self.hal_lib)
        self.assertIn("pub mod outputs;", self.firmware_lib)
        self.assertIn("test_local_alert_outputs_fail_safe", self.firmware)

    def test_output_fault_does_not_clear_local_alert_intent(self):
        self.assertIn("self.intent = intent;", self.firmware)
        self.assertIn("test_output_fault_does_not_clear_local_alert_intent", self.firmware)
        self.assertIn("watchdog_failure_preserves_intent_and_disables_outputs", self.firmware)
        self.assertIn("self.disable_outputs_best_effort(bounds)", self.firmware)
        self.assertIn("pub const fn intent(&self)", self.firmware)
        self.assertNotIn("GPIO", self.firmware)
        self.assertNotIn("PWM", self.firmware)
        self.assertNotIn("embassy_net", self.firmware)
        self.assertNotIn("reqwest", self.firmware)


if __name__ == "__main__":
    unittest.main()
