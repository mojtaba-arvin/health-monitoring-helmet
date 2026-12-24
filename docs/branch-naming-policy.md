# Branch naming policy

New task branches MUST use the deterministic form:

    <type>/issue-<positive-number>

Allowed types: feat, fix, test, docs, refactor, perf, ci, build, chore, audit, quality.

Do not append a title, slug, worker name, timestamp, retry number, or other variable suffix. The Issue number is the stable identity; choose the type once from the Issue's work category and reuse the exact same ref for all work on that Issue. This prevents different agents or retries from inventing multiple refs for the same task.

The reserved atomic Issue execution ref is exactly `work/issue-<positive-number>-execution`. This is the only permitted `work/` form; arbitrary `work/` refs remain invalid.

Legacy slug refs are accepted only when the complete ref appears in `.orchestrator/legacy-branch-refs.json`. This is a temporary migration allowlist for already-active work, not permission to create new slug branches. Remove each entry when its branch is migrated or retired.

The issue number is a positive decimal integer. Types and names use lowercase ASCII. No empty segments, uppercase characters, underscores, spaces, or extra path components are allowed. `agent/*` is prohibited. `main` is the protected default branch, not a task branch.

Validate with: `python3 scripts/check_branch_name.py chore/issue-741`.
