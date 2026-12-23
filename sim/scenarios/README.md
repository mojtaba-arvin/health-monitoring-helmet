# Versioned simulator scenarios

The scenario runner composes the existing PPG, six-axis IMU, BME280 raw-register,
GNSS, and CO/CO2 fixture generators into one reproducible ten-minute shift.
Versioned manifests live in `profiles/v1.json`; `profile.schema.json` describes
their external shape, and the loader also enforces bounded runtime invariants.

## Run a profile

```sh
python -m sim.scenarios --profile normal_shift --version 1 --seed 42 > normal-shift.json
python -m sim.scenarios --profile fall_event --version 1 --seed 42 > fall-event.json
python -m sim.scenarios --profile low_spo2 --version 1 --seed 42 > ppg-quality-stress.json
python -m sim.scenarios --profile gnss_loss --version 1 --seed 42 > gnss-loss.json
python -m sim.scenarios --profile gas_leak --version 1 --seed 42 > gas-event.json
```

The root seed is split into stable per-sensor seeds using SHA-256. The same
profile version and seed therefore produce byte-identical canonical JSON,
independent of Python's `random` module implementation.

## Common sample contract

Every observable sample has the same envelope:

- `sensor_role`, `sequence`, and `timestamp_us`
- `source: SIMULATED` and `evidence_class: synthetic`
- a preserved `status` (including missing and transport-fault states)
- a sensor-specific raw/observable `payload`

Generator-only labels are emitted in a separate `ground_truth` array. They are
never embedded in the sample payload sent to a detector or estimator. In
particular, the fall profile keeps IMU motion/fall phases separate from the
six-axis estimator input.

## Fixture clocks and evidence boundary

Each profile represents 600 seconds. The IMU, environmental, GNSS, gas, and
PPG fixture clocks are independently declared in the manifest. PPG is emitted
as ten-second 25 Hz bursts once per minute to stay within the source generator's
bounded frame capacity. These are replay-fixture settings, not selected
physical sensor sample rates.

All samples are labelled `SIMULATED` / `synthetic`; the run declares
`SOFTWARE_SIMULATION_ONLY` and `activation_allowed: false`. BME280 values
remain uncompensated raw ADC/register fixtures. GNSS positions are synthetic.
CO/CO2 ramps are synthetic events, not gas-leak detector outputs or exposure
thresholds.

The `low_spo2` profile ID is retained as a scenario label for compatibility.
It creates poor-contact and invalid-channel PPG fixtures plus an explicitly
`UNVERIFIED` synthetic red/infrared ratio. It does **not** create an SpO2
estimate, clinical interpretation, or calibration claim.

No profile establishes clinical validity, occupational safety, a physical
sensor/board pairing, firmware inclusion, or HIL acceptance. These scenarios
exercise software contracts only and cannot authorize physical activation.
