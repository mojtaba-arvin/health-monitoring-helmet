import unittest
from pathlib import Path

from tools.task_graph import load_plan, validate_plan


MERGE_SHA = "c734f39bf51b0294fa7d0ee01f2c02043f80f0e8"


class SignedReleasePlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        plan_path = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
        cls.plan = load_plan(plan_path)
        validate_plan(cls.plan, require_issue_mapping=True)
        cls.tasks = {task["id"]: task for task in cls.plan["tasks"]}

    def test_signed_release_foundation_records_exact_merge_provenance(self):
        task = self.tasks["M4-FND-SIGNED-RELEASES"]
        self.assertEqual(task["issue"], 1035)
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertEqual(task["completed_by_pr"], 1418)
        self.assertEqual(task["completed_by_sha"], MERGE_SHA)

    def test_workflow_integration_records_verified_completion_provenance(self):
        task = self.tasks["M4-SIGNED-RELEASE-CI"]
        self.assertEqual(task["issue"], 1419)
        self.assertEqual(task["status"], "verified")
        self.assertFalse(task["agent_executable"])
        self.assertEqual(task["execution_readiness"], "COMPLETE")
        self.assertFalse(task["human_gate"])
        self.assertFalse(task["mandatory_gate"])
        self.assertEqual(task["completed_by_pr"], 1422)
        self.assertEqual(
            task["completed_by_sha"],
            "8188a64192bf740d46f88f147d5a6f5baa28758",
        )
        self.assertIn("PR #1468", task["next_action"])
        self.assertIn("52172424044", task["next_action"])
        self.assertIn(".github/workflows/product-release.yml", task["paths"])
        self.assertIn(".github/workflows/firmware-matrix.yml", task["paths"])
        self.assertIn("M4-FND-SIGNED-RELEASES", task["depends_on"])
        self.assertIn("M4-FIRMWARE-MATRIX", task["depends_on"])
        self.assertIn("M4-S4-BSP-NRF-DONGLE", task["depends_on"])

    def test_secure_boot_waits_for_protected_release_workflow_integration(self):
        task = self.tasks["M4-FND-SECURE-BOOT"]
        self.assertIn("M4-SIGNED-RELEASE-CI", task["depends_on"])
        self.assertIn(
            "test_secure_boot_consumes_only_artifacts_verified_by_protected_release_workflows",
            task["acceptance"],
        )


if __name__ == "__main__":
    unittest.main()
