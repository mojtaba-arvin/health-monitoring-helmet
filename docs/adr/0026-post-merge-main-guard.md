# ADR 0026 — Post-merge main-branch audit trigger

- **Status:** ACCEPTED — EVIDENCE-BASED GOVERNANCE DECISION
- **Date:** 2026-12-13
- **Issue:** #552
- **Decision method:** Agent-owned decision under ADR 0017
- **Scope:** Main-branch detective audit after authorized pull-request merges

## Context

The repository's `.github/workflows/main-guard.yml` originally ran on `push` to `main` and on Gateway `workflow_dispatch`. The canonical authorized merge workflow uses `github.token` to merge pull requests. GitHub suppresses follow-on workflow triggers from actions performed with `GITHUB_TOKEN`, so a successful canonical merge can bypass a push-triggered detective workflow even though exact-head CI, Commit Identity, and the authorized merge gate all pass.

PR #551 merged at `a6f18be9a689bde8f0219ef9e086347b95ae64d8` without a main-guard run. PR #553 then tested a `pull_request_target` closed-event trigger; it merged at `a7c1b88609adae8483d692cf7f48c7f5d82b9e1d`, but no main-guard run was created. In contrast, the `workflow_run` event after the same Authorized merge gate completion did fire: M1/M2 gate acceptance run #49065379661 was created and correctly skipped because the merged PR was not an M1/M2 evidence branch. The triggering workflow-run metadata exposed the PR head branch and SHA, while its `pull_requests` array was empty. PR #554 then exercised the new main-guard workflow_run trigger at run #49065979671; it resolved the PR and exact merge range, but exposed a false positive because the guard did not recognize PR #521's valid `Fixes owner/repo#520` reference.

## Decision

1. **Use the proven `workflow_run` trigger.** The existing `.github/workflows/main-guard.yml` also handles `workflow_run` completions for `Authorized merge gate`. The job runs only when the triggering workflow is `Authorized merge gate`, its event is `pull_request_target`, and its conclusion is `success`. This completion event is independent of the suppressed `GITHUB_TOKEN` push/close events.

2. **Resolve the exact merged PR without trusting an absent payload association.** Use `workflow_run.head_branch` and `workflow_run.head_sha` to locate the closed PR on `main`. Require an exact head branch/SHA match and non-null `merged_at`. Obtain `AFTER_SHA` from the PR's `merge_commit_sha`; derive the exact previous-main `BEFORE_SHA` from the merge commit's sole first parent. Verify both SHAs, one-parent history, and that the merge SHA is an ancestor of current `origin/main`.

3. **Cover any gap since the last successful guard.** Look up the latest successful `main-guard.yml` run on `main`. If its `head_sha` is an ancestor of the merge first parent, use it as the audit baseline so commits missed since that run are included. If no prior successful run exists, start at the merge first parent and emit an explicit warning. A non-ancestor baseline fails closed.

4. **Reuse and correct the existing detector.** Invoke `tools/main_guard.py` with the resolved before/after SHA range. Keep Conventional Commit, one-parent history, and merged-PR association checks. Recognize GitHub's valid qualified issue-closing syntax (`Fixes owner/repo#123`) alongside existing unqualified Issue markers; do not mutate a historical PR whose reference is already valid.

5. **Preserve least privilege and Gateway compatibility.** The workflow receives only read permissions needed for contents, pull requests, and workflow-run metadata. Existing `push` detection and Gateway `workflow_dispatch` with `gateway_request_id` remain intact. No `actions:write`, PAT, or new Gateway permission is required.

## Consequences

- Every successful Authorized merge gate completion for a merged PR targeting `main` receives a post-merge detective audit, including merges performed with `GITHUB_TOKEN`.
- The first audit after this change can include earlier commits since the last successful main-guard run, including PRs #551, #553, #554, and #555.
- The `pull_request_target` closed-event approach is explicitly rejected by live evidence from PR #553; the `workflow_run` completion event is the verified trigger.
- The first live workflow_run audit identified a parser false positive on PR #521, whose `Fixes mojtaba-arvin/health-monitoring-helmet#520` reference is valid GitHub syntax. PR #555 corrected the parser and added regression coverage without rewriting PR #521. The next live run #49066343695 succeeded and verified all 28 commits in the audited range.
- Direct pushes by write-authorized actors remain detectable only when the `push` event is delivered; this workflow does not provide preventive branch protection.
- Exact-head T1/Supervisor T0, docs CI, Commit Identity, and the authorized merge gate remain independent required controls.
- The M5-ETHICS ADR path is reserved as `docs/adr/0027-ethics-and-data-rights.md`; ADR 0026 records this post-merge guard decision.

## Alternatives considered

- **Use `pull_request_target` with `types: [closed]`.** Rejected: the event did not create a main-guard run for PR #553's `GITHUB_TOKEN` merge.
- **Grant `actions:write` to the authorized merge workflow and dispatch another workflow.** Rejected: the proven `workflow_run` completion event avoids adding write permission to the merge token.
- **Trust `workflow_run.pull_requests` for PR association.** Rejected: the live authorized merge run exposed an empty array; exact `head_branch` and `head_sha` lookup against merged PRs is used instead.
- **Rewrite PR #521 to use an unqualified `#520` reference.** Rejected: `Fixes owner/repo#520` is valid GitHub syntax; the detector must recognize it rather than changing valid historical evidence.
- **Trust `pull_request.base.sha` as the previous main SHA.** Rejected: the base ref can reflect the post-merge main head; the merge commit's first parent is unambiguous.
- **Rely on `push` only.** Rejected: `GITHUB_TOKEN` suppresses the event that would trigger the detector.
- **Treat this as a preventive control.** Rejected: the main guard is detective and cannot replace server-side branch protection.

## Evidence references

- Issue #552 — post-merge main-guard trigger gap and live event evidence.
- PR #551 — merge SHA demonstrating the original missing post-merge run.
- PR #553 — live negative evidence for `pull_request_target` close and positive evidence for `workflow_run`.
- PR #554 — implementation of the workflow_run trigger.
- M1/M2 gate acceptance run #49065379661 — proof that the Authorized merge gate `workflow_run` completion event was delivered.
- Main-guard run #49065979671 — resolved PR #554 and exact audit range; exposed the PR #521 qualified-reference parser gap.
- Main-guard run #49066343695 — successful post-PR #555 audit; verified 28 linear Conventional Commits from the latest successful baseline through merge SHA `f02358615753b279fd689ccf210520347cc0e756`.
- ADR 0014 — CI admission and exact-head validation policy.
- ADR 0025 — shared plan-registry path ownership.
- `.github/workflows/main-guard.yml`, `tools/main_guard.py`, and `tests/test_ci_workflow.py` — executable implementation and contract tests.
