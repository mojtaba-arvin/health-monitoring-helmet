# M1 baseline: deterministic software implementation verification

- Protocol ID: m1-baseline
- Version: 2
- Status: REGISTERED SOFTWARE VERIFICATION SPECIFICATION
- Prepared: 2026-11-28
- Intended validation level: implementation
- Related tasks: M1-PROTOCOL (#63), M1-EVAL (#64)

## Purpose

Define the bounded, reproducible software-verification baseline for the merged M1 implementation. This is an implementation-verification protocol, not a scientific preregistration or human-participant study protocol.

A cryptographic signature, external timestamp, participant approval, and owner attestation are not prerequisites for this software-only run. The dedicated workflow requires the exact protocol SHA-256, exact source commit SHA, and the registered command. This does not authorize any future human-data, physical-hardware, confirmatory, or scientific study.

## Scope

The registered command is exactly `just check`. It verifies:
- deterministic core timestamp, sequence, input-validity, and alert-state contracts;
- typed HAL sample transport, missing/fault handling, and bounded-queue behavior;
- Python/Rust implementation parity and repository contract checks;
- deterministic simulator replay with fixed synthetic seeds 17, 18, and 23;
- isolated synthetic optical-missing, IMU-stale, and IMU-transport-fault injection;
- repository formatting, static checks, evidence integrity, traceability, and documentation checks.

Only repository-contained synthetic fixtures and deterministic software inputs are in scope. No raw sensor recordings, external datasets, or dataset binaries are required or downloaded.

## Exclusions

This baseline MUST NOT be used to claim:
- physiological validity, clinical validity, HR/SpO2 accuracy, or sensor calibration;
- worker safety, medical performance, confirmed fall detection, or emergency response;
- physical sensor, board, battery, radio, or hardware-in-loop performance;
- participant outcomes, scientific validation, or generalization to workers;
- event sensitivity, false alarms per wearer-day, detector latency, WCET, power, memory, or reliability targets.

Metric calculations over pre-populated synthetic fixture records are unit/contract evidence only. They are not detector outputs and MUST NOT be reported as performance estimates.

No participant activity, human data collection, procurement, physical test, external publication, or dataset download is part of this run.

## Method

- Execute only the registered `just check` command through the manual M1 evaluation workflow.
- Check out the exact dispatched main SHA and fail if the checked-out SHA differs.
- Use Python 3.11.18 from the pinned Python container image and Rust 1.83.0 installed from the checksum-verified rustup 1.27.1 bootstrap. Record both tool versions and the exact container image digest in the schema-v2 manifest.
- Record exact test inventory, pass/fail/skipped totals, test command exit status, deterministic replay/fault-injection outcomes, tool versions, Cargo.lock SHA-256, protocol/configuration hashes, runner metadata, and GitHub Actions run identity.
- Preserve failed, cancelled, skipped, and incomplete runs in the evidence index.
- Treat simulator output as implementation verification, not sensor or physiological validation.

## Registration and execution gate

The experiment registry entry `m1-baseline` MUST contain exactly:
```json
{
  "command": ["just", "check"],
  "validation_level": "implementation-verification"
}
```

The manual workflow validates the protocol and registry before execution. It does not invoke the generic signed-tag/OpenTimestamps experiment runner. The resulting schema-v2 manifest records the protocol SHA-256, exact source SHA, lockfile/configuration hashes, toolchain, pinned runner image, run metadata, and sanitized report artifacts.

## Evidence retention

Only the schema-v2 manifest, sanitized test inventory, and derived evaluation report may be uploaded as a short-retention GitHub Actions artifact. The workflow's separate least-privilege publication job validates the manifest and append-only index, then opens an evidence PR from the evaluated source SHA. It never writes evidence directly to main. Raw logs, build outputs, datasets, recordings, human data, credentials, and private information are never uploaded.

## Change control

Changes to scope, command, inputs, or methods require a versioned protocol update and matching evidence configuration. This protocol and its software test results do not establish ethics approval, regulatory compliance, physiological validity, or scientific validity.
