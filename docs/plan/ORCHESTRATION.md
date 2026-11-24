# Plan execution entry point

This file is the short entry point for the machine-readable plan in plan.yaml. Normative engineering, safety, human-gate, and detailed CI rules remain in docs/spec/ENGINEERING.md, HUMAN-GATES.md, AGENT-ORCHESTRATION.md, and CI-BUDGET-CONTROLS.md; do not duplicate those documents here.

- Plan graph: six milestone epics (M0–M5), stable task IDs, owned paths, acceptance checks, evidence requirements, human gates, research flags, parallel groups, and native GitHub dependency edges.
- Ready set: all plan and native blockedBy dependencies closed; paths disjoint from in-progress work; parallel_group available; area not blocked-human. Human-gated research tasks may produce proposal-only PRs, never merge; operational human-gated tasks remain parked.
- Future milestone tasks must depend transitively on their milestone ENTRY gate, and each ENTRY gate depends on the previous milestone exit gate.
- Seed: just plan reconciles existing marker Issues, plan-owned labels, parent/sub-issue relationships, and native blocked-by edges; it does not create duplicates.
- Work: each worker uses an isolated git worktree and agent/<issue>-<slug>, writes acceptance tests first, runs just check, pushes once, and opens a draft PR closing the Issue.
- Slots: normal=2, lean=1, frozen=0 unless ci-allow (one slot), unverified=0. Draft PRs do not run T1. Docs-only PRs use ci-docs and do not reserve T1 slots.
- Safety review: tools/review_runtime.py requires HELMET_REVIEW_COMMAND, a distinct reviewer identity, a reproduced test, exact-head report, and a non-author review comment before merge.
- Sweep: only tools/merge.sh may merge; it verifies green exact-head checks, current T0 evidence, closed native blockers, research ADR merge, human gates, and independent safety review, then squash-merges serially and deletes the branch.
- Budget: just budget measures actual Actions usage or a conservative repository fallback and fails closed; no fixed 2,000-minute entitlement is assumed.
- Human stop: if no non-human work remains, write STATE: AWAITING-HUMAN with exact Issue numbers and stop.

Execution boundary: the external worker adapter requires HELMET_AGENT_COMMAND and a local/cloud worktree runner. The current ChatGPT GitHub connector cannot execute gh, just check, or spawn that process; code presence and a draft PR are not evidence of autonomous execution.
