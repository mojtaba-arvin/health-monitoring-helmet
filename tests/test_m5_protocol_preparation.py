from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "evidence" / "protocols" / "confirmatory-v1.md"
PROPOSAL = ROOT / "docs" / "proposals" / "M5-PREREG.md"
INTEGRITY = ROOT / "evidence" / "protocols" / "confirmatory-v1.sha256"
ETHICS = ROOT / "docs" / "adr" / "0027-ethics-and-data-rights.md"


class M5ProtocolPreparationTests(unittest.TestCase):
    def test_protocol_required_sections(self) -> None:
        content = PROTOCOL.read_text(encoding="utf-8")
        required_sections = (
            "## 1. Research question and objective",
            "## 2. Design and estimand",
            "## 3. Outcomes and acceptance",
            "## 4. Population, recruitment and consent",
            "## 5. Hardware, software and measurement configuration",
            "## 6. Data management and privacy",
            "## 7. Procedure and deviations",
            "## 8. Statistical analysis",
            "## 9. Risk, safety and stopping",
            "## 10. Dissemination and publication",
            "## 11. Decision log",
            "## 12. Freeze and integrity",
        )
        for section in required_sections:
            with self.subTest(section=section):
                self.assertIn(section, content)

        self.assertIn("Protocol ID: confirmatory-v1", content)
        self.assertIn("Version: 0.1-draft", content)
        self.assertIn("PREPARATION ONLY — NOT FROZEN, NOT SIGNED, NOT TIMESTAMPED", content)
        self.assertIn("Execution authorization: NOT_GRANTED", content)
        self.assertIn("Validation level: UNSET", content)
        self.assertIn("No numeric physiological threshold or performance target may be inferred", content)

    def test_protocol_decisions_trace_to_m4_profile_and_ethics_record(self) -> None:
        protocol = PROTOCOL.read_text(encoding="utf-8")
        ethics = ETHICS.read_text(encoding="utf-8")

        unresolved_protocol_fields = (
            "Accepted M4 profile ID and revision: UNSET",
            "Physical assembly identity and serials: UNSET",
            "Firmware source SHA: UNSET",
            "Algorithm and configuration SHA: UNSET",
            "Study site and jurisdiction: UNSET",
            "Controller / joint-controller / processor: UNSET",
            "Lawful basis and special-category condition, if applicable: UNSET",
            "Ethics review authority and approval reference: UNSET",
        )
        for field in unresolved_protocol_fields:
            with self.subTest(field=field):
                self.assertIn(field, protocol)

        self.assertIn("The provisional data-flow inventory is in ADR 0027.", protocol)
        self.assertIn(
            "PREPARATORY DRAFT — NOT AN APPLICABILITY DETERMINATION OR APPROVAL",
            ethics,
        )
        self.assertIn("M5-ENTRY #82 remains an independent gate.", ethics)
        self.assertIn("No participant activity or human-data collection is authorized.", ethics)
        self.assertIn("Study country, site(s), and recruitment location.", ethics)
        self.assertIn("Controller, joint-controller and processor roles.", ethics)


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
        self.assertIn("Council for International Organizations of Medical Sciences (CIOMS), International Ethical Guidelines", content)
        self.assertIn("Study country, site(s), and recruitment location.", content)
        self.assertIn("The user/account location and repository ownership are not used to infer study jurisdiction.", content)
        self.assertIn("Access date for all online sources below: 2026-12-14.", content)

    def test_protocol_integrity_manifest(self) -> None:
        protocol_bytes = PROTOCOL.read_bytes()
        proposal_bytes = PROPOSAL.read_bytes()
        integrity_text = INTEGRITY.read_text(encoding="utf-8")

        self.assertEqual(proposal_bytes, protocol_bytes)
        fields = integrity_text.split()
        self.assertEqual(len(fields), 2)
        self.assertEqual(fields[1], "confirmatory-v1.md")
        self.assertEqual(len(fields[0]), 64)
        self.assertEqual(fields[0], hashlib.sha256(protocol_bytes).hexdigest())

        content = protocol_bytes.decode("utf-8")
        self.assertIn("NOT FROZEN", content)
        self.assertIn("NOT SIGNED", content)
        self.assertIn("NOT TIMESTAMPED", content)
        self.assertIn("Execution authorization: NOT_GRANTED", content)


if __name__ == "__main__":
    unittest.main()
