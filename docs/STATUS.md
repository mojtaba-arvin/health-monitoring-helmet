# Project status
Last updated: 2026-11-23

## Baseline
- Private repository; default branch main.
- Baseline commit: 675a8a6ada076330383bee1ff1b90de6b0dc6b5c.
- Hardware availability is not established; physical integration is blocked.
- The separate helmet-evidence repository lookup returned 404; evidence automation and backups are blocked pending provisioning.
- Initial repository contained only README.md. No PRs or Actions runs were present at baseline.

## Milestones
| Milestone | Status | Notes |
|---|---|---|
| M0 Foundation | In progress | Draft PR #3 contains 32 files; CI workflow was skipped because the PR is draft. |
| M1 Core and simulator | Not started | No approved sensor contract or physiological algorithm. |
| M2 Protocol and firmware | Not started | Requires protocol ADR, golden vectors, and board decision. |
| M3 Gateway and dashboard | Not started | Depends on stable protocol/core contracts. |
| M4 Hardware-ready | Blocked | Requires physical board and probe. |
| M5 Paper evidence | Blocked | Requires preregistration, ethics approval, real data, and evidence archive. |

## Open decisions
MCU, sensors/placement, sampling rates, stakeholder-approved thresholds, cryptographic mode, retention policy, dataset licences, project licence, and target journal remain open. Numeric targets are proposed, not approved. Do not claim medical or functional-safety compliance.
The full research plan and prompts are intentionally not committed; only operational engineering records belong here.
No local toolchain run or CI-minute baseline is verified in this remote GitHub-only session. Cargo.lock is present; uv.lock generation and validation remain pending.

## Session log
- 2026-11-23: created issue #2 and branch agent/2-m0-foundation.
- 2026-11-23: added M0 scaffolding in commit 223c0ffd36e1e258eb161ac1507e037bae58726c.
- 2026-11-23: opened draft PR #3. Its initial ci-pr run completed as skipped by design because draft PRs do not execute the T1 job.
- 2026-11-23: no tests are claimed as passing; local execution is unavailable in this GitHub-only session.
