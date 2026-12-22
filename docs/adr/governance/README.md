# Architecture Decision Record (ADR) governance

**Status:** Normative process for new and materially revised decisions.
**Owner:** Repository maintainers; implementation decisions may be prepared and recorded by the responsible agent under ADR 0017.
**Canonical record location:** `docs/adr/NNNN-short-title.md`.
**Structured contract:** [`schemas/adr.schema.json`](../../../schemas/adr.schema.json).

## Lifecycle

An ADR is immutable history of a decision at a point in time. Correct a decision by superseding it; do not silently rewrite an accepted decision or delete its rationale.

| State | Meaning | Permitted transition |
|---|---|---|
| `proposed` | Alternatives and evidence are being evaluated; not normative. | accepted, rejected, or retired |
| `accepted` | Decision is current and normative within its stated scope. | superseded or retired |
| `rejected` | The proposal was considered and not selected; retain rationale. | superseded only if a later record explicitly revisits it |
| `superseded` | A later ADR replaces all or part of this decision. | terminal; link the replacement ADR and affected scope |
| `retired` | No longer applicable; preserve historical context and retirement reason. | terminal |

Use one state value from the schema. Existing historical ADRs retain their original wording; the header validator accepts their legacy status prose while new records use the canonical state values.

## When an ADR is required

Create or update an ADR for a material choice that changes architecture, a public or cross-component contract, security/privacy boundaries, persistence, transport, firmware/RTOS, algorithm semantics, simulation fidelity, data rights, release/deployment governance, or a safety/evidence boundary.

Routine implementation details that do not change a material decision belong in the linked Issue/PR. An ADR does not replace requirements, an Issue, executable acceptance criteria, tests, or external authorization.

## Required content

Every new ADR MUST record:

1. Stable ID and concise title.
2. Canonical lifecycle status, decision date, decision owner, and scope.
3. Context, constraints, assumptions, uncertainty, and evidence provenance.
4. The decision and its boundaries; alternatives considered and why they were not selected.
5. Consequences, risks, failure modes, and reversibility.
6. Requirement IDs and affected components/bounded contexts.
7. Implementation Issues and verification evidence (tests, exact source revision, CI, or explicitly external evidence).
8. Review date/cadence and explicit revisit triggers.

Use the [ADR template](ADR-TEMPLATE.md) and validate the metadata against the JSON Schema. Requirements and components must use stable repository identifiers, not informal names alone. Link GitHub Issues as `#N` and internal documents with relative Markdown links.

## Review cadence and triggers

- Review accepted ADRs at least every six months; a shorter cadence may be recorded for fast-moving or high-risk decisions.
- Review sooner when a linked requirement, dependency, security/privacy assumption, external standard, platform capability, or implementation evidence changes materially.
- A review records the exact ADR revision, reviewer/decision owner, date, evidence examined, outcome, changed assumptions, follow-up Issues, and next review due date.
- Outcomes are `reaffirmed`, `reaffirmed_with_followups`, `amendment_required`, `superseded`, or `retired`.
- A review does not itself change an ADR's status. An amendment or replacement is made through a separate linked PR and retains the prior record.

The machine-readable [review register](review-register.json) identifies reviewed, due, and unreviewed records. An ADR without a completed review is visible as `not_reviewed`; absence of a register entry is a validation failure, not evidence that the ADR is current.

## Review checklist

- Does the decision still answer the original question and remain within its approved scope?
- Are its requirements, components, implementation Issues, and verification links still valid?
- Have alternatives, constraints, dependencies, threat/privacy assumptions, and external sources changed?
- Does current implementation and exact-head CI support the stated status?
- Are proposed numeric or performance values still clearly distinguished from approved requirements?
- Are software, synthetic, physical, human-subject, scientific, regulatory, and production evidence kept separate?
- Is the decision still reversible and safe under failure, partial outage, and recovery?
- Should it be reaffirmed, amended, superseded, or retired? What exact Issue/PR will carry follow-up work?

## Historical migration

Existing ADRs are not mass-rewritten merely to normalize wording. The governance test verifies each active historical record has a stable filename/title ID, status, date, context, and decision section. New and amended ADRs must use the full canonical template/schema. Historical gaps are tracked in the review register and corrected only through focused PRs when the ADR is next materially touched.

## Demonstration review

The 2026-12-22 review of ADR 0028 is recorded in [the review record](reviews/ADR-0028-2026-12-22.json). It retains the accepted architecture decision within its stated software scope and does not upgrade any profile, board, sensor, or physical acceptance state.
