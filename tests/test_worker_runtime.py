import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from tools import worker_runtime
from tools.worker_runtime import (OrchestratorError, budget_allowed, path_is_owned, requires_t1, validate_worker_report, t0_evidence_comment, worker_command, task_pr_labels, cleanup_worktree, create_or_resume_worktree)

class WorkerRuntimeTests(unittest.TestCase):

    def test_path_ownership_uses_directory_boundaries(self):
        self.assertTrue(path_is_owned("crates/helmet-core/src/lib.rs", ["crates/helmet-core/"]))
        self.assertFalse(path_is_owned("crates/helmet-core-extra/src/lib.rs", ["crates/helmet-core/"]))

    def test_docs_only_changes_do_not_require_t1(self):
        self.assertFalse(requires_t1(["docs/spec/ENGINEERING.md", "README.md"]))
        self.assertFalse(requires_t1(["evidence/protocols/m1-baseline.md"]))

    def test_contract_and_firmware_paths_reinclude_t1(self):
        for path in ("proto/telemetry.yaml", "contracts/sensors/status.yaml",
                     "crates/helmet-core/src/lib.rs", "firmware/src/main.rs"):
            with self.subTest(path=path):
                self.assertTrue(requires_t1([path]))

    def test_mixed_docs_and_code_changes_require_t1(self):
        self.assertTrue(requires_t1(["docs/spec/ENGINEERING.md", "tools/orchestrate.py"]))

    def test_existing_local_task_branch_is_reused(self):
        worktree = Path("/tmp/helmet-worker-test")
        with patch("tools.worker_runtime.subprocess.run", side_effect=[
                   SimpleNamespace(returncode=0, stdout="", stderr=""),
                   SimpleNamespace(returncode=1, stdout="", stderr=""),
               ]) as run, patch("tools.worker_runtime.command") as command:
            create_or_resume_worktree("agent/10-m0-core", worktree)
        command.assert_called_once_with(["git", "worktree", "add", str(worktree), "agent/10-m0-core"])
        self.assertEqual(run.call_count, 2)

    def test_existing_local_task_branch_fast_forwards_to_remote_without_reset(self):
        worktree = Path("/tmp/helmet-worker-test")
        with patch("tools.worker_runtime.subprocess.run", side_effect=[
                   SimpleNamespace(returncode=0, stdout="", stderr=""),
                   SimpleNamespace(returncode=0, stdout="remote-ref", stderr=""),
                   SimpleNamespace(returncode=0, stdout="", stderr=""),
               ]) as run, patch("tools.worker_runtime.command") as command:
            create_or_resume_worktree("agent/10-m0-core", worktree)
        command.assert_called_once_with(["git", "worktree", "add", str(worktree), "agent/10-m0-core"])
        self.assertEqual(run.call_args_list[2].args[0],
                         ["git", "merge", "--ff-only", "origin/agent/10-m0-core"])
        self.assertEqual(run.call_args_list[2].kwargs["cwd"], worktree)

    def test_diverged_local_task_branch_fails_closed_without_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            worktree = Path(directory) / "worker"
            worktree.mkdir()
            with patch("tools.worker_runtime.subprocess.run", side_effect=[
                       SimpleNamespace(returncode=0, stdout="", stderr=""),
                       SimpleNamespace(returncode=0, stdout="remote-ref", stderr=""),
                       SimpleNamespace(returncode=1, stdout="", stderr="Not possible to fast-forward"),
                       SimpleNamespace(returncode=0, stdout="", stderr=""),
                   ]), patch("tools.worker_runtime.command") as command:
                with self.assertRaisesRegex(OrchestratorError, "diverges"):
                    create_or_resume_worktree("agent/10-m0-core", worktree)
            self.assertEqual(command.call_args_list[0].args[0],
                             ["git", "worktree", "add", str(worktree), "agent/10-m0-core"])
            self.assertEqual(command.call_args_list[1].args[0],
                             ["git", "worktree", "remove", str(worktree)])

    def test_existing_remote_task_branch_is_checked_out_for_retry(self):
        worktree = Path("/tmp/helmet-worker-test")
        with patch("tools.worker_runtime.subprocess.run", side_effect=[
                   SimpleNamespace(returncode=1, stdout="", stderr=""),
                   SimpleNamespace(returncode=0, stdout="deadbeef refs/heads/agent/10-m0-core", stderr=""),
               ]), patch("tools.worker_runtime.command") as command:
            create_or_resume_worktree("agent/10-m0-core", worktree)
        command.assert_called_once_with([
            "git", "worktree", "add", "--track", "-b", "agent/10-m0-core",
            str(worktree), "origin/agent/10-m0-core"
        ])

    def test_clean_stale_worktree_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            worktree = Path(directory) / "worker"
            worktree.mkdir()
            with patch("tools.worker_runtime.subprocess.run",
                       return_value=SimpleNamespace(returncode=0, stdout="", stderr="")), \
                 patch("tools.worker_runtime.command") as command:
                cleanup_worktree(worktree)
            command.assert_called_once_with(["git", "worktree", "remove", str(worktree)])

    def test_dirty_stale_worktree_is_preserved_for_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            worktree = Path(directory) / "worker"
            worktree.mkdir()
            with patch("tools.worker_runtime.subprocess.run",
                       return_value=SimpleNamespace(returncode=0, stdout=" M file.py\n", stderr="")), \
                 patch("tools.worker_runtime.command") as command:
                with self.assertRaisesRegex(OrchestratorError, "preserved for recovery"):
                    cleanup_worktree(worktree)
            self.assertTrue(worktree.exists())
            command.assert_not_called()

    def test_worker_report_requires_test_first_and_successful_just_check(self):
        report = {
            "branch": "agent/10-m0-core", "head_sha": "a" * 40, "pr_number": 123, "t0_passed": True,
            "t0_command": "just check", "t0_exit_code": 0,
            "acceptance_tests_written_first": True, "files_changed": ["src/lib.rs"],
            "deviation": None, "implementer_id": "worker-1",
        }
        self.assertIsNone(validate_worker_report(report, "agent/10-m0-core"))
        report["t0_command"] = "pytest"
        self.assertIsNotNone(validate_worker_report(report, "agent/10-m0-core"))

    def test_worker_report_requires_positive_pr_number(self):
        report = {
            "branch": "agent/10-m0-core", "head_sha": "a" * 40, "pr_number": 123,
            "t0_passed": True, "t0_command": "just check", "t0_exit_code": 0,
            "acceptance_tests_written_first": True, "files_changed": ["src/lib.rs"],
            "deviation": None, "implementer_id": "worker-1",
        }
        self.assertIsNone(validate_worker_report(report, "agent/10-m0-core"))
        report["pr_number"] = 0
        self.assertIsNotNone(validate_worker_report(report, "agent/10-m0-core"))
        del report["pr_number"]
        self.assertIsNotNone(validate_worker_report(report, "agent/10-m0-core"))

    def test_worker_report_requires_assigned_implementer_identity(self):
        report = {
            "branch": "agent/10-m0-core", "head_sha": "a" * 40, "pr_number": 123,
            "t0_passed": True, "t0_command": "just check", "t0_exit_code": 0,
            "acceptance_tests_written_first": True, "files_changed": ["src/lib.rs"],
            "deviation": None, "implementer_id": "worker-1",
        }
        self.assertIsNone(validate_worker_report(report, "agent/10-m0-core", "worker-1"))
        self.assertIsNotNone(validate_worker_report(report, "agent/10-m0-core", "worker-2"))
        del report["implementer_id"]
        self.assertIsNotNone(validate_worker_report(report, "agent/10-m0-core"))

    def test_budget_gate_fails_closed_on_unverified_usage(self):
        with patch("tools.worker_runtime.Path.exists", return_value=True), patch("tools.worker_runtime.command", return_value='{"allowed": false, "decision": "unverified"}'):
            self.assertEqual(budget_allowed("owner/repo", "T1"), (False, "unverified"))

    def test_t1_local_worker_runs_when_budget_is_unverified(self):
        task = {"id": "M0-PLAN", "issue": 10, "tier": "T1", "paths": ["tools/"],
                "parallel_group": "A", "human_gate": False, "research": False}
        issue = {"number": 10, "labels": [{"name": "task"}]}
        sha = "a" * 40
        report = {"task": "M0-PLAN", "issue": 10, "success": True, "pr_number": 11,
                  "branch": "agent/10-m0-plan", "t0_passed": True,
                  "t0_command": "just check", "t0_exit_code": 0,
                  "acceptance_tests_written_first": True, "deviation": None,
                  "implementer_id": "worker-1", "head_sha": sha, "files_changed": ["tools/orchestrate.py"]}
        live_pr = {"isDraft": True, "headRefOid": sha,
                   "closingIssuesReferences": [{"number": 10}], "labels": []}
        with patch.object(worker_runtime, "load_plan", return_value={"tasks": [task]}), \
             patch.object(worker_runtime, "issue_snapshot", return_value=[issue]), \
             patch.object(worker_runtime, "pr_snapshot", return_value=[]), \
             patch.object(worker_runtime, "ready_tasks", return_value=([task], [])), \
             patch.object(worker_runtime, "slot_report", return_value={"free_slots": 0, "ci_mode": "unverified"}), \
             patch.object(worker_runtime, "worker_command", return_value=["agent-runner"]), \
             patch.object(worker_runtime, "run_worker", return_value=report) as run, \
             patch.object(worker_runtime, "gh_json", return_value=live_pr), \
             patch.object(worker_runtime, "gh", return_value="tools/orchestrate.py\n"), \
             patch.object(worker_runtime, "budget_allowed", return_value=(False, "unverified")) as budget:
            results = worker_runtime.do_work("owner/repo", 1)
        self.assertTrue(run.called)
        self.assertEqual(results[0]["t1_admission_blocked"], "unverified")
        budget.assert_called_once_with("owner/repo", "T1", ci_allow=False)

    def test_docs_only_pr_uses_docs_ci_without_a_t1_slot(self):
        task = {"id": "M0-PLAN", "issue": 10, "tier": "T1", "paths": ["docs/"],
                "parallel_group": "A", "human_gate": False, "research": False}
        issue = {"number": 10, "labels": [{"name": "task"}]}
        sha = "b" * 40
        report = {"task": "M0-PLAN", "issue": 10, "success": True, "pr_number": 11,
                  "branch": "agent/10-m0-plan", "t0_passed": True,
                  "t0_command": "just check", "t0_exit_code": 0,
                  "acceptance_tests_written_first": True, "deviation": None,
                  "implementer_id": "worker-1", "head_sha": sha, "files_changed": ["docs/spec/ENGINEERING.md"]}
        live_pr = {"isDraft": True, "headRefOid": sha,
                   "closingIssuesReferences": [{"number": 10}], "labels": []}
        with patch.object(worker_runtime, "load_plan", return_value={"tasks": [task]}), \
             patch.object(worker_runtime, "issue_snapshot", return_value=[issue]), \
             patch.object(worker_runtime, "pr_snapshot", return_value=[]), \
             patch.object(worker_runtime, "ready_tasks", return_value=([task], [])), \
             patch.object(worker_runtime, "slot_report", return_value={"free_slots": 0, "ci_mode": "normal"}), \
             patch.object(worker_runtime, "worker_command", return_value=["agent-runner"]), \
             patch.object(worker_runtime, "run_worker", return_value=report), \
             patch.object(worker_runtime, "gh_json", return_value=live_pr), \
             patch.object(worker_runtime, "gh", return_value="docs/spec/ENGINEERING.md\n"), \
             patch.object(worker_runtime, "budget_allowed", return_value=(False, "unverified")) as budget, \
             patch.object(worker_runtime, "reserve_slot") as reserve:
            results = worker_runtime.do_work("owner/repo", 1)
        self.assertTrue(results[0]["success"])
        self.assertEqual(results[0]["ci_admission"], "docs")
        reserve.assert_not_called()
        budget.assert_not_called()

    def test_t4_requires_dedicated_evidence_workflow(self):
        self.assertEqual(budget_allowed("owner/repo", "T4"), (False, "T4 requires the dedicated evidence workflow"))

    def test_t0_comment_is_bound_to_exact_head(self):
        report = {
            "head_sha": "b" * 40, "t0_command": "just check", "t0_exit_code": 0,
            "acceptance_tests_written_first": True, "files_changed": ["src/lib.rs"],
            "deviation": None, "implementer_id": "worker-1",
        }
        comment = t0_evidence_comment(report)
        self.assertIn("<!-- helmet-t0:" + "b" * 40 + " -->", comment)
        self.assertIn("t0_exit_code: 0", comment)
        self.assertIn("implementer-id: worker-1", comment)


    def test_evidence_required_and_ci_allow_labels_propagate(self):
        issue = {"labels":[{"name":"evidence-required"},{"name":"ci-allow"},{"name":"task"}]}
        self.assertEqual(task_pr_labels(issue), ["evidence-required", "ci-allow"])
        issue["labels"].extend([{"name": "human-gate"}, {"name": "blocked-human"}])
        self.assertEqual(task_pr_labels(issue), ["evidence-required", "ci-allow", "human-gate", "blocked-human"])

    def test_worker_command_requires_configured_runtime(self):
        with patch.dict(os.environ, {"HELMET_AGENT_COMMAND": ""}):
            with self.assertRaises(OrchestratorError):
                worker_command()
    def test_worker_command_parses_argv(self):
        with patch.dict(os.environ, {"HELMET_AGENT_COMMAND": "agent-runner --isolated"}):
            self.assertEqual(worker_command(), ["agent-runner", "--isolated"])

if __name__=="__main__": unittest.main()
