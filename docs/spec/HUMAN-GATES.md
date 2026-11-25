# Human decision and approval gates

A human gate means **human decision only**. It does not delegate research, source verification, option analysis, drafting, implementation preparation, testing, or merge preparation to the owner. The autonomous agent owns those activities and must bring a complete, evidence-backed decision packet to the owner. The only owner action at the gate is an explicit yes/no decision in the active ChatGPT conversation.

Project-specific billing enforcement and a private backup repository were explicitly excluded by the owner and are not active human gates; see ADR 0013 and ADR 0016.

## Agent responsibilities

For every open human-gated task, after ordinary milestone and dependency prerequisites are met, the agent must:
1. Research and compare viable options using authoritative sources; cite exact revisions, URLs, and access dates.
2. Record uncertainties, unavailable evidence, rejected options, trade-offs, risks, reversibility, and downstream consequences.
3. Prepare the complete proposal, tests, decision record, and implementation plan.
4. Keep all unapproved decisions explicitly non-normative. Do not execute external actions, collect human data, procure hardware, publish claims, or operationalize a gated decision.
5. Present the packet in ChatGPT and ask one direct yes/no approval question. Do not ask the owner to perform research, select technical details without a recommendation, run tests, or prepare evidence.
6. On an explicit yes, record a delegated approval attestation tied to the exact Issue, task, PR number, PR head SHA, scope, ChatGPT source, recording agent, and timestamp. On no, record rejection and revise only if requested. Silence is never approval.

A human-gated task may produce a preparation-only PR. Its content is a proposal, not an approved product decision. The PR can be merged only after the owner has explicitly approved that exact proposal and the merge gate validates the attestation. A changed PR head invalidates the approval.

## Decision register

| Gate | Decision required | Required evidence / reviewer | Blocks |
|---|---|---|---|
| HG-01 | Intended use, user population, operating environment, and explicit non-medical boundary | Owner approval; safety/privacy review | Requirements baseline and external claims |
| HG-02 | MCU/board, revision, toolchain target, power architecture and availability | Datasheet, procurement/owner approval, physical identity | Firmware, physical driver, HIL |
| HG-03 | Each sensor model/revision, placement, units, range, sample rate, calibration and self-test | Datasheet, sensor contract, owner approval | Sensor adapter and signal-processing baseline |
| HG-04 | HR/SpO2/impact/fall/stillness algorithms and acceptable false-positive/negative trade-offs | Reference protocol, independent technical review | Safety algorithm implementation acceptance |
| HG-05 | Alert levels, thresholds, debounce, hysteresis, latch, acknowledgement, fault precedence | Hazard analysis and owner/safety review | Normative alert FSM |
| HG-06 | Protocol wire format: framing, byte order, CRC parameters, length, unknown fields, compatibility and error policy | Protocol ADR, byte-level vectors, independent review | Codec and firmware interoperability |
| HG-07 | Authenticity vs confidentiality, MAC/AEAD, key provisioning/rotation, replay counter and device identity | Threat model, audited library design, security review | Authenticated remote telemetry |
| HG-08 | IR carrier/optics, modulation, FEC, range, sunlight/EMI and retry/drop policy | Component datasheets and physical test plan | Physical link and performance claims |
| HG-09 | Recording schema, identifiers, retention, access, deletion, export and incident policy | Privacy/data protection review | Real data capture and gateway retention |
| HG-10 | Public dataset licences, data use, ethics approval, consent and publication permissions | Source licence and ethics/data owner approval | Scientific evaluation and paper claims |
| HG-11 | Reference instruments, calibration traceability, participant protocol and sample size | Approved scientific protocol and independent review | Physiological validation |
| HG-12 | Numeric NFRs: latency, WCET, memory, battery life, mutation score, CI minutes | Rationale, measurement method, baseline and owner approval | Binding gates and performance claims |
| HG-15 | Risk acceptance, residual risk, intended regulatory pathway and safety claims | Qualified independent reviewer and owner sign-off | External safety/compliance claims |
| HG-16 | Paper hypotheses, preregistration, statistical plan, exclusions and confirmatory claims | Preregistered protocol and independent scientific review | M5 publication evidence |

## Delegated approval attestation

After an explicit affirmative answer in ChatGPT, the agent records a top-level comment on the gated Issue using this exact field format. The GitHub comment is an agent-recorded audit attestation submitted through the owner-authorized connection; it must not claim that the owner personally typed the comment.

```text
<!-- helmet-human-approval:v1 -->
task_id: M1-SENSOR
issue: 55
decision: approve
scope: Approve the sensor contract proposal as written for the listed revisions and interfaces
pr_number: 123
head_sha: <40-character PR head SHA>
source: ChatGPT conversation
recorded_by: ChatGPT agent
approved_at: <timezone-aware ISO-8601 timestamp>
```

The merge gate accepts an attestation only when the GitHub comment author is the repository owner, all task/Issue/PR/head fields match the live records, and the attestation scope exactly matches the PR body's `Approval scope:` line. Decision must be `approve`, source and recording identity must match the format above, and the timestamp must be valid. The latest owner decision for the same task/Issue/PR/head/scope wins; a later rejection revokes an earlier approval without deleting audit history. The PR head and declared Approval scope are the approval's immutable boundary. Every gated PR must include a single `Approval scope: ...` line in its body; the worker runtime rejects gated PRs without it. A changed head, different task, different PR, or different scope requires a new yes/no decision and new attestation. The agent must never fabricate the owner's answer or write an approval after anything other than an explicit affirmative response.

## Approval record format

Each decision packet and resulting ADR must record:
- Gate ID and precise decision statement/scope.
- Decision owner and date; explicit approve/reject result.
- Options considered, rationale, and rejected alternatives.
- Evidence/datasheet/standard version, source URL, and access date.
- Unverified facts, residual risks, reversibility, and revisit conditions.
- Affected requirement IDs, hazard IDs, components, and tests.
- Exact proposal PR number and head SHA.
- Delegated approval attestation reference.

An agent may prepare options, tests, and implementation. It may not fabricate approval, substitute a default, or mark a gate approved without a valid exact-head record. Independent safety, privacy, ethics, scientific, legal, and security reviews remain mandatory wherever specified. A delegated owner approval does not replace those reviews or evidence.

## Exceptions and non-delegable verification

A genuinely independent clean-session review (including Blind Onboarding) cannot be self-certified by the same agent session that prepared the work. Physical hardware/HIL verification and human-participant experiments cannot be represented as completed when the hardware, approved protocol, or participants are unavailable. In these cases the agent must prepare the full protocol and evidence package, arrange available hosted/simulated substitutes where valid, and state the remaining verification boundary precisely; it must not invent evidence.
