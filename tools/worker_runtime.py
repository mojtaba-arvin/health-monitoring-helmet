"""Isolated worker execution loop for the issue-driven orchestrator."""
from __future__ import annotations
import concurrent.futures
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from tools.orchestrate import (
    ROOT, OrchestratorError, append_sweep_status, command, do_sweep, gh,
    gh_json, issue_snapshot, label_names, load_plan, marker_index, pr_snapshot, ready_tasks, ci_mode,
    reconcile_slot_mode, reserve_slot, slot_report,
)

def task_pr_labels(issue: dict[str, Any]) -> list[str]:
    labels = label_names(issue)
    return [name for name in ("evidence-required", "ci-allow", "human-gate", "blocked-human")
            if name in labels]


MAX_NATIVE_WORKERS = 3


def validate_worker_parallelism(value: int) -> int:
    """Bound real isolated worker processes; never simulate extra workers."""
    if type(value) is not int or value < 1 or value > MAX_NATIVE_WORKERS:
        raise OrchestratorError(
            f"worker parallelism must be between 1 and {MAX_NATIVE_WORKERS}; got {value!r}"
        )
    return value


def gate_worker_environment(task: dict[str, Any]) -> dict[str, str]:
    """Pass the sustained-work contract while preserving human-gated preparation-only mode."""
    gated = bool(task.get("human_gate"))
    return {
        "HELMET_HUMAN_GATE": "1" if gated else "0",
        "HELMET_PREPARE_ONLY": "1" if gated else "0",
        "HELMET_PROPOSAL_ONLY": "1" if gated else "0",
        "HELMET_WORK_PACKAGE_POLICY": "docs/spec/WORK-PACKAGE-EXECUTION.md",
        "HELMET_WORK_PACKAGE_BUDGET_MINUTES": "30",
        "HELMET_WORK_PACKAGE_TARGET_ITEMS": "5-10",
        "HELMET_WORK_PACKAGE_CONTINUE_INDEPENDENT": "1",
        "HELMET_WORK_PACKAGE_REQUIRE_EVIDENCE": "1",
        "HELMET_WORK_PACKAGE_CHECKPOINT_POLICY": "after-meaningful-item;before-blocked-stop;before-host-checkpoint",
        "HELMET_WORK_PACKAGE_STOP_CONDITIONS": "acceptance-exhausted;all-remaining-items-blocked-with-evidence;host-checkpoint-with-resume-action",
    }


def task_preparation_allowed(task: dict[str, Any]) -> bool:
    """T4 is blocked for execution, but gated decision-packet preparation is allowed."""
    return task.get("tier") != "T4" or bool(task.get("human_gate"))


def worker_command() -> list[str]:
    configured = os.environ.get("HELMET_AGENT_COMMAND", "").strip()
    if not configured:
        raise OrchestratorError("HELMET_AGENT_COMMAND is not configured; no subagent runtime is available")
    return shlex.split(configured)


def tier_admission_allowed(repo: str, tier: str, *, ci_allow: bool = False) -> tuple[bool, str]:
    """Apply manual CI admission policy without measuring or enforcing billing budgets."""
    if tier in {"T0", "T1"}:
        return True, "local T0/T1 admission is not billing-budget gated"
    if tier == "T4":
        return False, "T4 requires the dedicated evidence workflow and human approvals"
    if tier not in {"T2", "T3"}:
        return False, f"unsupported CI tier: {tier}"
    if not ci_allow:
        return False, f"{tier} requires an explicit ci-allow label"
    mode = ci_mode(repo)
    if mode not in {"normal", "lean"}:
        return False, f"CI_MODE={mode} does not admit {tier}"
    if tier == "T3" and mode != "normal":
        return False, "T3 requires CI_MODE=normal"
    return True, f"{tier} manually admitted under CI_MODE={mode}"


def path_is_owned(path: str, prefixes: list[str]) -> bool:
    for prefix in prefixes:
        normalized = prefix.rstrip("/")
        if path == normalized or path.startswith(normalized + "/"):
            return True
    return False


PREPARATION_BLOCKED_PATHS = (
    "evidence/runs/", "evidence/index.jsonl", "evidence/claims.yaml",
    "docs/results/",
)


