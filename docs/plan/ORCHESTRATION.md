# Plan execution notes

This file is the plan-specific entry point. It deliberately reuses [AGENT-ORCHESTRATION.md](../spec/AGENT-ORCHESTRATION.md) and [AGENT-READINESS.md](../spec/AGENT-READINESS.md) instead of duplicating their role, security, review, and evidence rules.

## Canonical graph

- Machine-readable plan: [plan.yaml](plan.yaml), encoded as JSON-compatible YAML so the seeder needs no third-party parser.
- Normative requirements: [ENGINEERING.md](../spec/ENGINEERING.md).
- Milestone exits: [ACCEPTANCE.md](../spec/ACCEPTANCE.md).
- Human-owned decisions: [HUMAN-GATES.md](../spec/HUMAN-GATES.md).

## Ready-set rule

A task is eligible only when all dependency Issues are closed, its human gate is not pending, its area is not labelled `blocked-human`, and its owned paths do not overlap any in-progress task. Research dependencies must be merged before dependent implementation. Contract paths are serialization points.

## CI-slot and merge rules

The orchestrator is a single controller, not a distributed agent runtime. It reads live Actions runs before admitting a PR and respects CI mode and slot policy. A local JSON state file alone is not a distributed semaphore. Skipped, cancelled, stale-SHA, and unavailable billing data are never success. Merge sweeps are serialized and must invoke the repository merge script after exact-head, check, review, human-gate, and mergeability validation; they must not call the GitHub merge API directly.

## Execution boundary

The repository can schedule and queue tasks, but this GitHub connection does not provide subagent spawning or isolated worktree execution. The controller must report that limitation instead of claiming autonomous parallel implementation.
