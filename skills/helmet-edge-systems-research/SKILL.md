# Helmet Edge-Systems Research Skill

## Purpose

Use this skill when investigating architecture, hardware-adjacent behavior, sensing, telemetry, edge reliability, or operational readiness in this repository. Its output must be a decision-ready engineering artifact and an implementation path, not a generic literature summary.

## Mandatory reading

Read [AGENTS.md](../../AGENTS.md), [docs/STATUS.md](../../docs/STATUS.md), [docs/spec/ENGINEERING.md](../../docs/spec/ENGINEERING.md), [docs/spec/ENGINEERING-CONTRACT.md](../../docs/spec/ENGINEERING-CONTRACT.md), [docs/spec/AGENT-READINESS.md](../../docs/spec/AGENT-READINESS.md), [docs/spec/ACCEPTANCE.md](../../docs/spec/ACCEPTANCE.md), [docs/spec/COVERAGE-MATRIX.md](../../docs/spec/COVERAGE-MATRIX.md), [docs/safety/hazards.yaml](../../docs/safety/hazards.yaml) (or the current hazard-register path), [docs/plan/plan.yaml](../../docs/plan/plan.yaml), and all directly relevant ADRs and Issues. Verify live GitHub state; dated status files are not live state.

## Research workflow

1. **Bound the question.** Identify the subsystem, operating environment, affected requirements/hazards, milestone, dependency gate, path owner, and explicit non-goals.
2. **Inspect before creating.** Search existing Issues, ADRs, source, tests, and PRs. In particular, avoid duplicating #68 (wire protocol/security), #73 (privacy/retention), #79 (board/sensor/link candidates), #180 (independent synthetic event ground truth), and #185 (IrDA SIR controller compatibility).
3. **Enumerate failure conditions.** Include nominal, boundary, degraded, recovery, restart, and adversarial conditions. Consider correlated failures, time discontinuities, partial availability, resource exhaustion, and human interaction.
4. **Research source quality.** Prefer standards and official specifications/datasheets for normative behavior; peer-reviewed research for empirical findings; primary project documentation for implementation details. Record title, exact revision/version, publisher, URL, access date, and the precise claim supported. Distinguish source fact from inference. Mark inaccessible, unpinned, or conflicting evidence UNVERIFIED.
5. **Compare alternatives.** At least two viable designs; evaluate complexity, determinism, privacy, security, power, latency, memory, failure containment, testability, and operational burden. Never invent quantitative values.
6. **Create a failure analysis.** For each failure: trigger, observable signal, local effect, downstream effect, detection, mitigation, recovery, residual risk, and verification method.
7. **Write a decision record.** Use an ADR with context, decision drivers, alternatives, decision, consequences, open questions, source register, and rejected assumptions. Keep uncertain decisions conditional.
8. **Convert research to implementation.** Define disjoint path ownership, native dependency edges, acceptance test names, deterministic fault-injection cases, migration/compatibility concerns, and a sequenced implementation plan. Register tasks in docs/plan/plan.yaml before implementation.
9. **Respect verification boundaries.** Specify separately what can be tested in pure software, simulation, Renode, bench/HIL, environmental testing, human-participant research, or regulatory assessment.
10. **Report honestly.** Name exact source revisions and executed commands/results. A planned test is not a test; CI unavailable means CI_VERIFIED is UNVERIFIED, not passed.

## High-value edge-case catalogue

### Sensors and estimation
- Disconnection, poor contact, partial contact, motion artifact, ambient-light interference, saturation, flatline, stuck-at, drift, bias, range violation, channel disagreement, startup transients, reset, and intermittent sample delivery.
- Missing, stale, duplicated, reordered, burst-delivered, or timestamp-regressed samples; clock reset/wraparound and time-source discontinuity.
- False-alarm suppression versus missed events; recovery hysteresis; correlated sensor failures; last-known values incorrectly presented as current.
- Separate sensor health, sample quality, algorithm confidence, estimate availability, and alert state.

### Edge runtime and power
- Brownout during flash writes, repeated reset loops, voltage sag under radio bursts, startup/inrush overlap, thermal derating, battery aging, low-temperature behavior, and abrupt power removal.
- Queue exhaustion, bounded memory, flash wear, priority inversion, watchdog behavior, and recovery after partial writes.
- Shed nonessential work before hiding faults or silently corrupting measurements.

### Connectivity and gateway
- Long partitions, reconnect storms, captive portals, DNS/TLS failures, gateway restarts, storage-full/read-only, duplicate batches, delayed/reordered events, and clock drift.
- Define acknowledgement only after the promised durability boundary; prefer explicit at-least-once plus idempotency over unsupported exactly-once claims.
- Distinguish capture/event/receive/commit time and surface missing, late, stale, and replayed records.

### Privacy and human factors
- Sensitive data in logs, crash dumps, replay buffers, backups, diagnostics, and support bundles.
- Helmet fit, mass distribution, suspension/ventilation interference, cable snagging, thermal discomfort, cleaning, maintenance, and misuse.
- Electronics must not be assumed to preserve a helmet's protective certification.

## Required research output

- Decision question and scope boundary.
- Requirements and hazards affected.
- Source register with exact revisions, URLs, access dates, and supported claims.
- Failure-mode/effects table.
- Alternatives and trade-off matrix.
- Assumptions, unknowns, contradictory evidence, and residual risks.
- ADR decision and explicit conditional/unverified items.
- Test matrix: unit/contract, property/fuzz, simulator/fault injection, Renode, HIL, environmental, and external evidence as applicable.
- Implementation slices with dependencies, path ownership, acceptance criteria, and merge prerequisites.

## Evidence and safety rules

- Preserve: DOCUMENTED != IMPLEMENTED != TESTED != CI_VERIFIED != HARDWARE_VERIFIED != SCIENTIFICALLY_VALIDATED.
- Simulation verifies software behavior only. It does not establish physiological accuracy, clinical validity, worker safety, physical performance, or certification.
- Never set numeric physiological/fall thresholds without an approved evidence-backed decision.
- Never claim emergency dispatch, guaranteed delivery, certified protection, or safe operation without the corresponding evidence.
- Do not collect or publish human data without applicable ethics, consent, lawful-basis, data-owner, privacy/legal, and protocol prerequisites.
- Never put raw human data, recordings, identifiers, private prompts/briefs, credentials, tokens, or private keys in Issues, Git, logs, artifacts, or Releases.
- Do not make the repository public or propose a paid GitHub plan to work around the accepted private-repository constraint.
- When CI is unavailable, continue independent source research, design, documentation, static inspection, and local/offline analysis where possible; do not merge or claim exact-head verification without required evidence.

## Worked repository example

Issue #188 (offline-first telemetry) is deliberately separate from #68 (wire protocol) and #73 (privacy). Its ADR must decide durable acknowledgement, bounded buffering, overflow, idempotency, ordering, and clock-discontinuity semantics. The resulting implementation should be a later gateway task with deterministic tests for partition, restart, duplicate, reordering, and storage-full cases. No emergency-delivery or exactly-once guarantee may be inferred.

## Completion checklist

- [ ] Existing work and ownership checked; no duplicate issue.
- [ ] Requirements, hazards, milestone, and dependencies recorded.
- [ ] Primary sources revision-pinned and dated.
- [ ] Alternatives, failure modes, uncertainty, and residual risks documented.
- [ ] ADR and executable acceptance criteria created.
- [ ] Software/simulation/HIL/scientific verification boundaries explicit.
- [ ] Plan DAG and path ownership registered.
- [ ] No unsupported metric, safety, medical, certification, or CI claim.
