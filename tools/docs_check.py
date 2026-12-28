#!/usr/bin/env python3
"""Validate required engineering documents, component contracts, guard tests and local Markdown links."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {
    "AGENTS.md": (
        "# Agent contract",
        "## Current phase and permitted scope",
        "M0 foundation closeout",
        "M1–M5 require",
    ),
    "README.md": (
        "# سامانه ایمن‌نگر (Amin-Negar) — Occupational Safety Monitoring Platform",
        "## What is included today",
        "## Development",
        "## Safety, privacy, and evidence boundaries",
        "## Documentation map",
    ),
    "docs/STATUS.md": ("## Current truth", "## Milestones", "## Unverified / blocked"),
    "docs/spec/ENGINEERING.md": (
        "# Software Engineering Specification",
        "## 3. Twelve system components",
        "## 8. Telemetry protocol and channel contract",
        "## 11. Safety, hazard analysis, privacy, and security",
        "## 13. CI tiers and engineering automation",
        "## 15. Scientific evidence and publication integrity",
        "## 18. Agent execution contract and first-arrival checklist",
        "## 20. Change control for this specification",
    ),
    "docs/spec/ENGINEERING-CONTRACT.md": ("## 1. Purpose", "## 8. Safety"),
    "docs/spec/AGENT-READINESS.md": (
        "## 1. Authority",
        "## 2. Current phase boundary and authorized scope",
        "M0 foundation closeout",
        "M1–M5 require",
        "## 7. Definition of Done",
    ),
    "docs/spec/ACCEPTANCE.md": ("## Documentation and specification completeness", "## M0", "## M5"),
    "docs/spec/COVERAGE-MATRIX.md": ("## Canonical specification section coverage", "## Coverage rules"),
    "docs/spec/HUMAN-GATES.md": ("## Decision method", "## External prerequisites that remain real"),
    "docs/adr/0003-python-lockfile-policy.md": (
        "# ADR 0003: Python dependency lockfile policy during M0",
        "dependencies = []",
        "uv.lock",
    ),
    "tests/test_size_guard.py": (
        "class SizeGuardTests",
        "test_rejects_300_kib_tracked_blob",
        "test_accepts_blob_at_exact_200_kib_limit",
        "test_rejects_raw_recording_extension_under_size_limit",
    ),
    "tests/test_main_guard.py": (
        "class MainGuardTests",
        "test_accepts_linear_commit_linked_to_merged_pr_and_issue",
        "test_rejects_unassociated_direct_push",
        "test_rejects_associated_pr_without_issue_reference",
        "test_rejects_non_conventional_commit_subject",
        "test_rejects_non_linear_merge_commit",
        "test_rejects_rewritten_history",
    ),
    "tools/main_guard.py": (
        "def validate_main_range(",
        "no merged pull request into main",
        "This workflow detects violations after a main-branch change; it cannot prevent them.",
    ),
    ".github/workflows/main-guard.yml": (
        "pull-requests: read",
        "Detect main-branch policy violations",
        "python3 tools/main_guard.py",
    ),
    "tools/bootstrap_repo.py": (
        "Default is a read-only dry run",
        "REPOSITORY_SETTINGS",
        "bootstrap applied and verified",
        "Branch protection/rulesets",
    ),
    "tests/test_bootstrap_repo.py": (
        "class BootstrapRepoTests",
        "test_default_mode_is_dry_run_and_performs_no_mutation",
        "test_apply_creates_missing_resources_and_converges_settings",
        "test_apply_is_idempotent_after_first_success",
        "test_rejects_invalid_repository_name_before_calling_gh",
    ),
    "justfile": ("bootstrap repo=", "bootstrap-apply repo="),
    ".github/ISSUE_TEMPLATE/bug_report.yml": ("name: Engineering bug", "area:tools"),
    ".github/ISSUE_TEMPLATE/engineering_task.yml": ("name: Engineering task", "area:docs"),
    ".github/ISSUE_TEMPLATE/config.yml": ("blank_issues_enabled: false",),
    # The execution record changes state after an independent run; do not freeze its initial NOT RUN state.
    "docs/spec/ONBOARDING-TEST.md": (
        "# First-arrival onboarding test",
        "## Execution record",
        "Do not change this record to PASS based on a self-review",
    ),
}
REQUIRED_COMPONENT_DOCS = {
    "sim/README.md": ("# Simulator package", "not implemented", "implementation verification"),
    "eval/README.md": ("# Scientific evaluation package", "not implemented", "preregistered protocol"),
    "gateway/README.md": ("# Gateway package", "not implemented", "localhost"),
}
LINK_RE = re.compile(r"!??\[[^\]]*\]\((?:<([^>]+)>|([^\s)]+))(?:\s+[^)]*)?\)")


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)


def check_required_files(required: dict[str, tuple[str, ...]]) -> int:
    errors = 0
    for relative, markers in required.items():
        path = ROOT / relative
        if not path.is_file():
            fail(f"required document missing: {relative}")
            errors += 1
            continue
        content = path.read_text(encoding="utf-8")
        for marker in markers:
            if marker not in content:
                fail(f"{relative}: required section/marker missing: {marker}")
                errors += 1
    return errors


def check_markdown_links() -> tuple[int, int]:
    errors = 0
    markdown_files = sorted(ROOT.rglob("*.md"))
    for document in markdown_files:
        if any(part in {".git", ".venv", "target", "node_modules"} for part in document.parts):
            continue
        content = document.read_text(encoding="utf-8")
        for match in LINK_RE.finditer(content):
            target = match.group(1) or match.group(2) or ""
            parsed = urlsplit(target)
            if not target or parsed.scheme or parsed.netloc or target.startswith("#"):
                continue
            decoded = unquote(parsed.path)
            if not decoded:
                continue
            resolved = (document.parent / decoded).resolve()
            try:
                resolved.relative_to(ROOT.resolve())
            except ValueError:
                fail(f"{document.relative_to(ROOT)}: link escapes repository: {target}")
                errors += 1
                continue
            if not resolved.exists():
                fail(f"{document.relative_to(ROOT)}: broken local link: {target}")
                errors += 1
    return errors, len(markdown_files)


def check_canonical_plan_graph() -> int:
    """Fail documentation CI when the canonical task DAG is invalid."""
    plan = ROOT / "docs" / "plan" / "plan.yaml"
    validator = ROOT / "tools" / "task_graph.py"
    result = subprocess.run(
        [sys.executable, str(validator), str(plan)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        fail(f"canonical plan graph validation failed: {detail}")
        return 1
    print(result.stdout.strip())
    return 0

def main() -> int:
    errors = check_required_files(REQUIRED)
    errors += check_required_files(REQUIRED_COMPONENT_DOCS)
    errors += check_canonical_plan_graph()
    link_errors, markdown_count = check_markdown_links()
    errors += link_errors

    if errors:
        print(f"Documentation validation failed: {errors} error(s).")
        return 1
    required_count = len(REQUIRED) + len(REQUIRED_COMPONENT_DOCS)
    print(
        f"Documentation validation passed: {required_count} required documents, "
        f"component placeholders, guard tests, and local links in {markdown_count} Markdown files."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
