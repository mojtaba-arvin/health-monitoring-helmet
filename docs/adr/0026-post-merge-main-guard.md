# ADR 0026 — Post-merge main-branch audit trigger

- **Status:** ACCEPTED — EVIDENCE-BASED GOVERNANCE DECISION
- **Date:** 2026-12-13
- **Issue:** #552
- **Decision method:** Agent-owned decision under ADR 0017
- **Scope:** Main-branch detective audit after pull-request merges

## Context

The repository's `.github/workflows/main-guard.yml` originally ran on `push` to `main` and on Gateway `workflow_dispatch`. The canonical authorized merge workflow uses `github.token` to merge pull requests. GitHub does not trigger a new `push` workflow from a push made with `GITHUB_TOKEN`, so a successful canonical merge can bypass the post-push detective workflow even though exact-head CI, Commit Identity, and the authorized merge gate all pass.

PR #551 demonstrated the gap: it merged through the canonical gate at `a6f18be9a689bde8f0219ef9e086347b95ae64d8`, but no `main-guard` run was created for that merge SHA.

## Decision

1. **Add a merged-PR event to the existing main guard.** `.github/workflows/main-guard.yml` also handles `pull_request_target` with `types: [closed]` and `branches: [main]`. The job runs only when `github.event.pull_request.merged == true`.

2. **Use exact merge boundaries.** `AFTER_SHA` is `pull_request.merge_commit_sha`; the exact previous-main `BEFORE_SHA` is derived from the merge commit's sole first parent. This avoids ambiguity in the mutable PR base ref at closed-event time. The workflow verifies the merge SHA and parent are full SHAs, the commit has exactly one parent, and the merge commit is an ancestor of current `origin/main`.

3. **Cover any gap since the last successful guard.** The workflow looks up the latest successful `main-guard.yml` run on `main`. If its `head_sha` is an ancestor of the PR base, that SHA becomes the audit baseline so commits missed by the suppressed push event are included. If no prior successful run exists, the workflow starts at the PR base and emits an explicit warning.

4. **Reuse the existing detector.** The merged-PR event invokes `tools/main_guard.py` with the resolved before/after SHA range. Conventional Commit, one-parent history, merged-PR association, and Issue-reference checks remain unchanged.

5. **Preserve least privilege and Gateway compatibility.** The workflow receives only read permissions needed for contents, pull requests, and workflow-run metadata. Existing `push` detection and Gateway `workflow_dispatch` with `gateway_request_id` remain intact. No `actions:write`, PAT, or new Gateway permission is required.

## Consequences

- Every merged PR targeting `main` gets a post-merge detective audit even when the merge was performed with `GITHUB_TOKEN`.
- The first audit after this change can include earlier commits since the last successful main-guard run, including PR #551 where the gap was observed.
- Direct pushes by write-authorized actors remain detectable only when the `push` event is delivered; this workflow does not provide preventive branch protection.
- Exact-head T1/Supervisor T0, docs CI, Commit Identity, and the authorized merge gate remain independent required controls.
- The M5-ETHICS ADR path is reserved as `docs/adr/0027-ethics-and-data-rights.md`; ADR 0026 records this post-merge guard decision.

## Alternatives considered

- **Grant `actions:write` to the authorized merge workflow and dispatch another workflow.** Rejected: the merged-PR event already supplies exact base/merge metadata and avoids adding write permission to the merge token.
- **Use a `workflow_run` trigger on the authorized merge workflow.** Rejected: the pull-request closed event provides the merged PR context without relying on workflow-run payload association.
- **Trust `pull_request.base.sha` as the previous main SHA.** Rejected: the base ref can reflect the post-merge main head at close-event time; the merge commit's first parent is the unambiguous previous-main SHA.
- **Rely on `push` only.** Rejected: `GITHUB_TOKEN` suppresses the event that would trigger the detector.
- **Treat this as a preventive control.** Rejected: the main guard is detective and cannot replace server-side branch protection.

## Evidence references

- Issue #552 — post-merge main-guard trigger gap.
- PR #551 — merge SHA demonstrating the missing post-merge run.
- ADR 0014 — CI admission and exact-head validation policy.
- ADR 0025 — shared plan-registry path ownership.
- `.github/workflows/main-guard.yml`, `tools/main_guard.py`, and `tests/test_ci_workflow.py` — executable implementation and contract tests.
