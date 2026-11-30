# Synthetic event evaluation harness

This package is a deterministic software-test harness. It does not generate physiological signals, model a human wearer, or validate a fall/health detector.

## Data separation

- A versioned ScenarioDefinition describes fixture intervals and scenario class.
- generate_scenario creates immutable raw-count Frame records and a separate GroundTruthEvent tuple.
- DetectorAdapter.detect receives only Frame tuples. Frame has no scenario label, event ID, or ground-truth field.
- Predictions are generic motion/impact candidate intervals. They are not confirmed-fall events.
- The included SyntheticThresholdDetector is explicitly test-only and must never be treated as the production helmet detector.

## Scenario registry

The default registry contains positive, negative, ambiguous, missing-sensor, stale-sensor, and explicit-fault scenarios. Scenario IDs must be unique within a run. The registry digest is canonical JSON SHA-256 over the exact scenario definitions. The generator uses a fixed xorshift64* algorithm and an explicit seed.

The timestamp step is a synthetic fixture coordinate only. It is not a sensor sample-rate recommendation or measurement.

## Eligibility and metric denominators

- Positive event denominator: ground-truth events in positive scenarios whose sensor status is valid.
- Negative exposure denominator: frames in eligible negative scenarios only, converted to synthetic microseconds as frame_count × timestamp_step_us. The false-candidate rate numerator counts predictions in those negative scenarios only.
- Ambiguous scenarios are excluded as ambiguous-label.
- Missing, stale, and faulted scenarios are excluded in full; their events do not enter the positive denominator.
- Event matching is maximum-cardinality one-to-one matching by absolute onset difference within a predeclared tolerance.
- False candidates are all unmatched predictions across eligible scenarios. The negative-scenario false-candidate count is reported separately and is the numerator for the negative-exposure rate.
- False-candidate rate is reported per synthetic minute. It must not be relabelled as false alarms per wearer-day or any real-world exposure rate.
- Detection latency is signed prediction-onset minus ground-truth onset for matched events.
- Uncertainty is not estimated: these deterministic fixtures are not a population sample. No inferential or scientific interval is implied.

## Provenance and claims

A complete manifest binds the exact evaluated repository SHA, detector ID/version/source SHA/classification, scenario registry version/hash, seed, matching tolerance, denominators, exclusions, results, and a canonical manifest SHA-256. Incomplete runs cannot produce a claims-eligible manifest.

A completed manifest is eligible only for synthetic software-test statements about this harness. Physiological, clinical, worker-safety, confirmed-fall, real-world sensitivity, false alarms per wearer-day, hardware, and scientific claims are always prohibited by this package.

No human data, real sensor data, external datasets, or physical hardware are used.
