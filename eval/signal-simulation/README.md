# Signal simulation evaluation

This is a host-only Rust runner that calls the repository's existing `helmet-core` implementation. It is intentionally a nested Cargo workspace and is not part of the firmware workspace or firmware image.

The Python driver in `evaluate.py` generates fixed-seed PPG and IMU scenarios from `sim/signals`. It sends only raw estimator inputs to this runner. Latent pulse-rate and fall-phase truth stay in Python and are used only after the runner returns outputs.

Run from the repository root:

```sh
python eval/signal-simulation/evaluate.py --seed 20261222
```

The runner uses a small pipe-delimited stdin protocol to avoid adding external Rust dependencies. It reports heart-rate estimates, PPG quality state, SpO2 availability, IMU motion status, and fall-candidate events. The Python layer emits a deterministic JSON report with input/configuration digests and synthetic-truth metrics.

SpO2 is expected to remain unavailable without an accepted calibration context. Synthetic ratio targets are `UNVERIFIED`; no SpO2 accuracy score is produced. All metrics are software-simulation regression evidence only, not physical, physiological, clinical, diagnostic, or safety validation.
