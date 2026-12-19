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


def walk_trixie_records(node: Any, path: tuple[str, ...] = ()):
    """Yield records below every Trixie release node in a CVE JSON entry."""
    if isinstance(node, dict):
        for key, value in node.items():
            if str(key).lower() == "trixie":
                yield from walk_records(value, path + ("trixie",))
            else:
                yield from walk_trixie_records(value, path + (str(key),))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk_trixie_records(value, path + (str(index),))


def walk_records(node: Any, path: tuple[str, ...]):
    if isinstance(node, dict):
        if "fixed_version" in node or "status" in node:
            yield path, node
        for key, value in node.items():
            if isinstance(value, (dict, list)):
                yield from walk_records(value, path + (str(key),))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk_records(value, path + (str(index),))


def fixed_versions_for_trixie(cve_entry: Any) -> list[str]:
    versions: set[str] = set()
    for _path, record in walk_trixie_records(cve_entry):
        fixed = record.get("fixed_version")
        status = str(record.get("status", "")).strip().lower().replace("_", "-")
        if not isinstance(fixed, (str, int, float)):
            continue
        version = str(fixed).strip()
        if not version or version in {"0", "-", "unfixed", "undetermined", "not-affected"}:
            continue
        if status in {"open", "vulnerable", "undetermined", "ignored"}:
            continue
        if status and status not in {"resolved", "fixed", "not-affected"}:
            continue
        versions.add(version)
    return sorted(versions)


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


def publish_new_fixes(repository: str, token: str, fixes: list[tuple[str, str]], run_url: str) -> int:
    known = existing_markers(repository, token)
    pending = [(cve, version) for cve, version in fixes
               if f"{MARKER_PREFIX}{cve}:{version} -->" not in known]
    if not pending:
        print("No newly assigned Debian Trixie fixed versions.")
        return 0
    lines = [
        "Debian Security Tracker has assigned fixed versions for the following CVEs in Trixie.",
        "",
        "| CVE | Fixed source-package version |",
        "| --- | --- |",
    ]
    lines.extend(f"| [{cve}](https://security-tracker.debian.org/tracker/{cve}) | {version} |"
                 for cve, version in pending)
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
    lines.extend(f"{MARKER_PREFIX}{cve}:{version} -->" for cve, version in pending)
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
        for cve, version in fixes:
            print(f"{cve}: {version}")
        return 0
    publish_new_fixes(repository, token, fixes, os.environ.get("GITHUB_RUN_URL", ""))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"Debian tracker monitor failed closed: {error}", file=sys.stderr)
        raise SystemExit(1)
