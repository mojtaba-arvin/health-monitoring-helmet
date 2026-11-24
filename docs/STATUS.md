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
- The canonical plan contains 6 milestone epics and 46 tasks. The first hosted catch-up created all 6 epic Issues and all 46 task Issues, but failed during parent/dependency reconciliation on the `blockedBy` GraphQL connection shape. PR #90 fixes `blockedBy` connection normalization. The next run then exposed duplicate parent-link creation for M0-PLAN, which was already a sub-issue of the M0 epic. Issue #91 / PR #92 add idempotent parent reconciliation by reading the REST sub-issues list and scope the one-time catch-up to PR #92's owner-controlled retry branch. No dependency or gate completion is claimed until the idempotent rerun succeeds.
- The PR #32 merge used `GITHUB_TOKEN`; GitHub suppresses follow-on `push` workflow events from that token, so `seed-plan.yml` did not run automatically. Issue #34 / PR #35 add a trusted `workflow_run` catch-up path; Issue #36 / PR #37 add the exact-head `ci-docs` rerun as a trigger because re-running PR #32's `ci-pr` job also schedules its obsolete one-time bootstrap job. Only after the catch-up run succeeds may the six epics, 46 tasks, dependency edges, and gate closures be claimed.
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
| M0 | PRs #31 and #32 merged; hosted merge gate is active; 6-epic/46-task seeding is pending catch-up; Blind Onboarding not run | Seed the 46-task plan, close verified foundation tasks, and pass independent Blind Onboarding |
| M1 | Planned; not started | M0 closeout first; sensor contracts, dataset rights, algorithm acceptance and alert thresholds require human approval |
| M2 | Planned; not started | M1 gate first; MCU and wire protocol require owner approval |
| M3 | Planned; not started | M2 gate first; privacy, retention, access and deletion require approval |
| M4 | Planned; not started | M3 gate first; physical board/sensors and HIL access require approval |
| M5 | Planned; not started | M4 gate first; ethics, consent, data rights, preregistration and scientific claims require approval |

No production helmet-domain implementation, hardware verification, physiological accuracy, or scientific validation is claimed.

## Tooling and execution limits

- The GitHub connector can read and update repository files, PRs, Issues, and workflow metadata. It cannot execute commands in the owner's local shell or a local worker worktree. GitHub-hosted Actions can execute the canonical merge script and CI; a genuinely independent clean agent session is still required for Blind Onboarding.
- The external worker adapter still requires a configured `HELMET_AGENT_COMMAND` and isolated worktree runner. A task DAG is not a running multi-agent runtime.
- Do not claim CI verification for any commit after the exact SHA listed above until its own runs complete successfully.
- Keep Issue #4 open as the M0 closeout ledger until the independent onboarding evidence is recorded and the bootstrap has been merged through the authorized script.

## Current state

STATE: HOSTED-MERGE-ACTIVE; PLAN-SEED-ISSUES-CREATED; DEPENDENCY-RECONCILIATION-PENDING



## Seeder retry hardening

- PR #92 is merged. Its idempotent parent reconciliation eliminated the duplicate sub-issue failure.
- The next catch-up attempt reached GitHub label reconciliation but received a transient REST HTTP 503. The seeder currently fails immediately on transient `gh` API errors; PR #94 adds bounded exponential retry (5 attempts, 1/2/4/8-second waits) and unit tests; its exact-head CI is pending.
- The one-time catch-up workflow remains a recovery mechanism, not proof of a successful seed. Verify the exact hosted run, all 6 epic / 46 task markers, parent links, dependency edges, completed-task closures, and bootstrap/entry gate results before updating M0 state.

## Current truth

PR #31, #32, #35, and #37 are merged. The hosted canonical merge gate is active. The first trusted catch-up run created all 6 epics and 46 tasks, then failed on the `blockedBy` GraphQL response shape; Issue #89 tracks the normalization fix and a rerun.

## Unverified / blocked

- Independent Blind Onboarding has NOT RUN; a genuinely separate clean agent session is required. Self-review is not evidence.
- Future PR merges must use the hosted `.github/workflows/authorized-merge.yml` entry point, which executes `tools/merge.sh` from trusted `main`. Never use the GitHub merge API directly.
- The external worker runtime is not configured in this connector session; autonomous worktree workers are not running.
- Sanitized Release-asset publication is planned under M5; it is not implemented yet and is not an M0 gate.
