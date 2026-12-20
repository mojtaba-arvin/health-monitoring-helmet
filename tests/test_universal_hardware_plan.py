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

    def ancestors(self, task_id):
        pending = list(self.tasks[task_id]["depends_on"])
        found = set()
        while pending:
            dependency = pending.pop()
            if dependency in found:
                continue
            found.add(dependency)
            pending.extend(self.tasks[dependency]["depends_on"])
        return found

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
            "M4-ADR-0029": 612, "M4-SECOND-MCU-BSP": 613,
            "M4-BLE-TRANSPORT": 614, "M4-IRDA-TRANSPORT": 615,
            "M4-POWER-MANAGER": 616, "M4-ALERT-OUTPUTS": 617,
            "M4-MECHANICAL-INTEGRATION": 618, "M4-DEVICE-PROVISIONING": 619,
            "M4-FIRMWARE-UPDATE": 620, "M4-FIRMWARE-MATRIX": 621,
            "M4-PPG-QUALITY": 622, "M4-HR-ESTIMATOR": 623,
            "M4-SPO2-ESTIMATOR": 624, "M4-IMU-FALL-CANDIDATE": 711,
            "M4-SENSOR-FUSION": 626, "M4-PROFILE-BUDGETS": 627,
            "M4-DASHBOARD-ACCESSIBILITY": 628, "M4-PLAN-EXTENSION": 629,
            "M4-PLAN-SEED-RETRY": 631, "M0-PLAN-SEED-BOUNDED-EXECUTION": 634,\n            "M4-SIM-SIGNAL-MODELS": 888, "M4-SIM-BME280": 889,\n            "M4-RENODE-SENSOR-CHANNEL": 890,
        }
        self.assertEqual({key: self.tasks[key]["issue"] for key in expected}, expected)
        self.assertEqual(len(self.plan["tasks"]), 144)

    def test_profile_resolver_completion_provenance_is_exact(self):
        task = self.tasks["M4-PROFILE-RESOLVER"]
        self.assertEqual(
            (task["status"], task["completed_by_pr"], task["parent_issue"]),
            ("verified", 643, 580),
        )
        self.assertTrue({
            "M4-PLAN-GRAPH-CI",
            "M4-PLAN-EXTENSION",
            "M0-PLAN-SEED-BOUNDED-EXECUTION",
        }.issubset(set(task["depends_on"])))

    def test_second_vendor_bsp_completion_provenance_is_exact(self):
        task = self.tasks["M4-SECOND-MCU-BSP"]
        self.assertEqual(
            (task["status"], task["completed_by_pr"], task["parent_issue"]),
            ("verified", 650, 611),
        )
        self.assertTrue({
            "M4-PROFILE-RESOLVER",
            "M4-DRIVER-CONFORMANCE",
            "M4-PLAN-GRAPH-CI",
            "M4-PLAN-EXTENSION",
            "M0-PLAN-SEED-BOUNDED-EXECUTION",
        }.issubset(set(task["depends_on"])))
        self.assertIn("physical status remains UNVERIFIED", task["next_action"])

    def test_driver_conformance_completion_provenance_is_exact(self):
        task = self.tasks["M4-DRIVER-CONFORMANCE"]
        self.assertEqual(
            (task["status"], task["completed_by_pr"], task["parent_issue"]),
            ("verified", 648, 580),
        )
        self.assertTrue({
            "M4-DRIVER-CATALOG",
            "M4-BUS-ABSTRACTIONS",
            "M4-PLAN-GRAPH-CI",
            "M4-PLAN-EXTENSION",
            "M0-PLAN-SEED-BOUNDED-EXECUTION",
        }.issubset(set(task["depends_on"])))
        self.assertIn("target adapter and HIL evidence remain separate", task["next_action"])

    def test_driver_catalog_completion_provenance_is_exact(self):
        task = self.tasks["M4-DRIVER-CATALOG"]
        self.assertEqual(
            (task["status"], task["completed_by_pr"], task["parent_issue"]),
            ("verified", 645, 580),
        )
        self.assertTrue({
            "M4-PROFILE-RESOLVER",
            "M4-PLAN-GRAPH-CI",
            "M4-PLAN-EXTENSION",
            "M0-PLAN-SEED-BOUNDED-EXECUTION",
        }.issubset(set(task["depends_on"])))

    def test_bounded_seeder_is_software_only_and_not_a_physical_gate(self):
        task = self.tasks["M0-PLAN-SEED-BOUNDED-EXECUTION"]
        self.assertEqual(task["work_class"], "CORE_IMPLEMENTATION")
        self.assertFalse(task["mandatory_gate"])
        self.assertTrue(task["agent_executable"])
        self.assertTrue(task["execution_readiness"] == "READY")
        self.assertTrue({"M4-HIL", "M4-POWER-HIL", "M4-GATE", "M5-ENTRY"}.isdisjoint(set(task["depends_on"])))

    def test_bounded_seeder_task_owns_runtime_and_workflow_controls(self):
        task = self.tasks["M0-PLAN-SEED-BOUNDED-EXECUTION"]
        required_paths = {
            "tools/seed-plan.py", ".github/workflows/seed-plan.yml",
            "tests/test_seed_plan_runtime.py", "tests/test_seed_plan.py",
        }
        self.assertTrue(required_paths.issubset(set(task["paths"])))

    def test_bounded_seeder_completion_provenance_is_exact(self):
        task = self.tasks["M0-PLAN-SEED-BOUNDED-EXECUTION"]
        self.assertEqual((task["status"], task["completed_by_pr"], task["parent_issue"]), ("verified", 635, 4))

    def test_bounded_seeder_task_is_owned_by_m0_plan_epic(self):
        task = self.tasks["M0-PLAN-SEED-BOUNDED-EXECUTION"]
        self.assertEqual((task["issue"], task["parent_issue"], task["milestone"]), (634, 4, "M0"))
        self.assertEqual(task["status"], "verified")
        self.assertIn("M0-PLAN", task["depends_on"])
        self.assertIn("M4-PLAN-SEED-RETRY", task["depends_on"])

    def test_m4_epic_links_both_product_epics(self):
        m4 = next(epic for epic in self.plan["epics"] if epic["id"] == "M4")
        self.assertEqual(m4["related_epic_issues"], [580, 611])

    def test_invalid_parent_issue_is_rejected_by_plan_validator(self):
        candidate = json.loads(json.dumps(self.plan))
        candidate["tasks"][-1]["parent_issue"] = 0
        with self.assertRaisesRegex(GraphError, "parent_issue must be a positive integer"):
            validate_plan(candidate, require_issue_mapping=True)

    def test_universal_hardware_epic_has_expected_m4_child_task_set(self):
        tasks = [task for task in self.plan["tasks"] if task.get("parent_issue") == 580]
        self.assertEqual(len(tasks), 32)
        self.assertEqual({task["milestone"] for task in tasks}, {"M4"})
        self.assertTrue(all(task["issue"] in set(range(581, 608)) | {609, 631, 669, 794, 796} for task in tasks))

    def test_device_integration_epic_has_18_m4_children(self):
        tasks = [task for task in self.plan["tasks"] if task.get("parent_issue") == 611]
        self.assertEqual(len(tasks), 18)
        self.assertEqual({task["milestone"] for task in tasks}, {"M4"})
        self.assertTrue(all(task["issue"] in set(range(612, 630)) | {711} for task in tasks))

    def test_merged_architecture_and_plan_ci_provenance_is_exact(self):
        adr = self.tasks["M4-ADR-0028"]
        self.assertEqual((adr["status"], adr["completed_by_pr"], adr["parent_issue"]), ("verified", 608, 580))
        plan_ci = self.tasks["M4-PLAN-GRAPH-CI"]
        self.assertEqual((plan_ci["status"], plan_ci["completed_by_pr"]), ("verified", 610))
        second_adr = self.tasks["M4-ADR-0029"]
        self.assertEqual((second_adr["issue"], second_adr["parent_issue"], second_adr["status"], second_adr["completed_by_pr"]), (612, 611, "verified", 633))
        self.assertNotIn("M4-ADR-0029", second_adr["depends_on"])
        self.assertIn("M4-ADR-0028", second_adr["depends_on"])
        plan_extension = self.tasks["M4-PLAN-EXTENSION"]
        self.assertEqual((plan_extension["issue"], plan_extension["parent_issue"], plan_extension["status"], plan_extension["completed_by_pr"]), (629, 611, "verified", 630))
        retry_task = self.tasks["M4-PLAN-SEED-RETRY"]
        self.assertEqual((retry_task["issue"], retry_task["parent_issue"], retry_task["status"], retry_task["completed_by_pr"]), (631, 580, "verified", 632))

    def test_retry_task_depends_on_plan_graph_and_retryable_workflow_contract(self):
        retry_task = self.tasks["M4-PLAN-SEED-RETRY"]
        self.assertTrue({
            "M4-PLAN-GRAPH-CI",
            "M4-PLAN-EXTENSION",
            "M0-CI",
            "M1-ISSUE-SEEDER-HARDENING",
        }.issubset(set(retry_task["depends_on"])))

    def test_new_software_backlogs_do_not_change_physical_m4_exit_gate(self):
        gate = self.tasks["M4-GATE"]
        self.assertEqual(gate["depends_on"], ["M4-HIL", "M4-POWER-HIL", "M4-IRDA-SIR-HIL"])
        product_task_ids = {
            task["id"] for task in self.plan["tasks"]
            if task.get("parent_issue") in {580, 611}
        }
        self.assertEqual(len(product_task_ids), 50)
        self.assertTrue(product_task_ids.isdisjoint(set(gate["depends_on"])))

    def test_universal_hardware_tasks_wait_for_adr_0028(self):
        for task in self.plan["tasks"]:
            if task.get("parent_issue") == 580 and task["id"] != "M4-ADR-0028":
                self.assertIn("M4-ADR-0028", self.ancestors(task["id"]))

    def test_device_integration_tasks_wait_for_adr_0029_and_0028(self):
        for task in self.plan["tasks"]:
            if task.get("parent_issue") != 611 or task["id"] == "M4-ADR-0029":
                continue
            self.assertIn("M4-ADR-0028", self.ancestors(task["id"]))
            if task["id"] != "M4-PLAN-EXTENSION":
                self.assertIn("M4-ADR-0029", self.ancestors(task["id"]))


    def test_max86141_driver_completion_provenance_is_exact(self):
        task = self.tasks["M4-PPG-MAX86141"]
        self.assertEqual(
            (task["status"], task["completed_by_pr"], task["parent_issue"]),
            ("verified", 673, 580),
        )
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertTrue({
            "M4-DRIVER-CATALOG",
            "M4-DRIVER-CONFORMANCE",
            "M4-BUS-ABSTRACTIONS",
        }.issubset(set(task["depends_on"])))
        self.assertIn("Physical sensor qualification", task["next_action"])

    def test_icm42686_driver_scope_is_explicit_and_bounded(self):
        task = self.tasks["M4-IMU-ICM42686"]
        self.assertEqual(task["issue"], 590)
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["completed_by_pr"], 678)
        self.assertFalse(task["agent_executable"])
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["work_class"], "CORE_IMPLEMENTATION")
        self.assertFalse(task["mandatory_gate"])
        self.assertEqual(task["lifecycle_boundary"], "SOFTWARE_PRODUCT_COMPLETION")
        self.assertIn("M4-DRIVER-CONFORMANCE", task["depends_on"])
        self.assertIn("M4-SECOND-MCU-BSP", task["depends_on"])

    def test_hardware_contributor_docs_completion_provenance_is_exact(self):
        task = self.tasks["M4-CONTRIBUTOR-DOCS"]
        self.assertEqual(
            (task["status"], task["completed_by_pr"], task["parent_issue"]),
            ("verified", 680, 580),
        )
        self.assertFalse(task["agent_executable"])
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertIn("README.md", task["paths"])
        self.assertIn("tests/test_hardware_integration_docs.py", task["paths"])
        self.assertIn("M1-WORKER-EXECUTION", task["depends_on"])

    def test_max30102_driver_completion_provenance_is_exact(self):
        task = self.tasks["M4-PPG-MAX30102"]
        self.assertEqual(
            (task["status"], task["completed_by_pr"], task["parent_issue"]),
            ("verified", 676, 580),
        )
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertFalse(task["agent_executable"])
        self.assertTrue({
            "M4-DRIVER-CATALOG",
            "M4-DRIVER-CONFORMANCE",
            "M4-BUS-ABSTRACTIONS",
            "M4-SECOND-MCU-BSP",
            "M4-PPG-MAX86141",
        }.issubset(set(task["depends_on"])))
        self.assertIn("Physical optical performance remains unverified", task["next_action"])

    def test_virtual_hardware_completion_provenance_is_exact(self):
        task = self.tasks["M4-VIRTUAL-HARDWARE"]
        self.assertEqual(
            (task["status"], task["completed_by_pr"], task["parent_issue"]),
            ("verified", 674, 580),
        )
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertTrue({
            "M4-PROFILE-SCHEMA",
            "M4-PROFILE-RESOLVER",
            "M4-DRIVER-CATALOG",
            "M1-SIM",
        }.issubset(set(task["depends_on"])))
        self.assertIn("SIMULATED", task["next_action"])
        self.assertIn("Physical HIL acceptance", task["next_action"])


if __name__ == "__main__":
    unittest.main()
