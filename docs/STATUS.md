# Project status

Last updated: 2026-11-24  
Canonical source: docs/spec/ENGINEERING.md  
Owner authorization: M0–M5 planning and implementation, recorded in Issue #4 and ADR 0014. This does not waive sequential milestone entry/exit gates or human approvals.

## Repository baseline

- Main HEAD before bootstrap PR #31: `2a1191e05b6ba69ac0f950b3b7da9cc83e40ffdc`.
- Merged foundation PRs include #7–#20; PR #31 consolidates the issue-driven M0–M5 plan, orchestration, trusted T0, and merge controls.
- PR #31 is open and targets main. Latest branch head: `7a2fdedf3a992271461be0b103af5d292913238e` (plan and documentation reconciliation).
- Exact-head `ci-pr` run #301 and `ci-docs` run #171 passed on the earlier SHA `b7f06e7e17798ea6b0e879b7ac3285e87b10a940`. They do not validate the newer reconciliation commits. The first post-reconciliation CI run exposed two escaped-newline syntax errors in test assertions and missing required STATUS headings. Those defects have been corrected in subsequent commits; a fresh exact-head run is still required.
- The GitHub Contents API commits used for the current plan/documentation reconciliation have not yet been validated by CI. Do not reuse the earlier green status as evidence for those newer commits.
- The canonical plan has been reconciled to 44 tasks: the three project-specific billing tasks and private backup/restore task are removed. The 44-task plan is not yet merged or seeded into GitHub Issues.
- After the bootstrap PR is merged through `tools/merge.sh`, run the idempotent seeder and reconcile all 6 milestone epics, task Issues, labels, parent relationships, and native dependency edges.

## Owner decisions that must persist

- No project-specific billing integration, usage meter, monthly spend cap, billing secret, or automated budget guard. GitHub-native Actions controls are sufficient. `CI_MODE` is admission policy only, not a billing measurement. ADR 0013 is superseded.
- Sanitized derived evidence belongs in allow-listed GitHub Release assets with source SHA, manifest, classification, and checksums. Release assets are not immutable backups and can be deleted by a write-authorized actor. Private `helmet-evidence` provisioning, encrypted backups, offline copies, and restore drills are not M0 gates. ADR 0016 records this.
- Independent safety review is not a pre-product M0 gate. It remains mandatory for future safety-sensitive code changes; the author cannot self-approve.
- Acceptance reconciliation is documentation maintenance, not an independent M0 gate.
- Blind Onboarding remains a substantive M0 requirement and must be run by a genuinely independent clean agent session with no history of the owner conversation. Self-review is not evidence.
- GitHub Free branch/ruleset limitation is accepted with ADR 0004 compensating controls. `tools/merge.sh` is the sole authorized merge path; main-guard is detective, not preventive.
- The owner authorized merging non-human-gated engineering tasks only after exact-head CI, dependencies, and all applicable human gates pass. Never bypass the sole merge path.

## Milestones

| Milestone | Current state | Exit/entry boundary |
|---|---|---|
| M0 | Foundation closeout; bootstrap PR #31 unmerged | Merge bootstrap, seed the 44-task plan, close verified foundation tasks, and pass independent Blind Onboarding |
| M1 | Planned; not started | M0 closeout first; sensor contracts, dataset rights, algorithm acceptance and alert thresholds require human approval |
| M2 | Planned; not started | M1 gate first; MCU and wire protocol require owner approval |
| M3 | Planned; not started | M2 gate first; privacy, retention, access and deletion require approval |
| M4 | Planned; not started | M3 gate first; physical board/sensors and HIL access require approval |
| M5 | Planned; not started | M4 gate first; ethics, consent, data rights, preregistration and scientific claims require approval |

No production helmet-domain implementation, hardware verification, physiological accuracy, or scientific validation is claimed.

## Tooling and execution limits

- The GitHub connector can read and update repository files, PRs, Issues, and workflow metadata. It cannot execute local `gh`, `just check`, a local worker worktree, or a genuinely independent clean agent session.
- The external worker adapter still requires a configured `HELMET_AGENT_COMMAND` and isolated worktree runner. A task DAG is not a running multi-agent runtime.
- Do not claim CI verification for any commit after the exact SHA listed above until its own runs complete successfully.
- Keep Issue #4 open as the M0 closeout ledger until the independent onboarding evidence is recorded and the bootstrap has been merged through the authorized script.

## Current state

STATE: IMPLEMENTATION-IN-PR



## Current truth

PR #31 remains open and unmerged. The current branch head is newer than `ee9f43dd0f4c7d643b987b7cb09605bd9b280696` because this status file is part of the reconciliation commits. Consult live PR #31 metadata for the exact SHA. No successful CI result has yet been confirmed for the current head. The earlier successful runs #301/#171 apply only to `b7f06e7e17798ea6b0e879b7ac3285e87b10a940`.

## Unverified / blocked

- Independent Blind Onboarding has NOT RUN; a genuinely separate clean agent session is required. Self-review is not evidence.
- The local `tools/merge.sh` execution is unavailable through the GitHub connector. The authorized merge path must be run from a checkout with GitHub CLI authentication.
- The external worker runtime is not configured in this connector session; autonomous worktree workers are not running.
- Sanitized Release-asset publication is planned under M5; it is not implemented yet and is not an M0 gate.
