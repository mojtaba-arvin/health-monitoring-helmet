import unittest
from pathlib import Path

ADR = Path(__file__).resolve().parents[1] / "docs" / "adr" / "0013-github-billing-usage.md"


class BudgetResearchTests(unittest.TestCase):
    def setUp(self):
        self.text = ADR.read_text(encoding="utf-8")

    def test_official_plan_limits_are_sourced(self):
        self.assertIn("https://docs.github.com/en/billing/concepts/product-billing/github-actions", self.text)
        self.assertIn("500 MB", self.text)
        self.assertIn("$12 USD", self.text)
        self.assertIn("not a fixed number of minutes", self.text)

    def test_billing_usage_endpoint_and_permissions_are_sourced(self):
        self.assertIn("https://docs.github.com/en/rest/billing/usage", self.text)
        self.assertIn("Plan (read)", self.text)
        self.assertIn("grossAmount", self.text)
        self.assertIn("repositoryName", self.text)

    def test_merge_queue_eligibility_is_sourced(self):
        self.assertIn("https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request-with-a-merge-queue", self.text)
        self.assertIn("private and personally owned", self.text)
        self.assertIn("Rulesets: unavailable", self.text)

    def test_account_specific_values_are_marked_unverified(self):
        self.assertIn("Actual account plan and billing-cycle allowance: UNVERIFIED", self.text)
        self.assertIn("actual account call UNVERIFIED", self.text)
        self.assertIn("Fixed 2,000-minute GitHub Free entitlement: NOT SUPPORTED", self.text)


if __name__ == "__main__":
    unittest.main()
