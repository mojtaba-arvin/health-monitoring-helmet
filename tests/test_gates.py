import unittest
from tools.gates import GateError, index_task_issues, open_blockers, validate_gate_task


class MilestoneGateTests(unittest.TestCase):
    def test_gate_requires_pathless_non_human_task(self):
        plan = {"tasks": [{"id": "M1-ENTRY", "paths": [], "human_gate": False,
                           "acceptance": ["test_m1_entry_gate_check"]}]}
        self.assertEqual(validate_gate_task(plan, "M1-ENTRY")["id"], "M1-ENTRY")
        plan["tasks"][0]["human_gate"] = True
        with self.assertRaisesRegex(GateError, "human-gated"):
            validate_gate_task(plan, "M1-ENTRY")

    def test_gate_rejects_tasks_with_owned_paths(self):
        plan = {"tasks": [{"id": "M1-ENTRY", "paths": ["crates/"], "human_gate": False,
                           "acceptance": ["test_m1_entry_gate_check"]}]}
        with self.assertRaisesRegex(GateError, "owns repository paths"):
            validate_gate_task(plan, "M1-ENTRY")

    def test_gate_requires_all_dependency_issues_closed(self):
        task = {"depends_on": ["M0-CLOSEOUT", "M1-CORE"]}
        indexed = {"M0-CLOSEOUT": {"state": "closed"}, "M1-CORE": {"state": "open"}}
        self.assertEqual(open_blockers(task, indexed), ["M1-CORE: issue is still open"])

    def test_gate_rejects_unseeded_dependency_issue(self):
        self.assertEqual(open_blockers({"depends_on": ["M0-PLAN"]}, {}),
                         ["M0-PLAN: issue not seeded"])

    def test_task_issue_markers_are_unique(self):
        issues = [
            {"number": 1, "body": "<!-- helmet-plan:task:M0-PLAN -->", "state": "closed"},
            {"number": 2, "body": "<!-- helmet-plan:task:M0-PLAN -->", "state": "open"},
        ]
        with self.assertRaisesRegex(GateError, "duplicate"):
            index_task_issues(issues)


if __name__ == "__main__":
    unittest.main()
