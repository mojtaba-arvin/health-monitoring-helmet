import json
import unittest
from pathlib import Path

from gateway.authorization import ROLE_PURPOSES


ROOT = Path(__file__).parents[1]
PERSONAS = ROOT / "docs" / "ux" / "personas.md"
MATRIX = ROOT / "docs" / "ux" / "role-needs-matrix.yaml"
EXPECTED = {"worker", "responder", "safety_manager", "researcher", "operator_devops"}


class UXPersonaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(MATRIX.read_text(encoding="utf-8"))
        cls.personas = cls.data["personas"]
        cls.document = PERSONAS.read_text(encoding="utf-8")

    def test_all_five_source_personas_are_documented(self):
        self.assertEqual({row["id"] for row in self.personas}, EXPECTED)
        for label in ("Worker", "Responder", "Safety Manager", "Researcher", "Operator / DevOps"):
            with self.subTest(persona=label):
                self.assertIn(f"## {label}", self.document)

    def test_persona_roles_map_to_existing_or_planned_rbac_permissions(self):
        for persona in self.personas:
            with self.subTest(persona=persona["id"]):
                existing_roles = persona["existing_roles"]
                self.assertTrue(existing_roles or persona["planned_role"])
                for role in existing_roles:
                    self.assertIn(role, ROLE_PURPOSES)
                for purpose in persona["existing_purposes"]:
                    self.assertTrue(any(purpose in ROLE_PURPOSES[role] for role in existing_roles))
                self.assertTrue(persona["planned_role"])
                self.assertTrue(persona["planned_permissions"])

    def test_sensitive_data_visibility_is_minimized_per_persona(self):
        for persona in self.personas:
            with self.subTest(persona=persona["id"]):
                self.assertTrue(persona["data_visibility"])
                exclusions = set(persona["explicit_exclusions"])
                self.assertTrue(exclusions)
                self.assertTrue(
                    exclusions & {
                        "credentials", "identity_credentials", "secrets", "secret_values",
                        "access_tokens", "direct_identifiers", "unapproved_human_data",
                    }
                    or persona["id"] in {"responder", "safety_manager"}
                )
                self.assertNotIn("*", persona["data_visibility"])
                self.assertNotIn("*", persona["planned_permissions"])

    def test_persona_documents_define_needs_fears_and_success_outcomes(self):
        for persona in self.personas:
            with self.subTest(persona=persona["id"]):
                self.assertTrue(persona["needs"])
                self.assertTrue(persona["fears"])
                self.assertTrue(persona["critical_tasks"])
                self.assertTrue(persona["success_outcomes"])

    def test_planned_persona_permissions_are_not_misrepresented_as_existing_roles(self):
        self.assertTrue(self.data["authority"]["evidence_boundary"])
        researcher = next(row for row in self.personas if row["id"] == "researcher")
        self.assertEqual(researcher["existing_roles"], [])
        self.assertEqual(researcher["planned_role"], "researcher")
        responder = next(row for row in self.personas if row["id"] == "responder")
        self.assertEqual(responder["planned_role"], "responder")
        self.assertFalse(responder["existing_purposes"])
        self.assertIn("not evidence of participant research", self.document)


if __name__ == "__main__":
    unittest.main()
