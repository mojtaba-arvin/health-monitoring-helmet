from unittest.mock import patch
from tools.orchestrate import slot_report
STATE = {"schema_version": 1, "max_slots": 2, "slot_labels": ["ci-slot-1", "ci-slot-2"]}
def report(mode, prs, runs=None):
    with patch("tools.orchestrate.read_state", return_value=STATE), patch("tools.orchestrate.ci_mode", return_value=mode), patch("tools.orchestrate.workflow_runs", return_value=runs or []):
        return slot_report("mojtaba-arvin/health-monitoring-helmet", prs)
def pr(number, *labels):
    return {"number": number, "headRefName": f"agent/{number}", "labels": [{"name": x} for x in labels], "isDraft": False}
def test_normal_has_two_slots():
    result = report("normal", [])
    assert result["free_slots"] == 2
    assert result["free_slot_labels"] == ["ci-slot-1", "ci-slot-2"]
def test_label_reserves_one_slot():
    result = report("normal", [pr(10, "ci-slot-1")])
    assert result["free_slots"] == 1
    assert result["free_slot_labels"] == ["ci-slot-2"]
def test_duplicate_slot_assignments_fail_closed():
    assert report("normal", [pr(10, "ci-slot-1"), pr(11, "ci-slot-1")])["free_slots"] == 0
def test_lean_and_frozen_modes_reduce_slots():
    assert report("lean", [])["free_slots"] == 1
    assert report("frozen", [])["free_slots"] == 0
    assert report("frozen", [pr(10, "ci-allow")])["free_slots"] == 1

def test_unlabelled_active_pr_run_consumes_slot():
    runs = [{"id": 1, "status": "in_progress", "head_branch": "agent/10"}]
    result = report("normal", [pr(10)], runs)
    assert result["used_slots"] == 1
    assert result["free_slots"] == 1
    assert result["free_slot_labels"] == ["ci-slot-2"]

def test_orphan_active_run_consumes_slot():
    runs = [{"id": 2, "status": "queued", "head_branch": "deleted-branch"}]
    result = report("normal", [], runs)
    assert result["orphan_active_runs"] == 1
    assert result["free_slots"] == 1
    assert result["free_slot_labels"] == ["ci-slot-2"]

def test_two_unassigned_active_runs_exhaust_slots():
    runs = [
        {"id": 3, "status": "in_progress", "head_branch": "agent/a"},
        {"id": 4, "status": "queued", "head_branch": "agent/b"},
    ]
    result = report("normal", [], runs)
    assert result["free_slots"] == 0
