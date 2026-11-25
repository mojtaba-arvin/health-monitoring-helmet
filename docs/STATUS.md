# Project status

Last updated: 2026-11-25  
Canonical source: docs/spec/ENGINEERING.md  
Owner authorization: M0–M5 planning and implementation, recorded in Issue #4 and ADR 0014. This does not waive sequential milestone entry/exit gates, exact-head owner decisions, or independent review.

## Verified repository baseline

- Repository remains private.
- Owner live readback confirmed the private repository and the M0 bootstrap settings recorded in Issue #4; current settings must still be read from GitHub, not inferred from this historical note.
- Main HEAD at status refresh: `f9e48b0d5e1de6a78500541a2f580773c373d3b4` (2026-11-25).
- M0 is complete: PR #99 merged; independent Blind Onboarding evidence is recorded; Issues #48, #51, and #4 are closed.
- The plan contains 6 milestone epics and 46 tasks. M1–M5 work remains governed by milestone entry/exit dependencies.
- M1-ENTRY (#52) is closed after `test_m1_entry_gate_check` passed in hosted `just check` on PR #102 head `8394641dcf2618a683cdc1c02ef877f7e769e839`.
- M1-APPROVAL implementation merged through PR #102 at `01b18b7d85a04eff1d36acfb7cd2b7df7eb4cb46`; PR #103 merged the final task-owned path ledger and status reconciliation; Issues #52 and #53 are closed.
- M1 decision preparation is active in three independent proposal tracks: dataset rights (#54 / PR #104), sensor contracts (#55 / PR #105), and alert-state semantics (#58 / PR #106). Their exact-head `ci-pr` and `ci-docs` checks passed at the last live readback; re-check after any head change. Their authorized merge gates correctly reject the proposals until exact-scope owner attestations exist. Algorithm acceptance (#56) depends on the sensor decision. No sensor, algorithm, threshold, or dataset-rights decision is yet approved.
- M0 recovery follow-ups #91, #93, and #95 are reconciled and closed: merged PRs #90/#92 fixed dependency/parent reconciliation, PR #94 added bounded API retries, and PR #96 recorded successful catch-up run #45449163491 (attempt 3), 6 epics, 46 tasks, and 46 parent links. PR #96 retired the one-time recovery workflow while preserving the permanent seed-plan and authorized-merge workflows. Its earlier instruction to keep #48/#51 open was superseded by the later independent onboarding PASS in PR #99 and M0 closeout evidence in #51.

## Durable owner decisions

- CI budget enforcement, private backup/restore, pre-product safety review, and acceptance reconciliation are not M0 exit gates.
- No project-specific billing integration, usage meter, spend cap, or automated budget guard.
- Sanitized derived evidence belongs in allow-listed GitHub Release assets with source SHA, manifest, classification, and checksums. Release assets are not immutable backups.
- Independent safety review remains mandatory for future safety-sensitive changes; the author cannot self-approve.
- Blind Onboarding must be run by a genuinely independent clean agent session. Self-review is not evidence.
- `tools/merge.sh` remains the sole authorized merge path. Never merge directly through the GitHub merge API.

## Human decision policy

A human gate means human decision only. The agent owns research, official-source verification, option comparison, proposal preparation, tests, implementation preparation, and merge preparation. After presenting the complete decision packet in ChatGPT, the agent asks one explicit yes/no question. A positive answer is recorded as a delegated attestation bound to the exact task, Issue, PR, scope, and head SHA. Silence is not approval. No sensor, MCU, protocol, physiological algorithm, alert threshold, privacy policy, ethics approval, hardware procurement, participant experiment, or scientific claim is approved by this policy change.

All gated tasks may receive preparation-only work after their normal dependencies close. Preparation-only workers may draft implementation and documents within declared paths, but cannot write generated experiment runs, evidence indexes/claims, or final results. They must not execute experiments, collect data, procure hardware, sign/timestamp protocols, or publish claims. The approval implementation is merged. Human-gated decisions remain fail-closed until each exact proposal receives an explicit owner yes/no and a matching delegated attestation; safety, ethics, privacy, security, scientific and physical-verification controls remain in force.

## Milestones

| Milestone | State | Boundary |
|---|---|---|
| M0 | COMPLETE | Independent onboarding and closeout passed and merged |
| M1 | IN PROGRESS — DECISION PROPOSALS | #52 and #53 closed; dataset PR #104, sensor PR #105, and alert PR #106 are open; exact-head CI/approval gates remain |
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

STATE: M0-COMPLETE; M1-ENTRY-COMPLETE; M1-APPROVAL-COMPLETE; M1-DECISION-PROPOSALS-OPEN

## Unverified / blocked

- PR #104: `ci-docs` has passed; its exact-head `ci-pr` result must be read live from GitHub Actions because each status update changes the PR head. Earlier heads passed, but stale green checks are not reusable. Authorized Merge Gate remains fail-closed until exact-scope owner approval is recorded.
- PR #105 (sensor): `ci-pr` and `ci-docs` PASS on exact head `16e4d1fe3b3fcd98a4cbaa74f9b9137e45c6c7de` (193 tests).
- PR #106 (alert): `ci-pr` and `ci-docs` PASS on exact head `918dcebcd2f47b281a63481d69255cb97b7be862` (195 tests).
- PRs #105 and #106 remain unmerged: their Authorized Merge Gates correctly fail closed because no exact-scope owner approval has been recorded; safety-path independent review also remains mandatory.
- M1-ENTRY (#52) and M1-APPROVAL (#53) are closed; their hosted acceptance evidence is recorded in their merged PRs.
- The external worker adapter still requires a configured `HELMET_AGENT_COMMAND` and isolated runner; this connector cannot start that local process.
