#!/usr/bin/env python3
"""Notify issue #792 when Debian Trixie assigns fixed versions to tracked CVEs.

The Debian JSON export is explicitly not a stable public API. This consumer is
fail-closed: missing CVEs, unknown shapes, or fetch failures never imply a fix.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

TRACKER_URL = "https://security-tracker.debian.org/tracker/data/json"
ISSUE_NUMBER = 792
MARKER_PREFIX = "<!-- debian-trixie-fix-monitor:"


def request_json(url: str, token: str | None = None, payload: dict | None = None) -> Any:
    headers = {"Accept": "application/json", "User-Agent": "health-monitoring-helmet-debian-tracker/1.0"}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=45) as response:
        return json.loads(response.read().decode("utf-8"))


def fixed_version_for_release(release: Any) -> str | None:
    if not isinstance(release, dict):
        raise ValueError("Debian tracker Trixie release entry is not an object")
    status = str(release.get("status", "")).strip().lower()
    fixed = release.get("fixed_version")
    if status != "resolved" or not isinstance(fixed, str):
        return None
    version = fixed.strip()
    if not version or version == "0":
        return None
    return version


def find_new_fixes(tracker: dict, cves: list[str]) -> list[tuple[str, str, str]]:
    # Debian's documented JSON schema is source-package -> CVE -> vulnerability.
    # It is not CVE -> vulnerability. Keep this explicit and fail closed.
    if not isinstance(tracker, dict):
        raise ValueError("Debian tracker JSON root is not an object")
    fixes: list[tuple[str, str, str]] = []
    for cve in cves:
        matches = [
            (source_package, vulnerabilities[cve])
            for source_package, vulnerabilities in tracker.items()
            if isinstance(vulnerabilities, dict) and cve in vulnerabilities
        ]
        if not matches:
            raise ValueError(f"Debian tracker feed omitted tracked CVE {cve}; refusing to infer a fix")
        for source_package, entry in matches:
            if not isinstance(entry, dict) or not isinstance(entry.get("releases"), dict):
                raise ValueError(f"Unexpected Debian tracker schema for {source_package}/{cve}")
            releases = entry["releases"]
            if "trixie" not in releases:
                raise ValueError(f"Debian tracker entry for {source_package}/{cve} has no Trixie release data")
            version = fixed_version_for_release(releases["trixie"])
            if version:
                fixes.append((cve, source_package, version))
    return sorted(set(fixes))

def load_tracked_cves(exceptions_path: Path) -> list[str]:
    document = json.loads(exceptions_path.read_text(encoding="utf-8"))
    if document.get("schema_version") != 1 or not isinstance(document.get("exceptions"), list):
        raise ValueError("Unsupported vulnerability-exceptions.json schema")
    cves = sorted({
        item["vulnerability_id"]
        for item in document["exceptions"]
        if isinstance(item, dict)
        and item.get("issue", "").rstrip("/").endswith(f"/issues/{ISSUE_NUMBER}")
        and isinstance(item.get("vulnerability_id"), str)
        and item["vulnerability_id"].startswith("CVE-")
    })
    if not cves:
        raise ValueError("No CVEs linked to issue #792 were found in the exception policy")
    return cves


def find_new_fixes(tracker: dict, cves: list[str]) -> list[tuple[str, str]]:
    if not isinstance(tracker, dict):
        raise ValueError("Debian tracker JSON root is not an object")
    missing = [cve for cve in cves if cve not in tracker]
    if missing:
        raise ValueError("Debian tracker feed omitted tracked CVEs; refusing to infer fixes: " + ", ".join(missing))
    fixes: list[tuple[str, str]] = []
    for cve in cves:
        entry = tracker[cve]
        if not isinstance(entry, dict):
            raise ValueError(f"Unexpected Debian tracker entry for {cve}")
        if not list(walk_trixie_records(entry)):
            raise ValueError(f"Debian tracker entry for {cve} has no Trixie release data")
        versions = fixed_versions_for_trixie(entry)
        fixes.extend((cve, version) for version in versions)
    return fixes


def existing_markers(repository: str, token: str) -> set[str]:
    url = f"https://api.github.com/repos/{repository}/issues/{ISSUE_NUMBER}/comments?per_page=100"
    markers: set[str] = set()
    for page in range(1, 11):
        comments = request_json(url + f"&page={page}", token=token)
        if not isinstance(comments, list):
            raise ValueError("GitHub issue comments response is not a list")
        for comment in comments:
            body = comment.get("body", "") if isinstance(comment, dict) else ""
            for line in body.splitlines():
                if line.startswith(MARKER_PREFIX):
                    markers.add(line.strip())
        if len(comments) < 100:
            return markers
    raise RuntimeError("Issue #792 has more than 1,000 comments; refusing unsafe deduplication")


def publish_new_fixes(repository: str, token: str, fixes: list[tuple[str, str, str]], run_url: str) -> int:
    known = existing_markers(repository, token)
    pending = [(cve, source, version) for cve, source, version in fixes
               if f"{MARKER_PREFIX}{cve}:{source}:{version} -->" not in known]
    if not pending:
        print("No newly assigned Debian Trixie fixed versions.")
        return 0
    lines = [
        "Debian Security Tracker has assigned fixed versions for the following CVEs in Trixie.",
        "",
        "| CVE | Debian source package | Fixed version |",
        "| --- | --- | --- |",
    ]
    lines.extend(f"| [{cve}](https://security-tracker.debian.org/tracker/{cve}) | {source} | {version} |"
                 for cve, source, version in pending)
    lines += [
        "",
        "This is a tracker signal, not proof that the rebuilt container consumes the fixed package. "
        "Update/rebuild the image, run the existing Trivy policy and smoke checks, and remove only "
        "the matching exception entries after the image is verified.",
        "",
        f"Tracker feed: {TRACKER_URL}",
        f"Automation run: {run_url or 'manual/local run'}",
        "",
    ]
    lines.extend(f"{MARKER_PREFIX}{cve}:{source}:{version} -->" for cve, source, version in pending)
    url = f"https://api.github.com/repos/{repository}/issues/{ISSUE_NUMBER}/comments"
    request_json(url, token=token, payload={"body": "\n".join(lines)})
    print(f"Posted {len(pending)} newly assigned fixed-version signal(s) to issue #{ISSUE_NUMBER}.")
    return len(pending)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    exceptions_path = root / "security" / "vulnerability-exceptions.json"
    cves = load_tracked_cves(exceptions_path)
    tracker = request_json(TRACKER_URL)
    fixes = find_new_fixes(tracker, cves)
    print(f"Checked {len(cves)} tracked CVEs against Debian Trixie.")
    if not fixes:
        print("No fixed Trixie versions are currently assigned.")
        return 0
    token = os.environ.get("GITHUB_TOKEN")
    repository = os.environ.get("GITHUB_REPOSITORY")
    if not token or not repository:
        for cve, source, version in fixes:
            print(f"{cve} ({source}): {version}")
        return 0
    publish_new_fixes(repository, token, fixes, os.environ.get("GITHUB_RUN_URL", ""))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"Debian tracker monitor failed closed: {error}", file=sys.stderr)
        raise SystemExit(1)
