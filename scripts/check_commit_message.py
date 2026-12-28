#!/usr/bin/env python3
"""Validate complete commit messages against docs/commit-message-policy.md."""
from __future__ import annotations
import argparse
import re
import sys
import subprocess
from pathlib import Path
SUBJECT_RE = re.compile(r"^(feat|fix|test|docs|refactor|perf|ci|build|chore|audit|quality|style)\(([a-z0-9]+(?:-[a-z0-9]+)*)\): ([a-z][^\r\n]*)$")
ISSUE_RE = re.compile(r"^Issue: #[1-9][0-9]*$")
GATEWAY_BOT_EMAIL = "365439602+mojtaba-repository-automation[bot]@users.noreply.github.com"
GATEWAY_BRANCH_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]*$")
DEPENDABOT_BOT_EMAIL = "49699333+dependabot[bot]@users.noreply.github.com"
DEPENDABOT_SIGNOFF = "Signed-off-by: dependabot[bot] <support@github.com>"
DEPENDABOT_SUBJECT_RE = re.compile(
    r"^chore\([a-z0-9]+(?:-[a-z0-9]+)*\): bump [a-z0-9][a-z0-9._/-]*"
    r"(?: from [a-z0-9.+_-]+ to [a-z0-9.+_-]+)?$"
)
DEPENDENCY_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]*$")
DEPENDENCY_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+_-]*$")


def _is_git_ancestor(candidate_sha: str, descendant_sha: str) -> bool:
    """Fail closed unless Git proves candidate_sha is an ancestor of descendant_sha."""
    try:
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", candidate_sha, descendant_sha],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0


