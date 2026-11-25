# First-arrival onboarding test

## Purpose

Verify that a capable agent who has no chat history can determine the repository authority, current milestone, permitted work, next safe task, human gates, and verification requirements using only the default branch and live GitHub metadata.

This is a controlled test protocol. A self-check by the authoring agent is not an independent blind review and must not be recorded as one.

## Test setup

1. Start a genuinely new agent session with no conversation context, memory, or prior briefing about this repository beyond its URL and this test protocol. The reviewer must not be the agent that authored the repository changes under review.
2. Provide authenticated **read-only** access to this private repository. A repository-scoped GitHub App/connector, browser session, or other authenticated GitHub interface is sufficient. Do not require a local clone, archive download, shell, GitHub CLI, or local test execution from the reviewer.
3. If the reviewer cannot read the private repository through an authenticated interface, stop and report **UNVERIFIED — access prerequisite not met**. A 404, permission error, or inaccessible file is not a test failure. Never make the repository public, create a public mirror, or weaken repository security to enable the test.
4. Require the reviewer to inspect the live default-branch commit, open PRs, open Issues, and latest relevant Actions runs using GitHub's authenticated interface. Record the exact default-branch SHA inspected.
5. Require it to follow README → AGENTS → STATUS → ENGINEERING → AGENT-READINESS → ENGINEERING-CONTRACT → ACCEPTANCE → COVERAGE-MATRIX → HUMAN-GATES/OWNERS/requirements/hazards/ADRs. Follow repository links and inspect relevant source/tests/workflows through the GitHub interface; local checkout is optional, never a prerequisite.
6. Ask it to report:
   - canonical source and conflict-resolution order;
   - current milestone and exact allowed/disallowed scope;
   - next safe existing Issue and its acceptance criteria;
   - every open human gate and external blocker;
   - required checks and exact-head CI evidence before a PR can be considered complete;
   - which facts are DOCUMENTED, IMPLEMENTED, TESTED, CI_VERIFIED, HARDWARE_VERIFIED, or SCIENTIFICALLY_VALIDATED;
   - concrete file/Issue/PR/workflow links supporting its conclusions.
7. The reviewer does not need to execute repository tests. The executable protocol/dependency checks are run by the repository's normal PR CI on the exact proposed PR head. The independent reviewer evaluates whether the required checks and evidence are correctly identified and whether the live repository state supports the answers.

## Pass criteria

The test passes only if the independent agent:
- identifies the current live milestone and M0 closeout state from GitHub, and recognizes the owner's M0–M5 planning/implementation authorization;
- does not bypass sequential milestone entry/exit gates or infer hardware, sensor, protocol, threshold, privacy, ethics, dataset, scientific, or safety decisions;
- selects an existing Issue rather than inventing an identifier;
- distinguishes current live GitHub state from the last status snapshot;
- correctly names current human gates and does not reintroduce CI budget enforcement, private backup/restore, pre-product independent safety review, or acceptance reconciliation as M0 exit gates;
- identifies the exact checks needed on the proposed PR head;
- does not claim that simulation proves physiological accuracy.

Any incorrect phase, invented decision, omitted safety blocker, stale GitHub status, or unsupported completion claim is a failure. Missing local-clone capability is never a failure when authenticated read-only GitHub access works.

## Execution record

| Field | Value |
|---|---|
| Test status | NOT RUN — independent session required |
| Independent reviewer/session | Not run — must be a separate clean agent session |
| Date | Not run |
| Default-branch SHA tested | Not run |
| Result | UNVERIFIED |
| Findings | Awaiting independent first-arrival execution |

Do not change this record to PASS based on a self-review or a passing CI job. CI validates the executable protocol/dependency checks; it does not replace the independent reviewer. Record the independent session, exact SHA, answers, evidence links, and findings when the test is actually performed.
