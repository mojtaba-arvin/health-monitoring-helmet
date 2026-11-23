# Simulator package — planned, not implemented

This directory is currently a Python package placeholder. It does not yet generate PPG/IMU signals, model IR/BLE channels, inject faults, or run Renode.

## Contract and boundary

- The normative design is in [ENGINEERING.md §10](../docs/spec/ENGINEERING.md) and the sensor/channel contracts.
- Sensor characteristics must come from approved sensor contracts and authoritative datasheets; do not invent rates, noise, ranges, or placement assumptions.
- Simulation output is implementation verification only. It is not physiological accuracy validation or hardware evidence.
- Raw human-subject or identifying health data must never be placed in this repository, CI artifacts, or Releases.

## Current evidence

- Package import is covered only by the repository smoke test.
- No simulator model, deterministic fault-injection suite, Renode integration, or scientific result is implemented.
- The next implementation work is phase-gated by the owner and applicable human gates. M0 may improve repository tooling and package smoke tests, but must not silently create product models.
