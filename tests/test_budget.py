import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from tools.budget import (
    BudgetError, evaluate_budget, fallback_repository_usage, mode_for_ratio,
    numeric, parse_actions_usage,
)


class BudgetTests(unittest.TestCase):
    def test_mode_thresholds(self):
        self.assertEqual(mode_for_ratio(0.60), "normal")
        self.assertEqual(mode_for_ratio(0.601), "lean")
        self.assertEqual(mode_for_ratio(0.85), "lean")
        self.assertEqual(mode_for_ratio(0.851), "frozen")

    def test_parse_account_actions_minutes_and_gross_cost(self):
        payload = {"usageItems": [
            {"product": "Actions", "unitType": "minutes", "quantity": 100,
             "grossAmount": 0.60, "repositoryName": "owner/a"},
            {"product": "Actions", "unitType": "minutes", "quantity": 50,
             "pricePerUnit": 0.006, "repositoryName": "owner/b"},
            {"product": "Packages", "unitType": "gigabytes", "quantity": 8,
             "grossAmount": 1.0},
        ]}
        usage = parse_actions_usage(payload, repo="owner/a", scope="account", require_usd=True)
        self.assertEqual(usage["minutes"], 150)
        self.assertAlmostEqual(usage["gross_usd"], 0.9)
        self.assertTrue(usage["account_actions_total"])

    def test_repository_scope_filters_other_repositories(self):
        payload = {"usageItems": [
            {"product": "Actions", "unitType": "minutes", "quantity": 100,
             "grossAmount": 0.6, "repositoryName": "owner/a"},
            {"product": "Actions", "unitType": "minutes", "quantity": 50,
             "grossAmount": 0.3, "repositoryName": "owner/b"},
        ]}
        usage = parse_actions_usage(payload, repo="owner/a", scope="repository", require_usd=True)
        self.assertEqual(usage["minutes"], 100)
        self.assertAlmostEqual(usage["gross_usd"], 0.6)
        self.assertFalse(usage["account_actions_total"])

    def test_repository_scope_requires_repository_attribution(self):
        payload = {"usageItems": [
            {"product": "Actions", "unitType": "minutes", "quantity": 100, "grossAmount": 0.6}
        ]}
        with self.assertRaisesRegex(BudgetError, "repositoryName"):
            parse_actions_usage(payload, repo="owner/a", scope="repository", require_usd=True)

    def test_missing_gross_cost_fails_when_usd_cap_is_requested(self):
        payload = {"usageItems": [
            {"product": "Actions", "unitType": "minutes", "quantity": 100,
             "repositoryName": "owner/a"}
        ]}
        with self.assertRaisesRegex(BudgetError, "grossAmount"):
            parse_actions_usage(payload, repo="owner/a", scope="repository", require_usd=True)

    def test_empty_usage_and_invalid_values_fail_closed(self):
        with self.assertRaises(BudgetError):
            parse_actions_usage({"usageItems": []}, repo="owner/a", scope="account")
        for value in (True, "nan", float("inf"), -1):
            with self.subTest(value=value), self.assertRaises(BudgetError):
                numeric(value, "usage")

    def test_larger_of_minute_and_usd_utilization_controls_mode(self):
        result = evaluate_budget({"minutes": 500, "gross_usd": 9.0}, 1000, 10.0)
        self.assertEqual(result["utilization"], 0.9)
        self.assertEqual(result["ci_mode"], "frozen")

    def test_minute_only_budget_is_supported(self):
        result = evaluate_budget({"minutes": 601, "gross_usd": None}, 1000, None)
        self.assertEqual(result["ci_mode"], "lean")

    def test_missing_measurement_fails_closed(self):
        with self.assertRaisesRegex(BudgetError, "gross USD"):
            evaluate_budget({"minutes": 500, "gross_usd": None}, None, 10.0)

    def test_fallback_counts_all_rerun_attempts(self):
        def response(args, token=None):
            endpoint = args[-1]
            if endpoint.startswith("repos/owner/repo/actions/runs?"):
                return [{"workflow_runs": [{"id": 7, "run_attempt": 2}]}]
            if "/attempts/1/jobs" in endpoint:
                return [{"jobs": [{"status": "completed", "started_at": "2026-11-01T00:00:00Z",
                                   "completed_at": "2026-11-01T00:00:30Z",
                                   "labels": ["ubuntu-24.04"], "name": "first"}]}]
            if "/attempts/2/jobs" in endpoint:
                return [{"jobs": [{"status": "completed", "started_at": "2026-11-01T00:01:00Z",
                                   "completed_at": "2026-11-01T00:02:00Z",
                                   "labels": ["ubuntu-24.04"], "name": "rerun"}]}]
            raise AssertionError(endpoint)
        with patch("tools.budget.gh_json", side_effect=response):
            result = fallback_repository_usage(
                "owner/repo", datetime(2026, 11, 23, tzinfo=timezone.utc), linux_price=0.006
            )
        self.assertEqual(result["minutes"], 2)
        self.assertAlmostEqual(result["gross_usd"], 0.012)
        self.assertEqual(result["runs_seen"], 1)


if __name__ == "__main__":
    unittest.main()
