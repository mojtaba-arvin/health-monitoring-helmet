#!/usr/bin/env python3
"""Deterministic FIFO admission for GitHub Actions T1 pull-request validation.

GitHub Actions concurrency groups retain only one pending run. A newer pending
run can replace an older one even when cancel-in-progress is false. Instead,
workflow run IDs are durable queue tickets and each T1 job waits for every
older, still-valid request for the same slot to reach a terminal T1 state.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from typing import Any

ACTIVE_RUN_STATES = {"queued", "in_progress", "waiting", "requested", "pending"}
SLOT_LABELS = {"ci-slot-1", "ci-slot-2"}
IMPLEMENTATION_PREFIXES = (
    "firmware/", "hil/", "sim/", "contracts/", "proto/", "crates/",
    "tests/", "tools/", ".github/",
)


class QueueError(RuntimeError):
    """Raised when queue state is unavailable or the current request is invalid."""


def labels(pr: dict[str, Any]) -> set[str]:
    return {
        item.get("name", "") if isinstance(item, dict) else str(item)
        for item in pr.get("labels", [])
    }


def admitted(pr: dict[str, Any], slot_label: str, ci_mode: str) -> bool:
    if (
        pr.get("state") != "open"
        or pr.get("draft") is not False
        or (pr.get("base") or {}).get("ref") != "main"
        or slot_label not in SLOT_LABELS
        or slot_label not in labels(pr)
    ):
        return False
    mode = ci_mode.strip().lower()
    if mode == "normal":
        return True
    if mode == "lean":
        return slot_label == "ci-slot-1"
    if mode == "frozen":
        return slot_label == "ci-slot-1" and "ci-allow" in labels(pr)
    return False


def documentation_only(paths: list[str]) -> bool:
    if not paths:
        return False
    for raw_path in paths:
        if raw_path.startswith(IMPLEMENTATION_PREFIXES):
            return False
        if raw_path.startswith(("docs/", "evidence/protocols/")) or raw_path.lower().endswith(".md"):
            continue
        return False
    return True


def _flatten_pages(pages: Any, key: str | None = None) -> list[dict[str, Any]]:
    if not isinstance(pages, list):
        raise QueueError("GitHub pagination response is not a list")
    items: list[dict[str, Any]] = []
    for page in pages:
        values = page if key is None else page.get(key) if isinstance(page, dict) else None
        if not isinstance(values, list):
            raise QueueError("GitHub pagination response is incomplete or malformed")
        items.extend(item for item in values if isinstance(item, dict))
    return items


def gh_json(args: list[str]) -> Any:
    result = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=False)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "unknown GitHub CLI error"
        raise QueueError(f"GitHub API read failed: {detail}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise QueueError(f"GitHub API returned invalid JSON: {exc}") from exc


def gh_pages(endpoint: str, key: str | None = None) -> list[dict[str, Any]]:
    pages = gh_json(["--paginate", "--slurp", endpoint])
    return _flatten_pages(pages, key)


def fetch_open_prs(repo: str) -> list[dict[str, Any]]:
    return gh_pages(f"repos/{repo}/pulls?state=open&per_page=100")


def fetch_runs(repo: str) -> list[dict[str, Any]]:
    return gh_pages(f"repos/{repo}/actions/runs?event=pull_request&per_page=100", "workflow_runs")


def fetch_jobs(repo: str, run_id: int) -> list[dict[str, Any]]:
    return gh_pages(f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100", "jobs")


def fetch_pr(repo: str, pr_number: int) -> dict[str, Any]:
    value = gh_json([f"repos/{repo}/pulls/{pr_number}"])
    if not isinstance(value, dict):
        raise QueueError(f"GitHub returned malformed PR #{pr_number} metadata")
    return value


def fetch_pr_paths(repo: str, pr_number: int) -> list[str]:
    files = gh_pages(f"repos/{repo}/pulls/{pr_number}/files?per_page=100")
    return [str(item.get("filename", "")) for item in files]


def find_pr_for_run(
    run: dict[str, Any], open_prs: list[dict[str, Any]]
) -> dict[str, Any] | None:
    run_head = run.get("head_sha")
    run_branch = run.get("head_branch")
    refs = run.get("pull_requests") or []
    if refs:
        numbers = {item.get("number") for item in refs if isinstance(item, dict)}
        candidates = [pr for pr in open_prs if pr.get("number") in numbers]
    else:
        # Closed PR runs commonly have no pull_requests metadata. Only fall
        # back to an exact live open-PR head match; never infer from branch name.
        candidates = [
            pr for pr in open_prs
            if (pr.get("head") or {}).get("ref") == run_branch
            and (pr.get("head") or {}).get("sha") == run_head
        ]
    exact = [
        pr for pr in candidates
        if (pr.get("head") or {}).get("ref") == run_branch
        and (pr.get("head") or {}).get("sha") == run_head
    ]
    if len(exact) > 1:
        raise QueueError(f"run #{run.get('id')} maps to multiple open PRs")
    if not exact:
        return None
    pr = exact[0]
    for ref in refs:
        if isinstance(ref, dict) and ref.get("number") == pr.get("number"):
            event_base_sha = (ref.get("base") or {}).get("sha")
            live_base_sha = (pr.get("base") or {}).get("sha")
            if event_base_sha and live_base_sha and event_base_sha != live_base_sha:
                return None
    return pr


def older_valid_requests(
    *,
    current_run_id: int,
    slot_label: str,
    ci_mode: str,
    runs: list[dict[str, Any]],
    open_prs: list[dict[str, Any]],
    docs_only_by_pr: dict[int, bool],
    jobs_by_run: dict[int, list[dict[str, Any]]],
) -> list[tuple[int, int]]:
    waiting: list[tuple[int, int]] = []
    for run in sorted(runs, key=lambda item: int(item.get("id", 0))):
        run_id = int(run.get("id", 0))
        if (
            run_id <= 0
            or run_id >= current_run_id
            or run.get("name") != "ci-pr"
            or run.get("event") != "pull_request"
            or run.get("status") not in ACTIVE_RUN_STATES
        ):
            continue
        pr = find_pr_for_run(run, open_prs)
        if pr is None or not admitted(pr, slot_label, ci_mode):
            continue
        pr_number = int(pr["number"])
        if docs_only_by_pr.get(pr_number, False):
            continue
        t1_jobs = [job for job in jobs_by_run.get(run_id, []) if job.get("name") == "t1"]
        # No T1 job means the older workflow is still classifying/queued. It
        # remains ahead in FIFO; a completed/skipped/failed T1 job releases it.
        if not t1_jobs or any(job.get("status") != "completed" for job in t1_jobs):
            waiting.append((run_id, pr_number))
    return waiting


def validate_current_request(
    pr: dict[str, Any],
    *,
    pr_number: int,
    head_sha: str,
    base_sha: str,
    slot_label: str,
    ci_mode: str,
) -> None:
    if pr.get("number") != pr_number or pr.get("state") != "open":
        raise QueueError(f"PR #{pr_number} is no longer open; T1 request withdrawn")
    if pr.get("draft") is not False:
        raise QueueError(f"PR #{pr_number} is draft; T1 request withdrawn")
    if (pr.get("head") or {}).get("sha") != head_sha:
        raise QueueError(f"PR #{pr_number} head changed; stale T1 request refused")
    base = pr.get("base") or {}
    if base.get("ref") != "main" or base.get("sha") != base_sha:
        raise QueueError(f"PR #{pr_number} base changed; stale T1 request refused")
    if not admitted(pr, slot_label, ci_mode):
        raise QueueError(f"PR #{pr_number} no longer has valid {slot_label} admission under CI_MODE={ci_mode}")


def wait_for_turn(args: argparse.Namespace) -> int:
    started = time.monotonic()
    deadline = started + args.timeout_seconds
    while True:
        current_pr = fetch_pr(args.repo, args.pr_number)
        validate_current_request(
            current_pr,
            pr_number=args.pr_number,
            head_sha=args.head_sha,
            base_sha=args.base_sha,
            slot_label=args.slot_label,
            ci_mode=args.ci_mode,
        )
        runs = fetch_runs(args.repo)
        open_prs = fetch_open_prs(args.repo)
        candidates: list[tuple[int, int]] = []
        docs_cache: dict[int, bool] = {}
        jobs_cache: dict[int, list[dict[str, Any]]] = {}
        for run in sorted(runs, key=lambda item: int(item.get("id", 0))):
            run_id = int(run.get("id", 0))
            if (
                run_id <= 0
                or run_id >= args.run_id
                or run.get("name") != "ci-pr"
                or run.get("event") != "pull_request"
                or run.get("status") not in ACTIVE_RUN_STATES
            ):
                continue
            pr = find_pr_for_run(run, open_prs)
            if pr is None or not admitted(pr, args.slot_label, args.ci_mode):
                continue
            pr_number = int(pr["number"])
            if pr_number not in docs_cache:
                docs_cache[pr_number] = documentation_only(fetch_pr_paths(args.repo, pr_number))
            if docs_cache[pr_number]:
                continue
            if run_id not in jobs_cache:
                jobs_cache[run_id] = fetch_jobs(args.repo, run_id)
            t1_jobs = [job for job in jobs_cache[run_id] if job.get("name") == "t1"]
            if not t1_jobs or any(job.get("status") != "completed" for job in t1_jobs):
                candidates.append((run_id, pr_number))
        if not candidates:
            waited = int(time.monotonic() - started)
            summary = (
                f"T1 FIFO admission granted: run={args.run_id}, PR=#{args.pr_number}, "
                f"slot={args.slot_label}, waited_seconds={waited}."
            )
            print(summary)
            _append_summary(summary)
            return 0
        waited = int(time.monotonic() - started)
        queue = ", ".join(f"run {run_id} (PR #{number})" for run_id, number in candidates)
        print(f"T1 FIFO waiting: current run {args.run_id} is behind {queue}; waited_seconds={waited}.")
        if time.monotonic() >= deadline:
            raise QueueError(
                f"T1 FIFO wait timed out after {waited}s; older valid requests remain: {queue}"
            )
        time.sleep(args.poll_seconds)


def _append_summary(message: str) -> None:
    path = __import__("os").environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as stream:
            stream.write("### T1 FIFO admission\n\n" + message + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    wait = sub.add_parser("wait", help="wait until this exact PR request is oldest for its T1 slot")
    wait.add_argument("--repo", required=True)
    wait.add_argument("--run-id", type=int, required=True)
    wait.add_argument("--pr-number", type=int, required=True)
    wait.add_argument("--head-sha", required=True)
    wait.add_argument("--base-sha", required=True)
    wait.add_argument("--slot-label", choices=sorted(SLOT_LABELS), required=True)
    wait.add_argument("--ci-mode", required=True)
    wait.add_argument("--poll-seconds", type=int, default=15)
    wait.add_argument("--timeout-seconds", type=int, default=21_000)
    args = parser.parse_args()
    if args.run_id <= 0 or args.pr_number <= 0:
        parser.error("run-id and pr-number must be positive")
    if args.poll_seconds < 1 or args.timeout_seconds < 1:
        parser.error("poll-seconds and timeout-seconds must be positive")
    if len(args.head_sha) != 40 or len(args.base_sha) != 40:
        parser.error("head-sha and base-sha must be full 40-character SHAs")
    try:
        return wait_for_turn(args)
    except QueueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
