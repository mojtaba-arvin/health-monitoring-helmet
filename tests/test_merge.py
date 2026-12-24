import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "merge.sh"


class MergeScriptTests(unittest.TestCase):
    def setUp(self):
        self.script = SCRIPT.read_text(encoding="utf-8")

    def test_lock_serializes_concurrent_runs_and_cleans_up(self):
        self.assertIn('LOCK_DIR="${ROOT}/.orchestrator/merge.lock.d"', self.script)
        self.assertIn('mkdir "$LOCK_DIR"', self.script)
        self.assertIn("trap cleanup_lock EXIT INT TERM", self.script)

    def test_script_requires_exact_event_head_and_base(self):
        self.assertIn('EXPECTED_HEAD="${2:?expected event head SHA is required}"', self.script)
        self.assertIn('EXPECTED_BASE="${3:?expected event base SHA is required}"', self.script)
        self.assertIn('[[ "$HEAD" == "$EXPECTED_HEAD" ]] || fail', self.script)
        self.assertIn('[[ "$BASE_SHA" == "$EXPECTED_BASE" ]] || fail', self.script)

    def test_stale_base_fails_closed_without_bot_branch_update(self):
        self.assertIn('[[ "$BASE_SHA" == "$EXPECTED_BASE" ]] || fail', self.script)
        self.assertIn('[[ "$CURRENT_MAIN_SHA" == "$EXPECTED_BASE" ]] || fail', self.script)
        self.assertIn("PR base is stale relative to current main", self.script)
        self.assertNotIn("tools/update_pr_branch_if_needed.sh", self.script)

    def test_mergeability_is_checked_before_squash_merge(self):
        preflight = self.script.index('MERGEABLE="$(gh api "repos/$REPO/pulls/$PR" --jq')
        merge = self.script.index('gh pr merge "$PR" --repo "$REPO" --auto --squash')
        self.assertLess(preflight, merge)
        self.assertIn('[[ "$MERGEABLE" == "true" ]] || fail', self.script)

    def test_exact_head_workflows_are_revalidated_before_merge(self):
        validation = self.script.index('require_workflow "ci-pr"')
        merge = self.script.index('gh pr merge "$PR" --repo "$REPO" --auto --squash')
        self.assertLess(validation, merge)
        self.assertIn('require_workflow "ci-pr"', self.script)
        self.assertIn('require_workflow "ci-docs"', self.script)

    def test_closed_unmerged_pr_fails_closed(self):
        self.assertIn('[[ "$STATE" == "OPEN" ]] || fail "PR is closed without a verified merge"', self.script)

    def test_already_merged_pr_is_idempotent_and_requires_main_ancestry(self):
        self.assertIn('if [[ "$STATE" == "MERGED" ]]; then', self.script)
        self.assertIn('[[ "$HEAD" == "$EXPECTED_HEAD" ]] || fail', self.script)
        self.assertIn('compare/$MERGE_SHA...main', self.script)
        self.assertIn('[[ "$BEHIND" == "0" ]] || fail', self.script)
        self.assertIn("idempotent success", self.script)

    def test_script_is_squash_only_and_never_force_pushes(self):
        self.assertIn('gh pr merge "$PR" --repo "$REPO" --auto --squash', self.script)
        self.assertNotIn("--delete-branch", self.script)
        self.assertNotIn("git push --delete", self.script)
        self.assertNotIn("--admin", self.script)
        self.assertNotIn("--force", self.script)
        self.assertNotIn("git push --force", self.script)

    def test_native_auto_merge_is_requested_only_after_exact_head_gate_and_pending_is_valid(self):
        request = self.script.index('gh pr merge "$PR" --repo "$REPO" --auto --squash')
        self.assertLess(self.script.index('[[ "$MERGEABLE" == "true" ]]'), request)
        self.assertIn('autoMergeRequest', self.script)
        self.assertIn('native squash Auto-merge enabled', self.script)
        self.assertIn('GitHub left the PR open without an enabled Auto-merge request', self.script)
        self.assertIn('gh api "repos/$REPO/compare/$MERGE_SHA...main"', self.script)


if __name__ == "__main__":
    unittest.main()
