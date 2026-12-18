# Branch naming policy

New task branches MUST use:

    <type>/issue-<number>-<slug>

Allowed types: feat, fix, test, docs, refactor, perf, ci, build, chore, audit, quality.

The reserved atomic Issue execution ref is exactly `work/issue-<positive-number>-execution`. This is the only permitted `work/` form; arbitrary `work/` slugs remain invalid. It is the canonical claim branch required by `.agents/skills/branch-lifecycle/SKILL.md`.

The issue number is a positive decimal integer. The slug uses lowercase ASCII letters and digits separated by single hyphens. No empty segments, uppercase characters, underscores, spaces, or extra path components are allowed. agent/* is prohibited. main is the protected default branch, not a task branch.

Validate with: python3 scripts/check_branch_name.py chore/issue-741-restore-validators

This validator governs newly created task branches. It does not rename historical refs; legacy refs are handled under skills/branch-lifecycle-governance/SKILL.md.
