import json
from pathlib import Path

from gateway.authorization import ROLE_PURPOSES


ROOT = Path(__file__).parents[1]
PERSONAS = ROOT / "docs" / "ux" / "personas.md"
MATRIX = ROOT / "docs" / "ux" / "role-needs-matrix.yaml"
EXPECTED = {"worker", "responder", "safety_manager", "researcher", "operator_devops"}


def _matrix():
    # The companion YAML is deliberately JSON-compatible YAML 1.2 so the
    # standard library can validate it without adding a parser dependency.
    return json.loads(MATRIX.read_text(encoding="utf-8"))


def test_all_five_source_personas_are_documented():
    data = _matrix()
    assert {row["id"] for row in data["personas"]} == EXPECTED
    document = PERSONAS.read_text(encoding="utf-8")
    for label in ("Worker", "Responder", "Safety Manager", "Researcher", "Operator / DevOps"):
        assert f"## {label}" in document


def test_persona_roles_map_to_existing_or_planned_rbac_permissions():
    for persona in _matrix()["personas"]:
        existing_roles = persona["existing_roles"]
        assert existing_roles or persona["planned_role"]
        for role in existing_roles:
            assert role in ROLE_PURPOSES
        for purpose in persona["existing_purposes"]:
            assert any(purpose in ROLE_PURPOSES[role] for role in existing_roles)
        assert persona["planned_role"]
        assert persona["planned_permissions"]


def test_sensitive_data_visibility_is_minimized_per_persona():
    for persona in _matrix()["personas"]:
        assert persona["data_visibility"]
        exclusions = set(persona["explicit_exclusions"])
        assert exclusions
        assert exclusions & {
            "credentials", "identity_credentials", "secrets", "secret_values",
            "access_tokens", "direct_identifiers", "unapproved_human_data",
        } or persona["id"] in {"responder", "safety_manager"}
        assert "*" not in persona["data_visibility"]
        assert "*" not in persona["planned_permissions"]


def test_persona_documents_define_needs_fears_and_success_outcomes():
    for persona in _matrix()["personas"]:
        assert persona["needs"]
        assert persona["fears"]
        assert persona["critical_tasks"]
        assert persona["success_outcomes"]


def test_planned_persona_permissions_are_not_misrepresented_as_existing_roles():
    data = _matrix()
    assert data["authority"]["evidence_boundary"]
    researcher = next(row for row in data["personas"] if row["id"] == "researcher")
    assert researcher["existing_roles"] == []
    assert researcher["planned_role"] == "researcher"
    responder = next(row for row in data["personas"] if row["id"] == "responder")
    assert responder["planned_role"] == "responder"
    assert not responder["existing_purposes"]
    assert "not evidence of participant research" in PERSONAS.read_text(encoding="utf-8")
