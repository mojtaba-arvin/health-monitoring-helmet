from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0006-sensor-contracts.md"


class SensorOptionTests(unittest.TestCase):
    def test_sensor_options_and_datasheet_references_are_traceable(self):
        text = ADR.read_text(encoding="utf-8")
        lower = text.lower()
        self.assertIn("proposed — agent-owned design-stage decision", lower)
        for value in (
            "MAX86141", "Rev. 5", "2023-08-24",
            "MAX30102", "19-7740", "Rev. 1",
            "ICM-42686-P", "DS-000348", "1.4", "±32 g", "±4000 dps",
            "BMI270", "BST-BMI270-DS000-08", "1.6", "685 µA",
            "LSM6DSOX", "DS12814", "0.55 mA", "9 KB",
            "MAX86141 and ICM-42686-P",
            "sample rates", "remain UNSET",
            "No fall label", "board, MCU",
        ):
            self.assertIn(value.lower(), lower)
        self.assertIn("raw adc count", lower)
        self.assertIn("monotonic acquisition timestamp", lower)
        self.assertIn("https://www.analog.com/media/en/technical-documentation/data-sheets/max86140-max86141.pdf", text)
        self.assertIn("https://www.analog.com/media/en/technical-documentation/data-sheets/max30102.pdf", text)
        self.assertIn("https://invensense.tdk.com/wp-content/uploads/documentation/ds-000348__icm-42686-p-datasheet.pdf", text)
        self.assertIn("https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmi270-ds000.PDF", text)
        self.assertIn("https://www.st.com/resource/en/datasheet/dm00557899.pdf", text)


if __name__ == "__main__":
    unittest.main()
