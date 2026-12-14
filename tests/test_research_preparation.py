import hashlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ResearchPreparationTests(unittest.TestCase):
    def test_adr_0027_is_explicitly_preparatory_and_has_source_register(self):
        text = (ROOT / "docs/adr/0027-ethics-and-data-rights.md").read_text()
        self.assertIn("PREPARATORY DRAFT", text)
        self.assertIn("UNVERIFIED", text)
        self.assertIn("No participant activity or human-data collection is authorized", text)
        self.assertIn("eur-lex.europa.eu/eli/reg/2016/679", text)
        self.assertIn("wma.net/what-we-do/medical-ethics/declaration-of-helsinki", text)
        self.assertIn("CIOMS", text)

    def test_ethics_and_data_permission_records(self):
        text = (ROOT / "docs/adr/0027-ethics-and-data-rights.md").read_text()
        for topic in ("data-flow inventory", "Data-category register", "Preliminary requirements",
                      "Unresolved study-context inputs", "Fail-closed interim rules"):
            self.assertIn(topic, text)
        self.assertIn("NOT_GRANTED", text)
        self.assertIn("does not infer a study site", text)

    def test_protocol_contains_all_required_sections_and_unset_values(self):
        text = (ROOT / "docs/proposals/M5-PREREG.md").read_text()
        for heading in (
            "## 1. Research question and objective", "## 2. Design and estimand",
            "## 3. Outcomes and acceptance", "## 4. Population, recruitment and consent",
            "## 5. Hardware, software and measurement configuration",
            "## 6. Data management and privacy", "## 7. Procedure and deviations",
            "## 8. Statistical analysis", "## 9. Risk, safety and stopping",
            "## 10. Dissemination and publication", "## 11. Decision log",
            "## 12. Freeze and integrity",
        ):
            self.assertIn(heading, text)
        self.assertIn("UNSET", text)
        self.assertIn("NOT SIGNED, NOT TIMESTAMPED", text)
        self.assertIn("does not authorize recruitment", text)

    def test_protocol_required_sections(self):
        self.test_protocol_contains_all_required_sections_and_unset_values()

    def test_protocol_decisions_trace_to_m4_profile_and_ethics_record(self):
        text = (ROOT / "docs/proposals/M5-PREREG.md").read_text()
        self.assertIn("Accepted M4 profile ID", text)
        self.assertIn("ADR 0027", text)
        self.assertIn("UNSET", text)

    def test_protocol_copy_matches_proposal(self):
        proposal = (ROOT / "docs/proposals/M5-PREREG.md").read_bytes()
        protocol = (ROOT / "evidence/protocols/confirmatory-v1.md").read_bytes()
        self.assertEqual(proposal, protocol)

    def test_protocol_integrity_manifest_matches_source(self):
        source = ROOT / "evidence/protocols/confirmatory-v1.md"
        manifest = (ROOT / "evidence/protocols/confirmatory-v1.sha256").read_text().strip()
        self.assertEqual(manifest, f"{hashlib.sha256(source.read_bytes()).hexdigest()}  {source.name}")

    def test_protocol_integrity_manifest(self):
        self.test_protocol_integrity_manifest_matches_source()

    def test_protocol_hash_record_is_well_formed(self):
        manifest = (ROOT / "evidence/protocols/confirmatory-v1.sha256").read_text().strip()
        digest, filename = manifest.split("  ", 1)
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertEqual(filename, "confirmatory-v1.md")


if __name__ == "__main__":
    unittest.main()
