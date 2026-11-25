# Project status

Last updated: 2026-11-25  
Canonical source: docs/spec/ENGINEERING.md  
Owner authorization: M0–M5 planning and implementation, recorded in Issue #4 and ADR 0014. This does not waive exact-head domain decisions, independent review, or physical/scientific verification.

## Verified repository baseline

- Repository remains private.
- Owner live readback confirmed the private repository and the M0 bootstrap settings recorded in Issue #4; current settings must still be read from GitHub, not inferred from this historical note.
- Main HEAD at this status refresh: `f4b3423a7c3695a846e1de65b175b0c0f91e8322` (2026-11-25).
- M0 is complete (COMPLETE): PR #99 merged; independent Blind Onboarding evidence is recorded; Issues #48, #51, and #4 are closed.
- The plan contains 6 milestone epics and 46 tasks.
- M1-ENTRY (#52) and M1-APPROVAL (#53) are closed. PR #102 merged the exact-head approval implementation; PR #103 reconciled the path ledger and status.
- M1-DATASETS (#54) is approved and merged: PR #104 merged at `f4b3423a7c3695a846e1de65b175b0c0f91e8322`. The approved proposal head was `3b77929a97bf8796a49c9501d1a2814cdd03988a`; the owner-authorized exact-scope attestation is Issue #54 comment #7158004546.
- M1-SENSOR (#55 / PR #105) has owner approval recorded against exact head `16e4d1fe3b3fcd98a4cbaa74f9b9137e45c6c7de` in Issue #55 comment #7158005296. The proposal remains unmerged pending an independent safety-relevant review.
- M1-ALERT-THRESHOLDS (#58 / PR #106) has owner approval recorded against exact head `918dcebcd2f47b281a63481d69255cb97b7be862` in Issue #58 comment #7158005955. The proposal remains unmerged pending an independent safety-relevant review. All numeric HR, SpO2, fall, and sensor-fault thresholds remain disabled and UNSET.
- M1-ALGORITHM-DECISIONS (#56) depends on the sensor decision and is not yet admitted for implementation. M1-CORE (#57) depends on both sensor and algorithm decisions. HAL, simulator, Python parity, and evaluation remain downstream.
- M2–M5 have not started. No production helmet-domain implementation, hardware verification, physiological accuracy, or scientific validation is claimed.

## Durable owner decisions

- Dataset rights policy in ADR 0005 is approved only as written. No raw dataset files or mirrors; PPG-DaLiA and WESAD are non-commercial only; BIDMC remains subject to ODC-BY and PhysioNet modified-file terms; SisFall and UP-Fall file-level rights remain unverified. Approval does not override third-party rights.
- MAX86141 and ICM-42686-P are preferred candidates for the next engineering design stage only; MAX30102 and BMI270/LSM6DSOX remain alternatives. This does not approve placement, board, MCU, geometry, sampling, calibration, procurement, or physical tests.
- Alert-state semantics and fault precedence are approved as proposed, but numeric thresholds remain disabled and UNSET. No alert implementation is enabled by this decision.
- CI budget enforcement, private backup/restore, pre-product safety review, and acceptance reconciliation are not M0 exit gates. No project-specific billing integration, usage meter, spend cap, or automated budget guard.
- Sanitized derived evidence belongs in allow-listed GitHub Release assets with source SHA, manifest, classification, and checksums. Release assets are not immutable backups.
- Independent safety review remains mandatory for safety-relevant paths; the author cannot self-approve.
- `tools/merge.sh` remains the sole authorized merge path. Never merge directly through the GitHub merge API.

## Human decision and safety policy

Human gate means human decision only. A human approval is valid only for its exact task, Issue, PR, declared scope, and head SHA. A changed head or scope requires a new affirmative decision and attestation. Approval does not replace independent safety, privacy, ethics, scientific, security, or physical verification.

Preparation-only research may be merged after exact owner approval, but must remain distinct from operational implementation. No procurement, participant data collection, physiological thresholds, medical claims, or final scientific claims are authorized by these M1 decisions.

## Milestones

| Milestone | State | Boundary |
|---|---|---|
| M0 | COMPLETE | Independent onboarding and closeout passed and merged |
| M1 | IN PROGRESS — DATASET DECISION MERGED; SENSOR/ALERT REVIEW PENDING | Dataset rights approved; sensor and alert proposals owner-approved but not yet merged; algorithm decision and core/simulator work remain downstream |
| M2 | NOT STARTED | Requires M1 exit |
| M3 | NOT STARTED | Requires M2 exit |
| M4 | NOT STARTED | Requires M3 exit and physical hardware verification |
| M5 | NOT STARTED | Requires M4 exit, data rights, ethics, and preregistration |

## Execution and verification limits

- Hosted CI is the verification authority for repository checks; every result must be tied to the exact PR head SHA.
- This GitHub connector can read/write repository files, Issues, branches, PRs, and workflow metadata, but cannot run a local worker worktree or execute `just check` directly.
- The external worker adapter requires `HELMET_AGENT_COMMAND` and an isolated runner. Independent safety review additionally requires `HELMET_REVIEW_COMMAND` and a distinct reviewer identity. Neither runner is available in this session; no independent review or local T0 is claimed.
- Hardware/HIL and participant experiments must never be reported as run unless the required independent resources actually executed them.

## Current truth

STATE: M0-COMPLETE; M1-ENTRY-COMPLETE; M1-APPROVAL-COMPLETE; M1-DATASETS-APPROVED-AND-MERGED; M1-SENSOR-AND-ALERT-OWNER-APPROVED-REVIEW-PENDING

## Unverified / blocked

- PR #105: exact-head `ci-pr` (193 tests) and `ci-docs` passed on `16e4d1fe3b3fcd98a4cbaa74f9b9137e45c6c7de`; owner approval is recorded. Independent reviewer and the `agent-independent-review` report are still required before merge.
- PR #106: exact-head `ci-pr` (195 tests) and `ci-docs` passed on `918dcebcd2f47b281a63481d69255cb97b7be862`; owner approval is recorded. Independent reviewer and the `agent-independent-review` report are still required before merge.
- M1-ALGORITHM-DECISIONS (#56) is blocked by the unmerged sensor decision. M1-CORE, HAL, simulator, Python binding, protocol baseline, and evaluation remain blocked by their declared dependency chain.
- The connector cannot start the external independent-review process; do not fabricate reviewer identity, review evidence, or test reproduction.
