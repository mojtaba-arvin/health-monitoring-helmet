from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
GUIDE_PATH = ROOT / "docs" / "hardware" / "signal-integrity.md"
GUIDE = GUIDE_PATH.read_text(encoding="utf-8")
HARDWARE_DOCS = ROOT / "docs" / "hardware"


class SignalIntegrityGuideTests(unittest.TestCase):
    def test_both_reference_profiles_and_review_artifacts_are_linked(self):
        required_profiles = (
            "helmet-nrf52840-max86141",
            "helmet-stm32h7-icm42686",
        )
        required_paths = (
            "reference-designs/helmet-nrf52840-max86141/INTERFACE.md",
            "reference-designs/helmet-nrf52840-max86141/SOURCES.md",
            "reference-designs/helmet-nrf52840-max86141/BOM.bom",
            "reference-designs/helmet-nrf52840-max86141/nrf52840_max86141.kicad_sch",
            "reference-designs/helmet-nrf52840-max86141/nrf52840_max86141.kicad_pcb",
            "reference-designs/helmet-stm32h7-icm42686/INTERFACE.md",
            "reference-designs/helmet-stm32h7-icm42686/SOURCES.md",
            "reference-designs/helmet-stm32h7-icm42686/BOM.bom",
            "reference-designs/helmet-stm32h7-icm42686/stm32h7_icm42686.kicad_sch",
            "reference-designs/helmet-stm32h7-icm42686/stm32h7_icm42686.kicad_pcb",
        )
        for profile in required_profiles:
            with self.subTest(profile=profile):
                self.assertIn(profile, GUIDE)
        for path in required_paths:
            with self.subTest(path=path):
                self.assertIn(path, GUIDE)
                self.assertTrue((HARDWARE_DOCS / path).is_file(), path)

    def test_max86141_spi_limits_are_explicit(self):
        for item in (
            "Rev. 5",
            "4 MHz maximum",
            "125 ns minimum",
            "40 ns minimum each",
            "20 ns minimum",
            "5 ns minimum",
            "500 ns minimum",
            "250 ns minimum",
            "10 ns minimum each",
            "35 ns maximum at `CLOAD = 50 pF`",
            "10 pF typical",
            "VIH 1.4 V minimum",
            "VIL 0.4 V maximum",
        ):
            with self.subTest(item=item):
                self.assertIn(item, GUIDE)

    def test_icm42686_spi_and_i2c_limits_are_explicit(self):
        for item in (
            "DS-000348 Rev. 1.4",
            "24 MHz maximum",
            "17 ns minimum each",
            "39 ns minimum",
            "18 ns minimum",
            "13 ns / 8 ns minimum",
            "21.5 ns maximum at `CLOAD = 20 pF`",
            "2 ns maximum each",
            "1 MHz",
            "120 ns maximum",
            "`Cb < 400 pF`",
            "10 kΩ is an example",
        ):
            with self.subTest(item=item):
                self.assertIn(item, GUIDE)

    def test_bus_modes_and_pullups_are_not_inferred(self):
        self.assertIn("MAX86141 has no I2C interface", GUIDE)
        self.assertIn("does not route I2C", GUIDE)
        self.assertIn("open-drain SDA/SCL", GUIDE)
        self.assertIn("SPI pull-up values", GUIDE)
        self.assertIn("INT/GPIO signals", GUIDE)
        self.assertIn("I2C pull-ups", GUIDE)
        self.assertIn("pull-up resistance", GUIDE)

    def test_unrouted_geometry_and_actual_load_remain_unset(self):
        for item in (
            "UNROUTED",
            "Actual bus trace length",
            "UNSET",
            "PCB stackup and dielectric data",
            "Controlled trace impedance",
            "Total bus capacitance",
            "Measured signal rise/fall and ringing",
            "No electrical net, trace, stackup, impedance, bus load",
        ):
            with self.subTest(item=item):
                self.assertIn(item, GUIDE)

    def test_grounding_requirements_are_profile_specific(self):
        for item in (
            "GND_ANA, GND_DIG, and PGND",
            "single PCB ground plane",
            "PD_IN node be fully shielded by the PD_GND node",
            "connect PD_GND to PCB GND at one point",
            "pin 6 as GND",
            "reserved pins 7 and 11 to connect to GND",
        ):
            with self.subTest(item=item):
                self.assertIn(item, GUIDE)

    def test_candidate_guide_makes_no_physical_or_emc_claim(self):
        for item in (
            "design-review guidance only",
            "no physical validation result",
            "no EMC/EMI result",
            "no signal-integrity pass",
            "no fabrication release",
            "no HIL result",
        ):
            with self.subTest(item=item):
                self.assertIn(item, GUIDE)


if __name__ == "__main__":
    unittest.main()
