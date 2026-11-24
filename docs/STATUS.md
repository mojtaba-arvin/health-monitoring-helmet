# Project status

Last updated: 2026-11-24  
Canonical source: docs/spec/ENGINEERING.md  
Current owner authorization: M0–M5 planning and implementation, recorded in Issue #4 comment on 2026-11-24 and ADR 0014. This does not waive milestone entry/exit gates or any human gate.

## Repository baseline

- Main HEAD at last live check: 2a1191e05b6ba69ac0f950b3b7da9cc83e40ffdc.
- Merged foundation PRs: #15 (agent DAG/orchestration contract), #18 (previous single-active T1 policy), #20 (sanitized evidence manifest schema/validator).
- PR #21 was closed as superseded by PR #31 on 2026-11-24. Its historical T1 run #56 passed on exact head c912422545033ce65e54405f9c8101290624aed4, but does not validate PR #31.
- PRs #23, #24, and #26 were closed as superseded after their changed paths were consolidated into PR #31; their source branches are retained. PR #31 now targets main and GitHub reports its merge state clean. It remains Draft and has no T0/T1 verification.
- The plan on PR #31 contains six milestone epics and 48 tasks. The 48-task count is intentional: four additional tasks isolate research, recipes, owner billing configuration, and algorithm acceptance decisions. The plan is not on main and has not been seeded into GitHub Issues; `just plan` has not been executed.

## Verification

- Existing merged T1 evidence is limited to the exact PR runs listed above; it does not verify the new PR #31 code.
- At the 2026-11-24 review snapshot before this STATUS refresh, PR #31 was Draft at head `d9a783e14268585a1f5b2955e5290cf0c3873187`. `ci-pr` run #253 (`t1` job) and `ci-docs` run #125 (`docs` job) both completed with conclusion `skipped`; the combined commit-status endpoint returned no statuses. These are not T0/T1 evidence. T0 (`just check`) has not been executed in this connector session; no T1 job has passed.
- CI minutes used: UNVERIFIED. Current vars.CI_MODE: UNVERIFIED in this session. No live billing endpoint call or authenticated repository-variable read has been performed.
- The budget guard implementation is in PR #31; owner scope/cap, billing token permission, fallback approval, and CI_MODE write permission remain human-gated in M0-BUDGET-OWNER.
- A further merge-gate defect was fixed: ordinary task PRs still require closing Issue references, while the one-time bootstrap can use only the explicit `<!-- helmet-bootstrap:m0 issue:4 -->` marker and a live check that Issue #4 remains open. Regression assertions were added; they have not run.
- Static review found that the merge gate relied on `gh pr checks` alone, which can treat skipped workflows as non-failing. PR #31 now adds explicit exact-PR/exact-head checks for the latest required workflow run and its `t1`/`docs` job; tests were added, but neither the script nor tests have been executed here. Worker retry handling now fast-forwards an existing local task branch only when Git permits a fast-forward, never resets divergent refs, and reports worktree-cleanup failures without masking the worker result. Regression tests were added for fast-forward and divergence; they remain unexecuted.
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

- PR #31 is the only open PR. Seventeen `agent/*` branches were compared against `main`; active M0 changes are consolidated in PR #31.
- The only changed-path names outside PR #31 were `evidence/MANIFESTS.md` and `docs/spec/HUMAN-GATES.md`, whose branch contents are byte-identical to `main`, plus `tools/docs_check.py` from `agent/6-specification-alignment`, which is older than the current main version and was not cherry-picked.
- Source branch refs are retained. No stale branch was force-updated or deleted. PR #31 has not been merged because exact-head T0/T1 evidence is absent.


## Current truth

Live GitHub state checked 2026-11-24: PR #31 is open, ready for review, and targets main. Its current head is `b35122cd714456b05ab21503ed89425a21b508c2`. Repository Actions Variable `CI_MODE=lean` is verified by the owner. Exact-head CI runs #262 (T1) and #134 (docs) were admitted; docs failed and T1 was still running at the last check. No T0 run or SHA-bound T0 evidence is recorded. These are blockers, not completed gates.

## Milestones

M0 remains in foundation closeout and is not accepted. The M0–M5 plan defines six epics and 48 tasks, but has not yet been seeded into GitHub Issues. M1–M5 remain planned and dependency-gated; no domain implementation, hardware verification, or scientific validation is claimed.

## Unverified / blocked

- Docs CI #134 failed because required markers are absent in AGENTS.md, docs/STATUS.md, and docs/spec/AGENT-READINESS.md. The required markers are being restored without weakening tools/docs_check.py.
- T1 CI #262 had completed Rust format, Clippy, and Rust tests successfully; Python and subsequent gates were still running at last inspection.
- T0 `just check` has not been run in this execution environment; exact-head T0 evidence and the `t0-passed` label are absent.
- The private evidence archive, encryption/key controls, offline copy, and restore drill remain human-gated and unverified.
- Budget/Actions consumption is not verified; lean mode is an admission policy, not a billing guarantee.
