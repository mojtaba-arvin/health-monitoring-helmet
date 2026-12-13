# ADR 0025 — Shared plan-registry path ownership

- **Status:** ACCEPTED — EVIDENCE-BASED GOVERNANCE DECISION
- **Date:** 2026-12-13
- **Issue:** #550
- **Decision method:** Agent-owned decision under ADR 0017
- **Scope:** Path-ownership validation for the canonical execution-plan registry and its seed tests

## Context

The task graph correctly rejects overlapping exclusive paths unless a transitive dependency orders the tasks. That rule protects implementation files from parallel edits and MUST remain strict.

Two files are different:

- `docs/plan/plan.yaml` is the canonical shared task registry. Every task must be represented there, and task status/dependency/provenance updates necessarily touch it.
- `tests/test_seed_plan.py` validates the shared plan registry and its seeding contract. It is also updated by plan changes across otherwise independent work packages.

Treating these two registry files as exclusive task-owned paths creates artificial dependencies between unrelated tasks. During Issue #550, the validator reported an overlap with M4-POWER-HIL #195 solely because both task records include `docs/plan/plan.yaml`. Adding that edge would make independent governance/software work wait for physical hardware, contrary to the M0–M5 independence rule. Removing the registry paths from task declarations would hide real plan/test changes and weaken traceability.

## Decision

1. **The exact paths `docs/plan/plan.yaml` and `tests/test_seed_plan.py` are shared registry paths, not exclusive task-owned paths.** They are excluded from the exclusive path-overlap graph while remaining subject to canonical path validation, plan schema validation, seed tests, and exact-head CI.

2. **No dependency edge is required solely because two tasks update these shared registry paths.** A task MUST NOT add a dependency on an unrelated or externally gated task only to serialize changes to the plan registry or its seed tests.

3. **All other paths remain exclusive.** Any overlap between source, implementation, specification, evidence, workflow, or other test paths still requires a transitive dependency path. The existing ordinary-overlap rejection remains mandatory.

4. **Parent-directory ownership remains exclusive.** A task cannot claim a parent directory such as `docs/plan/` or `tests/` as an exclusive path because it would subsume a shared registry path. Tasks must continue to declare narrow, canonical paths.

5. **Changes to the shared registry still require an Issue-owned task and PR.** The PR must include the corresponding plan/test updates, pass `validate_plan(..., require_issue_mapping=True)`, run seed-plan tests, and pass exact-head CI. This decision does not permit direct pushes or untracked plan edits.

## Implementation

- `tools/task_graph.py` defines the exact shared registry path allow-list and omits only those exact files from exclusive overlap ownership.
- `tests/test_task_graph.py` proves that independent tasks may share these registry files without dependency edges, while ordinary overlapping paths still fail and parent-directory claims are rejected.
- `AGENT-CONTRACT.md` records the shared-path exception and preserves strict ownership for all other paths.

## Consequences

- Independent software, documentation, and governance work is not blocked by a pending physical task solely because both update the central plan registry.
- Source/implementation path conflicts remain fail-closed.
- No M4 hardware gate, M5 ethics gate, or scientific prerequisite is weakened or bypassed.
- The M5-ETHICS ADR path is reserved as `docs/adr/0027-ethics-and-data-rights.md`; ADR 0025 is this path-ownership decision.

## Alternatives considered

- **Add a dependency on M4-POWER-HIL #195.** Rejected: it would make independent documentation work wait for physical hardware for no technical reason.
- **Remove plan and seed-test paths from task declarations.** Rejected: it would hide shared-registry changes rather than model them explicitly.
- **Disable path-overlap validation globally.** Rejected: it would weaken protection against genuine parallel source/implementation conflicts.
- **Allow arbitrary shared paths.** Rejected: only the two exact registry paths above are shared; all other overlaps remain ordered.

## Evidence references

- Issue #550 — governance/evidence reconciliation task.
- M4-POWER-HIL #195 — physical task that must not block unrelated registry edits.
- `tools/task_graph.py` and `tests/test_task_graph.py` — executable enforcement and regression tests.
- ADR 0017 — evidence-backed agent decision authority.
