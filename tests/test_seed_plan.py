import importlib.util
import json
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "tools" / "seed-plan.py"
SPEC = importlib.util.spec_from_file_location("seed_plan", MODULE_PATH)
SEED_PLAN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SEED_PLAN)
MARKER = SEED_PLAN.MARKER
body_for = SEED_PLAN.body_for
labels_for = SEED_PLAN.labels_for
missing_dependencies = SEED_PLAN.missing_dependencies
stale_dependencies = SEED_PLAN.stale_dependencies
reconcile_labels = SEED_PLAN.reconcile_labels
preserve_epic_body = SEED_PLAN.preserve_epic_body

class SeedPlanTests(unittest.TestCase):
    def test_existing_epic_body_is_preserved_when_seeding_marker(self):
        legacy = "Existing M0 closeout history and owner notes.\n"
        marker = "<!-- helmet-plan:epic:M0 -->"
        updated = preserve_epic_body(legacy, marker)
        self.assertTrue(updated.startswith(legacy))
        self.assertEqual(updated.count(marker), 1)
        self.assertEqual(preserve_epic_body(updated, marker), updated)

    def test_dependency_addition_is_idempotent(self):
        self.assertEqual(missing_dependencies({10, 11}, [10, 11, 12]), [12])

    def test_stale_dependencies_are_removed_on_reseed(self):
        self.assertEqual(stale_dependencies({10, 11, 12}, [10, 12]), [11])

    def test_plan_labels_reconcile_without_removing_manual_labels(self):
        existing = {"task", "area:old", "tier:T0", "parallel-group:A", "human-gate", "ci-allow"}
        desired = ["task", "area:tools", "tier:T1", "parallel-group:B"]
        add, remove = reconcile_labels(existing, desired)
        self.assertEqual(add, ["area:tools", "parallel-group:B", "tier:T1"])
        self.assertEqual(remove, ["area:old", "human-gate", "parallel-group:A", "tier:T0"])
        self.assertNotIn("ci-allow", remove)

    def test_marker_is_stable(self):
        match = MARKER.search("<!-- helmet-plan:task:M1-CORE -->")
        self.assertEqual(match.groups(), ("task", "M1-CORE"))

    def test_task_body_contains_acceptance_paths_and_dependencies(self):
        task = {"id":"M1-CORE","title":"Core","description":"Core task",
                "acceptance":["core_contract_tests"],"paths":["crates/helmet-core/"],
                "milestone":"M1","area":"core","tier":"T1","parallel_group":"A",
                "evidence_required":True,"human_gate":False,"research":False,
                "depends_on":["M1-ENTRY"]}
        body = body_for(task, "task")
        self.assertIn("core_contract_tests", body)
        self.assertIn("crates/helmet-core/", body)
        self.assertIn("M1-ENTRY", body)


    def test_evidence_required_tasks_receive_manifest_gate_label(self):
        task = {"id":"M5-EXPERIMENT","title":"Experiment","area":"eval","tier":"T4",
                "parallel_group":"C","research":False,"human_gate":False,
                "evidence_required":True}
        self.assertIn("evidence-required", labels_for(task, "task"))
        self.assertNotIn("evidence-required", labels_for(task, "epic"))

    def test_plan_assigns_justfile_to_one_recipe_task(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        owners = [task["id"] for task in plan["tasks"] if "justfile" in task["paths"]]
        self.assertEqual(owners, ["M0-RECIPES"])

    def test_budget_code_and_owner_configuration_are_separate_gates(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertFalse(tasks["M0-BUDGET"]["human_gate"])
        self.assertTrue(tasks["M0-BUDGET-OWNER"]["human_gate"])
        self.assertEqual(tasks["M0-BUDGET"]["depends_on"], ["M0-BUDGET-RESEARCH", "M0-BUDGET-OWNER"])
        self.assertEqual(tasks["M0-BUDGET-OWNER"]["depends_on"], ["M0-BUDGET-RESEARCH"])
        self.assertIn("M0-BUDGET-OWNER", tasks["M0-CLOSEOUT"]["depends_on"])

    def test_archive_task_records_selected_destination_and_remains_gated_until_restore(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        tasks = {task["id"]: task for task in plan["tasks"]}
        archive = tasks["M0-ARCHIVE"]
        self.assertTrue(archive["human_gate"])
        self.assertIn("helmet-evidence", archive["description"])
        self.assertIn("tools/backup.py", archive["paths"])
        self.assertIn("test_restore_drill_recorded", archive["acceptance"])
        self.assertIn("helmet_evidence_private_repository_provisioned", archive["acceptance"])

    def test_t4_evidence_workflow_is_phase_gated(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertNotIn(".github/workflows/evidence.yml", tasks["M0-EVIDENCE"]["paths"])
        self.assertIn(".github/workflows/evidence.yml", tasks["M5-EXPERIMENT"]["paths"])
        self.assertEqual(tasks["M5-EXPERIMENT"]["tier"], "T4")
        self.assertIn("M0-ARCHIVE", tasks["M5-EXPERIMENT"]["depends_on"])

    def test_core_algorithms_wait_for_sensor_and_algorithm_approval(self):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertTrue(tasks["M1-ALGORITHM-DECISIONS"]["research"])
        self.assertTrue(tasks["M1-ALGORITHM-DECISIONS"]["human_gate"])
        self.assertIn("M1-SENSOR", tasks["M1-ALGORITHM-DECISIONS"]["depends_on"])
        self.assertIn("M1-ALGORITHM-DECISIONS", tasks["M1-CORE"]["depends_on"])

    def test_research_and_human_gate_are_explicit(self):
        task = {"id":"M2-MCU","title":"MCU","description":"Research",
                "acceptance":["mcu_sources_verified"],"paths":["docs/adr/0006-mcu-selection.md"],
                "milestone":"M2","area":"firmware","tier":"T0","parallel_group":"A",
                "evidence_required":False,"human_gate":True,"research":True,"depends_on":[]}
        body = body_for(task, "task")
        self.assertIn("official sources only", body)
        self.assertIn("UNVERIFIED", body)
        self.assertIn("HUMAN GATE", body)

if __name__ == "__main__":
    unittest.main()
