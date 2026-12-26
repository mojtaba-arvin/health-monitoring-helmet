# Simulator scenario reference

The deterministic scenario runner composes PPG, six-axis IMU, environmental, GNSS, and CO/CO2 fixtures into a 600-second software-only run.

## Version-1 profiles

The closed version-1 catalog contains:

| Profile ID | Intent | Important boundary |
|---|---|---|
| normal_shift | Baseline synthetic shift | Not a measurement of a real shift |
| fall_event | Fall-like IMU trajectory | Ground truth is separate from detector input |
| low_spo2 | Poor-contact and invalid-channel PPG fixture | Not an SpO2 estimate or clinical result |
| gnss_loss | Synthetic GNSS quality/loss sequence | Not a real location fix |
| gas_leak | Synthetic CO/CO2 event sequence | Not an exposure measurement or detector output |

The versioned source is sim/scenarios/profiles/v1.json. The JSON Schema is sim/scenarios/profile.schema.json. The loader in sim/scenarios/catalog.py pins the v1 file and its five expected IDs; the runner is sim/scenarios/runner.py.

## CLI

Run from the repository root:

    python -m sim.scenarios --profile normal_shift --version 1 --seed 42 > normal-shift.json
    python -m sim.scenarios --profile fall_event --version 1 --seed 42 > fall-event.json

The seed is an unsigned 64-bit replay seed. Per-sensor seeds are derived deterministically, so the same profile version and seed produce canonical reproducible JSON.

## Output envelope

Every observable sample contains sensor_role, sequence, timestamp_us, source, status, evidence_class, and a sensor-specific payload. Generator-only labels are emitted separately in ground_truth. They must never be embedded in the sample payload supplied to a detector or estimator.

Each run declares duration_seconds 600, evidence_scope SOFTWARE_SIMULATION_ONLY, and activation_allowed false. PPG ratio targets explicitly set clinical_spo2_estimate false. Environmental and gas values are synthetic raw fixtures; GNSS positions are synthetic coordinates.

The current v1 catalog is immutable. A new scenario requires a new versioned manifest, loader/version-selection changes, schema updates, deterministic tests, and documentation. See [Add a custom simulator scenario](../how-to/add-custom-simulator-scenario.md) and the [scenario runner guide](../../sim/scenarios/README.md).