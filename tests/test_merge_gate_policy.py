import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class MergeGatePolicyTests(unittest.TestCase):
    def test_docs_only_merge_uses_exact_head_automated_checks_not_manual_attestation(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertNotIn("t0-passed", merge_script)
        self.assertNotIn("helmet-t0:", merge_script)
        self.assertNotIn("T0_COMMENT", merge_script)
        self.assertIn('require_workflow "ci-pr" ".github/workflows/ci-pr.yml" "pull_request" "t1"', merge_script)
        self.assertIn('require_workflow "ci-docs" ".github/workflows/ci-docs.yml" "pull_request" "docs"', merge_script)

    def test_code_changes_still_require_automated_supervisor_t0(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertIn('$requires_code == 0 or $path != ".github/workflows/ci-pr.yml" or $job != "t1"', merge_script)
        self.assertIn('Supervisor T0: just check', merge_script)

    def test_exact_head_reuse_requires_prior_executed_supervisor_t0(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertIn('Detect prior successful exact-head T1 check', merge_script)
        self.assertIn('baseRefOid', merge_script)
        self.assertIn('PRIOR_RUN_IDS', merge_script)
        self.assertIn('PRIOR_T0_OK', merge_script)
        self.assertIn('exact-head reuse has no prior same-PR/head/base T1 run with executed Supervisor T0 evidence', merge_script)

    def test_authorized_merge_is_completion_driven_and_does_not_poll(self):
        workflow = (ROOT / ".github" / "workflows" / "authorized-merge-v2.yml").read_text()
        self.assertIn("workflow_run:", workflow)
        self.assertIn('- "ci-pr"', workflow)
        self.assertIn('- "supply-chain"', workflow)
        self.assertIn('- "container-image"', workflow)
        self.assertIn('- "Branch name enforcement"', workflow)
        self.assertIn("types: [completed]", workflow)
        self.assertNotIn("pull_request_target:", workflow)
        self.assertNotIn("sleep 10", workflow)
        self.assertNotIn("seq 1 150", workflow)
        self.assertIn("github.event.workflow_run.head_sha", workflow)
        self.assertIn('tools/merge.sh "$PR_NUMBER" "$HEAD_SHA" "$BASE_SHA"', workflow)

    def test_authorized_merge_requires_exact_head_base_and_successful_workflows(self):
        workflow = (ROOT / ".github" / "workflows" / "authorized-merge-v2.yml").read_text()
        self.assertIn('.head.sha == $head', workflow)
        self.assertIn('.base.ref == "main"', workflow)
        self.assertIn('.github/workflows/ci-pr.yml:pull_request', workflow)
        self.assertIn('.github/workflows/commit-identity.yml:pull_request_target', workflow)
        self.assertIn('.github/workflows/branch-name-enforcement.yml:pull_request', workflow)
        self.assertIn('if [[ "$NEED_DOCS" -eq 1 ]]; then', workflow)
        self.assertIn('check_state ".github/workflows/ci-docs.yml" "pull_request"', workflow)
        self.assertIn('any(.pull_requests[]?; .number == ($pr | tonumber) and .base.sha == $base)', workflow)
        self.assertIn('later workflow completion will re-evaluate this PR', workflow)

    def test_authorized_merge_keeps_docs_only_and_code_path_classification(self):
        workflow = (ROOT / ".github" / "workflows" / "authorized-merge-v2.yml").read_text()
        self.assertIn("NEED_DOCS=0", workflow)
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertIn("REQUIRES_CODE=0", merge_script)
        self.assertIn("REQUIRES_DOCS=0", merge_script)
        self.assertIn("NEED_DOCS=0", workflow)
        self.assertIn('if [[ "$NEED_DOCS" -eq 1 ]]; then', workflow)

    def test_authorized_merge_serializes_per_source_head_after_static_job_admission(self):
        workflow = (ROOT / ".github" / "workflows" / "authorized-merge-v2.yml").read_text()
        self.assertNotIn("concurrency:", workflow.split("jobs:", 1)[0])
        job = workflow.split("jobs:", 1)[1].split("steps:", 1)[0]
        self.assertIn("concurrency:\n      group: helmet-authorized-merge-${{ github.event.workflow_run.head_sha }}\n      cancel-in-progress: false", job)
        self.assertIn("${{ github.event.workflow_run.head_sha }}", job)
        self.assertNotIn("helmet-authorized-merge-global", workflow)
        self.assertIn("runs-on: ubuntu-latest", job)
        self.assertNotIn("if:", job)
        self.assertIn("Ignore unsuccessful source workflow completions", workflow)
        self.assertIn("if: ${{ github.event.workflow_run.conclusion != 'success' }}", workflow)
        self.assertIn("if: ${{ github.event.workflow_run.conclusion == 'success' }}", workflow)

        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertIn('LOCK_WAIT_SECONDS="${MERGE_LOCK_WAIT_SECONDS:-240}"', merge_script)
        self.assertIn('[[ "$LOCK_WAIT_SECONDS" =~ ^[0-9]+$ ]]', merge_script)
        self.assertIn('for ((elapsed=0; elapsed<=LOCK_WAIT_SECONDS; elapsed+=2)); do', merge_script)
        self.assertIn('if mkdir "$LOCK_DIR" 2>/dev/null; then', merge_script)
        self.assertIn('sleep 2', merge_script)

    def test_authorized_gate_requests_native_auto_merge_instead_of_manual_merge(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertIn('gh pr merge "$PR" --repo "$REPO" --auto --squash', merge_script)
        self.assertIn('autoMergeRequest', merge_script)
        self.assertNotIn("--delete-branch", merge_script)
        self.assertNotIn("git push --delete", merge_script)
        self.assertNotIn("DELETE /git/refs", merge_script)
        adr = (ROOT / "docs" / "adr" / "0004-agent-merge-authority.md").read_text()
        self.assertIn("Native GitHub Auto-merge is enabled at repository level", adr)
        self.assertNotIn("Auto-merge remains disabled.", adr)

    def test_native_auto_merge_is_requested_only_after_exact_head_and_required_ci_admission(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        exact_head = merge_script.index('[[ "$HEAD" == "$EXPECTED_HEAD" ]] || fail')
        ci_gate = merge_script.index('require_workflow "ci-pr" ".github/workflows/ci-pr.yml" "pull_request" "t1"')
        mergeability = merge_script.index('[[ "$MERGEABLE" == "true" ]] || fail')
        auto_merge = merge_script.index('gh pr merge "$PR" --repo "$REPO" --auto --squash')
        self.assertLess(exact_head, ci_gate)
        self.assertLess(ci_gate, mergeability)
        self.assertLess(mergeability, auto_merge)
        self.assertIn('if [[ "$MERGED" == "OPEN" ]]; then', merge_script)
        self.assertIn('[[ "$AUTO_MERGE" == "true" ]] || fail', merge_script)


    def test_branch_retirement_policy_matches_approved_auto_delete_decision(self):
        policy_paths = [
            ROOT / ".github" / "agent-capabilities.md",
            ROOT / "skills" / "branch-lifecycle-governance" / "SKILL.md",
            ROOT / "docs" / "spec" / "AGENT-ORCHESTRATION.md",
            ROOT / "docs" / "adr" / "0004-agent-merge-authority.md",
        ]
        for path in policy_paths:
            content = path.read_text()
            self.assertIn("delete_branch_on_merge=true", content, str(path))
            self.assertIn("Gateway GH-005", content, str(path))
            self.assertNotIn("must be `false`", content, str(path))
            self.assertNotIn("request an administrator to disable", content, str(path))

        plan = json.loads((ROOT / "docs" / "plan" / "tasks" / "m4-plan-maintenance.json").read_text())
        retirement = next(item for item in plan["tasks"] if item.get("issue") == 1301)
        self.assertEqual("verified", retirement["status"])
        self.assertEqual("COMPLETE", retirement["execution_readiness"])
        self.assertFalse(retirement["human_gate"])
        self.assertFalse(retirement["mandatory_gate"])
        self.assertIn("automatic deletion of merged PR heads is accepted", retirement["description"])


    def test_dependabot_admission_requires_author_ref_labels_same_repo_and_main(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        workflow = (ROOT / ".github" / "workflows" / "authorized-merge-v2.yml").read_text()
        for fragment in (
            "dependabot[bot])",
            '[[ "$HEAD_REF" == dependabot/* ]]',
            'index("dependencies") != null',
            'index("allow-automation-commits") != null',
            '[[ "$HEAD_REPO" == "$REPO" ]]',
            '== "main"',
        ):
            self.assertIn(fragment, merge_script)
        self.assertIn('.user.login == "dependabot[bot]" and', workflow)
        self.assertIn('(.head.ref | startswith("dependabot/"))', workflow)
        self.assertIn('has_label("dependencies")', workflow)
        self.assertIn('has_label("allow-automation-commits")', workflow)

    def test_dependabot_path_requires_supply_chain_and_has_no_task_issue_bypass(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        workflow = (ROOT / ".github" / "workflows" / "authorized-merge-v2.yml").read_text()
        self.assertIn('if [[ "$IS_DEPENDABOT" -eq 1 ]]; then\n  NEED_SUPPLY_CHAIN=1', merge_script)
        self.assertIn('[[ -z "$ISSUES" ]] || fail "Dependabot PRs must not close task Issues"', merge_script)
        self.assertIn('if [[ "$AUTHOR" == "dependabot[bot]" ]]; then\n            NEED_SUPPLY_CHAIN=1', workflow)

    def test_path_applicable_workflows_are_required_by_exact_workflow_path(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        workflow = (ROOT / ".github" / "workflows" / "authorized-merge-v2.yml").read_text()
        for path in (
            ".github/workflows/branch-name-enforcement.yml",
            ".github/workflows/supply-chain.yml",
            ".github/workflows/container-image.yml",
            ".github/workflows/ci-central-container.yml",
            ".github/workflows/firmware-matrix.yml",
            ".github/workflows/ci-responder-e2e.yml",
            ".github/workflows/kicad-reference-designs.yml",
        ):
            self.assertIn(path, merge_script)
            self.assertIn(path, workflow)
        self.assertIn(".path == $path", merge_script)
        self.assertIn(".path == $path", workflow)

    def test_firmware_matrix_requires_plan_and_every_build_but_not_release_signing(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertIn('.name == "plan"', merge_script)
        self.assertIn('startswith("build (")', merge_script)
        self.assertIn("all($builds[];", merge_script)
        self.assertIn("release-only signing is not a PR job", merge_script)

    def test_pending_skipped_missing_and_failed_required_evidence_fails_closed(self):
        merge_script = (ROOT / "tools" / "merge.sh").read_text()
        self.assertIn('RUN_STATUS" == "completed" && "$RUN_CONCLUSION" == "success"', merge_script)
        self.assertIn('.status == "completed" and .conclusion == "success"', merge_script)
        self.assertIn('has no run for this exact PR/head/base', merge_script)
        self.assertIn('required workflow $LABEL is $RUN_STATUS/$RUN_CONCLUSION', merge_script)


    def test_authorized_merge_resolves_pr_from_exact_open_head_inventory(self):
        workflow = (ROOT / ".github" / "workflows" / "authorized-merge-v2.yml").read_text()
        self.assertIn('gh api --paginate "repos/$GH_REPO/pulls?state=open&per_page=100"', workflow)
        self.assertIn("python tools/eligible_pr.py --repo", workflow)
        self.assertIn('case "$RESOLUTION_STATUS" in', workflow)
        self.assertIn("ambiguous)", workflow)
        self.assertIn("No eligible open PR targets this exact head", workflow)
        self.assertNotIn('commits/$HEAD_SHA/pulls', workflow)



if __name__ == "__main__":
    unittest.main()
