# Project status

Last updated: 2026-11-23

## Current truth
- Default branch: main. This status snapshot is based on the inspected main commit `769c56b16467702ba9d7812c4008845b99ad6c69`; the specification-alignment work is proposed separately and is not yet merged.
- M0 foundation PR #3 was squash-merged to main at `7eb3098d064234044d1f5f64a8d9a9b2985c92dd`.
- GitHub Actions T1 passed on PR head `f9236bf93bd54e332399901538e772a2ecb19e84`: format, clippy, Rust tests, Python smoke tests, requirement/hazard traceability, and committed-blob size policy. This is historical evidence for that SHA, not this branch.
- The repository has a sanitized engineering contract, agent entry point, component map, acceptance checklist, requirement/hazard registers, draft protocol envelope, ADR 0002, traceability and size-guard tools.
- Hardware and sensor models are not confirmed. No physiological algorithm, physical driver, firmware, full simulator, Python binding implementation, gateway service, dashboard, HIL implementation, or scientific evaluation is claimed complete.
- The private repository `helmet-evidence` was not accessible when last checked. Backup and large evidence publication are blocked until provisioned and permissions verified.
- The full private research plan, prompts, and budget are intentionally not committed. The repository engineering contract is the sanitized technical source of truth.

## Milestones
| Milestone | Status | Notes |
|---|---|---|
| M0 Foundation | In progress | Baseline is on main and historical T1 passed. Remaining gates are tracked in Issue #4. |
| M1 Core and simulator | Not started | Only timestamp validation and explicit sensor-fault primitive are implemented. Algorithms, approved sensor contracts, simulator, PyO3 and baseline evaluation are pending. |
| M2 Protocol and firmware | Not started | CDDL is explicitly draft; CRC/MAC/frame parameters, golden vectors, codecs, firmware and Renode integration are pending ADR and implementation. |
| M3 Gateway and dashboard | Not started | Directories and architecture documented; service, UI, persistence, auth and E2E tests not implemented. |
| M4 Hardware-ready | Blocked | Requires selected physical board/sensors, drivers, probe and HIL. |
| M5 Paper evidence | Blocked | Requires preregistration, ethics approval, real data/reference instruments, evidence archive and independent claims review. |

## Implemented and linked tests
- SYS-01: strictly increasing timestamp validation in helmet-core, with REQ marker.
- SYS-02: disconnected sensor reports explicit Fault in helmet-hal, with REQ marker.
- tools/trace.py checks unique requirement/hazard IDs, bidirectional references, and test-path markers for implemented requirements.
- tools/size_guard.py checks committed blob sizes (not just working-tree sizes) and blocks raw-data extensions.
- T1 passed on PR #3; this is a foundation check, not evidence that future milestones are implemented.

## Unverified / blocked
- This session used GitHub repository operations only; no local sandbox execution is claimed.
- The initial draft-PR CI run was skipped by design. The later ready-for-review T1 run passed on the SHA above.
- The Python dependency lockfile is not generated or validated. Python currently has no third-party dependencies; lockfile policy still needs an explicit, reproducible decision.
- Billing usage endpoint, CI_MODE automation, minute budget, Codespaces availability, and second-repository backup have not been verified.
- nRF52840 is only a proposed default. Sensor models, placement, sample rates, thresholds, crypto mode, retention, licences, and target journal remain human decisions.
- Proposed latency/memory/WCET/battery/mutation targets are not approved and must not be represented as achieved.
- No independent review has been recorded yet.
- The current T1 workflow excludes docs-only PRs via paths-ignore; documentation changes therefore need a dedicated validation path or revised trigger before docs-only PR CI can be considered verified.
- The current workflow's visible steps do not yet implement all contract-proposed T1 checks (Python strict lint, dependency/license policy, secrets scan, golden vectors/SBOM). Do not claim those gates exist until configured and observed.

## Active work and blockers
- Issue #4: Complete remaining M0 foundation gates — open and authoritative for lockfile, CI tiers/budget verification, private evidence backup/restore, size-guard negative test, repository bootstrap, independent safety review, and evidence-backed status.
- Specification alignment: proposed in branch `agent/6-specification-alignment`; pending PR/CI/review. It must not be represented as merged or CI-verified until GitHub confirms it.

## Session log
- 2026-11-23: established M0 branch and initial PR #3.
- 2026-11-23: expanded engineering contract, requirement/hazard registers, draft protocol schema, ADR 0002, traceability tool, committed-blob size guard, onboarding README and component placeholders.
- 2026-11-23: linked SYS-01/SYS-02 tests and added clippy/trace checks to T1.
- 2026-11-23: T1 passed; PR #3 squash-merged to main as `7eb3098d064234044d1f5f64a8d9a9b2985c92dd`.
- 2026-11-23: opened Issue #4 for remaining M0 gates.
