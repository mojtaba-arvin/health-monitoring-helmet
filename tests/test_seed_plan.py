import importlib.util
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

class SeedPlanTests(unittest.TestCase):
    def test_dependency_addition_is_idempotent(self):
        self.assertEqual(missing_dependencies({10, 11}, [10, 11, 12]), [12])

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
