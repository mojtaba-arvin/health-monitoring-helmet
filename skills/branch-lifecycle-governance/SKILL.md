# Branch Lifecycle Governance Skill

## Purpose
Prevent branch proliferation and integration debt while preserving bounded parallel delivery. This skill is mandatory for every agent that creates, updates, merges, or cleans repository branches.

## Admission checklist (before creating a branch)
1. Read AGENTS.md, docs/spec/AGENT-ORCHESTRATION.md, the target Issue, and the task DAG.
2. Inventory remote branches and open PRs. Record branch name, head SHA, linked PR/Issue, owner, last commit/activity, active workflow references, and classification.
3. Admit work based on dependency readiness, exclusive path/interface ownership, available execution resources, and integration risk. There is no repository-wide or per-worker numerical branch/PR capacity limit; do not pause independent work merely because other branches or PRs are active.
4. Confirm the Issue is open, dependencies are satisfied, owned paths are exclusive, no duplicate PR/branch exists, and the acceptance outcome is explicit.
5. Fetch the latest main SHA before creating a branch. New branch format is exactly <type>/issue-<number> with no slug, where type is feat, fix, test, docs, refactor, perf, ci, build, chore, audit, or quality. Reuse that exact ref for the same Issue; never append a title, worker, timestamp, or retry suffix. Existing slug refs are accepted only when their exact full ref is in .orchestrator/legacy-branch-refs.json and must be migrated or retired; never create a new slug ref. Never create agent/* branches. Existing agent/* refs are legacy cleanup candidates, not an accepted naming format; never rename them silently.
6. Record base SHA, issue number, owner/worker, paths, dependencies, and expected integration window in the PR description or work ledger.

## Work while CI is pending
- CI waiting is not, by itself, a reason to stop admitting independent work.
- Continue tasks whose dependencies are satisfied and paths/interfaces are disjoint, subject to available execution resources and integration risk.
- Do not create speculative branches to reserve future work.
- Commit coherent checkpoints and open/update a Draft PR early enough that integration conflicts surface promptly.

## Integration cadence
- Reconcile each active branch against current main at least once per working day and before final CI.
- Target merge or explicit close within two working days. A branch blocked for more than one working day must stop accumulating commits and record its resume condition.
- Prefer small, independently mergeable vertical slices. Stacked PRs are allowed only with explicit native dependency edges and merge order.
- When CI passes, complete the authorized merge gate promptly; do not wait for unrelated tasks. Validate the exact PR head and base SHA. Never substitute stale or skipped checks.
- A new commit or changed base invalidates old exact-head evidence unless the repository exact-result reuse rule proves identical PR/head/base/check identity.

## Safe cleanup
- Retire legacy `agent/*` refs as a priority after inventory. First map each ref to its exact head SHA, Issue, PR history, changed paths, and workflow references. If the work is still needed, transfer it into the correct current Issue/PR or explicitly record the preserved checkpoint before deleting the legacy ref. An open Issue does not make an old branch active by itself; future work must start from current `main` on a standard Issue branch.
- Delete one ref at a time only after verifying the exact head SHA is unchanged, no open PR uses it, no workflow is queued/in progress on it, and any merge/supersession/abandonment decision is documented. Re-list branches after each deletion. Never bulk-delete.
- After merge, verify PR state is MERGED, record merge SHA, verify merge SHA is reachable from main, and require the post-merge Main Guard to succeed.
- The authorized merge gate must not pass `--delete-branch`, call a direct ref-delete API, or run `git push --delete`. The maintainer intentionally retains `delete_branch_on_merge=true`; GitHub's automatic deletion of merged PR heads is accepted and does not need a Gateway request.
- After merge, verify the merge SHA is reachable from `main` and Main Guard succeeds. If the merged head ref remains, retire it through the configured Gateway GH-005 operation with exact ref/head SHA and expected default-branch SHA, then verify ref absence. All independent, stale, and unmerged branch retirements use Gateway GH-005. Do not request an administrator to disable the setting.
- For closed-unmerged or superseded work, preserve the diff/evidence, close or retarget the PR deliberately, verify no other open PR/workflow references the branch, then delete one branch at a time.
- Never delete main, any open-PR head, active workflow head, release/recovery branch, or unclassified branch.
- Never force-push, reset, rewrite history, or bulk-delete. If classification is uncertain, retain the branch and open/update an Issue.

## Required reporting
For every task handoff report: Issue, branch, base SHA, head SHA, PR URL/state/draft, changed paths, exact-head CI state, merge SHA (if merged), branch cleanup outcome, and next action. Use NOT RUN/UNVERIFIED where appropriate.

## Success measures
- No numerical repository-wide or per-worker branch/PR ceiling is imposed.
- Every active branch maps to an appropriate open Issue and one PR or an explicitly documented pre-PR checkpoint.
- Median branch age target <= 2 working days; branches blocked > 1 day have a resume condition.
- Merged branches are deleted promptly after reachability verification; unknown branches are never bulk-deleted.