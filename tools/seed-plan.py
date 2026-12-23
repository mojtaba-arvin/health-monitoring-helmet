#!/usr/bin/env python3
"""Idempotently seed milestone epics, task issues, sub-issues, and dependencies."""
from __future__ import annotations
import argparse, json, re, subprocess, sys, time
from pathlib import Path
from typing import Any

from tools.task_graph import GraphError, load_plan, validate_issue_title, validate_plan

ROOT = Path(__file__).resolve().parents[1]
MARKER = re.compile(r"<!-- helmet-plan:(epic|task):([A-Z0-9-]+) -->")
LABELS = {"epic": ("5319e7", "Milestone epic"), "task": ("1d76db", "Engineering task"),
          "research": ("fbca04", "Research with cited sources"),
          "evidence-required": ("0e8a16", "Experiment PR requires validated evidence manifest")}

class SeedError(RuntimeError):
    pass

TRANSIENT_GH_ERROR = re.compile(
    r"HTTP (?:429|5\d\d)\b|timed? out|connection reset|connection refused|"
    r"temporarily unavailable|no server is currently available",
    re.IGNORECASE,
)
GH_MAX_ATTEMPTS = 5
GH_COMMAND_TIMEOUT_SECONDS = 30


def serialize_plan(plan: dict[str, Any]) -> str:
    """Serialize the canonical registry as deterministic compact JSON.

    The plan is intentionally JSON-compatible YAML so the task graph and seed
    workflow can parse it without a separate YAML dependency. Compact separators
    preserve every field while keeping the GitHub single-blob size below 200 KiB
    as the full product roadmap expands.
    """
    return json.dumps(plan, ensure_ascii=False, separators=(",", ":")) + "\n"


