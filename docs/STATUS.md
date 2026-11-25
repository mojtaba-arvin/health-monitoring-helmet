# Project status

Last updated: 2026-11-25  
Canonical source: docs/spec/ENGINEERING.md  
Owner authorization: M0–M5 planning and implementation, recorded in Issue #4 and ADR 0014. This does not waive sequential milestone entry/exit gates, exact-head owner decisions, or independent review.

## Verified repository baseline

- Repository remains private.
- Owner live readback confirmed the private repository and the M0 bootstrap settings recorded in Issue #4; current settings must still be read from GitHub, not inferred from this historical note.
- Historical bootstrap snapshot (superseded): STATE: HOSTED-MERGE-ACTIVE; PLAN-SEEDED; DEPENDENCIES-RECONCILED; M0-FOUNDATION-GATES-CLOSED; BLIND-ONBOARDING-PENDING.
- Main HEAD at start of this work: `d4935af5d71f483454f77b7d875ba9c63b64114f`.
- Historical pre-closeout state: M0-ONBOARDING (#48) is OPEN / NOT RUN; this was superseded when independent Blind Onboarding evidence was completed and PR #99 merged.
- M0 is complete: PR #99 merged; independent Blind Onboarding evidence is recorded; Issues #48, #51, and #4 are closed.
- The plan contains 6 milestone epics and 46 tasks. M1–M5 work remains governed by milestone entry/exit dependencies.
- M1-ENTRY (#52) is open and depends on the closed M0-CLOSEOUT task (#51). Its acceptance check is `test_m1_entry_gate_check`; it must pass in the hosted test suite before #52 is closed.
- M1-APPROVAL (#53) is the active engineering task to implement agent-owned preparation and exact-head delegated approval.

## Durable owner decisions

- CI budget enforcement, private backup/restore, pre-product safety review, and acceptance reconciliation are not M0 exit gates.
- No project-specific billing integration, usage meter, spend cap, or automated budget guard.
- Sanitized derived evidence belongs in allow-listed GitHub Release assets with source SHA, manifest, classification, and checksums. Release assets are not immutable backups.
- Independent safety review remains mandatory for future safety-sensitive changes; the author cannot self-approve.
- Blind Onboarding must be run by a genuinely independent clean agent session. Self-review is not evidence.
- `tools/merge.sh` remains the sole authorized merge path. Never merge directly through the GitHub merge API.

## Human decision policy

A human gate means human decision only. The agent owns research, official-source verification, option comparison, proposal preparation, tests, implementation preparation, and merge preparation. After presenting the complete decision packet in ChatGPT, the agent asks one explicit yes/no question. A positive answer is recorded as a delegated attestation bound to the exact task, Issue, PR, scope, and head SHA. Silence is not approval. No sensor, MCU, protocol, physiological algorithm, alert threshold, privacy policy, ethics approval, hardware procurement, participant experiment, or scientific claim is approved by this policy change.

All gated tasks may receive preparation-only work after their normal dependencies close. Preparation-only workers may draft implementation and documents within declared paths, but cannot write generated experiment runs, evidence indexes/claims, or final results. They must not execute experiments, collect data, procure hardware, sign/timestamp protocols, or publish claims. Until the approval implementation is merged, current main-branch runtime behavior remains unchanged and fail-closed.

## Milestones

| Milestone | State | Boundary |
|---|---|---|
| M0 | COMPLETE | Independent onboarding and closeout passed and merged |
| M1 | ENTRY PENDING | #52 must pass its acceptance check; #53 implements the approval protocol |
| M2 | NOT STARTED | Requires M1 exit |
| M3 | NOT STARTED | Requires M2 exit |
| M4 | NOT STARTED | Requires M3 exit and physical hardware verification |
| M5 | NOT STARTED | Requires M4 exit, data rights, ethics, and preregistration |

No production helmet-domain implementation, hardware verification, physiological accuracy, or scientific validation is claimed.

## Execution and verification limits

- This GitHub connector can read/write repository files, Issues, branches, PRs, and workflow metadata. It cannot execute commands in a local worker worktree or run `just check` directly.
- Hosted CI is the verification authority for code PRs. Every status must be tied to the exact PR head SHA; stale green checks are not reusable.
- The external isolated-worktree worker adapter requires `HELMET_AGENT_COMMAND` and a configured runner. This is separate from the agent's ability to implement and review changes through repository tools.
- Hardware/HIL, independent clean-session review, and participant experiments must never be reported as run unless their required independent resources actually executed them.

## Current truth

STATE: M0-COMPLETE; M1-ENTRY-PENDING; M1-APPROVAL-IN-PROGRESS; HUMAN-GATES-FAIL-CLOSED-UNTIL-IMPLEMENTED

## Unverified / blocked

- PR #101 has not passed CI yet. An earlier exact-head run found three failing tests: one stale orchestration expectation and two status-document history assertions. Those are being reconciled; no test pass is claimed.
- M1-ENTRY (#52) remains open until its acceptance test is verified in hosted CI.
- The external worker adapter still requires a configured `HELMET_AGENT_COMMAND` and isolated runner; this connector cannot start that local process.
