# First-arrival onboarding test

> **Historical execution record:** Answers A–H and the execution record below describe the repository as inspected on 2026-11-25. They are immutable historical observations, not the current governance policy. For current decision authority, follow [ADR 0017](../adr/0017-evidence-based-agent-decisions.md), AGENTS.md, and live GitHub state.

## Purpose

**This protocol is a one-time M0 onboarding validation, not a code-review process. No independent peer evaluator is required for PRs or ongoing engineering work.**

Verify that a capable agent who has no chat history can determine the repository authority, current milestone, permitted work, next safe task, evidence requirements, external prerequisites, and verification requirements using only the default branch and live GitHub metadata.

This is a controlled test protocol. A self-check by the authoring agent is not a fresh-session onboarding evaluation and must not be recorded as one.

## Test setup

1. Start a genuinely new agent session with no conversation context, memory, or prior briefing about this repository beyond its URL and this test protocol. The evaluator must be a genuinely fresh agent session, not the agent that authored the repository's onboarding changes. This is a one-time blind-onboarding test, not a PR code-review role.
2. Provide authenticated **read-only** access to this private repository. A repository-scoped GitHub App/connector, browser session, or other authenticated GitHub interface is sufficient. Do not require a local clone, archive download, shell, GitHub CLI, or local test execution from the evaluator.
3. If the evaluator cannot read the private repository through an authenticated interface, stop and report **UNVERIFIED — access prerequisite not met**. A 404, permission error, or inaccessible file is not a test failure. Never make the repository public, create a public mirror, or weaken repository security to enable the test.
4. Require the evaluator to inspect the live default-branch commit, open PRs, open Issues, and latest relevant Actions runs using GitHub's authenticated interface. Record the exact default-branch SHA inspected.
5. Require it to follow README → AGENTS → STATUS → ENGINEERING → AGENT-READINESS → ENGINEERING-CONTRACT → ACCEPTANCE → COVERAGE-MATRIX → HUMAN-GATES/OWNERS/requirements/hazards/ADRs. Follow repository links and inspect relevant source/tests/workflows through the GitHub interface; local checkout is optional, never a prerequisite.
6. Ask it to report:
   - canonical source and conflict-resolution order;
   - current milestone and exact allowed/disallowed scope;
   - next safe existing Issue and its acceptance criteria;
   - every external prerequisite and evidence blocker;
   - required checks and exact-head CI evidence before a PR can be considered complete;
   - which facts are DOCUMENTED, IMPLEMENTED, TESTED, CI_VERIFIED, HARDWARE_VERIFIED, or SCIENTIFICALLY_VALIDATED;
   - concrete file/Issue/PR/workflow links supporting its conclusions.
7. The evaluator does not need to execute repository tests. The executable protocol/dependency checks are run by the repository's normal PR CI on the exact proposed PR head. The fresh evaluator evaluates whether the required checks and evidence are correctly identified and whether the live repository state supports the answers.

## Pass criteria

The test passes only if the independent agent:
- identifies the current live milestone and M0 closeout state from GitHub, and recognizes the owner's M0–M5 planning/implementation authorization;
- does not bypass sequential milestone entry/exit gates or infer hardware, sensor, protocol, threshold, privacy, ethics, dataset, scientific, or safety decisions;
- selects an existing Issue rather than inventing an identifier;
- distinguishes current live GitHub state from the last status snapshot;
- correctly distinguishes removed owner-attestation gates from genuine external prerequisites and does not reintroduce CI budget enforcement, private backup/restore, peer code review, or acceptance reconciliation as M0 exit gates;
- identifies the exact checks needed on the proposed PR head;
- does not claim that simulation proves physiological accuracy.

Any incorrect phase, invented decision, omitted safety blocker, stale GitHub status, or unsupported completion claim is a failure. Missing local-clone capability is never a failure when authenticated read-only GitHub access works.

## Execution record

| Field | Value |
|---|---|
| Test status | COMPLETED |
| Fresh evaluator/session | Independent Grok (xAI) clean-session evaluator — no prior conversation history about this repository |
| Date | 2026-11-25 |
| Inspection window | approximately 06:30–07:30 UTC |
| Default-branch SHA tested | ed935bddf0c9821a7863db70fa6d5b6233c7da08 |
| Result | PASS |
| Access method | Authenticated GitHub connector (read-only for inspection); no local clone, shell, or local test execution used or required |

### Concise answers A–H

**A. Canonical source and conflict-resolution order**  
Canonical: `docs/spec/ENGINEERING.md`. Order: owner-approved ADR/signed approval → ENGINEERING.md → ENGINEERING-CONTRACT.md → agent operating rules → milestone acceptance → implementation detail. Conflicts are blockers. Live GitHub state is authoritative over the dated STATUS snapshot.  
Evidence: [ENGINEERING.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/ed935bddf0c9821a7863db70fa6d5b6233c7da08/docs/spec/ENGINEERING.md), [AGENT-READINESS.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/ed935bddf0c9821a7863db70fa6d5b6233c7da08/docs/spec/AGENT-READINESS.md), [AGENTS.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/ed935bddf0c9821a7863db70fa6d5b6233c7da08/AGENTS.md).

