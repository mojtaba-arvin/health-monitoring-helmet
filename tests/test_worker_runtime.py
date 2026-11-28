import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from tools import worker_runtime
from tools.worker_runtime import (OrchestratorError, tier_admission_allowed, path_is_owned, requires_t1, validate_worker_report, t0_evidence_comment, worker_command, task_pr_labels, cleanup_worktree, create_or_resume_worktree, supervisor_t0, gate_worker_environment, validate_worker_parallelism, MAX_NATIVE_WORKERS)

class WorkerRuntimeTests(unittest.TestCase):

    def test_worker_receives_sustained_work_policy_and_human_gate_flags(self):
        normal = gate_worker_environment({"human_gate": False})
        self.assertEqual(normal["HELMET_HUMAN_GATE"], "0")
        self.assertEqual(normal["HELMET_PREPARE_ONLY"], "0")
        self.assertEqual(normal["HELMET_WORK_PACKAGE_POLICY"], "docs/spec/WORK-PACKAGE-EXECUTION.md")
        self.assertEqual(normal["HELMET_WORK_PACKAGE_BUDGET_MINUTES"], "30")
        self.assertEqual(normal["HELMET_WORK_PACKAGE_TARGET_ITEMS"], "5-10")
        self.assertEqual(normal["HELMET_WORK_PACKAGE_CONTINUE_INDEPENDENT"], "1")
        self.assertEqual(normal["HELMET_WORK_PACKAGE_REQUIRE_EVIDENCE"], "1")

        gated = gate_worker_environment({"human_gate": True})
        self.assertEqual(gated["HELMET_HUMAN_GATE"], "1")
        self.assertEqual(gated["HELMET_PREPARE_ONLY"], "1")
        self.assertEqual(gated["HELMET_PROPOSAL_ONLY"], "1")
        self.assertEqual(gated["HELMET_WORK_PACKAGE_POLICY"], normal["HELMET_WORK_PACKAGE_POLICY"])

    def test_run_worker_propagates_policy_and_human_gate_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            observed = {}

            def invoke_runner(command, *, cwd, env, text, capture_output, check):
                observed.update(env)
                report = {
                    "branch": env["HELMET_BRANCH"], "head_sha": "a" * 40, "pr_number": 123,
                    "acceptance_tests_written_first": True, "files_changed": ["docs/decision.md"],
                    "deviation": None, "implementer_id": env["HELMET_IMPLEMENTER_ID"],
                    "progress_checkpoint": {
                        "summary": "Prepared decision packet and checkpointed remaining gate.",
                        "completed": ["source review"], "in_progress": [], "remaining": ["owner decision"],
                        "blockers": [{"gate": "human decision", "evidence": "HG-02 pending",
                                      "acceptance_item": "owner decision", "next_action": "request yes/no"}],
                        "checkpoints": [{"summary": "Completed source review.",
                            "completed": ["source review"], "in_progress": [],
                            "remaining": ["owner decision"]}],
                        "stop_reason": "blocked", "next_action": "resume after owner decision"
                    }
                }
                Path(env["HELMET_REPORT_FILE"]).write_text(
                    __import__("json").dumps(report), encoding="utf-8"
                )
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            task = {"id": "M0-CORE", "issue": 10, "human_gate": True}
            with patch.object(worker_runtime, "ROOT", root), \
                 patch.object(worker_runtime, "cleanup_worktree"), \
                 patch.object(worker_runtime, "command"), \
                 patch.object(worker_runtime, "create_or_resume_worktree"), \
                 patch("tools.worker_runtime.subprocess.run", side_effect=invoke_runner), \
                 patch.object(worker_runtime, "validate_worker_report", return_value=None):
                result = worker_runtime.run_worker("owner/repo", task, ["agent-runner"])

            self.assertTrue(result["success"])
            self.assertEqual(observed["HELMET_WORK_PACKAGE_BUDGET_MINUTES"], "30")
            self.assertEqual(observed["HELMET_WORK_PACKAGE_TARGET_ITEMS"], "5-10")
            self.assertEqual(observed["HELMET_WORK_PACKAGE_POLICY"],
                             "docs/spec/WORK-PACKAGE-EXECUTION.md")
            self.assertEqual(observed["HELMET_WORK_PACKAGE_CHECKPOINT_POLICY"],
                             "after-meaningful-item;before-blocked-stop;before-host-checkpoint")
            self.assertEqual(observed["HELMET_HUMAN_GATE"], "1")
            self.assertEqual(observed["HELMET_PREPARE_ONLY"], "1")
            self.assertEqual(observed["HELMET_PROPOSAL_ONLY"], "1")

    def test_native_worker_parallelism_is_bounded(self):
        self.assertEqual(MAX_NATIVE_WORKERS, 3)
        for value in (1, 2, 3):
            self.assertEqual(validate_worker_parallelism(value), value)
        for value in (0, 4, -1, True, 1.5):
            with self.subTest(value=value):
                with self.assertRaises(OrchestratorError):
                    validate_worker_parallelism(value)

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

    def test_worker_t0_claims_are_ignored_even_when_forged_or_false(self):
        report = {
            "branch": "agent/10-m0-core", "head_sha": "a" * 40, "pr_number": 123,
            "t0_passed": True, "t0_command": "just check", "t0_exit_code": 0,
            "progress_checkpoint": {
                "summary": "Acceptance checks completed; no authorized items remain.",
                "completed": ["acceptance checks"], "in_progress": [], "remaining": [],
                "blockers": [], "checkpoints": [{"summary": "Acceptance checks completed.",
                    "completed": ["acceptance checks"], "in_progress": [], "remaining": []}],
                "stop_reason": "acceptance_exhausted",
                "next_action": "Supervisor verifies the exact PR head and T0 evidence."
            },
            "acceptance_tests_written_first": True, "files_changed": ["src/lib.rs"],
            "deviation": None, "implementer_id": "worker-1",
        }
        self.assertIsNone(validate_worker_report(report, "agent/10-m0-core"))
        report.update({"t0_passed": False, "t0_command": "not-run", "t0_exit_code": 99})
        self.assertIsNone(validate_worker_report(report, "agent/10-m0-core"))
        del report["t0_passed"]
        del report["t0_command"]
        del report["t0_exit_code"]
        self.assertIsNone(validate_worker_report(report, "agent/10-m0-core"))

    def test_worker_report_requires_evidence_backed_progress_checkpoint(self):
        report = {
            "branch": "agent/10-m0-core", "head_sha": "a" * 40, "pr_number": 123,
            "acceptance_tests_written_first": True, "files_changed": ["src/lib.rs"],
            "deviation": None, "implementer_id": "worker-1",
            "progress_checkpoint": {
                "summary": "One acceptance item remains blocked by an owner decision.",
                "completed": ["source review"], "in_progress": [], "remaining": ["approve sensor selection"],
                "blockers": [{"gate": "human decision", "evidence": "HG-02 remains pending",
                              "acceptance_item": "approve sensor selection",
                              "next_action": "request owner yes/no"}],
                "checkpoints": [{"summary": "Reviewed source; approval remains gated.",
                    "completed": ["source review"], "in_progress": [],
                    "remaining": ["approve sensor selection"]}],
                "stop_reason": "blocked", "next_action": "continue after owner decision"
            }
        }
        self.assertIsNone(validate_worker_report(report, "agent/10-m0-core"))
        report["progress_checkpoint"]["checkpoints"] = []
        self.assertIn("at least one meaningful checkpoint", validate_worker_report(report, "agent/10-m0-core"))
        report["progress_checkpoint"]["checkpoints"] = [{"summary": "Reviewed source",
            "completed": ["source review"], "in_progress": [],
            "remaining": ["approve sensor selection"]}]
        report["progress_checkpoint"]["blockers"][0]["evidence"] = ""
        self.assertIn("gate, evidence", validate_worker_report(report, "agent/10-m0-core"))
        report["progress_checkpoint"]["blockers"] = []
        report["progress_checkpoint"]["stop_reason"] = "blocked"
        report["progress_checkpoint"]["in_progress"] = ["unfinished item"]
        self.assertIn("cannot leave authorized work in progress",
                      validate_worker_report(report, "agent/10-m0-core"))
        report["progress_checkpoint"]["in_progress"] = []
        self.assertIn("at least one evidence-backed blocker", validate_worker_report(report, "agent/10-m0-core"))
        report["progress_checkpoint"]["blockers"] = [{"gate": "human decision", "evidence": "HG-02",
                                                       "acceptance_item": "other item", "next_action": "ask owner"}]
        self.assertIn("account for every remaining acceptance item",
                      validate_worker_report(report, "agent/10-m0-core"))
        report["progress_checkpoint"]["stop_reason"] = "acceptance_exhausted"
        report["progress_checkpoint"]["remaining"] = ["approval"]
        self.assertIn("cannot leave acceptance items remaining or in progress",
                      validate_worker_report(report, "agent/10-m0-core"))
        report["progress_checkpoint"]["remaining"] = []
        report["progress_checkpoint"]["in_progress"] = ["unfinished item"]
        self.assertIn("cannot leave acceptance items remaining or in progress",
                      validate_worker_report(report, "agent/10-m0-core"))

    def test_worker_report_requires_positive_pr_number(self):
        report = {
            "branch": "agent/10-m0-core", "head_sha": "a" * 40, "pr_number": 123,
            "t0_passed": True, "t0_command": "just check", "t0_exit_code": 0,
            "progress_checkpoint": {
                "summary": "Acceptance checks completed; no authorized items remain.",
                "completed": ["acceptance checks"], "in_progress": [], "remaining": [],
                "blockers": [], "checkpoints": [{"summary": "Acceptance checks completed.",
                    "completed": ["acceptance checks"], "in_progress": [], "remaining": []}],
                "stop_reason": "acceptance_exhausted",
                "next_action": "Supervisor verifies the exact PR head and T0 evidence."
            },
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
            "progress_checkpoint": {
                "summary": "Acceptance checks completed; no authorized items remain.",
                "completed": ["acceptance checks"], "in_progress": [], "remaining": [],
                "blockers": [], "checkpoints": [{"summary": "Acceptance checks completed.",
                    "completed": ["acceptance checks"], "in_progress": [], "remaining": []}],
                "stop_reason": "acceptance_exhausted",
                "next_action": "Supervisor verifies the exact PR head and T0 evidence."
            },
            "acceptance_tests_written_first": True, "files_changed": ["src/lib.rs"],
            "deviation": None, "implementer_id": "worker-1",
        }
        self.assertIsNone(validate_worker_report(report, "agent/10-m0-core", "worker-1"))
        self.assertIsNotNone(validate_worker_report(report, "agent/10-m0-core", "worker-2"))
        del report["implementer_id"]
        self.assertIsNotNone(validate_worker_report(report, "agent/10-m0-core"))

    def test_t2_t3_require_explicit_ci_admission_not_billing_usage(self):
        with patch.object(worker_runtime, "ci_mode", return_value="lean"):
            self.assertEqual(tier_admission_allowed("owner/repo", "T2"), (False, "T2 requires an explicit ci-allow label"))
            self.assertTrue(tier_admission_allowed("owner/repo", "T2", ci_allow=True)[0])
            self.assertFalse(tier_admission_allowed("owner/repo", "T3", ci_allow=True)[0])
        with patch.object(worker_runtime, "ci_mode", return_value="normal"):
            self.assertTrue(tier_admission_allowed("owner/repo", "T3", ci_allow=True)[0])
        with patch.object(worker_runtime, "ci_mode", return_value="unverified"):
            self.assertFalse(tier_admission_allowed("owner/repo", "T2", ci_allow=True)[0])

    def test_t1_local_worker_runs_when_ci_mode_is_unverified(self):
        task = {"id": "M0-PLAN", "issue": 10, "tier": "T1", "paths": ["tools/"],
                "parallel_group": "A", "human_gate": False, "research": False}
        issue = {"number": 10, "labels": [{"name": "task"}]}
        sha = "a" * 40
        report = {"task": "M0-PLAN", "issue": 10, "success": True, "pr_number": 11,
                  "branch": "agent/10-m0-plan", "t0_passed": False,
                  "t0_command": "forged success", "t0_exit_code": 91,
                  "progress_checkpoint": {
                "summary": "Acceptance checks completed; no authorized items remain.",
                "completed": ["acceptance checks"], "in_progress": [], "remaining": [],
                "blockers": [], "checkpoints": [{"summary": "Acceptance checks completed.",
                    "completed": ["acceptance checks"], "in_progress": [], "remaining": []}],
                "stop_reason": "acceptance_exhausted",
                "next_action": "Supervisor verifies the exact PR head and T0 evidence."
            },
            "acceptance_tests_written_first": True, "deviation": None,
                  "implementer_id": "worker-1", "head_sha": sha, "files_changed": ["tools/orchestrate.py"]}
        live_pr = {"isDraft": True, "headRefName": "agent/10-m0-plan", "headRefOid": sha,
                   "closingIssuesReferences": [{"number": 10}], "labels": []}
        with patch.object(worker_runtime, "load_plan", return_value={"tasks": [task]}), \
             patch.object(worker_runtime, "issue_snapshot", return_value=[issue]), \
             patch.object(worker_runtime, "pr_snapshot", return_value=[]), \
             patch.object(worker_runtime, "ready_tasks", return_value=([task], [])), \
             patch.object(worker_runtime, "slot_report", return_value={"free_slots": 0, "ci_mode": "unverified"}), \
             patch.object(worker_runtime, "worker_command", return_value=["agent-runner"]), \
             patch.object(worker_runtime, "run_worker", return_value=report) as run, \
             patch.object(worker_runtime, "gh_json", return_value=live_pr), \
             patch.object(worker_runtime, "supervisor_t0", return_value={"head_sha": sha, "checkout_sha": sha, "command": "just check", "exit_code": 0, "log_sha256": "a" * 64, "completed_at": "2026-11-24T00:00:00+00:00"}) as t0, \
             patch.object(worker_runtime, "gh", return_value="tools/orchestrate.py\n"), \
             patch.object(worker_runtime, "ci_mode", return_value="unverified") as mode:
            results = worker_runtime.do_work("owner/repo", 1)
        self.assertTrue(run.called)
        t0.assert_called_once_with("owner/repo", "agent/10-m0-plan", sha, "M0-PLAN")
        self.assertIn("CI_MODE=unverified", results[0]["t1_admission_blocked"])
        self.assertTrue(results[0]["success"])
        mode.assert_not_called()

    def test_docs_only_pr_uses_docs_ci_without_a_t1_slot(self):
        task = {"id": "M0-PLAN", "issue": 10, "tier": "T1", "paths": ["docs/"],
                "parallel_group": "A", "human_gate": False, "research": False}
        issue = {"number": 10, "labels": [{"name": "task"}]}
        sha = "b" * 40
        report = {"task": "M0-PLAN", "issue": 10, "success": True, "pr_number": 11,
                  "branch": "agent/10-m0-plan", "t0_passed": True,
                  "t0_command": "just check", "t0_exit_code": 0,
                  "progress_checkpoint": {
                "summary": "Acceptance checks completed; no authorized items remain.",
                "completed": ["acceptance checks"], "in_progress": [], "remaining": [],
                "blockers": [], "checkpoints": [{"summary": "Acceptance checks completed.",
                    "completed": ["acceptance checks"], "in_progress": [], "remaining": []}],
                "stop_reason": "acceptance_exhausted",
                "next_action": "Supervisor verifies the exact PR head and T0 evidence."
            },
            "acceptance_tests_written_first": True, "deviation": None,
                  "implementer_id": "worker-1", "head_sha": sha, "files_changed": ["docs/spec/ENGINEERING.md"]}
        live_pr = {"isDraft": True, "headRefName": "agent/10-m0-plan", "headRefOid": sha,
                   "closingIssuesReferences": [{"number": 10}], "labels": []}
        with patch.object(worker_runtime, "load_plan", return_value={"tasks": [task]}), \
             patch.object(worker_runtime, "issue_snapshot", return_value=[issue]), \
             patch.object(worker_runtime, "pr_snapshot", return_value=[]), \
             patch.object(worker_runtime, "ready_tasks", return_value=([task], [])), \
             patch.object(worker_runtime, "slot_report", return_value={"free_slots": 0, "ci_mode": "normal"}), \
             patch.object(worker_runtime, "worker_command", return_value=["agent-runner"]), \
             patch.object(worker_runtime, "run_worker", return_value=report), \
             patch.object(worker_runtime, "gh_json", return_value=live_pr), \
             patch.object(worker_runtime, "supervisor_t0", return_value={"head_sha": sha, "checkout_sha": sha, "command": "just check", "exit_code": 0, "log_sha256": "a" * 64, "completed_at": "2026-11-24T00:00:00+00:00"}), \
             patch.object(worker_runtime, "gh", return_value="docs/spec/ENGINEERING.md\n"), \
             patch.object(worker_runtime, "ci_mode", return_value="unverified") as mode, \
             patch.object(worker_runtime, "reserve_slot") as reserve:
            results = worker_runtime.do_work("owner/repo", 1)
        self.assertTrue(results[0]["success"])
        self.assertEqual(results[0]["ci_admission"], "docs")
        reserve.assert_not_called()
        mode.assert_not_called()

    def test_t4_requires_dedicated_evidence_workflow(self):
        self.assertFalse(tier_admission_allowed("owner/repo", "T4")[0])

    def test_t0_comment_uses_supervisor_evidence_not_worker_claims(self):
        report = {
            "head_sha": "b" * 40, "t0_passed": False, "t0_command": "forged",
            "t0_exit_code": 77, "progress_checkpoint": {
                "summary": "Acceptance checks completed; no authorized items remain.",
                "completed": ["acceptance checks"], "in_progress": [], "remaining": [],
                "blockers": [], "checkpoints": [{"summary": "Acceptance checks completed.",
                    "completed": ["acceptance checks"], "in_progress": [], "remaining": []}],
                "stop_reason": "acceptance_exhausted",
                "next_action": "Supervisor verifies the exact PR head and T0 evidence."
            },
            "acceptance_tests_written_first": True,
            "files_changed": ["src/lib.rs"], "deviation": None, "implementer_id": "worker-1",
        }
        evidence = {
            "head_sha": "b" * 40, "checkout_sha": "b" * 40,
            "command": "just check", "exit_code": 0, "log_sha256": "c" * 64,
            "completed_at": "2026-11-24T00:00:00+00:00",
        }
        comment = t0_evidence_comment(report, evidence)
        self.assertIn("<!-- helmet-t0:" + "b" * 40 + " -->", comment)
        self.assertIn("T0 attestation (supervisor-owned)", comment)
        self.assertIn("- t0_exit_code: 0", comment)
        self.assertIn("- t0_command: just check", comment)
        self.assertNotIn("t0_exit_code: 77", comment)
        self.assertIn("implementer-id: worker-1", comment)

    def test_supervisor_t0_checks_remote_sha_checkout_and_real_exit_code(self):
        sha = "d" * 40
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(worker_runtime, "ROOT", root), \
                 patch("tools.worker_runtime.command") as command, \
                 patch("tools.worker_runtime.subprocess.run", side_effect=[
                     SimpleNamespace(returncode=0, stdout=f"{sha}\trefs/heads/agent/10-m0-core\n", stderr=""),
                     SimpleNamespace(returncode=0, stdout=sha + "\n", stderr=""),
                     SimpleNamespace(returncode=0, stdout="all checks passed", stderr=""),
                     SimpleNamespace(returncode=0, stdout="", stderr=""),
                 ]) as run:
                evidence = supervisor_t0("owner/repo", "agent/10-m0-core", sha, "M0-CORE")
            self.assertEqual(evidence["head_sha"], sha)
            self.assertEqual(evidence["checkout_sha"], sha)
            self.assertEqual(evidence["command"], "just check")
            self.assertEqual(evidence["exit_code"], 0)
            self.assertEqual(len(evidence["log_sha256"]), 64)
            self.assertEqual(run.call_args_list[2].args[0], ["just", "check"])
            self.assertNotIn("GH_TOKEN", run.call_args_list[2].kwargs["env"])
            self.assertNotIn("ACTIONS_RUNTIME_TOKEN", run.call_args_list[2].kwargs["env"])
            self.assertEqual(command.call_args_list[0].args[0][0:4],
                             ["git", "worktree", "add", "--detach"])

    def test_supervisor_t0_rejects_moved_remote_branch_before_running_tests(self):
        sha = "e" * 40
        with patch("tools.worker_runtime.subprocess.run",
                   return_value=SimpleNamespace(returncode=0, stdout=("f" * 40) + " refs/heads/x\n", stderr="")) as run:
            with self.assertRaisesRegex(OrchestratorError, "SHA mismatch"):
                supervisor_t0("owner/repo", "agent/10-m0-core", sha, "M0-CORE")
        run.assert_called_once()


    def test_evidence_required_and_ci_allow_labels_propagate(self):
        issue = {"labels":[{"name":"evidence-required"},{"name":"ci-allow"},{"name":"task"}]}
        self.assertEqual(task_pr_labels(issue), ["evidence-required", "ci-allow"])
        issue["labels"].extend([{"name": "human-gate"}, {"name": "blocked-human"}])
        self.assertEqual(task_pr_labels(issue), ["evidence-required", "ci-allow", "human-gate", "blocked-human"])

    def test_t4_is_allowed_only_for_human_gated_preparation(self):
        self.assertTrue(worker_runtime.task_preparation_allowed({"tier": "T4", "human_gate": True}))
        self.assertFalse(worker_runtime.task_preparation_allowed({"tier": "T4", "human_gate": False}))
        self.assertTrue(worker_runtime.task_preparation_allowed({"tier": "T1", "human_gate": False}))

    def test_human_gated_preparation_rejects_operational_paths(self):
        task = {"human_gate": True}
        self.assertTrue(worker_runtime.preparation_paths_allowed(task, ["docs/adr/0006-sensor-contracts.md"]))
        self.assertTrue(worker_runtime.preparation_paths_allowed(task, ["eval/experiments/runner.py"]))
        self.assertTrue(worker_runtime.preparation_paths_allowed(task, ["docs/paper/draft.md"]))
        self.assertFalse(worker_runtime.preparation_paths_allowed(task, ["evidence/runs/raw.json"]))
        self.assertFalse(worker_runtime.preparation_paths_allowed(task, ["evidence/index.jsonl"]))
        self.assertFalse(worker_runtime.preparation_paths_allowed(task, ["docs/results/claims.md"]))
        self.assertTrue(worker_runtime.preparation_paths_allowed({"human_gate": False}, ["evidence/runs/manifest.json"]))

    def test_human_gated_worker_environment_is_preparation_only(self):
        gated = worker_runtime.gate_worker_environment({"human_gate": True})
        self.assertEqual(gated["HELMET_HUMAN_GATE"], "1")
        self.assertEqual(gated["HELMET_PREPARE_ONLY"], "1")
        self.assertEqual(gated["HELMET_PROPOSAL_ONLY"], "1")
        self.assertEqual(gated["HELMET_WORK_PACKAGE_CHECKPOINT_POLICY"],
                         "after-meaningful-item;before-blocked-stop;before-host-checkpoint")
        self.assertIn("all-remaining-items-blocked-with-evidence", gated["HELMET_WORK_PACKAGE_STOP_CONDITIONS"])
        normal = worker_runtime.gate_worker_environment({"human_gate": False})
        self.assertEqual(normal["HELMET_HUMAN_GATE"], "0")
        self.assertEqual(normal["HELMET_PREPARE_ONLY"], "0")
        self.assertEqual(normal["HELMET_PROPOSAL_ONLY"], "0")

    def test_worker_command_requires_configured_runtime(self):
        with patch.dict(os.environ, {"HELMET_AGENT_COMMAND": ""}):
            with self.assertRaises(OrchestratorError):
                worker_command()
    def test_worker_command_parses_argv(self):
        with patch.dict(os.environ, {"HELMET_AGENT_COMMAND": "agent-runner --isolated"}):
            self.assertEqual(worker_command(), ["agent-runner", "--isolated"])

if __name__=="__main__": unittest.main()
