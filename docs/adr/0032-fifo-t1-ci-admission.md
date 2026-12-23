# ADR 0032 — Deterministic FIFO T1 CI admission

- **Status:** accepted
- **Date:** 2026-12-23
- **Decision owner:** Repository owner; delegated engineering agent under ADR 0017 and the continuous-management instruction
- **Issue:** #1103
- **Supersedes:** ADR 0014 §4 only for the cross-PR T1 serialization mechanism; CI_MODE, slot count, labels, and all validation/merge gates remain unchanged
- **Scope:** GitHub Actions T1 pull-request admission and queue ordering
- **Requirements:** none (repository CI orchestration policy; no product requirement is changed)
- **Components:** `ci-pr` workflow; `tools/ci_t1_queue.py`; `.orchestrator/ci_slots.json`; GitHub Checks and Pull Requests APIs
- **Implementation Issues:** #1103
- **Verification:** `tests/test_ci_t1_queue.py`; `tests/test_ci_workflow.py`; `tests/test_ci_tier_policy.py`; exact-head hosted T1 pending
- **Review:** pending; review-register entry remains `not_reviewed` until a periodic review is completed

## Context

The T1 workflow used a shared GitHub Actions job-level concurrency group per slot with `cancel-in-progress: false`. That setting protects a running job from cancellation; it does not provide a FIFO queue. GitHub Actions retains at most one pending run in a concurrency group. When a newer run becomes pending, it replaces the previous pending run. A valid older PR can therefore be cancelled before its T1 suite starts even though a newer PR later acquires the same slot.

Issue #1103 records a direct reproduction on 2026-12-23: PR #1241 was the older valid `ci-slot-1` request and its T1 job was cancelled before tests; later PR #1244 acquired the same slot and ran. This is distinct from GitHub-hosted runner admission delays, which can leave a workflow queued before any job starts. It is also distinct from the per-PR stale-revision cancellation behavior.

## Decision

1. **Keep per-PR cancellation.** The top-level `ci-pr` concurrency group remains scoped to one PR with `cancel-in-progress: true`. A newer revision or admission event for the same PR may cancel obsolete work for that PR.
2. **Remove cross-PR T1 concurrency groups.** The T1 job must not use a shared GitHub Actions concurrency group for `ci-slot-1` or `ci-slot-2`; GitHub's single-pending-run semantics are not FIFO.
3. **Use workflow run IDs as durable queue tickets.** Before running expensive T1 checks, `tools/ci_t1_queue.py` reads the PR's Checks API check runs and check suites. A suite containing the `ci-pr` `classify` check run is the queue record; the script groups `classify` and `t1` checks by check-suite ID and extracts the monotonic Actions run ID from the check-run `details_url`. Valid requests are ordered by run ID for the same slot. A run waits while an older valid suite is active and its T1 check is absent or non-terminal.
4. **Revalidate live admission on every poll.** The current PR must remain open, non-draft, target `main`, and retain the exact event head/base SHA and slot label. Older check runs are considered only when their check-run PR metadata matches the live PR number, head SHA, and base SHA; closed, stale-head, stale-base, draft, removed-label, and no-longer-admitted requests are ignored. `CI_MODE` is passed from the repository variable as a workflow-start snapshot and is re-evaluated against current PR labels on every poll. The Actions Variables REST endpoint is not used: live validation showed the workflow token's Actions REST reads return `403 Resource not accessible by integration` even with `actions:read`. A `CI_MODE` change during an already-running workflow is therefore applied to subsequent runs; operators must trigger a new PR event/re-run after changing the variable. Missing or malformed snapshot values fail closed.
5. **Do not consume T1 slots for docs-only work.** The queue uses the same conservative documentation-only path classification as `ci_paths.py`; docs-only runs continue through the separate documentation validation path.
6. **Release a slot only when the older T1 job is terminal.** A completed T1 job releases the slot regardless of success/failure/skipped conclusion; the normal exact-head required-check and authorized merge gate still determine whether the PR can merge. A failed T1 check is never converted into success by queue admission.
7. **Use least-privilege read access.** The `ci-pr` workflow uses its existing `checks:read` plus `pull-requests:read`. The queue uses the target workflow's read-only `GITHUB_TOKEN`; it creates no labels, comments, Issues, commits, or other writes and does not call the Actions REST API.
8. **Fail closed.** API, pagination, JSON, or live-PR read failures fail the queue step rather than granting admission. A withdrawn or changed current PR fails its old run. Queue wait has a bounded timeout below the GitHub Actions job maximum and reports the older run/PR IDs rather than silently dropping a request.
9. **Preserve all existing controls.** CI_MODE rules, slot labels, exact-head/base T1 result reuse, Supervisor T0, commit identity, SBOM, image security, firmware matrix, docs integrity, evidence claims, native dependency closure, and `tools/merge.sh` remain unchanged. No check is weakened, skipped, or bypassed.

