# Project status

Last updated: 2026-11-24  
Canonical source: docs/spec/ENGINEERING.md  
Owner authorization: M0–M5 planning and implementation, recorded in Issue #4 and ADR 0014. This does not waive sequential milestone entry/exit gates or human approvals.

## Repository baseline

- Main HEAD before bootstrap PR #31: `2a1191e05b6ba69ac0f950b3b7da9cc83e40ffdc`.
- Owner live readback confirmed labels, M0–M5 milestones, private visibility, squash-only/manual merge, auto-merge off, delete-branch-on-merge, wiki off, and projects off; see Issue #4.
- Merged foundation PRs include #7–#20; PR #31 consolidates the issue-driven M0–M5 plan, orchestration, trusted T0, and merge controls.
- PR #31 was merged to `main` at `617f69d54da837994c7c3e6b618e4797f7594a86` on 2026-11-24. Its exact head was `c1f7a755c0966433b8de1e4eb6857a75c660f73a`; `ci-pr` #348 and `ci-docs` #218 passed on that head.
- The first post-merge `seed-plan.yml` dispatch, run `45438667980`, failed before creating Issues: `tools/seed-plan.py` could not import the `tools` namespace because the repository root was absent from `PYTHONPATH`. No seed or gate closure is claimed from that run.
- PR #32 (`fix/seed-plan-pythonpath`) merged on 2026-11-24 at `e559f104d26f9bb787bee0634f508d012c4aa83a`; exact head `c7782c2dfcc7393efda682b95bf4ba7b27c7f8d1`. `ci-pr` run #361 and `ci-docs` run #229 passed on that head; the hosted `bootstrap_merge` job executed `tools/merge.sh` successfully.
- PR #32 also installed `.github/workflows/authorized-merge.yml`: future owner-authored, same-repository PRs to `main` are gated on a GitHub-hosted runner. It checks out trusted `main` code only, waits for exact-head `ci-pr`/`ci-docs`, then executes the canonical `tools/merge.sh`; no local shell is required for future merges.
- The canonical plan contains 6 milestone epics and 46 tasks. PR #90 normalized the GitHub CLI `blockedBy` GraphQL connection shape; PR #92 made parent reconciliation idempotent by reading existing REST sub-issues; PR #94 added bounded retries for transient GitHub API errors. All three fixes are merged.
- **Successful M0 seed evidence:** trusted catch-up run `45449163491`, attempt 3, completed successfully on 2026-11-24. The runner checked out trusted `main` at `cb3c7817627be63a430a5e261fac0752cb00c062`. Live readback confirms 6 epics and 46 task Issues, with all 46 tasks linked to the correct epic (M0 9, M1 14, M2 6, M3 6, M4 4, M5 7). The seeder completed the full dependency reconciliation successfully; independent readback verified all 9 M0 dependency sets exactly match `docs/plan/plan.yaml`.
- The seeder closed the 7 verified non-human M0 tasks: `M0-PLAN`, `M0-MERGE`, `M0-CI`, `M0-EVIDENCE`, `M0-RECIPES`, `M0-BOOTSTRAP`, and `M0-ENTRY`. The separate `tools/gates.py --close` steps for `M0-BOOTSTRAP` and `M0-ENTRY` passed. `M0-ONBOARDING` (#48) remains OPEN / NOT RUN; `M0-CLOSEOUT` (#51) and the M0 ledger (#4) remain OPEN pending independent onboarding.
- PR #94 (`fix(seeder): retry transient GitHub API failures`) merged at `cb3c7817627be63a430a5e261fac0752cb00c062`. Its exact head `df8f8064a295e7c03c05e6e56e2bd48f5d045b2f` passed `ci-pr` and `ci-docs`; the hosted canonical merge gate completed successfully.
- The PR #32 merge used `GITHUB_TOKEN`, which suppressed the follow-on `push` event. The trusted one-time `workflow_run` catch-up completed successfully on attempt 3 after PR #94. PR #96 removes the retired branch-scoped recovery workflow; the permanent `.github/workflows/authorized-merge.yml` and original `.github/workflows/seed-plan.yml` remain.
- CI evidence is SHA-specific. Do not reuse earlier green statuses for later commits.

## Owner decisions that must persist

- No project-specific billing integration, usage meter, monthly spend cap, billing secret, or automated budget guard. GitHub-native Actions controls are sufficient. `CI_MODE` is admission policy only, not a billing measurement. ADR 0013 is superseded.
- Sanitized derived evidence belongs in allow-listed GitHub Release assets with source SHA, manifest, classification, and checksums. Release assets are not immutable backups and can be deleted by a write-authorized actor. Private `helmet-evidence` provisioning, encrypted backups, offline copies, and restore drills are not M0 gates. ADR 0016 records this.
- Independent safety review is not a pre-product M0 gate. It remains mandatory for future safety-sensitive code changes; the author cannot self-approve.
- Acceptance reconciliation is documentation maintenance, not an independent M0 gate.
- Blind Onboarding remains a substantive M0 requirement and must be run by a genuinely independent clean agent session with no history of the owner conversation. Self-review is not evidence.
- GitHub Free branch/ruleset limitation is accepted with ADR 0004 compensating controls. `tools/merge.sh` remains the sole authorized merge path; `.github/workflows/authorized-merge.yml` runs it on GitHub-hosted runners. Main-guard is detective, not preventive.
- The owner authorized merging non-human-gated engineering tasks only after exact-head CI, dependencies, and all applicable human gates pass. Never bypass the sole merge path.

## Milestones

| Milestone | Current state | Exit/entry boundary |
|---|---|---|
| M0 | Plan seeded and dependency graph reconciled; 7 non-human foundation tasks closed; Blind Onboarding not run | Complete independent Blind Onboarding, then pass M0-CLOSEOUT |
| M1 | Planned; not started | M0 closeout first; sensor contracts, dataset rights, algorithm acceptance and alert thresholds require human approval |
| M2 | Planned; not started | M1 gate first; MCU and wire protocol require owner approval |
| M3 | Planned; not started | M2 gate first; privacy, retention, access and deletion require approval |
| M4 | Planned; not started | M3 gate first; physical board/sensors and HIL access require approval |
| M5 | Planned; not started | M4 gate first; ethics, consent, data rights, preregistration and scientific claims require approval |

No production helmet-domain implementation, hardware verification, physiological accuracy, or scientific validation is claimed.

## Tooling and execution limits

- The GitHub connector can read and update repository files, PRs, Issues, and workflow metadata. It cannot execute commands in the owner's local shell or a local worker worktree. GitHub-hosted Actions can execute the canonical merge script and CI; a genuinely independent clean agent session is still required for Blind Onboarding.
- The external worker adapter still requires a configured `HELMET_AGENT_COMMAND` and isolated worktree runner. A task DAG is not a running multi-agent runtime.
- CI evidence is commit-specific. Latest verified PR head: `df8f8064a295e7c03c05e6e56e2bd48f5d045b2f` (`ci-pr` and `ci-docs` passed); latest verified `main` checkout used for M0 seeding: `cb3c7817627be63a430a5e261fac0752cb00c062`.
- Keep Issue #4 open as the M0 closeout ledger until independent onboarding evidence is recorded and M0-CLOSEOUT (#51) passes. The bootstrap PRs are already merged through the authorized script.

## Current state

STATE: HOSTED-MERGE-ACTIVE; PLAN-SEEDED; DEPENDENCIES-RECONCILED; M0-FOUNDATION-GATES-CLOSED; BLIND-ONBOARDING-PENDING



## Current truth

PRs #31, #32, #35, #37, #90, #92, and #94 are merged. The canonical hosted merge gate is active. The successful catch-up run and full issue graph are recorded above and in Issue #4's M0 ledger comment.

The 7 M0 foundation tasks and both non-human bootstrap/entry gates are closed. M0-ONBOARDING (#48) is OPEN / NOT RUN; M0-CLOSEOUT (#51) and epic Issue #4 remain open. M1–M5 product implementation has not started and remains phase-gated.

## Unverified / blocked

- Independent Blind Onboarding has NOT RUN; a genuinely separate clean agent session is required. This session cannot satisfy that independence requirement. The next operator must execute `docs/spec/ONBOARDING-TEST.md` against the then-current exact `main` SHA, record reviewer/session identity, answers, and findings in Issue #48, and only then run the M0-CLOSEOUT gate.
- Future PR merges must use the hosted `.github/workflows/authorized-merge.yml` entry point, which executes `tools/merge.sh` from trusted `main`. Never use the GitHub merge API directly.
- The external worker runtime is not configured in this connector session; autonomous worktree workers are not running.
- Sanitized Release-asset publication is planned under M5; it is not implemented yet and is not an M0 gate.
