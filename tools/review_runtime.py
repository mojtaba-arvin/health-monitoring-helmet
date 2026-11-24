#!/usr/bin/env python3
"""Run a distinct reviewer process for safety-relevant PRs; fail closed."""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ACTIVE_REVIEW_PREFIX = "review: agent-independent-review"
SAFETY_PREFIXES = ("crates/helmet-core/", "crates/helmet-proto/", "crates/helmet-hal/",
                   "proto/", "evidence/protocols/", "contracts/sensors/", "firmware/")
SAFETY_NAMES = ("alert", "fall", "sensor", "protocol")


class ReviewError(RuntimeError):
    """Raised when an independent review cannot be proven."""


def gh(args: list[str], *, check: bool = True) -> str:
    result = subprocess.run(["gh", *args], cwd=ROOT, text=True, capture_output=True, check=False)
    if check and result.returncode:
        raise ReviewError(result.stderr.strip() or f"gh command failed: {args[0]}")
    return result.stdout.strip()


def gh_json(args: list[str]) -> dict[str, Any]:
    try:
        return json.loads(gh(args))
    except json.JSONDecodeError as exc:
        raise ReviewError(f"invalid GitHub JSON response: {exc}") from exc


def is_safety_relevant(paths: list[str]) -> bool:
    for path in paths:
        lowered = path.lower()
        if lowered.startswith(SAFETY_PREFIXES) or any(name in Path(lowered).name for name in SAFETY_NAMES):
            return True
    return False


def validate_review_report(report: object, expected_sha: str, implementer_id: str) -> str | None:
    if not isinstance(report, dict):
        return "review report must be a JSON object"
    required = {"reviewer_id", "implementer_id", "reviewed_sha", "independent",
                "test_command", "test_result", "summary"}
    missing = sorted(required - report.keys())
    if missing:
        return "review report missing: " + ", ".join(missing)
    for field in ("reviewer_id", "implementer_id", "reviewed_sha", "test_command", "summary"):
        if not isinstance(report[field], str) or not report[field].strip():
            return f"review report {field} must be a non-empty string"
    if report["independent"] is not True:
        return "reviewer did not attest to an independent session"
    if report["reviewer_id"] == implementer_id or report["implementer_id"] != implementer_id:
        return "reviewer identity must differ from the recorded implementer identity"
    if report["reviewed_sha"] != expected_sha:
        return "review report does not match the exact PR head SHA"
    if report["test_result"] != "passed":
        return "reviewer must reproduce at least one test successfully"
    return None


def comment_matches(comment: dict[str, Any], author: str, report: dict[str, Any]) -> bool:
    body = comment.get("body") or ""
    return (
        comment.get("author", {}).get("login") != author
        and body.startswith(ACTIVE_REVIEW_PREFIX)
        and "independent: true" in body
        and f"reviewer_id: {report['reviewer_id']}" in body
        and f"implementer_id: {report['implementer_id']}" in body
        and f"reviewed_sha: {report['reviewed_sha']}" in body
        and f"test_result: {report['test_result']}" in body
        and report["test_command"] in body
    )


