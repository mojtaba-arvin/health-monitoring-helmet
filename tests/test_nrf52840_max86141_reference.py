"""Deterministic, source-backed MAX86141 interface contract; not an analog simulation."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "docs" / "hardware" / "reference-designs" / "helmet-nrf52840-max86141"


class Max86141ContractModel:
    def __init__(self, manifest):
        self.manifest = manifest
        self.rails = {rail["name"]: rail for rail in manifest["power_rails"]}
        self.connectors = {item["reference"]: item for item in manifest["connectors"]}
        self.interfaces = {item["name"]: item for item in manifest["interfaces"]}
        self.device_pins = {item["signal"]: item for item in manifest["device_pins"]}

    def voltage_valid(self, rail_name, voltage):
        rail = self.rails[rail_name]
        low, high = rail["min_v"], rail["max_v"]
        return low <= voltage <= high

    def host_spi_is_mapped(self):
        required = set(self.interfaces["SPI"]["signals"])
        actual = {pin["signal"] for pin in self.connectors["J1"]["pins"]}
        return required.issubset(actual) and len(required) == 4

    def optical_channel_contract(self):
        optical = self.interfaces["OPTICAL"]
        return (
            len(optical["led_drivers"]) == 3
            and len(optical["photodiode_inputs"]) == 2
            and all(signal in self.device_pins for signal in optical["led_drivers"] + optical["photodiode_inputs"])
        )


class Max86141ReferenceModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((PROJECT / "component-manifest.json").read_text(encoding="utf-8"))
        cls.model = Max86141ContractModel(cls.manifest)
        cls.interface_doc = (PROJECT / "INTERFACE.md").read_text(encoding="utf-8")
        cls.readme = (PROJECT / "README.md").read_text(encoding="utf-8")

    def test_source_backed_supply_windows(self):
        self.assertEqual(self.model.rails["VDD_MAIN"]["range_kind"], "nominal-only")
        self.assertTrue(self.model.voltage_valid("VDD_MAIN", 1.8))
        self.assertFalse(self.model.voltage_valid("VDD_MAIN", 1.799))
        for value in (3.1, 4.2, 5.5):
            self.assertTrue(self.model.voltage_valid("VLED", value))
        for value in (3.0, 5.6):
            self.assertFalse(self.model.voltage_valid("VLED", value))
        for value in (1.7, 1.8, 3.6):
            self.assertTrue(self.model.voltage_valid("NINA_VCC", value))
        for value in (1.69, 3.61):
            self.assertFalse(self.model.voltage_valid("NINA_VCC", value))

    def test_four_wire_spi_contract_is_mapped_to_host(self):
        spi = self.model.interfaces["SPI"]
        self.assertEqual(spi["mode"], "4-wire")
        self.assertEqual(spi["chip_select"], "active-low")
        self.assertEqual(set(spi["signals"]), {"SCLK", "SDI", "SDO", "CSB"})
        self.assertTrue(self.model.host_spi_is_mapped())

    def test_optical_contract_has_three_led_drivers_and_two_pd_inputs(self):
        self.assertTrue(self.model.optical_channel_contract())
        self.assertEqual(self.model.interfaces["OPTICAL"]["led_drivers"], ["LED1_DRV", "LED2_DRV", "LED3_DRV"])
        self.assertEqual(self.model.interfaces["OPTICAL"]["photodiode_inputs"], ["PD1_IN", "PD2_IN"])

    def test_twenty_bump_pin_map_matches_interface_document(self):
        pins = self.manifest["device_pins"]
        self.assertEqual(len(pins), 20)
        self.assertEqual(sorted(pin["pin"] for pin in pins), list(range(1, 21)))
        for pin in pins:
            self.assertIn(f'| {pin["pin"]} | {pin["bump"]} | {pin["signal"]} |', self.interface_doc)

    def test_model_and_clearance_are_explicitly_nonphysical_and_unverified(self):
        model = self.manifest["behavioral_model"]
        self.assertFalse(model["analog_simulation"])
        self.assertFalse(model["physical_measurements"])
        self.assertFalse(model["clinical_validation"])
        self.assertIn("not SPICE simulation", self.readme)
        constraint = self.manifest["pcb_constraints"]
        self.assertEqual(constraint["min_copper_clearance_mm"], 0.15)
        self.assertEqual(constraint["status"], "UNVERIFIED")
        self.assertFalse(constraint["manufacturing_release"])
        self.assertIn("0.15 mm", self.readme)
        self.assertIn("UNVERIFIED", self.readme)


if __name__ == "__main__":
    unittest.main()
