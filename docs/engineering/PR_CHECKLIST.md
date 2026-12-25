# Pull request quality checklist

Version: 1.0.0

Every non-trivial PR must complete the checklist in the PR description. Mark an item not applicable only with a short reason.

- [ ] **Security:** validate trust boundaries, authorization, input handling, secrets, dependency provenance, and data exposure.
- [ ] **Tests:** add or update focused tests; run the relevant T1 suite and record exact-head evidence.
- [ ] **Documentation:** update user, operator, API, and architecture documentation where behavior or contracts change.
- [ ] **Accessibility:** verify keyboard operation, semantic labels, focus order, contrast, and reduced-motion behavior for UI changes.
- [ ] **Architecture:** check ownership boundaries, dependency direction, API/schema compatibility, failure modes, and observability.
- [ ] **Maintainability:** inspect cognitive complexity, cyclomatic complexity, function size, and duplication in changed Python source.
- [ ] **Technical debt:** link any accepted debt to an actionable Issue with an owner, priority, and review/expiry date.
- [ ] **Evidence:** keep claims within the software, simulation, and physical-acceptance boundaries; never infer hardware or regulatory acceptance from software tests.

The repository template at .github/PULL_REQUEST_TEMPLATE.md is the minimum required checklist. This document explains the review standard and is updated with policy changes.
