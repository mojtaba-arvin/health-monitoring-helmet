# CI scheduling and budget controls (M0)

## T1 admission and concurrency

`.github/workflows/ci-pr.yml` uses one repository-wide concurrency group, `ci-pr-t1`, with `cancel-in-progress: false`.

- At most one T1 run is active for this workflow group.
- GitHub keeps at most one pending run in the group. A newer pending run replaces the older pending run; this is a latest-pending policy, not a FIFO queue.
- A running T1 is not cancelled when another PR is updated.
- Different PRs therefore do not create parallel T1 runners. A superseded pending SHA must not be reported as verified.
- Draft PRs skip T1. Skipped is not passed; mark the PR ready for review to request the run.
- After a run starts, verify its head SHA equals the current PR head before treating it as evidence. If the PR changes, the old run is stale for the new head.

This intentionally chooses bounded cost and latest-state validation over a FIFO queue. Do not add another concurrency group to the same T1 job or split T1 into multiple billable jobs without measuring the billing and runtime impact.

## CI modes and manual controls

The existing `CI_MODE=frozen` repository variable is an admission freeze: T1 runs only when the PR carries the `ci-allow` label. This is an operational override, not a billing-aware budget guard. Keep the default unset/normal unless the owner intentionally freezes CI.

T0 remains local and should run before pushing. T2/T3/T4 remain disabled until each has a real command, pinned dependencies, explicit permissions, runtime bounds, and a cost owner. Never add empty jobs merely to create tiers.

## Budget truth and fail-closed policy

Actual Actions entitlement, consumption, billing API access, monthly allowance, and Codespaces entitlement are account-specific and have not been verified in this repository session. No numeric monthly cap is asserted. The current `just budget` command remains informational.

Until a trusted billing source and owner-approved ceiling exist:
1. Do not estimate remaining minutes from plan assumptions.
2. Do not let a workflow infer a budget from elapsed runtime or a proposed target.
3. If the owner freezes CI, require explicit `ci-allow` admission as above.
4. Preserve run IDs, head SHAs, conclusion, and timestamps for audit.
5. Treat missing, skipped, cancelled, stale-SHA, and unavailable billing data as UNVERIFIED, not as success or zero spend.

A future billing guard must define its source endpoint, permissions, timezone/window, currency, rounding, cache freshness, fail-closed behaviour, emergency override, and audit log in an ADR before it can block or admit CI automatically.

## Cost and throughput checks

- Keep T1 as one job unless a measured wall-clock benefit exceeds per-job billing rounding.
- Use pinned action SHAs and least-privilege permissions.
- Avoid duplicate push and pull_request validation for the same change unless a separate trust boundary requires it.
- Continue independent local work while a T1 run is pending or active; do not launch another hosted T1 to bypass the queue.
- Re-run only after a meaningful source change or an explicit failed-job retry; retain the failed attempt record.
