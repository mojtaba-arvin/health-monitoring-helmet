#!/usr/bin/env python3
"""Measure Actions usage and fail closed when budget inputs or billing data are untrusted."""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
from datetime import datetime, timedelta, timezone


class BudgetError(RuntimeError):
    pass


def gh(args: list[str], *, token: str | None = None, check: bool = True) -> str:
    env = os.environ.copy()
    if token:
        env["GH_TOKEN"] = token
    try:
        result = subprocess.run(["gh", *args], text=True, capture_output=True, env=env, check=False)
    except OSError as exc:
        raise BudgetError(f"GitHub CLI is unavailable: {exc}") from exc
    if check and result.returncode:
        raise BudgetError(result.stderr.strip() or result.stdout.strip() or "gh command failed")
    return result.stdout.strip()


def gh_json(args: list[str], *, token: str | None = None):
    try:
        return json.loads(gh(args, token=token))
    except json.JSONDecodeError as exc:
        raise BudgetError(f"invalid JSON from GitHub CLI: {exc}") from exc


def numeric(value, field: str) -> float:
    if isinstance(value, bool):
        raise BudgetError(f"{field} must be numeric, not boolean")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise BudgetError(f"{field} is not numeric") from exc
    if not math.isfinite(parsed) or parsed < 0:
        raise BudgetError(f"{field} must be finite and non-negative")
    return parsed


def parse_actions_usage(payload: dict, *, repo: str, scope: str, require_usd: bool = False) -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("usageItems"), list):
        raise BudgetError("billing response lacks usageItems")
    if not payload["usageItems"]:
        raise BudgetError("billing response contains no usage items")
    if scope not in {"account", "repository"}:
        raise BudgetError("ACTIONS_BUDGET_SCOPE must be account or repository")

    minutes = 0.0
    gross_usd = 0.0
    matched = 0
    cost_complete = True
    for item in payload["usageItems"]:
        if not isinstance(item, dict):
            raise BudgetError("billing usage item is not an object")
        if str(item.get("product", "")).casefold() != "actions":
            continue
        if str(item.get("unitType", "")).casefold() != "minutes":
            continue
        if scope == "repository":
            repository_name = item.get("repositoryName")
            if not isinstance(repository_name, str) or not repository_name:
                raise BudgetError("Actions usage item has no repositoryName; repository attribution is unverified")
            if repository_name.casefold() != repo.casefold():
                continue

        quantity = numeric(item.get("quantity"), "Actions minutes quantity")
        minutes += quantity
        matched += 1
        amount = item.get("grossAmount")
        if amount is None and item.get("pricePerUnit") is not None:
            amount = quantity * numeric(item["pricePerUnit"], "Actions pricePerUnit")
        if amount is None:
            cost_complete = False
        else:
            gross_usd += numeric(amount, "Actions grossAmount")

    if not matched:
        raise BudgetError("billing response contains no attributable Actions minute usage")
    if require_usd and not cost_complete:
        raise BudgetError("billing response lacks grossAmount/pricePerUnit for one or more Actions usage items")
    return {
        "minutes": minutes,
        "gross_usd": gross_usd if cost_complete else None,
        "scope": scope,
        "account_actions_total": scope == "account",
        "source": "user-billing-usage-api",
        "items_seen": matched,
    }


def mode_for_ratio(ratio: float) -> str:
    if not math.isfinite(ratio) or ratio < 0:
        raise BudgetError("budget utilization must be finite and non-negative")
    return "normal" if ratio <= 0.60 else "lean" if ratio <= 0.85 else "frozen"


def evaluate_budget(usage: dict, allowance_minutes: float | None,
                    allowance_usd: float | None) -> dict:
    ratios = []
    if allowance_minutes is not None:
        if allowance_minutes <= 0:
            raise BudgetError("ACTIONS_MONTHLY_BUDGET_MINUTES must be positive")
        if usage.get("minutes") is None:
            raise BudgetError("measured Actions minutes are unavailable")
        ratios.append(numeric(usage["minutes"], "measured Actions minutes") / allowance_minutes)
    if allowance_usd is not None:
        if allowance_usd <= 0:
            raise BudgetError("ACTIONS_MONTHLY_BUDGET_USD must be positive")
        if usage.get("gross_usd") is None:
            raise BudgetError("measured Actions gross USD usage is unavailable")
        ratios.append(numeric(usage["gross_usd"], "measured Actions gross USD") / allowance_usd)
    if not ratios:
        raise BudgetError("configure ACTIONS_MONTHLY_BUDGET_USD and/or ACTIONS_MONTHLY_BUDGET_MINUTES")
    utilization = max(ratios)
    return {"ci_mode": mode_for_ratio(utilization), "utilization": utilization}


