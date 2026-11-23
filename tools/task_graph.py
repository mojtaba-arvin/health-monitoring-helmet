#!/usr/bin/env python3
"""Validate a small, explicit multi-agent task DAG without executing agents."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath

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
        if isinstance(task.get("issue"), bool) or not isinstance(task.get("issue"), int) or task["issue"] < 1:
            raise GraphError(f"{task_id}: issue must be a positive integer")
        if not isinstance(task.get("status"), str) or task["status"] not in STATUSES:
            raise GraphError(f"{task_id}: invalid status")
        deps = task.get("depends_on", [])
        paths = task.get("owns_paths", [])
        if not isinstance(deps, list) or any(not isinstance(x, str) for x in deps):
            raise GraphError(f"{task_id}: depends_on must be a list of task ids")
        if not isinstance(paths, list) or any(not isinstance(x, str) or not x for x in paths):
            raise GraphError(f"{task_id}: owns_paths must be a list of non-empty paths")
        for path in paths:
            candidate = PurePosixPath(path)
            if ("\\" in path or candidate.is_absolute() or not candidate.parts
                    or any(part in {".", ".."} for part in candidate.parts)
                    or candidate.as_posix() != path):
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
