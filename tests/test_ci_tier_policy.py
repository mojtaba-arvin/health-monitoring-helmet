import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CiTierPolicyTests(unittest.TestCase):
    def test_tier_slot_limits_match_fifo_t1_queue_and_higher_tier_concurrency(self):
        policy = json.loads((ROOT / ".orchestrator/ci_slots.json").read_text(encoding="utf-8"))
        tiers = policy["tiers"]
        self.assertEqual(tiers["t1"]["max_concurrent_runs"], policy["max_slots"])
        self.assertEqual(tiers["t2"]["max_concurrent_runs"], 1)
        self.assertEqual(tiers["t3"]["max_concurrent_runs"], 1)
        self.assertNotEqual(tiers["t2"]["concurrency_group"], tiers["t3"]["concurrency_group"])
        self.assertEqual(tiers["t1"]["queue"], "github-actions-run-id-fifo")
        self.assertEqual(tiers["t1"]["queue_source"], "ci-pr check suites and check runs")
        self.assertIn("workflow-start repository-variable snapshot", tiers["t1"]["queue_policy"])
        self.assertNotIn("Actions Variables API", tiers["t1"]["queue_policy"])
        workflow = (ROOT / ".github/workflows/ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("python3 tools/ci_t1_queue.py wait", workflow)
        self.assertNotIn("group: ci-t1-", workflow)

    def test_tier2_is_manual_or_explicitly_enabled_schedule_only(self):
        workflow = (ROOT / ".github/workflows/ci-tier2.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("schedule:", workflow)
        self.assertIn("CI_TIER2_SCHEDULE_ENABLED == 'true'", workflow)
        self.assertIn("ci-tier2", workflow)
        self.assertIn("EXPECTED_HEAD_SHA", workflow)
        self.assertIn("EXPECTED_BASE_SHA", workflow)
        self.assertNotIn("\n  pull_request:", workflow)
        self.assertNotIn("\n  push:", workflow)
        self.assertIn("cancel-in-progress: false", workflow)

    def test_t1_delegates_overlapping_documentation_checks_to_ci_docs(self):
        workflow = (ROOT / ".github/workflows/ci-pr.yml").read_text(encoding="utf-8")
        check_script = (ROOT / "tools/ci_check.sh").read_text(encoding="utf-8")
        self.assertIn("docs_changed: ${{ steps.paths.outputs.docs_changed }}", workflow)
        self.assertIn('DOCS_CHECKED_SEPARATELY: ${{ needs.classify.outputs.docs_changed }}', workflow)
        self.assertIn('bash tools/ci_check.sh "$T1_SUITE" "$DOCS_CHECKED_SEPARATELY"', workflow)
        self.assertIn('if [[ "$DOCS_CHECKED_SEPARATELY" != "true" ]]', check_script)

    def test_tier3_is_manual_only_and_provenance_bound(self):
        workflow = (ROOT / ".github/workflows/ci-tier3.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("environment: tier3-acceptance", workflow)
        self.assertIn("source_sha", workflow)
        self.assertIn("manifest_path", workflow)
        self.assertIn("authorization_reference", workflow)
        self.assertIn('run.get("commit_sha") != source_sha', workflow)
        self.assertIn('run.get("conclusion") != "success"', workflow)
        self.assertNotIn("\n  pull_request:", workflow)
        self.assertNotIn("\n  push:", workflow)
        self.assertIn("cancel-in-progress: false", workflow)


if __name__ == "__main__":
    unittest.main()
