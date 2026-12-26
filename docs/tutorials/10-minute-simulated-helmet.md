# 10-minute simulated helmet

This walkthrough takes about ten minutes of operator time. The generated scenario represents 600 seconds of simulated sensor activity; generation is offline and does not make you wait ten real minutes. No physical helmet, sensor, cloud account, or human data is required.

## 0–2 minutes: start the local software

Use the published-image procedure in the [pull-and-run guide](../deployment/pull-and-run.md). It binds the Dashboard to loopback at http://127.0.0.1:8765 and stores local state in the named helmet-data volume. Do not expose the ports to a public interface.

The essential container command is documented there. Keep the volume: stopping or replacing the container is not the same as resetting the data volume.

## 2–4 minutes: run the interactive demo

1. Open http://127.0.0.1:8765.
2. Select **Start interactive demo**.
3. Review the sample device state, freshness, sequence, and fault summary.
4. Select **Show event history** and inspect the ordered synthetic transitions.

The demo uses five deterministic software events for demo-helmet-01. It exercises the same local Gateway service and event store as the software workflow. It does not read a sensor and does not produce a medical or safety result. You do not need an operator token for this demo.

## 4–7 minutes: generate a deterministic 600-second scenario

From a source checkout at the repository root, run:

    python --version
    python -m sim.scenarios --profile normal_shift --version 1 --seed 42 > normal-shift.json
    python -m json.tool normal-shift.json | head -60

The repository supports Python 3.11 or newer. The scenario runner uses the versioned catalog in sim/scenarios/profiles/v1.json. A fixed profile version and seed produce deterministic canonical JSON.

To generate a second scenario for comparison:

    python -m sim.scenarios --profile fall_event --version 1 --seed 42 > fall-event.json

The normal_shift profile represents a baseline ten-minute shift. The fall_event profile contains a synthetic fall-like IMU trajectory and separate ground-truth labels. The labels are evaluation metadata, not samples supplied to a detector.

## 7–9 minutes: inspect the output contract

Each run declares a 600-second duration, the five sensor roles, per-sensor samples, a separate ground_truth array, evidence_scope set to SOFTWARE_SIMULATION_ONLY, and activation_allowed set to false.

Inspect these boundaries:

- Samples are marked SIMULATED and synthetic.
- Ground-truth labels are separate from observable sample payloads. Do not feed them into a detector or estimator.
- The low_spo2 scenario name is a compatibility label for poor-contact and invalid-channel PPG fixtures. Its clinical_spo2_estimate flag is false; it is not an SpO2 estimate, calibration, or clinical interpretation.
- GNSS positions, environmental readings, and gas events are synthetic fixtures, not location fixes, exposure readings, or detector outputs.

The complete CLI contract and all five profile IDs are in the [scenario reference](../reference/simulator-scenarios.md).

## 9–10 minutes: optional Dashboard profile simulation

For the separate hardware-profile simulation workflow:

1. Open http://127.0.0.1:8765/profile-simulation.
2. Read the Dashboard operator token from the running container's first-run credentials file using the command in the [deployment guide](../deployment/pull-and-run.md).
3. Enter the token in the page and load the reviewed profile catalog.
4. Select an entry marked available and run its deterministic preview.
5. Confirm the result reports software evidence only and displays the catalog digest.

The token is a secret. Do not paste it into a profile, source file, URL, Issue, or Pull Request. The page keeps the entered token in memory and clears it when the page is left. Unsupported catalog entries remain visible with a reason; do not treat them as selectable.

This Dashboard profile simulation is distinct from the sim.scenarios command-line runner. Both are software-only. Neither probes hardware, flashes firmware, activates a device, establishes physical support or physical HIL acceptance, or proves physiological accuracy.

## Stop safely

Stop the container without deleting the persistent volume:

    docker stop health-monitoring-helmet

Do not use docker volume rm or docker compose down -v as a routine stop. See the [local operations guide](../product/OPERATIONS.md) before reset, restore, or uninstall.

## Next steps

- [Create a hardware profile](../how-to/create-hardware-profile.md).
- [Add a versioned simulator scenario](../how-to/add-custom-simulator-scenario.md).
- [Understand the evidence boundary](../explanations/security-and-evidence.md).