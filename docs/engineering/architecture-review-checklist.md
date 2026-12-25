# Periodic architecture review checklist

Version: 1.0.0  
Cadence: quarterly, and before a major architecture or data-contract change.  
Review owner: maintainers of the affected subsystem.

## Review record

The review record is reproducible and versioned.

Create one record per review under docs/engineering/reviews/YYYY-QN.md (for example docs/engineering/reviews/2027-Q1.md). Record the reviewed commit SHA, reviewers, date, scope, evidence links, findings, and follow-up Issue numbers. Do not claim a review occurred until that record is committed.

## Checklist

- [ ] **Boundaries:** domain, application, adapter, transport, and UI responsibilities remain explicit.
- [ ] **Dependencies:** dependency direction is acyclic; shared file ownership is ordered in the task graph.
- [ ] **Contracts:** API, schema, event, and persistence changes have compatibility and migration notes.
- [ ] **Security and privacy:** trust boundaries, least privilege, retention, consent, and auditability are reviewed.
- [ ] **Reliability:** retries, idempotency, offline behavior, timeouts, recovery, and failure isolation are documented.
- [ ] **Observability:** logs, metrics, traces, health checks, and operational alerts are actionable.
- [ ] **Performance:** budgets, resource limits, and representative workload assumptions are explicit.
- [ ] **Testability:** deterministic unit, integration, simulation, and failure-path tests exist.
- [ ] **Accessibility:** UI workflows preserve keyboard access, semantic structure, and readable status.
- [ ] **Maintainability:** complexity, function size, duplication, and known debt are reviewed.
- [ ] **Lifecycle:** obsolete branches, deprecated contracts, and temporary exceptions have owners and retirement criteria.

## Finding disposition

Every finding is either fixed in the reviewed change or linked to an actionable GitHub Issue with priority, owner, acceptance criteria, and a review/expiry date. Untracked prose is not an accepted disposition.
