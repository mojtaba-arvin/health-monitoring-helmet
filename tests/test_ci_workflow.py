import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


class CiWorkflowTests(unittest.TestCase):
    def test_draft_prs_do_not_start_t1_or_docs_ci(self):
        ci_pr = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        ci_docs = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        self.assertIn("github.event.pull_request.draft == false", ci_pr)
        self.assertIn("github.event.pull_request.draft == false", ci_docs)
        self.assertIn("types: [opened, ready_for_review, synchronize, reopened]", ci_pr)
        self.assertIn("ref: ${{ github.event.pull_request.head.sha }}", ci_pr)
        self.assertIn("Supervisor T0: just check", ci_pr)
        self.assertIn("just check", ci_pr)

    def test_contract_and_firmware_paths_are_not_excluded_from_t1(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        for path in ("proto/**", "contracts/**", "crates/**", "firmware/**"):
            self.assertIn(f"'{path}'", workflow)
        self.assertIn("'!docs/**'", workflow)
        self.assertIn("'!**/*.md'", workflow)
        self.assertIn("'!evidence/protocols/**'", workflow)

    def test_docs_only_changes_use_docs_workflow(self):
        workflow = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        self.assertIn("docs/**", workflow)
        self.assertIn("**/*.md", workflow)
        self.assertIn("Documentation integrity", workflow)
        self.assertIn("vars.CI_MODE == 'normal'", workflow)
        self.assertIn("vars.CI_MODE == 'lean'", workflow)
        self.assertIn("vars.CI_MODE == 'frozen'", workflow)
        self.assertIn("'ci-allow'", workflow)

    def test_lean_and_frozen_admission_requires_slot_one(self):
        workflow = (ROOT / ".github" / "workflows" / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("vars.CI_MODE == 'normal'", workflow)
        self.assertIn("vars.CI_MODE == 'lean' && contains(github.event.pull_request.labels.*.name, 'ci-slot-1')", workflow)
        self.assertIn("vars.CI_MODE == 'frozen' && contains(github.event.pull_request.labels.*.name, 'ci-allow') && contains(github.event.pull_request.labels.*.name, 'ci-slot-1')", workflow)

    def test_ci_slot_policy_recorded_as_superseding_adr(self):
        adr = (ROOT / "docs" / "adr" / "0014-owner-scope-and-ci-admission.md").read_text(encoding="utf-8")
        self.assertIn("Supersedes: ADR 0001", adr)
        self.assertIn("ci-slot-1", adr)
        self.assertIn("ci-slot-2", adr)
        self.assertIn("Unverified mode admits no new T1 work", adr)
        self.assertIn("Issue #4", adr)

    def test_plan_seeder_runs_only_on_main_with_least_privilege(self):
        workflow = (WORKFLOWS / "seed-plan.yml").read_text(encoding="utf-8")
        self.assertIn("branches: [main]", workflow)
        self.assertIn("issues: write", workflow)
        self.assertIn("pull-requests: read", workflow)
        self.assertIn("python3 tools/seed-plan.py", workflow)
        self.assertIn("--task M0-BOOTSTRAP --close", workflow)
        self.assertIn("--task M0-ENTRY --close", workflow)
        self.assertNotIn("pull_request:", workflow)

    def test_each_workflow_reads_ci_mode(self):
        ci_pr = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        ci_docs = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        main_guard = (WORKFLOWS / "main-guard.yml").read_text(encoding="utf-8")
        self.assertIn("vars.CI_MODE", ci_pr)
        self.assertIn("CI_MODE:", ci_docs)
        self.assertFalse((WORKFLOWS / "budget-guard.yml").exists())
        self.assertIn("CI_MODE:", main_guard)


if __name__ == "__main__":
    unittest.main()class CiWorkflowTests(unittest.TestCase):
    def test_draft_prs_skip_t1_and_exact_head_is_checked(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("github.event.pull_request.draft == false", workflow)
        self.assertIn("types: [opened, ready_for_review, synchronize, reopened]", workflow)
        self.assertIn("ref: ${{ github.event.pull_request.head.sha }}", workflow)
        self.assertIn("Supervisor T0: just check", workflow)
        self.assertIn("bash tools/ci_check.sh", workflow)
        self.assertIn("name: t1", workflow)

    def test_all_pull_requests_keep_a_lightweight_required_check(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("pull_request:", workflow)
        self.assertNotIn("paths:", workflow)
        self.assertIn("Classify changed paths", workflow)
        self.assertIn("steps.classify.outputs.docs_only != 'true'", workflow)
        self.assertIn("Documentation-only required-check result", workflow)

    def test_cache_is_lockfile_and_toolchain_keyed(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("actions/cache@", workflow)
        self.assertIn("hashFiles('Cargo.lock')", workflow)
        self.assertIn("rust-1.83.0", workflow)
        self.assertIn("target", workflow)

    def test_no_apt_or_redundant_post_check_steps(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertNotIn("apt-get update", workflow)
        self.assertNotIn("Install just", workflow)
        self.assertNotIn("Manifest-generated result tables", workflow)
        self.assertNotIn("Documentation integrity", workflow)

    def test_workflow_does_not_add_push_trigger_or_cancel_active_checks(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertNotIn("  push:", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn("github.event.pull_request.head.sha", workflow)

    def test_docs_workflow_remains_a_separate_required_validation_path(self):
        workflow = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        self.assertIn("docs/**", workflow)
        self.assertIn("**/*.md", workflow)
        self.assertIn("Documentation integrity", workflow)
        self.assertIn("Requirements and hazard traceability", workflow)

    def test_lean_and_frozen_admission_requires_slot_one(self):
        workflow = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("vars.CI_MODE == 'normal'", workflow)
        self.assertIn("vars.CI_MODE == 'lean' && contains(github.event.pull_request.labels.*.name, 'ci-slot-1')", workflow)
        self.assertIn("vars.CI_MODE == 'frozen' && contains(github.event.pull_request.labels.*.name, 'ci-allow') && contains(github.event.pull_request.labels.*.name, 'ci-slot-1')", workflow)

    def test_plan_seeder_runs_only_on_main_with_least_privilege(self):
        workflow = (WORKFLOWS / "seed-plan.yml").read_text(encoding="utf-8")
        self.assertIn("branches: [main]", workflow)
        self.assertIn("issues: write", workflow)
        self.assertIn("pull-requests: read", workflow)
        self.assertIn("python3 tools/seed-plan.py", workflow)
        self.assertIn("--task M0-BOOTSTRAP --close", workflow)
        self.assertIn("--task M0-ENTRY --close", workflow)
        self.assertNotIn("pull_request:", workflow)

    def test_ci_mode_remains_wired_into_admission_controls(self):
        ci_pr = (WORKFLOWS / "ci-pr.yml").read_text(encoding="utf-8")
        ci_docs = (WORKFLOWS / "ci-docs.yml").read_text(encoding="utf-8")
        main_guard = (WORKFLOWS / "main-guard.yml").read_text(encoding="utf-8")
        self.assertIn("vars.CI_MODE", ci_pr)
        self.assertIn("vars.CI_MODE", ci_docs)
        self.assertIn("CI_MODE:", main_guard)
        self.assertFalse((WORKFLOWS / "budget-guard.yml").exists())


if __name__ == "__main__":
    unittest.main()
