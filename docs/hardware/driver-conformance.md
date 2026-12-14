# Reusable hardware driver conformance

The conformance suite is a reusable software contract for PPG, IMU, board-service, and link adapters. It is independent of a physical HIL run and is designed to execute against deterministic host fakes in ordinary CI. A target adapter may implement the same protocol as a hook for later target-side runs.

## Shared adapter contract

An adapter supplies:

- an immutable configuration identity;
- raw samples with timestamp, per-device sequence, status, raw values, units, and scale;
- explicit status when no sample is available;
- bounded queue depth and capacity;
- reset behavior that discards buffered observations;
- an optional deterministic fault-injection hook for host fakes.

The shared runner is in tests/support/driver_conformance.py; the executable contract tests are in tests/test_driver_conformance.py.

## Required checks

- Sample fidelity and declared channel count/raw bounds.
- Units and scale metadata.
- Strictly increasing timestamps and per-device sequence numbers.
- Exact configuration identity on every observation.
- Explicit saturation at raw boundaries.
- Explicit invalid, missing, and stale states; an empty read is not a valid sample.
- Bus failure reporting without returning stale data.
- FIFO overflow reporting without overwriting or exceeding the declared bound.
- Reset/recovery behavior and bounded queue memory.
- Read latency within the declared timeout budget.
- No stale sample replay after reset.

## Execution levels

- HOST_FAKE: deterministic fake adapter and injected faults; required in ordinary CI.
- TARGET_ADAPTER: the same contract against a target-specific adapter hook when available. Missing fault-injection hooks are reported as skipped, not passed.
- HIL: a separately orchestrated hardware-in-the-loop run. This repository suite does not claim that a HIL run occurred.

A report records its execution level and individual check results. A skipped check makes the report incomplete and not passed.

## Evidence boundary

A passing host-fake or target-adapter run is software conformance evidence only. The report always retains physical_status=UNVERIFIED and may_claim_physical_support=false. It does not update a hardware profile, select a BOM, certify electrical behavior, validate sensor placement, establish calibration, or authorize procurement, clinical use, or production deployment.

Physical support remains a separate profile-specific evidence and human-acceptance decision under the repository's hardware exit gates. Driver package trust, signature verification, activation, rollback, and runtime isolation remain separate from this conformance runner.
