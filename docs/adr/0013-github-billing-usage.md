# ADR 0013: GitHub Actions budget measurement and plan constraints

- Status: Proposed; account-specific billing verification pending
- Date: 2026-11-23
- Decision owner: Repository owner
- Scope: M0 CI budget measurement, admission, and merge strategy

## Context

The master orchestration request refers to a 2,000-minute monthly GitHub Free budget. Current official GitHub documentation does not describe the Free allowance as a fixed number of minutes. It lists 500 MB of shared Actions artifact/Packages storage and $12 USD of included compute usage per month for GitHub Free personal accounts and GitHub Free organizations. GitHub Pro lists 1 GB and $18 USD; GitHub Team lists 2 GB and $18 USD; Enterprise Cloud lists 50 GB and $300 USD. GitHub explicitly states that included compute is a monetary amount, not a fixed number of minutes. Eligible private/internal standard-runner usage draws against that amount; self-hosted runner usage is free.

Therefore, 2,000 minutes MUST NOT be represented as a verified GitHub Free entitlement. It may only be used as an owner-configured internal minute cap, independent of the account's included compute allowance.

The user billing usage endpoint is documented at GET /users/{username}/settings/billing/usage. The user endpoint requires a fine-grained token with Plan (read) permission. The organization usage endpoint requires Administration (read) and is available only to organizations on the enhanced billing platform. Usage items can include quantity, unitType, pricePerUnit, grossAmount, discountAmount, netAmount, and repositoryName. The actual account's eligibility and response remain unverified until a billing-authorized call succeeds. The user endpoint itself is also limited to users with access to the enhanced billing platform; documented token types are GitHub App user access tokens and fine-grained personal access tokens with Plan (read). A repository installation token alone is not sufficient. If the account lacks enhanced-billing eligibility or the required user token, account-level usage must remain UNVERIFIED.

The included compute allowance is shared across eligible compute products, so an Actions-only usage report must not be presented as the complete account compute balance. This implementation uses an explicitly configured repository budget scope unless the owner deliberately selects account scope.

## Decision

1. The budget guard measures Actions minute quantity and gross USD cost from `product=Actions`, `unitType=minutes` usage items. `ACTIONS_BUDGET_SCOPE=account` means account-wide Actions usage only; it is not the complete shared compute balance across every GitHub product. `ACTIONS_BUDGET_SCOPE=repository` filters by `repositoryName`. Gross cost is used conservatively.
2. The primary budget is an owner-configured monthly USD cap. An optional owner-configured minute cap is an additional internal policy, not a GitHub plan entitlement.
3. When both caps are configured, CI_MODE is selected using the larger of the two utilization ratios. The thresholds remain normal <= 60%, lean > 60% and <= 85%, and frozen > 85%.
4. If the billing endpoint is unavailable, the repository fallback sums supported Ubuntu-hosted job durations across every run attempt in the UTC calendar month. Unknown runner classes, incomplete timestamps, or incomplete usage fail closed. It may estimate USD only with an explicitly configured `ACTIONS_LINUX_PRICE_PER_MINUTE_USD`; it never assumes a price or a 2,000-minute allowance.
5. A repository-scoped fallback cannot authorize an account-wide budget. Missing scope, caps, pricing needed for the selected cap, unknown runner types, or incomplete usage data fail closed to CI_MODE=unverified.
6. The current workflow uploads no Actions artifacts. Evidence outputs belong in Releases/private evidence storage, not temporary workflow artifacts.
7. Merge queue is not used. GitHub documents merge queues for public repositories owned by organizations or private repositories owned by organizations using GitHub Enterprise Cloud. This repository is private and personally owned. A live rulesets API request also returned 403 with an explicit Pro-or-public entitlement message.

## Verification status

- Free/Pro/Team/Enterprise included compute and artifact storage values: DOCUMENTED in current official GitHub plan and Actions billing documentation.
- Fixed 2,000-minute GitHub Free entitlement: NOT SUPPORTED by current official documentation; do not assume it.
- Actual account plan and billing-cycle allowance: UNVERIFIED.
- User billing endpoint permission and response for this account: DOCUMENTED API contract; actual account call UNVERIFIED because this session has no billing-authorized credential.
- Actions usage report fields and repository attribution: DOCUMENTED.
- Repository visibility: PRIVATE, verified from the live repository API.
- Rulesets: unavailable; live API returned 403 with an explicit Pro-or-public entitlement message.
- Branch protection: UNVERIFIED; live API returned 403 because the connected integration lacks access.
- Merge queue: not eligible under the documented private-repository ownership/plan requirements.
- Budget guard implementation and unit tests: present in PR #31; T0 has not yet run. The authenticated billing endpoint and repository fallback have NOT been executed in this session.
- `account` scope is account-wide Actions usage only, not the account's complete shared compute usage. `repository` scope filters Actions usage by `repositoryName`.

## Sources

- https://docs.github.com/en/actions/reference/limits — accessed 2026-11-24.
- https://docs.github.com/en/billing/concepts/product-billing/github-actions — accessed 2026-11-24.
- https://docs.github.com/en/rest/billing/usage — accessed 2026-11-24.
- https://docs.github.com/en/rest/authentication/permissions-required-for-github-apps — accessed 2026-11-24.
- https://docs.github.com/en/get-started/learning-about-github/githubs-plans — accessed 2026-11-24.
- https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request-with-a-merge-queue — accessed 2026-11-24.
- https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets — accessed 2026-11-24.
- https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/managing-a-branch-protection-rule — accessed 2026-11-24.

## Consequences

- The owner must set `ACTIONS_BUDGET_SCOPE` to `account` or `repository` and at least one explicit monthly budget cap before hosted CI admission can be authorized.
- `ACTIONS_MONTHLY_BUDGET_MINUTES`, if set, is an internal policy cap over measured Actions runner minutes only. It is not a GitHub Free plan allowance.
- `ACTIONS_MONTHLY_BUDGET_USD` is the preferred Actions USD cap. `ACTIONS_LINUX_PRICE_PER_MINUTE_USD` is required only when the repository fallback is used with a USD cap.
- A missing, stale, or unverified CI_MODE blocks hosted test admission.
- The old 2,000-minute assumption is superseded by current official billing documentation; this is a documented specification deviation, not an implementation shortcut.
