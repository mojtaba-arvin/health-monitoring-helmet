# Simulator package

## Implementation status

The deterministic software-only raw-count fixture generator is implemented for implementation verification. Seeded synthetic PPG/IMU waveform inputs and independent event labels are implemented for deterministic software regression. A validated physiological-fidelity model and hardware simulator are not implemented.

This package provides opaque raw-count fixtures for optical and inertial channels, explicit channel/sequence fault injection, and bounded synthetic signal inputs for software tests. These models establish deterministic software behavior only.

## Available fixture layers

- `sim/model.py` provides generic raw-count fixture contracts and explicit sample status/provenance.
- `sim/signals/ppg_waveform.py` creates seeded synthetic red/infrared PPG waveform inputs with a separate latent pulse-rate target.
- `sim/signals/imu_motion.py` creates seeded six-axis IMU input sequences with separate motion/fall-phase labels.
- `sim/physiology/ppg.py` and `sim/physiology/imu.py` provide synthetic waveform and event parameterization for software tests.
- The host-side harness in `eval/signal-simulation` passes only estimator inputs to the existing Rust `helmet-core` implementation. Latent pulse-rate and fall-phase truth remain outside the estimator boundary and are used only for scoring.

## Contract

- The caller must provide a seed, frame count, and positive timestamp step.
- The timestamp step is a fixture-clock increment only; it is not a selected sensor sample rate.
- A fixed xorshift64* algorithm makes replay independent of Python's random-module implementation.
- Optical values are opaque unsigned 32-bit counts; inertial values are opaque signed 16-bit counts. These are type-domain fixtures, not claims about a sensor's usable range or physical behavior.
- Missing observations have no raw counts. Stale, saturated, invalid, and transport/device-fault observations retain raw counts with a non-valid status.
- Fault injection consumes the same PRNG sequence as an unfaulted replay, so faulting one channel does not perturb the other channel.
- Configuration ID 0 is a synthetic fixture identifier, not a hardware configuration.
- Synthetic red/infrared ratio targets remain `UNVERIFIED`. SpO2 must remain unavailable without an accepted calibration context.

## Explicit exclusions

No validated physiological model, HR/SpO2 accuracy, fall/impact severity, clinical threshold, sample-rate claim, calibration, mounting, optical geometry, BLE/IR behavior, Renode, or hardware behavior is implemented or simulated. Synthetic pulse-rate and fall-phase labels do not establish physiological fidelity or real-world event performance. No real person, physical device, clinical dataset, diagnosis, or safety decision is represented. All reported metrics are software-simulation regression evidence only, not physical, physiological, clinical, diagnostic, or safety validation.