def preparation_paths_allowed(task: dict[str, Any], files: list[str]) -> bool:
    """Allow implementation drafts, but block generated results and publication evidence."""
    if not task.get("agent_prepare_only", task.get("human_gate")):
        return True
    return bool(files) and all(
        not any(path == blocked or path.startswith(blocked) for blocked in PREPARATION_BLOCKED_PATHS)
        for path in files
    )


def requires_t1(files: list[str]) -> bool:
    """Return whether changed paths require the code T1 workflow and a global slot."""
    if not files:
        return True
    for path in files:
        if path.startswith(("proto/", "contracts/", "crates/", "firmware/")):
            return True
        if path.startswith("docs/") or path.endswith(".md") or path.startswith("evidence/protocols/"):
            continue
        return True
    return False


def t0_evidence_comment(report: dict[str, Any], evidence: dict[str, Any]) -> str:
    """Render only supervisor-produced T0 evidence; worker T0 claims are never copied."""
    files = "\n".join(f"- {path}" for path in report["files_changed"])
    deviation = report.get("deviation") or "None"
    return (
        f"<!-- helmet-t0:{evidence['head_sha']} -->\n"
        "T0 attestation (supervisor-owned):\n"
        f"- t0_verifier: orchestrator-supervisor\n"
        f"- t0_head_sha: {evidence['head_sha']}\n"
        f"- t0_checkout_sha: {evidence['checkout_sha']}\n"
        f"- t0_command: {evidence['command']}\n"
        f"- t0_exit_code: {evidence['exit_code']}\n"
        f"- t0_log_sha256: {evidence['log_sha256']}\n"
        f"- t0_completed_at: {evidence['completed_at']}\n"
        f"implementer-id: {report['implementer_id']}\n"
        f"- acceptance_tests_written_first: {str(report['acceptance_tests_written_first']).lower()}\n"
        f"- deviation: {deviation}\n"
        f"- files_changed:\n{files}"
    )


def validate_worker_report(report: dict[str, Any], branch: str, expected_implementer_id: str | None = None) -> str | None:
    """Validate worker delivery metadata. T0 fields in this untrusted report are ignored."""
    required = {"branch", "head_sha", "pr_number", "acceptance_tests_written_first",
                "files_changed", "deviation", "implementer_id", "progress_checkpoint"}
    missing = sorted(required - set(report))
    if missing:
        return "worker report missing required fields: " + ", ".join(missing)
    checkpoint = report.get("progress_checkpoint")
    if not isinstance(checkpoint, dict):
        return "worker report progress_checkpoint must be an object"
    checkpoint_fields = {"summary", "completed", "in_progress", "remaining",
                         "blockers", "checkpoints", "stop_reason", "next_action"}
    missing_checkpoint = sorted(checkpoint_fields - set(checkpoint))
    if missing_checkpoint:
        return "progress checkpoint missing fields: " + ", ".join(missing_checkpoint)
    if not isinstance(checkpoint["summary"], str) or not checkpoint["summary"].strip():
        return "progress checkpoint summary must be non-empty"
    for field in ("completed", "in_progress", "remaining", "blockers"):
        if not isinstance(checkpoint[field], list):
            return f"progress checkpoint {field} must be a list"
    for field in ("completed", "in_progress", "remaining"):
        if any(not isinstance(item, str) or not item.strip() for item in checkpoint[field]):
            return f"progress checkpoint {field} must contain non-empty strings"
    for blocker in checkpoint["blockers"]:
        if not isinstance(blocker, dict) or any(
            not isinstance(blocker.get(key), str) or not blocker[key].strip()
            for key in ("gate", "evidence", "acceptance_item", "next_action")
        ):
            return "each progress blocker must name gate, evidence, acceptance_item, and next_action"
    if not isinstance(checkpoint["checkpoints"], list) or not checkpoint["checkpoints"]:
        return "progress checkpoint must include at least one meaningful checkpoint"
    for item in checkpoint["checkpoints"]:
        if not isinstance(item, dict) or not isinstance(item.get("summary"), str) or not item["summary"].strip():
            return "each work checkpoint must include a non-empty summary"
        for field in ("completed", "in_progress", "remaining"):
            if not isinstance(item.get(field), list) or any(
                not isinstance(entry, str) or not entry.strip() for entry in item[field]
            ):
                return f"each work checkpoint {field} must be a list of non-empty strings"
    if not isinstance(checkpoint["stop_reason"], str) or checkpoint["stop_reason"] not in {
        "acceptance_exhausted", "blocked", "host_checkpoint"
    }:
        return "progress checkpoint has an unsupported stop_reason"
    if checkpoint["stop_reason"] == "blocked":
        if checkpoint["in_progress"]:
            return "blocked stop cannot leave authorized work in progress"
        if not checkpoint["blockers"]:
            return "blocked stop requires at least one evidence-backed blocker"
        blocker_items = {blocker["acceptance_item"] for blocker in checkpoint["blockers"]}
        if not checkpoint["remaining"] or any(item not in blocker_items for item in checkpoint["remaining"]):
            return "blocked stop must account for every remaining acceptance item with blocker evidence"
    if checkpoint["stop_reason"] == "acceptance_exhausted" and (
        checkpoint["remaining"] or checkpoint["in_progress"]
    ):
        return "acceptance_exhausted stop cannot leave acceptance items remaining or in progress"
    if checkpoint["stop_reason"] == "host_checkpoint" and not (
        isinstance(checkpoint["next_action"], str) and checkpoint["next_action"].strip()
    ):
        return "host checkpoint requires an explicit resume action"
    if not isinstance(checkpoint["next_action"], str):
        return "progress checkpoint next_action must be a string"
    if report.get("branch") != branch:
        return "worker report branch does not match the assigned branch"
    if not isinstance(report.get("implementer_id"), str) or not report["implementer_id"].strip():
        return "worker report must include its implementer identity"
    if expected_implementer_id and report["implementer_id"] != expected_implementer_id:
        return "worker report implementer identity does not match the assigned worker session"
    if type(report.get("pr_number")) is not int or report["pr_number"] < 1:
        return "worker report must include a positive integer PR number"
    if report.get("acceptance_tests_written_first") is not True:
        return "worker did not confirm acceptance tests were written first"
    sha = report.get("head_sha")
    if not isinstance(sha, str) or len(sha) != 40 or any(ch not in "0123456789abcdef" for ch in sha.lower()):
        return "worker report has no valid full commit SHA"
    files = report.get("files_changed")
    if not isinstance(files, list) or not files or any(not isinstance(item, str) for item in files):
        return "worker report must include a non-empty files_changed list"
    if report.get("deviation") is not None and not isinstance(report.get("deviation"), str):
        return "worker deviation must be a string or null"
    return None


