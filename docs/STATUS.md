# Project status

Last updated: 2026-11-24  
Canonical source: docs/spec/ENGINEERING.md  
Current owner authorization: M0–M5 planning and implementation, recorded in Issue #4 comment on 2026-11-24 and ADR 0014. This does not waive milestone entry/exit gates or any human gate.

## Repository baseline

- Main HEAD at last live check: 2a1191e05b6ba69ac0f950b3b7da9cc83e40ffdc.
- Merged foundation PRs: #15 (agent DAG/orchestration contract), #18 (previous single-active T1 policy), #20 (sanitized evidence manifest schema/validator).
- PR #21 remains Draft, not merged. Its T1 run #56 passed on exact head c912422545033ce65e54405f9c8101290624aed4.
- PR #31 is Draft and currently based on agent/4-orchestrator-core-clean; it consolidates the plan seeder, orchestrator/worker adapter, merge gate, budget guard, CI slot policy, experiment preflight, and acceptance hardening. Latest SHA is maintained by the live PR, not this snapshot.
- The plan on the PR #31 branch contains six milestone epics and 48 tasks. It is not on main and has not been seeded into GitHub Issues; just plan has not been executed.

## Verification

- Existing merged T1 evidence is limited to the exact PR runs listed above; it does not verify the new PR #31 code.
- PR #31 remains Draft. T0 (just check) has not been executed in this connector session; no T1 run has been requested for its draft head.
- CI minutes used: UNVERIFIED. Current vars.CI_MODE: UNVERIFIED in this session. No live billing endpoint call or authenticated repository-variable read has been performed.
- The budget guard implementation is in PR #31; owner scope/cap, billing token permission, fallback approval, and CI_MODE write permission remain human-gated in M0-BUDGET-OWNER.
- A real worker requires HELMET_AGENT_COMMAND and an isolated worktree runner. Neither is configured in this connector session.

## Domain implementation

No production helmet-domain implementation is claimed. Rust physiological algorithms, sensor adapters, protocol codec, firmware, simulator, PyO3 binding, evaluation pipeline, gateway, dashboard, HIL, and scientific validation remain NOT_STARTED or decision-gated. Simulation cannot be labelled physiological validation.

## Human gates and external dependencies

- M0: budget scope/cap/billing permissions; private evidence archive and restore; repository Administration settings; blind onboarding in a separate clean session.
- M1: sensor contracts, dataset licences/redistribution, algorithm acceptance, alert thresholds/debounce/hysteresis.
- M2: MCU and protocol decisions.
- M3: privacy, retention, access and deletion policy.
- M4: physical board/sensors and HIL access.
- M5: ethics/data approval, confirmatory preregistration, final paper claims.
- Research workers may prepare proposals marked AWAITING-HUMAN; no proposal is treated as approval or merged by the orchestrator.

## Current state

STATE: IMPLEMENTATION-IN-PR  
Do not report CI minutes, budget utilization, medical accuracy, fall-detection performance, battery life, or hardware verification without retained evidence and exact SHA/run references.
