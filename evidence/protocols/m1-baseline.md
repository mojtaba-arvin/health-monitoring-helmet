# M1 baseline: exploratory implementation verification

- Protocol ID: m1-baseline
- Version: 1
- Status: DRAFT — NOT SIGNED, NOT TIMESTAMPED, NOT REGISTERED
- Prepared: 2026-11-25
- Intended validation level: implementation
- Related task: M1-PROTOCOL (#63)

## Purpose

Define a bounded, reproducible software-verification baseline for the M1 implementation. This document is a draft decision record only. It is not a preregistered experiment and does not authorize execution.

## Scope

When separately authorized and properly registered, the baseline may verify:
- deterministic core timestamp, sequence, and input-validity contracts;
- alert-state transition, latching, acknowledgement, and fault-precedence invariants;
- typed HAL sample transport, missing/fault handling, and bounded-queue overflow behavior;
- deterministic simulator replay and injected software faults after the simulator task is implemented.

Only synthetic fixtures and deterministic software inputs are in scope. No raw sensor recordings or dataset binaries are required.

## Exclusions

This baseline MUST NOT be used to claim:
- physiological accuracy, HR or SpO2 performance, or sensor calibration;
- confirmed fall detection, occupational safety, emergency response, or medical suitability;
- physical sensor, board, battery, radio, or hardware-in-loop performance;
- participant outcomes, clinical validation, or generalization to workers;
- latency, WCET, power, memory, or reliability targets not separately measured and approved.

No participant activity, human data collection, procurement, physical test, external publication, or dataset download is part of this draft.

## Method outline

- Use the exact source commit and toolchain recorded by the eventual evidence manifest.
- Run deterministic unit and property tests with fixed synthetic inputs.
- Preserve invalid, stale, saturated, missing, and transport/device fault states; never coerce them into healthy observations.
- Report pass/fail counts and software revision only. Do not invent performance estimates or confidence intervals.
- Treat simulator output as implementation verification, not sensor or physiological validation.

The actual command set and test inventory will be finalized only after the relevant M1 implementation tasks are merged. This draft does not claim those future tests have run.

## Registration and execution gate

The experiment runner requires all of the following before any experiment can run:
1. This protocol file exists at the versioned protocol path.
2. A versioned tag named `protocol/m1-baseline-v1` exists and has a valid cryptographic signature.
3. A matching OpenTimestamps proof exists and verifies.
4. The experiment is separately registered and invoked through the dedicated evidence workflow.
5. The activity is limited to deterministic software implementation verification. No human data or hardware is used; applicable data-rights, ethics, and privacy obligations remain prerequisites if the scope changes.

Current state: no tag was created, no signature was produced, no OpenTimestamps submission was made, no experiment was registered, and no experiment was executed. The missing signature and timestamp proof intentionally keep the runner fail-closed.

## Change control

Any change to scope, inputs, methods, endpoints, or claims requires a new version and renewed evidence review. This document alone is not evidence of ethics approval, preregistration, or execution.
