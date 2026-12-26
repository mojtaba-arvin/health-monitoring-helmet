"""Deterministic, source-backed ICM-42686 interface contract; not an analog simulation."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "docs" / "hardware" / "reference-designs" / "helmet-stm32h7-icm42686"


class ICM42686ContractModel:
    def __init__(self, manifest):
        self.manifest = manifest
        self.rails = {rail["name"]: rail for rail in manifest["power_rails"]}
        self.connectors = {item["reference"]: item for item in manifest["connectors"]}
        self.interfaces = {item["name"]: item for item in manifest["interfaces"]}
        self.device_pins = {item["pin"]: item for item in manifest["device_pins"]}
        self.decoupling = {item["reference"]: item for item in manifest["decoupling"]}
        self.reserved = {item["pin"]: item for item in manifest["reserved_pin_constraints"]}

    def voltage_valid(self, rail_name, voltage):
        rail = self.rails[rail_name]
        return rail["min_v"] <= voltage <= rail["max_v"]

    def spi_clock_valid(self, frequency_mhz):
        return 0 < frequency_mhz <= self.interfaces["SPI"]["max_clock_mhz"]

    def spi_mapping_valid(self):
        required = set(self.interfaces["SPI"]["signals"])
        actual = {pin["signal"] for pin in self.connectors["J1"]["pins"]}
        return required.issubset(actual) and len(required) == 4

    def decoupling_contract_valid(self):
        expected = {"C1": ("VDD", "0.1uF"), "C2": ("VDD", "2.2uF"), "C3": ("VDDIO", "10nF")}
        return all((self.decoupling[ref]["rail"], self.decoupling[ref]["value"]) == pair for ref, pair in expected.items())

    def reserved_pin_contract_valid(self):
        return (
            self.reserved[2]["allowed"] == "NC_OR_GND"
            and self.reserved[3]["allowed"] == "NC_OR_GND"
            and self.reserved[10]["allowed"] == "NC_OR_GND"
            and self.reserved[7]["required"] == "GND"
            and self.reserved[11]["required"] == "GND"
        )


class ICM42686ReferenceModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((PROJECT / "component-manifest.json").read_text(encoding="utf-8"))
        cls.model = ICM42686ContractModel(cls.manifest)
        cls.interface_doc = (PROJECT / "INTERFACE.md").read_text(encoding="utf-8")
        cls.readme = (PROJECT / "README.md").read_text(encoding="utf-8")

    def test_sensor_and_host_supply_windows_include_3v3_target(self):
        for rail in ("VDD", "VDDIO"):
            self.assertTrue(self.model.voltage_valid(rail, 3.3))
            self.assertTrue(self.model.voltage_valid(rail, 1.71))
            self.assertTrue(self.model.voltage_valid(rail, 3.6))
            self.assertFalse(self.model.voltage_valid(rail, 1.70))
            self.assertFalse(self.model.voltage_valid(rail, 3.61))
        self.assertTrue(self.model.voltage_valid("STM32_VDD", 3.3))
        self.assertTrue(self.model.voltage_valid("STM32_VDD", 1.62))
        self.assertFalse(self.model.voltage_valid("STM32_VDD", 1.61))

    def test_four_wire_spi_mapping_and_clock_limit(self):
        spi = self.model.interfaces["SPI"]
        self.assertEqual(spi["mode"], "4-wire")
        self.assertEqual(spi["chip_select"], "active-low")
        self.assertEqual(spi["signals"], ["SCLK", "SDI", "SDO", "CS"])
        self.assertTrue(self.model.spi_mapping_valid())
        self.assertTrue(self.model.spi_clock_valid(24))
        self.assertFalse(self.model.spi_clock_valid(24.01))

    def test_datasheet_decoupling_contract_matches_exact_bom_parts(self):
        self.assertTrue(self.model.decoupling_contract_valid())
        by_ref = {part["reference"]: part for part in self.manifest["components"]}
        self.assertEqual(by_ref["C1"]["mpn"], "C1005X7R1H104K050BB")
        self.assertEqual(by_ref["C2"]["mpn"], "C1608X7R1A225K080AC")
        self.assertEqual(by_ref["C3"]["mpn"], "C1005X7R1E103K050BB")
        for item in self.manifest["decoupling"]:
            self.assertEqual(item["dielectric"], "X7R")
            self.assertEqual(item["tolerance"], "±10%")

    def test_reserved_pin_constraints_match_datasheet(self):
        self.assertTrue(self.model.reserved_pin_contract_valid())
        for pin in (2, 3, 10):
            self.assertIn(f"| {pin} |", self.interface_doc)
            self.assertIn("No connect or GND", self.interface_doc)
        for pin in (7, 11):
            self.assertIn(f"| {pin} |", self.interface_doc)
            self.assertIn("Connect to GND", self.interface_doc)

    def test_fourteen_pin_map_and_source_backed_interface(self):
        self.assertEqual(sorted(self.model.device_pins), list(range(1, 15)))
        for pin, item in self.model.device_pins.items():
            self.assertIn(f'| {pin} | {item["location"]} | {item["signal"]} |', self.interface_doc)

    def test_behavioral_model_and_pcb_constraints_remain_unverified(self):
        model = self.manifest["behavioral_model"]
        self.assertFalse(model["analog_simulation"])
        self.assertFalse(model["physical_measurements"])
        self.assertFalse(model["clinical_validation"])
        self.assertIn("not SPICE simulation", self.readme)
        self.assertEqual(self.manifest["pcb_constraints"]["status"], "UNVERIFIED")
        self.assertFalse(self.manifest["pcb_constraints"]["manufacturing_release"])
        self.assertIn("UNVERIFIED", self.readme)


if __name__ == "__main__":
    unittest.main()
