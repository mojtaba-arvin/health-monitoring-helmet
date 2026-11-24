# Human decision and approval gates

This register identifies decisions that an autonomous implementation agent must not make by inference. It is intentionally conservative. Each decision should become an ADR or an approved record before dependent work is treated as normative.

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
| HG-13 | Budget policy, billing API, CI_MODE, scheduled workflow permissions and minute allocation | Actual account call, permission proof, cost/benefit ADR | Automated budget enforcement and expensive CI |
| HG-14 | Private `helmet-evidence` repository, encrypted backup target, retention and restore permissions (provider decision recorded in ADR 0016) | Private destination provisioning, least-privilege access test, encryption/key handling, offline copy and restore drill | Off-repository evidence and backup activation |
| HG-15 | Risk acceptance, residual risk, intended regulatory pathway and safety claims | Qualified independent reviewer and owner sign-off | External safety/compliance claims |
| HG-16 | Paper hypotheses, preregistration, statistical plan, exclusions and confirmatory claims | Preregistered protocol and independent scientific review | M5 publication evidence |

## Approval record format

For each gate, record:
- Gate ID and decision statement.
- Decision owner and date.
- Options considered and rationale.
- Evidence/datasheet/standard version and source.
- Rejected alternatives and residual risks.
- Affected requirement IDs, hazard IDs, components and tests.
- ADR or immutable approval record.
- Whether the decision is reversible and conditions for revisiting it.

An agent may prepare options and tests. It may not fabricate approval, substitute a default, or mark a gate closed without a durable approval record.
