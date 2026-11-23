# ADR 0013: GitHub Actions billing usage source

- Status: Proposed; account-level verification pending
- Date: 2026-11-23
- Decision owner: Repository owner
- Scope: M0 CI budget measurement

## Context

The canonical specification §21.1 records an earlier expectation that the personal-account billing usage endpoint requires a classic personal access token. Current official GitHub REST documentation describes the user billing usage report as available to fine-grained personal access tokens with the user Plan permission (read), subject to the account being on the enhanced billing platform.

The documented endpoint is GET /users/{username}/settings/billing/usage with year/month query parameters. Its response contains usageItems with product, unitType, and quantity fields. Actions minutes are selected by product=Actions and unitType=minutes.

Documentation is not proof that this account has the required billing platform, token permission, or endpoint access.

## Decision

The budget tool attempts the official user billing usage endpoint first. It requires an explicitly configured monthly allowance and fails closed if either usage or allowance is unavailable.

If the endpoint is unavailable, the tool estimates rounded per-job Linux duration from this repository's Actions runs. This fallback is repository-scoped, not account-wide, and MUST NOT authorize account-wide spend unless an owner-approved repository budget scope is explicitly configured.

No 2,000-minute allowance, artifact quota, cache quota, runner multiplier, or Codespaces entitlement is assumed here.

## Verification status

- Official endpoint and token permission model: DOCUMENTED from GitHub REST documentation.
- Current account enhanced-billing eligibility: UNVERIFIED.
- Actual endpoint response for this account: UNVERIFIED; no billing credential is available to this agent session.
- Monthly Actions allowance and current account usage: UNVERIFIED.
- Repository fallback: implemented as a conservative estimate; not yet executed in an authenticated CLI session.

## Sources

- https://docs.github.com/en/rest/billing/usage — accessed 2026-11-23.
- https://docs.github.com/en/actions/how-tos/monitor-workflows/view-job-execution-time — accessed 2026-11-23.
- https://docs.github.com/en/rest/actions/workflow-runs — accessed 2026-11-23; workflow-run usage endpoint is documented as closing down, so it is not selected as the fallback.

## Consequences

- The owner must configure the monthly allowance from verified account entitlement before T1–T4 admission can be authorized.
- A missing or stale CI_MODE is treated as unverified and blocks hosted test admission.
- The earlier classic-token-only expectation is superseded for implementation by current official endpoint documentation, pending the real account call.
