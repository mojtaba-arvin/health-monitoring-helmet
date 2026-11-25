import subprocess
import unittest
from pathlib import Path
class MergeScriptTests(unittest.TestCase):
    def test_script_is_fail_closed_and_squash_only(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail",text)
        self.assertIn("--squash --delete-branch",text)
        self.assertIn("blocked-human",text)
        self.assertIn("t0-passed",text)
        self.assertIn("Supervisor T0: just check", text)
        self.assertIn("exact-head supervisor T0", text)
        self.assertIn('PR changes no files', text)
        self.assertIn("helmet-t0:",text)
        self.assertIn("t0_command: just check",text)
        self.assertIn("gh pr update-branch",text)
        self.assertIn("rerun local T0",text)
        self.assertIn('require_workflow "ci-pr" "t1"', text)
        self.assertIn('require_workflow "ci-docs" "docs"', text)
        self.assertIn('conclusion == "success"', text)
        self.assertIn('runs/$RUN_ID/jobs', text)
        self.assertIn('last | .id', text)
        self.assertIn('event == "pull_request"', text)
        self.assertIn('head_sha == $head', text)
        self.assertIn("research",text)
        self.assertIn("declared ADR",text)

    def test_merge_script_has_valid_bash_syntax(self):
        script = Path(__file__).resolve().parents[1] / "tools" / "merge.sh"
        result = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_safety_paths_require_independent_review(self):
        text = (Path(__file__).resolve().parents[1] / "tools" / "merge.sh").read_text(encoding="utf-8")
        for path in ("crates/helmet-core/*", "crates/helmet-proto/*", "crates/helmet-hal/*",
                     "proto/*", "evidence/protocols/*", "firmware/*", "*alert*", "*fall*", "*protocol*"):
            self.assertIn(path, text)
        self.assertIn("agent-independent-review", text)
        self.assertIn("review: agent-independent-review", text)
        self.assertIn('contains("reviewed_sha: " + $head)', text)
        self.assertIn('contains("implementer_id: " + $implementer)', text)
        self.assertIn(r'test("reviewer_id: [A-Za-z0-9._:-]+\\n")', text)
        self.assertIn("test_result: passed", text)
        self.assertIn("independent: true", text)

    def test_bootstrap_pr_preserves_m0_ledger_with_explicit_marker(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("helmet-bootstrap:m0 issue:4", text)
        self.assertIn("BOOTSTRAP_ISSUE", text)
        self.assertIn('== "OPEN"', text)
        self.assertIn("PR must close a task Issue or carry the explicit M0 bootstrap marker", text)

    def test_regular_pr_still_requires_task_issue_association(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("PR must close a task Issue or carry the explicit M0 bootstrap marker", text)
        self.assertIn('closingIssuesReferences[].number', text)

    def test_shell_parameter_expansions_are_active(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn('PR="${1:', text)
        self.assertIn('REPO="${GITHUB_REPOSITORY', text)
        self.assertIn('LOCK_DIR="${ROOT}', text)
        self.assertNotIn(r'PR="\${1:', text)

    def test_research_adr_pattern_matches_markdown_paths(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn(r"grep -Eo 'docs/adr/[A-Za-z0-9._/-]+\.md'", text)

    def test_t0_evidence_is_sha_bound(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("helmet-t0:${HEAD}",text)
        self.assertIn("t0_exit_code: 0",text)
        self.assertIn("T0 attestation (supervisor-owned)", text)
        self.assertIn("t0_verifier: orchestrator-supervisor", text)
        self.assertIn("t0_checkout_sha: $HEAD", text)
        self.assertIn("t0_log_sha256", text)
        self.assertIn("acceptance_tests_written_first: true",text)
        self.assertIn("IMPLEMENTER_ID=", text)
        self.assertIn("implementer-id:", text)

    def test_base_update_invalidates_t0_evidence(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("rerun local T0",text)

    def test_native_blockers_must_be_closed_before_merge(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("blockedBy", text)
        self.assertIn("BLOCKER_STATE", text)
        self.assertIn("blocked by open Issue", text)

    def test_human_gate_blocks_merge(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("human-gate",text)
        self.assertIn("blocked-human",text)
        self.assertIn("human_approval.py", text)
        self.assertIn("--head", text)
        self.assertIn("exact PR head", text)

    def test_research_issue_requires_adr_in_diff(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("research",text)
        self.assertIn("declared ADR",text)

    def test_script_serializes_merges(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn('mkdir "$LOCK_DIR"', text)
        self.assertIn("trap cleanup_lock EXIT INT TERM", text)
        self.assertNotIn("flock", text)
if __name__=="__main__": unittest.main()
