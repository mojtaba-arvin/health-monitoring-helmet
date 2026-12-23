#!/usr/bin/env python3
"""Deterministic FIFO admission for GitHub Actions T1 pull-request validation.
Uses the Checks API to preserve FIFO ordering when Actions concurrency groups
replace pending runs. The workflow run ID is the stable FIFO ticket.
"""
from __future__ import annotations
import argparse, json, os, re, subprocess, sys, time
from typing import Any
try:
    from .ci_paths import is_documentation_only as documentation_only
except ImportError:
    from ci_paths import is_documentation_only as documentation_only
ACTIVE_CHECK_STATES = {"queued", "in_progress", "waiting", "requested", "pending"}
SLOT_LABELS = {"ci-slot-1", "ci-slot-2"}
RUN_ID_PATTERN = re.compile(r"/actions/runs/(\\d+)/job/\\d+(?:[?#].*)?$")
class QueueError(RuntimeError): pass
def labels(pr): return {item.get("name", "") if isinstance(item, dict) else str(item) for item in pr.get("labels", [])}
def admitted(pr, slot_label, ci_mode):
    if pr.get("state") != "open" or pr.get("draft") is not False or (pr.get("base") or {}).get("ref") != "main" or slot_label not in SLOT_LABELS or slot_label not in labels(pr): return False
    mode=ci_mode.strip().lower()
    return mode=="normal" or mode=="lean" and slot_label=="ci-slot-1" or mode=="frozen" and slot_label=="ci-slot-1" and "ci-allow" in labels(pr)
def _flatten_pages(pages,key=None):
    if not isinstance(pages,list): raise QueueError("GitHub pagination response is not a list")
    items=[]
    for page in pages:
        values=page if key is None else page.get(key) if isinstance(page,dict) else None
        if not isinstance(values,list): raise QueueError("GitHub pagination response is incomplete or malformed")
        items.extend(item for item in values if isinstance(item,dict))
    return items
def gh_json(args):
    endpoint=args[-1] if args else "<unknown endpoint>"
    result=subprocess.run(["gh","api",*args],capture_output=True,text=True,check=False)
    if result.returncode: raise QueueError(f"GitHub API read failed for {endpoint}: {result.stderr.strip() or result.stdout.strip() or 'unknown GitHub CLI error'}")
    try: return json.loads(result.stdout)
    except json.JSONDecodeError as exc: raise QueueError(f"GitHub API returned invalid JSON for {endpoint}: {exc}") from exc
def gh_pages(endpoint,key): return _flatten_pages(gh_json(["--paginate","--slurp",endpoint]),key)
def fetch_open_prs(repo): return _flatten_pages(gh_json(["--paginate","--slurp",f"repos/{repo}/pulls?state=open&per_page=100"]))
def fetch_pr(repo,number):
    value=gh_json([f"repos/{repo}/pulls/{number}"])
    if not isinstance(value,dict): raise QueueError(f"GitHub returned malformed PR #{number} metadata")
    return value
def fetch_pr_paths(repo,number): return [str(x.get("filename","")) for x in _flatten_pages(gh_json(["--paginate","--slurp",f"repos/{repo}/pulls/{number}/files?per_page=100"]))]
def fetch_check_runs(repo,sha): return gh_pages(f"repos/{repo}/commits/{sha}/check-runs?per_page=100","check_runs")
def fetch_check_suites(repo,sha): return gh_pages(f"repos/{repo}/commits/{sha}/check-suites?per_page=100","check_suites")
def run_id_from_details_url(url):
    match=RUN_ID_PATTERN.search(url or "")
    return int(match.group(1)) if match else None
def check_run_matches_pr(run,pr):
    for ref in run.get("pull_requests") or []:
        if ref.get("number")==pr.get("number") and (ref.get("head") or {}).get("sha")== (pr.get("head") or {}).get("sha") and (ref.get("base") or {}).get("sha")== (pr.get("base") or {}).get("sha"): return True
    return False
def group_check_runs(check_runs,pr):
    groups={}
    for run in check_runs:
        slug=(run.get("app") or {}).get("slug")
        if slug and slug!="github-actions": continue
        if not check_run_matches_pr(run,pr): continue
        suite=(run.get("check_suite") or {}).get("id"); rid=run_id_from_details_url(str(run.get("details_url","")))
        if suite is not None and rid is not None: groups.setdefault((int(suite),rid),[]).append(run)
    return groups
