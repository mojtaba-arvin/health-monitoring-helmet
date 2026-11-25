#!/usr/bin/env python3
"""Validate an owner-authorized, exact-head delegated human approval attestation."""
from __future__ import annotations
import argparse, json, re, subprocess, sys
from datetime import datetime
from typing import Any
MARKER = "<!-- helmet-human-approval:v1 -->"
FIELDS = {"task_id", "issue", "decision", "scope", "pr_number", "head_sha", "source", "recorded_by", "approved_at"}
SHA = re.compile(r"^[0-9a-f]{40}$")
class ApprovalError(RuntimeError): pass
def parse_attestation(body: str) -> dict[str, str] | None:
    if not isinstance(body, str) or body.count(MARKER) != 1: return None
    fields: dict[str, str] = {}
    for line in body.splitlines():
        if ": " not in line: continue
        key, value = line.split(": ", 1)
        if key in FIELDS:
            if key in fields: return None
            fields[key] = value.strip()
    return fields if set(fields) == FIELDS else None
def attestation_matches(comment: dict[str, Any], *, owner: str, task_id: str, issue: int,
                        pr_number: int, head_sha: str, scope: str, decision: str) -> bool:
    if not isinstance(comment, dict) or (comment.get("user") or {}).get("login") != owner: return False
    fields = parse_attestation(comment.get("body") or "")
    if fields is None: return False
    if (fields["task_id"] != task_id or fields["issue"] != str(issue) or fields["decision"] != decision
        or fields["pr_number"] != str(pr_number) or fields["head_sha"] != head_sha or not SHA.fullmatch(head_sha)
        or fields["scope"] != scope or fields["source"] != "ChatGPT conversation"
        or fields["recorded_by"] != "ChatGPT agent" or not fields["scope"]): return False
    try: timestamp = datetime.fromisoformat(fields["approved_at"].replace("Z", "+00:00"))
    except ValueError: return False
    return timestamp.tzinfo is not None and timestamp.utcoffset() is not None

def approval_matches(comment: dict[str, Any], *, owner: str, task_id: str, issue: int,
                     pr_number: int, head_sha: str, scope: str) -> bool:
    return attestation_matches(comment, owner=owner, task_id=task_id, issue=issue,
                               pr_number=pr_number, head_sha=head_sha, scope=scope, decision="approve")
def gh_json(args: list[str]) -> Any:
    result = subprocess.run(["gh", *args], text=True, capture_output=True, check=False)
    if result.returncode: raise ApprovalError(result.stderr.strip() or result.stdout.strip() or "gh command failed")
    try: return json.loads(result.stdout)
    except json.JSONDecodeError as exc: raise ApprovalError(f"GitHub returned invalid JSON: {exc}") from exc
def valid_issue_approval(repo: str, issue: int, pr_number: int, head_sha: str, task_id: str, scope: str) -> bool:
    owner = gh_json(["api", f"repos/{repo}"])["owner"]["login"]
    pages = gh_json(["api", "--paginate", "--slurp", f"repos/{repo}/issues/{issue}/comments?per_page=100"])
    if not isinstance(pages, list): raise ApprovalError("GitHub comments response is not a paginated list")
    comments = [comment for page in pages if isinstance(page, list) for comment in page]
    decisions = []
    for comment in comments:
        for decision in ("approve", "reject"):
            if attestation_matches(comment, owner=owner, task_id=task_id, issue=issue,
                                   pr_number=pr_number, head_sha=head_sha, scope=scope, decision=decision):
                decisions.append((comment.get("created_at", ""), decision))
                break
    # The most recent owner decision for this exact scope/head wins; a later
    # rejection revokes an earlier approval without deleting audit history.
    return bool(decisions) and max(decisions, key=lambda item: item[0])[1] == "approve"
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True); parser.add_argument("--issue", required=True, type=int)
    parser.add_argument("--pr", required=True, type=int); parser.add_argument("--head", required=True)
    parser.add_argument("--task", required=True); parser.add_argument("--scope", required=True); args = parser.parse_args()
    try:
        if not valid_issue_approval(args.repo,args.issue,args.pr,args.head,args.task,args.scope):
            raise ApprovalError("no owner-authenticated approval matches task, Issue, PR, and exact head SHA")
        print(f"delegated owner approval verified: {args.task} Issue #{args.issue}, PR #{args.pr}, head {args.head}")
        return 0
    except ApprovalError as exc:
        print(f"human-approval: {exc}", file=sys.stderr); return 1
if __name__ == "__main__": raise SystemExit(main())
