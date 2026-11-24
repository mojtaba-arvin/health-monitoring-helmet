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
    unittest.main()
