from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0009-privacy-retention.md"


class PrivacyRetentionDecisionTests(unittest.TestCase):
    def test_privacy_retention_decision_record(self) -> None:
        content = ADR.read_text(encoding="utf-8")
        required = (
            "Status: Proposed (M3-ENTRY is not yet accepted)",
            "accessed 2026-12-03",
            "https://eur-lex.europa.eu/eli/reg/2016/679/oj",
            "Article 5(1)(a)-(f)",
            "Article 17",
            "Article 25",
            "Article 32",
            "https://www.edpb.europa.eu/documents/guideline/guidelines-42019-on-article-25-data-protection-by-design-and-by-default_en",
            "Version 2.0",
            "https://csrc.nist.gov/pubs/sp/800/88/r2/final",
            "Rev. 2",
            "The 2014 Rev. 1 is superseded",
            "collection is DISABLED",
            "No cloud export, analytics, remote support access, or third-party processing is enabled by default",
            "there is no indefinite default retention",
            "idempotent",
            "primary records, indexes, caches, exports, replicas, and backups",
            "A row deletion alone is not proof of media sanitization",
            "Deny access by default",
            "least privilege",
            "UNVERIFIED",
            "No legal applicability determination",
            "No clinical, medical-device, safety, regulatory, or production-readiness claim is made",
        )
        for phrase in required:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)


if __name__ == "__main__":
    unittest.main()
