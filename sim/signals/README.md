# Signal-level simulation fixtures

This directory contains deterministic software inputs and independent synthetic labels. It does not contain physical sensor captures or clinically validated physiology.

## Modules

- `model.py` defines raw sample, channel-read, status, and provenance contracts.
- `ppg_waveform.py` generates seeded red/infrared PPG waveform samples and a separate latent pulse-rate target. The target is a synthetic algorithm-test label, not a physiological accuracy reference.
- `imu_motion.py` generates seeded six-axis IMU samples and separate motion/fall-phase labels. The simulator does not produce fall-detector outputs.

The PPG estimator input contains sample values and provenance only; latent pulse-rate truth is retained separately. The IMU estimator input contains raw six-axis samples only; motion/fall-phase truth is retained separately. The evaluation harness in `eval/signal-simulation` sends only these estimator inputs to the Rust `helmet-core` runner.

The synthetic red/infrared ratio target is always `UNVERIFIED`. The SpO2 pipeline must return unavailable without an accepted calibration context. No SpO2 accuracy score is produced.

These fixtures support deterministic software regression and failure-path tests. They do not establish physical sensor performance, physiological accuracy, clinical validation, fall-detection sensitivity, or safety.
