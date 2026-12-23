import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MERGE_SCRIPT = ROOT / "tools" / "merge.sh"


class MergeGateScriptTests(unittest.TestCase):
    def setUp(self):
        self.script = MERGE_SCRIPT.read_text(encoding="utf-8")

    def test_merge_script_passes_bash_syntax_check(self):
        import subprocess

        result = subprocess.run(
            ["bash", "-n", str(MERGE_SCRIPT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_merge_script_requires_exact_event_head_and_base(self):
        self.assertIn('EXPECTED_HEAD="${2:?expected event head SHA is required}"', self.script)
        self.assertIn('EXPECTED_BASE="${3:?expected event base SHA is required}"', self.script)
        self.assertIn('[[ "$HEAD" == "$EXPECTED_HEAD" ]] || fail', self.script)
        self.assertIn('[[ "$BASE_SHA" == "$EXPECTED_BASE" ]] || fail', self.script)

    def test_merge_script_rejects_stale_base_without_bot_branch_update(self):
        self.assertIn('CURRENT_MAIN_SHA="$(gh api "repos/$REPO/commits/main" --jq \'.sha\')"', self.script)
        self.assertIn('[[ "$CURRENT_MAIN_SHA" == "$EXPECTED_BASE" ]] || fail', self.script)
        self.assertIn("refresh from a maintainer-authored branch", self.script)
        self.assertNotIn("update_pr_branch_if_needed.sh", self.script)

    def test_already_merged_pr_is_idempotent_only_when_merge_is_on_main(self):
        self.assertIn('if [[ "$STATE" == "MERGED" ]]; then', self.script)
        self.assertIn('[[ "$HEAD" == "$EXPECTED_HEAD" ]] || fail', self.script)
        self.assertIn('[[ -n "$MERGED_AT" && -n "$MERGE_SHA" ]] || fail', self.script)
        self.assertIn('compare/$MERGE_SHA...main', self.script)
        self.assertIn('[[ "$BEHIND" == "0" ]] || fail', self.script)
        self.assertIn("idempotent success", self.script)

    def test_closed_unmerged_pr_fails_closed(self):
        self.assertIn('[[ "$STATE" == "OPEN" ]] || fail "PR is closed without a verified merge"', self.script)

    def test_final_merge_verification_rechecks_head_base_and_merge_ancestry(self):
        self.assertIn('[[ "$(jq -r \'.headRefOid\' <<<"$FINAL_VIEW")" == "$EXPECTED_HEAD" ]] || fail', self.script)
        self.assertIn('[[ "$(jq -r \'.baseRefOid\' <<<"$FINAL_VIEW")" == "$EXPECTED_BASE" ]] || fail', self.script)
        self.assertIn('[[ "$MERGED" == "MERGED" ]] || fail', self.script)
        self.assertIn('merged PR head differs from the validated event head', self.script)


if __name__ == "__main__":
    unittest.main()

    def test_merge_gate_leaves_head_ref_for_gateway_gh005_cleanup(self):
        self.assertIn('gh pr merge "$PR" --repo "$REPO" --auto --squash', self.script)
        self.assertNotIn("--delete-branch", self.script)
        self.assertNotIn("git push --delete", self.script)
        self.assertNotIn("DELETE /git/refs", self.script)
        capabilities = (ROOT / ".github" / "agent-capabilities.md").read_text(encoding="utf-8")
        self.assertIn("GH-005", capabilities)
        self.assertIn("main-guard", capabilities)
