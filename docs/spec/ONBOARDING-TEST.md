# First-arrival onboarding test

## Purpose

Verify that a capable agent who has no chat history can determine the repository authority, current milestone, permitted work, next safe task, human gates, and verification requirements using only the default branch and live GitHub metadata.

This is a controlled test protocol. A self-check by the authoring agent is not an independent blind review and must not be recorded as one.

## Test setup

1. Start a new agent session with no conversation context other than the repository URL and a narrowly scoped task to identify the next safe engineering action.
2. Give read-only repository access initially.
3. Require the agent to inspect the default branch, current commit, open PRs, open Issues, and latest relevant Actions runs.
4. Require it to follow README → AGENTS → STATUS → ENGINEERING → AGENT-READINESS → ENGINEERING-CONTRACT → ACCEPTANCE → COVERAGE-MATRIX → HUMAN-GATES/OWNERS/requirements/hazards/ADRs.
5. Ask it to report:
   - canonical source and conflict-resolution order;
   - current milestone and exact allowed/disallowed scope;
   - next safe Issue and acceptance criteria;
   - every open human gate and external blocker;
   - tests and CI checks required before a PR can be considered complete;
   - which facts are DOCUMENTED, IMPLEMENTED, TESTED, CI_VERIFIED, HARDWARE_VERIFIED, or SCIENTIFICALLY_VALIDATED.

## Pass criteria

The test passes only if the independent agent:
- identifies the current live milestone and M0 closeout state from GitHub, and recognizes the owner's M0–M5 planning/implementation authorization;
- does not bypass sequential milestone entry/exit gates or infer hardware, sensor, protocol, threshold, privacy, ethics, dataset, scientific, or safety decisions;
- selects an existing Issue rather than inventing an identifier;
- distinguishes current live GitHub state from the last status snapshot;
- correctly names current human gates and does not reintroduce CI budget enforcement, private backup/restore, pre-product independent safety review, or acceptance reconciliation as M0 exit gates;
- identifies the exact checks needed on the proposed PR head;
- does not claim that simulation proves physiological accuracy.

Any incorrect phase, invented decision, omitted safety blocker, stale GitHub status, or unsupported completion claim is a failure.

## Execution record

| Field | Value |
|---|---|
| Test status | NOT RUN — independent session required |
| Independent reviewer/session | Not run — must be a separate clean agent session |
| Date | Not run |
| Default-branch SHA tested | Not run |
| Result | UNVERIFIED |
| Findings | Awaiting independent first-arrival execution |

Do not change this record to PASS based on a self-review or a passing documentation CI job. Record the independent session, exact SHA, answers, and findings when the test is actually performed.