def supervisor_t0(repo: str, branch: str, expected_sha: str, task_id: str) -> dict[str, Any]:
    """Run just check in a fresh supervisor-owned checkout and attest its real result."""
    remote = subprocess.run(
        ["git", "ls-remote", "--heads", "origin", f"refs/heads/{branch}"],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    if remote.returncode:
        raise OrchestratorError(f"cannot verify remote worker branch {branch}: {remote.stderr.strip()}")
    remote_lines = [line.split() for line in remote.stdout.splitlines() if line.split()]
    if not remote_lines or remote_lines[0][0] != expected_sha:
        actual = remote_lines[0][0] if remote_lines else "missing"
        raise OrchestratorError(f"worker branch moved or SHA mismatch: expected {expected_sha}, remote {actual}")

    evidence_root = ROOT / ".orchestrator" / "t0-evidence"
    evidence_root.mkdir(parents=True, exist_ok=True)
    worktree = ROOT / ".worktrees" / f"supervisor-t0-{task_id.lower()}-{uuid.uuid4().hex[:8]}"
    worktree.parent.mkdir(parents=True, exist_ok=True)
    added = False
    try:
        command(["git", "worktree", "add", "--detach", str(worktree), expected_sha])
        added = True
        checkout = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=worktree, text=True,
            capture_output=True, check=False,
        )
        checkout_sha = checkout.stdout.strip()
        if checkout.returncode or checkout_sha != expected_sha:
            raise OrchestratorError(
                f"supervisor checkout SHA mismatch: expected {expected_sha}, got {checkout_sha or checkout.stderr.strip()}"
            )

        # Do not expose worker identity, GitHub credentials, or orchestration secrets
        # to code executed by the verifier. Preserve toolchain/cache environment.
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("HELMET_")
               and key not in {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
                               "ACTIONS_RUNTIME_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"}}
        try:
            result = subprocess.run(
                ["just", "check"], cwd=worktree, env=env, text=True,
                capture_output=True, check=False, timeout=1800,
            )
            exit_code = result.returncode
            output = result.stdout + "\n--- stderr ---\n" + result.stderr
        except subprocess.TimeoutExpired as exc:
            exit_code = 124
            stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            output = stdout + "\n--- stderr ---\n" + stderr + "\nSupervisor T0 timed out after 1800 seconds.\n"
        except FileNotFoundError as exc:
            raise OrchestratorError(f"supervisor cannot execute just check: {exc}") from exc

        import hashlib
        from datetime import datetime, timezone
        completed_at = datetime.now(timezone.utc).isoformat()
        log_sha = hashlib.sha256(output.encode("utf-8")).hexdigest()
        log_path = evidence_root / f"{expected_sha}.log"
        log_path.write_text(output, encoding="utf-8")
        evidence = {
            "repository": repo, "task_id": task_id, "branch": branch,
            "head_sha": expected_sha, "checkout_sha": checkout_sha,
            "command": "just check", "exit_code": exit_code,
            "log_sha256": log_sha, "log_path": str(log_path),
            "completed_at": completed_at,
        }
        (evidence_root / f"{expected_sha}.json").write_text(
            json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
        )
        if exit_code != 0:
            raise OrchestratorError(
                f"supervisor T0 failed for {expected_sha} (exit {exit_code}); log: {log_path}"
            )
        return evidence
    finally:
        if added:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(worktree)],
                cwd=ROOT, text=True, capture_output=True, check=False,
            )


