> **Historical decision:** This ADR records the original merge-authority policy. Its conditional owner-attestation and human-gate merge clauses are superseded by [ADR 0017](0017-evidence-based-agent-decisions.md); current merge admission is based on exact-head CI, T0, dependency closure, ADRs, and mergeability.

# ADR 0004: Owner-authorized agent merge authority

- Status: Accepted by explicit owner instruction
- Date: 2026-11-23; operating policy clarified 2026-11-25
- Decision owner: Repository owner
- Scope: Repository engineering changes, with explicit ChatGPT owner decisions only for sensitive tasks

## Context

The owner delegates M0–M5 planning, implementation, and merge decisions to the orchestrator. Routine reversible engineering work must not wait for peer review. The owner clarified that the project will not use independent peer reviewers; approval in ChatGPT is reserved for genuinely sensitive decisions.

## Decision

The orchestrator may merge its own PRs only through `tools/merge.sh` when:
- the task Issue is open and the PR targets main;
- the exact current head SHA has passing required CI and supervisor T0 evidence;
- all task dependencies and native blockers are closed;
- an exact-head delegated owner attestation is present only when the task is explicitly human-gated;
- the change is squash-merged serially.

No independent reviewer, second GitHub identity, peer-review comment, or agent-independent-review label is required. Safety-relevant code still requires automated tests, exact-head CI, explicit fault handling, source traceability, and the appropriate owner decision when the change crosses a sensitive boundary. External legal, ethics, regulatory, hardware, and scientific approvals remain required where applicable; they are not peer code reviews.

## Private Free-repository enforcement fallback

The repository is intentionally private and is hosted under a GitHub Free personal account. Server-side classic branch protection / Rulesets are not available under the verified current entitlement. Repository visibility must not be changed to public merely to obtain those controls.

Until the repository is moved to an eligible paid plan or organization:
- `tools/merge.sh` is the only authorized merge path. It fails closed unless the PR is open, targets main, is mergeable, has current SHA-bound supervisor T0 evidence, has successful exact-head CI jobs, satisfies Issue/dependency/human-gate checks, and can be squash-merged.
- Auto-merge remains disabled. Direct merge API, web-UI merge, and direct pushes are prohibited by repository operating procedure.
- The main-guard workflow runs on every push to main and fails on rewritten history, non-linear commits, non-Conventional subjects, commits without an associated merged PR, or missing Issue references. This is detective and post-push, not preventive.
- A main-guard failure is an incident: stop further merges, inspect the exact pushed commits, preserve evidence, and repair with a follow-up PR. Do not automatically reset or revert main because that could destroy valid concurrent work.

This is the strongest enforceable repository-level fallback available without server-side protection. It reduces accidental bypasses but cannot technically prevent a repository administrator or token with write access from pushing directly to main.

## Consequences

- `tools/merge.sh` remains the sole authorized merge path.
- The trusted merge gate is fail-closed on CI, T0, dependencies, and explicitly human-gated decisions.
- Independent peer review is not part of the project workflow.