## Alternatives considered

- **Keep `cancel-in-progress: false` on a shared slot group — rejected.** It protects only the running job; a newer pending run still replaces the older pending run.
- **Toggle slot labels manually to recover a displaced PR — rejected.** This is not deterministic, is not persistent queue state, and creates unnecessary operator work.
- **Use GitHub Merge Queue — rejected for this change.** No configured merge queue is assumed, and merge-queue admission is not a substitute for preserving the repository's existing exact-head T1 workflow.
- **Use an external scheduler, self-hosted runner, PAT, or Gateway write token — rejected.** These add external credentials/services or change the execution boundary. Target Actions remain the only execution environment.
- **Serialize by waiting for all earlier PRs regardless of validity — rejected.** Closed, draft, stale, docs-only, and no-longer-admitted work must not block a valid request.
- **Use Checks API check suites/check runs as the queue — selected.** Check runs expose the exact PR metadata, `classify`/`t1` job state, check-suite identity, and a details URL containing the Actions run ID. This is readable with the workflow's existing `checks:read` permission, needs no mutable external store, and permits stale requests to be filtered against live PR state.
- **Use the Actions REST runs/jobs API — rejected.** The live workflow token received `403 Resource not accessible by integration` from the runs endpoint despite the declared `actions:read` permission. Adding a PAT or write-capable credential is outside this decision's security boundary.

## Consequences and trade-offs

- Multiple T1 jobs may start lightweight queue-gate steps concurrently; only the oldest valid request for a slot proceeds to expensive tests. Waiting jobs use hosted runner time, so the queue timeout is bounded and queue diagnostics must remain actionable.
- The queue is durable for the lifetime of the associated check suites and check runs. Completed T1 checks are terminal and no longer occupy a slot; active `ci-pr` suites remain visible through the Checks API.
- GitHub-hosted runner scheduling remains outside repository control. The queue fixes concurrency-group pending replacement after jobs start; it does not claim to fix runner capacity or GitHub-wide Actions availability.
- If an older run is cancelled, closed, withdrawn, stale, or no longer admitted, it ceases to block later valid requests. If GitHub API evidence is incomplete, the current request fails closed.
- The queue script and deterministic unit tests are part of the target repository. Any future change to slot labels, CI_MODE, path classification, or T1 workflow identity must update the queue and its tests together.

## Requirements and component traceability

| Requirement ID | Component / bounded context | Implementation Issue | Verification evidence |
|---|---|---:|---|
| none — no product requirement is changed; this decision governs repository CI orchestration | `ci-pr` T1 admission and the two labelled CI slots | #1103 | `tests/test_ci_t1_queue.py`, `tests/test_ci_workflow.py`, `tests/test_ci_tier_policy.py`; exact-head hosted T1 pending |

## Risks and revisit triggers

- Waiting jobs use hosted runner capacity while an older valid request completes. Revisit if observed queue wait consumes disproportionate runner capacity or the repository's slot policy changes.
- The coordinator reads GitHub Checks and Pull Requests APIs. Revisit if GitHub changes check-run PR metadata, check-suite status, details URLs, API pagination, or concurrency-group semantics.
- A queue timeout fails explicitly rather than silently dropping a request. Revisit the timeout if measured T1 duration or legitimate queue depth changes materially.
- The queue is not a runner-capacity controller and does not guarantee GitHub-hosted runner availability. Runner-allocation failures remain infrastructure failures.
- Any change to slot labels, CI_MODE, docs-only classification, workflow name, or T1 job identity requires coordinated updates to the queue implementation, workflow tests, and this ADR.

## Review history

| Date | Reviewer / owner | Outcome | Evidence / follow-up |
|---|---|---|---|
| 2026-12-23 | Delegated engineering agent under ADR 0017 | Initial decision recorded; periodic review pending | Issue #1103; exact-head hosted T1 pending |

## Verification

- Unit tests cover three same-slot requests and run-ID ordering, pending check suites without a T1 check run, terminal T1 release, closed/draft/stale-head/stale-base requests, empty PR metadata, removed slot labels, docs-only requests, CI_MODE admission, details-URL run-ID extraction, and idempotent retry.
- Workflow tests assert the per-PR cancellation group remains, the cross-PR T1 concurrency group is absent, queue admission runs before expensive toolchain/test steps, and the required read-only permissions are present.
- Hosted validation must pass on the exact PR head. Supervisor T0, exact-head T1, Commit Identity, SBOM, image security, firmware matrix, documentation checks, and the authorized merge gate remain independent required evidence.
