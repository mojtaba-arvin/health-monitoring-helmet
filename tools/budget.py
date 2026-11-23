#!/usr/bin/env python3
"""Measure GitHub Actions usage and fail closed when a trusted budget is unavailable."""
from __future__ import annotations
import argparse, json, math, os, subprocess
from datetime import datetime, timezone

class BudgetError(RuntimeError): pass

def gh(args, token=None, check=True):
    env=os.environ.copy()
    if token: env["GH_TOKEN"]=token
    result=subprocess.run(["gh",*args],text=True,capture_output=True,env=env,check=False)
    if check and result.returncode: raise BudgetError(result.stderr.strip() or result.stdout.strip() or "gh command failed")
    return result.stdout.strip()

def gh_json(args,token=None):
    try: return json.loads(gh(args,token=token))
    except json.JSONDecodeError as exc: raise BudgetError(f"invalid JSON: {exc}") from exc

def parse_actions_minutes(payload):
    if not isinstance(payload,dict) or not isinstance(payload.get("usageItems"),list):
        raise BudgetError("billing response lacks usageItems")
    total=0.0
    found=False
    for item in payload["usageItems"]:
        if not isinstance(item,dict) or str(item.get("product","")).casefold()!="actions" or str(item.get("unitType","")).casefold()!="minutes":
            continue
        found=True
        try: quantity=float(item.get("quantity",0))
        except (TypeError,ValueError) as exc: raise BudgetError("Actions minute quantity is not numeric") from exc
        if not math.isfinite(quantity) or quantity<0:
            raise BudgetError("Actions minute quantity must be finite and non-negative")
        total+=quantity
    if not found:
        raise BudgetError("billing response contains no Actions minute usage item")
    return total

def mode_for(used,allowance):
    if allowance<=0: raise BudgetError("monthly Actions allowance must be positive")
    ratio=used/allowance
    return "normal" if ratio<=.60 else "lean" if ratio<=.85 else "frozen"

def month_window(now):
    start=now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    end=start.replace(year=start.year+(start.month==12),month=1 if start.month==12 else start.month+1)
    last_day=end - __import__("datetime").timedelta(days=1)
    return start.date().isoformat(),last_day.date().isoformat()

def fallback_repository_minutes(repo,now):
    start,end=month_window(now)
    pages=gh_json(["api","--paginate","--slurp",f"repos/{repo}/actions/runs?per_page=100&created={start}..{end}"])
    runs=[run for page in pages for run in page.get("workflow_runs",[])]
    total,unknown=0,[]
    for run in runs:
        attempts=run.get("run_attempt",1)
        if type(attempts) is not int or attempts<1:
            unknown.append({"run_id":run.get("id"),"reason":"invalid run_attempt count"}); continue
        # Every rerun attempt is billable; the default jobs endpoint exposes only
        # the latest attempt and would undercount prior failed/cancelled attempts.
        for attempt in range(1,attempts+1):
            pages=gh_json(["api","--paginate","--slurp",f"repos/{repo}/actions/runs/{run['id']}/attempts/{attempt}/jobs?per_page=100"])
            for job in [j for page in pages for j in page.get("jobs",[])]:
                if job.get("status")=="queued" or not job.get("started_at"): continue
                labels={str(x).lower() for x in job.get("labels",[])}
                if "self-hosted" in labels or not any(x.startswith("ubuntu-") for x in labels):
                    unknown.append({"run_id":run["id"],"attempt":attempt,"job":job.get("name"),"labels":sorted(labels)}); continue
                start_at=datetime.fromisoformat(job["started_at"].replace("Z","+00:00"))
                end_at=datetime.fromisoformat(job["completed_at"].replace("Z","+00:00")) if job.get("completed_at") else now
                total+=math.ceil(max(0,(end_at-start_at).total_seconds())/60)
    return {"minutes":total,"scope":"repository","account_total":False,"source":"job-duration-fallback","unknown_jobs":unknown,"runs_seen":len(runs),"period_start":start,"period_end_inclusive":end}

def verify_signed_tag(tag):
    fetch=subprocess.run(["git","fetch","origin",f"+refs/tags/{tag}:refs/tags/{tag}"],text=True,capture_output=True,check=False)
    if fetch.returncode: return False
    verify=subprocess.run(["git","tag","-v",tag],text=True,capture_output=True,check=False)
    return verify.returncode==0

