# Project status

Last updated: 2026-11-25  
Canonical source: docs/spec/ENGINEERING.md

## Verified baseline

- Repository remains private.
- Owner live readback confirmed the private repository and M0 bootstrap settings; the durable readback is recorded in Issue #4.
- M0 is complete. PR #99 and M0 recovery work are merged. Issues #48, #51, and #4 are closed; recovery Issues #91, #93, and #95 are also closed.
- M1-ENTRY (#52) and M1-APPROVAL (#53) are complete.
- Dataset rights decision (#54 / PR #104) is approved and merged. Its scope remains limited to ADR 0005; no raw dataset mirroring or rights expansion.
- Sensor candidate proposal (#55 / PR #105) is merged at e403e2927fd16ce114138845bcb602b2097138db after exact-head ci-pr and ci-docs passed on 0438cb44888b2e35416fed7ac601709a6389bb3a. MAX86141 and ICM-42686-P are design-stage preferred candidates only; no physical board, placement, sampling, calibration, procurement, or hardware verification is approved.
- Non-numeric alert semantics proposal (#58 / PR #106) is merged at 499b1508d9b53a8aa1ffb13ec41e38c098233d4c after exact-head ci-pr and ci-docs passed on d797d384217bd6bd6c6ab7cea39decee9fe813a6. Numeric HR, SpO2, fall, and sensor-fault thresholds remain UNSET and disabled; runtime alerts are not enabled by the proposal.
- Governance policy PR #115 is merged. No independent peer reviewer is expected or required. Human approval in ChatGPT is reserved for genuinely sensitive decisions.
- M1-ALGORITHM-DECISIONS (#56) remains human-gated because choosing physiological algorithms, reference methods, target population, and acceptable false-positive/negative trade-offs is a sensitive product decision. This gate blocks physiological algorithm implementation and M1 exit, but not algorithm-agnostic Core/HAL/alert-FSM/Simulator/Python infrastructure.
- Core/HAL/simulator/Python parity and evaluation work has not been claimed complete. M2–M5 remain sequentially dependent on their entry gates.
- No physical hardware verification, physiological accuracy, participant study, medical-device compliance, or scientific validation is claimed.

## Operating decisions

- No independent peer-review or second-reviewer workflow is used in this project. The legacy agent-independent-review label is being retired and does not block merges.
- human gate means human decision only: ChatGPT owner approval is reserved for genuinely sensitive decisions.
- Numeric physiological and fall thresholds remain disabled and UNSET.
- Routine reversible engineering choices are agent-owned. Explicit yes/no approval in ChatGPT is reserved for materially sensitive decisions (physiological algorithm acceptance, numeric thresholds/activation, physical configuration/procurement, privacy/security/legal/ethics, scientific protocols, and external claims).
- `tools/merge.sh` is the sole authorized merge path. Direct merge API and direct pushes are prohibited by operating procedure.
- Exact-head hosted CI and supervisor T0 evidence remain mandatory. Missing or stale evidence is never represented as passing.
- Simulation verifies software behaviour only; it does not prove physical performance or physiological accuracy.
- Raw human data and restricted dataset files must never enter Git, CI artifacts, or Releases.

## Milestones

| Milestone | State | Remaining boundary |
|---|---|---|
| M0 | COMPLETE | Foundation and onboarding closed |
| M1 | IN PROGRESS | Dataset, sensor candidate, and non-numeric alert-state decisions merged; algorithm decision #56 remains human-gated; Core/HAL/Simulator/Python/evaluation still outstanding |
| M2 | NOT STARTED | Requires M1 exit |
| M3 | NOT STARTED | Requires M2 exit |
| M4 | NOT STARTED | Requires M3 exit and physical hardware verification |
| M5 | NOT STARTED | Requires M4 exit, data rights, ethics, and preregistration |

## Verification limits

- Hosted CI is the verification authority; every result is tied to the exact PR head SHA.
- This connector can edit GitHub files and inspect hosted CI but cannot execute local shell commands or `just check` in a local worktree.
- Hardware/HIL, human-participant experiments, external legal/ethics approvals, and scientific validation must not be reported as run unless actually performed by the required resources.

## Current truth

STATE: M0-COMPLETE; M1-ENTRY-COMPLETE; M1-APPROVAL-COMPLETE; M1-DATASETS-APPROVED-AND-MERGED; M1-SENSOR-CANDIDATES-AGENT-OWNED-AND-MERGED; M1-ALERT-SEMANTICS-AGENT-OWNED-AND-MERGED; M1-ALGORITHM-DECISION-HUMAN-GATED

## Unverified / blocked

- Physiological algorithm selection, numeric thresholds, hardware procurement/installation, physical verification, participant experiments, and scientific claims remain gated or unverified.
- Core/HAL/simulator/Python parity and M1 evaluation remain incomplete.