def persist_plan(plan: dict[str, Any], plan_path: Path) -> None:
    """Persist updated issue metadata without flattening ordered task fragments."""
    try:
        raw_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SeedError(f"cannot reload canonical plan before persistence: {exc}") from exc

    updated_tasks = plan.get("tasks")
    if not isinstance(updated_tasks, list):
        raise SeedError("expanded plan tasks must be a list")
    updated_by_id = {task.get("id"): task for task in updated_tasks}
    if None in updated_by_id or len(updated_by_id) != len(updated_tasks):
        raise SeedError("expanded plan contains a missing or duplicate task ID")

    updated_epics = plan.get("epics", raw_plan.get("epics", []))
    if not isinstance(updated_epics, list):
        raise SeedError("expanded plan epics must be a list")
    raw_plan["epics"] = updated_epics

    def write_atomic(destination: Path, serialized: str) -> None:
        temporary = destination.with_name(destination.name + ".tmp")
        temporary.write_text(serialized, encoding="utf-8")
        temporary.replace(destination)

    fragments = raw_plan.get("task_fragments", [])
    if not fragments:
        raw_plan["tasks"] = updated_tasks
        write_atomic(plan_path, serialize_plan(raw_plan))
        return

    seen: set[str] = set()

    def update_records(records: list[dict[str, Any]], context: str) -> list[dict[str, Any]]:
        updated_records = []
        for record in records:
            task_id = record.get("id")
            if task_id not in updated_by_id:
                raise SeedError(f"{context}: task {task_id!r} is missing from the expanded plan")
            if task_id in seen:
                raise SeedError(f"{context}: duplicate task {task_id!r} across canonical sources")
            seen.add(task_id)
            updated_records.append(updated_by_id[task_id])
        return updated_records

    raw_tasks = raw_plan.get("tasks", [])
    if not isinstance(raw_tasks, list):
        raise SeedError("canonical plan tasks must be a list")
    raw_plan["tasks"] = update_records(raw_tasks, str(plan_path))

    root = plan_path.resolve().parent
    pending_writes: list[tuple[Path, str]] = []
    for raw_fragment in fragments:
        if not isinstance(raw_fragment, str) or not raw_fragment:
            raise SeedError("canonical task fragment paths must be non-empty strings")
        fragment_path = (root / raw_fragment).resolve()
        try:
            fragment_path.relative_to(root)
        except ValueError as exc:
            raise SeedError(f"task fragment escapes plan directory: {raw_fragment!r}") from exc
        try:
            fragment = json.loads(fragment_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise SeedError(f"cannot read task fragment {raw_fragment!r}: {exc}") from exc
        if (
            not isinstance(fragment, dict)
            or set(fragment) != {"tasks"}
            or not isinstance(fragment["tasks"], list)
        ):
            raise SeedError(f"task fragment {raw_fragment!r} must contain only a tasks list")
        fragment["tasks"] = update_records(fragment["tasks"], raw_fragment)
        pending_writes.append((fragment_path, serialize_plan(fragment)))

    if seen != set(updated_by_id):
        missing = sorted(set(updated_by_id) - seen)
        raise SeedError(f"expanded tasks are not represented in canonical sources: {missing}")

    for destination, serialized in pending_writes:
        write_atomic(destination, serialized)
    write_atomic(plan_path, serialize_plan(raw_plan))


def gh_command_is_retry_safe(args: list[str]) -> bool:
    """Classify only read-only GitHub CLI commands as safe for automatic retry."""
    if not args:
        return False
    if args[0] == "api":
        method = "GET"
        if "--method" in args:
            index = args.index("--method")
            if index + 1 < len(args):
                method = args[index + 1].upper()
        return method in {"GET", "HEAD"}
    if args[0] == "issue" and len(args) > 1:
        return args[1] in {"list", "view"} or (args[1] == "edit" and "--help" in args)
    if args[0] == "pr" and len(args) > 1:
        return args[1] == "view"
    if args[:2] == ["auth", "status"] or args == ["--version"]:
        return True
    return False


def gh(args: list[str]) -> str:
    """Run gh with a finite timeout and retry only read-only operations."""
    retry_safe = gh_command_is_retry_safe(args)
    max_attempts = GH_MAX_ATTEMPTS if retry_safe else 1
    command_label = " ".join(args[:2]) or "unknown command"
    for attempt in range(max_attempts):
        try:
            result = subprocess.run(
                ["gh", *args],
                text=True,
                capture_output=True,
                check=False,
                timeout=GH_COMMAND_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            message = (
                f"GH_COMMAND_TIMEOUT: gh {command_label} exceeded "
                f"{GH_COMMAND_TIMEOUT_SECONDS}s. The operation may have partially applied "
                "a write; do not retry this mutation in-process. Re-run the idempotent "
                "plan seeder so it can reconcile canonical markers and existing edges."
            )
            if retry_safe and attempt + 1 < max_attempts:
                delay = min(2 ** attempt, 8)
                print(
                    f"seed-plan: read-only gh command timed out; retry "
                    f"{attempt + 1}/{max_attempts - 1} in {delay}s",
                    file=sys.stderr,
                )
                time.sleep(delay)
                continue
            raise SeedError(message) from exc
        if result.returncode == 0:
            return result.stdout.strip()
        message = result.stderr.strip() or result.stdout.strip() or "gh command failed"
        if (
            not retry_safe
            or attempt + 1 >= max_attempts
            or not TRANSIENT_GH_ERROR.search(message)
        ):
            raise SeedError(message)
        delay = min(2 ** attempt, 8)
        print(
            f"seed-plan: transient read-only GitHub CLI failure; retry "
            f"{attempt + 1}/{max_attempts - 1} in {delay}s: {message}",
            file=sys.stderr,
        )
        time.sleep(delay)
    raise SeedError("GitHub CLI retry loop exhausted")

def gh_json(args: list[str]) -> Any:
    try:
        return json.loads(gh(args))
    except json.JSONDecodeError as exc:
        raise SeedError(f"invalid JSON from gh: {exc}") from exc

def ensure_label(repo: str, name: str) -> None:
    color, description = LABELS.get(name, ("c5def5" if name.startswith("tier:") else "1d76db", name))
    gh(["label", "create", name, "--repo", repo, "--color", color,
        "--description", description, "--force"])

def ensure_milestones(repo: str, ids: list[str], dry_run: bool) -> dict[str, int]:
    existing = gh_json(["api", "--paginate", f"repos/{repo}/milestones?state=all&per_page=100"])
    by_title = {item["title"]: item["number"] for item in existing}
    for name in ids:
        if name not in by_title:
            if dry_run:
                print(f"DRY RUN: create milestone {name}")
                continue
            item = gh_json(["api", "--method", "POST", f"repos/{repo}/milestones",
                            "-f", f"title={name}", "-f", "state=open",
                            "-f", f"description=Engineering milestone {name}"])
            by_title[name] = item["number"]
    return by_title

def body_for(item: dict[str, Any], kind: str) -> str:
    lines = [f"<!-- helmet-plan:{kind}:{item['id']} -->", "## Goal", "",
             item.get("description", item.get("title", ""))]
    if kind == "task":
        if item.get("completed_by_pr"):
            lines += ["", f"Completion evidence: PR #{item['completed_by_pr']} must be merged before this seeded task can be closed."]
        if item.get("close_after_seed"):
            lines += ["", "Completion evidence: this task closes only after the idempotent seeder has created all planned Issues and dependency edges."]
        lines += ["", "## Acceptance criteria"]
        lines += [f"- [ ] {name}" for name in item["acceptance"]]
        lines += ["", "## Paths owned"]
        lines += [f"- {path}" for path in item["paths"]] or ["- No repository paths; external approval or milestone gate."]
        if item.get("work_class"):
            lines += ["", "## Actionability",
                      f"- Work class: {item['work_class']}",
                      f"- Responsible actor: {item['responsible_actor']}",
                      f"- Agent executable now: {str(item['agent_executable']).lower()}",
                      f"- Execution readiness: {item['execution_readiness']}",
                      f"- Lifecycle boundary: {item['lifecycle_boundary']}",
                      f"- Mandatory gate: {str(item['mandatory_gate']).lower()}",
                      f"- Next action: {item['next_action']}"]
            lines += [f"- External prerequisite: {value}" for value in item["external_prerequisites"]]
            if item.get("conditional_applicability"):
                lines += [f"- Conditional applicability: {item['conditional_applicability']}"]
        lines += ["", f"Milestone: {item['milestone']}",
                  f"Area: {item['area']} | Tier: {item['tier']} | Parallel group: {item['parallel_group']}",
                  f"Evidence manifest required: {str(item['evidence_required']).lower()}",
                  f"Owner attestation: not required | Research: {str(item['research']).lower()}",
                  f"Dependencies: {', '.join(item['depends_on']) if item['depends_on'] else 'None'}"]
        if item.get("phase_independent"):
            lines += ["", f"Phase-independent infrastructure: implementation may proceed before milestone entry; runtime gate for publication is {item['runtime_gate']}."]
        if item["research"]:
            lines += ["", "## Research contract",
                      "- Use official sources only; include exact revision/version, URL, and access date.",
                      "- Mark unverifiable facts UNVERIFIED; do not create implementation dependencies on them.",
                      "- Deliver an ADR or registry entry before dependent implementation is admitted."]
    return "\n".join(lines) + "\n"

def preserve_task_body(current_body: str, managed_body: str, marker: str) -> str:
    """Refresh managed task text without erasing original context or GitHub checkbox progress."""
    checked = {
        line[6:].strip()
        for line in current_body.splitlines()
        if line.startswith(("- [x] ", "- [X] "))
    }
    managed_lines = []
    for line in managed_body.splitlines():
        if line.startswith("- [ ] ") and line[6:].strip() in checked:
            line = "- [x] " + line[6:]
        managed_lines.append(line)
    refreshed = "\n".join(managed_lines).rstrip()
    if marker not in current_body:
        if not current_body.strip():
            return refreshed + "\n"
        return current_body.rstrip() + "\n\n" + marker + "\n"

    managed_headings = {"## Goal", "## Acceptance criteria", "## Paths owned", "## Research contract", "## Actionability"}
    lines = current_body.splitlines()
    preserved_sections = []
    index = 0
    while index < len(lines):
        start = index
        if lines[index].startswith("## "):
            heading = lines[index]
            index += 1
            while index < len(lines) and not lines[index].startswith("## "):
                index += 1
            if heading not in managed_headings:
                section = "\n".join(lines[start:index]).strip()
                if section:
                    preserved_sections.append(section)
        else:
            while index < len(lines) and not lines[index].startswith("## "):
                index += 1
            preamble = [line for line in lines[start:index] if line.strip() != marker]
            section = "\n".join(preamble).strip()
            if section:
                preserved_sections.append(section)
    if preserved_sections:
        refreshed += "\n\n" + "\n\n".join(preserved_sections)
    return refreshed + "\n"


def preserve_epic_body(current_body: str, marker: str) -> str:
    """Add the managed epic marker without replacing the legacy closeout ledger."""
    if marker in current_body:
        return current_body
    return current_body.rstrip() + "\n\n" + marker + "\n"


def verified_pr_merge_sha(repo: str, pr_number: int) -> str:
    """Return the merge SHA only when the referenced PR is actually merged."""
    result = gh_json(["pr", "view", str(pr_number), "--repo", repo, "--json", "state,mergeCommit"])
    merge_sha = (result.get("mergeCommit") or {}).get("oid")
    if result.get("state") != "MERGED" or not isinstance(merge_sha, str) or not merge_sha:
        raise SeedError(f"completion PR #{pr_number} is not merged; refusing to close seeded task")
    return merge_sha


def validate_completion_prs(repo: str, tasks: list[dict[str, Any]]) -> dict[int, str]:
    """Validate every pre-completed task reference before mutating GitHub."""
    verified = {}
    for task in tasks:
        number = task.get("completed_by_pr")
        if number is not None:
            if type(number) is not int or number < 1:
                raise SeedError(f"{task['id']}: completed_by_pr must be a positive PR number")
            verified[number] = verified_pr_merge_sha(repo, number)
    return verified


def close_completed_tasks(repo: str, tasks: list[dict[str, Any]],
                          task_numbers: dict[str, int], verified_prs: dict[int, str],
                          dry_run: bool) -> list[str]:
    """Close only mapped task Issues whose declared PR is merged or seeding action completed."""
    closed: set[str] = {
        task["id"] for task in tasks
        if task["id"] not in task_numbers and task.get("status") in {"implemented", "verified"}
    }
    closed_now: list[str] = []
    progress = True
    while progress:
        progress = False
        for task in tasks:
            task_id = task["id"]
            if task_id in closed or task_id not in task_numbers:
                continue
            if not (task.get("close_after_seed") or task.get("completed_by_pr")):
                continue
            dependencies_open = False
            for dependency in task["depends_on"]:
                if dependency in closed:
                    continue
                dependency_number = task_numbers.get(dependency)
                if dependency_number is None:
                    dependencies_open = True
                    break
                state = gh_json([
                    "issue", "view", str(dependency_number), "--repo", repo, "--json", "state"
                ]).get("state")
                if state != "CLOSED":
                    dependencies_open = True
                    break
            if dependencies_open:
                continue
            pr_number = task.get("completed_by_pr")
            if pr_number is not None and pr_number not in verified_prs:
                raise SeedError(f"{task_id}: completion PR was not verified")
            issue_number = task_numbers[task_id]
            state = gh_json(["issue", "view", str(issue_number), "--repo", repo, "--json", "state"]).get("state")
            if state == "OPEN":
                if dry_run:
                    print(f"DRY RUN: close completed task {task_id} (Issue #{issue_number})")
                else:
                    gh(["issue", "close", str(issue_number), "--repo", repo, "--reason", "completed"])
                    closed_now.append(task_id)
            elif state != "CLOSED":
                raise SeedError(f"{task_id}: unexpected GitHub issue state {state!r}")
            closed.add(task_id)
            progress = True
    return closed_now


def missing_dependencies(existing: set[int], expected: list[int]) -> list[int]:
    """Return only dependency edges that are not already present."""
    return [number for number in expected if number not in existing]


def stale_dependencies(existing: set[int], expected: list[int]) -> list[int]:
    """Return obsolete dependency edges so re-seeding reconciles the graph."""
    return sorted(existing - set(expected))


def blocked_by_numbers(value: Any) -> set[int]:
    """Normalize gh's blockedBy list and GraphQL connection representations.

    GitHub CLI versions may serialize the same GraphQL connection as a node list
    or as an object containing nodes and pagination metadata.
    """
    if isinstance(value, list):
        nodes = value
    elif isinstance(value, dict):
        nodes = value.get("nodes", [])
        if not isinstance(nodes, list):
            raise SeedError("blockedBy connection nodes must be a list")
        unexpected = set(value) - {"nodes", "totalCount", "pageInfo"}
        if unexpected:
            raise SeedError(f"unsupported blockedBy connection fields: {sorted(unexpected)}")
    else:
        raise SeedError("blockedBy must be a list or GraphQL connection object")

    numbers: set[int] = set()
    for edge in nodes:
        if not isinstance(edge, dict):
            raise SeedError("blockedBy edge must be an object")
        number = edge.get("number")
        if type(number) is not int or number < 1:
            raise SeedError("blockedBy edge must contain a positive integer issue number")
        numbers.add(number)
    return numbers


def sub_issue_numbers(repo: str, parent_number: int) -> set[int]:
    """Read existing children through the REST sub-issues endpoint."""
    items = gh_json(["api", f"repos/{repo}/issues/{parent_number}/sub_issues?per_page=100"])
    if not isinstance(items, list):
        raise SeedError(f"sub-issues response for parent #{parent_number} must be a list")
    numbers: set[int] = set()
    for item in items:
        if not isinstance(item, dict):
            raise SeedError(f"sub-issue for parent #{parent_number} must be an object")
        number = item.get("number")
        if type(number) is not int or number < 1:
            raise SeedError(f"sub-issue for parent #{parent_number} must contain a positive issue number")
        numbers.add(number)
    return numbers



def parent_issue_for(task: dict[str, Any], epic_ids: dict[str, int]) -> int:
    """Use an explicit product Epic when configured; otherwise preserve milestone parenting."""
    parent = task.get("parent_issue", epic_ids.get(task.get("milestone")))
    if type(parent) is not int or parent < 1:
        raise SeedError("task parent Issue must be a positive integer")
    return parent


def validate_parent_issue_snapshot(snapshot: Any, parent_number: int) -> None:
    """Require a custom parent to be an existing open Epic Issue."""
    if not isinstance(snapshot, dict) or snapshot.get("state") != "OPEN":
        raise SeedError(f"custom parent Issue #{parent_number} must exist and be open")
    labels = snapshot.get("labels")
    if not isinstance(labels, list) or not any(
        isinstance(label, dict) and label.get("name") == "epic" for label in labels
    ):
        raise SeedError(f"custom parent Issue #{parent_number} must carry the epic label")

def reconcile_labels(existing: set[str], desired: list[str]) -> tuple[list[str], list[str]]:
    """Reconcile plan-owned labels while preserving unrelated operational labels."""
    managed = {"epic", "task", "research", "human-gate", "blocked-human", "evidence-required"}
    def is_managed(label: str) -> bool:
        return label in managed or label.startswith(("area:", "tier:", "parallel-group:", "milestone:"))
    current_managed = {label for label in existing if is_managed(label)}
    desired_set = set(desired)
    return sorted(desired_set - existing), sorted(current_managed - desired_set)


def index_issue_markers(
    issues: list[dict[str, Any]], expected_numbers: dict[tuple[str, str], int] | None = None
) -> dict[tuple[str, str], int]:
    """Index plan markers, resolving only closed historical duplicates to the configured Issue."""
    expected_numbers = expected_numbers or {}
    grouped: dict[tuple[str, str], dict[int, dict[str, Any]]] = {}
    for issue in issues:
        for match in MARKER.finditer(issue.get("body") or ""):
            key = (match.group(1), match.group(2))
            grouped.setdefault(key, {})[issue["number"]] = issue
    result: dict[tuple[str, str], int] = {}
    for key, candidates in grouped.items():
        numbers = set(candidates)
        expected = expected_numbers.get(key)
        if len(numbers) == 1:
            marked = next(iter(numbers))
            if expected is not None and marked != expected:
                raise SeedError(f"{key} marker belongs to Issue #{marked}, not configured Issue #{expected}")
            result[key] = marked
            continue
        if expected is None:
            raise SeedError(f"duplicate issue marker {key} on Issues {sorted(numbers)} without a configured canonical Issue")
        noncanonical = [candidate for number, candidate in candidates.items() if number != expected]
        active_duplicates = [candidate["number"] for candidate in noncanonical if candidate.get("state") == "OPEN"]
        if active_duplicates:
            raise SeedError(f"ambiguous active duplicate marker {key}: configured Issue #{expected}; other open Issues {sorted(active_duplicates)}")
        result[key] = expected
        print(f"WARNING: duplicate historical marker {key} on Issues {sorted(numbers)}; using configured Issue #{expected}; no duplicate Issue was modified")
    return result


def marker_index(repo: str, expected_numbers: dict[tuple[str, str], int]) -> dict[tuple[str, str], int]:
    issues = gh_json(["issue", "list", "--repo", repo, "--state", "all", "--limit", "500",
                      "--json", "number,title,body,state"])
    return index_issue_markers(issues, expected_numbers)

def labels_for(item: dict[str, Any], kind: str) -> list[str]:
    if kind == "epic":
        return ["epic", f"milestone:{item['id']}"]
    labels = ([ "task" ] if item.get("agent_executable", True) else []) + [f"area:{item['area']}", f"tier:{item['tier']}", f"parallel-group:{item['parallel_group']}"]
    if item["research"]:
        labels.append("research")
    if item["evidence_required"]:
        labels.append("evidence-required")
    return labels


def upsert_issue(repo: str, item: dict[str, Any], kind: str, milestone: str,
                 indexed: dict[tuple[str, str], int], dry_run: bool) -> int | None:
    key = (kind, item["id"])
    marked_number = indexed.get(key)
    configured_number = item.get("existing_issue") if kind == "epic" else item.get("issue")
    if configured_number and marked_number and configured_number != marked_number:
        raise SeedError(f"{key} marker already belongs to Issue #{marked_number}, not configured Issue #{configured_number}")
    number = marked_number or configured_number
    if kind == "task" and number is None:
        if not item.get("issue_reason"):
            raise SeedError(f"{item['id']}: task has no configured or marked Issue and no issue_reason")
        if dry_run:
            print(f"DRY RUN: skip internal/completed task {item['id']} (no dedicated Issue)")
        return None
    try:
        validate_issue_title(item.get("issue_title"), item["id"])
    except GraphError as exc:
        raise SeedError(str(exc)) from exc
    title = item["issue_title"]
    labels = labels_for(item, kind)
    if dry_run:
        print(f"DRY RUN: {'update' if number else 'create'} {kind} {item['id']}")
        return number
    for label in labels:
        ensure_label(repo, label)
    body = body_for(item, kind)
    if number:
        current = gh_json(["issue", "view", str(number), "--repo", repo, "--json", "body,labels"])
        current_body = current.get("body") or ""
        if kind == "epic":
            marker = f"<!-- helmet-plan:epic:{item['id']} -->"
            current_body = preserve_epic_body(current_body, marker)
        elif kind == "task":
            marker = f"<!-- helmet-plan:task:{item['id']} -->"
            current_body = preserve_task_body(current_body, body, marker)
        else:
            current_body = body
        current_labels = {label.get("name") for label in current.get("labels", [])
                          if isinstance(label, dict) and isinstance(label.get("name"), str)}
        add_labels, remove_labels = reconcile_labels(current_labels, labels)
        command = ["issue", "edit", str(number), "--repo", repo, "--body", current_body,
                   "--milestone", milestone]
        command += ["--title", title]
        if add_labels:
            command += ["--add-label", ",".join(add_labels)]
        if remove_labels:
            command += ["--remove-label", ",".join(remove_labels)]
        gh(command)
    else:
        url = gh(["issue", "create", "--repo", repo, "--title", title, "--body", body,
                  "--milestone", milestone, "--label", ",".join(labels)])
        number = int(url.rstrip("/").split("/")[-1])
        indexed[key] = number
    return number

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="mojtaba-arvin/health-monitoring-helmet")
    parser.add_argument("--plan", type=Path, default=ROOT / "docs/plan/plan.yaml")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        plan = load_plan(args.plan)
        validate_plan(plan, require_issue_mapping=True)
        gh(["auth", "status"])
        version = gh(["--version"])
        match = re.search(r"gh version (\d+)\.(\d+)", version)
        if not match or tuple(map(int, match.groups())) < (2, 94):
            raise SeedError("GitHub CLI >= 2.94 is required")
        help_text = gh(["issue", "edit", "--help"])
        for flag in ("--parent", "--add-blocked-by", "--add-blocking"):
            if flag not in help_text:
                raise SeedError(f"gh issue edit does not support required flag {flag}")
        verified_prs = {} if args.dry_run else validate_completion_prs(args.repo, plan["tasks"])
        expected_numbers = {
            ("epic", epic["id"]): epic["existing_issue"]
            for epic in plan["epics"] if epic.get("existing_issue") is not None
        }
        expected_numbers.update({
            ("task", task["id"]): task["issue"]
            for task in plan["tasks"] if task.get("issue") is not None
        })
        indexed = marker_index(args.repo, expected_numbers)
        milestone_numbers = ensure_milestones(args.repo, [e["id"] for e in plan["epics"]], args.dry_run)
        for epic in plan["epics"]:
            number = upsert_issue(args.repo, epic, "epic", epic["id"], indexed, args.dry_run)
            if number is not None:
                epic["issue"] = number
        for task in plan["tasks"]:
            number = upsert_issue(args.repo, task, "task", task["milestone"], indexed, args.dry_run)
            if number is not None:
                task["issue"] = number
                task.pop("issue_reason", None)
        if not args.dry_run:
            validate_plan(plan, require_issue_mapping=True)
            epic_ids = {e["id"]: e["issue"] for e in plan["epics"]}
            task_ids = {t["id"]: t["issue"] for t in plan["tasks"] if t.get("issue") is not None}
            custom_parent_numbers = {
                task["parent_issue"] for task in plan["tasks"]
                if task.get("parent_issue") is not None
            }
            for parent_number in sorted(custom_parent_numbers):
                snapshot = gh_json([
                    "issue", "view", str(parent_number), "--repo", args.repo,
                    "--json", "state,labels",
                ])
                validate_parent_issue_snapshot(snapshot, parent_number)
            all_parent_numbers = set(epic_ids.values()) | custom_parent_numbers
            parent_children = {
                parent_number: sub_issue_numbers(args.repo, parent_number)
                for parent_number in all_parent_numbers
            }
            for task in plan["tasks"]:
                if task["id"] not in task_ids:
                    continue
                number = str(task_ids[task["id"]])
                parent_number = parent_issue_for(task, epic_ids)
                if int(number) not in parent_children[parent_number]:
                    gh(["issue", "edit", number, "--repo", args.repo, "--parent", str(parent_number)])
                    parent_children[parent_number].add(int(number))
                existing_edges = gh_json(["issue", "view", number, "--repo", args.repo, "--json", "blockedBy"])
                existing_numbers = blocked_by_numbers(existing_edges.get("blockedBy", []))
                expected_numbers = [task_ids[dependency] for dependency in task["depends_on"] if dependency in task_ids]
                for dependency_number in stale_dependencies(existing_numbers, expected_numbers):
                    gh(["issue", "edit", number, "--repo", args.repo,
                        "--remove-blocked-by", str(dependency_number)])
                for dependency_number in missing_dependencies(existing_numbers, expected_numbers):
                    gh(["issue", "edit", number, "--repo", args.repo,
                        "--add-blocked-by", str(dependency_number)])
            closed_tasks = close_completed_tasks(args.repo, plan["tasks"], task_ids, verified_prs, args.dry_run)
            persist_plan(plan, args.plan)
        else:
            closed_tasks = []
        print(f"plan seed {'previewed' if args.dry_run else 'completed'}: {len(plan['epics'])} epics, {len(plan['tasks'])} tasks; auto-closed {len(closed_tasks)} verified tasks")
        return 0
    except (OSError, json.JSONDecodeError, SeedError, KeyError, TypeError, ValueError) as exc:
        print(f"seed-plan: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
