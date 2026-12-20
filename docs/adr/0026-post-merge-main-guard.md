# ADR 0026 — Post-merge main-branch detective audit

- **Status:** ACCEPTED — EVIDENCE-BASED GOVERNANCE DECISION
- **Date:** 2026-12-17
- **Issues:** #552, #733
- **Decision method:** Agent-owned decision under ADR 0017
- **Scope:** Main-branch detective audit after authorized pull-request merges

## Context

The repository's `.github/workflows/main-guard.yml` runs on pushes to `main`, successful Authorized merge gate workflow-run completions, and Gateway `workflow_dispatch`. The canonical authorized merge workflow uses `github.token` to merge pull requests. GitHub suppresses follow-on workflow triggers caused by actions performed with `GITHUB_TOKEN`, so a push-only detective workflow can miss an otherwise authorized merge.

PR #551 merged without a main-guard run. PR #553 tested a `pull_request_target` closed-event trigger; it also failed to create the required post-merge audit. The `workflow_run` completion event did fire: run #49065379661 demonstrated delivery of the Authorized merge gate completion event, and PR #554 implemented the trigger. Run #49065979671 resolved the merge range but exposed a separate false positive for PR #521's valid `Fixes owner/repo#520` reference. PR #555 corrected that parser behavior, and run #49066343695 successfully audited 28 commits.

A later live merge exposed a different resolver defect. Authorized merge gate run #50002009073 completed successfully, but main-guard run #50002018625 received `HEAD_BRANCH=main` and `HEAD_SHA=fd0199a2820667459244e1a9dea7d1729794a380`. The workflow incorrectly treated those values as the PR head branch and PR head SHA, searched for a merged PR with that head pair, and failed. A `workflow_run` event for the Authorized merge gate describes the main-branch commit associated with that workflow run; it does not guarantee that its `head_branch` and `head_sha` identify the PR source branch and source commit. The metadata may refer to a pre-merge main baseline or to a main commit that already contains the merge. The event's `pull_requests` array may also be empty.

## Decision

1. **Keep the verified `workflow_run` trigger.** Run the detective job only after a successful Authorized merge gate workflow-run completion. Preserve the existing `push` trigger and Gateway `workflow_dispatch` interface. The workflow-run event remains independent of the suppressed `GITHUB_TOKEN` push/close events.

2. **Interpret the workflow-run SHA as a main-history anchor, not a PR head.** Refresh `origin/main`, require the workflow-run `head_sha` to be a full lowercase commit SHA, and require it to be an ancestor of current `origin/main`. Do not require a PR head branch name or compare the workflow-run SHA with `.head.sha`.

3. **Resolve the event start safely.**
   - Query PRs associated with the exact workflow-run commit and accept a PR association only when its `merge_commit_sha` equals that commit, it is merged, and its base is `main`. When found, the event start is the commit's sole first parent.
   - If no exact merged-PR association exists and the workflow-run SHA is current `origin/main`, use that commit's first parent as the event start. This ensures an unassociated current-main commit is audited instead of silently skipped.
   - If the workflow-run SHA is an ancestor older than current `origin/main`, treat it as the pre-merge main baseline. Audit all main commits after it.

4. **Prefer the latest successful detective baseline when it is on current main.** Look up the latest successful `main-guard.yml` run on `main`. If its `head_sha` is a valid ancestor of current `origin/main`, use it as `BEFORE_SHA`; this covers any missed commits and handles multiple or delayed workflow-run completions. If the baseline is not on current main history, fail closed. If no successful guard run exists, use the event start from Decision 3 and emit an explicit warning.

5. **Audit through current main.** Set `AFTER_SHA` to the refreshed `origin/main` head, not merely the one merge commit named by a workflow-run event. This covers any additional authorized merges that arrived while the guard was queued. When the resolved before and after SHAs are equal, the detector reports an empty range as a successful no-op rather than a false failure.

