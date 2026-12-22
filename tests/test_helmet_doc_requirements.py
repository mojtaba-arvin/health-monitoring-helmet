from pathlib import Path

import yaml


REGISTER = (
    Path(__file__).parents[1]
    / "docs"
    / "requirements"
    / "maintainer-supplied product proposal-requirements.yaml"
)


def _register():
    return yaml.safe_load(REGISTER.read_text(encoding="utf-8"))


def test_requirement_ids_are_unique_and_stable():
    data = _register()
    ids = [row["id"] for row in data["requirements"] + data["nfrs"]]
    assert ids
    assert len(ids) == len(set(ids))
    assert all(isinstance(value, str) and value.strip() for value in ids)


def test_every_requirement_maps_to_component_issue_and_verification():
    for row in _register()["requirements"]:
        assert row["component"].strip()
        assert isinstance(row["issue"], int) and row["issue"] > 0
        assert row["verification"].strip()
        assert row["nfr_ids"]
        assert row["status"] in {"implemented", "planned", "proposed", "blocked"}


def test_user_stories_have_given_when_then_acceptance():
    stories = [
        row["user_story"]
        for row in _register()["requirements"]
        if row["kind"] == "stakeholder"
    ]
    assert len(stories) >= 5
    for story in stories:
        assert all(story.get(key, "").strip() for key in ("given", "when", "then"))


def test_nfrs_cover_latency_capacity_availability_security_and_maintainability():
    domains = {row["domain"] for row in _register()["nfrs"]}
    assert {
        "latency",
        "capacity",
        "availability",
        "security",
        "maintainability",
    } <= domains


def test_unverified_targets_are_marked_proposed_not_asserted():
    data = _register()
    latency = next(row for row in data["nfrs"] if row["id"] == "NFR-LAT-01")
    assert latency["status"] == "proposed"
    assert "not yet approved" in latency["statement"].lower()
    assert data["authority"]["evidence_boundary"]
