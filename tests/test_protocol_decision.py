from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0008-protocol-wire-contract.md"


class ProtocolDecisionRecordTests(unittest.TestCase):
    def setUp(self) -> None:
        self.content = ADR.read_text(encoding="utf-8")

    def test_protocol_decision_review(self) -> None:
        content = self.content
        self.assertIn("PARTIALLY DECIDED", content)
        self.assertIn("RFC 8949", content)
        self.assertIn("Core Deterministic Encoding Requirements", content)
        self.assertIn("Issue #69 remains blocked", content)
        self.assertIn("Implementation authorization:** NOT GRANTED", content)
        # A partial payload-encoding decision must not silently become a full wire profile.
        for unresolved in (
            "maximum encoded frame",
            "CRC presence",
            "authentication construction",
            "device identity namespace",
            "sequence width",
            "compatibility/deprecation",
        ):
            self.assertIn(unresolved, content)

    def test_protocol_sources_and_parameters_revision_pinned(self) -> None:
        content = self.content
        self.assertIn("Accessed **2026-11-30**", content)
        required_sources = (
            "RFC 8949",
            "RFC 8610",
            "RFC 9682",
            "RFC 1662",
            "RFC 4303",
            "SP 800-38D",
            "SP 800-57 Part 1 Rev. 5",
            "RFC 8439",
            "RFC 9053",
        )
        for source in required_sources:
            with self.subTest(source=source):
                self.assertIn(source, content)
        self.assertIn("December 2020", content)
        self.assertIn("November 2024", content)
        self.assertIn("August 2022", content)


if __name__ == "__main__":
    unittest.main()
