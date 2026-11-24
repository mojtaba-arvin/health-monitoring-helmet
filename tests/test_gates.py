import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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

    def test_m0_closeout_excludes_budget_and_private_backup(self):
        plan = json.loads((ROOT / "docs" / "plan" / "plan.yaml").read_text(encoding="utf-8"))
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertFalse({"M0-BUDGET", "M0-BUDGET-OWNER", "M0-ARCHIVE"} & tasks.keys())
        self.assertEqual(set(tasks["M0-CLOSEOUT"]["depends_on"]), {"M0-ENTRY", "M0-BOOTSTRAP", "M0-ONBOARDING"})

    def test_m0_plan_depends_on_merge_gate(self):
        plan = json.loads((ROOT / "docs" / "plan" / "plan.yaml").read_text(encoding="utf-8"))
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertEqual(tasks["M0-MERGE"]["depends_on"], [])
        self.assertIn("M0-MERGE", tasks["M0-PLAN"]["depends_on"])

    def test_governance_docs_reflect_owner_authorization(self):
        paths = ["AGENTS.md", "README.md", "docs/STATUS.md",
                 "docs/spec/ENGINEERING.md", "docs/spec/ACCEPTANCE.md",
                 "docs/spec/COVERAGE-MATRIX.md", "docs/spec/AGENT-ORCHESTRATION.md",
                 "docs/spec/CI-BUDGET-CONTROLS.md", "docs/spec/AGENT-READINESS.md",
                 "docs/plan/ORCHESTRATION.md"]
        contents = {path: (ROOT / path).read_text(encoding="utf-8") for path in paths}
        self.assertIn("M0–M5", contents["docs/spec/ENGINEERING.md"])
        self.assertIn("ADR 0014", contents["AGENTS.md"])
        self.assertIn("ci-slot-1", contents["docs/spec/CI-BUDGET-CONTROLS.md"]) 
        self.assertIn("project-specific billing integration", contents["docs/spec/CI-BUDGET-CONTROLS.md"].lower())
        self.assertIn("HELMET_REVIEW_COMMAND", contents["docs/spec/AGENT-ORCHESTRATION.md"])
        self.assertIn(
            "STATE: HOSTED-MERGE-ACTIVE; PLAN-SEEDED; DEPENDENCIES-RECONCILED; "
            "M0-FOUNDATION-GATES-CLOSED; BLIND-ONBOARDING-PENDING",
            contents["docs/STATUS.md"],
        )
        self.assertIn("M0-ONBOARDING (#48) is OPEN / NOT RUN", contents["docs/STATUS.md"])
        self.assertIn("M0-CLOSEOUT (#51) and epic Issue #4 remain open", contents["docs/STATUS.md"])
        self.assertNotIn("PLAN-SEED-ISSUES-CREATED; DEPENDENCY-RECONCILIATION-PENDING", contents["docs/STATUS.md"])
        self.assertNotIn("STATE: IMPLEMENTATION-IN-PR", contents["docs/STATUS.md"])

    def test_task_issue_markers_are_unique(self):
        issues = [
            {"number": 1, "body": "<!-- helmet-plan:task:M0-PLAN -->", "state": "closed"},
            {"number": 2, "body": "<!-- helmet-plan:task:M0-PLAN -->", "state": "open"},
        ]
        with self.assertRaisesRegex(GateError, "duplicate"):
            index_task_issues(issues)


if __name__ == "__main__":
    unittest.main()