def run_review(repo: str, number: int) -> int:
    view = gh_json(["pr", "view", str(number), "--repo", repo,
                    "--json", "headRefOid,isDraft,state,author,labels,comments"])
    if view.get("state") != "OPEN" or view.get("isDraft"):
        raise ReviewError("review requires an open, non-draft PR")
    head = view.get("headRefOid")
    if not isinstance(head, str) or len(head) != 40:
        raise ReviewError("PR head SHA is unavailable")
    paths = gh(["api", f"repos/{repo}/pulls/{number}/files", "--paginate", "--jq", ".[].filename"]).splitlines()
    if not is_safety_relevant(paths):
        return 0

    author = (view.get("author") or {}).get("login", "")
    implementer_id = None
    t0_marker = f"<!-- helmet-t0:{head} -->"
    for comment in view.get("comments") or []:
        body = comment.get("body") or ""
        if t0_marker not in body:
            continue
        match = re.search(r"^implementer-id: ([A-Za-z0-9._:-]+)$", body, re.MULTILINE)
        if match:
            implementer_id = match.group(1)
            break
    if not implementer_id:
        raise ReviewError("PR is missing the exact-head implementer identity comment")

    def existing_review_is_valid(comment: dict[str, Any]) -> bool:
        body = comment.get("body") or ""
        reviewer_match = re.search(r"^reviewer_id: ([A-Za-z0-9._:-]+)$", body, re.MULTILINE)
        return (
            comment.get("author", {}).get("login") != author
            and body.startswith(ACTIVE_REVIEW_PREFIX)
            and f"reviewed_sha: {head}" in body
            and f"implementer_id: {implementer_id}" in body
            and "independent: true" in body
            and "test_result: passed" in body
            and bool(re.search(r"^test_command: .+$", body, re.MULTILINE))
            and reviewer_match is not None
            and reviewer_match.group(1) != implementer_id
        )

    existing = next((c for c in view.get("comments") or [] if existing_review_is_valid(c)), None)
    if existing and any(label.get("name") == "agent-independent-review" for label in view.get("labels") or []):
        return 0

    command = os.environ.get("HELMET_REVIEW_COMMAND", "").strip()
    if not command:
        raise ReviewError("HELMET_REVIEW_COMMAND is not configured; safety PR cannot merge")

    worktree = ROOT / ".worktrees" / f"review-pr-{number}"
    report_path = ROOT / ".orchestrator" / f"review-pr-{number}.json"
    if worktree.exists():
        raise ReviewError(f"review worktree already exists: {worktree}")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    worktree.parent.mkdir(parents=True, exist_ok=True)
    report_path.unlink(missing_ok=True)
    subprocess.run(["git", "fetch", "origin", f"refs/pull/{number}/head"], cwd=ROOT,
                   text=True, capture_output=True, check=True)
    subprocess.run(["git", "worktree", "add", "--detach", str(worktree), head], cwd=ROOT,
                   text=True, capture_output=True, check=True)
    try:
        env = os.environ.copy()
        env.update({
            "HELMET_REVIEW_REPOSITORY": repo,
            "HELMET_REVIEW_PR_NUMBER": str(number),
            "HELMET_REVIEW_HEAD_SHA": head,
            "HELMET_REVIEW_WORKTREE": str(worktree),
            "HELMET_REVIEW_REPORT_FILE": str(report_path),
            "HELMET_REVIEW_READ_ONLY": "1",
            "HELMET_REVIEW_COMMENT_PREFIX": ACTIVE_REVIEW_PREFIX,
            "HELMET_IMPLEMENTER_ID": implementer_id,
        })
        reviewer_token = os.environ.get("HELMET_REVIEW_GH_TOKEN")
        if reviewer_token:
            env["GH_TOKEN"] = reviewer_token
        result = subprocess.run(shlex.split(command), cwd=worktree, env=env, text=True, check=False)
        if result.returncode:
            raise ReviewError(f"independent reviewer command failed with exit code {result.returncode}")
        if not report_path.is_file():
            raise ReviewError("independent reviewer did not write its report")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        error = validate_review_report(report, head, implementer_id)
        if error:
            raise ReviewError(error)
        actual_head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=worktree,
                                     text=True, capture_output=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=worktree,
                               text=True, capture_output=True, check=True).stdout.strip()
        if actual_head != head or dirty:
            raise ReviewError("review worktree changed; reviewer must be read-only")
        refreshed = gh_json(["pr", "view", str(number), "--repo", repo,
                             "--json", "headRefOid,author,labels,comments"])
        if refreshed.get("headRefOid") != head:
            raise ReviewError("PR head changed during independent review")
        if not any(comment_matches(c, author, report) for c in refreshed.get("comments") or []):
            raise ReviewError("separate reviewer did not post the required exact-SHA review comment")
        if not any(label.get("name") == "agent-independent-review" for label in refreshed.get("labels") or []):
            gh(["label", "create", "agent-independent-review", "--repo", repo, "--color", "5319e7",
                "--description", "Independent agent review passed", "--force"])
            gh(["pr", "edit", str(number), "--repo", repo, "--add-label", "agent-independent-review"])
        return 0
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(worktree)], cwd=ROOT,
                       text=True, capture_output=True, check=False)
        report_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True, type=int)
    args = parser.parse_args()
    try:
        return run_review(args.repo, args.pr)
    except (ReviewError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"independent-review: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
