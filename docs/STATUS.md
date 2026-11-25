# Project status

Last updated: 2026-11-25
Canonical source: docs/spec/ENGINEERING.md
Owner authorization: M0–M5 planning and implementation, recorded in Issue #4 and ADR 0014. This does not waive sequential milestone entry/exit gates, exact-head owner decisions, or independent review.

## Verified repository baseline

- Repository visibility is private.
- Live `main` HEAD verified for this status reconciliation: `f9e48b0d5e1de6a78500541a2f580773c373d3b4`.
- The plan contains 6 milestone epics and 46 tasks.
- M0 closeout is complete: PR #99 merged; independent Blind Onboarding PASS evidence is recorded; Issues #48, #51, and #4 are closed. Issue #51 records the exact-head hosted `just check` result for PR #99: 177 tests, OK.
- M1 entry (#52) and approval infrastructure (#53) are closed. The agent-owned preparation and exact-head delegated-approval policy is implemented in main. These closures do not approve any product-domain decision.
- M1 decision proposals are open:
  - PR #104 / Issue #54, dataset rights: head `8e03ebb1ddbdd4dae1d46d93e9fc0f972ca12993`.
  - PR #105 / Issue #55, sensor candidates and raw sensor contract: head `16e4d1fe3b3fcd98a4cbaa74f9b9137e45c6c7de`.
  - PR #106 / Issue #58, conservative alert-state semantics: head `918dcebcd2f47b281a63481d69255cb97b7be862`.
- At this readback, `ci-pr` and `ci-docs` completed successfully on the exact heads of all three proposal PRs. This does not satisfy their owner-approval or independent-review gates; none is merged.
- M1 product implementation is not yet underway: `firmware/README.md`, `sim/README.md`, and `eval/README.md` still describe planned/placeholding components. No production helmet-domain implementation, physical verification, physiological accuracy, or scientific validation is claimed.
- M0 recovery bookkeeping is reconciled: Issues #91, #93, and #95 were closed with maintainer evidence comments after verifying merged PRs #90, #92, #94, and #96 and the successful catch-up run #45449163491. The stale instructions to keep #48/#51 open were superseded by the later independent onboarding PASS in PR #99 and M0 closeout evidence in #51. The one-time recovery workflow is retired; the permanent seed-plan and authorized-merge workflows remain.

## Durable owner decisions

- CI budget enforcement, private backup/restore, pre-product safety review, and acceptance reconciliation are not M0 exit gates.
- No project-specific billing integration, usage meter, spend cap, or automated budget guard.
- Sanitized derived evidence belongs in allow-listed GitHub Release assets with source SHA, manifest, classification, and checksums. Release assets are not immutable backups.
- Independent safety review remains mandatory for future safety-sensitive changes; the author cannot self-approve.
- Blind Onboarding must be run by a genuinely independent clean agent session. Self-review is not evidence.
- `tools/merge.sh` remains the sole authorized merge path. Never merge directly through the GitHub merge API.

## Human decision policy

A human gate means human decision only. The agent owns research, official-source verification, option comparison, proposal preparation, tests, implementation preparation, and merge preparation. After presenting the complete decision packet in ChatGPT, the agent asks one explicit yes/no question. A positive answer is recorded as a delegated attestation bound to the exact task, Issue, PR, scope, and head SHA. Silence is not approval. No sensor, MCU, protocol, physiological algorithm, alert threshold, privacy policy, ethics approval, hardware procurement, participant experiment, or scientific claim is approved by this policy change.

All gated tasks may receive preparation-only work after their normal dependencies close. Preparation-only workers may draft implementation and documents within declared paths, but cannot write generated experiment runs, evidence indexes/claims, or final results. They must not execute experiments, collect data, procure hardware, sign/timestamp protocols, or publish claims. Human-gated decisions remain fail-closed until each exact proposal receives an explicit owner yes/no and a matching delegated attestation; safety, ethics, privacy, security, scientific and physical-verification controls remain in force.

## Milestones

| Milestone | State | Boundary |
|---|---|---|
| M0 | COMPLETE | Independent onboarding and closeout evidence recorded; #48 and #51 closed |
| M1 | ACTIVE — DECISION PROPOSALS | Entry and approval infrastructure complete; #104–#106 proposals have exact-head CI PASS but await required decisions/reviews; core/HAL/simulator/parity/evaluation remain unimplemented |
| M2 | NOT STARTED | Requires M1 exit; MCU and protocol decisions remain open |
| M3 | NOT STARTED | Requires M2 exit; privacy/retention decisions remain open |
| M4 | NOT STARTED | Requires M3 exit and physical hardware verification |
| M5 | NOT STARTED | Requires M4 exit, data rights, ethics, and preregistration |

No production helmet-domain implementation, hardware verification, physiological accuracy, or scientific validation is claimed.

## Execution and verification limits

- This GitHub connector can read/write repository files, Issues, branches, PRs, and workflow metadata. It cannot execute commands in a local worker worktree or run `just check` directly.
- Hosted CI is the verification authority for code PRs. Every status must be tied to the exact PR head SHA; stale green checks are not reusable.
- The external isolated-worktree worker adapter requires `HELMET_AGENT_COMMAND` and a configured runner; this connector cannot start that local process.
- Hardware/HIL, independent clean-session review, and participant experiments must never be reported as run unless their required independent resources actually executed them.

## Current truth

STATE: M0-COMPLETE; M1-ENTRY-COMPLETE; M1-APPROVAL-INFRASTRUCTURE-COMPLETE; M1-DECISION-PROPOSALS-AWAITING-OWNER-DECISIONS; M1-PRODUCT-IMPLEMENTATION-NOT-STARTED

## Unverified / blocked

- PRs #104–#106 have exact-head `ci-pr` and `ci-docs` success, but their delegated approval attestations and any required independent reviews are not present; merge remains blocked.
- Issue #56 depends on the sensor decision; M1-CORE depends on the sensor and algorithm decisions. Do not bypass these dependencies by silently selecting hardware or physiological methods.
- Issues #91, #93, and #95 are closed after reconciling their original acceptance criteria with merged recovery PRs and the later M0 onboarding/closeout evidence.
- The external worker adapter still requires a configured `HELMET_AGENT_COMMAND` and isolated runner; no local worker or local test execution is claimed.
