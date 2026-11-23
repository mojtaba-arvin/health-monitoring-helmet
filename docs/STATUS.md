# Project status

Last updated: 2026-11-23

## Current truth
- Default branch: `main`, currently at `769c56b16467702ba9d7812c4008845b99ad6c69`.
- M0 foundation PR #3 was squash-merged to main at `7eb3098d064234044d1f5f64a8d9a9b2985c92dd`.
- PR #7 (`agent/4-specification-alignment`) is open, non-draft, mergeable and unmerged. Live GitHub metadata is authoritative for its current head SHA; the agent MUST fetch PR #7 immediately before acting and MUST NOT rely on a remembered SHA in this status file.
- Actions run #20 (run ID `45113068402`) passed on the pre-audit SHA `9f7f8794d90b6d1a009435aac01004e7a1b87f89`; it does NOT verify later commits. Run #22 (ID `45114006467`) was observed in progress on SHA `8a3c3577cf2568a9cea470cc7162b2f03735dc7b`; verify its final conclusion and exact head before treating it as evidence.
- The canonical specification and source-obligation audit are proposed on PR #7 and are not yet on main. A first-arrival agent starting from main will not see them until PR #7 is reviewed and merged.
- A second branch `agent/6-specification-alignment` exists at stale commit `15db54cefad5aa425f92b5b03b5de8856ce0c398`; it is not the PR #7 head and must not be treated as an alternative source of truth. Use PR #7 and its live head only.
- The repository contains a sanitized engineering contract, agent entry point, component map, acceptance checklist, requirement/hazard registers, draft protocol envelope, ADRs, traceability and size-guard tools.
- This project is currently in documentation/specification alignment, not active product development. The roadmap is not authorization to start implementation.
- Hardware and sensor models are not confirmed. No physiological algorithm, physical driver, firmware, full simulator, Python binding implementation, gateway service, dashboard, HIL implementation, or scientific evaluation is claimed complete.
- The private repository `helmet-evidence` was not accessible when last checked. Backup and large evidence publication are blocked until provisioned and permissions verified.
- Private research plans, prompts, and budget are intentionally not committed. The repository contains a sanitized engineering specification, not private operational material.

## Milestones
| Milestone | Status | Notes |
|---|---|---|
| Documentation/specification alignment | In progress | Canonical specification and section-level coverage crosswalk are proposed on PR #7 branch; require CI and human review. |
| M0 Foundation | In progress | Baseline on main; remaining reproducibility, CI, budget, backup, negative-test and independent-review gates tracked in Issue #4. |
| M1 Core and simulator | Not started; phase-gated | No product implementation authorized by this documentation task. |
| M2 Protocol and firmware | Not started; decision-gated | CDDL is draft; CRC/MAC/frame parameters, vectors, codecs, firmware and Renode pending ADR and later authorization. |
| M3 Gateway and dashboard | Not started; phase-gated | Architecture documented; service, UI, persistence, auth and E2E not implemented. |
| M4 Hardware-ready | Blocked | Requires selected physical board/sensors, drivers, probe and HIL. |
| M5 Paper evidence | Blocked | Requires preregistration, ethics approval, real data/reference instruments, evidence archive and independent claims review. |

## Implemented and linked tests
- SYS-01: strictly increasing timestamp validation in helmet-core, with REQ marker.
- SYS-02: disconnected sensor reports explicit Fault in helmet-hal, with REQ marker.
- `tools/trace.py` checks unique requirement/hazard IDs, bidirectional references, and test-path markers for implemented requirements.
- `tools/size_guard.py` checks committed blob sizes and blocks raw-data extensions.
- T1 historical pass on PR #3 and Actions run #20 on the pre-audit PR #7 SHA are SHA-specific; neither proves future milestones are implemented.

## Unverified / blocked
- GitHub repository operations were used; no local sandbox execution is claimed.
- The Python dependency lockfile is not generated or validated. Python currently has no third-party dependencies; lockfile policy still needs an explicit reproducible decision.
- Billing usage endpoint, CI_MODE automation, minute budget, Codespaces availability, and second-repository backup have not been verified.
- nRF52840 is only a proposed default. Sensor models, placement, sample rates, thresholds, crypto mode, retention, licences, and target journal remain human decisions.
- Proposed latency/memory/WCET/battery/mutation targets are not approved and must not be represented as achieved.
- No independent safety review has been recorded.
- The visible T1 workflow currently runs format, clippy, Rust tests, Python smoke tests, requirement/hazard traceability, documentation integrity, and size policy. It does not yet implement all contract-proposed checks (Python strict lint/type checking, dependency/license policy, secrets scan, golden vectors/SBOM).
- T2/T3/T4 are not implemented/verified.
- Branch protection and account enforcement settings have not been fully verified.
- Documentation integrity CI must be re-run on the latest proposed head SHA after this specification expansion.

## Active work and blockers
- Issue #4: remaining M0 gates — lockfile, CI tiers/budget verification, private evidence backup/restore, size-guard negative test, repository bootstrap, independent safety review and evidence-backed status.
- PR #7: specification/agent-readiness and detailed source-obligation alignment. Keep open until documentation CI on the final head and human review are complete. Do not close Issue #4 on the basis of documentation expansion alone.

## Session log
- 2026-11-23: established M0 branch and initial PR #3.
- 2026-11-23: expanded engineering contract, requirement/hazard registers, draft protocol schema, ADR 0002, traceability tool, committed-blob size guard, onboarding README and component placeholders.
- 2026-11-23: linked SYS-01/SYS-02 tests and added clippy/trace checks to T1.
- 2026-11-23: T1 passed; PR #3 squash-merged to main as `7eb3098d064234044d1f5f64a8d9a9b2985c92dd`.
- 2026-11-23: opened Issue #4 for remaining M0 gates.
- 2026-11-23: added agent readiness, coverage matrix, human gates, docs validation and phase-boundary guidance on PR #7.
- 2026-11-23: expanded canonical Software Engineering Specification with a detailed source-obligation register (§21), extended the coverage matrix to map the supplied working document's operational details, and observed T1 run #23 passing; final status-file commit requires its own T1 verification.
