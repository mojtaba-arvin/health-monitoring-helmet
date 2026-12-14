from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
HAL_POWER = ROOT / "crates" / "helmet-hal" / "src" / "power_management.rs"
FIRMWARE_POWER = ROOT / "firmware" / "src" / "power_management" / "mod.rs"
HAL_LIB = ROOT / "crates" / "helmet-hal" / "src" / "lib.rs"
CORE_POWER = ROOT / "crates" / "helmet-core" / "src" / "power.rs"
FIRMWARE_LIB = ROOT / "firmware" / "src" / "lib.rs"


class PowerManagementProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hal = HAL_POWER.read_text(encoding="utf-8")
        cls.firmware = FIRMWARE_POWER.read_text(encoding="utf-8")
        cls.hal_lib = HAL_LIB.read_text(encoding="utf-8")
        cls.core = CORE_POWER.read_text(encoding="utf-8")
        cls.firmware_lib = FIRMWARE_LIB.read_text(encoding="utf-8")

    def test_profile_driven_power_state_machine(self):
        self.assertIn("pub struct PowerManagementProfile", self.hal)
        self.assertIn("pub struct PowerMonitorProfile", self.hal)
        self.assertIn("supported_events: u16", self.hal)
        self.assertIn("pub trait PowerMonitor", self.hal)
        self.assertIn("pub mod power_management;", self.hal_lib)
        self.assertIn("pub struct PowerManager", self.firmware)
        self.assertIn("monitor_profile.supports(reading.event)", self.firmware)
        self.assertIn("self.coordinator.apply(reading.event)", self.firmware)
        self.assertIn("pub mod power_management;", self.firmware_lib)
        self.assertNotIn("voltage_threshold_mv", self.hal)
        self.assertNotIn("battery_capacity_mah", self.hal)

    def test_power_fault_recovery_never_replays_stale_samples(self):
        self.assertIn("power_fault_recovery_never_replays_stale_samples", self.firmware)
        self.assertIn("PowerState::RecoveryRequired", self.firmware)
        self.assertIn("PowerState::MeasurementUnavailable", self.firmware)
        self.assertIn("PowerEvent::RequiredMeasurementsRestored", self.firmware)
        self.assertIn("PowerAction::StartNewSession", self.firmware)
        self.assertIn("PowerAction::InvalidateRequiredMeasurements", self.firmware)
        self.assertIn("PowerAction::InvalidateRequiredMeasurements", self.core)
        self.assertIn("samples.set_optical_status(InputStatus::TransportFault)", self.firmware)
        self.assertIn("SequenceNumber(2)", self.firmware)
        self.assertIn("pub const fn coordinator(&self)", self.firmware)


if __name__ == "__main__":
    unittest.main()
