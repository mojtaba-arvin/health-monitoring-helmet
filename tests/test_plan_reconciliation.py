from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
COVERAGE_PATH = ROOT / "docs" / "plan" / "maintainer-supplied-product-proposal-coverage-map.json"
COVERAGE_MARKDOWN = ROOT / "docs" / "plan" / "maintainer-supplied-product-proposal-coverage-map.md"

COMPLETIONS = (
    ("docs/plan/tasks/m4-requirements.json", "M4-S6-PROFILE-CATALOG", 944, 1281),
    ("docs/plan/tasks/m4-requirements.json", "M4-S7-EVENT-ENGINE", 947, 1270),
    ("docs/plan/tasks/m4-post-1090-platform-quality.json", "M4-S3-DUAL-LAYER-FALL", 1033, 1267),
    ("docs/plan/tasks/m4-requirements.json", "M4-S7-CENTRAL-OUTBOX", 948, 1271),
    ("docs/plan/tasks/m4-requirements.json", "M4-S11-GLIBC-RETIRE", 1067, 1262),
    ("docs/plan/tasks/m4-requirements.json", "M4-PLAN-RECONCILE", 1183, 1194),
)


class PlanReconciliationTests(unittest.TestCase):
    def test_closed_merged_m4_tasks_have_verified_plan_and_coverage_evidence(self):
        fragments = {}
        for relative_path, task_id, issue_number, pr_number in COMPLETIONS:
            path = ROOT / relative_path
            if relative_path not in fragments:
                fragments[relative_path] = json.loads(path.read_text(encoding="utf-8"))
            task = next((item for item in fragments[relative_path]["tasks"] if item["id"] == task_id), None)
            self.assertIsNotNone(task, f"missing task {task_id}")
            self.assertEqual(task["issue"], issue_number)
            self.assertEqual(task["status"], "verified")
            self.assertEqual(task["execution_readiness"], "COMPLETE")
            self.assertEqual(task["completed_by_pr"], pr_number)
            self.assertIn(f"PR #{pr_number}", task["next_action"])

        coverage = json.loads(COVERAGE_PATH.read_text(encoding="utf-8"))
        rows = {row["issue"]: row for row in coverage["m4_task_rows"]}
        for _, _, issue_number, pr_number in COMPLETIONS:
            if issue_number == 1033:
                continue  # This post-1090 task is in its own fragment, not m4-requirements.json.
            row = rows.get(issue_number)
            self.assertIsNotNone(row, f"missing coverage row for Issue #{issue_number}")
            self.assertEqual(row["issue_state"], "closed")
            self.assertEqual(row["plan_status"], "verified")
            self.assertEqual(row["readiness"], "COMPLETE")
            self.assertEqual(row["completed_by_pr"], pr_number)

        self.assertIn(1033, next(section for section in coverage["top_level_sections"] if section["id"] == "1")["issues"])
        self.assertIn(1033, next(stage for stage in coverage["delivery_stages"] if stage["id"] == 3)["issues"])

    def test_open_diataxis_and_quickstart_work_remains_planned(self):
        coverage = json.loads(COVERAGE_PATH.read_text(encoding="utf-8"))
        rows = {row["issue"]: row for row in coverage["m4_task_rows"]}
        for issue_number in (1000, 1007):
            row = rows[issue_number]
            self.assertEqual(row["issue_state"], "open")
            self.assertEqual(row["plan_status"], "planned")
            self.assertEqual(row["readiness"], "READY")
            self.assertIsNone(row["completed_by_pr"])

    def test_coverage_rows_exactly_match_the_canonical_m4_requirements_fragment(self):
        fragment = json.loads((ROOT / "docs" / "plan" / "tasks" / "m4-requirements.json").read_text(encoding="utf-8"))
        expected = {task["issue"] for task in fragment["tasks"] if isinstance(task.get("issue"), int)}
        coverage = json.loads(COVERAGE_PATH.read_text(encoding="utf-8"))
        actual = {row["issue"] for row in coverage["m4_task_rows"]}
        self.assertEqual(actual, expected)

    def test_human_readable_coverage_map_preserves_completion_and_follow_up_evidence(self):
        document = COVERAGE_MARKDOWN.read_text(encoding="utf-8")
        for pr_number in (1194, 1262, 1267, 1270, 1271):
            self.assertIn(f"PR #{pr_number}", document)
        self.assertIn("Issue #1033", document)
        self.assertIn("Issue #1274", document)


if __name__ == "__main__":
    unittest.main()
