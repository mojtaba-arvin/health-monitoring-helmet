"""Completeness checks for the full-scope product proposal coverage map."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs" / "plan"
MAP_PATH = PLAN / "maintainer-supplied-product-proposal-coverage-map.json"
TASK_FRAGMENT = PLAN / "tasks" / "m4-requirements.json"


def load_map():
    return json.loads(MAP_PATH.read_text(encoding="utf-8"))


def test_all_top_level_stages_foundations_and_ux_sections_are_present():
    coverage = load_map()
    assert len(coverage["top_level_sections"]) == 12
    assert [int(item["id"]) for item in coverage["top_level_sections"]] == list(range(1, 13))
    assert len(coverage["delivery_stages"]) == 14
    assert [item["id"] for item in coverage["delivery_stages"]] == list(range(1, 15))
    assert coverage["pre_stage"]["id"] == 0
    assert coverage["pre_stage"]["counts_as_delivery_stage"] is False
    assert len(coverage["engineering_foundations"]) == 19
    assert [item["id"] for item in coverage["engineering_foundations"]] == [f"4.{n}" for n in range(1, 20)]
    assert len(coverage["ux_sections"]) == 7
    assert [item["id"] for item in coverage["ux_sections"]] == [f"5.{n}" for n in range(1, 8)]


def test_every_m4_task_fragment_issue_is_mapped():
    coverage = load_map()
    fragment = json.loads(TASK_FRAGMENT.read_text(encoding="utf-8"))
    expected = {task["issue"] for task in fragment["tasks"] if isinstance(task.get("issue"), int)}
    actual = {row["issue"] for row in coverage["m4_task_rows"]}
    assert actual == expected


def test_every_coverage_row_has_a_delivery_issue():
    coverage = load_map()
    rows = (
        coverage["top_level_sections"]
        + coverage["delivery_stages"]
        + coverage["engineering_foundations"]
        + coverage["ux_sections"]
    )
    for row in rows:
        issue_numbers = row.get("issues")
        if issue_numbers is None:
            issue_numbers = [row.get("epic")]
        assert issue_numbers
        assert all(isinstance(number, int) and number > 0 for number in issue_numbers)


def test_source_revision_and_private_location_metadata_are_not_published():
    coverage = load_map()
    forbidden = {"source_sha", "source_revision", "source_url", "source_path", "private_source_path"}
    assert forbidden.isdisjoint(coverage.keys())
    assert "private source identity, location, and revision metadata are intentionally omitted" in coverage["authority"]


def test_full_scope_execution_policy_does_not_defer_software_for_hardware():
    policy = " ".join(load_map()["implementation_policy"]).lower()
    assert "without waiting for physical hardware" in policy
    assert "only genuinely physical acceptance" in policy


def test_closed_m4_issues_have_verified_plan_status_and_merge_provenance():
    coverage = load_map()
    for row in coverage["m4_task_rows"]:
        if row["issue_state"] == "closed":
            assert row["plan_status"] == "verified", row["issue"]
            assert row["completed_by_pr"] is not None, row["issue"]

def test_recently_merged_m4_tasks_have_exact_pr_evidence():
    coverage = load_map()
    rows = {row["issue"]: row for row in coverage["m4_task_rows"]}
    fragment = json.loads(TASK_FRAGMENT.read_text(encoding="utf-8"))
    tasks = {task["issue"]: task for task in fragment["tasks"] if isinstance(task.get("issue"), int)}
    expected = {944: 1281, 947: 1270, 948: 1271, 1000: None, 1007: None, 1067: 1262, 1183: 1194}
    for issue, pr_number in expected.items():
        row = rows[issue]
        task = tasks[issue]
        if pr_number is None:
            assert row["issue_state"] == "open"
            assert row["plan_status"] == "planned"
            assert row["completed_by_pr"] is None
            assert task["status"] == "planned"
        else:
            assert row["issue_state"] == "closed"
            assert row["plan_status"] == "verified"
            assert row["completed_by_pr"] == pr_number
            assert task["status"] == "verified"
            assert task["completed_by_pr"] == pr_number

    responder = tasks[949]
    assert responder["paths"] == [
        "dashboard/responder/",
        "tests/test_responder_app.py",
        "tests/e2e/test_responder_pwa.py",
        "tests/e2e/test_responder_offline_workflow.py",
    ]
    assert "M4-S7-CENTRAL-OUTBOX-WIRING" in responder["depends_on"]
    assert "M4-PLAN-RECONCILE-DEC23" in responder["depends_on"]

    # Stage 3 dual-layer fall and its protocol integration live in the
    # post-1090 fragment, not duplicated in the m4-requirements coverage rows.
    assert 1033 not in tasks
    post_path = PLAN / "tasks" / "m4-post-1090-platform-quality.json"
    post_tasks = json.loads(post_path.read_text(encoding="utf-8"))["tasks"]
    post_by_issue = {task["issue"]: task for task in post_tasks if isinstance(task.get("issue"), int)}
    assert post_by_issue[1033]["status"] == "verified"
    assert post_by_issue[1033]["completed_by_pr"] == 1267
    assert post_by_issue[1263]["status"] == "verified"
    assert post_by_issue[1263]["completed_by_pr"] == 1325