def month_window(now: datetime) -> tuple[str, str]:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_month = (start.replace(year=start.year + 1, month=1) if start.month == 12
                  else start.replace(month=start.month + 1))
    return start.date().isoformat(), (next_month - timedelta(days=1)).date().isoformat()


def fallback_repository_usage(repo: str, now: datetime,
                              linux_price: float | None = None) -> dict:
    start, end = month_window(now)
    pages = gh_json(["api", "--paginate", "--slurp",
                     f"repos/{repo}/actions/runs?per_page=100&created={start}..{end}"])
    runs = [run for page in pages for run in page.get("workflow_runs", [])]
    total_minutes = 0
    total_usd = 0.0
    unknown = []
    for run in runs:
        attempts = run.get("run_attempt", 1)
        if type(attempts) is not int or attempts < 1:
            unknown.append({"run_id": run.get("id"), "reason": "invalid run_attempt count"})
            continue
        for attempt in range(1, attempts + 1):
            pages = gh_json(["api", "--paginate", "--slurp",
                             f"repos/{repo}/actions/runs/{run['id']}/attempts/{attempt}/jobs?per_page=100"])
            jobs = [job for page in pages for job in page.get("jobs", [])]
            for job in jobs:
                if job.get("status") == "queued" or not job.get("started_at"):
                    continue
                labels = {str(label).lower() for label in job.get("labels", [])}
                if "self-hosted" in labels or not any(label.startswith("ubuntu-") for label in labels):
                    unknown.append({"run_id": run["id"], "attempt": attempt,
                                    "job": job.get("name"), "labels": sorted(labels)})
                    continue
                try:
                    started = datetime.fromisoformat(job["started_at"].replace("Z", "+00:00"))
                    finished = (datetime.fromisoformat(job["completed_at"].replace("Z", "+00:00"))
                                if job.get("completed_at") else now)
                except (TypeError, ValueError) as exc:
                    unknown.append({"run_id": run["id"], "attempt": attempt,
                                    "job": job.get("name"), "reason": f"invalid timestamps: {exc}"})
                    continue
                if finished < started:
                    unknown.append({"run_id": run["id"], "attempt": attempt,
                                    "job": job.get("name"), "reason": "completed_at precedes started_at"})
                    continue
                minutes = math.ceil((finished - started).total_seconds() / 60)
                total_minutes += minutes
                if linux_price is not None:
                    total_usd += minutes * linux_price
    return {
        "minutes": total_minutes,
        "gross_usd": total_usd if linux_price is not None else None,
        "scope": "repository",
        "account_actions_total": False,
        "source": "repository-job-duration-fallback",
        "unknown_jobs": unknown,
        "runs_seen": len(runs),
        "period_start": start,
        "period_end_inclusive": end,
    }


def verify_signed_tag(tag: str) -> bool:
    fetched = subprocess.run(["git", "fetch", "origin", f"+refs/tags/{tag}:refs/tags/{tag}"],
                             text=True, capture_output=True, check=False)
    if fetched.returncode:
        return False
    verified = subprocess.run(["git", "tag", "-v", tag], text=True, capture_output=True, check=False)
    return verified.returncode == 0


def configured(name: str, repo: str) -> str | None:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    return gh(["variable", "get", name, "--repo", repo], check=False).strip() or None


