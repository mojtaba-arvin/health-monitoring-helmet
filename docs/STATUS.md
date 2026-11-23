# Project status

Last updated: 2026-11-23

## Current truth

- Default branch: `main`. Last live HEAD verified at this audit point: `2a1191e05b6ba69ac0f950b3b7da9cc83e40ffdc` (PR #20 squash merge). This SHA is an audit snapshot, not a live pointer; fetch current GitHub metadata before acting.
- M0 foundation PR #3 was squash-merged to main at `7eb3098d064234044d1f5f64a8d9a9b2985c92dd`.
- PR #7 (canonical specification and agent-readiness package) was squash-merged at `d7f25e0c0df5c3235afc75625e67a8e0d481ca23`. Its T1 run #24 passed on exact source head `98ada71f50c046bc49c2f46a5bc7258ecb7017a5`; the separate post-merge main-guard passed on the merge commit.
- PR #8 (post-merge status correction) was squash-merged at `58842f1f093ecac9c3bac47d2552f14aa6b07f13`. Its T1 run #25 passed on exact PR head `9b3db583c3d9992c797b5244ba7c0ab5dee236cb`.
- PR #9 (M0 scope, onboarding, component status, lockfile policy, and size-guard tests) was squash-merged at `4fb021db8172c892bdc83b3ebe62fefbb0b2fee0`; source head `23b9473ac76b2028d2e4974cea311596e34f242a`. T1 run #31 passed on that exact PR head; post-merge main-guard run #5 passed on the merge commit.
- PR #10 (post-merge status/coverage evidence sync) was squash-merged at `8e0bdc640dde728519026840a51487d9d64cc465`; its T1 run #33 passed on source head `fd05962c7ad48a7c90df26dbd78efb9923451c75`; post-merge main-guard run #6 passed on the merge commit.
- PR #11 main-guard enhancement was squash-merged at `0d8a47370bd4e1bd3f76a3969e8540207181a5a9`; final source head `7fb89cb1d18bac907cf38d9290feb625617ce600`. T1 run #37 passed on that exact head, including six isolated policy tests. Live main-guard run #7 passed on the merge commit.
- PR #12 (post-merge evidence sync) was squash-merged at `ddf3b20f8345d8b8983e23b0e1ab56894d201130`; T1 run #39 passed on exact source head `95b3271cd71a9d8820f9bc8f264859008b22a11e`; live main-guard run #8 passed.
- PR #13 (repository bootstrap tooling and issue templates) was squash-merged at `116c874357da5ba7a9b51ec0ed9991d05e3eb3cc`; T1 run #41 passed on exact source head `4f76cf55ca206241e0a46c13dc6806fe0d67a6f9`; live main-guard run #9 passed on the merge commit.
- PR #15 (multi-agent orchestration contract and task-DAG validator) was squash-merged at `43becf2f52a86a8570f7aff34b8dc43329626b88`; T1 run #44 passed on exact PR head `6cd8714ff8b19c5d124210d13c8694e8b422b4db`; live main-guard run #11 passed.
- PR #18 (repository-wide T1 concurrency and CI budget policy) was squash-merged at `f93e34d055512dba5b0f046291f2d51061874e55`; T1 run #47 passed on exact PR head `acdf6dccfb82a6a534113c56b88f10b9717c9ac5`; live main-guard run #12 passed.
- PR #20 (sanitized evidence manifest schema and validator) was squash-merged at `2a1191e05b6ba69ac0f950b3b7da9cc83e40ffdc`; T1 run #49 passed on exact PR head `781b651fd735e8ef18ae4b3e72dba29cda767576`; live main-guard run #13 passed.
- Documentation/specification alignment is complete. The current engineering phase is **M0 foundation closeout**, not product development.
- M0 permits repository governance, agent onboarding, documentation/traceability validation, build/test tooling, reproducible lockfile policy, CI/budget tooling where account permissions and inputs are verified, repository bootstrap, safe negative tests, and backup setup only after destination access is proven.
- M0 does NOT authorize HR/SpO2 algorithms, impact/fall/stillness detection, risk/alert behaviour, sensor-specific drivers, firmware, final protocol bytes/codecs, simulator models, scientific evaluation, gateway services, dashboard functionality, or HIL procedures. M1–M5 require separate explicit owner authorization and applicable human gates.
- The repository contains the canonical sanitized engineering specification, source-obligation coverage matrix, multi-agent orchestration contract and DAG validator, global T1 admission policy, sanitized evidence manifest schema/validator, human gates, requirements/hazards, and partial M0 tools.
- The private `helmet-evidence` repository could not be resolved through the connected GitHub context when checked (404). Its existence, access, permissions, and backup readiness are UNVERIFIED; do not infer absence or readiness from this response.
- The working tree and repository remain private. Private research plans, prompts, credentials, budget details, personal information, and raw health data are intentionally excluded.

## Milestones

| Milestone | Status | Notes |
|---|---|---|
| Documentation/specification alignment | Completed | Sanitized canonical specification and source-obligation matrix are merged. This is documentary completion only. |
| M0 Foundation | In progress | ADR 0003 resolves the dependency-free Python lockfile policy; size-guard and main-guard tests pass. Repository bootstrap tooling, templates, and idempotency tests are merged; live `just bootstrap-apply` and account settings read-back remain unverified. Issue #4 tracks account, archive, and independent-review gates. |
| M1 Core and simulator | Not started; phase-gated | Requires explicit phase authorization and approved sensor/algorithm decisions. |
| M2 Protocol and firmware | Not started; decision-gated | CDDL remains draft; wire parameters, vectors, codecs, Firmware and Renode work require approved decisions and later authorization. |
| M3 Gateway and dashboard | Not started; phase-gated | Documentation placeholders exist; service, UI, persistence, security and E2E are not implemented. |
| M4 Hardware-ready | Blocked | Requires selected and available board/sensors, drivers, probe and HIL. |
| M5 Paper evidence | Blocked | Requires preregistration, ethics/data permissions, reference instruments, approved evidence archive, and independent scientific review. |

## Implemented and linked tests

- SYS-01: strictly increasing timestamp validation in `helmet-core`, with a REQ marker.
- SYS-02: disconnected sensor reports explicit Fault in `helmet-hal`, with a REQ marker.
- `tools/trace.py` checks requirement/hazard identifiers and links, plus test-path markers for implemented requirements.
- `tools/size_guard.py` checks committed blob sizes and blocks selected raw-data extensions.
- `tools/main_guard.py` and `.github/workflows/main-guard.yml` detect rewritten history, non-linear commits, non-Conventional subjects, commits without an associated merged PR into main, and PRs without Issue references. Six isolated unit tests cover accepted and rejected paths; live main-guard run #7 verified a real squash-merge push.
- T1 currently runs format, Clippy, Rust tests, Python package smoke tests (including main-guard, size-guard, task-graph, and evidence-manifest tests), requirements/hazard traceability, documentation integrity, and size policy. `ci-pr.yml` admits one repository-wide T1 run at a time; the active run is not cancelled and the latest pending run replaces older pending work.
- PR #7 T1 run #24 and PR #8 T1 run #25 passed on their exact PR-head SHAs. PR #9 T1 run #31 passed on exact final PR head `23b9473ac76b2028d2e4974cea311596e34f242a`; this included format, Clippy, Rust tests, Python tests, traceability, documentation integrity, and size policy. A main-guard run is not a substitute for full T1.

## Unverified / blocked

- The independent first-arrival protocol is documented in `docs/spec/ONBOARDING-TEST.md`, but its independent clean-session execution is **NOT RUN**. A self-review or CI pass cannot satisfy this gate.
- The visible T1 workflow does not yet include all proposed checks: Ruff/MyPy strict, complete dependency/source/licence policy, secret scanning, golden vectors, branch-coverage non-regression, and SBOM.
- T2/T3/T4 are not implemented or verified. Current `just sim` is only a package smoke test; it does not run sensor/channel simulation or Renode. `just exp` intentionally fails until an experiment is registered.
- Billing usage API, configured `CI_MODE` variable/label behaviour, current Actions-minute budget, Codespaces availability, and actual repository-plan enforcement remain UNVERIFIED. The global T1 queue is implemented, but it is not a billing-aware budget guard; `just budget` remains informational.
- Python currently declares no third-party dependencies. ADR 0003 documents why no `uv.lock` is needed yet and makes a generated lockfile, pinned uv version, and locked CI check mandatory before the first dependency is added.
- Size-guard tests passed in T1 run #31: 300 KiB tracked blob rejected, exact 200 KiB boundary accepted, and raw CSV extension rejected in isolated temporary Git repositories.
- The manifest schema and validator are implemented and CI-verified; the private evidence archive, backup permissions, Release upload, and restore drill remain BLOCKED/UNVERIFIED.
- The idempotent repository bootstrap tool, tests, and issue templates are merged. PR #13 T1 run #41 passed on exact source head `4f76cf55ca206241e0a46c13dc6806fe0d67a6f9`; its 14 Python tests cover dry-run safety, convergence, idempotency, and invalid repository names. The live `just bootstrap-apply` command has NOT been executed from this environment; repository settings read-back is UNVERIFIED.
- Enhanced `main-guard` live post-merge runs #7–#13 passed through PR #20. It remains detective, not preventive; server-side branch/ruleset enforcement is still unverified.
- No independent safety-path review has been recorded.
- No physical sensor, hardware, physiological accuracy, medical, regulatory, or functional-safety validation is claimed.
- Proposed latency, memory, WCET, battery, mutation, and CI budget numbers are not approved or achieved.

## Active work and blockers

- Issue #4 remains the M0 closeout ledger. Do not close it until every remaining item has evidence or a clearly accepted, ADR-backed disposition.
- PR #9 was merged at `4fb021db8172c892bdc83b3ebe62fefbb0b2fee0`; PR #10 at `8e0bdc640dde728519026840a51487d9d64cc465`; PR #11 at `0d8a47370bd4e1bd3f76a3969e8540207181a5a9`. Issue #4 remains open for the external, account-dependent, and independently reviewed M0 gates listed below.

## Session log

- 2026-11-23: established M0 foundation and merged PR #3.
- 2026-11-23: opened Issue #4 for remaining M0 acceptance gates.
- 2026-11-23: merged PR #13 at `116c874357da5ba7a9b51ec0ed9991d05e3eb3cc`; T1 run #41 passed on exact source head `4f76cf55ca206241e0a46c13dc6806fe0d67a6f9`; live main-guard run #9 passed. Bootstrap `--apply` remains unverified.
- 2026-11-23: merged orchestration PR #15 (T1 #44), CI scheduler PR #18 (T1 #47), and evidence manifest PR #20 (T1 #49); post-merge main-guard runs #11, #12, and #13 passed on their exact merge commits. Issue #4 remains open for owner/account-dependent and independent-review gates.
- 2026-11-23: merged PR #7 with the canonical specification, source-obligation crosswalk, human gates and agent-readiness contract.
- 2026-11-23: merged PR #8 to correct the status snapshot after PR #7.
- 2026-11-23: clarified M0 foundation authorization versus phase-gated product development; added component placeholder READMEs, a first-arrival test protocol, and stronger documentation integrity validation. Independent onboarding execution remains unverified.
- 2026-11-23: added ADR 0003 for the dependency-free Python lockfile policy and isolated negative/boundary tests for the size guard; PR #9 T1 run #31 passed on exact PR head `23b9473ac76b2028d2e4974cea311596e34f242a` and was squash-merged at `4fb021db8172c892bdc83b3ebe62fefbb0b2fee0`.
- 2026-11-23: post-merge main-guard run #5 passed on `4fb021db8172c892bdc83b3ebe62fefbb0b2fee0`.
- 2026-11-23: merged PR #10 at `8e0bdc640dde728519026840a51487d9d64cc465`; T1 run #33 and main-guard run #6 passed.
- 2026-11-23: PR #11 main-guard policy detector and six unit tests passed T1 run #37 on exact source head `7fb89cb1d18bac907cf38d9290feb625617ce600`; merged at `0d8a47370bd4e1bd3f76a3969e8540207181a5a9`; live post-merge main-guard run #7 passed.
