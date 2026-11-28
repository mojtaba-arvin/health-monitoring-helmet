# Decision, evidence, and external authorization policy

**Policy effective 2026-11-28:** This repository does not use mechanical human gates. Agents may research, decide, implement, test, review their reasoning, and merge work without a separate owner yes/no, delegated ChatGPT attestation, `human-gate` label, or `blocked-human` label.

This policy removes an approval ceremony, not engineering rigor or external obligations.

## Decision method

For material decisions, the responsible agent MUST:
1. State the decision and scope, requirements, hazards, and constraints.
2. Research authoritative primary sources; record exact revision/version, URL, access date, and source limitations.
3. Compare viable alternatives, trade-offs, uncertainty, and rejected options.
4. Record the decision and rationale in the relevant ADR before dependent implementation becomes normative.
5. Define measurable acceptance criteria and failure modes.
6. Add automated tests, golden vectors, fault injection, or reproducible analysis appropriate to the decision.
7. Obtain exact-head CI and perform a substantive consistency/safety review.
8. Update requirements, hazards, coverage, plan, and STATUS. Keep claims within the evidence actually obtained.

No agent may invent approval, test results, measurements, or source facts. Unverified facts remain UNVERIFIED.

## External prerequisites that remain real

The following are not repository human gates and cannot be waived by this policy:
- Applicable institutional ethics-board / IRB review, participant consent, lawful basis, data-owner permission, and privacy/legal obligations before collecting or analyzing identifiable or human-participant data.
- Actual procurement/payment authorization and contractual commitments before spending funds or accepting binding terms.
- Physical access, safe operating procedures, qualified operators, and device-specific verification before HIL or participant-facing use.
- Third-party regulatory, certification, clinical, or publication requirements where applicable.
- Data licences and redistribution rights; only data use permitted by the exact licence may proceed.

Agents may research these topics, prepare documentation, implement non-operative software, and build fail-closed checks without waiting for an owner attestation. They MUST NOT claim an external approval exists until its evidence is recorded.

## Scientific and safety boundaries

- Software tests and simulation establish software behavior only.
- Hardware claims require identified hardware and actual HIL evidence.
- Physiological/clinical claims require appropriate reference instruments, study design, representative data, uncertainty analysis, and independent reproducibility.
- No numeric HR/SpO2/fall thresholds, confirmed-fall classification, diagnostic behavior, or emergency-response behavior may be enabled from synthetic fixtures or literature alone.
- Human data must not enter Git, Actions artifacts, or Releases. Publish only explicitly allow-listed sanitized derived evidence.
- Failed, excluded, and unstable runs remain recorded. Claims must resolve to immutable manifests and source revisions.
- A protocol may be selected by documented scientific reasoning; preregistration and timestamping preserve provenance but do not constitute evidence that a study is ethical or valid.

## Merge and review

No independent peer reviewer or owner-attestation workflow is required. Review means a substantive engineering examination supported by tests, traceability, source verification, and exact-head CI. Merge admission remains fail-closed on CI, T0 evidence, mergeability, native dependency closure, required ADRs, and repository policy—not on human-gate labels or attestations.

## Migration

Legacy `human-gate` and `blocked-human` labels, approval-scope fields, delegated-attestation records, and stale references to owner approval must not block software, research, protocol design, simulation, or documentation tasks. Historical comments and decisions remain audit history; do not rewrite history. Replace obsolete labels on active Issues as they are reconciled.

This policy supersedes earlier mechanical human-gate requirements. External legal, ethics, consent, data-rights, procurement, physical-safety, and scientific-evidence requirements remain intact.
