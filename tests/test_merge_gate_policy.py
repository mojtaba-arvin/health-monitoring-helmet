from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class MergeGatePolicyTests(unittest.TestCase):
    def test_docs_only_merge_uses_exact_head_automated_checks_not_manual_attestation(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertNotIn("t0-passed", merge_script)
        self.assertNotIn("helmet-t0:", merge_script)
        self.assertNotIn("T0_COMMENT", merge_script)
        self.assertIn('require_workflow "ci-pr" "t1"', merge_script)
        self.assertIn('require_workflow "ci-docs" "docs"', merge_script)

    def test_code_changes_still_require_automated_supervisor_t0(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertIn('$requires_code == 0 or $name != "ci-pr" or $job != "t1"', merge_script)
        self.assertIn('Supervisor T0: just check', merge_script)

    def test_exact_head_reuse_requires_prior_executed_supervisor_t0(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertIn('Detect prior successful exact-head T1 check', merge_script)
        self.assertIn('baseRefOid', merge_script)
        self.assertIn('PRIOR_RUN_IDS', merge_script)
        self.assertIn('PRIOR_T0_OK', merge_script)
        self.assertIn('exact-head reuse has no prior same-PR/head/base T1 run with executed Supervisor T0 evidence', merge_script)

    def test_authorized_merge_waits_for_ci_pr_even_for_docs_only_changes(self):
        workflow = (ROOT / ".github" / "workflows" / "authorized-merge.yml").read_text()
        self.assertNotIn('[[ "$workflow" == "ci-pr" && "$NEED_CODE" -eq 0 ]] && continue', workflow)
        self.assertIn('for workflow in ci-pr ci-docs; do', workflow)


if __name__ == "__main__":
    unittest.main()
