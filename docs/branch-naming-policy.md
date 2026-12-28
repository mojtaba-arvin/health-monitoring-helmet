# Branch naming policy

New task branches MUST use the deterministic form:

    <type>/issue-<positive-number>

Allowed types: feat, fix, test, docs, refactor, perf, ci, build, chore, audit, quality.

Do not append a title, slug, worker name, timestamp, retry number, or other variable suffix. The Issue number is the stable identity; choose the type once from the Issue's work category and reuse the exact same ref for all work on that Issue. This prevents different agents or retries from inventing multiple refs for the same task.

Dependabot is a separate, bot-managed automation namespace and is not a task-branch exception. Automation branches may use `dependabot/<ecosystem>/<safe-path>` only for ecosystems configured in `.github/dependabot.yml` (`cargo`, `docker`, `pip`, and `github-actions`). Dependabot's generated GitHub Actions ref segment is `github_actions` (underscore), so that exact ref token is accepted as an alias for the configured `github-actions` ecosystem. Every path segment must be non-empty lowercase ASCII and contain only letters, digits, dots, underscores, and hyphens; empty segments, traversal segments, whitespace, and uppercase characters are rejected. Human agents must never create or reuse this namespace for task work.

The reserved atomic Issue execution ref is exactly `work/issue-<positive-number>-execution`. This is the only permitted `work/` form; arbitrary `work/` refs remain invalid.

Legacy slug refs are accepted only when the complete ref appears in `.orchestrator/legacy-branch-refs.json`. This is a temporary migration allowlist for already-active work, not permission to create new slug branches. Remove each entry when its branch is migrated or retired.

The issue number is a positive decimal integer. Human task-branch types and names use lowercase ASCII; no empty segments, uppercase characters, underscores, spaces, or extra path components are allowed. Dependabot refs follow the separate safe-segment rule above, which permits underscores in generated paths. `agent/*` is prohibited. `main` is the protected default branch, not a task branch.

Validate with: `python3 scripts/check_branch_name.py chore/issue-741`.
