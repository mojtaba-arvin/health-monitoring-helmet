from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0007-mcu-selection.md"


class McuSelectionEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.content = ADR.read_text(encoding="utf-8")

    def test_mcu_sources_verified(self) -> None:
        required_sources = (
            "https://docs.nordicsemi.com/r/bundle/ps_nrf52840/",
            "https://docs.nordicsemi.com/r/bundle/errata_nrf52840_rev3/",
            "https://docs.rs/embassy-nrf/0.11.0/embassy_nrf/",
            "https://renode.readthedocs.io/en/latest/introduction/supported-boards.html",
            "https://doc.rust-lang.org/rustc/platform-support/thumbv7em-none-eabihf.html",
        )
        for source in required_sources:
            with self.subTest(source=source):
                self.assertIn(source, self.content)
        for revision in (
            "4413_417 v1.11",
            "v1.4 (2026-05-11)",
            "0.11.0",
            "1.17.1",
            "Rust 1.83.0",
            "accessed 2026-12-02",
        ):
            with self.subTest(revision=revision):
                self.assertIn(revision, self.content)

    def test_board_choice_evidence_review(self) -> None:
        required_decision_boundaries = (
            "No MCU or board is selected",
            "nRF52840",
            "nRF52833",
            "nRF5340",
            "STM32WB55",
            "UNVERIFIED",
            "No board is recommended or named",
            "NOT AUTHORIZED",
            "NOT APPROVED",
            "NOT IN SCOPE",
            "No physical board has been inspected, purchased, or tested",
            "does not provide analog, SAADC, battery, RF-environment, or power-consumption validation",
            "BLOCKED until M2-MCU and M2-PROTO decisions are accepted",
        )
        for phrase in required_decision_boundaries:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.content)

    def test_research_does_not_authorize_hardware_or_firmware(self) -> None:
        self.assertIn("M2-ENTRY were accepted", self.content)
        self.assertIn("BLOCKED until M2-MCU and M2-PROTO decisions are accepted", self.content)
        self.assertIn("procurement", self.content.lower())
        self.assertIn("physical testing", self.content.lower())


if __name__ == "__main__":
    unittest.main()
