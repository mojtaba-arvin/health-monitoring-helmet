# Orchestration contract

- The orchestrator reads `docs/plan/plan.yaml`, reconciles native GitHub Issues and dependencies, and admits only tasks whose dependencies are closed.
- The supervisor owns scheduling, queue continuation, CI observation, exact-head verification, and integration. Each worker owns exactly one Issue/task and its declared paths.
- Run up to three real, isolated native workers concurrently, only for ready tasks with disjoint paths and distinct parallel groups. The runtime rejects higher concurrency; do not simulate worker launches or identities.
- Each worker follows [WORK-PACKAGE-EXECUTION.md](../spec/WORK-PACKAGE-EXECUTION.md): sustain useful progress through its authorized task, target 5–10 meaningful work/check items when scope supports it, and use a 30-minute productive-work budget as a planning target rather than a hard runtime promise.
- A blocked sub-item does not stop independent safe work in the same task. A blocked task does not stop other ready tasks in the supervisor queue. Workers emit structured progress checkpoints; the supervisor requires evidence-backed blockers and continues dispatching other ready tasks after a worker stop/failure rather than aborting the queue at the first failed batch.
- CI is asynchronous: after a worker submits its draft PR and supervisor T0 evidence, continue other ready tasks rather than idling for hosted CI. Reconcile CI failures as repair work; merge remains gated on exact-head required checks.
- No independent peer-review or second-reviewer process is used. Human gates are reserved for sensitive decisions. Approval is requested in ChatGPT and recorded as a delegated exact-task/exact-PR/exact-SHA attestation.
- Human-gated tasks remain preparation-only. No normative decision, external action, procurement, data collection, participant activity, T4 experiment, or publication occurs before the applicable approval.
- The canonical merge path is `tools/merge.sh` via `.github/workflows/authorized-merge.yml`. It enforces exact-head CI, supervisor T0, dependency closure, and the owner attestation only for explicitly human-gated tasks.
- The peer-review runner and its configuration have been removed; do not recreate them.
- Local commands are NOT RUN unless an available local runner actually executes them. Hosted CI is the verification authority in this connector workflow.