def get_variable(repo,name):
    value=gh(["variable","get",name,"--repo",repo],check=False)
    return value.strip() or None

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo",default="mojtaba-arvin/health-monitoring-helmet")
    parser.add_argument("--tier",choices=["T0","T1","T2","T3","T4"])
    parser.add_argument("--ci-allow",action="store_true")
    parser.add_argument("--manual",action="store_true")
    parser.add_argument("--protocol-tag")
    parser.add_argument("--set-mode",action="store_true")
    parser.add_argument("--json",action="store_true")
    args=parser.parse_args()
    now=datetime.now(timezone.utc); token=os.environ.get("BILLING_TOKEN")
    allowance_raw=os.environ.get("HELMET_ACTIONS_MONTHLY_BUDGET") or get_variable(args.repo,"ACTIONS_MONTHLY_BUDGET")
    allowance,error=None,None
    if allowance_raw:
        try:
            allowance=float(allowance_raw)
            if not math.isfinite(allowance) or allowance<=0:
                raise ValueError("allowance must be finite and positive")
        except (TypeError,ValueError) as exc:
            allowance=None
            error=f"invalid ACTIONS_MONTHLY_BUDGET: {exc}"
    usage=None
    try:
        username=gh_json(["api","user"],token=token).get("login")
        if not username: raise BudgetError("GitHub account login unavailable")
        payload=gh_json(["api",f"users/{username}/settings/billing/usage?year={now.year}&month={now.month}"],token=token)
        usage={"minutes":parse_actions_minutes(payload),"scope":"account","account_total":True,"source":"user-billing-usage-api"}
    except (BudgetError,KeyError,TypeError,ValueError) as exc:
        error=str(exc)
        try: usage=fallback_repository_minutes(args.repo,now)
        except (BudgetError,KeyError,TypeError,ValueError) as fallback_exc: error+=f"; fallback failed: {fallback_exc}"
    if usage is None:
        result={"status":"UNVERIFIED","ci_mode":"unverified","minutes_used":None,"allowance":allowance,"source_error":error}
    elif allowance is None:
        result={"status":"UNVERIFIED","ci_mode":"unverified","minutes_used":usage["minutes"],"allowance":None,"usage":usage,"reason":error or "ACTIONS_MONTHLY_BUDGET is not configured"}
    elif not usage["account_total"] and os.environ.get("HELMET_BUDGET_SCOPE")!="repository":
        result={"status":"UNVERIFIED","ci_mode":"unverified","minutes_used":usage["minutes"],"allowance":allowance,"usage":usage,"reason":"fallback is repository-scoped; approved repository budget scope required"}
    elif usage.get("unknown_jobs"):
        result={"status":"UNVERIFIED","ci_mode":"unverified","minutes_used":usage["minutes"],"allowance":allowance,"usage":usage,"reason":"some jobs could not be costed"}
    else:
        mode=mode_for(float(usage["minutes"]),allowance)
        result={"status":"MEASURED","ci_mode":mode,"minutes_used":usage["minutes"],"allowance":allowance,"utilization":usage["minutes"]/allowance,"usage":usage,"source_error":error}
    if args.set_mode: gh(["variable","set","CI_MODE","--repo",args.repo,"--body",result["ci_mode"]])
    allowed,reason=True,"T0 has no hosted Actions-minute cost"
    if args.tier and args.tier!="T0":
        mode=result["ci_mode"]
        if mode=="normal": allowed,reason=True,"normal mode"
        elif mode=="lean": allowed=args.tier=="T1" or (args.tier in {"T2","T3"} and args.manual); reason="lean permits T1; T2/T3 require manual; T4 denied"
        elif mode=="frozen": allowed=args.tier=="T1" and args.ci_allow; reason="frozen permits T1 only with ci-allow"
        else: allowed,reason=False,"trusted usage and monthly allowance are unverified"
        if args.tier=="T4" and allowed and (not args.protocol_tag or not verify_signed_tag(args.protocol_tag)):
            allowed,reason=False,"T4 requires an existing signed preregistered protocol tag"
    result.update({"requested_tier":args.tier,"allowed":allowed,"decision":reason})
    if args.json: print(json.dumps(result,indent=2))
    else: print(f"CI_MODE={result['ci_mode']} minutes={result.get('minutes_used','UNVERIFIED')} allowance={result.get('allowance','UNVERIFIED')}\ntier={args.tier or 'refresh'} allowed={allowed}: {reason}")
    return 0 if allowed else 2

if __name__=="__main__": raise SystemExit(main())
