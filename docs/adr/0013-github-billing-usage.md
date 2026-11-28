# ADR 0013: GitHub Actions billing research — superseded

- Status: Superseded by owner decision on 2026-11-24
- Decision owner: Repository owner
- Scope: Historical research only; no implementation or milestone gate

## Historical context

This ADR records research into GitHub Actions billing APIs, plan allowances, and account-level usage permissions performed while evaluating a project-specific budget guard. Its account-specific entitlement and usage observations were not verified and must not be treated as current account facts.

## Superseding decision

On 2026-11-24, the owner decided that this project will not build a dedicated billing integration, Actions usage meter, monthly cap, billing-token workflow, or automated `CI_MODE` budget refresh. GitHub-native Actions controls are sufficient for the current project. CI admission remains controlled by the repository's `CI_MODE` variable and the two-slot policy in ADR 0014.

Consequences:
- Remove `tools/budget.py`, `.github/workflows/budget-guard.yml`, and budget-specific tests and recipes.
- Do not request billing API credentials, billing secrets, account scopes, monthly caps, or variable-write permission.
- `CI_MODE` is an admission-policy setting only; it is not a usage measurement or proof of budget remaining.
- No budget enforcement task or billing approval is an M0 exit criterion.
- T2/T3 are admitted automatically by CI_MODE and bounded global slots; T4 remains in its dedicated evidence workflow. No per-task human approval label or project-specific billing check is used.
- Historical research is retained for traceability only and must not be used to reopen the rejected implementation.

## References

- https://docs.github.com/en/billing/concepts/product-billing/github-actions
- https://docs.github.com/en/rest/billing/usage
- https://docs.github.com/en/actions/reference/limits
