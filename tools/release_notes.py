#!/usr/bin/env python3
"""Generate privacy-filtered release notes from Conventional Commits."""
from __future__ import annotations

import argparse
from collections import defaultdict
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPOSITORY_URL = "https://github.com/mojtaba-arvin/health-monitoring-helmet"
CONVENTIONAL = re.compile(
    r"^(?P<type>[a-z]+)(?:\\((?P<scope>[^()\\r\\n]+)\\))?(?P<breaking>!)?:\\s+(?P<summary>.+)$"
)
PR_REFERENCE = re.compile(r"\\(#([1-9][0-9]*)\\)")
ISSUE_REFERENCE = re.compile(
    r"(?im)(?:^|\\b)(?:issue|issues|closes|closed|fixes|fixed|resolves|resolved|refs?)"
    r"\\s*:\\s*#([1-9][0-9]*)\\b|\\b(?:closes|fixes|resolves)\\s+#([1-9][0-9]*)\\b"
)
SECRET_PATTERNS = (
    re.compile(r"\\bgithub_pat_[A-Za-z0-9_]{20,}\\b"),
    re.compile(r"\\bgh[pousr]_[A-Za-z0-9]{20,}\\b"),
    re.compile(r"\\bAKIA[0-9A-Z]{16}\\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?i)\\b(?:password|api[_ -]?key|access[_ -]?token)\\s*[:=]\\s*[^\\s]{12,}"),
)
PERSONAL_PATTERNS = (
    re.compile(r"(?i)\\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\\.[A-Z]{2,}\\b"),
    re.compile(r"(?<!\\w)\\+?\\d(?:[\\s().-]*\\d){9,}(?!\\w)"),
)
SENSITIVE_PATH_PARTS = {
    "private",
    "secrets",
    "credentials",
    "personal",
    "participant-data",
    "health-data",
    "raw-health",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks"}
TYPE_LABELS = {
    "feat": "Features",
    "fix": "Fixes",
    "perf": "Performance",
    "refactor": "Refactoring",
    "docs": "Documentation",
    "test": "Tests",
    "build": "Build",
    "ci": "CI",
    "chore": "Maintenance",
    "revert": "Reverts",
}


class ReleaseNotesError(ValueError):
    """Raised when a requested source range or repository metadata is invalid."""


def _git(root: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ReleaseNotesError("git history could not be read for the requested range") from exc
    return result.stdout


def _resolve_ref(root: Path, ref: str) -> str:
    if not ref or ref.startswith("-") or any(char.isspace() for char in ref):
        raise ReleaseNotesError("source refs must be non-empty Git revision names")
    return _git(root, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()


def _is_sensitive_path(path: str) -> bool:
    normalized = path.replace("\\\\", "/").lower()
    parts = normalized.split("/")
    if any(part in SENSITIVE_PATH_PARTS for part in parts):
        return True
    name = parts[-1] if parts else ""
    return name == ".env" or name.startswith(".env.") or Path(name).suffix in SENSITIVE_SUFFIXES


def _contains_sensitive_data(value: str) -> bool:
    return any(pattern.search(value) for pattern in (*SECRET_PATTERNS, *PERSONAL_PATTERNS))


def _commit_records(root: Path, base_sha: str, head_sha: str) -> list[dict[str, Any]]:
    raw = _git(
        root,
        "log",
        "--reverse",
        "--no-merges",
        "--format=%H%x1f%s",
        "--name-only",
        f"{base_sha}..{head_sha}",
    )
    records: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in raw.splitlines():
        if "\\x1f" in line:
            if current is not None:
                records.append(current)
            commit_sha, subject = line.split("\\x1f", 1)
            current = {"sha": commit_sha, "subject": subject, "paths": []}
        elif line.strip() and current is not None:
            current["paths"].append(line.strip())
    if current is not None:
        records.append(current)
    for record in records:
        record["body"] = _git(root, "show", "-s", "--format=%B", record["sha"])
    return records


def _safe_scope(scope: str | None) -> str:
    if not scope:
        return "general"
    cleaned = re.sub(r"[^A-Za-z0-9_. /-]+", "", scope).strip(" ./")
    return cleaned or "general"


def _linked_references(message: str, repository_url: str) -> list[str]:
    refs: list[str] = []
    for match in PR_REFERENCE.finditer(message):
        number = match.group(1)
        link = f"[PR #{number}]({repository_url}/pull/{number})"
        if link not in refs:
            refs.append(link)
    for match in ISSUE_REFERENCE.finditer(message):
        number = match.group(1) or match.group(2)
        if number:
            link = f"[Issue #{number}]({repository_url}/issues/{number})"
            if link not in refs:
                refs.append(link)
    return refs


def generate_release_notes(
    root: Path,
    version: str,
    base_ref: str,
    head_ref: str = "HEAD",
    repository_url: str = DEFAULT_REPOSITORY_URL,
) -> str:
    """Build Markdown notes for one Git range without exposing sensitive commit data."""
    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+-]{0,63}", version):
        raise ReleaseNotesError("version must be a short non-empty release identifier")
    if not re.fullmatch(r"https://github\\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository_url):
        raise ReleaseNotesError("repository URL must be an HTTPS GitHub repository URL")
    base_sha = _resolve_ref(root, base_ref)
    head_sha = _resolve_ref(root, head_ref)
    records = _commit_records(root, base_sha, head_sha)
    grouped: dict[str, dict[str, list[tuple[str, list[str]]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for record in records:
        subject = str(record["subject"])
        body = str(record["body"])
        paths = record["paths"]
        if any(_is_sensitive_path(path) for path in paths):
            continue
        if _contains_sensitive_data(subject + "\\n" + body):
            continue
        match = CONVENTIONAL.fullmatch(subject)
        if match is None:
            continue
        commit_type = match.group("type")
        scope = _safe_scope(match.group("scope"))
        summary = match.group("summary").strip()
        if not summary:
            continue
        refs = _linked_references(subject + "\\n" + body, repository_url)
        if match.group("breaking"):
            summary = "BREAKING: " + summary
        grouped[scope][commit_type].append((summary, refs))

    lines = [
        f"# Release notes — {version}",
        "",
        f"Source range: {base_sha[:12]}..{head_sha[:12]}",
        "",
    ]
    if not grouped:
        lines.append("No privacy-safe Conventional Commits were found in this range.")
        return "\\n".join(lines).rstrip() + "\\n"
    for scope in sorted(grouped):
        lines.extend((f"## {scope}", ""))
        for commit_type in sorted(grouped[scope], key=lambda item: (TYPE_LABELS.get(item, item), item)):
            label = TYPE_LABELS.get(commit_type, commit_type.title())
            lines.extend((f"### {label}", ""))
            for summary, refs in grouped[scope][commit_type]:
                suffix = f" ({', '.join(refs)})" if refs else ""
                lines.append(f"- {summary}{suffix}")
            lines.append("")
    return "\\n".join(lines).rstrip() + "\\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="release version or candidate identifier")
    parser.add_argument("--from", dest="base_ref", required=True, help="exclusive starting Git ref")
    parser.add_argument("--to", dest="head_ref", default="HEAD", help="inclusive ending Git ref")
    parser.add_argument("--repository-url", default=DEFAULT_REPOSITORY_URL)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, help="write notes to this path instead of stdout")
    args = parser.parse_args(argv)
    try:
        notes = generate_release_notes(
            args.root, args.version, args.base_ref, args.head_ref, args.repository_url
        )
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(notes, encoding="utf-8")
        else:
            sys.stdout.write(notes)
    except (OSError, ReleaseNotesError) as exc:
        print(f"release notes error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
