import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from tools.budget import BudgetError, fallback_repository_minutes, mode_for, parse_actions_minutes
class BudgetTests(unittest.TestCase):
    def test_mode_thresholds(self):
        self.assertEqual(mode_for(600,1000),"normal")
        self.assertEqual(mode_for(601,1000),"lean")
        self.assertEqual(mode_for(850,1000),"lean")
        self.assertEqual(mode_for(851,1000),"frozen")
    def test_parse_actions_minutes_only(self):
        self.assertEqual(parse_actions_minutes({"usageItems":[{"product":"Actions","unitType":"minutes","quantity":123},{"product":"Packages","unitType":"gigabytes","quantity":8}]}),123)
    def test_non_finite_or_negative_usage_fails_closed(self):
        for quantity in ("nan", float("inf"), -1):
            with self.subTest(quantity=quantity), self.assertRaises(BudgetError):
                parse_actions_minutes({"usageItems":[{"product":"Actions","unitType":"minutes","quantity":quantity}]})
    def test_fallback_counts_all_rerun_attempts(self):
        def response(args, token=None):
            endpoint=args[-1]
            if endpoint.startswith("repos/owner/repo/actions/runs?"):
                return [{"workflow_runs":[{"id":7,"run_attempt":2}]}]
            if "/attempts/1/jobs" in endpoint:
                return [{"jobs":[{"status":"completed","started_at":"2026-11-01T00:00:00Z","completed_at":"2026-11-01T00:00:30Z","labels":["ubuntu-24.04"],"name":"first"}]}]
            if "/attempts/2/jobs" in endpoint:
                return [{"jobs":[{"status":"completed","started_at":"2026-11-01T00:01:00Z","completed_at":"2026-11-01T00:02:00Z","labels":["ubuntu-24.04"],"name":"rerun"}]}]
            raise AssertionError(endpoint)
        with patch("tools.budget.gh_json", side_effect=response):
            result=fallback_repository_minutes("owner/repo",datetime(2026,11,23,tzinfo=timezone.utc))
        self.assertEqual(result["minutes"],2)
        self.assertEqual(result["runs_seen"],1)
    def test_empty_usage_items_fail_closed(self):
        with self.assertRaisesRegex(BudgetError, "no Actions minute"):
            parse_actions_minutes({"usageItems":[]})
    def test_invalid_billing_shape_fails(self):
        with self.assertRaises(BudgetError): parse_actions_minutes({"items":[]})
if __name__=="__main__": unittest.main()
