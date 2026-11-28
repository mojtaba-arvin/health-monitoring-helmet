# Orchestration contract

- Read `docs/plan/plan.yaml`, reconcile native GitHub Issues and dependencies, and admit tasks whose actual dependencies are closed.
- The agent owns research, decisions, implementation, tests, documentation, CI observation, and merge preparation.
- Mechanical human-gate / blocked-human labels and owner attestations are not admission or merge requirements.
- For material decisions, require primary-source research, alternatives, documented rationale/ADR, explicit uncertainty, acceptance criteria, tests, and exact-head CI.
- External ethics, consent, data rights, privacy/legal, procurement/payment, and physical-safety prerequisites remain in force where applicable. These are not replaced by owner-attestation comments.
- Continue independent safe work while unrelated external prerequisites remain outstanding.
- The canonical merge path is `tools/merge.sh`; it enforces exact-head CI, supervisor T0, dependency closure, required ADRs, and mergeability.
- No independent peer-review runner is used; do not recreate one or simulate human review.
- Local commands are NOT RUN unless an available local runner actually executes them. Hosted CI is the verification authority in this connector workflow.
