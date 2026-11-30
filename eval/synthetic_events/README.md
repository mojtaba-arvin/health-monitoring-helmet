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

A schema v2 manifest (not backward-compatible with the earlier aggregate-only v1 shape) retains each scenario definition and seed, generated frames, independent ground-truth events, detector predictions, one-to-one matching decisions, exclusions, and aggregates. It binds the declared repository and detector source SHAs, detector configuration, Python implementation/version/runtime platform, scenario registry digest, seed, matching tolerance, denominators, and a canonical manifest SHA-256. Before hashing, the verifier regenerates every scenario, checks the stored frames and ground truth, recomputes matching and all aggregate metrics, and rejects tampered or internally inconsistent records. Incomplete runs cannot produce a claims-eligible manifest.

A completed manifest is eligible only for synthetic software-test statements about this harness. Physiological, clinical, worker-safety, confirmed-fall, real-world sensitivity, false alarms per wearer-day, hardware, and scientific claims are always prohibited by this package.

No human data, real sensor data, external datasets, or physical hardware are used.

## Provenance and manifest-verifier limitations

Repository and detector source identifiers are syntax-checked but remain caller-declared. This package does **not** query Git, prove that either object exists, prove that the detector SHA contains the declared detector implementation, or prove that the repository SHA is the checkout that executed the run. The manifest explicitly records `source_identifiers_attested: false` and a provenance status of declared identifiers plus replayed fixtures, not source attestation.

The manifest SHA-256 detects changes to the serialized manifest bytes; it is not a signature, an attestation, or proof that the metrics were produced by the declared detector. Replay validation proves internal consistency of generated fixtures, stored ground truth, predictions, matching decisions, and aggregate arithmetic. It does not prove that the declared detector source generated those predictions. Do not treat a caller-created or caller-modified report as independently attested detector evidence.

A trusted runner must still verify exact source checkouts, capture the runner/workflow identity and lockfile/toolchain policy, and bind the resulting report to the exact run before any stronger source-provenance claim is made.
