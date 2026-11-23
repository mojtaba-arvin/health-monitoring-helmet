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

## Consequences

- tools/merge.sh is the sole merge path and must enforce the conditions above.
- Any change to the merge authority requires a new owner-approved ADR.
- The repository continues to distinguish agent-independent review from human approval.
