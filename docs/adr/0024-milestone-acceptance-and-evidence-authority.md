# ADR 0024 — Milestone acceptance authority and evidence inventory

- **Status:** ACCEPTED — EVIDENCE-BASED GOVERNANCE DECISION
- **Date:** 2026-12-13
- **Issue:** #550
- **Decision method:** Agent-owned decision under ADR 0017
- **Scope:** M0–M5 milestone gate semantics and the relationship between the plan DAG, GitHub Issues, ACCEPTANCE.md, COVERAGE-MATRIX.md, and STATUS.md

## Context

The canonical engineering specification currently says that all M0 acceptance rows must be satisfied and that every milestone closes only after acceptance rows and a STATUS update are recorded. That wording conflicts with the accepted M0 decision and the live gate record:

- Issue #4 explicitly excludes acceptance reconciliation as an M0 exit gate.
- The canonical `M0-CLOSEOUT` plan task says acceptance reconciliation is not an M0 exit gate.
- Issue #51 is closed after its declared acceptance test and dependencies passed. Its completion comment records PR #99 exact-head `ci-pr / t1` success on `bcb8abdcb0f0e438fd5d54d7a18db246295f6e1d`, 177 tests passing, and merge commit `d4935af5d71f483454f77b7d875ba9c63b64114f`.
- AGENT-CONTRACT.md and AGENT-READINESS.md say M0 is complete and must not be reopened for acceptance reconciliation.
- `docs/STATUS.md` is a dated historical snapshot, not the live status ledger.

The later milestone gates also distinguish implementation verification from broader product acceptance:

- M1-GATE #65 is closed after the software-only evaluation evidence in run #46863264729 and evidence PR #296 (merge `2cbc4f448da81bbe27d8cef143144d09a5ff7eda`). The indexed M1 manifests are implementation-verification records, not physiological validation.
- M2-GATE #71 is closed after exact-source Tier 2 run #48824617469 and evidence publication PR #476 (merge `4ca3e96f525b62647fac24e8228bc6ec284e320b`). This is emulator/software evidence, not physical HIL.
- M3-GATE #77 is closed after software-only Gateway and Dashboard/E2E evidence, including runs #48836166495 and #48839746524 and evidence PRs #488/#489. This does not authorize human-data collection or imply legal, clinical, physical, or production acceptance.
- M4-GATE #81 remains open and depends on physical tasks #80, #195, and #196.
- M5-ENTRY #82 remains open and depends on M4-GATE #81; ethics, consent, data rights, preregistration, and scientific evidence remain separate prerequisites.

## Decision

1. **The canonical executable gate is the milestone task in `docs/plan/plan.yaml` and its linked GitHub Issue dependency graph.** A milestone closes only when that task's declared acceptance tests pass, its native dependencies are closed, and all evidence, CI, ADR, and external prerequisites explicitly required by that task are satisfied.

2. **`docs/spec/ACCEPTANCE.md` is a criterion/evidence inventory, not a second or hidden milestone gate.** Its checkboxes record whether the stated evidence exists. An unchecked broad-inventory row remains unproven or outside the current gate; it does not independently reopen a closed milestone. A row intended to block a milestone MUST be represented in that milestone's plan task acceptance criteria and GitHub Issue dependencies.

3. **M0 remains accepted and MUST NOT be reopened for acceptance reconciliation.** Its exit is the closed `M0-CLOSEOUT` task / Issue #51 and its declared evidence. This decision does not claim that every broader product, hardware, scientific, or external prerequisite is satisfied.

4. **M1, M2, and M3 acceptance is limited to the exact implementation scope of their accepted gates.** M1 software tests do not establish physiological accuracy; M2 Renode does not establish physical firmware/HIL behavior; M3 local synthetic-only Gateway/Dashboard evidence does not establish legal authorization, human-data rights, clinical validity, or production readiness.

5. **M4 remains gated on physical evidence.** Software-only work may proceed independently, but simulator/HAL/Renode evidence cannot replace the identified physical assembly, real-driver conformance, power/brownout, optical-link, calibration, and physical evidence required by #80, #195, and #196. M4-GATE #81 remains the sole M4 exit gate.

6. **M5 MUST NOT enter before M4-GATE #81 passes.** M5-ENTRY #82, ethics/data-rights #83, preregistration #84, T4 experiment #86, paper #87, and M5-GATE #88 retain their existing dependency order. This ADR grants no permission for participant activity, human-data collection/export, or confirmatory experimentation.

7. **`docs/STATUS.md` remains an archived historical snapshot.** Do not update it as a routine live-status ledger. Current status is derived from live GitHub Issues, PRs, workflow runs, the plan DAG, and the append-only evidence registry/index.

8. **No release or scientific claim follows from this ADR.** A GitHub Release may be published only under its separate allow-list and evidence acceptance contract; no Release is created by this decision.

## Consequences

- ENGINEERING.md and ACCEPTANCE.md must describe the gate/inventory distinction consistently.
- COVERAGE-MATRIX.md must report current evidence and distinguish implementation, hardware, and scientific validation.
- The M5-ETHICS task path must not collide with the existing ADR 0011 IrDA SIR decision; its future ADR path is reserved as `docs/adr/0027-ethics-and-data-rights.md`.
- Tests must prevent the known stale gate, visibility, evidence, and ADR-path statements from returning.
- No M0, M1, M2, or M3 gate is reopened; no M4 or M5 gate is bypassed.

## Alternatives considered

- **Treat every unchecked ACCEPTANCE.md box as a hidden gate.** Rejected: this contradicts Issue #4, the M0-CLOSEOUT task, Issue #51's accepted completion, and AGENT-CONTRACT.md. It would retroactively reopen M0 without an authorized gate change.
- **Treat STATUS.md as the live status source.** Rejected: it is explicitly an archived snapshot and is superseded by live Issues, the plan DAG, workflow evidence, and the evidence registry.
- **Infer later validation from software CI.** Rejected: implementation, hardware, and scientific evidence remain separate states under the coverage matrix and evidence contract.

## Evidence references

- Issue #4 — M0–M5 authorization and explicit exclusion of acceptance reconciliation from M0 exit.
- Issue #51 — M0-CLOSEOUT completion evidence and exact PR #99 T1 run.
- Issue #65 — M1-GATE completion evidence and PR #296.
- Issue #71 — M2-GATE completion evidence and Tier 2 run #48824617469 / PR #476.
- Issue #77 — M3-GATE completion evidence and runs #48836166495 / #48839746524 / PRs #488/#489.
- Issues #80, #81, #82, #83, #84, #86, #87, #88, #195, and #196 — current physical and scientific dependency gates.
- ADR 0017 — evidence-backed agent decision authority.
