# Project status

Last updated: 2026-11-24  
Canonical source: docs/spec/ENGINEERING.md  
Current owner authorization: M0–M5 planning and implementation, recorded in Issue #4 comment on 2026-11-24 and ADR 0014. This does not waive milestone entry/exit gates or any human gate.

## Repository baseline

- Main HEAD at last live check: 2a1191e05b6ba69ac0f950b3b7da9cc83e40ffdc.
- Merged foundation PRs: #15 (agent DAG/orchestration contract), #18 (previous single-active T1 policy), #20 (sanitized evidence manifest schema/validator).
- PR #21 was closed as superseded by PR #31 on 2026-11-24. Its historical T1 run #56 passed on exact head c912422545033ce65e54405f9c8101290624aed4, but does not validate PR #31.
- PRs #23, #24, and #26 were closed as superseded after their changed paths were consolidated into PR #31; their source branches are retained. PR #31 targets main, is Ready for review, and GitHub reports it mergeable. Exact-head T1 and docs CI now pass; local T0 evidence remains outstanding.
- The plan on PR #31 contains six milestone epics and 48 tasks. The 48-task count is intentional: four additional tasks isolate research, recipes, owner billing configuration, and algorithm acceptance decisions. The plan is not on main and has not been seeded into GitHub Issues; `just plan` has not been executed.

## Verification

- Existing merged T1 evidence is limited to the exact PR runs listed above; it does not verify the new PR #31 code.
- Verified snapshot before this STATUS refresh: PR #31 was Ready for review at head `234e5c179a2e9aa5d2643bc4f969454f5d015b04`. Exact-head `ci-pr` run #271 (`t1`) and `ci-docs` run #143 (`docs`) both completed successfully. T1 included Rust format, Clippy, Rust workspace tests, 175 Python tests, manifest-generated result table checks, requirements/hazard traceability, documentation integrity, and size policy. T0 (`just check`) has not been executed in this connector session; no SHA-bound T0 evidence or `t0-passed` label exists.
- Repository Actions Variable `CI_MODE=lean` was verified by the owner via `gh variable get`. CI minutes used and budget utilization remain UNVERIFIED; lean mode is admission policy, not a billing measurement.
- The budget guard implementation is in PR #31; owner scope/cap, billing token permission, fallback approval, and CI_MODE write permission remain human-gated in M0-BUDGET-OWNER.
- The merge gate requires closing Issue references for ordinary task PRs; the one-time bootstrap exception is limited to the explicit `<!-- helmet-bootstrap:m0 issue:4 -->` marker and a live check that Issue #4 remains open. These regression tests passed in the 175-test Python suite.
- The merge gate now checks the latest required workflow run and its `t1`/`docs` job for the exact PR and head SHA, rather than relying only on `gh pr checks` (which can treat skipped workflows as non-failing). These regression tests passed in the 175-test Python suite. Worker retry handling fast-forwards only when safe, preserves divergent refs, and preserves dirty worktrees; the related regression tests also passed.
- A real worker requires HELMET_AGENT_COMMAND and an isolated worktree runner. Neither is configured in this connector session. A separate independent-review runner is also not configured; safety PRs remain unmergeable without its review record.

## Domain implementation

No production helmet-domain implementation is claimed. Rust physiological algorithms, sensor adapters, protocol codec, firmware, simulator, PyO3 binding, evaluation pipeline, gateway, dashboard, HIL, and scientific validation remain NOT_STARTED or decision-gated. Simulation cannot be labelled physiological validation.

## Human gates and external dependencies

- M0: budget scope/cap/billing permissions; provisioning and access verification for the owner-selected private `helmet-evidence` repository; encryption/key handling, offline copy and restore drill; repository Administration read-back; blind onboarding and independent safety review.
- M1: sensor contracts, dataset licences/redistribution, algorithm acceptance, alert thresholds/debounce/hysteresis.
- M2: MCU and protocol decisions.
- M3: privacy, retention, access and deletion policy.
- M4: physical board/sensors and HIL access.
- M5: ethics/data approval, confirmatory preregistration, final paper claims.
- Research workers may prepare proposals marked AWAITING-HUMAN; no proposal is treated as approval or merged by the orchestrator.

## Current state

STATE: IMPLEMENTATION-IN-PR  
Do not report CI minutes, budget utilization, medical accuracy, fall-detection performance, battery life, or hardware verification without retained evidence and exact SHA/run references.

## Archive and backup decision (2026-11-24)

- ADR 0016 records the owner-approved decision: GitHub Releases for allow-listed sanitized derived bundles; private `helmet-evidence` for encrypted weekly repository backups and permitted large derived outputs.
- The GitHub connector available in this execution session exposes no repository-creation operation. `helmet-evidence` was not provisioned; existence, access, token scope, encryption secrets, offline copy, and restore are UNVERIFIED/BLOCKED.
- M0-ARCHIVE remains human-gated until those operational proofs exist. No raw human data, direct identifiers, recordings, restricted datasets, credentials, or private keys may enter Git, Releases, Actions artifacts, or the backup repository.

## Branch consolidation audit (2026-11-24)

- Fifteen `agent/*` branches are currently visible, including the PR #31 head. All fourteen other branch heads have commits not contained in the PR #31 branch (the branch-to-PR comparisons report non-zero behind counts); they are not safe deletion candidates.
- The fourteen side branches remain retained because each has unique commits relative to PR #31. No branch was force-updated or deleted.
- PR #31 has not been merged: exact-head T1/docs are green, but T0 `just check` evidence and the matching `t0-passed` label are still absent.


## Current truth

Live GitHub state checked 2026-11-24: PR #31 is open, ready for review, and targets main. Latest verified head snapshot is `234e5c179a2e9aa5d2643bc4f969454f5d015b04`; exact-head T1 run #271 and docs run #143 both passed. `CI_MODE=lean` is verified by the owner. T0 `just check` and SHA-bound T0 evidence are not recorded; these remain merge blockers.

## Milestones

M0 remains in foundation closeout and is not accepted. The M0–M5 plan defines six epics and 48 tasks, but has not yet been seeded into GitHub Issues. M1–M5 remain planned and dependency-gated; no domain implementation, hardware verification, or scientific validation is claimed.

## Unverified / blocked

- Earlier docs run #134 and T1 run #263 failed on older heads; the documentation contract and T1 regressions were repaired. Exact-head docs #143 and T1 #271 pass on the verified snapshot.
- T0 `just check` has not been run in this execution environment; exact-head T0 evidence and the `t0-passed` label are absent.
- The private evidence archive, encryption/key controls, offline copy, and restore drill remain human-gated and unverified.
- Budget/Actions consumption is not verified; lean mode is an admission policy, not a billing guarantee.
