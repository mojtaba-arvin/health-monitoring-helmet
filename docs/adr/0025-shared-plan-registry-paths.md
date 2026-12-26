# ADR 0025 — Shared coordination-path ownership

- **Status:** ACCEPTED — AMENDED BY ISSUE #1298
- **Date:** 2026-12-26 (amendment; original decision 2026-12-13)
- **Issue:** #550; amendment #1298
- **Decision method:** Agent-owned decision under ADR 0017
- **Scope:** Exact shared coordination paths, canonical plan fragments, workspace manifests, and graph-regression surfaces

## Original decision (Issue #550, 2026-12-13)

## Context

The task graph correctly rejects overlapping exclusive paths unless a transitive dependency orders the tasks. That rule protects implementation files from parallel edits and MUST remain strict.

Two files are different:

- `docs/plan/plan.yaml` is the canonical shared task registry. Every task must be represented there, and task status/dependency/provenance updates necessarily touch it.
- `tests/test_seed_plan.py` validates the shared plan registry and its seeding contract. It is also updated by plan changes across otherwise independent work packages.

Treating these two registry files as exclusive task-owned paths creates artificial dependencies between unrelated tasks. During Issue #550, the validator reported an overlap with M4-POWER-HIL #195 solely because both task records include `docs/plan/plan.yaml`. Adding that edge would make independent governance/software work wait for physical hardware, contrary to the M0–M5 independence rule. Removing the registry paths from task declarations would hide real plan/test changes and weaken traceability.

## Decision

1. **The exact paths `docs/plan/plan.yaml` and `tests/test_seed_plan.py` are shared registry paths, not exclusive task-owned paths.** They are excluded from the exclusive path-overlap graph while remaining subject to canonical path validation, plan schema validation, seed tests, and exact-head CI.

2. **No dependency edge is required solely because two tasks update these shared registry paths.** A task MUST NOT add a dependency on an unrelated or externally gated task only to serialize changes to the plan registry or its seed tests.

3. **At the time of the original decision, all other paths remained exclusive.** The bounded additions approved by the 2026-12-26 amendment below are the only exceptions; every other overlap still requires a transitive dependency path.

4. **Parent-directory ownership remains exclusive.** A task cannot claim a parent directory such as `docs/plan/` or `tests/` as an exclusive path because it would subsume a shared registry path. Tasks must continue to declare narrow, canonical paths.

5. **Changes to the shared registry still require an Issue-owned task and PR.** The PR must include the corresponding plan/test updates, pass `validate_plan(..., require_issue_mapping=True)`, run seed-plan tests, and pass exact-head CI. This decision does not permit direct pushes or untracked plan edits.


## Amendment (Issue #1298, 2026-12-26)

### Evidence and decision

The original two-path decision remains valid but no longer describes the complete executable coordination set. Subsequent plan-fragment, workspace, and graph-regression work added narrowly scoped exceptions in `tools/task_graph.py`. Leaving those exceptions undocumented would make the ADR, agent contract, and validator disagree. Retrofitting dependencies between every independent task that updates the central graph validator or its regression suite would serialize unrelated work without protecting an exclusive product interface.

The current shared coordination set is therefore explicitly bounded to these **six exact files**:

- `Cargo.toml` and `Cargo.lock`: workspace-root dependency manifests only; crate-local manifests remain exclusive.
- `docs/plan/plan.yaml` and `tests/test_seed_plan.py`: canonical plan registry and its seed contract.
- `tools/task_graph.py` and `tests/test_task_graph.py`: the central task-graph validator and its focused regression suite.

The only shared path namespace is the direct-child JSON fragment set:

- `docs/plan/tasks/<lowercase-hyphenated-name>.json`

A fragment must be a direct child of `docs/plan/tasks/`, have a lowercase alphanumeric/hyphen basename, and end in `.json`. Nested paths, Markdown files, arbitrary extensions, hidden names, and other files under `docs/plan/tasks/` are **not** shared.

### Amended decision

1. `SHARED_REGISTRY_PATHS` MUST equal the six exact files listed above. `SHARED_REGISTRY_PREFIXES` MUST contain only `docs/plan/tasks/`, and the matcher MUST accept only direct-child lowercase/hyphenated JSON fragments.
2. These exact coordination surfaces are not exclusive task-owned paths. A dependency edge is not required solely because two tasks update one of them. This exception does not imply concurrent writes are conflict-free: normal PR review, merge conflict resolution, focused tests, documentation validation, and exact-head CI remain mandatory.
3. All other paths remain exclusive. Source, implementation, specification, evidence, workflow, ordinary test, and nested task-fragment overlaps require a transitive dependency path. No arbitrary directory or prefix is shared.
4. Parent-directory ownership remains rejected. In particular, `Cargo/`, `docs/plan/`, `docs/plan/tasks/`, `tests/`, and `tools/` are not shared paths and cannot be claimed as broad task paths.
5. The shared set is a coordination exception, not a way to conceal real dependencies or bypass path review. Task records MUST still declare the exact files they modify.

### Alternatives considered in the amendment

- **Add a dependency chain for every task that touches the graph validator/test.** Rejected: these are central governance surfaces updated by otherwise independent tasks; artificial edges would serialize unrelated implementation and hardware work.
- **Remove graph or workspace paths from task declarations.** Rejected: that would hide real modifications rather than make the coordination policy explicit.
- **Share all of `tools/`, `tests/`, `docs/plan/tasks/`, or all Cargo manifests.** Rejected: the exception is limited to the six exact files and direct-child JSON task fragments described above.
- **Keep the code-only exceptions undocumented.** Rejected: policy, contract, validator, and tests must describe the same set.


## Implementation

- `tools/task_graph.py` defines the six exact shared coordination files and the bounded direct-child task-fragment matcher; no other path is exempt.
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
- **Allow arbitrary shared paths.** Rejected: only the exact files and the one narrowly bounded task-fragment namespace in the amendment below are shared; all other overlaps remain ordered.

## Evidence references

- Issue #550 — governance/evidence reconciliation task.
- M4-POWER-HIL #195 — physical task that must not block unrelated registry edits.
- `tools/task_graph.py` and `tests/test_task_graph.py` — executable enforcement and regression tests.
- ADR 0017 — evidence-backed agent decision authority.
