from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ETHICS = ROOT / "docs" / "adr" / "0027-ethics-and-data-rights.md"


class M5EthicsPreparationTests(unittest.TestCase):
    def test_ethics_and_data_permission_records(self) -> None:
        content = ETHICS.read_text(encoding="utf-8")
        required_records = (
            "| Competent ethics review | NOT_GRANTED |",
            "| Participant consent | NOT_GRANTED |",
            "| Data-owner / institutional permission | NOT_GRANTED |",
            "| Lawful basis and special-category condition | UNVERIFIED |",
            "| DPIA or equivalent high-risk assessment | UNVERIFIED |",
            "| Regulatory / employment authorization | UNVERIFIED |",
        )
        for record in required_records:
            with self.subTest(record=record):
                self.assertIn(record, content)

        self.assertIn("NOT AN APPLICABILITY DETERMINATION OR APPROVAL", content)
        self.assertIn("No national statute, regulator, ethics committee", content)
        self.assertIn("No participant recruitment, consent solicitation, human-data collection", content)
        self.assertIn("GDPR 2016/679 Articles 4, 5 and 9 if territorial/material scope applies", content)
        self.assertIn("World Medical Association, Declaration of Helsinki", content)
        self.assertIn("CIOMS, International Ethical Guidelines for Health-related Research", content)
        self.assertIn("Access date for all online sources below: 2026-12-14.", content)
        self.assertIn("Study country, site(s), and recruitment location.", content)
        self.assertIn("The user/account location and repository ownership are not used to infer study jurisdiction.", content)


if __name__ == "__main__":
    unittest.main()
