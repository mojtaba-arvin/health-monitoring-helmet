# ADR 0001: Foundation and scope boundaries
- Status: accepted for M0 scaffolding only
- Date: 2026-11-23

## Context
The repository is newly initialized and hardware is unavailable. Establish a reproducible foundation without prematurely fixing unapproved physiological, safety, or hardware parameters.

## Decisions
1. Establish a Rust workspace with small no_std core/HAL/protocol crates.
2. Keep simulation, evaluation, gateway, and firmware as separate layers.
3. No physical sensor implementation in M0.
4. Do not commit research proposal, budget, prompts, personal data, or raw datasets.
5. Simulation is implementation verification only.
6. Numeric targets remain proposed until human approval.
7. Start with host tests and one Ubuntu CI job; measure CI consumption before budgeting.

## Consequences
M0 does not implement HR, SpO2, fall detection, risk scoring, or a safety-certified alert algorithm. Protocol contracts/golden vectors require a separate reviewed ADR. Renode, HIL, memory, WCET, power, and sensor performance remain unverified. Evidence release automation is blocked until the separate archive repo exists.

## Revisit
When the sensor bill of materials, board, sampling requirements, approved hazards/thresholds, and evidence repository are available.