def parse_cap(value: str | None, name: str) -> float | None:
    if value is None:
        return None
    parsed = numeric(value, name)
    if parsed <= 0:
        raise BudgetError(f"{name} must be positive")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="mojtaba-arvin/health-monitoring-helmet")
    parser.add_argument("--tier", choices=["T0", "T1", "T2", "T3", "T4"])
    parser.add_argument("--ci-allow", action="store_true")
    parser.add_argument("--manual", action="store_true")
    parser.add_argument("--evidence-workflow", action="store_true")
    parser.add_argument("--protocol-tag")
    parser.add_argument("--set-mode", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    token = os.environ.get("BILLING_TOKEN")
    result = {"status": "UNVERIFIED", "ci_mode": "unverified", "minutes_used": None,
              "gross_usd_used": None, "allowance_minutes": None, "allowance_usd": None}
    source_error = None
    try:
        scope = configured("ACTIONS_BUDGET_SCOPE", args.repo)
        if scope not in {"account", "repository"}:
            raise BudgetError("ACTIONS_BUDGET_SCOPE must be explicitly set to account or repository")
        allowance_usd = parse_cap(configured("ACTIONS_MONTHLY_BUDGET_USD", args.repo),
                                  "ACTIONS_MONTHLY_BUDGET_USD")
        allowance_minutes = parse_cap(configured("ACTIONS_MONTHLY_BUDGET_MINUTES", args.repo),
                                       "ACTIONS_MONTHLY_BUDGET_MINUTES")
        linux_price = parse_cap(configured("ACTIONS_LINUX_PRICE_PER_MINUTE_USD", args.repo),
                                "ACTIONS_LINUX_PRICE_PER_MINUTE_USD")
        if allowance_usd is None and allowance_minutes is None:
            raise BudgetError("no owner-configured monthly budget cap is available")

        usage = None
        try:
            username = gh_json(["api", "user"], token=token).get("login")
            if not username:
                raise BudgetError("GitHub account login unavailable")
            payload = gh_json(["api", f"users/{username}/settings/billing/usage?year={now.year}&month={now.month}"],
                              token=token)
            usage = parse_actions_usage(payload, repo=args.repo, scope=scope,
                                        require_usd=allowance_usd is not None)
        except (BudgetError, KeyError, TypeError, ValueError) as exc:
            source_error = str(exc)
            if scope == "repository":
                usage = fallback_repository_usage(args.repo, now, linux_price=linux_price)
            else:
                raise BudgetError("account-scoped billing API unavailable; repository fallback cannot authorize account budget") from exc

        if usage.get("unknown_jobs"):
            raise BudgetError("some repository jobs could not be costed")
        if allowance_usd is not None and usage.get("gross_usd") is None:
            raise BudgetError("USD cap configured but gross Actions cost is unavailable")
        evaluated = evaluate_budget(usage, allowance_minutes, allowance_usd)
        result = {
            "status": "MEASURED",
            "ci_mode": evaluated["ci_mode"],
            "minutes_used": usage.get("minutes"),
            "gross_usd_used": usage.get("gross_usd"),
            "allowance_minutes": allowance_minutes,
            "allowance_usd": allowance_usd,
            "utilization": evaluated["utilization"],
            "usage": usage,
            "source_error": source_error,
        }
    except (BudgetError, KeyError, TypeError, ValueError) as exc:
        result["source_error"] = str(exc)

    if args.set_mode:
        try:
            gh(["variable", "set", "CI_MODE", "--repo", args.repo, "--body", result["ci_mode"]])
        except BudgetError as exc:
            result["source_error"] = f"{result.get('source_error') or ''}; CI_MODE update failed: {exc}".strip("; ")
            result["mode_update_ok"] = False
        else:
            result["mode_update_ok"] = True

    allowed = not (args.set_mode and result.get("mode_update_ok") is False)
    reason = "T0 has no hosted Actions-minute cost"
    if args.tier and args.tier != "T0":
        mode = result["ci_mode"]
        if mode == "normal":
            allowed = args.tier == "T1" or (args.tier in {"T2", "T3"} and args.manual)
            reason = "normal permits T1; T2/T3 require --manual; T4 is evidence-workflow only"
        elif mode == "lean":
            allowed = args.tier == "T1" or (args.tier in {"T2", "T3"} and args.manual)
            reason = "lean permits T1; manual T2/T3 require explicit --manual; T4 is denied"
        elif mode == "frozen":
            allowed = args.tier == "T1" and args.ci_allow
            reason = "frozen permits T1 only with ci-allow"
        else:
            allowed, reason = False, "trusted usage, scope, and monthly budget are unverified"

        if args.tier == "T4":
            allowed = (mode == "normal" and args.evidence_workflow
                       and os.environ.get("HELMET_EVIDENCE_WORKFLOW") == "1"
                       and bool(args.protocol_tag)
                       and verify_signed_tag(args.protocol_tag))
            reason = "T4 requires the dedicated evidence workflow and a signed protocol tag"

    if args.set_mode and result.get("mode_update_ok") is False:
        allowed, reason = False, "CI_MODE update failed; admission is denied"
    result.update({"requested_tier": args.tier, "allowed": allowed, "decision": reason})
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"CI_MODE={result['ci_mode']} Actions minutes={result.get('minutes_used', 'UNVERIFIED')} "
              f"gross USD={result.get('gross_usd_used', 'UNVERIFIED')} "
              f"tier={args.tier or 'refresh'} allowed={allowed}: {reason}")
    return 0 if allowed else 2


if __name__ == "__main__":
    raise SystemExit(main())
