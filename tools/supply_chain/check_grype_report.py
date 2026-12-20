#!/usr/bin/env python3
"""Enforce exact, time-bounded vulnerability exceptions on Grype JSON reports."""
from __future__ import annotations
import argparse, json, re, sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any
ISSUE_URL = re.compile(r"^https://github\.com/mojtaba-arvin/health-monitoring-helmet/issues/[1-9][0-9]*$")


def validate_report(report: dict[str, Any], exception_document: dict[str, Any], *, today: date | None = None) -> list[str]:
    today = today or date.today()
    if not isinstance(report, dict) or not isinstance(report.get("matches"), list): return ["Grype report must contain a matches array"]
    if exception_document.get("schema_version") != 1: return ["Grype exception document schema_version must equal 1"]
    entries = exception_document.get("exceptions")
    if not isinstance(entries, list): return ["Grype exceptions must be a list"]
    exceptions: dict[tuple[str, str], dict[str, Any]] = {}
    errors: list[str] = []
    for index, item in enumerate(entries):
        if not isinstance(item, dict):
            errors.append(f"exception[{index}] must be an object")
            continue
        key = (str(item.get("vulnerability_id", "")), str(item.get("package", "")))
        if not all(key) or key in exceptions:
            errors.append(f"exception[{index}] has a missing or duplicate vulnerability/package key")
            continue
        exceptions[key] = item
    findings: set[tuple[str, str]] = set()
    count = 0
    for match in report["matches"]:
        if not isinstance(match, dict):
            errors.append("Grype match must be an object")
            continue
        vulnerability, artifact = match.get("vulnerability") or {}, match.get("artifact") or {}
        if not isinstance(vulnerability, dict) or not isinstance(artifact, dict):
            errors.append("Grype match must contain vulnerability and artifact objects")
            continue
        severity = str(vulnerability.get("severity", "")).upper()
        if severity not in {"HIGH", "CRITICAL"}: continue
        count += 1
        vuln_id, package = str(vulnerability.get("id", "UNKNOWN")), str(artifact.get("name", "UNKNOWN"))
        key = (vuln_id, package); findings.add(key)
        fix = vulnerability.get("fix") or {}
        versions = fix.get("versions") if isinstance(fix, dict) else []
        fixed = [str(v) for v in (versions or []) if str(v).strip()]
        if severity == "CRITICAL":
            errors.append(f"CRITICAL {vuln_id} in {package} is release-blocking")
            continue
        if fixed:
            errors.append(f"HIGH {vuln_id} in {package} has a fix ({', '.join(fixed)}); update the dependency")
            continue
        exception = exceptions.get(key)
        if exception is None:
            errors.append(f"unfixed HIGH {vuln_id} in {package} requires a time-bounded issue-backed exception")
            continue
        try: expiry = date.fromisoformat(str(exception.get("expires_on", "")))
        except ValueError:
            errors.append(f"exception for {vuln_id}/{package} has an invalid expires_on date")
            continue
        if expiry < today or expiry > today + timedelta(days=30): errors.append(f"exception for {vuln_id}/{package} must expire within 30 days and not be expired")
        if str(exception.get("severity", "")).upper() != "HIGH": errors.append(f"only HIGH findings may receive a temporary exception: {vuln_id}/{package}")
        if not ISSUE_URL.fullmatch(str(exception.get("issue", ""))): errors.append(f"exception for {vuln_id}/{package} needs a repository issue URL")
        if len(str(exception.get("rationale", "")).strip()) < 20: errors.append(f"exception for {vuln_id}/{package} needs a rationale of at least 20 characters")
    for key in sorted(set(exceptions) - findings): errors.append(f"unused Grype vulnerability exception: {key[0]}/{key[1]}")
    if not errors: print(f"Accepted {count} HIGH/CRITICAL Grype finding(s); temporary exceptions are time-bounded.")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--exceptions", type=Path, required=True)
    args = parser.parse_args()
    try: report, exceptions = json.loads(args.report.read_text(encoding="utf-8")), json.loads(args.exceptions.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read Grype report or exception document: {exc}", file=sys.stderr)
        return 2
    errors = validate_report(report, exceptions)
    if errors:
        for error in errors: print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__": raise SystemExit(main())
