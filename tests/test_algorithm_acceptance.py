from __future__ import annotations

import unittest
from pathlib import Path

ADR = Path(__file__).resolve().parents[1] / "docs" / "adr" / "0015-algorithm-acceptance.md"


class AlgorithmAcceptanceAdrTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = ADR.read_text(encoding="utf-8")

    def test_algorithm_sources_and_reference_methods_are_cited(self) -> None:
        for source in (
            "80601-2-61:2026",
            "FDA",
            "PPG-DaLiA",
            "40714408",
            "SisFall",
            "UP-Fall",
            "arterial co-oximetry",
        ):
            with self.subTest(source=source):
                self.assertIn(source, self.text)

    def test_units_and_signal_quality_contracts_are_explicit(self) -> None:
        for term in ("beats/min (bpm)", "percent (%)", "m/s²", "rad/s", "GOOD / DEGRADED / INVALID / UNKNOWN", "timestamp in µs"):
            with self.subTest(term=term):
                self.assertIn(term, self.text)

    def test_false_positive_negative_tradeoffs_are_owner_approved(self) -> None:
        self.assertIn("Status: ACCEPTED — EVIDENCE-BACKED M1 ALGORITHM SCOPE", self.text)
        self.assertIn("event sensitivity, false alarms per wearer-hour/day, detection latency", self.text)
        self.assertIn("This decision authorizes only the conservative software implementation scope above", self.text)

    def test_physiological_claims_are_blocked_without_validation(self) -> None:
        self.assertIn("No M1 algorithm benchmark or numeric output.", self.text)
        self.assertIn("must not emit a confirmed fall classification", self.text)
        self.assertIn("No medical, diagnostic, emergency-response, physiological-accuracy, or fall-detection claim", self.text)
        self.assertIn("applicable external ethics approval, consent, and data rights", self.text)
        self.assertIn("No M1 algorithm benchmark or numeric output.", self.text)


if ( __name__ == "__main__" ):
    unittest.main()
