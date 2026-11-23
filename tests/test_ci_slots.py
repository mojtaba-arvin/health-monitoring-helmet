from unittest.mock import patch

from tools.orchestrate import slot_report

STATE = {"schema_version": 1, "max_slots": 2,
         "slot_labels": ["ci-slot-1", "ci-slot-2"]}


def report(mode, prs):
    with patch("tools.orchestrate.read_state", return_value=STATE), \
         patch("tools.orchestrate.ci_mode", return_value=mode), \
         patch("tools.orchestrate.workflow_runs", return_value=[]):
        return slot_report("mojtaba-arvin/health-monitoring-helmet", prs)


def pr(number, labels):
    return {"number": number, "headRefName": f"agent/{number}",
            "labels": [{"name": label} for label in labels], "isDraft": False}


def test_normal_mode_exposes_two_global_slots():
    result = report("normal", [])
    assert result["free_slots"] == 2
    assert result["free_slot_labels"] == ["ci-slot-1", "ci-slot-2"]


def test_slot_label_is_persistent_occupancy():
    result = report("normal", [pr(10, ["ci-slot-1"])])
    assert result["free_slots"] == 1
    assert result["free_slot_labels"] == ["ci-slot-2"]


def test_duplicate_slot_assignments_fail_closed():
    result = report("normal", [pr(10, ["ci-slot-1"]), pr(11, ["ci-slot-1"])])
    assert result["free_slots"] == 0


def test_lean_and_frozen_modes_reduce_admission():
    assert report("lean", [])[ "free_slots"] == 1
    assert report("frozen", [])[ "free_slots"] == 0
    assert report("frozen", [pr(10, ["ci-allow"])])[ "free_slots"] == 1
