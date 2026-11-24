import unittest

from tools.task_graph import GraphError, validate_graph, validate_plan


def task(task_id, **kwargs):
    return {"id": task_id, "title": task_id, "issue": 4, "status": "planned",
            "depends_on": [], "owns_paths": [], **kwargs}


class TaskGraphTests(unittest.TestCase):
    def test_accepts_complete_plan_with_disjoint_paths(self):
        plan = {
            "schema_version": 1,
            "epics": [{"id": "M0"}],
            "tasks": [
                {"id": "M0-PLAN", "title": "Plan", "milestone": "M0", "area": "tools",
                 "tier": "T1", "paths": ["docs/plan/"], "depends_on": [],
                 "acceptance": ["plan_valid"], "evidence_required": False,
                 "human_gate": False, "research": False, "parallel_group": "A"},
                {"id": "M0-CI", "title": "CI", "milestone": "M0", "area": "tools",
                 "tier": "T1", "paths": ["tools/ci.py"], "depends_on": ["M0-PLAN"],
                 "acceptance": ["ci_valid"], "evidence_required": False,
                 "human_gate": False, "research": False, "parallel_group": "B"},
            ],
        }
        self.assertEqual(validate_plan(plan), ["M0-PLAN", "M0-CI"])

    def test_plan_rejects_overlapping_paths(self):
        plan = {"schema_version": 1, "epics": [{"id": "M0"}], "tasks": [
            {"id": "M0-PLAN", "title": "Plan", "milestone": "M0", "area": "tools",
             "tier": "T1", "paths": ["docs/"], "depends_on": [],
             "acceptance": ["a"], "evidence_required": False, "human_gate": False,
             "research": False, "parallel_group": "A"},
            {"id": "M0-CI", "title": "CI", "milestone": "M0", "area": "tools",
             "tier": "T1", "paths": ["docs/plan/"], "depends_on": [],
             "acceptance": ["b"], "evidence_required": False, "human_gate": False,
             "research": False, "parallel_group": "B"},
        ]}
        with self.assertRaisesRegex(GraphError, "overlaps"):
            validate_plan(plan)

    def test_future_milestone_tasks_must_depend_on_entry_gate(self):
        plan = {"schema_version": 1, "epics": [{"id": "M0"}, {"id": "M1"}],
                "tasks": [
                    {"id": "M0-ENTRY", "title": "M0 entry", "milestone": "M0", "area": "tools",
                     "tier": "T0", "paths": [], "depends_on": [], "acceptance": ["m0_gate"],
                     "evidence_required": False, "human_gate": False, "research": False, "parallel_group": "A"},
                    {"id": "M1-ENTRY", "title": "M1 entry", "milestone": "M1", "area": "tools",
                     "tier": "T0", "paths": [], "depends_on": ["M0-ENTRY"], "acceptance": ["m1_gate"],
                     "evidence_required": False, "human_gate": False, "research": False, "parallel_group": "B"},
                    {"id": "M1-CORE", "title": "M1 core", "milestone": "M1", "area": "core",
                     "tier": "T1", "paths": ["crates/core/"], "depends_on": [],
                     "acceptance": ["core_tests"], "evidence_required": False,
                     "human_gate": False, "research": False, "parallel_group": "C"},
                ]}
        with self.assertRaisesRegex(GraphError, "must depend transitively"):
            validate_plan(plan)

    def test_repository_plan_has_valid_milestone_entry_dependencies(self):
        from pathlib import Path
        import json
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        validate_plan(plan)

    def test_accepts_independent_tasks_and_dag(self):
        graph = {"schema_version": 1, "tasks": [
            task("A1", owns_paths=["docs/a.md"]),
            task("B1", depends_on=["A1"], owns_paths=["tools/b.py"]),
            task("C1", owns_paths=["tests/c.py"]),
        ]}
        self.assertEqual(validate_graph(graph), ["A1", "B1", "C1"])

    def test_rejects_unknown_dependency(self):
        with self.assertRaisesRegex(GraphError, "unknown dependency"):
            validate_graph({"schema_version": 1, "tasks": [task("A1", depends_on=["Z9"])]})

    def test_rejects_cycle(self):
        with self.assertRaisesRegex(GraphError, "cycle"):
            validate_graph({"schema_version": 1, "tasks": [
                task("A1", depends_on=["B1"]), task("B1", depends_on=["A1"])
            ]})

    def test_rejects_overlapping_path_ownership(self):
        with self.assertRaisesRegex(GraphError, "overlaps"):
            validate_graph({"schema_version": 1, "tasks": [
                task("A1", owns_paths=["docs"]), task("B1", owns_paths=["docs/spec.md"])
            ]})

    def test_rejects_windows_path_traversal(self):
        plan = valid_plan()
        plan["tasks"][0]["paths"] = ["..\\outside"]
        with self.assertRaisesRegex(GraphError, "unsafe"):
            validate_plan(plan)

    def test_rejects_noncanonical_path(self):
        plan = valid_plan()
        plan["tasks"][0]["paths"] = ["tools//runner.py"]
        with self.assertRaisesRegex(GraphError, "noncanonical"):
            validate_plan(plan)

    def test_rejects_non_string_status(self):
        plan = valid_plan()
        plan["tasks"][0]["status"] = []
        with self.assertRaisesRegex(GraphError, "status"):
            validate_plan(plan)

    def test_rejects_boolean_issue_number(self):
        plan = valid_plan()
        plan["tasks"][0]["issue"] = True
        with self.assertRaisesRegex(GraphError, "issue"):
            validate_plan(plan)

    def test_rejects_path_traversal(self):
        with self.assertRaisesRegex(GraphError, "unsafe"):
            validate_graph({"schema_version": 1, "tasks": [task("A1", owns_paths=["../secrets"])]})

    def test_rejects_duplicate_ids(self):
        with self.assertRaisesRegex(GraphError, "duplicate"):
            validate_graph({"schema_version": 1, "tasks": [task("A1"), task("A1")]})

    def test_rejects_invalid_schema(self):
        with self.assertRaisesRegex(GraphError, "schema_version"):
            validate_graph({"schema_version": 2, "tasks": [task("A1")]})


if __name__ == "__main__":
    unittest.main()
