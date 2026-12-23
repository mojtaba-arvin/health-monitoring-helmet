# Plan orchestration entry point

The authoritative task graph is [plan.yaml](plan.yaml). Current execution status, ownership, dependencies, and integration state come from live GitHub Issues, native blockedBy relationships, PRs, branches, and Actions.

This file intentionally avoids duplicating policies or maintaining a second status ledger. Use the canonical sources:

- [Agent orchestration contract](../spec/AGENT-ORCHESTRATION.md)
- [Branch lifecycle governance skill](../../skills/branch-lifecycle-governance/SKILL.md)
- [CI admission and budget controls](../spec/CI-BUDGET-CONTROLS.md)
- [Repository agent contract](../../AGENTS.md)

Only update the task DAG when scope, path ownership, acceptance, or dependencies change. Do not add a dated status snapshot for routine progress.

## Canonical task graph storage

The canonical `plan.yaml` is the plan entry point and stores epic metadata plus an ordered list of task fragments. Base task records live in `tasks/core-tasks-01.json` through `tasks/core-tasks-03.json` so every tracked blob remains below the 200 KiB repository limit. `tools.task_graph.load_plan` expands these fragments in order before validation and seeding. When the seeder updates issue metadata, `tools/seed-plan.py` writes each updated task back to its original fragment and keeps the entry-point `tasks` array empty; it must never flatten the expanded graph back into `plan.yaml`. Before merging plan-registry changes, run the plan seeder in dry-run mode and verify that the expanded task graph is complete while canonical writes remain fragment-preserving.

For plan-related pull requests in lean CI mode, apply both `ci-allow` and `ci-slot-1` so Docs Check and exact-head T1 validation are admitted. Keep `plan.yaml` and every task fragment below 200 KiB. Add or update base task records in the ordered core fragments; do not repopulate the top-level `tasks` array or weaken the blob-size guard. Preserve task order, IDs, dependencies, and all metadata when splitting or moving records.

## Sustained worker execution

- The supervisor owns scheduling, queue continuation, CI observation, exact-head verification, and integration. Each worker owns exactly one Issue/task and its declared paths.
- Dispatch at most three actual isolated native workers concurrently, only for ready tasks with disjoint paths and distinct parallel groups. Reject higher concurrency; never simulate worker launches or identities.
- Workers follow [WORK-PACKAGE-EXECUTION.md](../spec/WORK-PACKAGE-EXECUTION.md): target approximately 30 minutes of productive work and 5–10 meaningful items where scope supports it; these are planning targets, not runtime guarantees.
- A blocked sub-item does not stop independent safe work in the same task. A blocked task does not stop other ready tasks. The supervisor continues the queue after worker failure and records evidence-backed stop reasons.
- Require structured progress checkpoints after meaningful work, before blocked stops, and before host checkpoints. Preserve branch/worktree state and exact resume actions.
- Human-gated work remains preparation-only where the task declares that gate. Never operationalize external approvals, procurement, participant activity, T4 experiments, or publication without the applicable authorization.
- Hosted CI is asynchronous: continue other ready tasks while prior PRs wait for CI. A failed CI run becomes a concrete repair task tied to its exact run and SHA.
