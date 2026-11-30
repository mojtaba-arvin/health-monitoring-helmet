# M1 synthetic event and ground-truth pipeline

- Status: PLANNED — DESIGN BOUNDARY ONLY
- Issue: #180
- Plan task: `M1-SYNTHETIC-PIPELINE`
- Milestone: M1
- Scope: deterministic software-only synthetic evaluation infrastructure

## Purpose and separation from M1-EVAL

This deliverable creates a reproducible event-generation and evaluation harness. It is independent of Issue #64, which remains limited to the registered `just check` software implementation-verification run. Issue #180 must not delay, expand, or gate #64 or M1-GATE.

The existing simulator emits opaque raw-count fixtures and channel faults. The existing metric tests construct pre-populated `WearerDay` records; those fixtures verify metric arithmetic, not detector performance. This proposal does not reinterpret either as event ground truth or detector output.

## Data-flow contract

1. A versioned scenario registry defines positive, negative, ambiguous, missing-sensor, stale-data, and explicit-fault scenarios.
2. A deterministic generator emits raw synthetic frames and a separately generated ground-truth record containing event identity, label, and event boundaries.
3. The detector adapter receives only raw frames plus an explicit detector configuration. It must not receive scenario labels, ground-truth event IDs, or expected boundaries.
4. The adapter emits per-event predictions with detector identifier/version and exact source provenance.
5. A matcher compares predictions with the independently generated ground truth using predeclared one-to-one matching and timing rules.
6. Metrics are emitted only after the run is complete and all required scenario, detector, and provenance records validate.

Ground truth must be created before detector execution and stored in a separate object. Tests must prove that changing detector output cannot change ground truth and that the detector input contains no ground-truth fields.

## Detector and safety boundary

ADR 0015 permits only quality-gated non-diagnostic HR trends, raw SpO2 acquisition/quality, and generic motion/impact candidates for software evaluation. It does not authorize confirmed-fall classification, numeric physiological/fall thresholds, or operational alert activation.

A detector used to test this harness must be explicitly registered by stable identifier and source SHA. If only a synthetic test detector is available, it must be labelled test-only and may emit only generic motion/impact candidates. It must never be represented as the production helmet detector or as a confirmed fall detector. If no eligible detector is registered, the run must fail closed and emit no event-performance metrics.

## Metric contract

Before calculating metrics, document:
- the eligible positive-event denominator;
- the eligible negative exposure denominator and synthetic exposure unit;
- one-to-one event matching and timing tolerance;
- treatment of duplicate, unmatched, and overlapping predictions;
- exclusions for ambiguous, missing, stale, invalid, and faulted inputs;
- exclusion counts and reasons;
- the uncertainty method and its resampling unit.

Any sensitivity, false-alarm, or latency values are synthetic software-test results only. They are not real-world sensitivity, false alarms per wearer-day, physiological accuracy, clinical validity, worker safety, medical-device conformity, or scientific validation. Do not label synthetic exposure as wearer-days.

## Reproducibility manifest

The manifest must bind at least:
- schema and scenario-registry versions and hashes;
- generator identifier/version, seed, and configuration;
- ground-truth schema/version and hash;
- detector identifier/version, exact source SHA, and configuration;
- toolchain/runtime provenance;
- per-event predictions and matching results;
- metric definitions, denominators, exclusions, uncertainty method, and outputs;
- exact evaluated repository SHA and run completion status.

A failed, partial, mismatched-SHA, or provenance-incomplete run cannot support claims. Failed runs remain diagnosable but must not be presented as complete results.

## Planned verification

- fixed-seed replay produces byte-identical scenario and ground-truth records;
- positive, negative, ambiguous, missing, stale, and fault scenarios are all represented;
- detector inputs are structurally unable to access ground-truth labels;
- event matching is deterministic and one-to-one;
- denominators and exclusions are fixed before metrics are emitted;
- incomplete or failed runs cannot produce a claims-eligible manifest;
- all outputs are explicitly classified as synthetic software-test evidence.

## External and prohibited scope

No human-participant or real health data, restricted datasets, physical hardware, procurement, or external data collection. No physiological, clinical, worker-safety, emergency-response, medical, or scientific validation claims. External ethics, consent, data-rights, privacy/legal, and procurement prerequisites remain mandatory for any later activity they govern.
