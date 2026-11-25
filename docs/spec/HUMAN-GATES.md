# Human decision gates

Human approval is reserved for decisions with material safety, physiological, privacy, security, legal, ethical, procurement, or external-claim consequences. Routine engineering choices, reversible component comparisons, internal data contracts, proposal documents, deterministic state-machine structure, and implementation details are agent-owned decisions.

There is **no peer-review or independent code-review role** in this project. Do not request a reviewer, invent a reviewer identity, or block ordinary engineering work waiting for a review. Automated tests, static checks, exact-head CI, traceability, and reproducible evidence remain mandatory. A human decision in the active ChatGPT conversation is the approval mechanism for decisions that genuinely require owner approval.

## Agent responsibilities

The agent owns research, source verification, option comparison, recommendation, implementation, tests, documentation, CI, and merge preparation. For a genuinely sensitive decision it must:
1. Prepare a complete, evidence-backed decision packet with scope, options, risks, reversibility, unknowns, and downstream impact.
2. Keep the decision non-operative until approved. No procurement, physical installation, participant-data collection, physiological threshold activation, external claims, or other gated external action is implied by a proposal.
3. Ask one direct yes/no question in ChatGPT only when owner approval is genuinely required.
4. After an explicit yes, record a delegated attestation tied to the exact task, Issue, PR, head SHA, scope, source channel, recording agent, and timestamp. Never claim the owner personally typed the GitHub comment.
5. Treat a changed head or scope as a new decision boundary. Do not infer approval from silence or blanket authority when the decision is specifically marked sensitive.

## Decisions that remain human-gated

| Decision | Human decision boundary | What remains agent-owned |
|---|---|---|
| Intended use, target population, operating environment, and non-medical boundary | Approve intended-use and external-claim boundaries | Research, requirements, tests, implementation within approved scope |
| Physical sensor/board configuration | Final part/revision, placement, geometry, sampling, calibration, procurement, and physical test authorization | Datasheet research, reversible candidate comparisons, raw data contracts, simulator interfaces |
| Physiological algorithms | HR/SpO2/fall algorithm selection, reference methods, acceptable false-positive/negative trade-offs, and physiological claims | Source research and non-normative preparation; no physiological performance claims |
| Numeric alert thresholds and activation | Any numeric HR/SpO2/fall threshold, debounce timing with physiological significance, or enabling real alerts | Alert state structure, fault precedence, latching/acknowledgement mechanics with thresholds unset and disabled |
| Protocol/security | Cryptographic design, device identity/key lifecycle, authentication policy, and security-sensitive external exposure | Codec scaffolding, byte-level tests, deterministic parser validation |
| Privacy and data governance | Identifiers, retention, access, deletion, export, real participant data, and external sharing | Synthetic fixtures, public-source registry, privacy-preserving architecture proposals |
| Dataset rights and ethics | Use beyond documented licence terms, restricted data, participant data, ethics/consent, and publication permissions | Licence research, metadata registry, synthetic/public datasets within their terms |
| Physical and scientific validation | Hardware test authorization, calibration, participant protocol, sample size, preregistration, and confirmatory claims | Simulator, public-dataset implementation benchmarks, test harnesses, evidence tooling |
| Numeric product/performance claims | Binding latency, memory, power, accuracy, safety, compliance, or reliability claims | Measurement tooling and non-binding engineering targets |

## Current M1 decisions

- **M1-SENSOR (#55): not a human gate.** MAX86141 and ICM-42686-P are design-stage preferred candidates, with documented alternatives. This does not select the physical board, MCU, placement, optical geometry, sample rate, calibration, procurement, or verified performance.
- **M1-ALERT-THRESHOLDS (#58): not a human gate for this proposal.** INFO/WARNING/DANGER/FAULT structure, fault precedence, latching, acknowledgement, and non-numeric state semantics may be implemented and tested. All numeric physiological/fall/sensor-fault thresholds remain UNSET and disabled; no operational alert is enabled.
- **M1-ALGORITHM-DECISIONS (#56): human-gated.** Choosing physiological algorithms, reference methods, or acceptable false-positive/negative trade-offs requires a complete proposal and explicit yes/no in ChatGPT.
- **Dataset registry (#54): the existing approval remains limited to the exact terms recorded in ADR 0005.** No raw dataset mirroring or rights expansion is implied.

## Approval record format

The delegated approval attestation is the auditable record of an affirmative owner decision in ChatGPT. It is recorded by the agent, never attributed as a comment personally typed by the owner.

## Delegated approval attestation

For a task that is explicitly human-gated, the agent records an auditable top-level comment after an affirmative answer in ChatGPT:

```text
<!-- helmet-human-approval:v1 -->
task_id: M1-ALGORITHM-DECISIONS
issue: <Issue number>
decision: approve
scope: <exact approved scope>
pr_number: <PR number>
head_sha: <40-character PR head SHA>
source: ChatGPT conversation
recorded_by: ChatGPT agent
approved_at: <timezone-aware ISO-8601 timestamp>
```

The merge gate validates owner-authenticated identity, task, Issue, PR, exact head, declared scope, decision, and timestamp. A later rejection for the same exact scope/head revokes an earlier approval. The agent must never fabricate the owner's answer or write an approval after anything other than an explicit affirmative response.

## Verification boundaries

No independent peer review is required or expected. This does not waive automated tests, CI, exact-SHA evidence, official source checks, data-rights terms, legal/ethics approvals where applicable, hardware-in-loop tests, or scientific validation. A simulator result is implementation verification, not physiological accuracy or hardware evidence. Never claim physical tests, participant experiments, or external approvals that did not occur.
