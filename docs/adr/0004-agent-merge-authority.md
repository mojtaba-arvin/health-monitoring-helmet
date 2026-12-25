> **Historical decision:** This ADR records the original merge-authority policy. Its conditional owner-attestation and human-gate merge clauses are superseded by [ADR 0017](0017-evidence-based-agent-decisions.md); current merge admission is based on exact-head CI, T0, dependency closure, ADRs, and mergeability.

# ADR 0004: Owner-authorized agent merge authority

- Status: Accepted by explicit owner instruction
- Date: 2026-11-23; operating policy clarified 2026-11-28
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

## Private Free-repository enforcement boundary

The repository is intentionally private and remains on the current GitHub Free personal-account plan. The owner has explicitly decided not to purchase a paid plan for branch protection or change repository visibility. GitHub returned HTTP 403 for the private-repository branch-protection endpoint with the explicit message that GitHub Pro or public visibility is required. This is an accepted, non-actionable platform limitation, not an open blocker.

Agents MUST NOT change repository visibility, recommend a paid upgrade as routine remediation, repeatedly probe branch-protection or Rulesets endpoints, attempt to configure those features, or create follow-up work for them. Revisit only if the owner explicitly changes the private/no-paid-plan decision.

The repository-level compensating controls are:
- tools/merge.sh and the authorized merge workflow validate open PR state, main target, mergeability, exact-head CI/T0, dependency closure, and required ADRs before the authorized squash merge.
- Native GitHub Auto-merge is enabled at repository level and is permitted for PRs only after the canonical authorized merge gate validates the exact head/base, required CI/T0 evidence, dependency closure, required ADRs, and mergeability. `tools/merge.sh` remains the sole authorized admission path; it requests squash Auto-merge rather than performing a separate manual merge. GitHub then completes the merge when its required conditions are satisfied. Direct pushes, `--admin`, force pushes, and alternate merge paths remain prohibited by repository operating procedure, not technically blocked by GitHub.
- The main-guard workflow checks pushed commits for rewritten history, non-linear commits, non-Conventional subjects, commits without an associated merged PR, and missing Issue references. It runs after a push and is detective, not preventive.
- A main-guard failure is an incident: stop further merges, inspect exact pushed commits, preserve evidence, and repair with a follow-up PR. Do not automatically reset or revert main.

These controls reduce accidental bypasses but are not GitHub-enforced branch protection and cannot technically prevent a repository administrator or token with write access from pushing directly to main. The residual direct-push risk is explicitly accepted under the current private/no-paid-plan constraint.
## Current operating clarification (2026-12-22)

The original M0 acceptance record documented `auto-merge off` as a historical repository setting. The live repository setting is now `allow_auto_merge=true`. The historical observation is retained for auditability; it is not a current prohibition. Native PR Auto-merge is the expected completion mechanism after `tools/merge.sh` has passed its fail-closed admission checks. This clarification does not make Auto-merge itself an admission authority and does not permit enabling it before the authorized gate succeeds. Task PR branches must follow `scripts/check_branch_name.py`, and every commit must carry an `Issue: #N` trailer so exact-head CI can validate branch and commit provenance.

## Consequences

- `tools/merge.sh` remains the sole authorized merge path.
- The trusted merge gate is fail-closed on CI, T0, dependencies, and explicitly human-gated decisions.
- Independent peer review is not part of the project workflow.


## Amendment — post-merge branch retirement (2026-12-23)

The authorized merge gate is responsible for exact-head admission and native squash Auto-merge, not direct ref deletion. It must invoke `gh pr merge "$PR" --repo "$REPO" --auto --squash` without `--delete-branch` and must not delete refs through another direct API or CLI path. The maintainer intentionally retains `delete_branch_on_merge=true`; GitHub's automatic deletion of merged PR head branches is accepted. After the PR is MERGED, its merge SHA is verified on current `main`, and the post-merge Main Guard succeeds, any merged head ref that remains is retired through Gateway GH-005 with exact ref/head SHA and expected default-branch SHA preconditions, followed by ref-absence read-back. Independent, stale, and unmerged branch retirement also uses Gateway GH-005. This preserves Gateway authorization, preflight, audit, and terminal-result evidence for refs requiring explicit retirement; GitHub auto-deletion is recorded as GitHub's action.