def _current_main_sha() -> str | None:
    """Fetch and return the live main SHA; fail closed when it cannot be resolved."""
    try:
        fetch = subprocess.run(
            [
                "git",
                "fetch",
                "--no-tags",
                "origin",
                "refs/heads/main:refs/remotes/origin/main",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if fetch.returncode != 0:
            return None
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "refs/remotes/origin/main"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    sha = result.stdout.strip()
    return sha if re.fullmatch(r"[0-9a-f]{40}", sha) else None


def is_gateway_merge_commit(
    author_email: str,
    parent_shas: list[str],
    base_sha: str,
    *,
    main_sha: str,
    is_ancestor=None,
) -> bool:
    """Accept only the Gateway bot's two-parent merge whose second parent is on live main."""
    if (
        author_email != GATEWAY_BOT_EMAIL
        or len(parent_shas) != 2
        or not re.fullmatch(r"[0-9a-f]{40}", base_sha)
        or not re.fullmatch(r"[0-9a-f]{40}", main_sha)
        or not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in parent_shas)
    ):
        return False
    if is_ancestor is None:
        return False
    try:
        return bool(
            is_ancestor(base_sha, main_sha)
            and is_ancestor(parent_shas[1], main_sha)
        )
    except Exception:
        return False



def _is_git_ancestor(candidate_sha: str, descendant_sha: str) -> bool:
    """Fail closed unless Git proves candidate_sha is an ancestor of descendant_sha."""
    try:
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", candidate_sha, descendant_sha],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0


def _current_main_sha() -> str | None:
    """Fetch and return the live main SHA; fail closed when it cannot be resolved."""
    try:
        fetch = subprocess.run(
            [
                "git",
                "fetch",
                "--no-tags",
                "origin",
                "refs/heads/main:refs/remotes/origin/main",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if fetch.returncode != 0:
            return None
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "refs/remotes/origin/main"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    sha = result.stdout.strip()
    return sha if re.fullmatch(r"[0-9a-f]{40}", sha) else None


def gateway_merge_failure_reason(
    author_email: str,
    parent_shas: list[str],
    base_sha: str,
    *,
    main_sha: str,
    is_ancestor=None,
) -> str | None:
    """Return a fail-closed explanation when Gateway merge metadata is not valid."""
    if author_email != GATEWAY_BOT_EMAIL:
        return "author email is not the allowlisted Gateway App identity"
    if len(parent_shas) != 2:
        return f"expected exactly two parents; found {len(parent_shas)}"
    if not re.fullmatch(r"[0-9a-f]{40}", base_sha):
        return "captured PR base SHA is not a full lowercase commit SHA"
    if not re.fullmatch(r"[0-9a-f]{40}", main_sha):
        return "main snapshot SHA is not a full lowercase commit SHA"
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in parent_shas):
        return "one or more parent SHAs are not full lowercase commit SHAs"
    if is_ancestor is None:
        return "Git ancestry verifier is unavailable"
    try:
        if not is_ancestor(base_sha, main_sha):
            return "captured PR base is not an ancestor of the validated main snapshot"
        if not is_ancestor(parent_shas[1], main_sha):
            return "second parent is not an ancestor of the validated main snapshot"
    except Exception as exc:
        return f"Git ancestry verification raised {type(exc).__name__}"
    return None


def is_gateway_merge_commit(
    author_email: str,
    parent_shas: list[str],
    base_sha: str,
    *,
    main_sha: str,
    is_ancestor=None,
) -> bool:
    """Accept only the Gateway bot's two-parent merge whose second parent is on live main."""
    return gateway_merge_failure_reason(
        author_email,
        parent_shas,
        base_sha,
        main_sha=main_sha,
        is_ancestor=is_ancestor,
    ) is None



def _is_git_ancestor(candidate_sha: str, descendant_sha: str) -> bool:
    """Fail closed unless Git proves candidate_sha is an ancestor of descendant_sha."""
    try:
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", candidate_sha, descendant_sha],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0


def _current_main_sha() -> str | None:
    """Fetch and return the live main SHA; fail closed when it cannot be resolved."""
    try:
        fetch = subprocess.run(
            [
                "git",
                "fetch",
                "--no-tags",
                "origin",
                "refs/heads/main:refs/remotes/origin/main",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if fetch.returncode != 0:
            return None
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "refs/remotes/origin/main"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    sha = result.stdout.strip()
    return sha if re.fullmatch(r"[0-9a-f]{40}", sha) else None


def gateway_merge_failure_reason(
    author_email: str,
    parent_shas: list[str],
    base_sha: str,
    *,
    main_sha: str,
    is_ancestor=None,
) -> str | None:
    """Return a fail-closed explanation when Gateway merge metadata is not valid."""
    if author_email != GATEWAY_BOT_EMAIL:
        return "author email is not the allowlisted Gateway App identity"
    if len(parent_shas) != 2:
        return f"expected exactly two parents; found {len(parent_shas)}"
    if not re.fullmatch(r"[0-9a-f]{40}", base_sha):
        return "captured PR base SHA is not a full lowercase commit SHA"
    if not re.fullmatch(r"[0-9a-f]{40}", main_sha):
        return "main snapshot SHA is not a full lowercase commit SHA"
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in parent_shas):
        return "one or more parent SHAs are not full lowercase commit SHAs"
    if is_ancestor is None:
        return "Git ancestry verifier is unavailable"
    try:
        if not is_ancestor(base_sha, main_sha):
            return "captured PR base is not an ancestor of the validated main snapshot"
        if not is_ancestor(parent_shas[1], main_sha):
            return "second parent is not an ancestor of the validated main snapshot"
    except Exception as exc:
        return f"Git ancestry verification raised {type(exc).__name__}"
    return None


def is_gateway_merge_commit(
    author_email: str,
    parent_shas: list[str],
    base_sha: str,
    *,
    main_sha: str,
    is_ancestor=None,
) -> bool:
    """Accept only the Gateway bot's two-parent merge whose second parent is on live main."""
    return gateway_merge_failure_reason(
        author_email,
        parent_shas,
        base_sha,
        main_sha=main_sha,
        is_ancestor=is_ancestor,
    ) is None

def validate_subject(subject: str) -> list[str]:
    errors = []
    if not subject: errors.append("commit subject must not be empty")
    elif len(subject) > 100: errors.append("commit subject must be at most 100 characters")
    elif subject.endswith("."): errors.append("commit subject must not end with a period")
    elif not SUBJECT_RE.fullmatch(subject): errors.append("subject must match <type>(<lowercase-scope>): <lowercase summary>")
    return errors

def validate_dependabot_commit(author_email: str, message: str) -> list[str]:
    """Accept only genuine Dependabot commits with structured update metadata and sign-off."""
    errors: list[str] = []
    if author_email != DEPENDABOT_BOT_EMAIL:
        errors.append("Dependabot exception requires the exact allowlisted bot author email")
    normalized = message.replace("\r\n", "\n")
    if normalized.endswith("\n"):
        errors.append("message must not end with an extra newline")
    lines = normalized.split("\n")
    subject = lines[0].strip() if lines else ""
    errors.extend(validate_subject(subject))
    if not DEPENDABOT_SUBJECT_RE.fullmatch(subject):
        errors.append("Dependabot subject must match chore(<scope>): bump <dependency> [from <version> to <version>]")
    if not lines or lines[-1] != DEPENDABOT_SIGNOFF:
        errors.append("Dependabot commit must end with the exact bot sign-off")
    if any(line.startswith("Issue:") for line in lines[1:]):
        errors.append("Dependabot exception must not contain an Issue trailer")
    if lines.count("updated-dependencies:") != 1:
        errors.append("Dependabot commit must contain exactly one updated-dependencies block")
        return errors
    start = lines.index("updated-dependencies:") + 1
    try:
        end = lines.index("...", start)
    except ValueError:
        errors.append("Dependabot updated-dependencies block must end with '...'")
        return errors
    records = 0
    index = start
    while index < end:
        line = lines[index]
        if not line.startswith("- dependency-name: "):
            errors.append("Dependabot metadata contains an unexpected record line")
            index += 1
            continue
        name = line.removeprefix("- dependency-name: ")
        if not DEPENDENCY_NAME_RE.fullmatch(name):
            errors.append("Dependabot dependency-name is malformed")
        if index + 1 >= end or not lines[index + 1].startswith("  dependency-version: "):
            errors.append("each Dependabot dependency-name must have a dependency-version")
            index += 1
            continue
        version = lines[index + 1].removeprefix("  dependency-version: ")
        if not DEPENDENCY_VERSION_RE.fullmatch(version):
            errors.append("Dependabot dependency-version is malformed")
        records += 1
        index += 2
        while index < end and lines[index].startswith("  "):
            index += 1
    if records == 0:
        errors.append("Dependabot metadata must contain at least one dependency record")
    if end + 1 >= len(lines) or lines[end + 1] != "":
        errors.append("Dependabot metadata block must be separated from its sign-off by a blank line")
    return errors




def validate(
    message: str,
    *,
    allow_gateway_merge: bool = False,
    expected_branch: str | None = None,
) -> list[str]:
    normalized = message.replace("\r\n", "\n")
    if allow_gateway_merge:
        if expected_branch is None or not GATEWAY_BRANCH_RE.fullmatch(expected_branch):
            return ["expected branch must be a validated lowercase PR head ref"]
        expected = f"Merge branch 'main' into {expected_branch}"
        if normalized != expected:
            return ["Gateway merge message must exactly match the approved main-into-PR-head format"]
        return []

    lines = normalized.split("\n")
    subject = lines[0].strip() if lines else ""
    errors = validate_subject(subject)
    if len(lines) < 3 or not lines[-1].strip():
        errors.append("message must end with an Issue: #N trailer after a blank line")
    else:
        if not ISSUE_RE.fullmatch(lines[-1].strip()):
            errors.append("final line must be exactly Issue: #N")
        if lines[-2].strip():
            errors.append("Issue trailer must be separated from body by a blank line")
    if any(line.startswith("Issue:") for line in lines[1:-1]):
        errors.append("Issue trailer may appear only once, as the final line")
    if normalized.endswith("\n"):
        errors.append("message must not end with an extra newline")
    return errors

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--is-gateway-merge", action="store_true")
    parser.add_argument("--allow-dependabot-commit", action="store_true")
    parser.add_argument("--author-email")
    parser.add_argument("--parent-shas")
    parser.add_argument("--base-sha")
    parser.add_argument("--main-sha", help="Current main SHA; fetched from origin/main when omitted")
    parser.add_argument("--allow-gateway-merge", action="store_true")
    parser.add_argument("--expected-branch")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--message")
    source.add_argument("--message-file", type=Path)
    source.add_argument("--subject", help="PR title or commit subject only")
    args = parser.parse_args()

    if args.allow_dependabot_commit:
        if (
            args.author_email is None
            or (args.message is None and args.message_file is None)
            or args.is_gateway_merge
            or args.subject is not None
            or args.parent_shas is not None
            or args.base_sha is not None
            or args.main_sha is not None
            or args.allow_gateway_merge
            or args.expected_branch is not None
        ):
            parser.error("--allow-dependabot-commit requires --author-email and a complete --message or --message-file")
        try:
            message = args.message if args.message is not None else args.message_file.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(f"ERROR: cannot read Dependabot commit message: {exc}", file=sys.stderr)
            return 2
        errors = validate_dependabot_commit(args.author_email, message)
        if errors:
            for error in errors:
                print(f"ERROR: {error}", file=sys.stderr)
            return 1
        print("OK: approved Dependabot commit metadata")
        return 0

    if args.is_gateway_merge:
        if (
            args.author_email is None
            or args.parent_shas is None
            or args.base_sha is None
            or args.message is not None
            or args.message_file is not None
            or args.subject is not None
            or args.allow_gateway_merge
            or args.expected_branch is not None
        ):
            parser.error("--is-gateway-merge requires --author-email, --parent-shas, and --base-sha; --main-sha is optional")
        parent_shas = [sha for sha in args.parent_shas.split(",") if sha]
        if args.author_email != GATEWAY_BOT_EMAIL or len(parent_shas) != 2:
            print("ERROR: commit is not an approved two-parent Gateway merge", file=sys.stderr)
            return 1
        main_sha = args.main_sha or _current_main_sha()
        if main_sha is None:
            print("ERROR: unable to resolve current main SHA", file=sys.stderr)
            return 1
        if is_gateway_merge_commit(
            args.author_email,
            parent_shas,
            args.base_sha,
            main_sha=main_sha,
            is_ancestor=_is_git_ancestor,
        ):
            print("OK: approved Gateway merge metadata")
            return 0
        reason = gateway_merge_failure_reason(
            args.author_email,
            parent_shas,
            args.base_sha,
            main_sha=main_sha,
            is_ancestor=_is_git_ancestor,
        )
        print(f"ERROR: commit is not an approved two-parent Gateway merge: {reason}", file=sys.stderr)
        return 1

    if args.main_sha is not None:
        parser.error("--main-sha is only valid with --is-gateway-merge")

    if args.allow_gateway_merge and args.expected_branch is None:
        parser.error("--allow-gateway-merge requires --expected-branch")
    if args.expected_branch is not None and not args.allow_gateway_merge:
        parser.error("--expected-branch requires --allow-gateway-merge")
    if args.allow_gateway_merge and args.subject is not None:
        parser.error("--allow-gateway-merge cannot validate a subject-only input")
    if args.message is None and args.message_file is None and args.subject is None:
        parser.error("one of --message, --message-file, or --subject is required")

    try:
        if args.subject is not None:
            errors = validate_subject(args.subject)
        else:
            message = args.message if args.message is not None else args.message_file.read_text(encoding="utf-8")
            errors = validate(
                message,
                allow_gateway_merge=args.allow_gateway_merge,
                expected_branch=args.expected_branch,
            )
    except (OSError, UnicodeError) as exc:
        print(f"ERROR: cannot read commit message: {exc}", file=sys.stderr)
        return 2
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("OK: commit message")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
