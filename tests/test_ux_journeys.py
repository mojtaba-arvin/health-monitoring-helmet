import json
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
JOURNEY_DIR = ROOT / "docs" / "ux" / "journeys"
README = JOURNEY_DIR / "README.md"
MATRIX = JOURNEY_DIR / "journey-matrix.json"
PERSONA_DOC = ROOT / "docs" / "ux" / "personas.md"
ROLE_MATRIX = ROOT / "docs" / "ux" / "role-needs-matrix.yaml"


class UXJourneyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        cls.journeys = cls.matrix["journeys"]
        cls.by_id = {journey["id"]: journey for journey in cls.journeys}
        cls.personas = {
            persona["id"]: persona
            for persona in json.loads(ROLE_MATRIX.read_text(encoding="utf-8"))["personas"]
        }

    def test_worker_journey_covers_pairing_status_local_alert_and_sos(self):
        journey = self.by_id["worker-setup-status-alert-sos"]
        self.assertLessEqual(
            {"pairing", "status", "local_alert", "sos"},
            set(journey["coverage"]),
        )
        self.assertEqual(journey["primary_issue"], 965)

    def test_responder_journey_covers_assignment_acknowledgement_route_and_closeout(self):
        journey = self.by_id["responder-assignment-ack-route-closeout"]
        self.assertLessEqual(
            {"assignment", "acknowledgement", "route", "closeout"},
            set(journey["coverage"]),
        )
        self.assertEqual(journey["primary_issue"], 949)

    def test_manager_journey_covers_live_view_alert_review_and_reporting(self):
        journey = self.by_id["safety-manager-live-alert-review-reporting"]
        self.assertLessEqual(
            {"live_view", "alert_review", "reporting"},
            set(journey["coverage"]),
        )
        self.assertEqual(journey["primary_issue"], 957)

    def test_researcher_journey_covers_import_experiment_and_provenance(self):
        journey = self.by_id["researcher-import-experiment-provenance"]
        self.assertLessEqual(
            {"import", "experiment", "provenance"},
            set(journey["coverage"]),
        )
        self.assertEqual(journey["primary_issue"], 1002)

    def test_each_journey_includes_failure_recovery_privacy_and_permission_paths(self):
        for journey in self.journeys:
            with self.subTest(journey=journey["id"]):
                self.assertGreaterEqual(len(journey["failure_paths"]), 3)
                for failure in journey["failure_paths"]:
                    self.assertTrue(failure["when"])
                    self.assertTrue(failure["detection"])
                    self.assertTrue(failure["recovery"])
                    self.assertTrue(failure["user_feedback"])
                self.assertTrue(journey["privacy_controls"])
                self.assertIsNotNone(journey["authorization"]["existing_roles"])
                self.assertTrue(journey["authorization"]["planned_role"])
                self.assertTrue(journey["authorization"]["planned_permissions"])
                self.assertTrue(journey["authorization"]["explicit_exclusions"])
                self.assertTrue(journey["evidence_boundary"])

    def test_journeys_reconcile_to_source_personas_and_role_matrix(self):
        self.assertEqual(
            {journey["persona_id"] for journey in self.journeys},
            {"worker", "responder", "safety_manager", "researcher"},
        )
        for journey in self.journeys:
            with self.subTest(journey=journey["id"]):
                persona = self.personas[journey["persona_id"]]
                auth = journey["authorization"]
                self.assertEqual(auth["existing_roles"], persona["existing_roles"])
                self.assertEqual(auth["existing_purposes"], persona["existing_purposes"])
                self.assertEqual(auth["planned_role"], persona["planned_role"])
                self.assertEqual(auth["planned_permissions"], persona["planned_permissions"])
                self.assertLessEqual(
                    set(auth["explicit_exclusions"]),
                    set(persona["explicit_exclusions"]),
                )
        persona_text = PERSONA_DOC.read_text(encoding="utf-8")
        for heading in ("## Worker", "## Responder", "## Safety Manager", "## Researcher"):
            self.assertIn(heading, persona_text)

    def test_journeys_preserve_privacy_and_synthetic_evidence_boundaries(self):
        self.assertIn("Synthetic/local-mock", self.matrix["authority"]["evidence_boundary"])
        for journey in self.journeys:
            with self.subTest(journey=journey["id"]):
                boundary = journey["evidence_boundary"].lower()
                self.assertIn("synthetic", boundary)
                self.assertTrue("no real" in boundary or "no human" in boundary)
        readme = README.read_text(encoding="utf-8").lower()
        self.assertIn("not claims", readme)
        self.assertIn("real participant", readme)
        self.assertIn("fail closed", readme)

    def test_journey_ids_and_traceability_are_unique_and_complete(self):
        ids = [journey["id"] for journey in self.journeys]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 4)
        self.assertEqual(
            {journey["primary_issue"] for journey in self.journeys},
            {965, 949, 957, 1002},
        )
        for journey in self.journeys:
            with self.subTest(journey=journey["id"]):
                self.assertIn(950, journey["consumer_issues"])
                self.assertTrue(journey["trigger"])
                self.assertTrue(journey["preconditions"])
                self.assertTrue(journey["happy_path"])


if __name__ == "__main__":
    unittest.main()
