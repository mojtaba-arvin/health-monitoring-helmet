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
            "## Context",
            "## Source record",
            "## Decision",
            "### 1. Data classes and collection defaults",
            "### 2. Purpose limitation and minimisation",
            "### 3. Retention and deletion",
            "### 4. Access and security",
            "### 5. Rights and operational response",
            "## Consequences",
            "## Explicit non-decisions and limits",
            "## Change control",
        ):
            with self.subTest(heading=heading):
                self.assertIn(heading, self.adr)

        for marker in (
            "collection is DISABLED",
            "no indefinite default retention",
            "fails closed",
            "primary records, indexes, caches, exports, replicas, and backups",
            "SQLite WAL",
            "filesystem wear levelling",
            "Backup and replica retention windows must be bounded and documented",
            "Restore procedures must replay the applicable erasure tombstones or deletion manifest",
            "deleted subject/device payloads cannot be resurrected",
            "tombstones must not preserve the deleted payload",
            "Deny access by default",
            "least privilege by tenant, role, purpose, and operation",
            "authorize every read, export, update, and deletion operation",
            "No shared global administrator credential",
            "without recording the underlying health payload or secrets",
            "A security incident that may expose personal data must invoke a documented response",
            "revoke or rotate affected credentials and keys",
            "route notification decisions to the controller and qualified counsel",
            "M5 data collection remains blocked",
            "No legal applicability determination",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.adr)

    def test_unapproved_collection_and_external_authorizations_remain_blocked(self):
        self.assertIn("No production controller", self.adr)
        self.assertIn("lawful basis", self.adr)
        self.assertIn("consent model", self.adr)
        self.assertIn("DPIA screening", self.adr)
        self.assertIn("where processing is likely to result in high risk", self.adr)
        self.assertIn("remain UNVERIFIED", self.adr)
        self.assertIn("ethics, consent, legal basis, and data-access approvals", self.adr)
        self.assertIn("not a legal determination or authorization to collect data", self.adr)

    def test_sources_are_versioned_and_access_dated(self):
        for marker in (
            "Regulation (EU) 2016/679",
            "Guidelines 4/2019",
            "Version 2.0",
            "NIST Special Publication 800-88 Revision 2",
            "published 26 September 2025",
            "accessed 2026-12-03",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.adr)

    def test_no_production_or_medical_acceptance_is_claimed(self):
        for marker in (
            "No physiological sensor acquisition or real human data collection is authorized",
            "No claim is made that software deletion securely erases",
            "No clinical, medical-device, safety, regulatory, or production-readiness claim is made",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.adr)


if __name__ == "__main__":
    unittest.main()
