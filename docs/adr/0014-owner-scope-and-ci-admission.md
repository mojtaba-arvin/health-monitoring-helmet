> **Historical decision:** This ADR records the operating policy in force when accepted. Its owner-attestation, human-gate, blocked-human, and per-task `ci-allow` exception clauses are superseded by [ADR 0017](0017-evidence-based-agent-decisions.md). Historical records are retained for auditability; ADR 0017 is normative for current execution.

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
7. tools/merge.sh remains the only merge path. It requires green exact-head CI, current-head T0 evidence, closed native issue blockers, and a delegated owner attestation only when the task is explicitly human-gated. No peer review is required.
8. The first plan/orchestration bootstrap may consolidate the plan graph, seeder, orchestration, CI admission/evidence/merge controls, and governance synchronization in one initial PR because these controls and the task issue graph do not yet exist on main. This is a one-time sequencing deviation, not a new PR convention. The bootstrap remains Draft until exact T0/T1 gates pass; after the graph is seeded, each implementation PR must be task-scoped and satisfy native dependency edges. The bootstrap must not mark human-gated tasks complete.
9. The owner explicitly rejected project-specific billing integration, usage metering, monthly caps, and automated budget enforcement on 2026-11-24. CI_MODE remains a manually managed admission-policy variable only; it is not a billing measurement. ADR 0013 records this superseding decision.

## Consequences

- The former one-active-T1 policy in ADR 0001 is superseded by the two-slot policy above; its other foundation and scope decisions remain intact.
- No project-specific billing integration, monthly cap, usage meter, or billing-token workflow will be built. CI_MODE is an admission-policy input, not a usage measurement; missing or invalid CI_MODE admits no new T1 work.
- T2/T3 require explicit manual invocation and CI_MODE admission. T4 additionally requires human-approved data rights and ethics, the dedicated evidence workflow, and a signed, timestamped protocol.
- The GitHub connector used during plan authoring cannot execute local gh or just check commands; code and tests in a PR are not claimed as locally executed. The peer-review runner has been removed; no reviewer command is configured.

## Sources

- Owner MASTER ORCHESTRATION COMMAND, recorded in Issue #4 on 2026-11-24
- GitHub Actions concurrency: https://docs.github.com/en/actions/using-jobs/using-concurrency (accessed 2026-11-24)
- GitHub Actions variables: https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-variables (accessed 2026-11-24)
- GitHub pull_request event: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request (accessed 2026-11-24)
- GitHub CLI issue edit: https://cli.github.com/manual/gh_issue_edit (accessed 2026-11-24)
