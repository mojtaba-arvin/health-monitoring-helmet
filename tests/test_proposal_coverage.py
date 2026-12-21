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