def older_valid_requests(*,current_run_id,slot_label,ci_mode,open_prs,check_runs_by_pr,check_suites_by_pr,docs_only_by_pr):
    waiting=set()
    for pr in open_prs:
        if not admitted(pr,slot_label,ci_mode): continue
        number=int(pr["number"])
        if docs_only_by_pr.get(number,False): continue
        suites=check_suites_by_pr.get(number,{})
        for (suite_id,rid),group in group_check_runs(check_runs_by_pr.get(number,[]),pr).items():
            if rid>=current_run_id or not any(x.get("name")=="classify" for x in group): continue
            t1=[x for x in group if x.get("name")=="t1"]
            if t1:
                if any(x.get("status")!="completed" for x in t1): waiting.add((rid,number))
            elif suites.get(suite_id) in ACTIVE_CHECK_STATES or suite_id not in suites: waiting.add((rid,number))
    return sorted(waiting)
def validate_current_request(pr,*,pr_number,head_sha,base_sha,slot_label,ci_mode):
    if pr.get("number")!=pr_number or pr.get("state")!="open": raise QueueError(f"PR #{pr_number} is no longer open; T1 request withdrawn")
    if pr.get("draft") is not False: raise QueueError(f"PR #{pr_number} is draft; T1 request withdrawn")
    if (pr.get("head") or {}).get("sha")!=head_sha: raise QueueError(f"PR #{pr_number} head changed; stale T1 request refused")
    base=pr.get("base") or {}
    if base.get("ref")!="main" or base.get("sha")!=base_sha: raise QueueError(f"PR #{pr_number} base changed; stale T1 request refused")
    if not admitted(pr,slot_label,ci_mode): raise QueueError(f"PR #{pr_number} no longer has valid {slot_label} admission under CI_MODE={ci_mode}")
def wait_for_turn(args):
    started=time.monotonic(); deadline=started+args.timeout_seconds
    while True:
        current=fetch_pr(args.repo,args.pr_number)
        validate_current_request(current,pr_number=args.pr_number,head_sha=args.head_sha,base_sha=args.base_sha,slot_label=args.slot_label,ci_mode=args.ci_mode)
        open_prs=fetch_open_prs(args.repo); runs={}; suites_by={}; docs={}
        for pr in open_prs:
            if not admitted(pr,args.slot_label,args.ci_mode): continue
            number=int(pr["number"]); docs[number]=documentation_only(fetch_pr_paths(args.repo,number))
            if docs[number]: continue
            sha=(pr.get("head") or {}).get("sha")
            if not sha: raise QueueError(f"Open admitted PR #{number} has no head SHA")
            runs[number]=fetch_check_runs(args.repo,sha)
            suites_by[number]={int(s["id"]):str(s.get("status","unknown")) for s in fetch_check_suites(args.repo,sha) if isinstance(s.get("id"),int)}
        waiting=older_valid_requests(current_run_id=args.run_id,slot_label=args.slot_label,ci_mode=args.ci_mode,open_prs=open_prs,check_runs_by_pr=runs,check_suites_by_pr=suites_by,docs_only_by_pr=docs)
        waited=int(time.monotonic()-started)
        if not waiting:
            msg=f"T1 FIFO admission granted: run={args.run_id}, PR=#{args.pr_number}, slot={args.slot_label}, waited_seconds={waited}."
            print(msg); _append_summary(msg); return 0
        queue=", ".join(f"run {rid} (PR #{number})" for rid,number in waiting)
        print(f"T1 FIFO waiting: current run {args.run_id} is behind {queue}; waited_seconds={waited}.")
        if time.monotonic()>=deadline: raise QueueError(f"T1 FIFO wait timed out after {waited}s; older valid requests remain: {queue}")
        time.sleep(args.poll_seconds)
def _append_summary(message):
    path=os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path,"a",encoding="utf-8") as stream: stream.write("### T1 FIFO admission\\n\\n"+message+"\\n")
def main():
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest="command",required=True)
    wait=sub.add_parser("wait"); wait.add_argument("--repo",required=True); wait.add_argument("--run-id",type=int,required=True); wait.add_argument("--pr-number",type=int,required=True); wait.add_argument("--head-sha",required=True); wait.add_argument("--base-sha",required=True); wait.add_argument("--slot-label",choices=sorted(SLOT_LABELS),required=True); wait.add_argument("--ci-mode",required=True); wait.add_argument("--poll-seconds",type=int,default=15); wait.add_argument("--timeout-seconds",type=int,default=20000)
    args=parser.parse_args()
    if args.run_id<=0 or args.pr_number<=0: parser.error("run-id and pr-number must be positive")
    if args.poll_seconds<1 or args.timeout_seconds<1: parser.error("poll-seconds and timeout-seconds must be positive")
    if len(args.head_sha)!=40 or len(args.base_sha)!=40: parser.error("head-sha and base-sha must be full 40-character SHAs")
    try: return wait_for_turn(args)
    except QueueError as exc: print(f"ERROR: {exc}",file=sys.stderr); return 1
if __name__=="__main__": raise SystemExit(main())
