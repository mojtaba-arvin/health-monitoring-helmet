import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class IrdaApplicabilityTests(unittest.TestCase):
    def test_irda_applicability_is_unresolved_without_selected_profile(self):
        text = (ROOT / "docs/proposals/irda-sir-applicability.md").read_text()
        self.assertIn("UNRESOLVED", text)
        self.assertIn("APPLICABLE", text)
        self.assertIn("NOT_APPLICABLE", text)
        self.assertIn("exact profile", text.lower())

    def test_irda_physical_acceptance_is_not_inferred_from_software(self):
        text = (ROOT / "docs/proposals/irda-sir-applicability.md").read_text()
        self.assertIn("#528", text)
        self.assertIn("#196", text)
        self.assertIn("does not claim physical conformance", text.lower())


if __name__ == "__main__":
    unittest.main()
