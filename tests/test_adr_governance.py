import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
ADR_DIR = ROOT / "docs" / "adr"
GOVERNANCE = ADR_DIR / "governance" / "README.md"
TEMPLATE = ADR_DIR / "governance" / "ADR-TEMPLATE.md"
REGISTER = ADR_DIR / "governance" / "review-register.json"
REVIEW = ADR_DIR / "governance" / "reviews" / "ADR-0028-2026-12-22.json"
SCHEMA = ROOT / "schemas" / "adr.schema.json"
ADR_PATTERN = re.compile(r"^([0-9]{4})-.+\.md$")


class ADRGovernanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = json.loads(REGISTER.read_text(encoding="utf-8"))["records"]
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        cls.template = TEMPLATE.read_text(encoding="utf-8")
        cls.governance = GOVERNANCE.read_text(encoding="utf-8")

    def test_all_active_adrs_use_the_canonical_schema(self):
        files = sorted(path for path in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md") if path.is_file())
        self.assertTrue(files)
        for path in files:
            with self.subTest(adr=path.name):
                match = ADR_PATTERN.match(path.name)
                self.assertIsNotNone(match)
                text = path.read_text(encoding="utf-8")
                adr_id = match.group(1)
                header = "\n".join(text.splitlines()[:18])
                self.assertRegex(text, rf"(?m)^# ADR\s+0*{int(adr_id)}(?:\s|:|—|-)")
                status_match = re.search(
                    r"^-\s+(?:\*\*)?Status(?:\*\*)?\s*:\s*(.+)$",
                    header,
                    re.MULTILINE | re.IGNORECASE,
                )
                self.assertIsNotNone(status_match)
                status = status_match.group(1)
                historical = bool(
                    re.search(r"historical decision|superseded by", header, re.IGNORECASE)
                    or re.search(r"^#.*superseded$", text.splitlines()[0], re.IGNORECASE)
                )
                if historical:
                    continue
                has_date = bool(
                    re.search(
                        r"^\s*-\s+(?:\*\*)?(?:Date|Decision date|Prepared):(?:\*\*)?\s*\d{4}-\d{2}-\d{2}",
                        header,
                        re.MULTILINE | re.IGNORECASE,
                    )
                    or re.search(r"\b20\d{2}-\d{2}-\d{2}\b", status)
                )
                self.assertTrue(has_date, path)
                headings = [line.lower() for line in text.splitlines() if line.startswith("## ")]
                context_terms = (
                    "context",
                    "background",
                    "problem",
                    "decision question",
                    "decision statement",
                    "decision summary",
                )
                has_context = any(
                    any(term in heading for term in context_terms)
                    for heading in headings
                ) or bool(
                    re.search(
                        r"^\s*-\s+(?:\*\*)?(?:Context|Background|Problem)(?:\*\*)?\s*:",
                        header,
                        re.MULTILINE | re.IGNORECASE,
                    )
                )
                has_decision = any(
                    "decision" in heading or "recommendation" in heading
                    for heading in headings
                ) or bool(
                    re.search(
                        r"^\s*-\s+(?:\*\*)?Decision(?:\*\*)?\s*:",
                        header,
                        re.MULTILINE | re.IGNORECASE,
                    )
                )
                self.assertTrue(has_context, path)
                self.assertTrue(has_decision, path)

    def test_significant_architecture_decisions_link_to_requirements_and_components(self):
        required = set(self.schema["required"])
        self.assertLessEqual(
            {"requirements", "components", "implementation_issues", "verification"},
            required,
        )
        for section in (
            "Requirements:", "Implementation Issues:", "Verification:",
            "Decision owner:", "Alternatives considered", "Consequences",
        ):
            self.assertIn(section, self.template)

    def test_adrs_record_alternatives_consequences_owner_and_status(self):
        props = self.schema["properties"]
        self.assertLessEqual(
            {"status", "decision_owner", "alternatives", "consequences"},
            set(props),
        )
        self.assertEqual(
            set(props["status"]["enum"]),
            {"proposed", "accepted", "rejected", "superseded", "retired"},
        )
        self.assertIn("superseded_by", props)

    def test_periodic_review_identifies_stale_or_unreviewed_adrs(self):
        files = {path.name[:4] for path in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md") if path.is_file()}
        indexed = {row["adr_id"].split("-")[1] for row in self.records}
        self.assertEqual(files, indexed)
        reviewed = [row for row in self.records if row["review_status"] != "not_reviewed"]
        self.assertEqual(len(reviewed), 1)
        self.assertEqual(reviewed[0]["adr_id"], "ADR-0028")
        self.assertEqual(reviewed[0]["last_reviewed"], "2026-12-22")
        self.assertEqual(reviewed[0]["next_review_due"], "2027-06-22")
        self.assertTrue(
            all(row["next_review_due"] is None for row in self.records if row["review_status"] == "not_reviewed")
        )

    def test_superseded_adrs_link_to_the_replacement_decision(self):
        rule = self.schema["allOf"][0]
        self.assertEqual(rule["if"]["properties"]["status"]["const"], "superseded")
        self.assertIn("superseded_by", rule["then"]["required"])
        self.assertIn("Superseded by:", self.template)

    def test_demonstration_review_preserves_the_original_accepted_decision(self):
        review = json.loads(REVIEW.read_text(encoding="utf-8"))
        self.assertEqual(review["adr_id"], "ADR-0028")
        self.assertEqual(review["outcome"], "reaffirmed_with_followups")
        self.assertEqual(review["decision_status_after_review"], "accepted")
        self.assertEqual(
            review["changes_to_original_adr"],
            "none; historical decision text is preserved",
        )
        self.assertEqual(review["follow_up_issues"], [742, 740])
        self.assertEqual(review["next_review_due"], "2027-06-22")

    def test_documentation_ci_validates_adr_governance_artifacts(self):
        for path in (GOVERNANCE, TEMPLATE, REGISTER, REVIEW, SCHEMA):
            with self.subTest(path=path):
                self.assertTrue(path.is_file())
        self.assertIn("[ADR template](ADR-TEMPLATE.md)", self.governance)
        self.assertIn("[review register](review-register.json)", self.governance)


if __name__ == "__main__":
    unittest.main()