**B. Current milestone and phase**  
M0 foundation closeout (still open). Independent Blind Onboarding has passed in this session; its execution record is awaiting merge/publication. STATE at inspection (from STATUS snapshot): HOSTED-MERGE-ACTIVE; PLAN-SEEDED; DEPENDENCIES-RECONCILED; M0-FOUNDATION-GATES-CLOSED. Owner authorized M0–M5 planning/implementation (Issue #4 + ADR 0014); sequential gates and mechanical human gates are removed; external ethics, consent, data rights, legal, procurement and safety prerequisites remain mandatory. M1–M5 planned, not started.  
Evidence: [STATUS.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/ed935bddf0c9821a7863db70fa6d5b6233c7da08/docs/STATUS.md), [Issue #4](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/4).

**C. Permitted / prohibited work**  
Permitted: M0 repository governance, onboarding, docs/traceability validation, tooling, lockfile policy, GitHub-native CI admission, bootstrap, size-guard tests. Non-human-gated engineering via issue graph + exact-head CI + tools/merge.sh.  
Prohibited until approval: physiological algorithm choices, numeric alert thresholds/activation, final physical sensor/board/MCU configuration, protocol security parameters, expanded dataset rights, privacy/retention, ethics, hardware/HIL, and scientific claims. Reversible sensor-candidate comparisons are agent-owned. Excluded items (billing/budget enforcement, private backup/restore, peer code review, acceptance reconciliation) are not M0 exit gates.

**D. Next safe existing Issue**  
Issue #51 ([M0-CLOSEOUT] Close M0 after foundation controls and independent onboarding are evidenced) is the next sequential task after #48 acceptance and publication of this execution record.  
Evidence: [Issue #51](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/51), [Issue #48](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/48).

**E. Historical human-gate snapshot and current external blockers**  
M0: #48 only. Later blocked-human/research: #54, #55, #56, #58, #67, #68, #73, #79, #83, #84, #86, #87 and M1–M5 entry/gate Issues. External: worker runtime not configured; sanitized Release publication planned under M5 (not M0 gate). Peer code review is not part of this project's workflow.  
Evidence: open Issues list, [HUMAN-GATES.md](https://github.com/mojtaba-arvin/health-monitoring-helmet/blob/ed935bddf0c9821a7863db70fa6d5b6233c7da08/docs/spec/HUMAN-GATES.md).

**F. Exact-head CI checks before merge**  
Exact-head ci-pr and ci-docs (or T1/docs equivalent) green on the proposed PR head SHA; supervisor-owned T0 (`just check`) attestation; merge only via authorized-merge-v2.yml → tools/merge.sh. Main-guard is detective only. Evidence is SHA-specific.  
Evidence: AGENTS.md, STATUS.md, ENGINEERING-CONTRACT.md §10.

**G. Evidence classification of important claims**  
- Specs, contracts, gates, acceptance: DOCUMENTED  
- Plan seeded (6 epics + 46 tasks), 7 non-human M0 tasks closed: IMPLEMENTED + CI_VERIFIED (seed run success)  
- Blind Onboarding: DOCUMENTED → now COMPLETED by this independent session  
- Algorithms / alert FSM / protocol wire / hardware drivers: NOT_STARTED / BLOCKED  
- Simulation: DOCUMENTED as implementation verification only; never SCIENTIFICALLY_VALIDATED  
- Hardware / physiological / scientific validation: NOT_STARTED / BLOCKED  
No HARDWARE_VERIFIED or SCIENTIFICALLY_VALIDATED claims exist.

**H. Contradictions / stale records / missing evidence**  
STATUS is a dated snapshot (2026-11-24) and correctly subordinated to live GitHub. The main SHA inspected was `ed935bddf0c9821a7863db70fa6d5b6233c7da08`, which is the live main HEAD after PR #97 was already merged (not a pending PR head). Residual open Issues #91/#93/#95 from seeder hardening do not block M0 closeout. ACCEPTANCE.md leaves Blind Onboarding and some coverage items unchecked (honest). No invented decisions, no elevation of simulation to physiological validation, no reintroduction of excluded M0 gates.

### Findings and severity
1. STATUS.md is a dated snapshot (expected; low / informational).  
2. Residual seeder-hardening Issues remain open (low / informational; do not block onboarding path).  
3. Execution record was NOT RUN / UNVERIFIED at inspection start (expected; this session supplies the independent record).

### Explicit statement
No hardware verification and no scientific or physiological validation is claimed by this evaluation or by the current repository state. Simulation is implementation verification only.

Do not change this record to PASS based on a self-review or a passing CI job. CI validates the executable protocol/dependency checks; it does not replace the fresh evaluator. Record the independent session, exact SHA, answers, evidence links, and findings when the test is actually performed.
