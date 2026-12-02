# Plan orchestration entry point

The authoritative task graph is [plan.yaml](plan.yaml). Current execution status, ownership, dependencies, and integration state come from live GitHub Issues, native blockedBy relationships, PRs, branches, and Actions.

This file intentionally avoids duplicating policies or maintaining a second status ledger. Use the canonical sources:

- [Agent orchestration contract](../spec/AGENT-ORCHESTRATION.md)
- [Branch lifecycle governance skill](../../skills/branch-lifecycle-governance/SKILL.md)
- [CI admission and budget controls](../spec/CI-BUDGET-CONTROLS.md)
- [Repository agent contract](../../AGENTS.md)

Only update the task DAG when scope, path ownership, acceptance, or dependencies change. Do not add a dated status snapshot for routine progress.
