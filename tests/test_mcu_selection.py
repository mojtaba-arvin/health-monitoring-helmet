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
            "select the Nordic nRF52840 SoC family as the initial firmware MCU baseline",
            "Nordic nRF52840 DK PCA10056 only as the laboratory development/reference board",
            "nRF52840",
            "nRF52833",
            "nRF5340",
            "STM32WB55",
            "UNVERIFIED",
            "Final helmet PCB/module/production board: **NOT SELECTED**",
            "NOT AUTHORIZED",
            "NOT APPROVED",
            "NOT IN SCOPE",
            "No physical board has been inspected, purchased, or tested",
            "does not provide analog, SAADC, battery, RF-environment, or power-consumption validation",
            "nRF52840 — accepted firmware baseline",
            "PCA10056 — development/debug reference only",
            "embassy-nrf 0.8.0",
            "run #48824617469",
        )
        for phrase in required_decision_boundaries:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.content)

    def test_research_does_not_authorize_hardware_or_firmware(self) -> None:
        self.assertIn("M2-ENTRY were accepted", self.content)
        self.assertIn("M2-MCU #67 and M2-PROTO #69 are closed", self.content)
        self.assertIn("does not authorize procurement", self.content.lower())
        self.assertIn("not a helmet-ready product", self.content.lower())
        self.assertIn("embassy-nrf 0.8.0", self.content)
        self.assertIn("physical testing", self.content.lower())


if __name__ == "__main__":
    unittest.main()
