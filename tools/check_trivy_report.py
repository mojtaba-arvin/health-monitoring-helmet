#!/usr/bin/env python3
"""Enforce the repository's container vulnerability acceptance policy."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ISSUE_URL = re.compile(r"^https://github\.com/mojtaba-arvin/health-monitoring-helmet/issues/[1-9][0-9]*$")


def validate_report(
    report: dict[str, Any],
    exception_document: dict[str, Any],
    *,
    today: date | None = None,
) -> list[str]:
    today = today or date.today()
    if not isinstance(report, dict) or not isinstance(report.get("Results", []), list):
        return ["Trivy report must contain a Results array"]
    if exception_document.get("schema_version") != 1:
        return ["vulnerability exception document schema_version must equal 1"]
    entries = exception_document.get("exceptions")
    if not isinstance(entries, list):
        return ["vulnerability exceptions must be a list"]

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

    findings: list[tuple[str, str, str, str]] = []
    for result in report.get("Results", []):
        if not isinstance(result, dict):
            continue
        target = str(result.get("Target", "unknown target"))
        vulnerabilities = result.get("Vulnerabilities") or []
        if not isinstance(vulnerabilities, list):
            errors.append(f"{target}: Vulnerabilities must be an array or null")
            continue
        for vulnerability in vulnerabilities:
            if not isinstance(vulnerability, dict):
                continue
            severity = str(vulnerability.get("Severity", "")).upper()
            if severity not in {"HIGH", "CRITICAL"}:
                continue
            vulnerability_id = str(vulnerability.get("VulnerabilityID", "UNKNOWN"))
            package = str(vulnerability.get("PkgName", "UNKNOWN"))
            fixed_version = str(vulnerability.get("FixedVersion") or "").strip()
            findings.append((severity, vulnerability_id, package, fixed_version))
            key = (vulnerability_id, package)
            if severity == "CRITICAL":
                errors.append(f"{target}: CRITICAL {vulnerability_id} in {package} is release-blocking")
                continue
            if fixed_version:
                errors.append(
                    f"{target}: HIGH {vulnerability_id} in {package} has a fix ({fixed_version}); update the dependency"
                )
                continue
            exception = exceptions.get(key)
            if exception is None:
                errors.append(
                    f"{target}: unfixed HIGH {vulnerability_id} in {package} requires a time-bounded issue-backed exception"
                )
                continue
            try:
                expiry = date.fromisoformat(str(exception.get("expires_on", "")))
            except ValueError:
                errors.append(f"{target}: exception for {vulnerability_id}/{package} has an invalid expires_on date")
                continue
            if expiry < today or expiry > today + timedelta(days=30):
                errors.append(
                    f"{target}: exception for {vulnerability_id}/{package} must expire within 30 days and not be expired"
                )
            if str(exception.get("severity", "")).upper() != "HIGH":
                errors.append(f"{target}: only HIGH findings may receive a temporary exception")
            if not ISSUE_URL.fullmatch(str(exception.get("issue", ""))):
                errors.append(f"{target}: exception for {vulnerability_id}/{package} needs a repository issue URL")
            if len(str(exception.get("rationale", "")).strip()) < 20:
                errors.append(f"{target}: exception for {vulnerability_id}/{package} needs a rationale of at least 20 characters")

    unused = set(exceptions) - {(finding[1], finding[2]) for finding in findings}
    for vulnerability_id, package in sorted(unused):
        errors.append(f"unused vulnerability exception: {vulnerability_id}/{package}")
    if not errors:
        print(f"Accepted {len(findings)} HIGH/CRITICAL finding(s); temporary exceptions are time-bounded.")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--exceptions",
        type=Path,
        default=Path("security/vulnerability-exceptions.json"),
    )
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        exceptions = json.loads(args.exceptions.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read Trivy report or vulnerability exceptions: {exc}", file=sys.stderr)
        return 2
    errors = validate_report(report, exceptions)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
