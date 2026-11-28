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


## Objective-level scheduling, ownership, and readiness

The controller MUST compute readiness per objective from its own plan dependencies, native `blockedBy` edges, evidence prerequisites, authorization, exact path/interface ownership, and permitted action. Maintain a criterion-level ledger with one current disposition per objective as defined in `AGENT-READINESS.md`: `PASS`, `FAIL`, `WAITING_DEPENDENCY`, `BLOCKED`, or `NOT-RUN`. Record evidence and attempt identity; do not infer a disposition from the parent task or worker summary.

- A dependency wait or hard gate applies only to objectives that consume it. Continue every independently authorized, dependency-satisfied objective with available paths/interfaces. A worker/session with runnable objectives remains active; report the blocked/waiting objectives and their exact resume conditions without stopping unrelated work.
- A `WAITING_DEPENDENCY` record names the unsatisfied plan dependency/evidence key, affected objective, and event needed to resume. A `BLOCKED` record names the hard human/safety/policy/permission/resource gate, prohibited action, affected paths, and allowed preparation/escalation. Never use `BLOCKED` merely because an ordinary dependency is incomplete.
- Path ownership remains exclusive. A collision, `shared_write: false`, protected path, or normative shared interface blocks writes only to the overlapping slice. Do not write that slice without its assigned owner/coordination; continue disjoint module-private objectives only when their dependencies and interfaces are independently satisfied. Independence does not authorize parallel edits to shared paths or bypass an ADR.
- Preserve canonical DAG ordering, transitive milestone ENTRY/GATE dependencies, and sequential subtasks. A blocker on one branch of the DAG must not suppress a separate ready branch, but no dependent objective may start early and no gate may be skipped.
- Preparation on human-gated objectives is limited to the explicit scope in `AGENTS.md` and the governing plan. Normative decisions, operationalization, procurement, participant activity, protocol signing/timestamping, T4 execution, and publication remain prohibited until their existing approvals and prerequisites pass.
- `implementation_ready` is an implementation checkpoint, not a statement that shared integration, independent QA, feature acceptance, or milestone completion has passed. It requires the command's owned implementation objectives to pass with criterion-level evidence and reconciliation against current `main`; list any outstanding shared-integration slice.
- `integration_ready` is published only after all required shared changes are merged on current `main` and compatibility evidence is recorded, or evidence demonstrates no shared integration is required. The legacy `acceptance_ready` marker means `integration_ready` only.
- Independent QA (if explicitly defined) remains a separate downstream outcome and is not silently folded into either readiness marker. Feature acceptance and project/milestone completion retain their own criteria and gates. A partial checkpoint never closes an Issue or establishes acceptance.

None of these scheduling rules changes M0–M5, safety, human, hardware, ethics, privacy, data-rights, T4, ADR, or scientific approval requirements. Numeric physiological/fall thresholds remain UNSET and disabled.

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
