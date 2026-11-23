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

## Plan and feature-limit re-verification

The repository metadata endpoint confirmed that this repository is private. A live request to `GET /repos/mojtaba-arvin/health-monitoring-helmet/rulesets` returned HTTP 403 with GitHub's message: "Upgrade to GitHub Pro or make this repository public to enable this feature." This is direct evidence that repository rulesets are unavailable under the repository's current entitlement. It does not, by itself, identify every account billing detail.

A live request to `GET /repos/mojtaba-arvin/health-monitoring-helmet/branches/main/protection` returned HTTP 403, "Resource not accessible by integration." Branch-protection state is therefore UNVERIFIED; this response is an integration-permission limitation, not proof that no protection exists.

The current GitHub Actions limits page lists GitHub Free with 500 MB artifact storage, $12 USD included compute usage per month, and 10 GB cache storage per repository. A separate GitHub Actions billing page still lists 2,000 included minutes per month for GitHub Free. These published pages are inconsistent about the included compute allowance. Do not hardcode 2,000 minutes or translate $12 into minutes without account-specific billing evidence and runner pricing.

GitHub's merge-queue documentation limits merge queues to public repositories owned by organizations or private repositories owned by organizations using GitHub Enterprise Cloud. This private personal repository does not meet either documented eligibility condition; merge queue is not an available merge control for this repository under the documented eligibility rules.

## Live verification record

- Repository visibility: PRIVATE, verified from `GET /repos/mojtaba-arvin/health-monitoring-helmet`.
- Rulesets: unavailable; live API returned 403 with an explicit Pro-or-public entitlement message.
- Branch protection: UNVERIFIED; live API returned 403 because the connected integration lacks access.
- Merge queue: not eligible under the documented private-repository ownership/plan requirements.
- Current account plan, billing-cycle allowance, actual account-wide Actions usage, and billing endpoint response: UNVERIFIED. This session has no billing credential with the required user Plan (read) permission, and the connected GitHub integration does not expose the sensitive user billing endpoint.
- Artifact and cache allowances: documented plan-level values above; the actual account entitlement and current storage usage remain UNVERIFIED.

## Additional sources

- https://docs.github.com/en/actions/reference/limits — accessed 2026-11-23.
- https://docs.github.com/en/billing/concepts/product-billing/github-actions — accessed 2026-11-23.
- https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets — accessed 2026-11-23.
- https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue — accessed 2026-11-23.
- https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/managing-a-branch-protection-rule — accessed 2026-11-23.

## Consequences

- The owner must configure the monthly allowance from verified account entitlement before T1–T4 admission can be authorized.
- A missing or stale CI_MODE is treated as unverified and blocks hosted test admission.
- The earlier classic-token-only expectation is superseded for implementation by current official endpoint documentation, pending the real account call.
