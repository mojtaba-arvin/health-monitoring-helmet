import json
from pathlib import Path


ROOT = Path(__file__).parents[1]
JOURNEY_DIR = ROOT / "docs" / "ux" / "journeys"
README = JOURNEY_DIR / "README.md"
MATRIX = JOURNEY_DIR / "journey-matrix.json"
PERSONA_DOC = ROOT / "docs" / "ux" / "personas.md"
ROLE_MATRIX = ROOT / "docs" / "ux" / "role-needs-matrix.yaml"


def _journeys():
    return json.loads(MATRIX.read_text(encoding="utf-8"))["journeys"]


def _by_id():
    return {journey["id"]: journey for journey in _journeys()}


def _role_personas():
    return {
        persona["id"]: persona
        for persona in json.loads(ROLE_MATRIX.read_text(encoding="utf-8"))["personas"]
    }


def test_worker_journey_covers_pairing_status_local_alert_and_sos():
    journey = _by_id()["worker-setup-status-alert-sos"]
    assert {"pairing", "status", "local_alert", "sos"} <= set(journey["coverage"])
    assert journey["primary_issue"] == 965


def test_responder_journey_covers_assignment_acknowledgement_route_and_closeout():
    journey = _by_id()["responder-assignment-ack-route-closeout"]
    assert {"assignment", "acknowledgement", "route", "closeout"} <= set(journey["coverage"])
    assert journey["primary_issue"] == 949


def test_manager_journey_covers_live_view_alert_review_and_reporting():
    journey = _by_id()["safety-manager-live-alert-review-reporting"]
    assert {"live_view", "alert_review", "reporting"} <= set(journey["coverage"])
    assert journey["primary_issue"] == 957


def test_researcher_journey_covers_import_experiment_and_provenance():
    journey = _by_id()["researcher-import-experiment-provenance"]
    assert {"import", "experiment", "provenance"} <= set(journey["coverage"])
    assert journey["primary_issue"] == 1002


def test_each_journey_includes_failure_recovery_privacy_and_permission_paths():
    for journey in _journeys():
        assert len(journey["failure_paths"]) >= 3, journey["id"]
        for failure in journey["failure_paths"]:
            assert failure["when"], journey["id"]
            assert failure["detection"], journey["id"]
            assert failure["recovery"], journey["id"]
            assert failure["user_feedback"], journey["id"]
        assert journey["privacy_controls"], journey["id"]
        assert journey["authorization"]["existing_roles"] is not None
        assert journey["authorization"]["planned_role"], journey["id"]
        assert journey["authorization"]["planned_permissions"], journey["id"]
        assert journey["authorization"]["explicit_exclusions"], journey["id"]
        assert journey["evidence_boundary"], journey["id"]


def test_journeys_reconcile_to_source_personas_and_role_matrix():
    personas = _role_personas()
    assert {journey["persona_id"] for journey in _journeys()} == {
        "worker", "responder", "safety_manager", "researcher"
    }
    for journey in _journeys():
        persona = personas[journey["persona_id"]]
        auth = journey["authorization"]
        assert auth["existing_roles"] == persona["existing_roles"]
        assert auth["existing_purposes"] == persona["existing_purposes"]
        assert auth["planned_role"] == persona["planned_role"]
        assert auth["planned_permissions"] == persona["planned_permissions"]
        assert set(auth["explicit_exclusions"]) <= set(persona["explicit_exclusions"])
    persona_text = PERSONA_DOC.read_text(encoding="utf-8")
    for heading in ("## Worker", "## Responder", "## Safety Manager", "## Researcher"):
        assert heading in persona_text


def test_journeys_preserve_privacy_and_synthetic_evidence_boundaries():
    matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
    assert "Synthetic/local-mock" in matrix["authority"]["evidence_boundary"]
    for journey in _journeys():
        boundary = journey["evidence_boundary"].lower()
        assert "synthetic" in boundary
        assert "no real" in boundary or "no human" in boundary
    text = README.read_text(encoding="utf-8").lower()
    assert "not claims" in text
    assert "real participant" in text
    assert "fail closed" in text


def test_journey_ids_and_traceability_are_unique_and_complete():
    journeys = _journeys()
    ids = [journey["id"] for journey in journeys]
    assert len(ids) == len(set(ids)) == 4
    assert {journey["primary_issue"] for journey in journeys} == {965, 949, 957, 1002}
    for journey in journeys:
        assert 950 in journey["consumer_issues"]
        assert journey["trigger"]
        assert journey["preconditions"]
        assert journey["happy_path"]
