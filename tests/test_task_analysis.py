import json
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
ANALYSIS = ROOT / "docs" / "ux" / "task-analysis" / "task-analysis.json"
README = ROOT / "docs" / "ux" / "task-analysis" / "README.md"
JOURNEYS = ROOT / "docs" / "ux" / "journeys" / "journey-matrix.json"


class UXTaskAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(ANALYSIS.read_text(encoding="utf-8"))
        cls.tasks = cls.data["tasks"]
        cls.by_id = {task["id"]: task for task in cls.tasks}
        cls.journeys = json.loads(JOURNEYS.read_text(encoding="utf-8"))["journeys"]
        cls.journey_ids = {journey["id"] for journey in cls.journeys}

    def test_setup_task_analysis_covers_wrong_profile_flash_and_connection_failures(self):
        setup = self.by_id["first-helmet-setup"]
        failure_ids = {failure["id"] for failure in setup["failure_modes"]}
        self.assertLessEqual(
            {"wrong_profile", "flash_failure", "connection_failure"},
            failure_ids,
        )

    def test_each_failure_has_detection_message_and_recovery_action(self):
        for task in self.tasks:
            with self.subTest(task=task["id"]):
                self.assertTrue(task["failure_modes"])
                for failure in task["failure_modes"]:
                    with self.subTest(failure=failure["id"]):
                        for field in ("when", "detection", "prevention", "recovery", "user_message", "safe_state"):
                            self.assertTrue(failure.get(field, "").strip(), field)

    def test_progressive_disclosure_maps_fields_to_user_skill_level(self):
        levels = {level["id"]: level for level in self.data["skill_levels"]}
        self.assertEqual(set(levels), {"guided", "standard", "advanced"})
        for level_id, level in levels.items():
            with self.subTest(level=level_id):
                self.assertTrue(level["label"])
                self.assertTrue(level["purpose"])
                self.assertTrue(level["visible_fields"])
                self.assertTrue(level["guardrails"])
        guided = levels["guided"]
        advanced = levels["advanced"]
        self.assertIn("assigned_device_identity", guided["visible_fields"])
        self.assertIn("raw_logs", guided["collapsed_fields"])
        self.assertIn("firmware_hash", advanced["visible_fields"])
        self.assertTrue(any("does not grant authorization" in rule for rule in advanced["guardrails"]))

    def test_task_analysis_links_to_journey_acceptance_and_e2e_tests(self):
        required = {
            "first-helmet-setup": ("worker-setup-status-alert-sos", {965, 950}),
            "worker-local-alert-and-sos": ("worker-setup-status-alert-sos", {965, 950}),
            "responder-assignment-closeout": ("responder-assignment-ack-route-closeout", {949, 950}),
            "manager-stale-telemetry-triage": ("safety-manager-live-alert-review-reporting", {957, 950}),
            "researcher-import-provenance": ("researcher-import-experiment-provenance", {1002, 950}),
        }
        self.assertEqual(set(self.by_id), set(required))
        for task_id, (journey_id, issues) in required.items():
            with self.subTest(task=task_id):
                links = self.by_id[task_id]["links"]
                self.assertEqual(links["journey_id"], journey_id)
                self.assertIn(journey_id, self.journey_ids)
                self.assertLessEqual(issues, set(links["related_issues"]))

    def test_effort_estimates_are_design_hypotheses_not_measured_user_results(self):
        self.assertIn("design estimates", README.read_text(encoding="utf-8").lower())
        for task in self.tasks:
            with self.subTest(task=task["id"]):
                estimate = task["effort_estimate"]
                self.assertIn(estimate["band"], {"low", "low-to-moderate", "moderate", "moderate-to-high", "high"})
                self.assertEqual(estimate["basis"], "design_estimate")
                self.assertEqual(estimate["measurement_status"], "not_measured")
                self.assertGreater(estimate["primary_stages"], 0)

    def test_synthetic_and_physical_acceptance_boundaries_are_explicit(self):
        boundary = self.data["authority"]["evidence_boundary"].lower()
        self.assertIn("synthetic", boundary)
        self.assertIn("not measured", boundary)
        self.assertIn("physical-device", boundary)
        readme = README.read_text(encoding="utf-8").lower()
        self.assertIn("simulated flash", readme)
        self.assertIn("no physical board", readme)
        self.assertIn("real participant", readme)


if __name__ == "__main__":
    unittest.main()
