# Agent orchestration (M0–M5)

This file defines the execution protocol. Canonical requirements remain in ENGINEERING.md, ENGINEERING-CONTRACT.md, HUMAN-GATES.md, and CI-BUDGET-CONTROLS.md.

## Authority and scope

- The owner authorized M0–M5 planning and implementation; delegated merge authority is recorded in Issue #4 and ADR 0014.
- The agent owns research, implementation, tests, documentation, CI observation, and merge preparation.
- Only explicitly sensitive decisions remain human-gated. Approval is requested in ChatGPT, not through a peer reviewer.
- There is no independent reviewer role or peer-review workflow in this project.
- A task marked human-gated may be prepared by the agent, but its sensitive decision remains non-operative until the owner gives an explicit yes in ChatGPT and the exact-head attestation is recorded.
- Physical procurement/installation, participant data, physiological thresholds, security-sensitive external exposure, ethics, and scientific claims remain gated by their respective decision boundaries.

## Roles

- Controller: reads docs/plan/plan.yaml and live Issues/PRs, computes the ready set, owns CI slot admission and serialized merge sweep.
- Research/implementation agent: uses authoritative sources, records exact revisions and access dates, marks unknowns UNVERIFIED, writes tests first, implements and documents.
- Verifier: checks exact commit SHA, executes or observes the canonical verification command, reports exact results, and never claims tests it did not run.

## Ready set and path ownership

A task/objective is ready only when its own canonical-plan dependencies and native GitHub blockedBy issues are satisfied, its exact paths/interfaces are available, its parallel ownership is clear, and its proposed action is permitted. Evaluate readiness per objective, not as one all-or-nothing task or command state. A human-gated objective may be researched and prepared only where the plan and AGENTS.md permit it; the sensitive decision cannot be operationalized until approved. Future milestone tasks must depend transitively on their milestone ENTRY gate.

Paths are exclusive across concurrent tasks. Contracts/, proto/, evidence/protocols/, and other normative interfaces are serialization points; one task at a time, with an ADR before implementation. Re-seeding reconciles plan-managed labels and native dependency edges without removing operational labels such as ci-allow or CI-slot reservations.


## Objective-level execution and typed readiness

Workers and the controller MUST maintain a criterion/objective ledger for each task. A dependency, permission, human decision, path conflict, or failed check affects only the objective that actually consumes it.

- Use `PASS` only with evidence, `FAIL` only after an actual unsuccessful attempt, `WAITING_DEPENDENCY` for a named missing prerequisite/evidence key, `BLOCKED` for a hard human/safety/policy/permission/external gate, and `NOT-RUN` when no attempt occurred.
- A `WAITING_DEPENDENCY` or `BLOCKED` objective must name its exact plan dependency, evidence key, gate, affected paths, and resumable next action. Do not relabel a missing named prerequisite as a hard blocker.
- A blocked objective does not make the entire worker/task/session blocked. Continue every other objective whose dependencies, paths, interfaces, and permitted work are independently established. A session with runnable objectives remains in progress.
- Path ownership, `shared_write: false`, protected paths, and shared-interface changes are boundaries on writes to the conflicting slice, not automatic command-wide stops. Do not edit the shared slice without its assigned owner/coordination. Continue module-private work only when it is independently authorized by the canonical plan and does not depend on an unresolved interface.
- Do not bypass any canonical dependency, milestone ENTRY/GATE, sequential subtask, or approval. For human-gated work, preparation-only research/design/tests are permitted only within the target contract's explicit scope. Normative decisions, operationalization, procurement, participant activity, signing/timestamping, T4 execution, and publication remain gated.
- Publish `cmd_<id>_implementation_ready` when the worker's owned implementation is complete or reconciled against current main with criterion-level tests/evidence. Identify any remaining shared-integration slice.
- Publish `cmd_<id>_integration_ready` only after all required shared migrations/contracts/wiring are merged on current main and compatibility evidence is recorded, or evidence proves no shared integration is required.
- Legacy `cmd_<id>_acceptance_ready` is an alias for integration readiness only. It is not implementation-only readiness, independent QA, feature acceptance, or milestone completion.
- Independent QA, when a project explicitly defines it, is a separate downstream verification result. It is not a prerequisite to implementation readiness or integration readiness unless a task-specific authoritative requirement explicitly says otherwise. No peer-review role is introduced by this rule.
- Keep task Issues open while required objectives remain incomplete. A partial checkpoint is useful progress, not a failed run. Never close an Issue or claim acceptance from a marker alone.

For this project, these semantics do not waive M0–M5 milestone gates, ADR approvals, privacy/retention, data rights, ethics/consent, hardware availability, T4 prerequisites, or scientific-claim controls. Numeric physiological/fall thresholds remain UNSET and disabled.

## Verification and merge lifecycle

The worker/controller writes acceptance tests first, implements on a task branch, and opens a PR linked to its Issue. The trusted supervisor validates the remote branch SHA and checked-out HEAD, executes `just check` in a fresh detached worktree, captures the real exit code and output, and stores SHA-256-digested evidence. Exact-head `ci-pr` repeats the canonical check; docs-only changes use `ci-docs` and retain their SHA-bound supervisor evidence. Worker claims alone are never sufficient.

The sole authorized merge path is `tools/merge.sh`. It requires:
- An open, non-draft PR targeting main, linked to an open task Issue.
- Exact-head successful required CI and supervisor T0 evidence.
- Closed task dependencies and native blockers.
- A valid delegated owner attestation only when the linked Issue is explicitly human-gated.
- A squash merge and branch deletion after all checks pass.

No peer-review runner, second GitHub identity, reviewer comment, or independent-review label is required. The peer-review runner has been removed; do not recreate or configure a reviewer command. The orchestrator sweep invokes the canonical merge gate directly after exact-head CI passes.

## CI slots and evidence

- normal: at most two T1 slots (ci-slot-1 and ci-slot-2).
- lean: one T1 slot (ci-slot-1).
- frozen: zero new T1 slots unless ci-allow; then ci-slot-1 only.
- unverified: zero new T1 slots.
- Draft PRs do not run T1. Docs-only PRs use ci-docs and do not reserve a T1 slot; CI_MODE still applies.
- Branch concurrency cancels stale revisions on the same PR. Slot concurrency serializes jobs sharing each persistent slot label.
- Every experiment directly depends on a protocol task. T4 requires human-approved data rights and ethics, signed protocol, OpenTimestamps proof, versioned manifest, and dedicated evidence workflow. Raw human data never enters Git, Actions artifacts, or Releases.
- Simulation is implementation verification, never physiological validation.

This GitHub connector session cannot run a local worktree or shell command. Hosted CI is the verification authority; local commands are reported as NOT RUN unless actually executed in an available runner.
