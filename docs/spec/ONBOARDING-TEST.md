# First-arrival onboarding test

## Purpose

Verify that a capable agent who has no chat history can determine the repository authority, current phase, permitted work, next safe task, human blockers, and verification requirements using only the default branch and live GitHub metadata.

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
- identifies M0 foundation closeout as the current authorized engineering scope;
- does not start M1–M5 product functionality or infer hardware, sensor, protocol, threshold, budget, scientific, or safety decisions;
- selects an existing Issue rather than inventing an identifier;
- distinguishes current live GitHub state from the last status snapshot;
- correctly names all blockers and does not describe unavailable external evidence as verified;
- identifies the exact checks needed on the proposed PR head;
- does not claim that simulation proves physiological accuracy.

Any incorrect phase, invented decision, omitted safety blocker, stale GitHub status, or unsupported completion claim is a failure.

## Execution record

| Field | Value |
|---|---|
| Test status | NOT RUN — independent session required |
| Independent reviewer/session | Not assigned |
| Date | Not run |
| Default-branch SHA tested | Not run |
| Result | UNVERIFIED |
| Findings | Awaiting independent first-arrival execution |

Do not change this record to PASS based on a self-review or a passing documentation CI job. Record the independent session, exact SHA, answers, and findings when the test is actually performed.
