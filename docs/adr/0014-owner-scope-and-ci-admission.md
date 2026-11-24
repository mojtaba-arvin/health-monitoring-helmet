# ADR 0014: Owner-authorized execution scope and T1 CI admission

- Status: Accepted by explicit owner instruction on 2026-11-24
- Owner authorization record: Issue #4 comment dated 2026-11-24
- Supersedes: ADR 0001 only for execution scope and T1 concurrency policy
- Does not supersede: safety, privacy, ethics, hardware, protocol, or scientific human gates

## Context

ADR 0001 limited the initial implementation to M0 scaffolding and one active Ubuntu CI job. The owner subsequently issued the MASTER ORCHESTRATION COMMAND authorizing the M0-to-M5 execution plan and specifying a two-slot T1 admission policy. The authorization is recorded on the existing M0 tracking issue; this ADR records the resulting repository policy without changing the original historical decision.

## Decision

1. M0 through M5 may be planned and implemented autonomously, but every milestone entry/exit dependency and every human gate remains mandatory. Authorization is not approval of sensor models, MCU, protocol parameters, alert thresholds, data licences, privacy/retention, ethics, or final paper claims.
2. Normal CI mode admits at most two T1 jobs, reserved by persistent ci-slot-1 and ci-slot-2 PR labels. Lean mode admits only ci-slot-1. Frozen mode admits no new T1 work unless the PR has ci-allow, and then only through ci-slot-1. Unverified mode admits no new T1 work.
3. .orchestrator/ci_slots.json declares the slot labels and normal maximum. The orchestrator reconciles stale reservations when CI_MODE tightens. Active jobs are allowed to finish; no new slot is admitted until they release capacity.
4. ci-pr uses branch-level concurrency with cancel-in-progress true to cancel stale revisions on the same PR branch, plus a distinct job-level concurrency group for each global slot. In lean/frozen modes, slot 2 is not admitted.
5. Docs-only PRs use the lightweight documentation workflow and do not reserve a T1 slot. That workflow still respects CI_MODE; frozen mode requires ci-allow.
6. A human-gated research task may produce a clearly marked proposal (for example AWAITING-HUMAN) and a blocked-human PR. Such a PR is never merged by the orchestrator. Human-gated operational tasks without a research deliverable remain parked.
7. tools/merge.sh remains the only merge path. It requires green checks, current-head T0 evidence, closed native issue blockers, no human-gate label, and an independent review record for safety-relevant paths.
8. The first plan/orchestration bootstrap may consolidate the plan graph, seeder, orchestration, CI/budget/evidence/merge controls, and governance synchronization in one initial PR because these controls and the task issue graph do not yet exist on main. This is a one-time sequencing deviation, not a new PR convention. The bootstrap remains Draft until exact T0/T1 gates pass; after the graph is seeded, each implementation PR must be task-scoped and satisfy native dependency edges. The bootstrap must not mark human-gated tasks complete.
9. Budget-guard code depends on the billing research ADR, not on owner account configuration. It may be implemented and merged fail-closed; M0-BUDGET-OWNER separately gates activation using verified account scope, monthly cap, billing access, and CI_MODE write permission.

## Consequences

- The former one-active-T1 policy in ADR 0001 is superseded by the two-slot policy above; its other foundation and scope decisions remain intact.
- This ADR does not assume a 2,000-minute GitHub Free allowance. Billing usage, account scope, monthly cap, and permission to update vars.CI_MODE remain unverified until the owner completes M0-BUDGET-OWNER and the authenticated budget check succeeds. Missing owner inputs keep CI_MODE unverified and admit no T1 work.
- T2/T3/T4 remain closed unless their tier budget gate passes. T4 additionally requires the dedicated evidence workflow and a signed, timestamped protocol.
- The GitHub connector used during plan authoring cannot execute gh, local just check, or configured HELMET_AGENT_COMMAND / HELMET_REVIEW_COMMAND processes; code and tests in a PR are not claimed as locally executed.

## Sources

- Owner MASTER ORCHESTRATION COMMAND, recorded in Issue #4 on 2026-11-24
- GitHub Actions concurrency: https://docs.github.com/en/actions/using-jobs/using-concurrency (accessed 2026-11-24)
- GitHub Actions variables: https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-variables (accessed 2026-11-24)
- GitHub pull_request event: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request (accessed 2026-11-24)
- GitHub CLI issue edit: https://cli.github.com/manual/gh_issue_edit (accessed 2026-11-24)
