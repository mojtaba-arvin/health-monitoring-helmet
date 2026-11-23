#!/usr/bin/env python3
"""Validate a small, explicit multi-agent task DAG without executing agents."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TASK_ID = re.compile(r"^[A-Z][A-Z0-9_-]{1,31}$")
STATUSES = {"planned", "ready", "in_progress", "blocked", "implemented", "verified"}
ROOT = Path(__file__).resolve().parents[1]


class GraphError(ValueError):
    """Raised when a task graph is ambiguous or unsafe."""


def validate_graph(document: object) -> list[str]:
    if not isinstance(document, dict) or document.get("schema_version") != 1:
        raise GraphError("schema_version must be 1")
    tasks = document.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise GraphError("tasks must be a non-empty list")

    by_id: dict[str, dict] = {}
    path_owners: list[tuple[str, str]] = []
    for task in tasks:
        if not isinstance(task, dict):
            raise GraphError("each task must be an object")
        task_id = task.get("id")
        if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id):
            raise GraphError(f"invalid task id: {task_id!r}")
        if task_id in by_id:
            raise GraphError(f"duplicate task id: {task_id}")
        if not isinstance(task.get("title"), str) or not task["title"].strip():
            raise GraphError(f"{task_id}: title is required")
        if not isinstance(task.get("issue"), int) or task["issue"] < 1:
            raise GraphError(f"{task_id}: issue must be a positive integer")
        if task.get("status") not in STATUSES:
            raise GraphError(f"{task_id}: invalid status")
        deps = task.get("depends_on", [])
        paths = task.get("owns_paths", [])
        if not isinstance(deps, list) or any(not isinstance(x, str) for x in deps):
            raise GraphError(f"{task_id}: depends_on must be a list of task ids")
        if not isinstance(paths, list) or any(not isinstance(x, str) or not x for x in paths):
            raise GraphError(f"{task_id}: owns_paths must be a list of non-empty paths")
        for path in paths:
            candidate = Path(path)
            if candidate.is_absolute() or ".." in candidate.parts:
                raise GraphError(f"{task_id}: unsafe owned path {path!r}")
            for previous, owner in path_owners:
                if path == previous or path.startswith(previous.rstrip("/") + "/") or previous.startswith(path.rstrip("/") + "/"):
                    raise GraphError(f"path ownership overlaps: {owner} ({previous}) and {task_id} ({path})")
            path_owners.append((path, task_id))
        by_id[task_id] = task

    for task_id, task in by_id.items():
        for dependency in task.get("depends_on", []):
            if dependency not in by_id:
                raise GraphError(f"{task_id}: unknown dependency {dependency}")
            if dependency == task_id:
                raise GraphError(f"{task_id}: task cannot depend on itself")

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(task_id: str) -> None:
        if task_id in visiting:
            raise GraphError(f"dependency cycle includes {task_id}")
        if task_id in visited:
            return
        visiting.add(task_id)
        for dependency in by_id[task_id].get("depends_on", []):
            visit(dependency)
        visiting.remove(task_id)
        visited.add(task_id)

    for task_id in by_id:
        visit(task_id)
    return [task_id for task_id in by_id if all(dep in visited for dep in by_id[task_id].get("depends_on", []))]



def validate_plan(document: object) -> list[str]:
    """Validate the richer plan.yaml contract before any GitHub mutation."""
    if not isinstance(document, dict) or document.get("schema_version") != 1:
        raise GraphError("plan schema_version must be 1")
    epics = document.get("epics")
    tasks = document.get("tasks")
    if not isinstance(epics, list) or not epics or not isinstance(tasks, list) or not tasks:
        raise GraphError("plan must contain non-empty epics and tasks")
    epic_ids = [epic.get("id") for epic in epics if isinstance(epic, dict)]
    if len(epic_ids) != len(epics) or len(set(epic_ids)) != len(epic_ids):
        raise GraphError("epic IDs must be unique strings")
    if any(not isinstance(value, str) or not value for value in epic_ids):
        raise GraphError("epic IDs must be non-empty strings")

    by_id: dict[str, dict] = {}
    path_owners: list[tuple[str, str]] = []
    required = {"id", "title", "milestone", "area", "tier", "paths", "depends_on",
                "acceptance", "evidence_required", "human_gate", "research", "parallel_group"}
    for task in tasks:
        if not isinstance(task, dict):
            raise GraphError("each plan task must be an object")
        task_id = task.get("id")
        if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id):
            raise GraphError(f"invalid task id: {task_id!r}")
        if task_id in by_id:
            raise GraphError(f"duplicate task id: {task_id}")
        missing = required - task.keys()
        if missing:
            raise GraphError(f"{task_id}: missing fields {sorted(missing)}")
        if not isinstance(task["title"], str) or not task["title"].strip():
            raise GraphError(f"{task_id}: title is required")
        if task["milestone"] not in epic_ids:
            raise GraphError(f"{task_id}: unknown milestone {task['milestone']}")
        if task["tier"] not in {"T0", "T1", "T2", "T3", "T4"}:
            raise GraphError(f"{task_id}: invalid CI tier")
        for field in ("evidence_required", "human_gate", "research"):
            if type(task[field]) is not bool:
                raise GraphError(f"{task_id}: {field} must be boolean")
        if not isinstance(task["parallel_group"], str) or not task["parallel_group"]:
            raise GraphError(f"{task_id}: parallel_group is required")
        if task["research"] and not any(path.startswith("docs/adr/") for path in task["paths"]):
            raise GraphError(f"{task_id}: research tasks require a dedicated ADR path")
        if not isinstance(task["acceptance"], list) or not task["acceptance"] or any(
            not isinstance(name, str) or not name for name in task["acceptance"]
        ):
            raise GraphError(f"{task_id}: acceptance must contain named checks")
        if not isinstance(task["depends_on"], list) or any(
            not isinstance(dep, str) for dep in task["depends_on"]
        ):
            raise GraphError(f"{task_id}: depends_on must be a list of task IDs")
        if not isinstance(task["paths"], list) or any(
            not isinstance(path, str) or not path for path in task["paths"]
        ):
            raise GraphError(f"{task_id}: paths must be a list of non-empty strings")
        for path in task["paths"]:
            candidate = Path(path)
            if candidate.is_absolute() or ".." in candidate.parts or "\\" in path:
                raise GraphError(f"{task_id}: unsafe owned path {path!r}")
            for previous, owner in path_owners:
                if path == previous or path.startswith(previous.rstrip("/") + "/") or previous.startswith(path.rstrip("/") + "/"):
                    raise GraphError(f"path ownership overlaps: {owner} ({previous}) and {task_id} ({path})")
            path_owners.append((path, task_id))
        by_id[task_id] = task

    for task_id, task in by_id.items():
        for dependency in task["depends_on"]:
            if dependency not in by_id:
                raise GraphError(f"{task_id}: unknown dependency {dependency}")
            if dependency == task_id:
                raise GraphError(f"{task_id}: task cannot depend on itself")

    visiting: set[str] = set()
    visited: set[str] = set()
    def visit(task_id: str) -> None:
        if task_id in visiting:
            raise GraphError(f"dependency cycle includes {task_id}")
        if task_id in visited:
            return
        visiting.add(task_id)
        for dependency in by_id[task_id]["depends_on"]:
            visit(dependency)
        visiting.remove(task_id)
        visited.add(task_id)

    for task_id in by_id:
        visit(task_id)

    def transitively_depends_on(task_id: str, target: str) -> bool:
        pending = list(by_id[task_id]["depends_on"])
        seen: set[str] = set()
        while pending:
            current = pending.pop()
            if current == target:
                return True
            if current not in seen:
                seen.add(current)
                pending.extend(by_id[current]["depends_on"])
        return False

    for milestone in ("M1", "M2", "M3", "M4", "M5"):
        entry = f"{milestone}-ENTRY"
        if entry not in by_id:
            raise GraphError(f"{milestone}: milestone entry task is missing")
        for task_id, task in by_id.items():
            if task["milestone"] == milestone and task_id != entry and not transitively_depends_on(task_id, entry):
                raise GraphError(f"{task_id}: must depend on milestone entry {entry}")

    return list(by_id)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph", type=Path, help="UTF-8 JSON task graph")
    args = parser.parse_args()
    try:
        document = json.loads(args.graph.read_text(encoding="utf-8"))
        validate_graph(document)
    except (OSError, UnicodeError, json.JSONDecodeError, GraphError) as exc:
        print(f"task-graph: {exc}", file=sys.stderr)
        return 1
    print(f"task-graph: valid ({len(document['tasks'])} tasks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