6. **Reuse the existing detector.** Invoke `tools/main_guard.py` over the resolved range. Keep the one-parent linear-history, Conventional Commit, merged-PR association, and Issue-reference checks. Recognize valid GitHub-qualified closing syntax such as `Fixes owner/repo#123`; do not rewrite historical PRs whose references are already valid.

7. **Serialize merge evaluations by exact source head.** The Authorized merge gate uses a concurrency group derived from `workflow_run.head_sha`. Duplicate evaluations for the same source commit remain serialized, while unrelated PR heads cannot cancel one another's pending evaluation. A single global pending slot is rejected because GitHub may replace an older pending run when a newer run enters the same group.

8. **Preserve least privilege and Gateway compatibility.** The workflow retains read-only contents, pull-request, and actions permissions. Existing Gateway `workflow_dispatch` inputs, including `gateway_request_id`, remain unchanged. No PAT, `actions:write`, or additional Gateway permission is required.

## Consequences

- Successful Authorized merge gate completions continue to trigger a detective audit even when GitHub suppresses the corresponding `GITHUB_TOKEN` push event.
- Independent PR merge evaluations are isolated by exact source head; a new PR event cannot starve another PR's pending merge evaluation.
- The resolver handles both pre-merge main anchors and already-merged main commits without confusing either with a PR source branch.
- The latest successful guard baseline prevents gaps across delayed or duplicate workflow-run completions. A non-ancestor baseline remains a fail-closed condition.
- A successful no-op Authorized merge gate completion does not create a false failure when current main is already covered by the latest successful guard.
- An unassociated current-main commit is included from its first parent and is then rejected by the existing merged-PR association detector.
- Direct pushes remain detectable only when GitHub delivers the `push` event; this workflow is detective and does not replace preventive branch protection.
- Exact-head T1/Supervisor T0, docs CI, Commit Identity, and the authorized merge gate remain independent controls.
- The M5-ETHICS ADR path remains reserved as `docs/adr/0027-ethics-and-data-rights.md`.

## Alternatives considered

- **Treat `workflow_run.head_branch` and `workflow_run.head_sha` as PR head metadata.** Rejected by live run #50002018625, which supplied `main` and a main commit SHA.
- **Trust `workflow_run.pull_requests`.** Rejected because the observed completion payload can expose an empty association array.
- **Use only the exact merge commit as `AFTER_SHA`.** Rejected because other merges may reach main while the guard is queued; current `origin/main` is the complete audit endpoint.
- **Use `pull_request_target` with `types: [closed]`.** Rejected by PR #553's live negative evidence.
- **Grant `actions:write` to dispatch a second workflow.** Rejected because the successful `workflow_run` completion event already provides the trigger without widening permissions.
- **Use one global Authorized merge gate concurrency group.** Rejected because a newer pending workflow completion can replace an unrelated PR's pending evaluation.
- **Rely on `push` only.** Rejected because `GITHUB_TOKEN` suppresses the follow-on push trigger.
- **Treat this workflow as preventive protection.** Rejected: the main guard is detective and cannot replace server-side branch protection.

## Evidence references

- Issue #552 — original post-merge trigger gap and event evidence.
- Issue #733 — workflow-run main-SHA resolution regression and correction.
- PR #551 — merge without the original push-triggered audit.
- PR #553 — negative evidence for `pull_request_target` close.
- PR #554 — implementation of the Authorized merge gate `workflow_run` trigger.
- PR #555 — correction for valid fully qualified GitHub Issue references.
- Run #49065379661 — proof that the Authorized merge gate completion event is delivered.
- Run #49065979671 — initial resolver execution and qualified-reference parser finding.
- Run #49066343695 — successful audit of 28 linear Conventional Commits.
- Run #50002009073 — successful Authorized merge gate completion.
- Run #50002018625 — failing resolver evidence: workflow-run metadata identified `main` and a main commit SHA, not the PR source branch/head.
- `.github/workflows/main-guard.yml`, `tools/resolve_main_guard_range.py`, `tools/main_guard.py`, and `tests/test_main_guard.py` — executable trigger, range resolver, detector, and regression coverage.
