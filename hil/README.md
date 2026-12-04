# Hardware-in-the-loop preparation

**Current state: SOFTWARE HARNESS PREPARED — PHYSICAL HIL BLOCKED**

Evidence classes remain separate:
1. Software harness self-tests: host tests against the merged HAL simulator and invalid fixtures.
2. Renode/emulator evidence: firmware/emulator results, never promoted to physical evidence.
3. Physical HIL: tests on exact owner-approved board, sensor and link revisions, with calibration and operator records. No such result is currently available or claimed.

## Prerequisites

- M1 HAL: PR #124 is merged. It supplies typed raw PPG/IMU ports and a deterministic simulator, not physical drivers.
- M2 firmware: Issue #70 remains open; completion is not established.
- M4 hardware decision: Issue #79 remains open and human-gated. No approved/procured/identified physical assembly is evidenced.
- M4 entry: Issue #78 depends on M3-GATE (#77), which remains open. This preparation does not open or bypass M4.
- ADR #0006 recommends MAX86141 and ICM-42686-P for design-stage consideration only. It does not approve procurement or physical use. Board/MCU, fitted revisions, link parts, wiring, power, mounting and calibration remain unbound.

## Software harness

This standalone host crate depends on helmet-hal traits and the shared helmet-core observation validator. It checks readiness after adapter startup, typed PPG/IMU sample delivery, strictly increasing timestamps and per-device sequence numbers, invalid metadata rejection, and exact fault propagation.

Run from repository root:

    cargo test --manifest-path hil/Cargo.toml --locked
    cargo fmt --manifest-path hil/Cargo.toml -- --check
    cargo clippy --manifest-path hil/Cargo.toml --all-targets --locked -- -D warnings

These commands are prepared but have NOT been executed in this session. The harness self-test uses the simulator; it is not evidence that a physical driver exists or conforms.

## Adapter integration

A physical adapter must implement PpgPort and/or ImuPort and expose board-specific startup and fault-injection controls in a host-testable or target-testable fixture. Invoke readiness checks only after power-up, reset, identity verification and device self-test. A ready status alone does not prove correct wiring, register configuration, sensor identity or calibration.

Do not add sensor-specific register values, sample rates, gains, LED currents, full-scale ranges or timing limits until the exact hardware decision and datasheets are approved.

## Evidence boundary

Simulator output is SOFTWARE evidence. Renode output is EMULATOR evidence. Physical results require exact part numbers, board and sensor revisions, link-component identities, firmware/driver SHAs, calibration/procedure revision, environment, outcomes, operator and observer. No health recordings, participant identifiers, credentials or raw sensor recordings belong in Git, CI artifacts or Releases.

Do not claim sensor performance, physiological accuracy, power/runtime, EMI immunity, alert timing, safety or hardware support from this software harness.
