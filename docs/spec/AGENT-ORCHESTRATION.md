# Agent orchestration protocol

This file defines the execution protocol. Canonical requirements remain in ENGINEERING.md, ENGINEERING-CONTRACT.md, HUMAN-GATES.md, and CI-BUDGET-CONTROLS.md.

## Admission
- Admit tasks when plan dependencies and native GitHub blockedBy dependencies are closed, paths do not overlap active work, the parallel group is available, and CI tier admission permits execution.
- Do not use `human-gate` or `blocked-human` labels as task-admission conditions.
- A blocked external prerequisite affects only the dependent operation; continue independent research, design, software, simulation, and documentation work.

## Decision quality
- Agents may make engineering, architecture, algorithm-design, protocol, and research decisions without owner yes/no attestations.
- Material decisions require authoritative sources, exact versions, alternatives, trade-offs, assumptions, uncertainty, an ADR, acceptance criteria, tests, and a review of failure modes.
- Never operationalize a decision beyond the evidence level established. A literature-backed design is not physical validation; a simulation is not a clinical result.
- External ethics/consent/data-owner/legal approvals and procurement/payment authorization remain prerequisites for the corresponding real-world actions.

## Execution and integration
- Preserve task DAG ordering, exclusive path ownership, bounded concurrency, and exact task scope.
- Run the relevant tests before requesting hosted CI. Record NOT RUN / UNVERIFIED honestly when execution is unavailable.
- The canonical merge path is `tools/merge.sh`; require exact-head CI, supervisor T0 evidence, dependency closure, ADRs, and mergeability.
- No peer-review runner is used. No delegated owner attestation or approval scope is required.
- Report objective status separately from shared integration readiness; continue safe independent objectives.
