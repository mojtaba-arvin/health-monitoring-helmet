import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROADMAP = ROOT / "docs/hardware/sensor-ecosystem-roadmap.md"
ADR = ROOT / "docs/adr/0030-universal-sensor-driver-ecosystem.md"


class SensorEcosystemRoadmapTests(unittest.TestCase):
    def test_roadmap_covers_sensor_families_transports_and_platforms(self):
        text = ROADMAP.read_text(encoding="utf-8")
        for family in (
            "Inertial/motion", "Optical/photonic", "Environmental",
            "Position/context", "Analog/electrical", "Power/storage",
            "Human-interface/discrete", "Specialist/research",
        ):
            self.assertIn(family, text)
        for interface in ("I2C", "SPI", "I3C", "UART", "USB", "BLE", "GPIO", "ADC"):
            self.assertIn(interface, text)
        for platform in ("Nordic nRF", "STM32", "ESP32", "RP2040", "NXP", "TI", "Linux"):
            self.assertIn(platform, text)

    def test_roadmap_preserves_evidence_and_safety_boundaries(self):
        text = ROADMAP.read_text(encoding="utf-8")
        for level in (
            "DECLARED", "SCHEMA_VALID", "CAPABILITY_COMPATIBLE",
            "DRIVER_IMPLEMENTED", "HOST_CONFORMANT",
            "TARGET_BUILD_VERIFIED", "SIMULATOR_VERIFIED",
            "PHYSICAL_HIL_ACCEPTED",
        ):
            self.assertIn(level, text)
        for issue in ("#80", "#195", "#196", "#81", "#82", "#88"):
            self.assertIn(issue, text)
        self.assertIn("not a supported-device list", text)
        for candidate in ("BME280", "BMI270", "LSM6DSOX", "MAX30101"):
            self.assertIn(candidate, text)
        self.assertIn("RESEARCH_CANDIDATE", text)
        self.assertIn("BST-BME280-DS001-24 Rev 1.24", text)
        self.assertIn("DS12814 Rev 4", text)
        self.assertIn("must not", text.lower())
        self.assertIn("exact tuple", text.lower())
        self.assertIn("do not promise Cartesian-product support", text)
        self.assertIn("not a supported-device list", text)

    def test_roadmap_progression_reflects_bme280_completion_and_bme680_separation(self):
        text = ROADMAP.read_text(encoding="utf-8")
        self.assertIn("The first environmental implementation was the BME280", text)
        self.assertIn("Its driver is now DRIVER_IMPLEMENTED / HOST_CONFORMANT", text)
        self.assertIn(
            "Follow-on parts such as BME680 require distinct source-backed contracts",
            text,
        )
        self.assertNotIn("The next implementation should begin with the BME280", text)
        self.assertIn("## BME680 low-gas driver status", text)
        self.assertIn("gas-valid/heater-stable flags", text)
        self.assertIn("BME688/high-gas variant ID", text)

    def test_adr_records_sources_alternatives_and_failure_modes(self):
        text = ADR.read_text(encoding="utf-8")
        for marker in (
            "Zephyr Project", "Linux kernel", "Renode",
            "Alternatives considered", "Failure modes and controls",
            "Open questions and uncertainty", "PHYSICAL_HIL_ACCEPTED",
        ):
            self.assertIn(marker, text)


if __name__ == "__main__":
    unittest.main()
