# Scientific evaluation package — software implementation metrics only

This package contains synthetic-only implementation metrics under `eval/baseline/` and a separate deterministic event/ground-truth test harness under `eval/synthetic_events/`.

## Contract and boundary

- The normative evaluation contract is in [ENGINEERING.md §15](../docs/spec/ENGINEERING.md).
- M1 metric-engine tests use pre-populated synthetic wearer-day fixture records to verify arithmetic, deterministic bootstrap behavior, and rejection of observed inputs.
- Baseline metric fixtures are unit/contract evidence only. The separate synthetic event harness creates independent ground-truth intervals and test-only predictions; it is not the production detector and MUST NOT be presented as detector performance.
- The event harness supports synthetic-only matching, exclusion, and replay checks. Do not report its outputs as real-world event sensitivity, false alarms per wearer-day, or detector latency. Its detector adapter is test-only and does not attest a production detector.
- M1-EVAL (#64) is limited to the exact registered command `just check`, repository-contained synthetic fixtures, and software implementation verification.
- No cryptographic signature, external timestamp, owner attestation, human data, external dataset, or physical hardware is required or permitted for this bounded software-only run.
- The schema-v2 manifest records exact source/protocol/configuration/lockfile hashes, toolchain versions, pinned runner image, GitHub Actions run identity, test inventory, and sanitized outputs.
- Human-subject data, raw recordings, identifying health information, and restricted datasets must never enter Git, Actions artifacts, or Releases.

## Current evidence

- Synthetic metric calculations and confidence-interval tests are implemented in M1-METRICS.
- External dataset adapters, raw-data loaders, production detector integration, confirmatory analysis, and scientific paper claims are not implemented.
- No preregistered protocol is required for this bounded software-only implementation verification. Any future human-participant or confirmatory study remains separately gated and requires its own applicable approvals and protocol.
- Physiological/clinical claims, worker-safety claims, hardware validation, and confirmatory human-participant research remain separately gated and require their own evidence and applicable external prerequisites.


## Signal pipeline simulation

The host-side harness in `eval/signal-simulation` runs the existing Rust `helmet-core` PPG quality, heart-rate, SpO2 availability, IMU motion, and fall-candidate implementations against fixed-seed inputs from `sim/signals`. The Python driver sends only estimator inputs to the Rust runner; latent pulse-rate and fall-phase truth stay outside that boundary and are used only for scoring.

The report records heart-rate error and availability, PPG quality rejection, motion-sample availability, and fall-candidate precision/recall against synthetic truth. SpO2 remains unavailable without an accepted calibration context; synthetic ratio targets remain `UNVERIFIED`.

These are deterministic software-regression metrics only. They are not physical-sensor evidence, physiological accuracy results, clinical validation, diagnostic performance, or safety claims. The harness deliberately emits no numeric SpO2 accuracy metric.
