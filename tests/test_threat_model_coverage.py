from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTEXTS = ("device", "telemetry", "alerting", "response", "identity", "research")
STRIDE = ("Spoofing", "Tampering", "Repudiation", "Information disclosure", "Denial of service", "Elevation of privilege")


class ThreatModelCoverageTests(unittest.TestCase):
    def test_each_bounded_context_has_stride_threat_inventory(self):
        for context in CONTEXTS:
            with self.subTest(context=context):
                path = ROOT / "docs" / "security" / "contexts" / f"{context}.md"
                self.assertTrue(path.is_file(), f"missing threat inventory: {path}")
                content = path.read_text(encoding="utf-8")
                for category in STRIDE:
                    self.assertIn(f"| {category} |", content)
                self.assertIn("## Residual risks", content)
                self.assertIn("## Non-claims", content)

    def test_each_high_risk_threat_maps_to_control_and_verification(self):
        for context in CONTEXTS:
            path = ROOT / "docs" / "security" / "contexts" / f"{context}.md"
            rows = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("| ") and "| HIGH |" in line]
            self.assertGreaterEqual(len(rows), 1, context)
            for row in rows:
                with self.subTest(context=context, row=row):
                    self.assertIn("tests/", row)
                    self.assertIn("HAZ-", row)
                    self.assertRegex(row, r"(SYS-|FR-|NFR-)")

    def test_spoofing_tampering_repudiation_disclosure_dos_and_privilege_escalation_are_covered(self):
        for context in CONTEXTS:
            content = (ROOT / "docs" / "security" / "contexts" / f"{context}.md").read_text(encoding="utf-8")
            self.assertEqual(sum(f"| {category} |" in content for category in STRIDE), 6)

    def test_threat_register_links_to_hazards_requirements_issues_and_tests(self):
        register = (ROOT / "docs" / "security" / "threat-model.md").read_text(encoding="utf-8")
        self.assertIn("Issue #974", register)
        self.assertIn("#607", register)
        self.assertIn("#600", register)
        for context in CONTEXTS:
            content = (ROOT / "docs" / "security" / "contexts" / f"{context}.md").read_text(encoding="utf-8")
            self.assertIn("#974", content)
            self.assertRegex(content, r"HAZ-\d{2}")
            self.assertRegex(content, r"(SYS-|FR-|NFR-)")
            test_paths = re.findall(r"(tests/[A-Za-z0-9_./]+)", content)
            self.assertTrue(test_paths, context)
            for test_path in test_paths:
                self.assertTrue((ROOT / test_path).is_file(), test_path)

    def test_hazard_and_requirement_references_resolve_to_canonical_registers(self):
        hazards = (ROOT / "docs" / "safety" / "hazards.yaml").read_text(encoding="utf-8")
        requirements = (ROOT / "docs" / "requirements" / "requirements.yaml").read_text(encoding="utf-8")
        hazard_ids = set(re.findall(r"^\\s*- id: (HAZ-\\d+)$", hazards, re.MULTILINE))
        requirement_ids = set(re.findall(r"^\\s*- id: ([A-Z]+-\\d+)$", requirements, re.MULTILINE))
        for context in CONTEXTS:
            content = (ROOT / "docs" / "security" / "contexts" / f"{context}.md").read_text(encoding="utf-8")
            referenced_hazards = set(re.findall(r"HAZ-\\d+", content))
            referenced_requirements = set(re.findall(r"\\b(?:SYS|FR|NFR)-\\d+\\b", content))
            self.assertTrue(referenced_hazards)
            self.assertTrue(referenced_requirements)
            self.assertTrue(referenced_hazards <= hazard_ids, (context, referenced_hazards - hazard_ids))
            self.assertTrue(referenced_requirements <= requirement_ids, (context, referenced_requirements - requirement_ids))

    def test_residual_risks_and_nonclaims_are_explicit(self):
        register = (ROOT / "docs" / "security" / "threat-model.md").read_text(encoding="utf-8")
        self.assertIn("## Residual risk register", register)
        self.assertIn("## Non-claims", register)
        for context in CONTEXTS:
            content = (ROOT / "docs" / "security" / "contexts" / f"{context}.md").read_text(encoding="utf-8")
            self.assertIn("do not prove absence of vulnerabilities", content)
            self.assertIn("No penetration test", content)


if __name__ == "__main__":
    unittest.main()
