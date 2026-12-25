#!/usr/bin/env python3
"""Deterministic FIFO admission for GitHub Actions T1 pull-request validation.

GitHub Actions concurrency groups retain only one pending run. A newer pending
run can replace an older one even when cancel-in-progress is false. This queue
uses the Checks API: the ci-pr classify/t1 check runs identify workflow runs,
and the Actions run ID is parsed from each check run details URL. The workflow
run ID is the stable FIFO ticket; no Actions REST API or external service is
required.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from typing import Any

try:
    from .ci_paths import is_documentation_only as documentation_only
except ImportError:  # Executed as `python3 tools/ci_t1_queue.py` by GitHub Actions.
    from ci_paths import is_documentation_only as documentation_only

ACTIVE_CHECK_STATES = {"queued", "in_progress", "waiting", "requested", "pending"}
SLOT_LABELS = {"ci-slot-1", "ci-slot-2"}
RUN_ID_PATTERN = re.compile(r"/actions/runs/(\d+)/job/\d+(?:[?#].*)?$")


class QueueError(RuntimeError):
    """Raised when queue state is unavailable or the current request is invalid."""


class RateLimitError(QueueError):
    """Raised when GitHub API rate limiting temporarily prevents queue inspection."""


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
    endpoint = args[-1] if args else "<unknown endpoint>"
    result = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=False)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "unknown GitHub CLI error"
        lowered = detail.lower()
        message = f"GitHub API read failed for {endpoint}: {detail}"
        if "api rate limit exceeded" in lowered or "secondary rate limit" in lowered:
            raise RateLimitError(message)
        raise QueueError(message)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise QueueError(f"GitHub API returned invalid JSON for {endpoint}: {exc}") from exc


def gh_pages(endpoint: str, key: str) -> list[dict[str, Any]]:
    pages = gh_json(["--paginate", "--slurp", endpoint])
    return _flatten_pages(pages, key)


def fetch_open_prs(repo: str) -> list[dict[str, Any]]:
    pages = gh_json(["--paginate", "--slurp", f"repos/{repo}/pulls?state=open&per_page=100"])
    return _flatten_pages(pages)


def fetch_pr(repo: str, pr_number: int) -> dict[str, Any]:
    value = gh_json([f"repos/{repo}/pulls/{pr_number}"])
    if not isinstance(value, dict):
        raise QueueError(f"GitHub returned malformed PR #{pr_number} metadata")
    return value


def fetch_pr_paths(repo: str, pr_number: int) -> list[str]:
    files = _flatten_pages(
        gh_json(["--paginate", "--slurp", f"repos/{repo}/pulls/{pr_number}/files?per_page=100"])
    )
    return [str(item.get("filename", "")) for item in files]


def fetch_check_runs(repo: str, head_sha: str) -> list[dict[str, Any]]:
    return gh_pages(f"repos/{repo}/commits/{head_sha}/check-runs?per_page=100", "check_runs")


def fetch_check_suites(repo: str, head_sha: str) -> list[dict[str, Any]]:
    return gh_pages(f"repos/{repo}/commits/{head_sha}/check-suites?per_page=100", "check_suites")


def run_id_from_details_url(details_url: str) -> int | None:
    match = RUN_ID_PATTERN.search(details_url or "")
    return int(match.group(1)) if match else None


def check_run_matches_pr(
    check_run: dict[str, Any], pr: dict[str, Any]
) -> bool:
    expected_head = (pr.get("head") or {}).get("sha")
    expected_base = (pr.get("base") or {}).get("sha")
    for reference in check_run.get("pull_requests") or []:
        if reference.get("number") != pr.get("number"):
            continue
        head_sha = (reference.get("head") or {}).get("sha")
        base_sha = (reference.get("base") or {}).get("sha")
        if head_sha == expected_head and base_sha == expected_base:
            return True
    return False


def group_check_runs(
    check_runs: list[dict[str, Any]], pr: dict[str, Any]
) -> dict[tuple[int, int], list[dict[str, Any]]]:
    groups: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for check_run in check_runs:
        app_slug = (check_run.get("app") or {}).get("slug")
        if app_slug and app_slug != "github-actions":
            continue
        if not check_run_matches_pr(check_run, pr):
            continue
        suite_id = (check_run.get("check_suite") or {}).get("id")
        run_id = run_id_from_details_url(str(check_run.get("details_url", "")))
        if suite_id is None or run_id is None:
            continue
        groups.setdefault((int(suite_id), run_id), []).append(check_run)
    return groups


def older_valid_requests(
    *,
    current_run_id: int,
    slot_label: str,
    ci_mode: str,
    open_prs: list[dict[str, Any]],
    check_runs_by_pr: dict[int, list[dict[str, Any]]],
    check_suites_by_pr: dict[int, dict[int, str]],
    docs_only_by_pr: dict[int, bool],
) -> list[tuple[int, int]]:
    waiting: set[tuple[int, int]] = set()
    for pr in open_prs:
        if not admitted(pr, slot_label, ci_mode):
            continue
        pr_number = int(pr["number"])
        if docs_only_by_pr.get(pr_number, False):
            continue
        suites = check_suites_by_pr.get(pr_number, {})
        for (suite_id, run_id), group in group_check_runs(
            check_runs_by_pr.get(pr_number, []), pr
        ).items():
            if run_id >= current_run_id:
                continue
            classify_jobs = [item for item in group if item.get("name") == "classify"]
            if not classify_jobs:
                continue
            classify_active = any(item.get("status") != "completed" for item in classify_jobs)
            classify_succeeded = any(
                item.get("status") == "completed" and item.get("conclusion") == "success"
                for item in classify_jobs
            )
            if not classify_active and not classify_succeeded:
                # Failed, skipped, or cancelled classification is not a valid FIFO ticket.
                continue
            t1_jobs = [item for item in group if item.get("name") == "t1"]
            if t1_jobs:
                if any(item.get("status") != "completed" for item in t1_jobs):
                    waiting.add((run_id, pr_number))
            elif classify_active or suites.get(suite_id) in ACTIVE_CHECK_STATES or suite_id not in suites:
                # A successful classify run with no T1 check may still be starting.
                # The caller lazily reads its check-suite state before deciding.
                waiting.add((run_id, pr_number))
    return sorted(waiting)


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
        raise QueueError(
            f"PR #{pr_number} no longer has valid {slot_label} admission under CI_MODE={ci_mode}"
        )


def wait_for_turn(args: argparse.Namespace) -> int:
    started = time.monotonic()
    deadline = started + args.timeout_seconds
    docs_only_cache: dict[tuple[int, str], bool] = {}
    rate_limit_streak = 0

    while True:
        try:
            # One live repository snapshot supplies both current-PR validation and
            # the FIFO candidate set. Avoid a separate GET for the current PR.
            open_prs = fetch_open_prs(args.repo)
            current_pr = next(
                (pr for pr in open_prs if int(pr.get("number", 0)) == args.pr_number),
                None,
            )
            if current_pr is None:
                raise QueueError(f"PR #{args.pr_number} is no longer open; T1 request withdrawn")
            validate_current_request(
                current_pr,
                pr_number=args.pr_number,
                head_sha=args.head_sha,
                base_sha=args.base_sha,
                slot_label=args.slot_label,
                ci_mode=args.ci_mode,
            )

            check_runs_by_pr: dict[int, list[dict[str, Any]]] = {}
            check_suites_by_pr: dict[int, dict[int, str]] = {}
            docs_only_by_pr: dict[int, bool] = {}
            for pr in open_prs:
                if not admitted(pr, args.slot_label, args.ci_mode):
                    continue
                pr_number = int(pr["number"])
                head_sha = (pr.get("head") or {}).get("sha")
                if not head_sha:
                    raise QueueError(f"Open admitted PR #{pr_number} has no head SHA")

                if pr_number == args.pr_number:
                    # The current workflow already classified its own paths.
                    docs_only_by_pr[pr_number] = False
                else:
                    cache_key = (pr_number, head_sha)
                    if cache_key not in docs_only_cache:
                        docs_only_cache[cache_key] = documentation_only(
                            fetch_pr_paths(args.repo, pr_number)
                        )
                    docs_only_by_pr[pr_number] = docs_only_cache[cache_key]
                if docs_only_by_pr[pr_number]:
                    continue

                check_runs = fetch_check_runs(args.repo, head_sha)
                check_runs_by_pr[pr_number] = check_runs
                groups = group_check_runs(check_runs, pr)
                needs_suite_state = any(
                    run_id < args.run_id
                    and any(
                        item.get("name") == "classify"
                        and item.get("status") == "completed"
                        and item.get("conclusion") == "success"
                        for item in group
                    )
                    and not any(item.get("name") == "t1" for item in group)
                    for (_, run_id), group in groups.items()
                )
                if needs_suite_state:
                    suites = fetch_check_suites(args.repo, head_sha)
                    check_suites_by_pr[pr_number] = {
                        int(suite["id"]): str(suite.get("status", "unknown"))
                        for suite in suites
                        if isinstance(suite.get("id"), int)
                    }

            waiting = older_valid_requests(
                current_run_id=args.run_id,
                slot_label=args.slot_label,
                ci_mode=args.ci_mode,
                open_prs=open_prs,
                check_runs_by_pr=check_runs_by_pr,
                check_suites_by_pr=check_suites_by_pr,
                docs_only_by_pr=docs_only_by_pr,
            )
            rate_limit_streak = 0
        except RateLimitError as exc:
            waited = int(time.monotonic() - started)
            if time.monotonic() >= deadline:
                raise QueueError(
                    f"GitHub API rate limit prevented verified T1 admission after {waited}s; "
                    "the slot was not granted"
                ) from exc
            rate_limit_streak += 1
            delay = min(max(args.poll_seconds, 60) * (2 ** (rate_limit_streak - 1)), 300)
            delay = min(delay, max(1, int(deadline - time.monotonic())))
            print(
                "T1 FIFO state unavailable due to GitHub API rate limiting; "
                f"failing closed and retrying in {delay}s. {exc}"
            )
            time.sleep(delay)
            continue

        if not waiting:
            waited = int(time.monotonic() - started)
            summary = (
                f"T1 FIFO admission granted: run={args.run_id}, PR=#{args.pr_number}, "
                f"slot={args.slot_label}, waited_seconds={waited}."
            )
            print(summary)
            _append_summary(summary)
            return 0
        waited = int(time.monotonic() - started)
        queue = ", ".join(f"run {run_id} (PR #{number})" for run_id, number in waiting)
        print(f"T1 FIFO waiting: current run {args.run_id} is behind {queue}; waited_seconds={waited}.")
        if time.monotonic() >= deadline:
            raise QueueError(
                f"T1 FIFO wait timed out after {waited}s; older valid requests remain: {queue}"
            )
        time.sleep(args.poll_seconds)

def _append_summary(message: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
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
    wait.add_argument("--poll-seconds", type=int, default=90)
    wait.add_argument("--timeout-seconds", type=int, default=20_000)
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
