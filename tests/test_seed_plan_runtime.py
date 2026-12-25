import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "tools" / "seed-plan.py"
SPEC = importlib.util.spec_from_file_location("seed_plan_runtime", MODULE_PATH)
SEED_PLAN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SEED_PLAN)


class SeedPlanRuntimeTests(unittest.TestCase):
    def test_only_read_only_gh_commands_are_retry_safe(self):
        self.assertTrue(SEED_PLAN.gh_command_is_retry_safe(["api", "repos/owner/repo/issues"]))
        self.assertTrue(SEED_PLAN.gh_command_is_retry_safe(["api", "--method", "GET", "repos/owner/repo/issues"]))
        self.assertTrue(SEED_PLAN.gh_command_is_retry_safe(["issue", "view", "12"]))
        self.assertFalse(SEED_PLAN.gh_command_is_retry_safe(["api", "--method", "POST", "repos/owner/repo/issues"]))
        self.assertFalse(SEED_PLAN.gh_command_is_retry_safe(["api", "--method", "PATCH", "repos/owner/repo/issues/12"]))
        self.assertFalse(SEED_PLAN.gh_command_is_retry_safe(["api", "--method", "DELETE", "repos/owner/repo/issues/12"]))
        self.assertFalse(SEED_PLAN.gh_command_is_retry_safe(["issue", "close", "12"]))
        self.assertFalse(SEED_PLAN.gh_command_is_retry_safe(["issue", "create", "--title", "x"]))
        self.assertFalse(SEED_PLAN.gh_command_is_retry_safe(["issue", "edit", "12"]))

    def test_read_only_request_retries_transient_server_failure(self):
        responses = [
            subprocess.CompletedProcess(["gh"], 1, "", "HTTP 503: temporarily unavailable"),
            subprocess.CompletedProcess(["gh"], 0, "[]", ""),
        ]
        with patch.object(SEED_PLAN.subprocess, "run", side_effect=responses) as run, \
             patch.object(SEED_PLAN.time, "sleep") as sleep:
            self.assertEqual(SEED_PLAN.gh(["api", "repos/owner/repo/issues"]), "[]")
        self.assertEqual(run.call_count, 2)
        self.assertTrue(all(call.kwargs["timeout"] == 30 for call in run.call_args_list))
        sleep.assert_called_once_with(1)

    def test_mutation_is_not_retried_after_ambiguous_server_failure(self):
        failure = subprocess.CompletedProcess(["gh"], 1, "", "HTTP 503: temporarily unavailable")
        with patch.object(SEED_PLAN.subprocess, "run", return_value=failure) as run, \
             patch.object(SEED_PLAN.time, "sleep") as sleep:
            with self.assertRaisesRegex(SEED_PLAN.SeedError, "HTTP 503"):
                SEED_PLAN.gh(["api", "--method", "POST", "repos/owner/repo/issues"])
        run.assert_called_once()
        sleep.assert_not_called()

    def test_mutation_timeout_is_bounded_and_reports_ambiguous_outcome(self):
        timeout = subprocess.TimeoutExpired(["gh", "issue", "create"], 30)
        with patch.object(SEED_PLAN.subprocess, "run", side_effect=timeout) as run:
            with self.assertRaisesRegex(SEED_PLAN.SeedError, "GH_COMMAND_TIMEOUT") as raised:
                SEED_PLAN.gh(["issue", "create", "--title", "task"])
        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs["timeout"], 30)
        self.assertIn("may have partially applied a write", str(raised.exception))
        self.assertIn("Re-run the idempotent plan seeder", str(raised.exception))

    def test_read_only_timeout_retries_with_finite_attempts(self):
        responses = [
            subprocess.TimeoutExpired(["gh", "api"], 30),
            subprocess.CompletedProcess(["gh"], 0, "ok", ""),
        ]
        with patch.object(SEED_PLAN.subprocess, "run", side_effect=responses) as run, \
             patch.object(SEED_PLAN.time, "sleep") as sleep:
            self.assertEqual(SEED_PLAN.gh(["api", "repos/owner/repo/issues"]), "ok")
        self.assertEqual(run.call_count, 2)
        self.assertEqual([call.kwargs["timeout"] for call in run.call_args_list], [30, 30])
        sleep.assert_called_once_with(1)

    def test_canonical_plan_serialization_stays_below_github_blob_limit(self):
        plan_path = ROOT / "docs" / "plan" / "plan.yaml"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        serialized = SEED_PLAN.serialize_plan(plan)
        self.assertEqual(json.loads(serialized), plan)
        self.assertLessEqual(len(serialized.encode("utf-8")), 204800)

    def test_core_task_fragments_preserve_order_and_stay_under_blob_limit(self):
        plan_path = ROOT / "docs" / "plan" / "plan.yaml"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        fragment_names = [
            "tasks/core-tasks-01.json",
            "tasks/core-tasks-02.json",
            "tasks/core-tasks-03.json",
        ]
        self.assertEqual(fragment_names, plan["task_fragments"][:3])
        self.assertEqual([], plan["tasks"])
        for fragment_name in plan["task_fragments"]:
            fragment_path = plan_path.parent / fragment_name
            self.assertLess(fragment_path.stat().st_size, 204800)

        core_tasks = []
        for fragment_name in fragment_names:
            fragment_path = plan_path.parent / fragment_name
            self.assertLess(fragment_path.stat().st_size, 204800)
            fragment = json.loads(fragment_path.read_text(encoding="utf-8"))
            core_tasks.extend(fragment["tasks"])

        self.assertEqual(145, len(core_tasks))
        self.assertEqual(145, len({task["id"] for task in core_tasks}))
        expanded = SEED_PLAN.load_plan(plan_path)
        self.assertEqual(
            [task["id"] for task in core_tasks],
            [task["id"] for task in expanded["tasks"][:144]],
        )
        maintenance = next(
            task
            for task in expanded["tasks"]
            if task["id"] == "M4-PLAN-FRAGMENT-REGISTRY"
        )
        self.assertEqual(1296, maintenance["issue"])
        self.assertEqual("M4-PLAN-COMPACT-SERIALIZER", maintenance["depends_on"][0])

    def test_persist_plan_updates_source_fragments_without_flattening(self):
        with tempfile.TemporaryDirectory() as temporary:
            plan_dir = Path(temporary) / "docs" / "plan"
            tasks_dir = plan_dir / "tasks"
            tasks_dir.mkdir(parents=True)
            plan_path = plan_dir / "plan.yaml"
            fragment_names = ["tasks/part-1.json", "tasks/part-2.json"]
            plan_path.write_text(
                json.dumps(
                    {
                        "epics": [{"id": "EPIC-A", "issue": None}],
                        "tasks": [],
                        "task_fragments": fragment_names,
                    }
                ),
                encoding="utf-8",
            )
            (tasks_dir / "part-1.json").write_text(
                json.dumps({"tasks": [{"id": "TASK-A", "issue": None}]}),
                encoding="utf-8",
            )
            (tasks_dir / "part-2.json").write_text(
                json.dumps({"tasks": [{"id": "TASK-B", "issue": None}]}),
                encoding="utf-8",
            )

            expanded = {
                "epics": [{"id": "EPIC-A", "issue": 501}],
                "tasks": [
                    {"id": "TASK-A", "issue": 101},
                    {"id": "TASK-B", "issue": 102},
                ],
                "task_fragments": fragment_names,
            }
            SEED_PLAN.persist_plan(expanded, plan_path)

            saved_plan = json.loads(plan_path.read_text(encoding="utf-8"))
            self.assertEqual([], saved_plan["tasks"])
            self.assertEqual(501, saved_plan["epics"][0]["issue"])
            self.assertEqual(fragment_names, saved_plan["task_fragments"])
            saved_a = json.loads((tasks_dir / "part-1.json").read_text(encoding="utf-8"))
            saved_b = json.loads((tasks_dir / "part-2.json").read_text(encoding="utf-8"))
            self.assertEqual([{"id": "TASK-A", "issue": 101}], saved_a["tasks"])
            self.assertEqual([{"id": "TASK-B", "issue": 102}], saved_b["tasks"])

    def test_seed_workflow_has_a_finite_job_deadline(self):
        workflow = (ROOT / ".github" / "workflows" / "seed-plan.yml").read_text(encoding="utf-8")
        seed_job = workflow.split("  seed:", 1)[1]
        self.assertIn("timeout-minutes: 30", seed_job.split("    steps:", 1)[0])


if __name__ == "__main__":
    unittest.main()
