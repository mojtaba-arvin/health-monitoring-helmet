# ADR 0017: Evidence-based agent decisions without mechanical owner gates

- Status: Accepted
- Date: 2026-11-28
- Decision authority: repository owner instruction in the 2026-11-28 governance change
- Scope: engineering decisions, research decisions, task admission, worker execution, PR integration, and evidence provenance
- Supersedes: the owner-attestation and human-gate clauses of ADR 0004 and ADR 0014, the per-task `ci-allow` exception in ADR 0014, and equivalent clauses in prior operating documents. Historical ADRs remain immutable records of the policy in force when they were written.

## Context

The previous operating model required explicit owner yes/no decisions for selected engineering and research tasks. It encoded this in plan flags, GitHub labels, delegated-attestation comments, worker preparation-only mode, orchestration stop states, merge checks, and experiment preflight. The result was a manual approval ceremony that blocked reversible research, software design, implementation, testing, and evidence preparation even when the owner had authorized the project scope.

The project still requires scientific discipline, safety boundaries, provenance, and applicable external authorizations. Removing owner-attestation gates must not be interpreted as permission to invent evidence, bypass laws, collect human data without approvals, purchase equipment, or claim unverified hardware/clinical performance.

## Decision

1. **No mechanical owner gate.** Engineering, architecture, algorithm-design, protocol, documentation, and research decisions may be made by the responsible agent without a separate owner yes/no, delegated ChatGPT attestation, `human-gate` / `blocked-human` label, approval-scope field, or preparation-only mode.
2. **Evidence-based decision record.** Material decisions require:
   - authoritative primary sources with exact version/revision, URL, and access date;
   - requirements, constraints, hazards, alternatives, trade-offs, assumptions, and uncertainty;
   - an ADR or equivalent decision record with rationale and rejected options;
   - measurable acceptance criteria and failure modes;
   - automated tests, golden vectors, fuzzing, fault injection, reproducible analysis, or another method appropriate to the decision;
   - substantive consistency and safety review;
   - exact-head CI and truthful status/coverage updates.
3. **No simulated review.** Agents may critically review their own reasoning and test evidence. They must not invent an independent reviewer, human reviewer, approval, CI run, or experimental result.
4. **Preserve milestone DAG.** M0–M5 entry/exit dependencies, native GitHub blockedBy relationships, path ownership, T0/T1/T2/T3/T4 CI admission, required ADRs, exact-head CI, supervisor T0 evidence, mergeability, and merge serialization remain enforced. Only owner-attestation conditions are removed.
5. **Automatic CI admission.** T2/T3 tasks are automatically admitted when `CI_MODE` permits and global slots are available (T2: normal/lean; T3: normal). No per-task `ci-allow` label or owner yes/no is required. Frozen/unverified modes admit no new hosted work and have no per-PR exception; global slot limits and concurrency remain.
6. **T4 separation.** Generic workers do not execute T4. T4 uses the dedicated evidence workflow, registered safe commands, exact source SHA, protocol/config/lockfile provenance, immutable manifests, and evidence-level claim restrictions. Software implementation verification does not require owner attestation, protocol signature, or external timestamp. Confirmatory research may retain preregistration and timestamping as scientific provenance, not as owner approval.
7. **Evidence levels remain distinct.** DOCUMENTED is not IMPLEMENTED; IMPLEMENTED is not TESTED; TESTED is not CI_VERIFIED; simulation/software verification is not HARDWARE_VERIFIED or SCIENTIFICALLY_VALIDATED. No clinical, diagnostic, physiological-accuracy, confirmed-fall, or safety claim may exceed the evidence.
8. **External prerequisites remain mandatory.** Applicable ethics-board/IRB approval, participant consent, lawful basis, data-owner permission, privacy/legal requirements, licensing, regulatory/certification obligations, qualified physical operators, safe HIL procedures, and procurement/payment authorization remain prerequisites for the actions they govern. Agents may research and prepare these prerequisites without owner-attestation gating but must not claim they exist without evidence.
9. **Safety defaults remain fail-closed.** Numeric HR/SpO2/fall thresholds and operational alert activation remain disabled and UNSET until target-population rationale, sensor validity, reference measurement, hazard analysis, validation evidence, and executable verification justify them. This is an evidence boundary, not a human approval gate.

## Consequences

- Plan tasks set `human_gate: false`; seeders no longer add human-gate or per-task CI exception labels; orchestrators and workers do not stop for legacy labels; merge no longer validates delegated owner comments.
- Existing historical approval comments, labels, ADRs, and run records are not rewritten. Active Issues are reconciled to remove obsolete labels and descriptions.
- Physiological evidence records a decision ADR, external ethics approval identifier, and reference instrument provenance; it does not require an owner approval identifier.
- Scientific, safety, and external prerequisites remain visible as explicit blockers with evidence and responsible scope.
- Status reports distinguish tasks blocked by missing dependencies, CI admission, hardware, data rights, external ethics, or evidence from tasks that are merely awaiting a human response. The latter state no longer exists.

## Verification

The policy is executable only when tests demonstrate that:
- legacy labels do not block task admission or merge;
- no delegated owner-approval helper is invoked;
- the plan graph remains valid and complete;
- worker environments do not enter proposal-only mode because of a plan flag;
- T4 remains restricted to its dedicated workflow;
- software evaluation requires exact source/protocol/command provenance without owner attestation;
- physiological claims still require external ethics provenance, reference instrumentation, and a documented decision record;
- exact-head CI, T0, dependency, ADR, and evidence checks remain enforced.

