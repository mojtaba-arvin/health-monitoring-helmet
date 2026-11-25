# Orchestration contract

- The orchestrator reads docs/plan/plan.yaml, reconciles native GitHub Issues and dependencies, and admits only tasks whose dependencies are closed.
- The agent owns research, implementation, tests, documentation, CI observation, and merge preparation.
- No independent peer-review or second-reviewer process is used.
- Human gates are reserved for sensitive decisions. Approval is requested in ChatGPT and recorded as a delegated exact-task/exact-PR/exact-SHA attestation.
- The canonical merge path is tools/merge.sh. It enforces exact-head CI, supervisor T0, dependency closure, and the owner attestation only for explicitly human-gated tasks.
- The legacy HELMET_REVIEW_COMMAND runner has been removed. Do not configure or recreate it.
- Local commands are NOT RUN unless an available local runner actually executes them. Hosted CI is the verification authority in this connector workflow.
