# Project status

Last updated: 2026-11-26  
Canonical source: docs/spec/ENGINEERING.md

## Verified baseline

- Repository remains private. M0 is complete; Owner live readback confirmed for the M0 bootstrap. Issues #48, #51, and #4 are closed. M1-ENTRY (#52) and M1-APPROVAL (#53) are complete.
- Dataset rights decision (#54 / PR #104) is approved, merged, and closed. Its scope remains limited to ADR 0005; no raw dataset mirroring or rights expansion is approved.
- Sensor candidate proposal (#55 / PR #105) is merged. MAX86141 and ICM-42686-P are design-stage preferred candidates only; no physical board, placement, sampling, calibration, procurement, or hardware verification is approved.
- Alert-threshold research (#58 / PR #106) is merged. Numeric HR, SpO2, fall, and sensor-fault thresholds remain UNSET and disabled; no runtime alert activation is authorized by that research disposition.
- M1 algorithm boundary decision (#56 / PR #118) is approved and closed. The accepted scope is: HR only as a quality-gated, non-diagnostic trend with participant-wise benchmark splits; SpO2 remains raw optical acquisition/quality only with no numeric output or alert; helmet IMU emits generic motion/impact candidates only, with no confirmed-fall classification. ECG is the HR reference; arterial co-oximetry is required before any SpO2 validation. This decision approves scope, not physiological accuracy or medical claims.
- Core contracts (PR #121) are merged at `6c81c2f6d5dafe3e05bfe418360e350b386d39fd`.
- Typed HAL ports and deterministic simulator conformance backend (PR #124) are merged at `82663d63628f5dbd5e5ff2513ed75583bb9a4151`. Exact-head ci-pr and ci-docs passed; no physical sensor driver is claimed.
- Non-numeric alert FSM (PR #125) is merged at `f0abcc1e50b7b3b41702f72fa884751887b45029`. Exact-head ci-pr and the authorized merge gate passed. The FSM records states only; it does not activate local or emergency alert outputs.
- M1 implementation-verification protocol baseline (PR #126) is merged as a draft template, but remains unsigned, not externally timestamped, and not registered. The T1 protocol-preparation task is complete; the new T1 evaluation-gate preparation is tracked in #135; the T4 evaluation is not authorized or claimed.
- Deterministic raw-count simulator (PR #128) is merged; exact-head ci-pr and ci-docs passed. It is software replay/fault-injection only and does not model physiological signals or hardware.
- Python/Rust batch parity bridge (PR #127) is merged; exact-head ci-pr and ci-docs passed. It is intended for Python-side offline evaluation, not a per-sample real-time path.
- Coverage matrix stale implementation states were reconciled in PR #134; protocol and scientific verification limits remain unchanged.
- M1 metrics implementation (PR #130, closing Issue #129) is merged and CI-verified; it covers synthetic implementation checks only and explicitly rejects observed data. Issue #64 was corrected to require a test inventory and software-only report; metric fixture values are not detector performance.
- M1-EVAL-GUARD (#135) tracks the dedicated, manual, fail-closed T4 preflight and empty registry. It is T1 preparation only; it does not authorize signing, timestamping, registering, executing, or publishing an experiment.

## Operating decisions

- No independent-review or second-reviewer workflow is used; human gate means human decision only. Human approval in ChatGPT is reserved for genuinely sensitive decisions and does not itself authorize experiments or external actions.
- Numeric physiological/fall thresholds remain disabled and UNSET. No confirmed fall, emergency response, or medical/diagnostic behavior is implemented.
- The Python bridge uses a dependency-free batch process interface to preserve the workspace unsafe-code prohibition and locked dependency policy; it is not a real-time firmware interface.
- A software implementation PR is verified by exact-head T1 CI. Schema-v2 evidence manifests are reserved for actual experiment runs, not routine software tests.
- `tools/merge.sh` through `.github/workflows/authorized-merge.yml` is the sole authorized merge path. Direct merge API and direct pushes are prohibited.
- Exact-head hosted CI and supervisor T0 evidence remain mandatory. Missing or stale evidence is never represented as passing.
- Simulation verifies software behavior only; it does not prove physical performance or physiological accuracy.
- Raw human data and restricted dataset files must never enter Git, CI artifacts, or Releases.

## Milestones

| Milestone | State | Remaining boundary |
|---|---|---|
| M0 | COMPLETE | Foundation and onboarding closed |
| M1 | SOFTWARE BASELINE COMPLETE; EXIT GATE BLOCKED | Core (#121), HAL (#124), alert FSM (#125), protocol/status baseline (#126), Python bridge (#127), simulator (#128), and synthetic metrics (#130) merged; Issue #135 prepares a fail-closed T4 preflight. Protocol remains unsigned/unregistered; T4 evaluation #64 and M1-GATE remain blocked pending required evidence and human gate |
| M2 | NOT STARTED | Requires M1 exit |
| M3 | NOT STARTED | Requires M2 exit |
| M4 | NOT STARTED | Requires M3 exit and physical hardware verification |
| M5 | NOT STARTED | Requires M4 exit, data rights, ethics, and approved scientific protocol |

## Verification limits

- Hosted CI is the verification authority; every result is tied to the exact PR head SHA.
- This connector can create PR-based Git changes and inspect hosted CI, but it cannot execute a local worktree or local shell command in the repository.
- Hardware/HIL, human-participant experiments, external legal/ethics approvals, and scientific validation must not be reported as run unless actually performed by the required resources.

## Current truth

STATE: M0-COMPLETE; M1-ENTRY-COMPLETE; M1-APPROVAL-COMPLETE; M1-DATASETS-APPROVED-AND-MERGED; M1-SENSOR-CANDIDATES-MERGED; M1-ALERT-THRESHOLD-RESEARCH-MERGED; M1-ALGORITHM-SCOPE-APPROVED-AND-CLOSED; M1-CORE-MERGED; M1-HAL-MERGED; M1-ALERT-FSM-MERGED; M1-PROTOCOL-BASELINE-DRAFT-UNSIGNED-UNREGISTERED; M1-SIM-MERGED; M1-PY-MERGED; M1-METRICS-IMPLEMENTATION-PR130; M1-EVAL-GUARD-#135-PLANNED; M1-EVAL-BLOCKED; M1-GATE-BLOCKED

## Unverified / blocked

- Physiological accuracy, real sensor performance, hardware/HIL, participant experiments, medical-device compliance, and scientific claims remain unverified or gated.
- Numeric HR, SpO2, fall, and sensor-fault thresholds remain unset. The approved algorithm scope must not be expanded without a new decision.
- The M1 protocol baseline is not signed, timestamped, or registered; M1-EVAL (#64) is a human-gated T4 task and must not run until protocol, data-rights, ethics, and evidence gates are satisfied.
- Physical sensor selection, mounting, sampling rate, calibration, procurement, and hardware verification remain unapproved.
