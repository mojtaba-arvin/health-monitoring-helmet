# Branch Lifecycle Governance Skill

## Purpose
Prevent branch proliferation and integration debt while preserving bounded parallel delivery. This skill is mandatory for every agent that creates, updates, merges, or cleans repository branches.

## Admission checklist (before creating a branch)
1. Read AGENTS.md, docs/spec/AGENT-ORCHESTRATION.md, the target Issue, and the task DAG.
2. Inventory remote branches and open PRs. Record branch name, head SHA, linked PR/Issue, owner, last commit/activity, active workflow references, and classification.
3. Enforce the repository-wide cap: no more than five active task branches/PRs, counting Draft PRs. One worker owns one active task branch. Existing work above the cap is grandfathered; pause new feature admission until the active set falls to five or fewer. Do not treat untracked branches as free capacity.
4. Confirm the Issue is open, dependencies are satisfied, owned paths are exclusive, no duplicate PR/branch exists, and the acceptance outcome is explicit.
5. Fetch the latest main SHA and create exactly one branch for the Issue. New branch format: <type>/issue-<number>-<slug>, where type is feat, fix, test, docs, refactor, perf, ci, build, chore, audit, or quality. Never create agent/* branches. Existing agent/* refs are legacy cleanup candidates, not an accepted naming format; never rename them silently.
6. Record base SHA, issue number, owner/worker, paths, dependencies, and expected integration window in the PR description or work ledger.

## Work while CI is pending
- CI waiting is not a reason to create more branches.
- Continue only tasks whose dependencies are satisfied and paths/interfaces are disjoint, while staying below the global cap.
- Keep one active task per worker. Do not create speculative branches to reserve future work.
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
- After merge, verify PR state is MERGED, record merge SHA, and verify merge SHA is reachable from main. Only then delete the merged head branch if it belongs to this repository and is not referenced by an active workflow/recovery process.
- For closed-unmerged or superseded work, preserve the diff/evidence, close or retarget the PR deliberately, verify no other open PR/workflow references the branch, then delete one branch at a time.
- Never delete main, any open-PR head, active workflow head, release/recovery branch, or unclassified branch.
- Never force-push, reset, rewrite history, or bulk-delete. If classification is uncertain, retain the branch and open/update an Issue.

## Required reporting
For every task handoff report: Issue, branch, base SHA, head SHA, PR URL/state/draft, changed paths, exact-head CI state, merge SHA (if merged), branch cleanup outcome, and next action. Use NOT RUN/UNVERIFIED where appropriate.

## Success measures
- Active branches/PRs never exceed five after the grandfathered cleanup period.
- One worker does not own multiple active task branches.
- Every active branch maps to exactly one open Issue and one PR or an explicitly documented pre-PR checkpoint.
- Median branch age target <= 2 working days; branches blocked > 1 day have a resume condition.
- Merged branches are deleted promptly after reachability verification; unknown branches are never bulk-deleted.