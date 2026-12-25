#!/usr/bin/env python3
"""Validate the canonical M0..M5 execution plan before any GitHub mutation."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath

TASK_ID = re.compile(r"^[A-Z][A-Z0-9_-]{1,31}$")
STATUSES = {"planned", "ready", "in_progress", "blocked", "implemented", "verified"}
WORK_CLASSES = {
    "CORE_IMPLEMENTATION",
    "AGENT_SOLVABLE_INVESTIGATION",
    "AUTOMATED_ACCEPTANCE",
    "OWNER_ONLY_ACTION",
    "THIRD_PARTY_ACTION",
    "POST_COMPLETION_REAL_WORLD_ACCEPTANCE",
}
EXECUTION_READINESS = {"READY", "WAITING_DEPENDENCY", "BLOCKED"}


class GraphError(ValueError):
    """Raised when a task graph is ambiguous or unsafe."""


ISSUE_TITLE_PATTERN = re.compile(r"^[a-z][a-z0-9-]*\([a-z0-9]+(?:-[a-z0-9]+)*\): [a-z0-9][a-z0-9 ,:'\"/()+=_-]*$")


def validate_issue_title(value: object, context: str) -> None:
    if (not isinstance(value, str) or len(value) > 100
            or not ISSUE_TITLE_PATTERN.fullmatch(value)):
        raise GraphError(
            f"{context}: issue_title must match 'type(kebab-scope): lowercase summary' and be at most 100 characters"
        )


EXIT_GATES = {"M0": "M0-CLOSEOUT", "M1": "M1-GATE", "M2": "M2-GATE",
              "M3": "M3-GATE", "M4": "M4-GATE", "M5": "M5-GATE"}

# Exact shared coordination files: workspace-root manifests, plan registry/seed contract,
# and the central graph validator/regression suite. ADR 0025 defines this bounded set.
SHARED_REGISTRY_PATHS = frozenset({
    "Cargo.lock",
    "Cargo.toml",
    "docs/plan/plan.yaml",
    "tests/test_seed_plan.py",
    "tests/test_task_graph.py",
    "tools/task_graph.py",
})
# Only direct-child lowercase/hyphenated JSON fragments are shared task registries.
# Nested paths, hidden names, Markdown, and other extensions remain exclusive.
SHARED_REGISTRY_PREFIXES = ("docs/plan/tasks/",)


def is_shared_registry_path(path: str) -> bool:
    if path in SHARED_REGISTRY_PATHS:
        return True
    return any(
        path.startswith(prefix)
        and bool(re.fullmatch(r"[a-z0-9][a-z0-9-]*\.json", path[len(prefix):]))
        for prefix in SHARED_REGISTRY_PREFIXES
    )



def load_plan(path: Path | str) -> dict:
    """Load the canonical plan and safely expand its JSON-compatible task fragments."""
    plan_path = Path(path)
    try:
        document = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GraphError(f"cannot read plan {plan_path}: {exc}") from exc
    if not isinstance(document, dict) or not isinstance(document.get("tasks"), list):
        raise GraphError("plan must contain a task list")
    fragments = document.get("task_fragments", [])
    if not isinstance(fragments, list):
        raise GraphError("task_fragments must be a list")
    root = plan_path.resolve().parent
    seen: set[Path] = set()
    for raw_path in fragments:
        if not isinstance(raw_path, str) or not raw_path or "\\" in raw_path:
            raise GraphError("task fragment paths must be non-empty relative POSIX paths")
        relative = PurePosixPath(raw_path)
        if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
            raise GraphError(f"unsafe task fragment path: {raw_path!r}")
        fragment_path = (root / Path(*relative.parts)).resolve()
        try:
            fragment_path.relative_to(root)
        except ValueError as exc:
            raise GraphError(f"task fragment escapes plan directory: {raw_path!r}") from exc
        if fragment_path in seen:
            raise GraphError(f"duplicate task fragment: {raw_path!r}")
        seen.add(fragment_path)
        try:
            fragment_document = json.loads(fragment_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise GraphError(f"cannot read task fragment {raw_path!r}: {exc}") from exc
        if (
            not isinstance(fragment_document, dict)
            or set(fragment_document) != {"tasks"}
            or not isinstance(fragment_document["tasks"], list)
        ):
            raise GraphError(f"task fragment {raw_path!r} must contain only a tasks list")
        document["tasks"].extend(fragment_document["tasks"])
    return document


def validate_plan(document: object, *, require_issue_mapping: bool = False) -> list[str]:
    """Validate plan structure; optionally enforce canonical GitHub Issue mapping."""
    if not isinstance(document, dict) or document.get("schema_version") != 1:
        raise GraphError("plan schema_version must be 1")
    epics, tasks = document.get("epics"), document.get("tasks")
    if not isinstance(epics, list) or not epics or not isinstance(tasks, list) or not tasks:
        raise GraphError("plan must contain non-empty epics and tasks")

    epic_ids = []
    for epic in epics:
        if not isinstance(epic, dict):
            raise GraphError("each epic must be an object")
        epic_id = epic.get("id")
        if not isinstance(epic_id, str) or not epic_id:
            raise GraphError("epic IDs must be non-empty strings")
        epic_ids.append(epic_id)
        if "issue_title" in epic:
            validate_issue_title(epic["issue_title"], f"{epic_id}")
        elif require_issue_mapping:
            raise GraphError(f"{epic_id}: issue_title is required")
        existing_issue = epic.get("existing_issue")
        if existing_issue is not None and (type(existing_issue) is not int or existing_issue < 1):
            raise GraphError(f"{epic_id}: existing_issue must be a positive integer or null")
    if len(set(epic_ids)) != len(epic_ids):
        raise GraphError("epic IDs must be unique")

    required = {"id", "title", "milestone", "area", "tier", "paths", "depends_on",
                "acceptance", "evidence_required", "human_gate", "research", "parallel_group"}
    by_id: dict[str, dict] = {}
    path_owners: list[tuple[str, str]] = []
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
        if "issue_title" in task:
            validate_issue_title(task["issue_title"], task_id)
        elif require_issue_mapping:
            raise GraphError(f"{task_id}: issue_title is required")
        if task["milestone"] not in epic_ids:
            raise GraphError(f"{task_id}: unknown milestone {task['milestone']!r}")
        if not isinstance(task["area"], str) or not task["area"].strip():
            raise GraphError(f"{task_id}: area is required")
        if task["tier"] not in {"T0", "T1", "T2", "T3", "T4"}:
            raise GraphError(f"{task_id}: invalid CI tier")
        for field in ("evidence_required", "human_gate", "research"):
            if type(task[field]) is not bool:
                raise GraphError(f"{task_id}: {field} must be boolean")
        if not isinstance(task["parallel_group"], str) or not task["parallel_group"].strip():
            raise GraphError(f"{task_id}: parallel_group is required")
        if not isinstance(task["acceptance"], list) or not task["acceptance"] or any(
            not isinstance(name, str) or not name.strip() for name in task["acceptance"]
        ):
            raise GraphError(f"{task_id}: acceptance must contain named checks")
        if not isinstance(task["depends_on"], list) or any(
            not isinstance(dep, str) or not dep for dep in task["depends_on"]
        ):
            raise GraphError(f"{task_id}: depends_on must be a list of task IDs")
        if len(set(task["depends_on"])) != len(task["depends_on"]):
            raise GraphError(f"{task_id}: duplicate dependency")
        if not isinstance(task["paths"], list) or any(
            not isinstance(path, str) or not path for path in task["paths"]
        ):
            raise GraphError(f"{task_id}: paths must be a list of non-empty strings")
        if task.get("phase_independent", False):
            if (task["tier"] != "T1" or task["research"] or task["evidence_required"]
                    or task["human_gate"] or not task["paths"]):
                raise GraphError(f"{task_id}: phase-independent tasks must be pathful T1 infrastructure without research, evidence, or human gates")
            if task.get("runtime_gate") != f"{task['milestone']}-ENTRY":
                raise GraphError(f"{task_id}: phase-independent task must name its exact milestone entry as runtime_gate")
        elif task.get("runtime_gate") is not None:
            raise GraphError(f"{task_id}: runtime_gate is only valid for phase-independent infrastructure")
        if "phase_independent" in task and type(task["phase_independent"]) is not bool:
            raise GraphError(f"{task_id}: phase_independent must be boolean")
        if "runtime_gate" in task and (
            not isinstance(task["runtime_gate"], str) or not task["runtime_gate"].strip()
        ):
            raise GraphError(f"{task_id}: runtime_gate must be a non-empty task ID")
        if "status" in task and (not isinstance(task["status"], str) or task["status"] not in STATUSES):
            raise GraphError(f"{task_id}: invalid status")
        if task.get("status") != "verified" and task.get("issue") is not None:
            classification_fields = (
                "work_class", "responsible_actor", "agent_executable",
                "execution_readiness", "lifecycle_boundary", "mandatory_gate",
                "next_action", "external_prerequisites",
            )
            missing_classification = [field for field in classification_fields if field not in task]
            if missing_classification:
                raise GraphError(
                    f"{task_id}: missing Issue-lifecycle classification fields {missing_classification}"
                )
            work_class = task["work_class"]
            if work_class not in WORK_CLASSES:
                raise GraphError(f"{task_id}: invalid work_class {work_class!r}")
            if type(task["agent_executable"]) is not bool:
                raise GraphError(f"{task_id}: agent_executable must be boolean")
            if task["execution_readiness"] not in EXECUTION_READINESS:
                raise GraphError(f"{task_id}: invalid execution_readiness")
            if task["agent_executable"] != (task["execution_readiness"] == "READY"):
                raise GraphError(f"{task_id}: agent_executable must reflect current execution readiness")
            for field in ("responsible_actor", "lifecycle_boundary", "next_action"):
                if not isinstance(task[field], str) or not task[field].strip():
                    raise GraphError(f"{task_id}: {field} must be non-empty text")
            if type(task["mandatory_gate"]) is not bool:
                raise GraphError(f"{task_id}: mandatory_gate must be boolean")
            if not isinstance(task["external_prerequisites"], list) or any(
                not isinstance(item, str) or not item.strip()
                for item in task["external_prerequisites"]
            ):
                raise GraphError(f"{task_id}: external_prerequisites must be a list of non-empty strings")
            if task.get("conditional_applicability") is not None and (
                not isinstance(task["conditional_applicability"], str)
                or not task["conditional_applicability"].strip()
            ):
                raise GraphError(f"{task_id}: conditional_applicability must be non-empty text when supplied")
        parent_issue = task.get("parent_issue")
        if parent_issue is not None and (type(parent_issue) is not int or parent_issue < 1):
            raise GraphError(f"{task_id}: parent_issue must be a positive integer or null")
        if "issue" in task and task["issue"] is not None:
            if type(task["issue"]) is not int or task["issue"] < 1:
                raise GraphError(f"{task_id}: issue must be a positive integer or null")
            if require_issue_mapping and "issue_reason" in task:
                raise GraphError(f"{task_id}: issue_reason is only valid when no task Issue is assigned")
        elif require_issue_mapping:
            reason = task.get("issue_reason")
            if not isinstance(reason, str) or not reason.strip():
                raise GraphError(f"{task_id}: a task without an Issue requires a non-empty issue_reason")
        elif "issue_reason" in task and (
            not isinstance(task["issue_reason"], str) or not task["issue_reason"].strip()
        ):
            raise GraphError(f"{task_id}: issue_reason must be a non-empty string")
        if "completed_by_pr" in task and (type(task["completed_by_pr"]) is not int or task["completed_by_pr"] < 1):
            raise GraphError(f"{task_id}: completed_by_pr must be a positive integer")
        if "close_after_seed" in task and type(task["close_after_seed"]) is not bool:
            raise GraphError(f"{task_id}: close_after_seed must be boolean")
        if task.get("completed_by_pr") and task.get("close_after_seed"):
            raise GraphError(f"{task_id}: choose one completion mechanism")

        for path in task["paths"]:
            candidate = PurePosixPath(path.rstrip("/"))
            if (not path.rstrip("/") or path.startswith("/") or "\\" in path
                    or ".." in candidate.parts or "." in candidate.parts or candidate.as_posix() == "."
                    or path.count("//") or path.rstrip("/") != candidate.as_posix()):
                raise GraphError(f"{task_id}: unsafe or noncanonical owned path {path!r}")
            normalized = candidate.as_posix()
            if (
                any(shared.startswith(normalized + "/") for shared in SHARED_REGISTRY_PATHS)
                or any(prefix.startswith(normalized + "/") for prefix in SHARED_REGISTRY_PREFIXES)
            ):
                raise GraphError(
                    f"{task_id}: cannot claim parent directory of shared registry path {normalized!r}"
                )
            if not is_shared_registry_path(normalized):
                path_owners.append((normalized, task_id))
        by_id[task_id] = task

    if require_issue_mapping:
        issue_owners: dict[int, str] = {}
        for epic in epics:
            issue_number = epic.get("existing_issue")
            if issue_number is not None:
                previous_owner = issue_owners.get(issue_number)
                if previous_owner is not None:
                    raise GraphError(f"GitHub Issue #{issue_number} is mapped to both {previous_owner} and epic {epic['id']}")
                issue_owners[issue_number] = f"epic {epic['id']}"
        for task_id, task in by_id.items():
            issue_number = task.get("issue")
            if issue_number is not None:
                previous_owner = issue_owners.get(issue_number)
                if previous_owner is not None:
                    raise GraphError(
                        f"GitHub Issue #{issue_number} is mapped to both {previous_owner} and {task_id}"
                    )
                issue_owners[issue_number] = task_id

    for task_id, task in by_id.items():
        for dependency in task["depends_on"]:
            if dependency not in by_id:
                raise GraphError(f"{task_id}: unknown dependency {dependency}")
            if dependency == task_id:
                raise GraphError(f"{task_id}: task cannot depend on itself")

    def depends_transitively(task_id: str, ancestor_id: str) -> bool:
        pending = list(by_id[task_id]["depends_on"])
        seen: set[str] = set()
        while pending:
            dependency = pending.pop()
            if dependency == ancestor_id:
                return True
            if dependency in seen:
                continue
            seen.add(dependency)
            pending.extend(by_id[dependency]["depends_on"])
        return False

    for index, (path, owner) in enumerate(path_owners):
        for other_path, other_owner in path_owners[index + 1:]:
            overlaps = (path == other_path or path.startswith(other_path + "/")
                        or other_path.startswith(path + "/"))
            if overlaps and not (depends_transitively(owner, other_owner)
                                 or depends_transitively(other_owner, owner)):
                raise GraphError(
                    f"path ownership overlaps without dependency ordering: "
                    f"{owner} ({path}) and {other_owner} ({other_path})"
                )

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

    def depends_transitively(task_id: str, target: str, seen: set[str] | None = None) -> bool:
        seen = set() if seen is None else seen
        if task_id in seen:
            return False
        seen.add(task_id)
        return any(dep == target or depends_transitively(dep, target, seen)
                   for dep in by_id[task_id]["depends_on"])

    for index, milestone in enumerate(epic_ids):
        entry_id = f"{milestone}-ENTRY"
        if entry_id not in by_id or by_id[entry_id]["milestone"] != milestone:
            raise GraphError(f"{milestone}: milestone entry task {entry_id} is required")
        if index:
            previous = epic_ids[index - 1]
            previous_exit = EXIT_GATES.get(previous)
            if not previous_exit or previous_exit not in by_id:
                raise GraphError(f"{previous}: milestone exit gate is required")
            if not depends_transitively(entry_id, previous_exit):
                raise GraphError(f"{entry_id}: must depend on previous milestone exit gate {previous_exit}")
        if milestone == "M0":
            continue
        for task_id, task in by_id.items():
            if task["milestone"] == milestone and task_id != entry_id:
                if task.get("phase_independent", False):
                    if task.get("runtime_gate") != entry_id:
                        raise GraphError(f"{task_id}: runtime_gate must be {entry_id}")
                    if depends_transitively(task_id, entry_id):
                        raise GraphError(f"{task_id}: phase-independent infrastructure must not depend on its runtime gate")
                    continue
                if not depends_transitively(task_id, entry_id):
                    raise GraphError(f"{task_id}: must depend transitively on milestone entry gate {entry_id}")

    protocol_tasks = {
        task_id for task_id, task in by_id.items()
        if any(path.startswith("evidence/protocols/") for path in task["paths"])
    }
    for task_id, task in by_id.items():
        if task_id.endswith("-EVAL") or task_id.endswith("-EXPERIMENT"):
            if not task["evidence_required"]:
                raise GraphError(f"{task_id}: experiment tasks must require an evidence manifest")
            if not any(protocol_id in task["depends_on"] for protocol_id in protocol_tasks):
                raise GraphError(f"{task_id}: experiment task must depend on a protocol task directly")

    return list(by_id)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="JSON-compatible YAML plan file")
    args = parser.parse_args()
    try:
        document = load_plan(args.plan)
        task_ids = validate_plan(document, require_issue_mapping=True)
    except (OSError, UnicodeError, json.JSONDecodeError, GraphError) as exc:
        print(f"task-graph: {exc}", file=sys.stderr)
        return 1
    print(f"task-graph: valid ({len(task_ids)} tasks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
