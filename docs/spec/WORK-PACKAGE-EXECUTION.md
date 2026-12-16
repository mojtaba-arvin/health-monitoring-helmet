# Work-package execution contract

## Purpose

This contract makes worker execution sustained, evidence-driven, and queue-aware. It supplements (and never overrides) the canonical engineering specification, milestone DAG, human gates, safety rules, task path ownership, and merge controls.

## Supervisor and worker boundaries

- The supervisor is the queue owner. It reads the live task plan, Issues, PRs, branch heads, CI state, and native dependency edges before dispatch.
- Each worker owns exactly one assigned Issue/task, its acceptance criteria, and its declared paths. A worker must not take work from another Issue or edit another task's paths to make its session appear productive.
- Dispatch at most three actual isolated worker processes concurrently, only when the host has a configured `HELMET_AGENT_COMMAND` runner and the tasks have disjoint paths and distinct parallel groups. If the runner is absent, report that no worker runtime is configured; never simulate a worker.
- The supervisor retains cross-task integration, queue scheduling, exact-head T0, CI reconciliation, and any authorized merge operation.

## Runner environment contract

The supervisor passes the policy to the configured `HELMET_AGENT_COMMAND` process through `HELMET_WORK_PACKAGE_POLICY`, `HELMET_WORK_PACKAGE_BUDGET_MINUTES`, `HELMET_WORK_PACKAGE_TARGET_ITEMS`, `HELMET_WORK_PACKAGE_CONTINUE_INDEPENDENT`, `HELMET_WORK_PACKAGE_REQUIRE_EVIDENCE`, `HELMET_WORK_PACKAGE_CHECKPOINT_POLICY`, and `HELMET_WORK_PACKAGE_STOP_CONDITIONS`. Human-gated tasks additionally receive `HELMET_HUMAN_GATE=1`, `HELMET_PREPARE_ONLY=1`, and `HELMET_PROPOSAL_ONLY=1`; these flags are never cleared by the sustained-work policy.

## Sustained execution budget

- Plan for approximately 30 minutes of productive work per worker session when the host permits. This is a work budget, not a sleep, wait, timeout, or wall-clock guarantee.
- Aim for 5–10 meaningful implementation, investigation, test, documentation, or verification items within the assigned task when its scope supports that amount. A small or narrowly scoped task may legitimately have fewer; never pad a queue or invent scope.
- Do not stop at the first failed command, missing optional tool, or blocked sub-item. Diagnose the failure, try safe alternatives, add or improve tests, inspect adjacent code within the assigned paths, and complete all independent acceptance items.
- Continue until the assigned task's authorized acceptance work is exhausted, every remaining item is blocked by a named external/human/dependency gate, or the host requires a checkpoint. If interrupted, preserve the branch/worktree and record the exact next action; never discard dirty work automatically.
- A worker may not expand its scope to reach the time or item target. Safety, milestone, human, T4, CI admission, and path ownership gates always take precedence.

## Progress and evidence

Workers MUST maintain a compact execution ledger during the session and emit a structured `progress_checkpoint` in the final report, including a non-empty `checkpoints` history with one entry per meaningful work checkpoint:
1. Objective and linked Issue.
2. Acceptance items completed, in progress, and remaining.
3. Concrete code/docs/tests changed and why.
4. Commands actually run and their real exit status; distinguish NOT RUN, FAILED, SKIPPED, and PASSED.
5. Current branch and full commit SHA; draft PR number and exact head SHA when created.
6. Each blocker as a structured record with non-empty `gate`, `evidence`, `acceptance_item`, and `next_action` fields.
7. A non-empty checkpoint summary, explicit stop reason (`acceptance_exhausted`, `blocked`, or `host_checkpoint`), and a resume/next action.

Record a checkpoint after each meaningful work item, before declaring a task blocked, and before yielding to a host checkpoint. The supervisor rejects a missing or malformed checkpoint, an empty checkpoint history, a blocked stop without evidence-backed blockers, a blocked stop that fails to account for every remaining acceptance item, or an acceptance-exhausted stop that still lists remaining work. A host checkpoint must preserve the branch/worktree and identify the exact next action. These records are progress evidence, not proof of test execution or integration readiness.

The final worker report must distinguish implementation progress from integration readiness. A draft PR, worker assertion, local test, supervisor T0, hosted CI, milestone acceptance, human approval, hardware verification, and scientific validation are different evidence. Never collapse them into a single "done" claim.

## Queue continuation and asynchronous CI

- The supervisor must continue dispatching independent ready tasks while earlier PRs wait for hosted CI. Do not wait synchronously for CI when another safe, ready task exists.
- A CI failure becomes a concrete repair item tied to the exact failed run and SHA. Re-run only after a corrective change or an explicitly justified retry; do not report a transient wait as a task blocker.
- A dependency-blocked task remains queued with the exact dependency Issue. Its blocker does not suppress unrelated ready tasks.
- When no agent-owned work remains, report the exact state: awaiting human decision, waiting for dependency, waiting for CI, host checkpoint, or queue drained. Never claim queue completion while a ready task remains.

## Helmet-specific non-negotiable controls

- The plan DAG and native GitHub blockedBy relationships are authoritative. Never bypass milestone ENTRY/EXIT tasks or remove dependencies to avoid path conflicts.
- Path ownership is exclusive across unrelated tasks. Shared contract/protocol paths remain serialized and require the repository's ADR and golden-test rules.
- Human-gated workers are preparation-only. They may research and prepare implementation proposals but cannot operationalize decisions, procure hardware, collect participant data, sign/timestamp protocols, execute T4 experiments, create final scientific results, or publish claims.
- T4 execution remains exclusive to the dedicated fail-closed evidence workflow after every required approval and protocol/data-rights/ethics gate.
- No health data, raw recordings, restricted datasets, credentials, private research plans, budgets, prompts, or agent conversations may enter Git, Actions artifacts, or Releases.
- Simulation is software implementation verification only; it is not physiological accuracy, hardware, or scientific validation.
- Preserve exact-head supervisor T0 evidence, required hosted CI, and the sole `tools/merge.sh` / `.github/workflows/authorized-merge-v2.yml` merge path. Never use a direct merge API or push to `main`.

## Stop conditions

A worker may report BLOCKED only when every remaining acceptance item is blocked by a named gate/dependency and the checkpoint records authoritative evidence, affected item, and next action for each blocker. A failed sub-step is not a task-level blocker when other acceptance work remains. A missing runtime is a supervisor dispatch limitation, not evidence that the underlying engineering task is blocked. A worker may report acceptance-exhausted only when no authorized acceptance item remains; the supervisor validates the checkpoint structure and separately validates the PR, exact head, T0, CI, and governance gates. A host checkpoint is not a task failure or completion: preserve work and report an exact resume action.
