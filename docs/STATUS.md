# Project status

Last updated: 2026-12-01  
Canonical source: docs/spec/ENGINEERING.md

## Verified baseline

- Repository is private; default branch is `main`.
- M0 is complete. Owner live readback confirmed. M1 dataset registry implementation merged in PR #105; its decision/provenance reconciliation merged in PR #106 (M1-DATASETS-APPROVED-AND-MERGED). M1 software foundations are merged: core contracts, typed HAL/simulator, alert FSM, protocol baseline, Python bridge, simulator, and synthetic implementation metrics.
- The M1 protocol baseline is now v2: a registered software-verification specification for the bounded `just check` run. No signature, external timestamp, or owner attestation is required for implementation verification. It is not a scientific preregistration and does not authorize physiological or hardware claims.
- M1-EVAL-GUARD (#135) and the governance-policy task (#155) were completed in PR #154. PR #168 is merged: it registers only `just check` for deterministic software implementation verification and provides the manual exact-SHA workflow, schema-v2 evidence builder, sanitized artifact transfer, and append-only evidence-PR publisher. No M1 evaluation run or successful evidence publication is claimed yet.
- Physiological and fall thresholds remain disabled and UNSET. Numeric HR, SpO2, fall, and sensor-fault thresholds remain UNSET.
- Sensor candidates MAX86141 and ICM-42686-P remain design-stage candidates; no physical board, placement, sampling, calibration, procurement, or hardware verification is claimed.
- M1 algorithm scope is limited to quality-gated non-diagnostic HR trends, raw SpO2 acquisition/quality only, and generic motion/impact candidates. No confirmed-fall classification or medical claims.
- Issue #180's independent M1 synthetic event/ground-truth pipeline is implemented and merged in PR #218. Exact-head T1 run #46584270204 and docs run #46584270009 passed. It remains separate from #64 and is not a prerequisite for the M1 software-only evaluation or M1-GATE. No M1 evaluation report or detector-performance result is claimed; repository/detector source SHAs are caller-declared and NOT source-attested.
- PR #154 merged successfully; PR #153 was superseded and closed; PRs #141, #146, #149–#152 are open drafts at the last inspected repository snapshot. Re-check live GitHub before relying on this list.
- CI execution optimization merged in PRs #159 and #160. Baseline T1 job duration was 33s (run #46115967968); the optimized exact-head T1 job completed in 21s on `b81516d6a87327d8479cb19e9dc84f668ccda0e6` (run #46122535524, attempt 2), with 235 Python tests passing. The path-classification job took 10s; the separate documentation workflow passed in 11s. The stable Cargo cache is approximately 12 MB and restores in 1s; Rust toolchain caching was removed after measuring its 383 MB restore cost. PR #161 exercises the docs-only admission path.

## Operating policy

### GitHub Free / private-repository enforcement boundary

The owner has made a standing decision: this repository remains **private**, and no paid GitHub plan will be purchased to obtain branch-protection features. GitHub returned HTTP 403 for the private-repository branch-protection endpoint with the explicit plan message that GitHub Pro or public visibility is required. Treat this as an accepted, non-actionable platform limitation—not an open engineering blocker.

Agents MUST NOT make the repository public, change its visibility, recommend a paid upgrade as routine remediation, repeatedly probe branch-protection or ruleset endpoints, attempt to configure those features, or create follow-up work to obtain them under the current plan and visibility constraints. Do not spend further task time on this topic unless the owner explicitly changes the private/no-paid-plan decision.

Keep the existing compensating controls: short-lived task branches, the authorized exact-head CI/T0/dependency/ADR merge workflow, and the post-push main-guard. Describe these accurately: they are repository workflow controls, **not GitHub-enforced branch protection**. main-guard is detective and runs after a push; it cannot prevent a direct push by an actor with write access. The residual direct-push risk is accepted under the current account constraints. Do not claim that CI or tools/merge.sh makes the GitHub branch-protection limitation disappear.


- Mechanical human gates are removed effective 2026-11-28. No owner yes/no, delegated attestation, `human-gate` label, or `blocked-human` label is required for engineering, research, design, simulation, documentation, or software integration decisions.
- Decisions require primary-source research, alternatives and trade-offs, ADRs where material, explicit assumptions/uncertainty, executable acceptance criteria, tests, substantive review, exact-head CI, and truthful status.
- External ethics-board review, participant consent, data-owner permission, lawful basis, privacy/legal obligations, procurement/payment authorization, and physical safety controls remain independent prerequisites where applicable. This policy does not grant those approvals.
- Review policy: no independent-review role or peer-review runner is required. Substantive consistency/safety review, tests, and exact-head CI remain mandatory; do not invent reviewer identities or claim reviews that did not occur.
- `tools/merge.sh` remains the canonical merge path. Exact-head CI, supervisor T0 evidence, native dependency closure, required ADRs, and mergeability remain mandatory.
- Simulation is implementation verification only. It is not hardware, physiological, clinical, or scientific validation.
- Raw human data and restricted datasets must never enter Git, CI artifacts, or Releases.

## Milestones

| Milestone | State | Remaining boundary |
|---|---|---|
| M0 | COMPLETE | Foundation and onboarding closed |
| M1 | SOFTWARE BASELINE COMPLETE; EXIT GATE NOT YET EVIDENCED | M1 deterministic software-only evaluation (#64), reproducible evidence, and M1-GATE acceptance remain. Synthetic event/ground-truth work (#180) is a separate parallel deliverable, not a blocker for #64 or M1-GATE |
| M2 | NOT STARTED | Sequentially depends on M1 exit; MCU and protocol decisions can be researched and recorded without owner attestation |
| M3 | NOT STARTED | Sequentially depends on M2 exit; privacy engineering may proceed from authoritative requirements, while legal/data processing obligations remain |
| M4 | NOT STARTED | Sequentially depends on M3 exit; physical board/sensor identification and HIL evidence remain unavailable |
| M5 | NOT STARTED | Sequentially depends on M4 exit; ethics/consent/data-rights prerequisites remain for human-participant research |

## Verification limits

- Per owner direction on 2026-11-30, hosted Actions retries are paused; continue independent T0 research and safe software preparation without claiming CI verification. CI-dependent merges and all higher evidence claims remain unverified until an authorized runner is available.

- Hosted CI is the verification authority for PR changes; every result must match the exact PR head SHA.
- The connected GitHub workflow can inspect hosted CI and create PR-based changes, but cannot claim local execution unless a local runner actually executes it.
- Hardware/HIL, human-participant experiments, external legal/ethics approvals, and scientific validation must not be reported as run unless actually performed by the required resources.
- Proposed targets are not measured results. Synthetic fixtures are not detector performance.

## Main-guard incident record

On 2026-11-28, after PR #168 merged, two documentation updates were accidentally committed directly to `main` through the GitHub Contents API:

- `e61edd708deab1dbd116b256932b37a388c512a5` — `docs/STATUS.md`.
- `04d5385f36d3c790946aa45dc02672d9d66c6d72` — `docs/spec/COVERAGE-MATRIX.md`.

These commits are not associated with a merged PR and violate the repository's canonical PR/merge policy. The documentation content is accurate; no implementation, evidence, milestone, repository-visibility, or protection setting was changed. The post-push `main-guard` is expected to detect this direct-write violation, but its push-triggered run result is UNVERIFIED in this session because the available GitHub connector exposes PR-triggered workflow runs only. Do not claim that the guard passed.

No reset, force-push, or history rewrite was performed. The incident and follow-up are tracked in Issue #172; this record is remediation documentation, not evidence that the original push complied with policy.

## Current truth

STATE: M0-COMPLETE; M1-SYNTHETIC-PIPELINE-IMPLEMENTED-CI-VERIFIED; M1-EDGE-RESEARCH-SKILL-IMPLEMENTED-CI-VERIFIED; M1-PLAN-RECONCILIATION-VERIFIED; PRIVATE-REPOSITORY-GITHUB-FREE-LIMITATION-ACCEPTED; NO-PAID-PLAN; BRANCH-PROTECTION-RULESETS-NOT-ACTIONABLE; M1-SOFTWARE-BASELINE-MERGED; M1-EVALUATION-GUARD-VERIFIED; M1-EVAL-READY-NOT-RUN; M1-GATE-NOT-ACCEPTED; MECHANICAL-HUMAN-GATES-REMOVED; EXTERNAL-ETHICS-AND-DATA-PREREQUISITES-PRESERVED; NUMERIC-THRESHOLDS-UNSET; PHYSICAL-AND-SCIENTIFIC-VALIDATION-UNVERIFIED

## Unverified / blocked

- Fresh exact-head GitHub Actions runs for PR #177 and #179 on 2026-11-30 failed before runner assignment (`runner_id=0`, no runner name, no steps); GitHub Status reports Actions operational and no incident on Nov 30. The account/repository-level cause is unverified and tracked in Issue #181. No exact-head CI success or merge is claimed for these PRs.
- M1 software-only evaluation (#64) has not been run or accepted. Its registry, protocol boundary, runner, manifest/report builder, and evidence-PR publisher are merged in PR #168. The manual main-branch workflow and subsequent evidence PR remain.
- Issue #180's independent synthetic event/ground-truth harness is implemented and merged in PR #218. Exact-head T1/Supervisor T0 and docs CI passed; no detector event metrics or evaluation report are available.
- M1-EDGE-RESEARCH-SKILL (#202) is implemented and merged in PR #190. Exact-head T1/Supervisor T0 and docs CI passed; this is research tooling only and does not establish hardware or device readiness.
- M1 exit acceptance and all downstream milestone entry dependencies remain to be reconciled from live Issues and evidence.
- Physiological accuracy, real sensor performance, hardware/HIL, participant experiments, medical-device compliance, and scientific claims remain unverified.
- Numeric HR, SpO2, fall, and sensor-fault thresholds remain unset. The approved algorithm scope must not be expanded without documented evidence and a reviewed ADR.
- Physical sensor/MCU selection, mounting, sampling rate, calibration, procurement, and hardware verification remain incomplete.


---

## Live operational reconciliation — 2026-12-02 (supersedes earlier CI/M1 dispatch status)

- Default branch: main; current HEAD: d81633380a56abb6418e55238ad6b5bc08f2cba8.
- Remote branch inventory: 47 branches total, including main (46 non-main branches). Eight open PRs are all Draft (the seven pre-existing PRs plus this governance PR #270); 38 non-main refs are not current open-PR heads and require explicit PR/Issue/activity classification before cleanup. No bulk deletion has been performed.
- Branch debt is tracked by Issue #267. New work must follow skills/branch-lifecycle-governance/SKILL.md; existing branches are grandfathered pending safe inventory. Repository-wide admission cap: five active task branches/PRs including Drafts; one active task branch per worker.
- CI workflow fanout issue #268: Actions API returned 104 main-branch workflow runs in the queried history; Seed milestone plan generated repeated workflow_run runs #9–#28 during 2026-12-01 17:12–17:48 UTC, mostly skipped/cancelled. The unconditional successful Authorized merge gate workflow_run trigger overlaps with path-filtered main push and creates redundant plan-seed invocations.
- M1 evaluation: user successfully dispatched run #46812879767 on this exact main SHA. The run completed FAILURE, not success. Job #143227250271 reached just check; tools/size_guard.py failed because git ls-files -s -z exited 128 in the container checkout. A subsequent Bash-only PIPESTATUS expression also failed under default sh with Bad substitution. Evidence build/upload were skipped. Remediation is Issue #269. Issues #64/#65 remain open; no M1 evidence manifest exists from this run.
- Three-tier CI implementation remains present; exact operational acceptance, T2/T3 demonstrations, post-merge guard evidence, and measured CI savings are not established merely by workflow presence.
- Repository remains private; branch protection/rulesets are not available under current plan. Existing merge workflow and main-guard are compensating controls, not GitHub-enforced branch protection.
- No hardware, HIL, physiological, medical, participant-safety, or scientific validation is established.
