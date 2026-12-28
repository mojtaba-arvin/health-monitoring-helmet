# Branch Lifecycle Customization

This repository follows `skills/branch-lifecycle-governance/SKILL.md` for inventory completeness, exact-SHA checks, PR/workflow safety, authorized merge, and safe deletion. This file records the repository owner's explicit disposition preference; it does not weaken those safeguards.

## Disposition preference

Do not archive branches or create archive tags merely to retain branch history or reduce branch count.

For every non-default branch, choose one outcome:

1. **Wanted and mergeable:** complete the authorized PR merge, verify the merge SHA is reachable from `main`, then rely on GitHub's automatic head-branch deletion.
2. **Wanted but incomplete:** keep the work active and repair/update it until it is mergeable. Do not abandon useful work merely because it is incomplete or old.
3. **Unused, superseded, duplicate, or no longer wanted:** close the associated PR with the reason, verify the exact branch SHA, confirm no open PR, active workflow, release, or required checkpoint depends on it, then delete the exact ref.
4. **Unresolved:** retain the branch and stop destructive actions until ownership, purpose, or dependencies are clear.

Preserve evidence that is required for an acceptance claim in accepted repository artifacts (merged PRs, manifests, reports, and the evidence registry). Do not preserve an unused branch or create an archive ref/tag solely as a historical container.

## Non-negotiable safeguards

- New branches use exactly `<type>/issue-<number>` with no slug, as required by `docs/branch-naming-policy.md` and `scripts/validate_branch_name.py`. Existing slug refs are accepted only when the exact full ref appears in `.orchestrator/legacy-branch-refs.json`; this is a temporary migration allowlist, not permission to create new slug branches. Never create new `agent/*` branches. Dependabot may independently create `dependabot/<configured-ecosystem>/<safe-path>` refs for the ecosystems declared in `.github/dependabot.yml`; these are bot-owned automation branches, not task branches. Human agents must not create refs in that namespace.
- No numerical branch or PR capacity limit exists. Continue independent work when dependencies and paths permit.
- Never bulk-delete, force-push, rewrite history, or push directly to `main`.
- Before deletion, verify the exact expected SHA, no open PR head, no active workflow/checkpoint dependency, and target policy; re-read the ref after deletion.
- Do not reopen branch protection/Rulesets as an active workstream. Those decisions remain closed/non-blocking.
- A merged PR is not considered complete until its merge SHA is on `main`; branch cleanup follows that verification.
