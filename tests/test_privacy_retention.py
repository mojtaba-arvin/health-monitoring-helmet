from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0009-privacy-retention.md"


class PrivacyRetentionDecisionRecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.adr = ADR.read_text(encoding="utf-8")

    def test_privacy_retention_decision_record(self):
        for heading in (
            "## 2. Data classification and minimization",
            "## 3. Local versus remote storage",
            "## 4. Retention and deletion semantics",
            "## 5. Access control and authorization",
            "## 6. Auditability, telemetry and evidence provenance",
            "## 7. Recovery and deletion behavior",
            "## 8. Risks and unresolved legal/privacy questions",
        ):
            with self.subTest(heading=heading):
                self.assertIn(heading, self.adr)

    def test_decision_is_accepted_without_mechanical_owner_gate(self):
        self.assertIn("- Status: Accepted (engineering policy; external legal/privacy/ethics authorizations are separate prerequisites)", self.adr)
        self.assertIn("under ADR 0017", self.adr)
        self.assertIn("no separate owner yes/no", self.adr.lower())
        self.assertNotIn("HUMAN DECISION REQUIRED", self.adr)
        self.assertNotIn("Owner decision:** PENDING", self.adr)
        self.assertIn("consent record", self.adr.lower())
        self.assertIn("lawful basis", self.adr.lower())
        self.assertIn("ethics", self.adr.lower())

    def test_unverified_facts_and_external_questions_are_not_asserted(self):
        self.assertIn("UNVERIFIED", self.adr)
        self.assertIn("applicability and legal interpretation: unverified", self.adr.lower())
        self.assertIn("no numeric retention duration is set", self.adr.lower())
        self.assertIn("jurisdiction", self.adr.lower())
        self.assertIn("controller", self.adr.lower())

    def test_data_classes_and_github_exclusions_are_explicit(self):
        for marker in ("C0 — Public", "C1 — Operational", "C2 — Pseudonymous",
                       "C3 — Health/sensor-derived", "C4 — Direct identity and secrets"):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.adr)
        for marker in ("raw PPG", "direct identifiers", "private keys",
                       "GitHub Releases", "Actions artifacts"):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.adr)

    def test_storage_and_deletion_account_for_wal_and_backup_copies(self):
        self.assertIn("SQLite WAL", self.adr)
        self.assertIn("separate `-wal` file", self.adr)
        self.assertIn("WAL/journal/checkpoint", self.adr)
        self.assertIn("backup/replica deletion", self.adr.lower())
        self.assertIn("restore", self.adr.lower())
        self.assertIn("must not resurrect deleted records", self.adr)

    def test_evidence_sources_have_revisions_urls_and_access_dates(self):
        for marker in (
            "888b26ab55b647e3f11239bb35b8254c1155beea",
            "Regulation (EU) 2016/679",
            "NIST Privacy Framework, Version 1.0",
            "NIST SP 800-122",
            "NIST SP 800-53 Rev. 5, Release 5.2.0",
            "NIST SP 800-88 Rev. 2",
            "RFC 9846",
            "accessed 2026-11-28",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.adr)

    def test_downstream_gateway_and_dashboard_are_not_authorized(self):
        self.assertIn("Issues #74/#75 remain subject to their actual milestone/protocol dependencies", self.adr)
        self.assertIn("NOT_IMPLEMENTED / UNVERIFIED", self.adr)
        self.assertIn("M3-ENTRY", self.adr)


if __name__ == "__main__":
    unittest.main()
