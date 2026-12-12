from pathlib import Path
import unittest


ADR = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "adr"
    / "0010-hardware-selection.md"
)


class HardwareSelectionDecisionTests(unittest.TestCase):
    def setUp(self):
        self.text = ADR.read_text(encoding="utf-8")

    def test_board_and_sensor_revisions_recorded(self):
        required = (
            "PCA10056",
            "schematic revision 3.0.2",
            "MAX86141ENP+",
            "Data Sheet Rev. 5",
            "ICM-42686-P",
            "DS-000348 Rev. 1.4",
            "TFBS4711",
            "document 82633 Rev. 3.9",
            "1.7–2.0 V",
            "3.1–5.5 V",
            "1.71–3.6 V",
            "2.4–5.5 V",
            "level translator",
            "UNVERIFIED",
        )
        for item in required:
            with self.subTest(item=item):
                self.assertIn(item, self.text)

    def test_procurement_authorization_boundary(self):
        self.assertIn(
            "ACCEPTED — PROTOTYPE CANDIDATE RECOMMENDATION; PHYSICAL ASSEMBLY NOT SELECTED",
            self.text,
        )
        self.assertIn("does not authorize purchase", self.text)
        self.assertIn("No board, sensor, transceiver, battery, regulator", self.text)
        self.assertIn("procurement", self.text.lower())
        self.assertIn("NOT SELECTED", self.text)
        self.assertIn("no medical, physiological, safety, regulatory, or production claim", self.text.lower())

    def test_sensor_interfaces_fail_closed_on_unverified_voltage_domains(self):
        self.assertIn("MAX86141 SDO cannot be assumed to directly satisfy", self.text)
        self.assertIn("A dual-supply level translator", self.text)
        self.assertIn("Direct UARTE-to-TFBS4711 wiring is rejected", self.text)
        self.assertIn("Prevent back-powering", self.text)

    def test_prototype_candidates_are_not_physical_hil_evidence(self):
        self.assertIn("A datasheet-backed candidate is not a selected component", self.text)
        self.assertIn("A simulated or software test is not physical HIL", self.text)
        self.assertIn("M4-GATE #81", self.text)


if __name__ == "__main__":
    unittest.main()
