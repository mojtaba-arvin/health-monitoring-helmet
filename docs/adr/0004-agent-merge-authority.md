# ADR 0004: Owner-authorized agent merge authority

- Status: Accepted by explicit owner instruction
- Date: 2026-11-23
- Decision owner: Repository owner
- Scope: Repository engineering changes with human_gate=false

## Context

The canonical engineering specification §21.6 says an agent must not merge its own change. The Master Orchestration Command explicitly grants the orchestrator merge authority for tasks with human_gate=no and directs it to merge its own PRs after all gates pass. These instructions conflict and must not be reconciled silently.

## Decision

The owner explicitly authorizes the orchestrator to merge its own PRs only when all of the following are true:
- the task has human_gate=false and its Issue has no blocked-human or human-gate label;
- the PR is linked to the task Issue and targets main;
- the exact current head SHA has passing T1 checks;
- safety-relevant PRs carry the agent-independent-review label and a separate reviewer comment beginning with the exact prefix review: agent-independent-review;
- the change is squash-merged serially through tools/merge.sh.

This authorization does not permit fabricated approval, bypassing human gates, skipping independent review for safety-relevant paths, or merging with stale/pending/failed checks. Human-gated work remains owner-only.

## Private Free-repository enforcement fallback

The repository is intentionally private and is hosted under a GitHub Free personal account. Server-side classic branch protection / Rulesets are not available under the verified current entitlement. Repository visibility must not be changed to public merely to obtain those controls.

Until the repository is moved to an eligible paid plan or organization:
- The orchestrator's tools/merge.sh is the only authorized merge path. It fails closed unless the PR is open, targets main, is mergeable, has current SHA-bound supervisor T0 evidence, has successful exact-head CI jobs, satisfies Issue/dependency/human-gate checks, and can be squash-merged.
- Auto-merge remains disabled. Direct gh pr merge, web-UI merge, and direct pushes are prohibited by repository operating procedure.
- The main-guard workflow runs on every push to main and fails on rewritten history, non-linear commits, non-Conventional subjects, commits without an associated merged PR, or missing Issue references. This is detective and post-push, not preventive.
- A main-guard failure is an incident: stop further merges, inspect the exact pushed commits, preserve evidence, and repair with a reviewed follow-up PR. Do not automatically reset or revert main because that could destroy valid concurrent work.

This is the strongest enforceable repository-level fallback available without server-side protection. It reduces accidental bypasses but cannot technically prevent a repository administrator or token with write access from pushing directly to main.

## Consequences

- tools/merge.sh is the sole authorized merge path and must enforce the conditions above.
- main-guard is a post-push detective control, not a claim of branch protection.
- Any change to merge authority or the private-repository enforcement model requires an owner-approved ADR.
- The repository continues to distinguish agent-independent review from human approval.