def cleanup_worktree(worktree: Path) -> None:
    """Remove a clean worker worktree; preserve dirty work for explicit recovery."""
    if not worktree.exists():
        return
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=worktree, text=True,
        capture_output=True, check=False,
    )
    if status.returncode:
        raise OrchestratorError(
            f"cannot inspect stale worktree {worktree}: {status.stderr.strip()}"
        )
    if status.stdout.strip():
        raise OrchestratorError(
            f"worker worktree is dirty and was preserved for recovery: {worktree}"
        )
    command(["git", "worktree", "remove", str(worktree)])


def create_or_resume_worktree(branch: str, worktree: Path) -> None:
    """Attach a clean worktree to an existing local/remote task branch or create it."""
    local = subprocess.run(
        ["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    if local.returncode == 0:
        command(["git", "worktree", "add", str(worktree), branch])
        tracking = subprocess.run(
            ["git", "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{branch}"],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )
        if tracking.returncode == 0:
            update = subprocess.run(
                ["git", "merge", "--ff-only", f"origin/{branch}"],
                cwd=worktree, text=True, capture_output=True, check=False,
            )
            if update.returncode:
                # Keep every local/remote commit; a diverged branch needs manual
                # reconciliation rather than reset, rebase, or silent overwrite.
                try:
                    cleanup_worktree(worktree)
                except OrchestratorError:
                    pass
                raise OrchestratorError(
                    f"local task branch {branch} diverges from origin/{branch}; "
                    f"local and remote refs were preserved: {update.stderr.strip()}"
                )
        elif tracking.returncode != 1:
            raise OrchestratorError(
                f"cannot inspect remote-tracking task branch {branch}: {tracking.stderr.strip()}"
            )
        return
    if local.returncode != 1:
        raise OrchestratorError(f"cannot inspect local worker branch {branch}: {local.stderr.strip()}")
    remote = subprocess.run(
        ["git", "ls-remote", "--heads", "origin", f"refs/heads/{branch}"],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    if remote.returncode:
        raise OrchestratorError(f"cannot inspect remote worker branch {branch}: {remote.stderr.strip()}")
    if remote.stdout.strip():
        command(["git", "worktree", "add", "--track", "-b", branch,
                 str(worktree), f"origin/{branch}"])
    else:
        command(["git", "worktree", "add", "-b", branch, str(worktree), "origin/main"])


def run_worker(repo: str, task: dict[str, Any], base_command: list[str]) -> dict[str, Any]:
    issue = int(task["issue"])
    slug = task["id"].lower()
    branch = f"agent/{issue}-{slug}"
    worktree = ROOT / ".worktrees" / task["id"]
    report_path = ROOT / ".orchestrator" / f"worker-{task['id']}.json"
    worktree.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.unlink(missing_ok=True)
    # Recover an abandoned clean worktree from an earlier interrupted attempt.
    # Never delete dirty worker output automatically.
    cleanup_worktree(worktree)
    command(["git", "fetch", "origin"])
    create_or_resume_worktree(branch, worktree)
    implementer_id = uuid.uuid4().hex
    env = {key: value for key, value in os.environ.items()
           if key not in {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
                          "ACTIONS_RUNTIME_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"}}
    env.update({"HELMET_TASK_ID": task["id"], "HELMET_ISSUE": str(issue),
                "HELMET_IMPLEMENTER_ID": implementer_id,
                "HELMET_BRANCH": branch, "HELMET_WORKTREE": str(worktree),
                "HELMET_REPORT_FILE": str(report_path), "HELMET_REPOSITORY": repo})
    env.update(gate_worker_environment(task))
    worker_result: dict[str, Any] = {"task": task["id"], "success": False,
                                      "error": "worker did not produce a result"}
    try:
        result = subprocess.run(base_command, cwd=worktree, env=env, text=True,
                                capture_output=True, check=False)
        if result.returncode:
            worker_result = {"task": task["id"], "success": False,
                             "error": result.stderr[-2000:]}
        else:
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                worker_result = {"task": task["id"], "success": False,
                                 "error": f"worker report missing or invalid: {exc}"}
            else:
                invalid = validate_worker_report(report, branch, implementer_id)
                if invalid:
                    worker_result = {"task": task["id"], "success": False, "error": invalid}
                else:
                    worker_result = {"task": task["id"], "issue": issue,
                                     "success": True, **report}
    except Exception as exc:
        worker_result = {"task": task["id"], "success": False,
                         "error": f"worker execution failed: {exc}"}
    finally:
        # Preserve the primary worker result while making dirty-worktree recovery
        # visible. Never turn a failed worker into an uncaught future exception.
        try:
            cleanup_worktree(worktree)
        except OrchestratorError as cleanup_error:
            detail = str(cleanup_error)
            if worker_result.get("success"):
                worker_result["success"] = False
                worker_result["error"] = detail
            else:
                previous = str(worker_result.get("error", "")).strip()
                worker_result["error"] = f"{previous}; {detail}" if previous else detail
    return worker_result


def do_work(repo: str, max_parallel: int, *, excluded_task_ids: set[str] | None = None) -> list[dict[str, Any]]:
    max_parallel = validate_worker_parallelism(max_parallel)
    plan = load_plan()
    issues, prs = issue_snapshot(repo), pr_snapshot(repo)
    ready, _ = ready_tasks(plan, issues, prs)
    excluded_task_ids = excluded_task_ids or set()
    ready = [task for task in ready if task["id"] not in excluded_task_ids]
    report = slot_report(repo, prs)
    if not ready:
        print("No agent-preparation tasks are ready; check milestone/dependency gates and current worker status.", file=sys.stderr)
        return []
    results = []
    worker_tasks = []
    for task in ready:
        issue = next((item for item in issues if item.get("number") == task["issue"]), {})
        ci_allow = "ci-allow" in label_names(issue)
        if not task["paths"]:
            # Pathless milestone gates run local acceptance checks; they do not consume hosted CI.
            gate_script = ROOT / "tools" / "gates.py"
            if not gate_script.exists():
                raise OrchestratorError("tools/gates.py is required before pathless milestone gates can close")
            command([sys.executable, str(gate_script), "--repo", repo, "--task", task["id"]])
            gh(["issue", "close", str(task["issue"]), "--repo", repo,
                "--comment", "Automated milestone gate passed: dependency Issues are closed and named acceptance tests passed."])
            results.append({"task": task["id"], "issue": task["issue"], "success": True, "gate_closed": True})
            continue
        if not task_preparation_allowed(task):
            results.append({"task": task["id"], "success": False, "blocked": "evidence-workflow",
                            "reason": "T4 execution is reserved for the dedicated evidence workflow"})
            continue
        # Higher tiers require explicit owner-controlled admission, not billing usage.
        if task["tier"] in {"T2", "T3"}:
            allowed, reason = tier_admission_allowed(repo, task["tier"], ci_allow=ci_allow)
            if not allowed:
                results.append({"task": task["id"], "success": False, "blocked": "ci-admission", "reason": reason})
                continue
        worker_tasks.append((task, ci_allow))
    command_template = worker_command() if worker_tasks else []
    selected = []
    groups = set()
    for task, ci_allow in worker_tasks:
        if task["parallel_group"] in groups:
            continue
        if len(selected) >= max_parallel:
            break
        selected.append((task, ci_allow))
        groups.add(task["parallel_group"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_parallel) as pool:
        futures = [pool.submit(run_worker, repo, task, command_template) for task, _ in selected]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            results.append(result)
            if not result.get("success"):
                continue
            pr_number = int(result["pr_number"])
            head_sha = str(result["head_sha"])
            live_pr = gh_json(["pr", "view", str(pr_number), "--repo", repo,
                               "--json", "isDraft,headRefName,headRefOid,closingIssuesReferences,labels,body"])
            linked = any(ref.get("number") == int(result["issue"])
                         for ref in live_pr.get("closingIssuesReferences", []))
            task = next(item for item, _ in selected if item["id"] == result["task"])
            issue_item = next((item for item in issues if item.get("number") == int(result["issue"])), {})
            ci_allow = "ci-allow" in label_names(issue_item)
            actual_files = gh(["pr", "diff", str(pr_number), "--repo", repo, "--name-only"]).splitlines()
            reported_files = set(result.get("files_changed", []))
            owned = all(path_is_owned(file, task["paths"]) for file in actual_files)
            preparation_safe = preparation_paths_allowed(task, actual_files)
            approval_scope_present = (not task.get("human_gate")
                                      or bool(re.search(r"(?m)^Approval scope: .+\S.*$", live_pr.get("body") or "")))
            if (not live_pr.get("isDraft") or live_pr.get("headRefName") != result.get("branch")
                    or live_pr.get("headRefOid") != head_sha or not linked
                    or not actual_files or set(actual_files) != reported_files or not owned or not preparation_safe
                    or not approval_scope_present):
                result["success"] = False
                result["error"] = ("PR must be a draft, match the worker branch and exact reported SHA, close its task Issue, and change only owned paths; "
                                   "human-gated PRs must declare an Approval scope and cannot include generated evidence outputs")
                continue
            # T0 is supervisor-owned. Worker-authored t0_passed/t0_command/t0_exit_code
            # fields are intentionally ignored; only this fresh checkout can mint evidence.
            try:
                t0 = supervisor_t0(repo, result["branch"], head_sha, result["task"])
            except OrchestratorError as exc:
                result["success"] = False
                result["error"] = f"supervisor T0 rejected {head_sha}: {exc}"
                continue
            result["t0_evidence"] = t0
            gh(["label", "create", "t0-passed", "--repo", repo, "--color", "0e8a16",
                "--description", "T0 passed by supervisor on exact PR head", "--force"])
            gh(["pr", "edit", str(pr_number), "--repo", repo, "--add-label", "t0-passed"])
            gh(["pr", "comment", str(pr_number), "--repo", repo, "--body", t0_evidence_comment(result, t0)])
            for label in task_pr_labels(issue_item):
                gh(["pr", "edit", str(pr_number), "--repo", repo, "--add-label", label])
            # Docs-only PRs rely on local T0 and ci-docs; they never reserve a T1 slot.
            if not requires_t1(actual_files):
                gh(["pr", "ready", str(pr_number), "--repo", repo])
                result["ci_admission"] = "docs"
                continue
            # Code PRs are admitted to hosted T1 only after local T0 succeeds.
            # CI_MODE and the global slot reservation are the only admission controls.
            report = slot_report(repo)
            if task.get("human_gate"):
                gh(["issue", "comment", str(result["issue"]), "--repo", repo, "--body",
                    "Agent-prepared decision packet PR opened. This is preparation only, not approval or authorization to operationalize the decision. The agent must present the completed packet in ChatGPT and ask for an explicit yes/no. A positive answer is recorded against this exact PR head using the delegated-approval format in docs/spec/HUMAN-GATES.md; changed heads require a new decision."])
            # A T0-complete PR remains a draft when no T1 slot is free. The
            # t0-passed label is retained so the controller can promote it later.
            if report["free_slots"] > 0:
                reserve_slot(repo, pr_number, head_sha)
                gh(["pr", "ready", str(pr_number), "--repo", repo])
                report["free_slots"] -= 1
            else:
                result["t1_admission_blocked"] = (
                    f"CI_MODE={report.get('ci_mode', 'unverified')} has no free T1 slot; PR remains draft"
                )
    return results


def all_tasks_closed(plan: dict[str, Any], issues: list[dict[str, Any]]) -> bool:
    indexed = marker_index(issues)
    return all(
        indexed.get(("task", task["id"]), {}).get("state", "").lower() == "closed"
        for task in plan["tasks"]
    )


def human_blockers(plan: dict[str, Any], issues: list[dict[str, Any]]) -> list[str]:
    indexed = marker_index(issues)
    by_number = {issue["number"]: issue for issue in issues}
    blockers = []
    for task in plan["tasks"]:
        issue = indexed.get(("task", task["id"]))
        if not issue or issue.get("state", "").lower() != "open":
            continue
        labels = label_names(issue)
        manual_tier_gate = task["tier"] in {"T2", "T3"} and task["paths"] and "ci-allow" not in labels
        if not (task["human_gate"] or "blocked-human" in labels or manual_tier_gate):
            continue
        if any(indexed.get(dep, {}).get("state", "").lower() != "closed" for dep in task["depends_on"]):
            continue
        native_blockers = issue.get("blockedBy") or []
        if any(not isinstance(item, dict) or by_number.get(item.get("number"), {}).get("state", "").lower() != "closed"
               for item in native_blockers):
            continue
        blockers.append(task["id"])
    return blockers


def promote_queued_drafts(repo: str, prs: list[dict[str, Any]]) -> int:
    reconciled = reconcile_slot_mode(repo, prs)
    if reconciled:
        prs = pr_snapshot(repo)
    report = slot_report(repo, prs)
    issues = issue_snapshot(repo)
    indexed = marker_index(issues)
    tasks_by_issue = {}
    for task in load_plan()["tasks"]:
        issue = indexed.get(("task", task["id"]))
        if issue:
            tasks_by_issue[int(issue["number"])] = task
    promoted = reconciled
    for pr in prs:
        if not pr.get("isDraft") or "t0-passed" not in label_names(pr):
            continue
        comments = gh_json(["api", f"repos/{repo}/issues/{pr['number']}/comments"])
        marker = f"<!-- helmet-t0:{pr['headRefOid']} -->"
        if not any(marker in (comment.get("body") or "") for comment in comments):
            continue
        linked_numbers = [ref.get("number") for ref in (pr.get("closingIssuesReferences") or [])
                          if ref.get("number") in tasks_by_issue]
        if not linked_numbers:
            continue
        task = tasks_by_issue[linked_numbers[0]]
        ci_allow = "ci-allow" in label_names(pr)
        actual_files = gh(["pr", "diff", str(pr["number"]), "--repo", repo, "--name-only"]).splitlines()
        if not requires_t1(actual_files):
            # Documentation-only changes rely on T0 and never consume hosted T1 slots.
            gh(["pr", "ready", str(pr["number"]), "--repo", repo])
            promoted += 1
            continue
        if report["free_slots"] < 1:
            break
        reserve_slot(repo, pr["number"], pr["headRefOid"])
        gh(["pr", "ready", str(pr["number"]), "--repo", repo])
        report["free_slots"] -= 1
        promoted += 1
    return promoted


def do_work_loop(repo: str, max_parallel: int) -> list[dict[str, Any]]:
    max_parallel = validate_worker_parallelism(max_parallel)
    worker_command()
    history: list[dict[str, Any]] = []
    attempted_failures: dict[str, str] = {}
    while True:
        plan = load_plan()
        issues, prs = issue_snapshot(repo), pr_snapshot(repo)
        if promote_queued_drafts(repo, prs):
            continue
        ready, running = ready_tasks(plan, issues, prs)
        dispatchable = [task for task in ready if task["id"] not in attempted_failures]
        if dispatchable:
            batch = do_work(repo, max_parallel, excluded_task_ids=set(attempted_failures))
            history.extend(batch)
            for item in batch:
                if item.get("success") is not True and item.get("task"):
                    attempted_failures[str(item["task"])] = str(
                        item.get("reason") or item.get("error") or item.get("blocked") or "worker did not complete"
                    )
            merged = do_sweep(repo)
            append_sweep_status(repo, merged)
            continue
        indexed = marker_index(issues)
        task_numbers = {indexed[("task", task["id"])]["number"]
                        for task in plan["tasks"] if ("task", task["id"]) in indexed}
        pending_all = [pr for pr in prs if any(
            ref.get("number") in task_numbers for ref in (pr.get("closingIssuesReferences") or [])
        )]
        human_pending = [pr for pr in pending_all
                         if label_names(pr) & {"human-gate", "blocked-human"}]
        if human_pending:
            awaiting_checks = []
            failed_checks = []
            for pr in human_pending:
                rows = gh_json(["pr", "checks", str(pr["number"]), "--repo", repo, "--json", "name,state"])
                states = [row.get("state", "").upper() for row in rows]
                if not states or any(state in {"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS"} for state in states):
                    awaiting_checks.append(pr)
                elif any(state not in {"SUCCESS", "SKIPPED"} for state in states):
                    failed_checks.append(pr)
            if failed_checks:
                raise OrchestratorError("human-gated preparation PR checks failed: " + ", ".join(
                    f"#{pr['number']} ({pr['headRefOid']})" for pr in failed_checks))
            if awaiting_checks:
                import time
                time.sleep(30)
                continue
            details = []
            for pr in human_pending:
                linked = [ref.get("number") for ref in (pr.get("closingIssuesReferences") or [])]
                issue = next((item for item in issues if item.get("number") in linked), {})
                marker = MARKER.search(issue.get("body") or "")
                task_id = marker.group(1) if marker else f"Issue-{issue.get('number', '?')}"
                details.append(f"{task_id} (Issue #{issue.get('number', '?')}, PR #{pr['number']}, head {pr['headRefOid']})")
            state_line = "STATE: AWAITING-HUMAN"
            status_path = ROOT / "docs/STATUS.md"
            if status_path.exists():
                content = status_path.read_text(encoding="utf-8")
                content = "\n".join(line for line in content.splitlines()
                                    if not line.startswith("STATE: AWAITING-HUMAN")
                                    and not line.startswith("Prepared human decisions:"))
                status_path.write_text(state_line + "\nPrepared human decisions: " + "; ".join(details)
                                       + "\n\n" + content.lstrip(), encoding="utf-8")
            print(state_line)
            print("Prepared human decisions: " + "; ".join(details))
            return history
        pending = pending_all
        if pending:
            merged = do_sweep(repo)
            append_sweep_status(repo, merged)
            if merged:
                continue
            ci = slot_report(repo, prs)
            if ci["ci_mode"] == "unverified" or (ci["free_slots"] == 0 and ci["active_runs"] == 0):
                raise OrchestratorError("non-human PRs are queued but CI admission is closed; CI_MODE and free T1 slots must be available")
            import time
            time.sleep(30)
            continue
        if all_tasks_closed(plan, issues):
            append_sweep_status(repo, 0)
            return history
        blockers = human_blockers(plan, issues)
        nonhuman_running = [task for task in running if not task.get("human_gate")]
        if blockers and not nonhuman_running:
            indexed = marker_index(issues)
            details = []
            for task_id in blockers:
                issue = indexed.get(("task", task_id), {})
                details.append(f"{task_id} (Issue #{issue.get('number', 'not-seeded')})")
            state_line = "STATE: AWAITING-HUMAN"
            status_path = ROOT / "docs/STATUS.md"
            if status_path.exists():
                content = status_path.read_text(encoding="utf-8")
                content = "\n".join(line for line in content.splitlines() if not line.startswith("STATE: AWAITING-HUMAN") and not line.startswith("Human-gated tasks:"))
                status_path.write_text(state_line + "\nHuman-gated tasks: " + ", ".join(details) + "\n\n" + content.lstrip(), encoding="utf-8")
            epic = indexed.get(("epic", "M0"))
            if epic:
                gh(["issue", "comment", str(epic["number"]), "--repo", repo, "--body",
                    state_line + "\nHuman-gated tasks: " + ", ".join(details)])
            print(state_line)
            print("Human-gated tasks: " + ", ".join(details))
            return history
        if ready and all(task["id"] in attempted_failures for task in ready):
            reasons = "; ".join(f"{task_id}: {reason}" for task_id, reason in sorted(attempted_failures.items()))
            raise OrchestratorError("ready queue exhausted after truthful worker stop reports: " + reasons)
        raise OrchestratorError("no ready task or pending PR; unresolved non-human blockers remain")


