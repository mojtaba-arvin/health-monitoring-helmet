# Simulator

The repository contains bounded, deterministic software fixtures. They are not a physical sensor simulator or a clinically validated physiology model.

## Available fixture layers

- `sim/model.py` provides generic raw-count fixture contracts and explicit sample status/provenance.
- `sim/signals/ppg_waveform.py` creates seeded synthetic red/infrared PPG waveform inputs with a separate latent pulse-rate target.
- `sim/signals/imu_motion.py` creates seeded six-axis IMU input sequences with separate motion/fall-phase labels.
- `sim/physiology/ppg.py` and `sim/physiology/imu.py` provide synthetic waveform and event parameterization for software tests.

The PPG and IMU truth labels are not part of the estimator-input records. The host-side harness in `eval/signal-simulation` passes only estimator inputs to the existing Rust `helmet-core` implementation, then compares outputs with the separately retained synthetic truth.

The synthetic red/infrared ratio target remains `UNVERIFIED`. SpO2 must remain unavailable without an accepted calibration context. Synthetic pulse-rate and fall-phase labels do not establish physiological fidelity or real-world event performance.

No real person, physical device, clinical dataset, diagnosis, clinical threshold, or safety decision is represented. All reported metrics are software-simulation regression evidence only.
