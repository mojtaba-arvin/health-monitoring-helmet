# Hardware-in-the-loop preparation

**Current state: SOFTWARE CONFORMANCE HARNESS CI-VERIFIED — PHYSICAL HIL NOT RUN**

Evidence classes remain separate:

1. **SOFTWARE:** host tests against the merged HAL simulator and invalid/fault fixtures.
2. **RENODE:** firmware/emulator results; never promoted to physical evidence.
3. **PHYSICAL-HIL:** tests on an identified physical assembly with calibrated instruments, approved procedure and operator records. No physical HIL result is available or claimed.

## Live prerequisites

- M1 HAL: Issue #60 closed; typed raw PPG/IMU ports and deterministic simulator are merged.
- M2 firmware: Issue #70 closed with Tier 2 Renode and implementation evidence. This does not provide physical sensor drivers.
- M4 entry: Issue #78 closed.
- Optional hardware candidate research: Issue #79 / ADR 0010 is closed and provides one reversible reference candidate set (nRF52840 DK PCA10056, MAX86141ENP+, ICM-42686-P, conditional TFBS4711). It is **not** a prerequisite, whitelist, BOM, procurement authorization, or evidence of installed hardware. Any compatible profile is admissible under `docs/architecture/hardware-platforms.md`.
- Physical M4 HIL: Issue #80 remains open only for profile-specific physical bring-up. Exact board serial/PCB revision, MCU silicon revision, fitted sensor/link part and lot, wiring, power rails, translator, assembly, calibration and instruments remain UNVERIFIED.

M4-GATE #81 cannot close until the required physical evidence passes on one identified profile/assembly. Candidate ADR #79 is optional context; host tests, Renode and CI are not physical evidence. This physical gate does not block unrelated software work.

## Software harness

This standalone host crate depends on helmet-hal traits and the shared helmet-core observation validator. It checks adapter readiness after external startup/self-test, finite PPG/IMU sample delivery, strictly increasing timestamps and per-device sequence numbers, invalid metadata rejection, exact fault propagation, queue exhaustion, and stale-buffer discard across fault/recovery.

The T1 pipeline runs the HIL workspace independently of the root Rust workspace:

```sh
cargo fmt --manifest-path hil/Cargo.toml -- --check
cargo clippy --manifest-path hil/Cargo.toml --all-targets --locked -- -D warnings
cargo test --manifest-path hil/Cargo.toml --locked
```

These checks passed in exact-head T1/Supervisor T0 run [#48940172607](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/48940172607) for PR #490 head `7ffd169db29f0882fc29b8ee8b4726876a6db264`; the HIL crate reported 8 passed, 0 failed, including `test_hil_checklist_complete` and `test_driver_conformance`. This is historical SOFTWARE/CI evidence only. The physical acceptance work tracked by #80 is a separate, real-assembly activity; software harness changes, host tests, and CI runs do not satisfy or advance that physical acceptance.

## Adapter integration

A physical adapter must implement PpgPort and/or ImuPort and expose board-specific startup and fault-injection controls in a host-testable or target-testable fixture. Invoke readiness checks only after power-up, reset, identity verification and device self-test. A ready status alone does not prove correct wiring, register configuration, sensor identity or calibration.

New vendor-specific register values, sample rates, gains, LED currents, ranges and timing limits belong in the corresponding optional driver/profile and must be justified by revision-pinned datasheets. Software driver development and simulator/conformance testing may proceed before physical assembly; physical claims still require the exact assembly and HIL.

## Evidence boundary

Simulator output is SOFTWARE evidence. Renode output is EMULATOR evidence. Physical results require exact part numbers, board and sensor revisions, link-component identities, firmware/driver SHAs, calibration/procedure revision, environment, outcomes, operator and observer. No health recordings, participant identifiers, credentials or raw sensor recordings belong in Git, CI artifacts or Releases.

Do not claim sensor performance, physiological accuracy, power/runtime, EMI immunity, alert timing, safety or hardware support from this software harness.


## Physical HIL evidence manifest contract

The schema and validator are merged as PR #496 at `34d32b2c7d0fce6862724e234c8c455e2ff2c646`. Exact-head T1/Supervisor T0 run [#48942013745](https://github.com/mojtaba-arvin/health-monitoring-helmet/actions/runs/48942013745) passed 11 HIL Rust tests, 472 Python tests (one skipped), and all seven physical-manifest schema/validator tests. Documentation integrity/traceability run #48942013844, Commit identity run #48942046447, and Authorized merge gate run #48942046465 passed. This remains SOFTWARE/CI evidence only; no physical manifest or physical HIL result is accepted or stored.

- Schema: \`hil/physical-evidence.schema.json\`
- Validator: \`tools/validate_hil_evidence.py\`
- Validation command: \`python3 tools/validate_hil_evidence.py PATH_TO_MANIFEST.json --require-physical-pass\`

A \`planned\` record with \`not_run\` is a valid planning record but never acceptance evidence. An \`executed\` record is accepted as a passing HIL result only when exact board/MCU/PPG/IMU/link identity, assembly BOM, firmware source/build/image hashes, measured rails, calibrated instruments, versioned procedure, environment, test outcomes and sanitized artifact hashes are present and internally consistent. Failed executed runs validate as preserved failures but do not pass the M4 gate.

The validator rejects simulator/Renode origin, missing calibration, stale calibration, unbound artifacts, raw recording paths, incomplete runs and physiological/medical/safety/production claim scopes. It does not infer a physical result from a test fixture.

The Python tests use synthetic in-memory/temp-directory fixtures only. They are schema/validator unit tests, not evidence that any physical board or sensor has been tested. Do not commit raw traces, participant data, photographs containing identifiers, instrument exports or unredacted logs.
