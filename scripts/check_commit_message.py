#!/usr/bin/env python3
"""Validate complete commit messages against docs/commit-message-policy.md."""
from __future__ import annotations
import argparse
import re
import sys
from pathlib import Path
SUBJECT_RE = re.compile(r"^(feat|fix|test|docs|refactor|perf|ci|build|chore|audit|quality)\(([a-z0-9]+(?:-[a-z0-9]+)*)\): ([a-z][^\r\n]*)$")
ISSUE_RE = re.compile(r"^Issue: #[1-9][0-9]*$")
def validate_subject(subject: str) -> list[str]:
    errors = []
    if not subject: errors.append("commit subject must not be empty")
    elif len(subject) > 100: errors.append("commit subject must be at most 100 characters")
    elif subject.endswith("."): errors.append("commit subject must not end with a period")
    elif not SUBJECT_RE.fullmatch(subject): errors.append("subject must match <type>(<lowercase-scope>): <lowercase summary>")
    return errors

def validate(message: str) -> list[str]:
    normalized = message.replace("\r\n", "\n")
    lines = normalized.split("\n")
    subject = lines[0].strip() if lines else ""
    errors = validate_subject(subject)
    if len(lines) < 3 or not lines[-1].strip():
        errors.append("message must end with an Issue: #N trailer after a blank line")
    else:
        if not ISSUE_RE.fullmatch(lines[-1].strip()): errors.append("final line must be exactly Issue: #N")
        if lines[-2].strip(): errors.append("Issue trailer must be separated from body by a blank line")
    if any(line.startswith("Issue:") for line in lines[1:-1]):
        errors.append("Issue trailer may appear only once, as the final line")
    if normalized.endswith("\n"): errors.append("message must not end with an extra newline")
    return errors
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--message")
    source.add_argument("--message-file", type=Path)
    source.add_argument("--subject", help="PR title or commit subject only")
    args = parser.parse_args()
    try:
        if args.subject is not None:
            errors = validate_subject(args.subject)
        else:
            message = args.message if args.message is not None else args.message_file.read_text(encoding="utf-8")
            errors = validate(message)
    except (OSError, UnicodeError) as exc:
        print(f"ERROR: cannot read commit message: {exc}", file=sys.stderr)
        return 2
    if errors:
        for error in errors: print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("OK: commit message")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
