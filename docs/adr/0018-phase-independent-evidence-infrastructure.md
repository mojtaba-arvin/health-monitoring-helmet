# ADR 0018: Phase-independent evidence infrastructure with runtime milestone gates

- Status: Accepted
- Date: 2026-11-28
- Deciders: Repository owner-authorized engineering agent under Issue #174
- Related: ADR 0017, Issue #85, M5-ENTRY, M5-ETHICS, M5-PREREG

## Context

The M5 GitHub Release evidence workflow is a T1 software-infrastructure task. It implements an allow-list, manifest and checksum validation, secret/raw-data rejection, and a least-privilege manual publisher. Writing and testing that infrastructure does not collect data, execute an experiment, publish a release, or make a scientific claim.

The previous plan made the implementation task depend directly on M5-ENTRY. M5-ENTRY depends on M4-GATE, so this dependency prevented safe infrastructure development until hardware readiness was complete. That conflates implementation readiness with permission to use the workflow.

## Decision

Introduce an explicit `phase_independent` plan property for narrowly scoped infrastructure tasks. A phase-independent task:

- Must be pathful T1 infrastructure.
- Must have `research=false`, `evidence_required=false`, and `human_gate=false`.
- Must declare `runtime_gate` as the exact entry task for its milestone.
- May be implemented and CI-verified before that milestone entry is complete.
- Must not execute or publish the gated activity until the named runtime gate is accepted. The runtime gate is evaluated on every manual release dispatch; mergeability of the infrastructure PR is not evidence that the gate is open.

M5-RELEASE-WORKFLOW is phase-independent and names M5-ENTRY as its runtime publication gate. It depends on the completed plan and evidence-manifest foundations plus the plan-policy task in Issue #174.

The workflow must fail closed if M5-ENTRY is not accepted. For physiological/confirmatory evidence it must additionally require completed M5-ETHICS and M5-PREREG tasks, valid signed/timestamped protocol provenance, and manifest-verified ethics/data-rights metadata. These are external research prerequisites, not owner-attestation ceremonies. M5-EXPERIMENT remains transitively gated by M5-ENTRY through M5-PREREG/M5-ETHICS and also depends on the release workflow.

## Alternatives considered

1. **Keep the M5-ENTRY implementation dependency.** Safest mechanically, but unnecessarily blocks T1 infrastructure that cannot perform an experiment or publish without its runtime gate.
2. **Remove M5-ENTRY from all M5 work.** Rejected; it would weaken milestone sequencing and could permit research before hardware readiness.
3. **Allow an explicit T1-only phase-independent exception with a mandatory runtime gate.** Selected; it separates safe code preparation from permission to execute/publish and is enforced by plan validation and workflow tests.

## Consequences

- The plan validator and seeder must preserve and test the explicit runtime gate.
- The native dependency for Issue #85 is reconciled to the completed infrastructure prerequisites; M5-ENTRY remains enforced by the release workflow at runtime.
- M5-ENTRY, ethics, consent, data-owner permission, privacy/legal requirements, and signed/timestamped confirmatory preregistration remain mandatory where applicable.
- No raw human data, recordings, restricted datasets, credentials, tokens, private keys, or unsupported scientific claims may be published.
- GitHub Releases remain distribution endpoints, not immutable backups.
