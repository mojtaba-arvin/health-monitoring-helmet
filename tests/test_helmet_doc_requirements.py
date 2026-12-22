import json
import unittest
from pathlib import Path


REGISTER = (
    Path(__file__).parents[1]
    / "docs"
    / "requirements"
    / "maintainer-supplied product proposal-requirements.yaml"
)


class HelmetDocRequirementsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(REGISTER.read_text(encoding="utf-8"))

    def test_requirement_ids_are_unique_and_stable(self):
        ids = [row["id"] for row in self.data["requirements"] + self.data["nfrs"]]
        self.assertTrue(ids)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(isinstance(value, str) and value.strip() for value in ids))

    def test_every_requirement_maps_to_component_issue_and_verification(self):
        for row in self.data["requirements"]:
            with self.subTest(requirement=row["id"]):
                self.assertTrue(row["component"].strip())
                self.assertIsInstance(row["issue"], int)
                self.assertGreater(row["issue"], 0)
                self.assertTrue(row["verification"].strip())
                self.assertTrue(row["nfr_ids"])
                self.assertIn(row["status"], {"implemented", "planned", "proposed", "blocked"})

    def test_user_stories_have_given_when_then_acceptance(self):
        stories = [
            row["user_story"]
            for row in self.data["requirements"]
            if row["kind"] == "stakeholder"
        ]
        self.assertGreaterEqual(len(stories), 5)
        for story in stories:
            with self.subTest(story=story):
                for key in ("given", "when", "then"):
                    self.assertTrue(story.get(key, "").strip())

    def test_nfrs_cover_latency_capacity_availability_security_and_maintainability(self):
        domains = {row["domain"] for row in self.data["nfrs"]}
        self.assertLessEqual(
            {"latency", "capacity", "availability", "security", "maintainability"},
            domains,
        )

    def test_unverified_targets_are_marked_proposed_not_asserted(self):
        latency = next(row for row in self.data["nfrs"] if row["id"] == "NFR-LAT-01")
        self.assertEqual(latency["status"], "proposed")
        self.assertIn("not yet approved", latency["statement"].lower())
        self.assertTrue(self.data["authority"]["evidence_boundary"])


if __name__ == "__main__":
    unittest.main()
