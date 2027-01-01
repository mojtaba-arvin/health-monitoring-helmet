# Full simulated helmet firmware example

This standalone Rust example composes the repository's existing HAL simulator, helmet-core motion/candidate and alert state machines, authenticated telemetry frame codec, transport selector, and Gateway SensorWindow v1 contract.

## Build and run

From the repository root:

    cargo test --manifest-path examples/full-helmet-simulated/Cargo.toml --locked --offline
    cargo run --manifest-path examples/full-helmet-simulated/Cargo.toml --locked --offline

The executable prints one deterministic JSON report. The Python acceptance test validates every telemetry window with the same production SensorWindow validator used by Gateway.

## Activated mock adapters

- PPG: two opaque raw ADC-count channels through the HAL PpgPort.
- IMU: four raw six-axis observations through ImuPort and the production MotionProcessor/FallCandidateDetector.
- Environmental: raw temperature/pressure/humidity fixture counts through EnvironmentalPort. The telemetry's engineering-unit values are synthetic fixture targets, explicitly degraded and uncalibrated; they are not conversions of those raw counts.
- GNSS/location: a deterministic zero-coordinate/floor fixture. It is not a receiver fix or a real location.

All samples use a fixed seed, profile revision, configuration ID, source identity, fixture reference, and SHA-256 digests. The profile activates only the declared in-memory adapters.

## Firmware-core and local-alert behavior

The raw IMU stream passes through the project's profile-bound motion processor and fall-candidate state machine. A synthetic candidate raises a local Warning through AlertMachine. The example deliberately does not confirm a fall, derive a clinical/physiological value, or claim a safety decision. The local warning is independent of transport availability.

## Telemetry and failover

The example encodes and authenticates a deterministic-CBOR telemetry frame with helmet-proto, then queues the unchanged event through FailoverController. The preferred BLE fixture deterministically drops the packet; the same event ID and application sequence are then delivered by the LTE fixture. No socket, modem, radio, broker, DNS, or external Gateway endpoint is opened.

The emitted telemetry windows use the production Gateway SensorWindow v1 JSON shape. The acceptance test calls SensorWindow.validate for PPG, IMU, environmental, and location windows. This is contract validation only; the example does not submit data to a Gateway service.

## Evidence boundary

Every output is SOFTWARE_SIMULATION_ONLY and source_class=synthetic with human_data=false. Hardware and network access are disabled. The fixed key is a public test fixture only. No human data, clinical accuracy, HR/SpO2, confirmed fall, real GNSS fix, RF range, modem/carrier behavior, physical board operation, calibration, HIL, production reliability, or emergency notification delivery is claimed.
