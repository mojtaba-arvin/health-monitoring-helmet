# Plan execution entry point

This file is the short entry point for the machine-readable plan in plan.yaml. Normative engineering, safety, human-gate, and detailed CI rules remain in docs/spec/ENGINEERING.md, HUMAN-GATES.md, AGENT-ORCHESTRATION.md, and CI-BUDGET-CONTROLS.md.

- Plan graph: six milestone epics, stable task IDs, owned paths, acceptance checks, evidence requirements, human gates, research flags, parallel groups, and native GitHub dependency edges.
- Ready set: all plan and native blockedBy dependencies closed; paths disjoint from in-progress work; parallel_group available; area not blocked-human. Human-gated research tasks may produce proposal-only PRs, never merge; operational human-gated tasks remain parked.
- Future milestone tasks must depend transitively on their milestone ENTRY gate, and each ENTRY gate depends on the previous milestone exit gate.
- Seed: the main-branch `seed-plan` workflow runs the idempotent seeder after the bootstrap plan is merged. It reconciles marker Issues, plan-owned labels, parent/sub-issue relationships, and native blocked-by edges; it does not create duplicates. It closes only tasks explicitly marked with a merged completion PR, after verifying the PR's merge SHA; M0-PLAN closes only after the complete seed and dependency reconciliation succeeds. The workflow then runs M0-BOOTSTRAP and M0-ENTRY gates; Blind Onboarding remains open. It closes only tasks explicitly marked with a merged completion PR, after verifying the PR's merge SHA; M0-PLAN closes only after the complete seed and dependency reconciliation succeeds.
- Work: each worker uses an isolated git worktree and agent/<issue>-<slug>, writes acceptance tests first, runs just check, pushes once, and opens a draft PR closing the Issue.
- Slots: normal=2, lean=1, frozen=0 unless ci-allow (one slot), unverified=0. Draft PRs do not run T1. Docs-only PRs use ci-docs and do not reserve T1 slots.
- Safety review: tools/review_runtime.py requires HELMET_REVIEW_COMMAND, a distinct reviewer identity, a reproduced test, exact-head report, and a non-author review comment before merge for safety-sensitive changes.
- Gate: `just gate <TASK-ID>` runs the named pathless milestone acceptance suite and closes that gate Issue only after all dependencies are closed and tests pass. It cannot close human-gated tasks.
- Sweep: only tools/merge.sh may merge; it verifies green exact-head checks, current T0 evidence, closed native blockers, research ADR merge, human gates, and independent safety review, then squash-merges serially and deletes the branch.
- Billing: no project-specific billing integration or budget enforcement exists or will be built. CI_MODE is admission policy only; never report it as usage measurement.
- Evidence: sanitized, allow-listed derived bundles are published as GitHub Release assets with source SHA, manifest, classification, and hashes. Release assets are not immutable backups. Publication implementation belongs to the later evidence workflow, not M0 closeout.
- Human-gated research proposals remain parked until a dedicated M1-APPROVAL task implements a durable owner approval marker tied to the exact PR head, task ID, and ADR. Never merge such proposals by merely removing blocker labels. The author/worker cannot self-approve.
- Human stop: if no non-human work remains, write STATE: AWAITING-HUMAN with exact Issue numbers and stop.

Execution boundary: the external worker adapter requires HELMET_AGENT_COMMAND and a local/cloud worktree runner. The current ChatGPT GitHub connector cannot execute gh, just check, or spawn that process; code presence and a draft PR are not evidence of autonomous execution.
