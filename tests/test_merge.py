import subprocess
import unittest
from pathlib import Path
class MergeScriptTests(unittest.TestCase):
    def test_script_is_fail_closed_and_squash_only(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail",text)
        self.assertIn("--squash --delete-branch",text)
        self.assertIn("Supervisor T0: just check", text)
        self.assertIn("code changes also require supervisor T0", text)
        self.assertIn('PR changes no files', text)
        self.assertIn('tools/update_pr_branch_if_needed.sh', text)
        self.assertIn("requested safe update", (Path(__file__).resolve().parents[1]/"tools"/"update_pr_branch_if_needed.sh").read_text(encoding="utf-8"))
        self.assertIn("rerun exact-head CI after base update",text)
        self.assertIn('require_workflow "ci-pr" "t1"', text)
        self.assertIn('require_workflow "ci-docs" "docs"', text)
        self.assertIn('conclusion == "success"', text)
        self.assertIn('runs/$RUN_ID/jobs', text)
        self.assertIn('last | .id', text)
        self.assertIn('event == "pull_request"', text)
        self.assertIn('head_sha == $head', text)
        self.assertIn("research",text)
        self.assertIn("declared ADR",text)

    def test_safe_branch_update_precedes_bounded_mergeability_preflight(self):
        text = (Path(__file__).resolve().parents[1] / "tools" / "merge.sh").read_text(encoding="utf-8")
        update = text.index('bash "$ROOT/tools/update_pr_branch_if_needed.sh"')
        poll = text.index('for attempt in $(seq 1 12)')
        self.assertLess(update, poll)
        self.assertIn('sleep 5', text)
        self.assertIn('GitHub REST did not confirm mergeability after safe branch update', text)
        self.assertNotIn('GitHub REST has not confirmed the PR is mergeable', text)

    def test_merge_script_has_valid_bash_syntax(self):
        script = Path(__file__).resolve().parents[1] / "tools" / "merge.sh"
        result = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_safety_paths_do_not_require_peer_review(self):
        text = (Path(__file__).resolve().parents[1] / "tools" / "merge.sh").read_text(encoding="utf-8")
        self.assertNotIn("agent-independent-review", text)
        self.assertNotIn("reviewer_id", text)
        self.assertNotIn("SAFETY=0", text)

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

    def test_code_prs_require_exact_head_automated_supervisor_t0(self):
        root = Path(__file__).resolve().parents[1]
        text = (root / "tools" / "merge.sh").read_text(encoding="utf-8")
        workflow = (root / ".github" / "workflows" / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn('$requires_code == 0 or $name != "ci-pr" or $job != "t1"', text)
        self.assertIn("Supervisor T0: just check", text)
        self.assertIn("ref: ${{ github.event.pull_request.head.sha }}", workflow)
        self.assertIn('test "$actual_head" = "$EXPECTED_HEAD_SHA"', workflow)
        self.assertIn("bash tools/ci_check.sh", workflow)

    def test_base_update_invalidates_t0_evidence(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("rerun exact-head CI after base update",text)

    def test_native_blockers_must_be_closed_before_merge(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("blockedBy", text)
        self.assertIn("BLOCKER_STATE", text)
        self.assertIn("blocked by open Issue", text)

    def test_merge_ignores_legacy_human_gate_labels(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("Legacy human-gate labels are ignored", text)
        self.assertNotIn("human_approval.py", text)

    def test_research_issue_requires_adr_in_diff(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("research",text)
        self.assertIn("declared ADR",text)

    def test_script_serializes_merges(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn('mkdir "$LOCK_DIR"', text)
        self.assertIn("trap cleanup_lock EXIT INT TERM", text)
        self.assertNotIn("flock", text)

    def test_research_adr_paths_are_limited_to_paths_owned_section(self):
        script = (Path(__file__).resolve().parents[1] / "tools" / "merge.sh").read_text(encoding="utf-8")
        self.assertIn("extract_owned_paths", script)
        self.assertIn("extract_owned_paths | grep -Eo", script)
        body = """## Context

See docs/adr/0010-hardware-selection.md for disjoint ownership.

## Paths owned

- docs/adr/0022-power-and-brownout-lifecycle.md
- docs/plan/plan.yaml

## Milestone
M4
"""
        awk = r'tolower($0) ~ /^##[[:space:]]+paths owned[[:space:]]*$/ { owned=1; next } /^##[[:space:]]+/ { owned=0 } owned { print }'
        result = subprocess.run(["awk", awk], input=body, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("docs/adr/0022-power-and-brownout-lifecycle.md", result.stdout)
        self.assertNotIn("docs/adr/0010-hardware-selection.md", result.stdout)


    def test_research_issue_without_owned_adr_fails_closed(self):
        text = (Path(__file__).resolve().parents[1] / "tools" / "merge.sh").read_text(encoding="utf-8")
        self.assertIn('[[ -n "$ADR_PATHS" ]] || fail "research Issue #$ISSUE has no declared ADR path"', text)

if __name__=="__main__": unittest.main()
