# Deterministic raw signal scenarios

This module adds reproducible, software-only PPG/IMU fixtures on top of the
existing raw-count simulator. It emits Python records matching the field and
range semantics of the Rust HAL `PpgSample`, `ImuSample`, and
`SampleMetadata` contracts. It does not create a second physiological or
sensor-driver API.

## Scenarios

- `baseline`: bounded opaque raw-count variation.
- `motion_artifact`: a deterministic synthetic inertial disturbance is
  correlated with an optical-count perturbation.
- `baseline_drift`: an explicit per-frame offset is applied to optical counts.

The scenario label and seed are returned as `ScenarioTruth`, separate from
sample records and any downstream estimator or detector. These labels describe
the generator input only; they are not model predictions or real-world truth.

## Fault semantics

Faults are injected by channel and sequence. Missing, generic fault, transport
fault, and device fault produce an explicit unavailable read. Stale, saturated,
invalid, and FIFO-overrun samples retain their exact non-valid status in sample
metadata. Saturation uses the representable type maximum and remains marked
`Saturated`. A fault on one channel does not consume a different random stream
or perturb the other channel.

## Reproducibility and bounds

The fixed xorshift64* generator is independent of Python's random-module
version. The seed, scenario version, sequence, timestamp, configuration ID,
and scenario parameters are explicit. The timestamp step is a fixture-clock
increment, not a sensor sample rate. Frame count and all generated type-domain
values are bounded and validated.

All counts are synthetic opaque integers. No PPG waveform, HR, SpO2,
physiological state, fall classification, impact severity, risk score,
calibration, sensor noise specification, sample rate, accuracy, or safety
performance is asserted. Outputs remain software simulation evidence only and
cannot satisfy target-build, physical HIL, scientific, clinical, or safety
acceptance.
