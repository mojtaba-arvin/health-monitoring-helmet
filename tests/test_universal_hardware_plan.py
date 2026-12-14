import json
import unittest
from pathlib import Path

from tools.task_graph import GraphError, validate_plan


class UniversalHardwarePlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.plan = json.loads((root / "docs" / "plan" / "plan.yaml").read_text(encoding="utf-8"))
        cls.tasks = {task["id"]: task for task in cls.plan["tasks"]}

    def test_canonical_plan_maps_all_hardware_issues_once(self):
        validate_plan(self.plan, require_issue_mapping=True)
        expected = {
            "M4-ADR-0028": 606, "M4-PROFILE-SCHEMA": 581,
            "M4-PROFILE-RESOLVER": 582, "M4-PROFILE-REGISTRY": 583,
            "M4-PROFILE-ONBOARDING": 584, "M4-DRIVER-CATALOG": 585,
            "M4-DRIVER-TRUST": 586, "M4-BUS-ABSTRACTIONS": 587,
            "M4-PPG-MAX86141": 588, "M4-PPG-MAX30102": 589,
            "M4-IMU-ICM42686": 590, "M4-IMU-ALTERNATIVES": 591,
            "M4-ACQUISITION": 592, "M4-CALIBRATION": 593,
            "M4-VIRTUAL-HARDWARE": 594, "M4-DRIVER-CONFORMANCE": 595,
            "M4-DEVICE-INVENTORY": 596, "M4-TELEMETRY-VIEW": 597,
            "M4-DIAGNOSTICS": 598, "M4-CONFIG-ROLLOUT": 599,
            "M4-IDENTITY-AUDIT": 600, "M4-REMOTE-DEPLOYMENT": 601,
            "M4-FLEET-REPORTING": 602, "M4-DATA-LIFECYCLE": 603,
            "M4-COMPATIBILITY-MATRIX": 604, "M4-CONTRIBUTOR-DOCS": 605,
            "M4-HW-THREAT-MODEL": 607, "M4-PLAN-GRAPH-CI": 609,
        }
        self.assertEqual({key: self.tasks[key]["issue"] for key in expected}, expected)
        self.assertEqual(len(self.plan["tasks"]), 110)

    def test_invalid_parent_issue_is_rejected_by_plan_validator(self):
        candidate = json.loads(json.dumps(self.plan))
        candidate["tasks"][-1]["parent_issue"] = 0
        with self.assertRaisesRegex(GraphError, "parent_issue must be a positive integer"):
            validate_plan(candidate, require_issue_mapping=True)

    def test_product_epic_parent_is_explicit_and_milestone_is_preserved(self):
        product_tasks = [task for task in self.plan["tasks"] if task.get("parent_issue") == 580]
        self.assertEqual(len(product_tasks), 28)
        self.assertEqual({task["milestone"] for task in product_tasks}, {"M4"})
        self.assertTrue(all(task["issue"] in set(range(581, 608)) | {609} for task in product_tasks))

    def test_adr_completion_provenance_is_bound_to_merged_pr_608(self):
        adr = self.tasks["M4-ADR-0028"]
        self.assertEqual(adr["status"], "verified")
        self.assertEqual(adr["completed_by_pr"], 608)
        self.assertEqual(adr["parent_issue"], 580)
        plan_ci = self.tasks["M4-PLAN-GRAPH-CI"]
        self.assertEqual(plan_ci["status"], "verified")
        self.assertEqual(plan_ci["completed_by_pr"], 610)

    def test_new_software_backlog_does_not_change_physical_m4_exit_gate(self):
        gate = self.tasks["M4-GATE"]
        self.assertEqual(gate["depends_on"], ["M4-HIL", "M4-POWER-HIL", "M4-IRDA-SIR-HIL"])
        product_task_ids = {task["id"] for task in self.plan["tasks"] if task.get("parent_issue") == 580}
        self.assertTrue(product_task_ids.isdisjoint(set(gate["depends_on"])))

    def test_every_product_task_waits_for_the_accepted_architecture_decision(self):
        for task in self.plan["tasks"]:
            if task.get("parent_issue") != 580 or task["id"] == "M4-ADR-0028":
                continue
            pending = list(task["depends_on"])
            ancestors = set()
            while pending:
                dependency = pending.pop()
                if dependency in ancestors:
                    continue
                ancestors.add(dependency)
                pending.extend(self.tasks[dependency]["depends_on"])
            self.assertIn("M4-ADR-0028", ancestors)


if __name__ == "__main__":
    unittest.main()
