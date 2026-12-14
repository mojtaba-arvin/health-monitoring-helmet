import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class HilPreparationTests(unittest.TestCase):
    def test_physical_templates_remain_not_run_and_do_not_claim_pass(self):
        text = (ROOT / "docs/hil-templates/physical-evidence-record.md").read_text()
        self.assertIn("NOT_RUN", text)
        self.assertIn("TEMPLATE ONLY", text)
        self.assertIn("UNVERIFIED", text)
        self.assertNotIn("| PASS |", text)

    def test_physical_coverage_keeps_profile_specific_limits_unset(self):
        text = (ROOT / "docs/hil/physical-test-coverage.md").read_text()
        self.assertIn("PHYSICAL EXECUTION NOT RUN", text)
        self.assertIn("UNSET", text)
        self.assertIn("#196", text)
        self.assertIn("PHYSICAL-HIL", text)


if __name__ == "__main__":
    unittest.main()
