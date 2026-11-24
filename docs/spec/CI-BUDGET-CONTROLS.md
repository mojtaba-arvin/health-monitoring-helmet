# CI budget and admission controls

This is the operational policy for the canonical CI tiers in ENGINEERING.md §13. ADR 0013 records billing-source research; ADR 0014 records the owner-authorized two-slot admission policy.

## CI_MODE

The repository variable vars.CI_MODE is one of:

- normal: at most two T1 slots.
- lean: at most one T1 slot.
- frozen: no new T1 slots unless the PR has ci-allow; then one slot only.
- unverified: no new T1/T2/T3/T4 admission.

A missing, malformed, or unverified budget measurement must fail closed to unverified. The daily budget-guard workflow refreshes vars.CI_MODE. All workflows read CI_MODE; main-guard remains a detective safety check and is not disabled by budget mode.

## Usage measurement

tools/budget.py reads the official GitHub billing usage endpoint when authorized. ACTIONS_BUDGET_SCOPE must explicitly be account or repository. Account scope means account-wide Actions usage only; it is not the full shared compute balance across all GitHub products. Repository scope filters by repositoryName.

The guard measures Actions minutes and gross USD usage when available. If the billing endpoint is unavailable, repository fallback sums supported Ubuntu-hosted job durations across every run attempt in the UTC calendar month. Unknown runner classes, missing timestamps, incomplete usage, or missing scope/cap fail closed. A USD cap with repository fallback additionally requires ACTIONS_LINUX_PRICE_PER_MINUTE_USD; no runner price or Free-plan minute allowance is inferred.

Required owner inputs are ACTIONS_BUDGET_SCOPE, at least one of ACTIONS_MONTHLY_BUDGET_USD or ACTIONS_MONTHLY_BUDGET_MINUTES, billing usage access (or explicit approval of the repository fallback), and permission for the workflow to update vars.CI_MODE. These inputs are tracked by the human-gated M0-BUDGET-OWNER task. Actual account usage and CI_MODE remain UNVERIFIED until the authenticated check succeeds.

Thresholds: normal at or below 60%; lean above 60% through 85%; frozen above 85%. The requested tier must be allowed or just budget exits non-zero.

## T1 admission

- Draft PRs do not run T1.
- Normal admits ci-slot-1 and ci-slot-2; lean admits ci-slot-1 only; frozen admits ci-slot-1 only with ci-allow; unverified admits none.
- .orchestrator/ci_slots.json declares the two persistent slot labels. The orchestrator reserves labels before marking a PR ready and reconciles stale reservations if CI_MODE tightens.
- Job concurrency groups serialize each slot globally. Branch concurrency is keyed by github.ref and uses cancel-in-progress=true to cancel stale revisions on the same PR branch. Active runs are not cancelled by a mode change; they finish and consume their reserved capacity.
- Docs-only PRs use ci-docs, do not consume a T1 slot, and still respect CI_MODE. Frozen docs checks require ci-allow.
- T1 runs format, clippy, Rust tests, Python tests, evidence/claims checks, traceability, docs integrity, and size guard as applicable.

## Higher tiers and artifacts

- T2/T3 require a successful budget check and explicit manual invocation.
- T4 is disabled outside the dedicated evidence workflow. It requires a signed protocol/<id>-v1 tag, a valid OpenTimestamps proof, a versioned manifest, and allowed evidence destinations.
- Temporary Actions artifacts use retention-days: 1. Raw data, health recordings, secrets, and large logs are never uploaded as artifacts.
- Evidence is retained through the private evidence archive/Releases only after owner-approved destination, access, backup, and restore gates are complete.
- No merge queue is assumed. tools/merge.sh is the only serialized squash-merge path.

## Current verification state

The previous single-active T1 policy passed PR #18 T1 run #47 on exact head acdf6dccfb82a6a534113c56b88f10b9717c9ac5. The two-slot policy and budget guard are in PR #31 Draft and have not run T0/T1 in this connector session. Live billing usage, owner caps, repository variable values, billing permissions, and CI_MODE write permission are UNVERIFIED. Do not report CI minutes or budget utilization until measured.
